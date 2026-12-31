#!/usr/bin/env python3
"""Phase 236 real-MySQL concurrency check: single-use recovery links and race-safe issuance.

The offline Phase 236 suite stages these races on SQLite. This check runs them against a **live
MySQL 8.x server** with two independent connections and a third watching InnoDB, so the blocking
is observed rather than inferred:

- Scenario A, concurrent redemption: two redemptions of one reset link. Transaction 1 claims the
  link (the unique ``consultant_recovery_outcomes.recovery_request_id``) and pauses before commit;
  transaction 2's claim waits on that key, resumes after the commit and is refused (``used_link``).
  Exactly one outcome, one credential and one session revocation exist; only the first password
  signs in.
- Scenario B, concurrent issuance: two "Forgot password?" requests for one account. Transaction 1
  inserts its request (unique per consultant and sequence number), delivers, and pauses before
  commit; transaction 2's insert waits, then fails (``conflict``) **before** delivering. Exactly one
  link is pending and exactly one message was sent.

Holding: transaction 1 pauses in ``before_commit`` and is released only once
``performance_schema.data_lock_waits`` shows transaction 2's connection waiting on transaction 1's
connection for the named table.

Setup runs against a **disposable server only** (the URL must name a loopback host). It creates the
schema and two users, applies the real migrations (``alembic upgrade head``), gives the runtime
user the production runtime grants (SELECT, INSERT on the schema; UPDATE only on the tables the
runtime persistence policy classifies as mutable; no DELETE), then drops everything it created.
No message leaves the process: delivery is recorded in memory.

Usage:
    PEAK_PHASE236_MYSQL_SERVER_URL=mysql+pymysql://root@127.0.0.1:33236/ \\
        .venv/bin/python tests/validate_phase236_mysql_recovery_concurrency.py

Exit status: 0 all checks passed; 1 a check failed; 2 refused to run.
"""

from __future__ import annotations

import os
import re
import secrets
import subprocess
import sys
import threading
import time

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

SERVER_URL_ENV = "PEAK_PHASE236_MYSQL_SERVER_URL"
LOOPBACK = {"127.0.0.1", "localhost", "::1"}
SCHEMA = "peak_lab"  # the only non-production identity the migration target guard accepts
MIGRATE_USER = "peak_lab_migrate"
RUNTIME_USER = "peak_p236_runtime"
BASE = "https://peak.example.test"
WAIT_TIMEOUT = 15.0

_failures = []


def check(label, ok):
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    if not ok:
        _failures.append(label)


def _server():
    from sqlalchemy.engine import make_url

    raw = os.environ.get(SERVER_URL_ENV)
    if not raw:
        print(f"refused: set {SERVER_URL_ENV} to a disposable loopback MySQL server URL")
        sys.exit(2)
    url = make_url(raw)
    if url.get_backend_name() != "mysql" or url.host not in LOOPBACK:
        print(f"refused: {SERVER_URL_ENV} must be a mysql URL on a loopback host")
        sys.exit(2)
    return url.set(database=None)


def _setup(admin, server):
    from sqlalchemy import text

    with admin.connect() as c:
        version = c.execute(text("SELECT VERSION()")).scalar()
        if c.execute(text("SELECT COUNT(*) FROM information_schema.schemata WHERE schema_name = :s"),
                     {"s": SCHEMA}).scalar():
            print(f"refused: schema {SCHEMA} already exists on this server; use a fresh server")
            sys.exit(2)
    migrate_pw, runtime_pw = secrets.token_hex(16), secrets.token_hex(16)
    with admin.begin() as c:
        c.execute(text(f"CREATE DATABASE `{SCHEMA}` CHARACTER SET utf8mb4"))
        for user, pw in ((MIGRATE_USER, migrate_pw), (RUNTIME_USER, runtime_pw)):
            c.execute(text(f"CREATE USER '{user}'@'%' IDENTIFIED BY '{pw}'"))
        c.execute(text(f"GRANT ALL ON `{SCHEMA}`.* TO '{MIGRATE_USER}'@'%'"))
    url = server.set(database=SCHEMA, query={"charset": "utf8mb4"})
    return (version, url.set(username=MIGRATE_USER, password=migrate_pw),
            url.set(username=RUNTIME_USER, password=runtime_pw))


def _grant_runtime(admin):
    from sqlalchemy import text

    from peak.persistence.runtime_persistence import update_eligible_tables

    with admin.begin() as c:
        c.execute(text(f"GRANT SELECT, INSERT ON `{SCHEMA}`.* TO '{RUNTIME_USER}'@'%'"))
        for table in sorted(update_eligible_tables()):
            c.execute(text(f"GRANT UPDATE ON `{SCHEMA}`.`{table}` TO '{RUNTIME_USER}'@'%'"))


def _teardown(admin):
    from sqlalchemy import text

    with admin.begin() as c:
        c.execute(text(f"DROP DATABASE IF EXISTS `{SCHEMA}`"))
        for user in (MIGRATE_USER, RUNTIME_USER):
            c.execute(text(f"DROP USER IF EXISTS '{user}'@'%'"))


def _migrate(migrate_url):
    env = {k: v for k, v in os.environ.items() if not k.startswith("PEAK_")}
    env.update(PEAK_DATABASE_URL=migrate_url.render_as_string(hide_password=False),
               PEAK_ALEMBIC_TARGET="lab", PEAK_LAB_MIGRATION_CONFIRM="1")
    run = lambda *a: subprocess.run([sys.executable, "-m", "alembic", *a], cwd=REPO_ROOT,  # noqa: E731
                                    env=env, capture_output=True, text=True)
    up = run("upgrade", "head")
    if up.returncode != 0:
        print(up.stderr[-2000:])
    return up.returncode == 0, run("current").stdout.strip()


class RecordingDelivery:
    configured = True

    def __init__(self):
        self.sent = []

    def deliver(self, message):
        self.sent.append(message)


class Race:
    """Transaction 1 pauses before commit while transaction 2 runs on its own connection."""

    def __init__(self, url):
        from sqlalchemy import create_engine, event
        from sqlalchemy.orm import sessionmaker

        self.engines = [create_engine(url, pool_size=2, max_overflow=0) for _ in range(2)]
        self.factories = [sessionmaker(bind=e, expire_on_commit=False) for e in self.engines]
        self.conn_ids = [set(), set()]
        for i, e in enumerate(self.engines):
            event.listen(e, "connect", lambda dbapi, rec, i=i: self.conn_ids[i].add(dbapi.thread_id()))
        self.paused, self.go = threading.Event(), threading.Event()
        self.armed = False

        def hold(session):
            if self.armed:
                self.armed = False
                self.paused.set()
                self.go.wait(WAIT_TIMEOUT * 3)  # outlasts the lock-wait poll; released explicitly
        event.listen(self.factories[0], "before_commit", hold)

    def arm(self):
        """Pause transaction 1 at its next commit (the first commit either flow makes is its write)."""
        self.armed = True

    def run(self, monitor, table, first, second):
        out = [{}, {}]

        def call(i, fn):
            try:
                out[i]["result"] = fn(self.factories[i])
            except Exception as exc:  # noqa: BLE001 — the refusal is the expected outcome
                out[i]["error"] = exc
            out[i]["done_at"] = time.monotonic()

        t1 = threading.Thread(target=call, args=(0, first))
        t1.start()
        held = self.paused.wait(WAIT_TIMEOUT)
        t2 = threading.Thread(target=call, args=(1, second))
        t2.start()
        wait = _await_lock_wait(monitor, table, self.conn_ids[1], self.conn_ids[0])
        time.sleep(0.5)
        second_blocked = t2.is_alive()
        released_at = time.monotonic()
        self.go.set()
        t1.join(WAIT_TIMEOUT)
        t2.join(WAIT_TIMEOUT + 60)
        for e in self.engines:
            e.dispose()
        return {"held": held, "wait": wait, "second_blocked": second_blocked,
                "released_at": released_at, "first": out[0], "second": out[1]}


def _await_lock_wait(monitor, table, requesters, blockers):
    """Poll InnoDB until a requester connection waits on a blocker connection's lock on ``table``.

    Both sides are resolved through their InnoDB transactions. The blocking lock of an uncommitted
    INSERT is implicit; when the waiter converts it, MySQL 8 reports the *waiter's* thread as the
    blocking thread, so ``BLOCKING_THREAD_ID`` cannot identify transaction 1.
    """
    from sqlalchemy import text

    q = text("""
        SELECT rt.trx_mysql_thread_id AS requester, bt.trx_mysql_thread_id AS blocker,
               rl.OBJECT_NAME AS object_name, rl.INDEX_NAME AS index_name
        FROM performance_schema.data_lock_waits w
        JOIN performance_schema.data_locks rl ON rl.ENGINE_LOCK_ID = w.REQUESTING_ENGINE_LOCK_ID
        JOIN information_schema.innodb_trx rt ON rt.trx_id = w.REQUESTING_ENGINE_TRANSACTION_ID
        JOIN information_schema.innodb_trx bt ON bt.trx_id = w.BLOCKING_ENGINE_TRANSACTION_ID""")
    deadline = time.monotonic() + WAIT_TIMEOUT
    while time.monotonic() < deadline:
        with monitor.connect() as c:
            for row in c.execute(q).mappings():
                if (row["requester"] in requesters and row["blocker"] in blockers
                        and row["object_name"] == table):
                    return dict(row)
        # InnoDB refreshes its information_schema transaction cache only when it has not been read
        # for 0.1 s; polling faster than that keeps reading a stale snapshot.
        time.sleep(0.25)
    return None


def _report(ev, table, expect_first, expect_second):
    first, second = ev["first"], ev["second"]
    check("transaction 1 wrote, then paused before commit", ev["held"])
    w = ev["wait"]
    check(f"InnoDB shows transaction 2 waiting on transaction 1 for {table}", w is not None)
    if w is not None:
        print(f"      lock wait on {w['object_name']} index {w['index_name']}")
    check("transaction 2 stayed blocked while transaction 1 held the key", ev["second_blocked"])
    check("transaction 1 committed successfully", expect_first(first))
    check("transaction 2 resumed only after the release", second.get("done_at", 0) > ev["released_at"])
    check(f"transaction 2 was refused ({expect_second.__doc__})", expect_second(second))
    if not expect_second(second):
        print(f"      transaction 2: {second.get('result')!r} {type(second.get('error')).__name__}"
              f" {getattr(second.get('error'), 'code', '')}")


def scenarios(runtime_url, monitor):
    from sqlalchemy import func, select

    from peak import accounts
    from peak.accounts import security
    from peak.db import models as m
    from peak.db.session import create_session_factory

    factory = create_session_factory(url=runtime_url)
    accounts.create_consultant(factory, name="Ada Admin", email="ada@example.com", role="admin",
                               password="admin-password-236")
    cid = accounts.create_consultant(factory, name="Casey Consultant", email="casey@example.com",
                                     role="consultant", password="casey-password-236")["id"]

    def count(model, **where):
        with factory() as s:
            q = select(func.count()).select_from(model)
            for k, v in where.items():
                q = q.where(getattr(model, k) == v)
            return s.scalar(q)

    def token_of(message):
        return re.search(r"#token=([A-Za-z0-9_-]+)", message.body).group(1)

    print("\n[A] concurrent redemption of one reset link")
    delivery = RecordingDelivery()
    code = security.request_password_reset(factory, "casey@example.com", delivery=delivery,
                                           web_base_url=BASE)
    check("a reset link was issued and recorded as sent", code == "issued" and len(delivery.sent) == 1)
    token = token_of(delivery.sent[0])
    race = Race(runtime_url)
    race.arm()
    ev = race.run(
        monitor, "consultant_recovery_outcomes",
        lambda f: security.redeem_link(f, "password_reset", token, "first-winner-236", "first-winner-236"),
        lambda f: security.redeem_link(f, "password_reset", token, "second-loser-236", "second-loser-236"))

    def second_used(o):
        """used_link"""
        return getattr(o.get("error"), "code", None) == "used_link"
    _report(ev, "consultant_recovery_outcomes", lambda o: "error" not in o, second_used)
    check("exactly one outcome, one reset credential and one session revocation exist",
          count(m.ConsultantRecoveryOutcome, consultant_id=cid) == 1
          and count(m.ConsultantCredential, consultant_id=cid, source_type="password_reset") == 1
          and count(m.ConsultantSessionRevocation, consultant_id=cid) == 1)
    check("only the winning password signs in; the loser's and the old one do not",
          security.verify_sign_in(factory, "casey@example.com", "first-winner-236") is not None
          and security.verify_sign_in(factory, "casey@example.com", "second-loser-236") is None
          and security.verify_sign_in(factory, "casey@example.com", "casey-password-236") is None)

    print("\n[B] concurrent issuance for one account")
    deliveries = [RecordingDelivery(), RecordingDelivery()]
    race = Race(runtime_url)
    race.arm()
    ev = race.run(
        monitor, "consultant_recovery_requests",
        lambda f: security.request_password_reset(f, "casey@example.com", delivery=deliveries[0],
                                                  web_base_url=BASE),
        lambda f: security.request_password_reset(f, "casey@example.com", delivery=deliveries[1],
                                                  web_base_url=BASE))

    def second_conflict(o):
        """conflict, nothing delivered"""
        return o.get("result") == "conflict" and not deliveries[1].sent
    _report(ev, "consultant_recovery_requests", lambda o: o.get("result") == "issued", second_conflict)
    with factory() as s:
        pending = [r for r in s.scalars(select(m.ConsultantRecoveryRequest)
                                        .where(m.ConsultantRecoveryRequest.consultant_id == cid))
                   if security.request_state(s, r, security.utcnow()) == "pending"]
    check("exactly one link is pending and exactly one message was sent",
          len(pending) == 1 and len(deliveries[0].sent) == 1 and not deliveries[1].sent)
    check("the delivered link is the pending one and still works",
          security.inspect_link(factory, "password_reset", token_of(deliveries[0].sent[0]))
          ["token_type"] == "password_reset")


def main() -> int:
    from sqlalchemy import create_engine

    server = _server()
    admin = create_engine(server)
    version, migrate_url, runtime_url = _setup(admin, server)
    try:
        print(f"[disposable MySQL server: {version}, loopback]")
        check("the server is MySQL 8.x", version.startswith("8."))
        migrated, current = _migrate(migrate_url)
        check("alembic upgrade head applies every migration through 032 on MySQL",
              migrated and current.startswith("032_consultant_credential_recovery"))
        if not migrated:
            return 1
        _grant_runtime(admin)
        scenarios(runtime_url, admin)
    finally:
        admin.dispose()
        _teardown(create_engine(server))
    print(f"\n{'PASS' if not _failures else 'FAIL'}: {len(_failures)} failure(s)")
    return 1 if _failures else 0


if __name__ == "__main__":
    sys.exit(main())
