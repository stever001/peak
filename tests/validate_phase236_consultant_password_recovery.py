#!/usr/bin/env python3
"""Phase 236 consultant password management and recovery check (offline; temporary SQLite only).

Exercises ``peak.accounts.security`` through the FastAPI adapter (and directly where a race or a
failure must be staged): password change, forgotten-password recovery, every recovery state and
transition, account eligibility, activation, Admin controls, session revocation, purpose isolation,
throttling, delivery failure and rollback. Messages go to an in-memory recording delivery: no email
is ever sent. No network, no credential, no managed database.

Exit status: 0 all checks passed; 1 a check failed.
"""

from __future__ import annotations

import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

_failures = []
_groups = []
SECRET = "phase236-test-secret-" + "x" * 32
BASE = "https://peak.example.test"
REVISION, PREVIOUS = "032_consultant_credential_recovery", "031_proposal_work_authorizations"
NEW_TABLES = ("consultant_account_status_changes", "consultant_credentials",
              "consultant_recovery_requests", "consultant_recovery_outcomes",
              "consultant_session_revocations", "consultant_account_events")
ADMIN = {"name": "Ada Admin", "email": "ada@example.com", "password": "admin-password-01"}
T0 = datetime(2026, 12, 29, 12, 0, 0)
_secrets_seen = set()  # every token and password used, to prove none is stored or returned


def check(label, ok):
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    if not ok:
        _failures.append(label)


def group(title):
    _groups.append(title)
    print(f"\n[{len(_groups)}] {title}")


class RecordingDelivery:
    configured = True

    def __init__(self):
        self.sent = []

    def deliver(self, message):
        self.sent.append(message)

    def token(self, index=-1):
        found = re.search(r"#token=([A-Za-z0-9_-]+)", self.sent[index].body)
        _secrets_seen.add(found.group(1))
        return found.group(1)


class FailingDelivery:
    configured = True

    def deliver(self, message):
        from peak.accounts.delivery import DeliveryError

        raise DeliveryError("send_failed")


class SwitchDelivery:
    """Delegates to ``target``; tests swap it between recording and failing."""

    configured = True

    def __init__(self, target):
        self.target = target

    def deliver(self, message):
        self.target.deliver(message)


def pw(label):
    value = f"{label}-password-236"
    _secrets_seen.add(value)
    return value


# --------------------------------------------------------------------------- schema and policy


def schema_checks(tmp):
    group("migration 032 and persistence policy")
    db = os.path.join(tmp, "migrate.sqlite3")
    env = {k: v for k, v in os.environ.items() if not k.startswith("PEAK_")}
    env["PEAK_DATABASE_URL"] = f"sqlite:///{db}"

    def alembic(*args):
        return subprocess.run([sys.executable, "-m", "alembic", *args], cwd=REPO_ROOT, env=env,
                              capture_output=True, text=True)

    up = alembic("upgrade", "head")
    con = sqlite3.connect(db)
    head = con.execute("SELECT version_num FROM alembic_version").fetchone()
    present = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    consultants_cols = [r[1] for r in con.execute("PRAGMA table_info(consultants)")]
    con.close()
    check("upgrade to head reaches 032 and creates the six tables",
          up.returncode == 0 and head == (REVISION,) and set(NEW_TABLES) <= present)
    check("consultants is unchanged (no column added or altered)",
          consultants_cols == ["id", "name", "email", "password_hash", "role", "created_at"])
    down = alembic("downgrade", PREVIOUS)
    con = sqlite3.connect(db)
    left = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    con.close()
    check("downgrade to 031 drops exactly the six tables",
          down.returncode == 0 and not (set(NEW_TABLES) & left) and "consultants" in left)
    src = open(os.path.join(REPO_ROOT, f"alembic/versions/{REVISION}.py")).read()
    body = src.split("def upgrade", 1)[1].lower()
    check("the migration writes no data and revises 031",
          "insert" not in body and "execute(" not in body
          and f'down_revision = "{PREVIOUS}"' in src)

    from peak.db import models
    from peak.persistence import allowlist, runtime_persistence as rp

    check("all six tables are append_only (no UPDATE grant), consultants stays append_only",
          all(rp.RUNTIME_TABLE_PERSISTENCE.get(t) == rp.APPEND_ONLY
              for t in NEW_TABLES + ("consultants",))
          and not (set(NEW_TABLES) & rp.update_eligible_tables()))
    check("runtime persistence policy is still consistent", rp.policy_problems() == [])
    check("no workspace or controlled-writer path reaches the account tables",
          not any(t in NEW_TABLES for t, _ in allowlist.WORKSPACE_WRITE_COLUMNS)
          and not (set(NEW_TABLES) & set(allowlist.ALLOWED_TABLES)))

    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "m032", os.path.join(REPO_ROOT, f"alembic/versions/{REVISION}.py"))
    names = ("ACCOUNT_STATUSES", "ACCOUNT_STATUS_CHANGE_TYPES", "ACCOUNT_ACTOR_TYPES",
             "CREDENTIAL_SOURCE_TYPES", "RECOVERY_TOKEN_TYPES", "RECOVERY_OUTCOME_STATES",
             "RECOVERY_OUTCOME_TYPES", "SESSION_REVOCATION_TYPES", "ACCOUNT_EVENT_TYPES")
    mig = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mig)
    check("the migration's CHECK vocabularies equal the models' exactly",
          all(getattr(mig, n) == getattr(models, n) for n in names)
          and len(models.ACCOUNT_RECORD_MODELS) == 6
          and {mdl.__tablename__ for mdl in models.ACCOUNT_RECORD_MODELS} == set(NEW_TABLES))
    sys.path.insert(0, os.path.join(REPO_ROOT, "tests"))
    from _schema_history import verifier_head_at_or_after
    with open(os.path.join(REPO_ROOT, "tools/production_mysql_collation_verify.py")) as fh:
        verifier = fh.read()
    check("the production verifier pin is at or after 032 (moved only after it was applied)",
          verifier_head_at_or_after(REPO_ROOT, verifier, REVISION))


def immutability_checks(f):
    group("account security records are insert-only")
    from sqlalchemy import select, update

    from peak.db import models as m

    with f() as s:
        row = s.scalars(select(m.ConsultantRecoveryRequest)).first()
        row.expires_at = row.expires_at + timedelta(days=1)
        try:
            s.commit()
            ok = False
        except PermissionError:
            s.rollback()
            ok = True
    check("an ORM update of a recovery request is refused", ok)
    with f() as s:
        try:
            s.execute(update(m.ConsultantCredential).values(source_type="activation"))
            ok = False
        except PermissionError:
            ok = True
    check("a bulk update of credentials is refused", ok)


# --------------------------------------------------------------------------- the scenarios


def scenarios(f):
    from fastapi.testclient import TestClient
    from itsdangerous import URLSafeTimedSerializer
    from sqlalchemy import event, func, select

    from peak import accounts
    from peak.accounts import security
    from peak.consultant_api.app import SESSION_COOKIE, LoginThrottle, create_app
    from peak.db import models as m

    now = [T0]
    mail = RecordingDelivery()
    channel = SwitchDelivery(mail)

    def make_app(**kw):
        kw.setdefault("delivery", channel)
        kw.setdefault("web_base_url", BASE)
        kw.setdefault("recovery_throttle", LoginThrottle(max_failures=1000))
        kw.setdefault("link_throttle", LoginThrottle(max_failures=1000))
        kw.setdefault("password_throttle", LoginThrottle(max_failures=1000))
        return create_app(session_factory=f, secret_key=SECRET, secure_cookie=True,
                          clock=lambda: now[0], **kw)

    app = make_app()

    def client(a=None):
        return TestClient(a or app, base_url="https://testserver")

    def login(email, password, a=None):
        c = client(a)
        r = c.post("/auth/login", json={"email": email, "password": password})
        return c, r.status_code

    def signed_in(email, password):
        c, code = login(email, password)
        assert code == 200, (email, code)
        return c

    def count(model, **where):
        with f() as s:
            q = select(func.count()).select_from(model)
            for k, v in where.items():
                q = q.where(getattr(model, k) == v)
            return s.scalar(q)

    def events(cid=None, **where):
        with f() as s:
            q = select(m.ConsultantAccountEvent)
            if cid is not None:
                q = q.where(m.ConsultantAccountEvent.consultant_id == cid)
            for k, v in where.items():
                q = q.where(getattr(m.ConsultantAccountEvent, k) == v)
            return [(e.event_type, e.detail_type) for e in s.scalars(q)]

    def status_of(cid):
        with f() as s:
            return security.account_status(s, cid)

    def outcome_of(token, token_type="password_reset"):
        with f() as s:
            req = security._find_request(s, token_type, token)
            out = security._outcome(s, req.id) if req else None
            return (out.outcome_state, out.outcome_type) if out else None

    def complete(token, password, path="/auth/password-reset", confirm=None):
        return client().post(f"{path}/complete", json={
            "token": token, "new_password": password,
            "confirm_password": password if confirm is None else confirm})

    def forgot(email):
        return client().post("/auth/password-reset/request", json={"email": email})

    def make_consultant(name, role="consultant"):
        password = pw(name)
        row = accounts.create_consultant(f, name=name.title(), email=f"{name}@example.com",
                                         role=role, password=password)
        return row["id"], f"{name}@example.com", password

    admin_id = accounts.create_consultant(f, role="admin", **ADMIN)["id"]
    _secrets_seen.add(ADMIN["password"])
    admin = signed_in(ADMIN["email"], ADMIN["password"])

    # ---------------------------------------------------------------- password change
    group("My Account → Security: password change")
    cid, email, old = make_consultant("casey")
    here, elsewhere = signed_in(email, old), signed_in(email, old)
    new = pw("casey-new")
    r = here.post("/auth/password", json={"current_password": "not-the-password",
                                          "new_password": new, "confirm_password": new})
    check("incorrect current password -> 403, nothing changed",
          r.status_code == 403 and r.json()["detail"]["code"] == "incorrect_current_password"
          and count(m.ConsultantCredential, consultant_id=cid) == 0)
    check("the refusal is audited without the attempted password",
          ("password_change_refused", "wrong_current_password") in events(cid))
    r = here.post("/auth/password", json={"current_password": old, "new_password": new,
                                          "confirm_password": new + "x"})
    check("confirmation mismatch -> 422 password_mismatch",
          r.status_code == 422 and r.json()["detail"]["code"] == "password_mismatch")
    r = here.post("/auth/password", json={"current_password": old, "new_password": "short",
                                          "confirm_password": "short"})
    check("a password outside the 12-256 rule -> 422", r.status_code == 422)
    r = here.post("/auth/password", json={"current_password": old, "new_password": old,
                                          "confirm_password": old})
    check("reusing the current password -> 422 password_unchanged",
          r.json()["detail"]["code"] == "password_unchanged")
    # A pending reset link must be ended by a successful change.
    forgot(email)
    outstanding = mail.token()
    r = here.post("/auth/password", json={"current_password": old, "new_password": new,
                                          "confirm_password": new})
    check("a valid change -> 200 and returns a fresh session token for this browser",
          r.status_code == 200 and r.json()["result"] == "password_changed"
          and r.json()["token"])
    here.cookies.set(SESSION_COOKIE, r.json()["token"])
    check("this browser stays signed in under the new generation",
          here.get("/auth/me").status_code == 200)
    check("every other session is revoked", elsewhere.get("/auth/me").status_code == 401)
    check("the old password no longer signs in; the new one does",
          login(email, old)[1] == 401 and login(email, new)[1] == 200)
    check("the change ended the outstanding reset link (revoked / password_changed)",
          outcome_of(outstanding) == ("revoked", "password_changed")
          and complete(outstanding, pw("x1")).json()["detail"]["code"] == "revoked_link")
    check("the stored credential is an Argon2id hash in consultant_credentials",
          count(m.ConsultantCredential, consultant_id=cid, source_type="password_change") == 1)
    limited = make_app(password_throttle=LoginThrottle(max_failures=2))
    lc = client(limited)
    lc.post("/auth/login", json={"email": email, "password": new})
    codes = [lc.post("/auth/password", json={"current_password": "wrong-password-x",
                                             "new_password": pw("y"), "confirm_password": pw("y")}
                     ).status_code for _ in range(3)]
    check("repeated wrong current passwords are throttled (403, 403, then 429)",
          codes == [403, 403, 429])
    check("an anonymous password change -> 401",
          client().post("/auth/password", json={"current_password": "a", "new_password": "b",
                                                "confirm_password": "b"}).status_code == 401)

    # ---------------------------------------------------------------- forgot password
    group("Forgot password?: neutral public answer")
    rid, remail, rold = make_consultant("riley")
    sent_before = len(mail.sent)
    a, b, c = forgot(remail), forgot("nobody-here@example.com"), forgot("not an email")
    check("existing, unknown and malformed emails get the identical 202 body",
          a.status_code == b.status_code == c.status_code == 202
          and a.json() == b.json() == c.json())
    check("exactly one message, to the existing account only",
          len(mail.sent) == sent_before + 1 and mail.sent[-1].to == remail)
    link = mail.sent[-1].body
    token = mail.token()
    check("the link is the configured origin, a fixed path, and the token in the fragment",
          f"{BASE}/reset-password#token={token}" in link and "redirect" not in link.lower()
          and "?" not in link.split(BASE, 1)[1].split()[0])
    check("the unknown request is audited with no consultant and no email",
          ("recovery_request_unmatched", None) in [(e, d) for e, d in events(
              event_type="recovery_request_unmatched")]
          and count(m.ConsultantAccountEvent, event_type="recovery_request_unmatched") >= 1)
    with f() as s:
        req = security._find_request(s, "password_reset", token)
    check("only a digest is stored; the request is pending (RESET_PENDING)",
          req is not None and req.token_digest != token and len(req.token_digest) == 64
          and security.recovery_label("password_reset", "pending") == "RESET_PENDING")

    # ---------------------------------------------------------------- redemption
    group("Reset link redemption")
    victim_session = signed_in(remail, rold)
    r = client().post("/auth/password-reset/check", json={"token": token})
    check("a valid link checks as valid without being used",
          r.status_code == 200 and r.json()["result"] == "valid" and outcome_of(token) is None)
    r = complete(token, pw("riley-a"), confirm=pw("riley-b"))
    check("a mismatched confirmation is refused and does not use up the link",
          r.status_code == 422 and outcome_of(token) is None)
    r = complete(token, "short", confirm="short")
    check("an invalid new password does not use up the link",
          r.status_code == 422 and outcome_of(token) is None)
    rnew = pw("riley-new")
    r = complete(token, rnew)
    check("redemption -> 200, directs to sign-in, and does not sign in automatically",
          r.status_code == 200 and r.json() == {"result": "completed", "next": "/login"}
          and "token" not in r.json() and 'peak_session=""' in r.headers.get("set-cookie", ""))
    check("RESET_PENDING -> RESET_COMPLETED (completed / redeemed)",
          outcome_of(token) == ("completed", "redeemed"))
    check("the new password signs in; the old does not",
          login(remail, rnew)[1] == 200 and login(remail, rold)[1] == 401)
    check("every pre-existing session is revoked", victim_session.get("/auth/me").status_code == 401)
    r = complete(token, pw("riley-again"))
    check("replaying a used link -> 410 used_link, credential unchanged",
          r.status_code == 410 and r.json()["detail"]["code"] == "used_link"
          and count(m.ConsultantCredential, consultant_id=rid) == 1)
    check("account status was never changed by recovery", status_of(rid) == "active"
          and count(m.ConsultantAccountStatusChange, consultant_id=rid) == 0)

    # ---------------------------------------------------------------- expiry
    group("Expiry: RESET_PENDING -> RESET_EXPIRED")
    eid, eemail, eold = make_consultant("ellis")
    forgot(eemail)
    etoken = mail.token()
    now[0] = T0 + timedelta(minutes=61)
    with f() as s:
        req = security._find_request(s, "password_reset", etoken)
        lazy = security.request_state(s, req, now[0])
    check("past expires_at the request reads expired before any row is written",
          lazy == "expired" and outcome_of(etoken) is None)
    r = complete(etoken, pw("ellis-new"))
    check("an expired link -> 410 expired_link, password unchanged",
          r.json()["detail"]["code"] == "expired_link" and login(eemail, eold)[1] == 200)
    check("the expiry is then recorded (expired / expired)",
          outcome_of(etoken) == ("expired", "expired"))
    now[0] = T0

    # ---------------------------------------------------------------- supersession and revoke
    group("Supersession and Administrator revocation: RESET_REVOKED")
    sid, semail, sold = make_consultant("sasha")
    forgot(semail)
    first = mail.token()
    forgot(semail)
    second = mail.token()
    check("a new token revokes the prior one (revoked / superseded)",
          outcome_of(first) == ("revoked", "superseded"))
    with f() as s:
        pending = [q for q in s.scalars(select(m.ConsultantRecoveryRequest).where(
            m.ConsultantRecoveryRequest.consultant_id == sid))
            if security.request_state(s, q, now[0]) == "pending"]
    check("at most one pending token per consultant", len(pending) == 1)
    check("the superseded link -> 410 revoked_link",
          complete(first, pw("s1")).json()["detail"]["code"] == "revoked_link")
    r = admin.post(f"/consultants/{sid}/recovery/revoke")
    check("Admin Cancel Link -> 200 and revoked / admin_revoked",
          r.status_code == 200 and outcome_of(second) == ("revoked", "admin_revoked"))
    check("the cancelled link -> 410 revoked_link; password unchanged",
          complete(second, pw("s2")).json()["detail"]["code"] == "revoked_link"
          and login(semail, sold)[1] == 200)
    check("cancelling with nothing pending -> 409",
          admin.post(f"/consultants/{sid}/recovery/revoke").status_code == 409)

    # ---------------------------------------------------------------- concurrency
    group("Concurrent redemption and transactional rollback")
    kid, kemail, kold = make_consultant("kai")
    forgot(kemail)
    ktoken = mail.token()
    security.redeem_link(f, "password_reset", ktoken, pw("kai-1"), pw("kai-1"), now=now[0])
    # Stage the race: the second redemption read the request as pending before the first
    # committed. The unique outcome key must make its commit fail and change nothing.
    real_state = security.request_state
    security.request_state = lambda s, req, n: "pending"
    try:
        security.redeem_link(f, "password_reset", ktoken, pw("kai-2"), pw("kai-2"), now=now[0])
        raced = "succeeded"
    except accounts.AccountError as exc:
        raced = exc.code
    finally:
        security.request_state = real_state
    check("the second of two concurrent redemptions fails (used_link)", raced == "used_link")
    check("only the winner's credential, revocation and outcome exist",
          count(m.ConsultantCredential, consultant_id=kid) == 1
          and count(m.ConsultantSessionRevocation, consultant_id=kid) == 1
          and count(m.ConsultantRecoveryOutcome, consultant_id=kid) == 1
          and login(kemail, pw("kai-1"))[1] == 200 and login(kemail, pw("kai-2"))[1] == 401)
    # Same race on issuance: two issues computing the same sequence number.
    real_next = security._next_seq
    security._next_seq = lambda s, model, c: (1 if model is m.ConsultantRecoveryRequest
                                              else real_next(s, model, c))
    try:
        security.admin_send_password_reset(f, admin_id, kid, delivery=channel,
                                           web_base_url=BASE, now=now[0])
        issue_race = "succeeded"
    except accounts.AccountError as exc:
        issue_race = exc.code
    finally:
        security._next_seq = real_next
    check("a concurrent issuance losing the sequence race is refused before any message is sent",
          issue_race == "conflict" and count(m.ConsultantRecoveryRequest, consultant_id=kid) == 1)

    fid, femail, fold = make_consultant("frankie")
    fsession = signed_in(femail, fold)
    forgot(femail)
    ftoken = mail.token()

    def explode(*_a, **_k):
        raise RuntimeError("credential write failed")

    event.listen(m.ConsultantCredential, "before_insert", explode)
    try:
        try:
            complete(ftoken, pw("frankie-new"))
            failed = False
        except RuntimeError:
            failed = True
    finally:
        event.remove(m.ConsultantCredential, "before_insert", explode)
    check("a credential write failure rolls the whole redemption back",
          failed and outcome_of(ftoken) is None
          and count(m.ConsultantSessionRevocation, consultant_id=fid) == 0
          and count(m.ConsultantCredential, consultant_id=fid) == 0)
    check("after the rollback the old password and session still work, the link still pending",
          login(femail, fold)[1] == 200 and fsession.get("/auth/me").status_code == 200)
    check("the same link then completes normally",
          complete(ftoken, pw("frankie-new")).status_code == 200)

    # ---------------------------------------------------------------- eligibility
    group("Account eligibility: suspended, disabled, pending; no reactivation")
    uid, uemail, uold = make_consultant("umi")
    usession = signed_in(uemail, uold)
    forgot(uemail)
    utoken = mail.token()
    r = admin.post(f"/consultants/{uid}/status", json={"action": "suspend"})
    check("Admin Suspend -> suspended; the pending link is revoked / account_ineligible",
          r.status_code == 200 and status_of(uid) == "suspended"
          and outcome_of(utoken) == ("revoked", "account_ineligible"))
    check("suspension revokes sessions and blocks sign-in (generic 401)",
          usession.get("/auth/me").status_code == 401 and login(uemail, uold)[1] == 401)
    sent = len(mail.sent)
    check("a suspended account's Forgot password? sends nothing (same neutral 202)",
          forgot(uemail).json() == forgot("nobody-here@example.com").json()
          and len(mail.sent) == sent)
    check("the refusal is audited with the account status, not shown publicly",
          ("recovery_request_refused", "suspended") in events(uid))
    check("Admin Send Password Reset to a suspended account -> 409",
          admin.post(f"/consultants/{uid}/password-reset").status_code == 409)
    check("the revoked link cannot be redeemed",
          complete(utoken, pw("umi-new")).json()["detail"]["code"] == "revoked_link")
    check("nothing in recovery reactivated the account", status_of(uid) == "suspended")
    r = admin.post(f"/consultants/{uid}/status", json={"action": "reinstate"})
    check("only Admin Reinstate makes it active again; the old password works",
          r.json()["account_status"] == "active" and login(uemail, uold)[1] == 200)

    # Suspension between issuance and redemption by a path that did not revoke the link: the
    # redemption-time eligibility check alone must refuse it.
    forgot(uemail)
    utoken2 = mail.token()
    with f() as s:
        security._set_status(s, now[0], uid, "suspended", "admin_suspended", actor_type="admin",
                             actor_id=admin_id, correlation_id="op_test")
        s.commit()
    r = complete(utoken2, pw("umi-late"))
    check("suspension between issuance and redemption: refused (generic invalid_link)",
          r.status_code == 410 and r.json()["detail"]["code"] == "invalid_link"
          and outcome_of(utoken2) == ("revoked", "account_ineligible")
          and count(m.ConsultantCredential, consultant_id=uid) == 0)

    did, demail, dold = make_consultant("dana")
    r = admin.post(f"/consultants/{did}/status", json={"action": "disable"})
    sent = len(mail.sent)
    check("a disabled account: no sign-in, no message, Admin reset refused",
          r.status_code == 200 and login(demail, dold)[1] == 401
          and forgot(demail).status_code == 202 and len(mail.sent) == sent
          and admin.post(f"/consultants/{did}/password-reset").status_code == 409)
    check("Admin cannot suspend or disable their own account",
          admin.post(f"/consultants/{admin_id}/status", json={"action": "disable"})
          .json()["detail"]["code"] == "own_account")
    check("an invalid lifecycle transition is refused (suspend a disabled account)",
          admin.post(f"/consultants/{did}/status", json={"action": "suspend"}).status_code == 409)

    # ---------------------------------------------------------------- activation
    group("New consultant activation (separate purpose)")
    r = admin.post("/consultants", json={"name": "Nova New", "email": "nova@example.com",
                                         "role": "consultant"})
    nid = r.json()["consultant"]["id"]
    atoken = mail.token()
    check("invite -> 201, pending_activation, activation link sent to the new email",
          r.status_code == 201 and r.json()["invitation"] == "sent"
          and status_of(nid) == "pending_activation" and mail.sent[-1].to == "nova@example.com"
          and f"{BASE}/activate#token=" in mail.sent[-1].body)
    sent = len(mail.sent)
    check("a pending account cannot sign in or use Forgot password?",
          login("nova@example.com", "anything-at-all-1")[1] == 401
          and forgot("nova@example.com").status_code == 202 and len(mail.sent) == sent
          and ("recovery_request_refused", "pending_activation") in events(nid))
    check("Admin Send Password Reset to a pending account -> 409 use_activation",
          admin.post(f"/consultants/{nid}/password-reset").json()["detail"]["code"]
          == "use_activation")
    check("purpose isolation: the activation token is not a reset token",
          complete(atoken, pw("nova-x")).json()["detail"]["code"] == "invalid_link"
          and client().post("/auth/password-reset/check", json={"token": atoken})
          .status_code == 410)
    check("purpose isolation: a reset token is not an activation token",
          complete(utoken2, pw("x"), path="/auth/activation").json()["detail"]["code"]
          == "invalid_link")
    r = client().post("/auth/activation/check", json={"token": atoken})
    check("the activation link checks as valid", r.status_code == 200)
    npw = pw("nova")
    r = complete(atoken, npw, path="/auth/activation")
    check("activation sets the first password and makes the account active",
          r.status_code == 200 and status_of(nid) == "active"
          and login("nova@example.com", npw)[1] == 200
          and outcome_of(atoken, "activation") == ("completed", "redeemed"))
    check("activation cannot be replayed",
          complete(atoken, pw("nova-2"), path="/auth/activation").json()["detail"]["code"]
          == "used_link")

    r = admin.post("/consultants", json={"name": "Old Invite", "email": "oli@example.com",
                                         "role": "consultant"})
    oid, old_inv = r.json()["consultant"]["id"], mail.token()
    admin.post(f"/consultants/{oid}/invitation")
    new_inv = mail.token()
    check("Resend Invitation supersedes the earlier invitation",
          outcome_of(old_inv, "activation") == ("revoked", "superseded")
          and complete(old_inv, pw("o1"), path="/auth/activation").status_code == 410)
    now[0] = T0 + timedelta(hours=73)
    check("an activation link expires after 72 hours",
          complete(new_inv, pw("o2"), path="/auth/activation").json()["detail"]["code"]
          == "expired_link" and status_of(oid) == "pending_activation")
    now[0] = T0
    admin.post(f"/consultants/{oid}/invitation")
    inv3 = mail.token()
    admin.post(f"/consultants/{oid}/status", json={"action": "disable"})
    check("disabling a pending account revokes its invitation",
          complete(inv3, pw("o3"), path="/auth/activation").json()["detail"]["code"]
          == "revoked_link" and status_of(oid) == "disabled")
    admin.post(f"/consultants/{oid}/status", json={"action": "reinstate"})
    check("reinstating a never-activated account returns it to pending, not active",
          status_of(oid) == "pending_activation")
    # RESET_FAILED equivalent: an activation that can never complete (account already active by
    # another path) ends as failed / not_applicable.
    now[0] = T0 + timedelta(hours=2)  # past the hourly limit (three links already this hour)
    check("Resend Invitation succeeds after the hourly window",
          admin.post(f"/consultants/{oid}/invitation").status_code == 200)
    inv4 = mail.token()
    with f() as s:
        security._set_status(s, now[0], oid, "active", "admin_reinstated", actor_type="admin",
                             actor_id=admin_id, correlation_id="op_test")
        s.commit()
    r = complete(inv4, pw("o4"), path="/auth/activation")
    check("an activation that can no longer apply ends failed / not_applicable",
          r.status_code == 410 and outcome_of(inv4, "activation") == ("failed", "not_applicable"))
    now[0] = T0

    # ---------------------------------------------------------------- Admin interface
    group("Administrator actions and authorization")
    aid, aemail, aold = make_consultant("avery")
    a1, a2 = signed_in(aemail, aold), signed_in(aemail, aold)
    r = admin.post(f"/consultants/{aid}/password-reset")
    check("Send Password Reset -> 200 link_sent; the response carries no token",
          r.status_code == 200 and r.json()["result"] == "link_sent"
          and mail.token() not in r.text and mail.sent[-1].to == aemail)
    check("sending a reset does not change the password or end sessions",
          login(aemail, aold)[1] == 200 and a1.get("/auth/me").status_code == 200)
    check("the Admin-initiated request is audited as such",
          ("admin_recovery_initiated", "password_reset") in events(aid))
    r = admin.post(f"/consultants/{aid}/sessions/revoke")
    check("Revoke Sessions -> 200 and signs out every browser, password unchanged",
          r.status_code == 200 and a1.get("/auth/me").status_code == 401
          and a2.get("/auth/me").status_code == 401 and login(aemail, aold)[1] == 200)
    cons = signed_in(aemail, aold)
    admin_routes = [("post", f"/consultants/{aid}/password-reset", None),
                    ("post", f"/consultants/{aid}/invitation", None),
                    ("post", f"/consultants/{aid}/recovery/revoke", None),
                    ("post", f"/consultants/{aid}/sessions/revoke", None),
                    ("post", f"/consultants/{aid}/status", {"action": "suspend"}),
                    ("get", f"/consultants/{aid}/account-events", None),
                    ("post", "/consultants", {"name": "X", "email": "x@example.com",
                                              "role": "consultant"}),
                    ("get", "/consultants", None)]

    def call(c, method, path, body):
        return getattr(c, method)(path, **({"json": body} if body else {})).status_code

    check("a Consultant gets 403 on every Admin account action",
          all(call(cons, *route) == 403 for route in admin_routes))
    check("an anonymous caller gets 401 on every Admin account action",
          all(call(client(), *route) == 401 for route in admin_routes))
    check("an unknown consultant -> 404",
          admin.post("/consultants/cons_missing/password-reset").status_code == 404)
    second_admin = accounts.create_consultant(f, name="Bo Admin", email="bo@example.com",
                                              role="admin", password=pw("bo"))["id"]
    bo = signed_in("bo@example.com", pw("bo"))
    admin.post(f"/consultants/{second_admin}/status", json={"action": "suspend"})
    with f() as s:
        others = [a for a in s.scalars(select(m.Consultant.id).where(m.Consultant.role == "admin"))]
    check("the last active Admin cannot be suspended (and a suspended Admin is signed out)",
          _refused(security, f, second_admin, admin_id) == "last_admin"
          and len(others) == 2 and bo.get("/auth/me").status_code == 401)
    listing = admin.get("/consultants").json()
    by_email = {c["email"]: c for c in listing["consultants"]}
    check("the Admin list shows status and nonsecret recovery labels",
          by_email["riley@example.com"]["recovery"]["label"] == "RESET_COMPLETED"
          and by_email["ellis@example.com"]["recovery"]["label"] == "RESET_EXPIRED"
          and by_email["sasha@example.com"]["recovery"]["label"] == "RESET_REVOKED"
          and by_email["nova@example.com"]["recovery"]["label"] == "ACTIVATION_COMPLETED"
          and by_email["dana@example.com"]["recovery"] is None
          and by_email["dana@example.com"]["account_status"] == "disabled"
          and listing["delivery_configured"] is True)
    ev = admin.get(f"/consultants/{rid}/account-events").json()["events"]
    check("the Admin audit view has events with correlation ids and no secrets",
          {"token_issued", "token_redeemed", "password_changed", "sessions_revoked"}
          <= {e["event_type"] for e in ev} and all(e["correlation_id"] for e in ev))

    # ---------------------------------------------------------------- sessions
    group("Session tokens: generations, legacy tokens, purpose isolation")
    lid, lemail, lold = make_consultant("lee")
    legacy = URLSafeTimedSerializer(SECRET, salt="peak-web-session").dumps({"cid": lid})
    lc = client()
    lc.cookies.set(SESSION_COOKIE, legacy)
    check("a pre-Phase-236 token (no generation) stays valid at deploy",
          lc.get("/auth/me").status_code == 200)
    admin.post(f"/consultants/{lid}/sessions/revoke")
    check("…and is revoked by the first revocation", lc.get("/auth/me").status_code == 401)
    forged = client()
    forged.cookies.set(SESSION_COOKIE, accounts.issue_session_token(lid, SECRET, 99))
    check("a token claiming a future generation is refused", forged.get("/auth/me").status_code == 401)
    raw = client()
    raw.cookies.set(SESSION_COOKIE, inv4)
    check("a recovery token is not a session token", raw.get("/auth/me").status_code == 401)
    lsession = signed_in(lemail, lold)
    check("a session token is not a recovery token",
          client().post("/auth/password-reset/check",
                        json={"token": lsession.cookies.get(SESSION_COOKIE)[:128]})
          .status_code in (410, 422))

    # ---------------------------------------------------------------- throttling
    group("Throttling without disclosure")
    tid, temail, _ = make_consultant("taylor")
    sent = len(mail.sent)
    for _ in range(4):
        forgot(temail)
    check("the durable limit: at most 3 links per account per hour (4th sends nothing)",
          len(mail.sent) == sent + 3
          and ("recovery_request_refused", "throttled") in events(tid))
    check("Admin sends are counted too -> 429", admin.post(
        f"/consultants/{tid}/password-reset").status_code == 429)
    now[0] = T0 + timedelta(hours=2)
    check("after the hour a link can be sent again",
          admin.post(f"/consultants/{tid}/password-reset").status_code == 200)
    now[0] = T0
    small = make_app(recovery_throttle=LoginThrottle(max_failures=2))
    sc = client(small)
    bodies = [sc.post("/auth/password-reset/request", json={"email": "who@example.com"}).json()
              for _ in range(4)]
    check("the per-email request limiter answers identically when limited",
          all(b == bodies[0] for b in bodies))
    links = make_app(link_throttle=LoginThrottle(max_failures=3))
    lk = client(links)
    codes = [lk.post("/auth/password-reset/check", json={"token": "A" * 43}).status_code
             for _ in range(4)]
    check("repeated bad links are limited (410 x3, then 429)", codes == [410, 410, 410, 429])

    # ---------------------------------------------------------------- delivery failure
    group("Delivery failure and retry")
    pid, pemail, pold = make_consultant("parker")
    admin.post(f"/consultants/{pid}/password-reset")
    still_good = mail.token()
    channel.target = FailingDelivery()
    requests_before = count(m.ConsultantRecoveryRequest, consultant_id=pid)
    r = admin.post(f"/consultants/{pid}/password-reset")
    check("a failed send -> 503 delivery_failed; no request is recorded as issued",
          r.status_code == 503 and r.json()["detail"]["code"] == "delivery_failed"
          and count(m.ConsultantRecoveryRequest, consultant_id=pid) == requests_before)
    check("the failure is a retryable delivery_failed event, not a terminal outcome",
          ("delivery_failed", "send_failed") in events(pid)
          and outcome_of(still_good) is None)
    check("self-service during the outage: same neutral 202, nothing issued",
          forgot(pemail).status_code == 202
          and count(m.ConsultantRecoveryRequest, consultant_id=pid) == requests_before)
    r = admin.post("/consultants", json={"name": "Quinn", "email": "quinn@example.com",
                                         "role": "consultant"})
    qid = r.json()["consultant"]["id"]
    check("invite during the outage: account created pending, invitation delivery_failed",
          r.status_code == 201 and r.json()["invitation"] == "delivery_failed"
          and status_of(qid) == "pending_activation"
          and count(m.ConsultantRecoveryRequest, consultant_id=qid) == 0)
    channel.target = mail
    check("the earlier link still works after the failed attempt",
          complete(still_good, pw("parker-new")).status_code == 200)
    check("retry: Resend Invitation succeeds once delivery is back",
          admin.post(f"/consultants/{qid}/invitation").status_code == 200
          and mail.sent[-1].to == "quinn@example.com")
    unconfigured = make_app(delivery=accounts.delivery.UnconfiguredDelivery())
    uc = client(unconfigured)
    uc.post("/auth/login", json=ADMIN)
    r = uc.post(f"/consultants/{pid}/password-reset")
    check("with no SMTP configured -> 503 naming the configuration, and the list says so",
          r.status_code == 503 and "not configured" in r.json()["detail"]["message"]
          and uc.get("/consultants").json()["delivery_configured"] is False)
    http_base = make_app(web_base_url="http://peak.example.test")
    hc = client(http_base)
    hc.post("/auth/login", json=ADMIN)
    check("a non-HTTPS web origin is never used for a link (503, nothing issued)",
          hc.post(f"/consultants/{pid}/password-reset").status_code == 503)
    from peak.accounts.delivery import delivery_from_environment

    check("delivery is unconfigured unless PEAK_SMTP_HOST and PEAK_SMTP_FROM are set",
          delivery_from_environment({}).configured is False
          and delivery_from_environment({"PEAK_SMTP_HOST": "smtp.example.test",
                                         "PEAK_SMTP_FROM": "peak@example.test"}).configured)
    check("a message's repr never shows its link",
          "token" not in repr(mail.sent[-1]) and "body=<hidden>" in repr(mail.sent[-1]))

    # ---------------------------------------------------------------- secrets
    group("No token, password or hash is stored in the clear or exposed")
    stored = []
    with f() as s:
        for table in ("consultant_account_events", "consultant_recovery_requests",
                      "consultant_recovery_outcomes", "consultant_session_revocations",
                      "consultant_account_status_changes"):
            for row in s.execute(select(m.Base.metadata.tables[table])):
                stored.extend(str(v) for v in row)
        hashes = [h for h in s.scalars(select(m.ConsultantCredential.password_hash))]
    blob = "\n".join(stored)
    check("no raw token or password appears in any account record",
          not any(sec in blob for sec in _secrets_seen))
    check("no password hash appears outside consultants / consultant_credentials",
          "$argon2" not in blob and all(h.startswith("$argon2id$") for h in hashes))
    full = admin.get("/consultants").text + "".join(
        admin.get(f"/consultants/{c}/account-events").text for c in (rid, aid, nid))
    check("no Admin response carries a token, password or hash",
          not any(sec in full for sec in _secrets_seen) and "$argon2" not in full)
    check("an audit event never names the submitted email of an unmatched request",
          "nobody-here@example.com" not in blob)


def _refused(security, f, actor, target):
    from peak.accounts import AccountError

    try:
        security.admin_set_account_status(f, actor, target, "suspend")
        return "allowed"
    except AccountError as exc:
        return exc.code


def main() -> int:
    print("Peak Phase 236 consultant password management and recovery check")
    print("=" * 66)
    try:
        import argon2, fastapi, httpx, itsdangerous, sqlalchemy  # noqa: F401,E401
    except ImportError:
        print("  [skip] web dependencies not installed — run with PYTHON=.venv/bin/python")
        return 0
    from peak.db.session import create_session_factory

    tmp = tempfile.mkdtemp(prefix="peak_phase236_")
    try:
        schema_checks(tmp)
        db = os.path.join(tmp, "api.sqlite3")
        env = {k: v for k, v in os.environ.items() if not k.startswith("PEAK_")}
        env["PEAK_DATABASE_URL"] = f"sqlite:///{db}"
        subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=REPO_ROOT,
                       env=env, capture_output=True, check=True)
        f = create_session_factory(url=f"sqlite:///{db}")
        scenarios(f)
        immutability_checks(f)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    total = sum(1 for _ in _groups)
    print("\nSummary")
    print(f"  test groups : {total}")
    print(f"  failures    : {len(_failures)}")
    print("RESULT: " + ("PASS" if not _failures else "FAIL"))
    return 0 if not _failures else 1


if __name__ == "__main__":
    sys.exit(main())
