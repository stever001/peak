#!/usr/bin/env python3
"""Phase 233: recording a client's acceptance of a released proposal (offline; temporary SQLite only).

Proves:

1. **Eligibility.** Acceptance can be recorded only for the proposal's current release: its latest
   package, released, of the latest version. An unreleased, superseded or foreign package, a wrong
   package hash, an unauthorized consultant and a logged-out request are refused; nothing is written.
2. **The record.** It binds the exact release (package, release, version, content and package
   hashes) with the representative, capacity, date, method, supporting reference, recording
   consultant and time, and says it is consultant-recorded, not a verified signature.
3. **Replay and conflict.** An exact replay writes nothing; a stale or conflicting request is refused.
4. **History.** Corrections and voids are new records with reasons; nothing is overwritten; rows are
   immutable. An acceptance is never moved to a revised proposal: a new release needs its own.
5. **No work authorization.** No phase, task, roadmap, engagement, artifact, package, approval or
   release row changes; no signature, e-mail, payment or authorization route.
6. **Schema and boundaries.** Migration 030 adds only the append-only table; the verifier pin is
   not advanced; the write takes the engagement lock first; the interface separates released,
   acceptance recorded and work authorized.
"""

from __future__ import annotations

import os
import re
import sqlite3
import sys
import tempfile
from datetime import date, timedelta

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TESTS = os.path.join(REPO_ROOT, "tests")
for p in (REPO_ROOT, TESTS):
    if p not in sys.path:
        sys.path.insert(0, p)

import validate_phase220_guided_evidence_capture as p220  # noqa: E402  (shared fixtures)
import validate_phase230_draft_commercial_proposal_foundation as p230  # noqa: E402

read, code, alembic = p220.read, p220.code, p220.alembic
TABLE = "proposal_acceptances"
REVISION, PREVIOUS = "030_proposal_acceptances", "029_proposal_drafts"
FIXED = {"pricing_method": "fixed_fee", "fixed_fee": "12500",
         "payment_terms": "50% at the start, 50% on delivery of the handover notes."}
TODAY = date.today().isoformat()
_failures = []


def check(label, ok):
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    if not ok:
        _failures.append(label)


def schema_checks(tmp):
    print("\n[0. migration 030]")
    import sqlalchemy as sa

    from peak.persistence import allowlist, runtime_persistence as rp

    db = os.path.join(tmp, "schema.sqlite3")
    alembic(db, "upgrade", PREVIOUS).check_returncode()
    engine = sa.create_engine(f"sqlite:///{db}")

    def columns():
        insp = sa.inspect(engine)
        return {t: sorted(c["name"] for c in insp.get_columns(t)) for t in insp.get_table_names()}

    before = columns()
    up = alembic(db, "upgrade", REVISION)
    after = columns()
    check("030 applies on 029 and creates only proposal_acceptances, altering no table",
          up.returncode == 0 and set(after) - set(before) == {TABLE}
          and all(after[t] == before[t] for t in before))
    uniques = [u["column_names"] for u in sa.inspect(engine).get_unique_constraints(TABLE)]
    check("record numbers are unique per proposal", ["artifact_id", "record_number"] in uniques)
    engine.dispose()
    check("downgrade removes only that table",
          alembic(db, "downgrade", PREVIOUS).returncode == 0 and columns() == before)
    src = read(f"alembic/versions/{REVISION}.py")
    body = src.split('"""', 2)[2].lower()
    check("the migration writes no data and revises 029",
          "insert" not in body and "execute(" not in body
          and f'down_revision = "{PREVIOUS}"' in src)
    from _schema_history import verifier_head_at_or_after

    check("the production verifier pin is 030 or a later applied head (031 since Phase 234)",
          verifier_head_at_or_after(REPO_ROOT, read("tools/production_mysql_collation_verify.py"),
                                    REVISION))
    check("one create-only allowlist action; append-only (no UPDATE grant)",
          [a for (t, a) in allowlist.WORKSPACE_WRITE_COLUMNS if t == TABLE]
          == ["create_proposal_acceptance"]
          and rp.RUNTIME_TABLE_PERSISTENCE[TABLE] == rp.APPEND_ONLY)


def app_checks(tmp):
    from peak import accounts
    from peak.db.models import ProposalAcceptance

    app, factory, _, client, db = p220._setup(tmp)
    accounts.create_consultant(factory, name="Dan Other", email="dan@example.com",
                               role="consultant", password=p220.PASSWORD)
    lee, cam, dan, anon = client("lee"), client("cam"), client("dan"), client()
    lee_id = lee.get("/auth/me").json()["consultant"]["id"]
    cam_id = cam.get("/auth/me").json()["consultant"]["id"]
    _, phase = p220._phase(lee, "Alpha")
    eid = phase["engagement_id"]
    assert lee.patch(f"/engagements/{eid}", json={"assigned_consultant_id": cam_id}).status_code == 200

    def q(sql, *args):
        con = sqlite3.connect(db)
        out = con.execute(sql, args).fetchall()
        con.close()
        return out

    def rows(table):
        return q(f"SELECT * FROM {table} ORDER BY id")

    item = lee.post(f"/engagements/{eid}/roadmap-items", json=p230.WORK).json()["roadmap_item"]["id"]
    prop = cam.post(f"/engagements/{eid}/proposals",
                    json={**p230.DRAFT, "roadmap_item_ids": [item],
                          "commercial_terms": FIXED}).json()["proposal"]
    pid = prop["id"]

    def fix(p):
        return cam.post(f"/proposals/{p['id']}/versions",
                        json={"draft_id": p["draft"]["id"]}).json()["version"]

    def prepare(version):
        return cam.post(f"/proposals/{pid}/packages",
                        json={"artifact_version_id": version["id"]}).json()["package"]

    def release(pkg):
        body = {"decision": "approved", "package_hash": pkg["package_hash"],
                "reviewed_rendition": "web"}
        assert cam.post(f"/release-packages/{pkg['id']}/lead-approval", json=body).status_code == 200
        assert cam.post(f"/release-packages/{pkg['id']}/final-approver",
                        json={"consultant_id": lee_id}).status_code == 200
        assert lee.post(f"/release-packages/{pkg['id']}/final-approval", json=body).status_code == 200
        r = lee.post(f"/release-packages/{pkg['id']}/release",
                     json={"package_hash": pkg["package_hash"]})
        assert r.status_code == 200, r.text
        return r.json()["package"]

    def state(c=cam):
        return c.get(f"/proposals/{pid}/acceptance").json()["acceptance"]

    def details(**kw):
        return {"accepted_by_name": "Jordan Client", "accepted_by_capacity": "Operations Director",
                "accepted_on": TODAY, "acceptance_method": "signed_agreement",
                "supporting_reference": "Signed proposal acceptance form, filed as AGR-2026-14",
                **kw}

    def post(c, action, pkg, current, **kw):
        body = {"action": action, "release_package_id": pkg["id"] if pkg else None,
                "package_hash": kw.pop("package_hash", pkg["package_hash"] if pkg else ""),
                "current_acceptance_id": current, **kw}
        return c.post(f"/proposals/{pid}/acceptance", json=body)

    def count():
        return q(f"SELECT COUNT(*) FROM {TABLE}")[0][0]

    workflow = ("engagement_phases", "phase_tasks", "roadmap_items", "engagements")
    workflow_before = {t: rows(t) for t in workflow}

    # ------------------------------------------------------------------ 1. eligibility
    print("\n[1. only the current release can be accepted]")
    st = state()
    check("before any package: nothing can be recorded, and the reason is given",
          st["can_record"] is False and st["current_release"] is None
          and st["record_blockers"] and {k: st["status"][k] for k in (
              "released", "client_acceptance_recorded", "acceptance_applies_to_current_release",
              "work_authorized")} == {
              "released": False, "client_acceptance_recorded": False,
              "acceptance_applies_to_current_release": False, "work_authorized": False})
    v1 = fix(prop)
    p1 = prepare(v1)
    assert cam.post(f"/release-packages/{p1['id']}/lead-approval",
                    json={"decision": "approved", "package_hash": p1["package_hash"],
                          "reviewed_rendition": "web"}).status_code == 200
    check("an approved but unreleased package cannot be accepted",
          code(post(cam, "accept", p1, None, **details())) == "proposal_not_released"
          and state()["can_record"] is False)
    assert cam.post(f"/release-packages/{p1['id']}/final-approver",
                    json={"consultant_id": lee_id}).status_code == 200
    body = {"decision": "approved", "package_hash": p1["package_hash"], "reviewed_rendition": "web"}
    assert lee.post(f"/release-packages/{p1['id']}/final-approval", json=body).status_code == 200
    p1 = lee.post(f"/release-packages/{p1['id']}/release",
                  json={"package_hash": p1["package_hash"]}).json()["package"]
    st = state()
    check("once released it can be recorded: the review shows the release, not acceptance or work",
          st["can_record"] is True and st["current_release"]["release_package_id"] == p1["id"]
          and st["status"]["released"] is True
          and st["status"]["client_acceptance_recorded"] is False
          and st["status"]["work_authorized"] is False
          and sorted(st["authorized_consultant_ids"]) == sorted({cam_id, lee_id}))
    fr = cam.post(f"/engagements/{eid}/final-report/packages").json()["package"]
    check("logged out, an unauthorized consultant, a wrong hash, a Final Report package: refused",
          anon.post(f"/proposals/{pid}/acceptance", json={}).status_code == 401
          and anon.get(f"/proposals/{pid}/acceptance").status_code == 401
          and code(post(dan, "accept", p1, None, **details())) == "not_authorized"
          and code(post(cam, "accept", p1, None, package_hash="0" * 64, **details()))
          == "hash_mismatch"
          and code(post(cam, "accept", fr, None, **details())) == "invalid_field")
    released = date.fromisoformat(p1["release"]["at"][:10])
    check("missing details, a future date, a date before release, a reason on an acceptance: "
          "refused",
          code(post(cam, "accept", p1, None, **details(accepted_by_name="  "))) == "invalid_field"
          and code(post(cam, "accept", p1, None, **details(supporting_reference=""))) == "invalid_field"
          and code(post(cam, "accept", p1, None,
                        **details(accepted_on=(date.today() + timedelta(days=3)).isoformat())))
          == "invalid_field"
          and code(post(cam, "accept", p1, None,
                        **details(accepted_on=(released - timedelta(days=5)).isoformat())))
          == "invalid_field"
          and code(post(cam, "accept", p1, None, reason="because", **details())) == "invalid_field"
          and post(cam, "accept", p1, None, **details(acceptance_method="handshake")).status_code
          == 422)
    check("a stale current record is refused", code(post(cam, "accept", p1, "pacc_x", **details()))
          == "acceptance_changed")
    check("no refusal wrote anything", count() == 0)

    # ------------------------------------------------------------------ 2/3. record, replay
    print("\n[2-3. the record, replay and conflict]")
    artifact_rows = {t: rows(t) for t in ("artifacts", "artifact_versions",
                                          "artifact_release_packages", "artifact_renditions",
                                          "artifact_approvals",
                                          "artifact_final_approver_designations",
                                          "artifact_releases")}
    r = post(cam, "accept", p1, None, **details())
    a = r.json()["acceptance"]
    rec = a["acceptance"]
    check("the acceptance is recorded for the exact release",
          r.status_code == 200 and a["recorded"] is True and rec["action"] == "accept"
          and rec["release_package_id"] == p1["id"] and rec["release_id"] == p1["release"]["id"]
          and rec["artifact_version_id"] == v1["id"] and rec["package_hash"] == p1["package_hash"]
          and rec["content_hash"] == v1["content_hash"] and rec["package_number"] == 1
          and rec["version_number"] == v1["version_number"])
    check("with representative, capacity, date, method, reference, consultant and time",
          rec["accepted_by_name"] == "Jordan Client"
          and rec["accepted_by_capacity"] == "Operations Director"
          and rec["accepted_on"] == TODAY and rec["acceptance_method"] == "signed_agreement"
          and rec["acceptance_method_label"] == "Signed agreement"
          and rec["supporting_reference"].endswith("AGR-2026-14")
          and rec["recorded_by"] == {"id": cam_id, "name": "Cam Consultant"}
          and rec["recorded_at"])
    check("it is consultant-recorded, not a verified signature, and authorizes no work",
          rec["verification_status"] == "consultant_recorded"
          and "not independently verified" in a["verification_text"]
          and a["status"]["client_acceptance_recorded"] is True
          and a["status"]["acceptance_applies_to_current_release"] is True
          and a["status"]["work_authorized"] is False
          and q(f"SELECT verification_status FROM {TABLE}") == [("consultant_recorded",)])
    review = cam.get(f"/proposals/{pid}/packages").json()["review"]
    check("the delivery review now reports acceptance recorded and still no authorized work",
          review["client_acceptance"] is True and review["authorized_work"] is False)
    rep = post(cam, "accept", p1, None, **details())
    check("an exact replay writes nothing", rep.status_code == 200
          and rep.json()["acceptance"]["recorded"] is False and count() == 1)
    check("a conflicting acceptance is refused: stale, or already recorded for this release",
          code(post(cam, "accept", p1, None, **details(accepted_by_name="Someone Else")))
          == "acceptance_changed"
          and code(post(lee, "accept", p1, None, **details())) == "acceptance_changed"
          and code(post(cam, "accept", p1, rec["id"], **details(accepted_by_name="Someone Else")))
          == "acceptance_already_recorded"
          and state()["can_record"] is False and count() == 1)

    # ------------------------------------------------------------------ 4. history
    print("\n[4. corrections, voids and immutable history]")
    first_row = q(f"SELECT * FROM {TABLE} WHERE id = ?", rec["id"])
    check("a correction needs a reason, new details, the current record and the same package",
          code(post(lee, "correct", p1, rec["id"], **details(accepted_by_capacity="COO")))
          == "invalid_field"
          and code(post(lee, "correct", p1, rec["id"], reason="Typo", **details()))
          == "nothing_to_correct"
          and code(post(lee, "correct", p1, None, reason="Typo",
                        **details(accepted_by_capacity="COO"))) == "acceptance_changed"
          and code(post(dan, "correct", p1, rec["id"], reason="Typo",
                        **details(accepted_by_capacity="COO"))) == "not_authorized"
          and count() == 1)
    c = post(lee, "correct", p1, rec["id"], reason="The capacity was recorded wrongly.",
             **details(accepted_by_capacity="Chief Operating Officer")).json()["acceptance"]
    corr = c["acceptance"]
    check("the correction is a new record for the same release, with its reason",
          c["recorded"] is True and corr["action"] == "correct" and corr["record_number"] == 2
          and corr["supersedes_acceptance_id"] == rec["id"]
          and corr["release_package_id"] == p1["id"]
          and corr["accepted_by_capacity"] == "Chief Operating Officer"
          and corr["recorded_by"]["id"] == lee_id and corr["reason"].startswith("The capacity"))
    check("the original record is unchanged and kept in the history, newest first",
          q(f"SELECT * FROM {TABLE} WHERE id = ?", rec["id"]) == first_row
          and [h["record_number"] for h in c["history"]] == [2, 1])
    check("a replay of the correction writes nothing",
          post(lee, "correct", p1, rec["id"], reason="The capacity was recorded wrongly.",
               **details(accepted_by_capacity="Chief Operating Officer")).json()["acceptance"][
              "recorded"] is False and count() == 2)
    check("a void needs a reason and carries no details",
          code(post(cam, "void", p1, corr["id"])) == "invalid_field"
          and code(post(cam, "void", p1, corr["id"], reason="x", **details())) == "invalid_field")
    vd = post(cam, "void", p1, corr["id"], reason="Recorded against the wrong client contact."
              ).json()["acceptance"]
    check("voiding records that no acceptance is in force; history keeps all three",
          vd["recorded"] is True and vd["acceptance"] is None
          and vd["status"]["client_acceptance_recorded"] is False
          and [h["action"] for h in vd["history"]] == ["void", "correct", "accept"]
          and vd["can_record"] is True)
    check("nothing to correct or void once voided",
          code(post(cam, "correct", p1, vd["current_acceptance_id"], reason="x", **details()))
          == "no_acceptance_recorded")
    again = post(cam, "accept", p1, vd["current_acceptance_id"], **details()).json()["acceptance"]
    check("the release can be accepted again after a void, as a new record",
          again["recorded"] is True and again["acceptance"]["record_number"] == 4)
    from sqlalchemy import update as sa_update

    immutable = []
    with factory() as s:
        row = s.get(ProposalAcceptance, rec["id"])
        for act in (lambda: setattr(row, "accepted_by_name", "x") or s.flush(),
                    lambda: s.delete(row) or s.flush(),
                    lambda: s.execute(sa_update(ProposalAcceptance).values(reason="x"))):
            try:
                act()
                immutable.append(False)
            except PermissionError:
                immutable.append(True)
            s.rollback()
            row = s.get(ProposalAcceptance, rec["id"])
    check("acceptance rows cannot be updated or deleted", immutable == [True, True, True])
    check("acceptance changed no artifact, version, package, rendition, approval or release",
          {t: rows(t) for t in artifact_rows} == artifact_rows)

    # ------------------------------------------------------------------ 4b. no transfer
    print("\n[4b. a revised proposal needs its own release and acceptance]")
    cur = again["current_acceptance_id"]
    prop = cam.get(f"/proposals/{pid}").json()["proposal"]
    prop = cam.post(f"/proposals/{pid}/drafts",
                    json={**p230.DRAFT, "roadmap_item_ids": [item], "base_draft_id": prop["draft"]["id"],
                          "commercial_terms": {**FIXED, "fixed_fee": "13000"}}).json()["proposal"]
    v2 = fix(prop)
    st = state()
    check("a newer version supersedes the release for acceptance; the recorded acceptance stays",
          st["can_record"] is False and st["current_release"] is None
          and any("newer version" in b for b in st["record_blockers"])
          and st["acceptance"]["release_package_id"] == p1["id"]
          and code(post(cam, "accept", p1, cur, **details())) == "proposal_superseded")
    p2 = prepare(v2)
    check("the new package cannot be accepted before release; the old one is superseded",
          code(post(cam, "accept", p2, cur, **details())) == "proposal_not_released"
          and code(post(cam, "accept", p1, cur, **details())) == "proposal_superseded")
    p2 = release(p2)
    st = state()
    check("after the new release the old acceptance is shown as for an earlier release",
          st["acceptance"]["release_package_id"] == p1["id"]
          and st["acceptance"]["for_current_release"] is False
          and st["status"]["acceptance_applies_to_current_release"] is False
          and st["can_record"] is True)
    check("a correction cannot move the acceptance to the new package",
          code(post(cam, "correct", p2, cur, reason="Move it",
                    **details(accepted_by_capacity="COO"))) == "invalid_field")
    new = post(cam, "accept", p2, cur, **details(accepted_on=TODAY)).json()["acceptance"]
    check("the client's acceptance of the new release is its own record; the old one is unchanged",
          new["recorded"] is True and new["acceptance"]["release_package_id"] == p2["id"]
          and new["acceptance"]["record_number"] == 5
          and q(f"SELECT * FROM {TABLE} WHERE id = ?", rec["id"]) == first_row
          and new["status"]["acceptance_applies_to_current_release"] is True)

    # ------------------------------------------------------------------ 5. no work
    print("\n[5. no work authorization]")
    check("no phase, task, roadmap item or engagement changed through any acceptance",
          {t: rows(t) for t in workflow} == workflow_before
          and q("SELECT status FROM roadmap_items WHERE id = ?", item) == [("proposed",)])
    # Phase 234 adds the deliberate work authorization route; no other such route exists.
    check("no signature, e-mail, payment, invoice, phase or authorization route for proposals",
          not [r.path for r in app.routes if "proposal" in getattr(r, "path", "")
               and r.path != "/proposals/{proposal_id}/work-authorization"
               and re.search(r"sign|email|mail|payment|invoice|phase|task|authoriz|portal|public",
                             r.path)])
    return app


def static_checks():
    print("\n[6. lock, interface and boundaries]")
    src = read("peak/workspace/proposal_acceptance.py")
    body = re.search(r"^def record_acceptance\(.*?(?=^def |\Z)", src, re.M | re.S).group(0)
    check("the write takes the engagement row lock as the first statement of its transaction",
          re.search(r"session\.rollback\(\)\n(?:\s*#.*\n)*\s*session\.execute\(select\(Engagement\.id\)"
                    r"\.where\(Engagement\.id == engagement_id\)\s*\.with_for_update\(\)\)", body)
          is not None)
    check("the service writes only proposal_acceptances and imports no model client",
          not re.search(r"anthropic|openai|\bllm\b", src, re.I)
          and re.findall(r'session\.add\((\w+)\(', src) == ["ProposalAcceptance"]
          and not re.search(r"(?<!with_for_)update\(|delete\(", src))
    panel = read("web/components/proposal-acceptance-panel.tsx")
    check("the panel offers Record client acceptance and separates the three states",
          "Record client acceptance" in panel and "Released" in panel
          and "Client acceptance recorded" in panel and "Work authorized" in panel
          and "verification_text" in panel and "no_work_authorized_text" in panel)
    check("the delivery panel shows it for a released proposal",
          "ProposalAcceptancePanel" in read("web/components/proposal-delivery-panel.tsx")
          or "ProposalAcceptancePanel" in read(
              "web/app/(workspace)/engagements/[id]/proposals/[proposalId]/page.tsx"))
    check("the Phase 233 target is in make validate",
          re.search(r"^validate: .*\bvalidate-phase233\b", read("Makefile"), re.M) is not None)


def main() -> int:
    print("Phase 233: client proposal acceptance")
    with tempfile.TemporaryDirectory() as tmp:
        schema_checks(tmp)
        app_checks(tmp)
        static_checks()
    print()
    if _failures:
        print(f"FAIL: {len(_failures)} check(s) failed")
        return 1
    print("PASS: all Phase 233 checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
