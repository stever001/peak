#!/usr/bin/env python3
"""Phase 234: authorizing work from a client's recorded proposal acceptance (offline; temporary SQLite).

Proves:

1. **Acceptance alone authorizes nothing.** With an acceptance recorded, no phase changes and work
   is not authorized; work state is derived from persisted authorization records.
2. **Refusals.** Logged out, a consultant who is not the Lead or an Admin, a wrong package hash, an
   unknown acceptance, no confirmation, an item outside the accepted proposal, an item not accepted
   on the roadmap (never accepted for the consultant), a phase already authorized outside the
   proposal and a stale phase are refused; nothing is written.
3. **Valid authorization and provenance.** The Lead authorizes an item with no phase (a planned
   phase is created, then authorized) and an Admin authorizes an item with a planned phase (reused,
   not duplicated). Each record binds the exact acceptance record, version, release package,
   release, both hashes, roadmap item and phase; the phase carries the existing authorization
   columns; no task is generated. An exact replay writes nothing; a second authorization of the
   same item is refused.
4. **History.** An acceptance correction, a void and a revised, re-released proposal leave earlier
   authorizations and their phases unchanged, flag them for review, and refuse further
   authorization against an acceptance no longer in force or of an earlier release. Rows are
   immutable.
5. **Existing authorization is unchanged.** Creating and authorizing a phase by hand still works,
   for the Lead or an Admin only.
6. **Schema and boundaries.** Migration 031 adds only the append-only table; the verifier pin stays
   at 030; the act takes the engagement lock first; the panel derives its status from records.
"""

from __future__ import annotations

import os
import re
import sqlite3
import sys
import tempfile
from datetime import date

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TESTS = os.path.join(REPO_ROOT, "tests")
for p in (REPO_ROOT, TESTS):
    if p not in sys.path:
        sys.path.insert(0, p)

import validate_phase220_guided_evidence_capture as p220  # noqa: E402  (shared fixtures)
import validate_phase230_draft_commercial_proposal_foundation as p230  # noqa: E402

read, code, alembic = p220.read, p220.code, p220.alembic
TABLE = "proposal_work_authorizations"
REVISION, PREVIOUS = "031_proposal_work_authorizations", "030_proposal_acceptances"
FIXED = {"pricing_method": "fixed_fee", "fixed_fee": "12500",
         "payment_terms": "50% at the start, 50% on delivery of the handover notes."}
TODAY = date.today().isoformat()
BASIS = "Client accepted proposal package 1 (signed agreement AGR-2026-14)."
_failures = []


def check(label, ok):
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    if not ok:
        _failures.append(label)


def schema_checks(tmp):
    print("\n[0. migration 031]")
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
    check("031 applies on 030 and creates only proposal_work_authorizations, altering no table",
          up.returncode == 0 and set(after) - set(before) == {TABLE}
          and all(after[t] == before[t] for t in before))
    uniques = [u["column_names"] for u in sa.inspect(engine).get_unique_constraints(TABLE)]
    check("a roadmap item and a phase are each authorized from a proposal at most once",
          ["roadmap_item_id"] in uniques and ["phase_id"] in uniques)
    engine.dispose()
    check("downgrade removes only that table",
          alembic(db, "downgrade", PREVIOUS).returncode == 0 and columns() == before)
    src = read(f"alembic/versions/{REVISION}.py")
    body = src.split('"""', 2)[2].lower()
    check("the migration writes no data and revises 030",
          "insert" not in body and "execute(" not in body
          and f'down_revision = "{PREVIOUS}"' in src)
    from _schema_history import verifier_head_at_or_after
    check("the production verifier pin is at or after 031 (moved only after it was applied)",
          verifier_head_at_or_after(REPO_ROOT, read("tools/production_mysql_collation_verify.py"),
                                    REVISION))
    check("one create-only allowlist action; append-only (no UPDATE grant)",
          [a for (t, a) in allowlist.WORKSPACE_WRITE_COLUMNS if t == TABLE]
          == ["create_proposal_work_authorization"]
          and rp.RUNTIME_TABLE_PERSISTENCE[TABLE] == rp.APPEND_ONLY)


def app_checks(tmp):
    from sqlalchemy import update as sa_update

    from peak import accounts
    from peak.db.models import ProposalWorkAuthorization

    app, factory, _, client, db = p220._setup(tmp)
    accounts.create_consultant(factory, name="Dan Other", email="dan@example.com",
                               role="consultant", password=p220.PASSWORD)
    lee, cam, dan, anon = client("lee"), client("cam"), client("dan"), client()
    lee_id = lee.get("/auth/me").json()["consultant"]["id"]
    cam_id = cam.get("/auth/me").json()["consultant"]["id"]
    _, seed = p220._phase(lee, "Alpha")
    eid = seed["engagement_id"]
    assert lee.patch(f"/engagements/{eid}", json={"assigned_consultant_id": cam_id}).status_code == 200

    def q(sql, *args):
        con = sqlite3.connect(db)
        out = con.execute(sql, args).fetchall()
        con.close()
        return out

    def rows(table):
        return q(f"SELECT * FROM {table} ORDER BY id")

    def count():
        return q(f"SELECT COUNT(*) FROM {TABLE}")[0][0]

    def new_item(title, accept=True):
        r = lee.post(f"/engagements/{eid}/roadmap-items", json={**p230.WORK, "title": title})
        iid = r.json()["roadmap_item"]["id"]
        if accept:
            d = cam.post(f"/roadmap-items/{iid}/decision",
                         json={"status": "accepted", "note": "Agreed in the roadmap review."})
            assert d.status_code == 200, d.text
        return iid

    def phase_of(iid):
        return q("SELECT id, status, authorization_basis, authorized_by_consultant_id "
                 "FROM engagement_phases WHERE roadmap_item_id = ?", iid)

    a_item = new_item("Dock receipt logging pilot")            # accepted, no phase yet
    b_item = new_item("Cycle count routine")                   # accepted, planned phase
    c_item = new_item("Returns triage", accept=False)          # only proposed
    d_item = new_item("Putaway labels")                        # accepted, phase authorized by hand
    e_item = new_item("Not in the proposal")                   # accepted, not proposed
    b_phase = cam.post(f"/engagements/{eid}/phases", json={"roadmap_item_id": b_item}
                       ).json()["phase"]["id"]
    d_phase = cam.post(f"/engagements/{eid}/phases", json={"roadmap_item_id": d_item}
                       ).json()["phase"]["id"]
    manual = cam.post(f"/phases/{d_phase}/authorization",
                      json={"authorization_basis": "Agreed separately by e-mail"})

    prop = cam.post(f"/engagements/{eid}/proposals",
                    json={**p230.DRAFT, "roadmap_item_ids": [a_item, b_item, c_item, d_item],
                          "commercial_terms": FIXED}).json()["proposal"]
    pid = prop["id"]

    def fix(p):
        return cam.post(f"/proposals/{p['id']}/versions",
                        json={"draft_id": p["draft"]["id"]}).json()["version"]

    def release(version):
        pkg = cam.post(f"/proposals/{pid}/packages",
                       json={"artifact_version_id": version["id"]}).json()["package"]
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

    def accept(action, pkg, current, **kw):
        body = {"action": action, "release_package_id": pkg["id"], "package_hash": pkg["package_hash"],
                "current_acceptance_id": current}
        if action != "void":
            body.update({"accepted_by_name": "Jordan Client",
                         "accepted_by_capacity": "Operations Director", "accepted_on": TODAY,
                         "acceptance_method": "signed_agreement",
                         "supporting_reference": "AGR-2026-14"})
        body.update(kw)
        r = cam.post(f"/proposals/{pid}/acceptance", json=body)
        assert r.status_code == 200, r.text
        return r.json()["acceptance"]

    def work(c=cam):
        return c.get(f"/proposals/{pid}/work-authorization").json()["work"]

    def authorize(c, acc_id, pkg_hash, item, phase_id, **kw):
        body = {"acceptance_id": acc_id, "package_hash": pkg_hash, "roadmap_item_id": item,
                "phase_id": phase_id, "authorization_basis": BASIS,
                "authorization_reference": "AGR-2026-14", "confirm": True, **kw}
        return c.post(f"/proposals/{pid}/work-authorization", json=body)

    v1 = fix(prop)
    p1 = release(v1)
    tasks_before = rows("phase_tasks")

    # ------------------------------------------------------------------ 1. acceptance alone
    print("\n[1. acceptance alone authorizes nothing]")
    w = work()
    check("before acceptance: nothing can be authorized and the reason is given",
          w["can_authorize"] is False and w["acceptance"] is None
          and "No client acceptance" in w["blockers"][0]
          and [i["roadmap_item_id"] for i in w["items"]] == [a_item, b_item, c_item, d_item]
          and not any(i["can_authorize"] for i in w["items"])
          and w["status"]["work_authorized"] is False)
    phases_before = rows("engagement_phases")
    acc = accept("accept", p1, None)
    rec = acc["acceptance"]
    check("recording acceptance changes no phase and reports no authorized work",
          rows("engagement_phases") == phases_before and acc["status"]["work_authorized"] is False
          and acc["status"]["authorized_phase_count"] == 0
          and cam.get(f"/proposals/{pid}/packages").json()["review"]["authorized_work"] is False)
    w = work()
    by = {i["roadmap_item_id"]: i for i in w["items"]}
    check("after acceptance: eligible items are offered and each blocker is shown",
          w["can_authorize"] is True and w["acceptance"]["id"] == rec["id"]
          and by[a_item]["can_authorize"] and by[a_item]["phase"] is None
          and by[b_item]["can_authorize"] and by[b_item]["phase"]["status"] == "planned"
          and not by[c_item]["can_authorize"] and "Accept this roadmap item" in by[c_item]["blockers"][0]
          and not by[d_item]["can_authorize"] and "already authorized" in by[d_item]["blockers"][0])
    check("a consultant who is not the Lead sees the items but may not authorize",
          work(dan)["actor_may_authorize"] is False
          and not any(i["can_authorize"] for i in work(dan)["items"]))

    # ------------------------------------------------------------------ 2. refusals
    print("\n[2. refusals write nothing]")
    h = rec["package_hash"]
    r_dan = authorize(dan, rec["id"], h, a_item, None)
    check("logged out 401; a consultant who is not the Lead or an Admin 403",
          anon.post(f"/proposals/{pid}/work-authorization", json={}).status_code == 401
          and anon.get(f"/proposals/{pid}/work-authorization").status_code == 401
          and r_dan.status_code == 403 and code(r_dan) == "lead_or_admin_required")
    check("no confirmation, a wrong hash or an unknown acceptance: refused",
          code(authorize(cam, rec["id"], h, a_item, None, confirm=False)) == "confirmation_required"
          and code(authorize(cam, rec["id"], "0" * 64, a_item, None)) == "hash_mismatch"
          and code(authorize(cam, "pacc_unknown", h, a_item, None)) == "invalid_field"
          and code(authorize(cam, rec["id"], h, a_item, None, authorization_basis=" "))
          == "invalid_field")
    check("an item outside the accepted proposal is refused",
          code(authorize(cam, rec["id"], h, e_item, None)) == "roadmap_item_not_in_proposal")
    check("an item only proposed is refused and is not accepted on the consultant's behalf",
          code(authorize(cam, rec["id"], h, c_item, None)) == "roadmap_item_not_accepted"
          and q("SELECT status FROM roadmap_items WHERE id = ?", c_item) == [("proposed",)])
    check("a phase already authorized outside the proposal is a conflict, not re-authorized",
          manual.status_code == 200
          and code(authorize(cam, rec["id"], h, d_item, d_phase)) == "phase_already_authorized"
          and phase_of(d_item)[0][2] == "Agreed separately by e-mail")
    check("a stale view of the item's phase is refused",
          code(authorize(cam, rec["id"], h, b_item, None)) == "phase_changed"
          and code(authorize(cam, rec["id"], h, a_item, "ephase_x")) == "phase_changed")
    check("no refusal wrote anything", count() == 0 and rows("engagement_phases") == phases_before)

    # ------------------------------------------------------------------ 3. valid
    print("\n[3. valid authorization, provenance and replay]")
    r = authorize(cam, rec["id"], h, a_item, None)
    w = r.json()["work"]
    link = w["history"][0]
    a_phase = phase_of(a_item)
    check("the Lead authorizes an item with no phase: one planned phase is created and authorized",
          r.status_code == 200 and w["recorded"] is True and len(a_phase) == 1
          and a_phase[0][1:] == ("authorized", BASIS, cam_id)
          and link["phase_id"] == a_phase[0][0] and link["phase_reused"] is False)
    check("the record binds the exact acceptance, version, package, release, hashes and item",
          link["acceptance_id"] == rec["id"] and link["acceptance_record_number"] == 1
          and link["artifact_version_id"] == v1["id"] and link["release_package_id"] == p1["id"]
          and link["release_id"] == p1["release"]["id"] and link["package_hash"] == p1["package_hash"]
          and link["content_hash"] == v1["content_hash"] and link["roadmap_item_id"] == a_item
          and link["authorized_by"]["id"] == cam_id and link["needs_review"] is False
          and q(f"SELECT acceptance_id, release_package_id, roadmap_item_id FROM {TABLE}")
          == [(rec["id"], p1["id"], a_item)])
    check("no task is generated", rows("phase_tasks") == tasks_before)
    rep = authorize(cam, rec["id"], h, a_item, None)
    check("an exact replay writes nothing",
          rep.status_code == 200 and rep.json()["work"]["recorded"] is False and count() == 1)
    check("authorizing the same item again is refused",
          code(authorize(cam, rec["id"], h, a_item, a_phase[0][0], authorization_basis="Again"))
          == "work_already_authorized" and count() == 1)
    r = authorize(lee, rec["id"], h, b_item, b_phase)
    b_link = next(x for x in r.json()["work"]["history"] if x["roadmap_item_id"] == b_item)
    check("an Admin authorizes an item with a planned phase: it is reused, not duplicated",
          r.status_code == 200 and b_link["phase_id"] == b_phase and b_link["phase_reused"] is True
          and phase_of(b_item) == [(b_phase, "authorized", BASIS, lee_id)])
    acc_state = cam.get(f"/proposals/{pid}/acceptance").json()["acceptance"]
    check("work authorization is derived from the records",
          acc_state["status"]["work_authorized"] is True
          and acc_state["status"]["authorized_phase_count"] == 2
          and cam.get(f"/proposals/{pid}/packages").json()["review"]["authorized_work"] is True
          and {i["roadmap_item_id"]: i["blockers"] for i in work()["items"]}[a_item][0]
          .startswith("Work for this item is already authorized from this proposal"))

    # ------------------------------------------------------------------ 4. history
    print("\n[4. corrections, voids and revisions do not rewrite authorized work]")
    links_before = rows(TABLE)
    authorized = rows("engagement_phases")
    corr = accept("correct", p1, rec["id"], reason="The capacity was recorded wrongly.",
                  accepted_by_capacity="Chief Operating Officer")["acceptance"]
    w = work()
    check("after a correction, earlier authorizations are unchanged and flagged for review",
          rows(TABLE) == links_before and rows("engagement_phases") == authorized
          and all(x["needs_review"] and "corrected" in x["review_reasons"][0] for x in w["history"])
          and w["status"]["authorizations_for_superseded_acceptance"] == 2)
    assert cam.post(f"/roadmap-items/{c_item}/decision",
                    json={"status": "accepted", "note": "Agreed now."}).status_code == 200
    check("further work needs the current acceptance record: the corrected one is refused",
          code(authorize(cam, rec["id"], h, c_item, None)) == "acceptance_changed"
          and authorize(cam, corr["id"], h, c_item, None).status_code == 200 and count() == 3)
    vd = accept("void", p1, corr["id"], reason="Recorded against the wrong contact.")
    w = work()
    check("after a void, nothing more can be authorized and nothing is cancelled",
          code(authorize(cam, corr["id"], h, e_item, None)) == "acceptance_voided"
          and w["can_authorize"] is False and "voided" in w["blockers"][0]
          and all(p[1] == "authorized" for p in phase_of(a_item) + phase_of(b_item) + phase_of(c_item))
          and all("voided" in x["review_reasons"][0] for x in w["history"]) and count() == 3)
    again = accept("accept", p1, vd["current_acceptance_id"])["acceptance"]
    prop = cam.get(f"/proposals/{pid}").json()["proposal"]
    prop = cam.post(f"/proposals/{pid}/drafts",
                    json={**p230.DRAFT, "roadmap_item_ids": [a_item, b_item, c_item, d_item],
                          "base_draft_id": prop["draft"]["id"],
                          "commercial_terms": {**FIXED, "fixed_fee": "13000"}}).json()["proposal"]
    p2 = release(fix(prop))
    w = work()
    check("after a revised proposal is released, the earlier acceptance cannot authorize more work",
          code(authorize(cam, again["id"], again["package_hash"], d_item, d_phase))
          == "acceptance_not_current_release"
          and w["can_authorize"] is False and "earlier release" in w["blockers"][0]
          and any("revised" in reason for x in w["history"] for reason in x["review_reasons"]))
    new = accept("accept", p2, again["id"])["acceptance"]
    w = work()
    check("a new acceptance of the new release offers nothing already authorized",
          w["can_authorize"] is True and w["acceptance"]["id"] == new["id"]
          and not any(i["can_authorize"] for i in w["items"]))
    check("every earlier authorization record is exactly as written",
          [r for r in rows(TABLE) if r in links_before] == links_before and count() == 3)
    immutable = []
    with factory() as s:
        row = s.get(ProposalWorkAuthorization, link["id"])
        for act in (lambda: setattr(row, "authorization_basis", "x") or s.flush(),
                    lambda: s.delete(row) or s.flush(),
                    lambda: s.execute(sa_update(ProposalWorkAuthorization).values(phase_id="x"))):
            try:
                act()
                immutable.append(False)
            except PermissionError:
                immutable.append(True)
            s.rollback()
            row = s.get(ProposalWorkAuthorization, link["id"])
    check("authorization records cannot be updated or deleted", immutable == [True, True, True])

    # ------------------------------------------------------------------ 5. existing workflow
    print("\n[5. existing phase authorization is unchanged]")
    manual_phase = cam.post(f"/engagements/{eid}/phases",
                            json={"title": "Ad hoc review", "scope_summary": "A short review",
                                  "origin_note": "Requested separately"}).json()["phase"]["id"]
    check("a phase made by hand is authorized by hand, by the Lead or an Admin only",
          code(dan.post(f"/phases/{manual_phase}/authorization",
                        json={"authorization_basis": "x"})) == "lead_or_admin_required"
          and cam.post(f"/phases/{manual_phase}/authorization",
                       json={"authorization_basis": "Agreed by e-mail"}).status_code == 200
          and count() == 3 and rows("phase_tasks") == tasks_before)


def static_checks():
    print("\n[6. lock, interface and boundaries]")
    src = read("peak/workspace/proposal_work.py")
    body = re.search(r"^def authorize_work\(.*?(?=^def |\Z)", src, re.M | re.S).group(0)
    check("the act takes the engagement row lock as the first statement of its transaction",
          re.search(r"session\.rollback\(\)\n(?:\s*#.*\n)*\s*session\.execute\(select\(Engagement\.id\)"
                    r"\.where\(Engagement\.id == engagement_id\)\s*\.with_for_update\(\)\)", body)
          is not None)
    shared = re.search(r"^def record_authorization\(.*?(?=^def |\Z)",
                       read("peak/workspace/engagement_phases.py"), re.M | re.S).group(0)
    check("it writes only a phase and the authorization record, authorizing through the one "
          "planned-only phase update that manual authorization uses",
          re.findall(r"session\.add\((\w+)", body) == ["phase", "ProposalWorkAuthorization"]
          and "engagement_phases.record_authorization(session, phase.id, auth) != 1" in body
          and not re.search(r"(?<!with_for_)update\(|delete\(", body)
          and 'EngagementPhase.status == "planned"' in shared
          and "record_authorization(session, phase.id, values)"
          in read("peak/workspace/engagement_phases.py")
          and "PhaseTask" not in src and not re.search(r"anthropic|openai|\bllm\b", src, re.I))
    panel = read("web/components/proposal-acceptance-panel.tsx")
    work_panel = read("web/components/proposal-work-panel.tsx")
    check("the acceptance panel derives Work authorized from records",
          'value="No"' not in panel and "work_authorized" in panel)
    check("the work panel shows items, phases, blockers, the deliberate act and history",
          all(s in work_panel for s in ("Authorize this work", "blockers", "phase", "history",
                                        "needs_review", "separate_act_text")))
    check("the Phase 234 target is in make validate",
          re.search(r"^validate: .*\bvalidate-phase234\b", read("Makefile"), re.M) is not None)


def main() -> int:
    print("Phase 234: accepted proposal work authorization")
    with tempfile.TemporaryDirectory() as tmp:
        schema_checks(tmp)
        app_checks(tmp)
        static_checks()
    print()
    if _failures:
        print(f"FAIL: {len(_failures)} check(s) failed")
        return 1
    print("PASS: all Phase 234 checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
