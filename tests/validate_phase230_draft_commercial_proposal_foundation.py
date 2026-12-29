#!/usr/bin/env python3
"""Phase 230 — draft commercial proposal foundation (offline; temporary SQLite and store only).

Proves:

1. **Schema.** Migration 029 creates exactly one append-only table, ``proposal_drafts``, alters
   nothing and writes no data; downgrade removes it. Create-only in the allowlist, ``append_only``
   at runtime (no UPDATE grant), ORM update/delete refused. A proposal is an ``artifacts`` row of
   type ``proposal``; versions are ordinary ``artifact_versions`` rows. No suitability is stored.
   The verifier pin is 029, moved only after 029 was applied to production.
2. **Creation and authority.** Logged out refused; any signed-in consultant creates a proposal from
   suitable roadmap items (manual, Peak Method and recommendation-linked; proposed or accepted).
   Refused: cross-engagement, unknown and duplicate items, deferred, declined, superseded and
   stale-source items, a retired or non-workspace engagement, audit framing, commercial terms.
3. **Persistence and versioning.** A saved draft is retrieved and revised; ordinary saves create no
   version; a stale base draft is refused; an identical save or creation writes nothing. Fixing a
   version needs the current draft, a title and scope; it creates one immutable snapshot that
   reconstructs exactly; the identical request creates no second version.
4. **Source validity.** Superseded, deferred, declined and recommendation-stale sources are
   identified (derived), never substituted; the draft needs reassessment and cannot be fixed until
   the consultant removes or replaces the item; earlier versions are never rewritten.
5. **Governance.** No approval, release, package, rendition, client view or publication for a
   proposal: even a package row forged onto a proposal is refused by every Phase 213 path.
6. **Preservation.** Roadmap statuses, phases, tasks, authorizations, recommendations, the Final
   Report, its hashes, versions, packages and approvals are unchanged; reads write nothing; the
   Final Report path still approves and releases.
7. **Static.** No model client; no pricing generated; no new dependency or account role; web labels.

Exit status: 0 all checks passed; 1 a check failed.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
import sys
import tempfile

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TESTS = os.path.join(REPO_ROOT, "tests")
for p in (REPO_ROOT, TESTS):
    if p not in sys.path:
        sys.path.insert(0, p)

import validate_phase220_guided_evidence_capture as p220  # noqa: E402  (shared fixtures)
import validate_phase223_phase_work_record as p223  # noqa: E402
import validate_phase228_consultant_authored_recommendations as p228  # noqa: E402

REVISION = "029_proposal_drafts"
PREVIOUS = "028_roadmap_item_recommendation_source"
TABLE = "proposal_drafts"
LABEL = "Internal draft — Not approved for client delivery"
WORDS = p228.WORDS
WORK = {"title": "Dock receipt logging pilot",
        "problem_framing": "Receipts post a day late because the dock log is kept on paper.",
        "rationale": "Late receipts leave stock unavailable to pick for a day.",
        "expected_outcome": "Receipts post the same shift on the pilot dock."}
DRAFT = {"title": "Receiving improvement proposal",
         "business_objectives": "Make received stock available to pick on the day it arrives.",
         "problem_or_opportunity": "Receipts are recorded late, so stock sits unavailable.",
         "rationale": "Discovery found the delay at the dock log.",
         "scope_of_services": "Work with the receiving team to pilot same-shift receipt logging.",
         "expected_outcomes": "Receipts recorded within the shift on the pilot dock.",
         "deliverables": ["Pilot receiving procedure", "Handover notes for the dock lead"],
         "exclusions": ["Changes to the warehouse management system configuration"],
         "assumptions": ["The pilot dock has working handheld scanners"],
         "client_dependencies": ["Dock lead available two hours per week"]}
_failures = []


def check(label, ok):
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    if not ok:
        _failures.append(label)


read, code, alembic = p220.read, p220.code, p220.alembic


# --------------------------------------------------------------------------- 1. schema


def schema_checks(tmp):
    print("\n[1. schema: one append-only table; proposals reuse the artifact tables]")
    import sqlalchemy as sa

    from peak.db import models as m
    from peak.persistence import allowlist, runtime_persistence as rp
    from peak.workspace import artifacts

    db = os.path.join(tmp, "schema.sqlite3")
    alembic(db, "upgrade", PREVIOUS).check_returncode()
    engine = sa.create_engine(f"sqlite:///{db}")

    def columns():
        insp = sa.inspect(engine)
        return {t: sorted(c["name"] for c in insp.get_columns(t)) for t in insp.get_table_names()}

    before = columns()
    up = alembic(db, "upgrade", REVISION)
    after = columns()
    check("029 applies cleanly on top of 028", up.returncode == 0)
    check("upgrade creates exactly proposal_drafts and alters no existing table",
          set(after) - set(before) == {TABLE}
          and all(after[t] == before[t] for t in before))
    insp = sa.inspect(engine)
    uniques = [u["column_names"] for u in insp.get_unique_constraints(TABLE)]
    check("draft numbers are unique per proposal (two saves cannot both become current)",
          ["artifact_id", "draft_number"] in uniques)
    con = sqlite3.connect(db)
    rows = con.execute(f"SELECT COUNT(*) FROM {TABLE}").fetchone()[0]
    con.close()
    check("the new table is empty", rows == 0)
    engine.dispose()
    down = alembic(db, "downgrade", PREVIOUS)
    check("downgrade removes only that table", down.returncode == 0 and columns() == before)
    src = read(f"alembic/versions/{REVISION}.py")
    body = src.split('"""', 2)[2].lower()
    check("the migration writes no data", "insert" not in body and "execute(" not in body)
    check("029 revises 028", f'down_revision = "{PREVIOUS}"' in src)
    check("029 is the only migration after 028 except Phase 233's 030, Phase 234's 031 and "
          "Phase 236's 032",
          sorted(v for v in os.listdir(os.path.join(REPO_ROOT, "alembic/versions"))
                 if v.endswith(".py") and v[:3] > "028") == [f"{REVISION}.py",
                                                             "030_proposal_acceptances.py",
                                                             "031_proposal_work_authorizations.py",
                                                             "032_consultant_credential_recovery.py"])
    from _schema_history import verifier_head_at_or_after

    check("the production verifier pin is 029 or a later applied head (030 since Phase 233)",
          verifier_head_at_or_after(REPO_ROOT, read("tools/production_mysql_collation_verify.py"),
                                    REVISION))
    actions = [a for (t, a) in allowlist.WORKSPACE_WRITE_COLUMNS if t == TABLE]
    check("the allowlist has one create-only action for it", actions == ["create_proposal_draft"])
    check("runtime classification is append_only (no UPDATE grant)",
          rp.RUNTIME_TABLE_PERSISTENCE.get(TABLE) == rp.APPEND_ONLY
          and TABLE not in rp.update_eligible_tables() and rp.policy_problems() == [])
    check("artifacts and artifact_versions gain no action and stay append_only",
          sorted(a for (t, a) in allowlist.WORKSPACE_WRITE_COLUMNS
                 if t in ("artifacts", "artifact_versions"))
          == ["create_artifact", "create_artifact_version"]
          and rp.RUNTIME_TABLE_PERSISTENCE["artifacts"] == rp.APPEND_ONLY
          and rp.RUNTIME_TABLE_PERSISTENCE["artifact_versions"] == rp.APPEND_ONLY)
    # Phase 232 made a proposal releasable, but only through a complete priced version; a draft
    # proposal as built here (unpriced) is still refused by every package path (checked below).
    check("proposal is an artifact type; the Final Report and (Phase 232) the proposal are releasable",
          artifacts.ARTIFACT_TYPES == ("final_report", "proposal")
          and artifacts.RELEASABLE_ARTIFACT_TYPES == ("final_report", "proposal"))
    cols = set(m.ProposalDraft.__table__.c.keys())
    check("no suitability, validity, status, price or approval column is stored",
          not any(re.search(r"suitab|valid|eligib|stale|price|fee|amount|approv|release|status$", c)
                  for c in cols - {"review_status", "lifecycle_status"}))
    check("the model is in ALL_MODELS", m.ProposalDraft in m.ALL_MODELS)


# --------------------------------------------------------------------------- 2-6. the app


def app_checks(tmp):
    print("\n[2-6. in the app]")
    from peak.persistence.allowlist import is_allowed_workspace_write
    from peak.workspace import approvals, artifacts, proposals as pr
    from peak.workspace.service import WorkspaceError

    app, factory, store, client, db = p220._setup(tmp)
    lee, cam, anon = client("lee"), client("cam"), client()
    cam_id = cam.get("/auth/me").json()["consultant"]["id"]
    pid, phase = p220._phase(lee, "Alpha")
    eid = phase["engagement_id"]
    task = phase["tasks"][0]
    text = "Receipts are keyed a day late because the dock log is on paper."
    oid = cam.post(f"/tasks/{task['id']}/observations",
                   json={"observation_text": text, "basis": "observed"}).json()["observation"]["id"]
    assert lee.patch(f"/engagements/{eid}", json={"assigned_consultant_id": cam_id}).status_code == 200

    def q(sql, *args):
        con = sqlite3.connect(db)
        out = con.execute(sql, args).fetchall()
        con.close()
        return out

    def table(name):
        return q(f"SELECT * FROM {name} ORDER BY id")

    def assessment():
        return cam.get(f"/engagements/{eid}/assessment").json()

    def review():
        s = cam.get(f"/observations/{oid}/lead-review").json()["lead_review"]
        return cam.post(f"/observations/{oid}/lead-review", json={
            "decision": "approve_internal", "reliability": "medium",
            "statement_hash": s["statement_hash"],
            "current_review_id": s["history"][0]["review_id"] if s["history"] else None})

    def recommend(words=WORDS, action="author"):
        s = next(x for x in assessment()["assessment"]["recommendation_supports"]
                 if x["subject_id"] == oid)
        r = cam.post(f"/engagements/{eid}/recommendations", json={
            "subject_kind": "observation", "subject_id": oid, "action": action,
            "recommendation_text": words if action == "author" else None,
            "support_hash": s["support_hash"], "current_revision_id": s["current_revision_id"]})
        assert r.status_code == 200, r.text
        return r.json()["recommendation"]["history"][0]["revision_id"]

    def roadmap_item(c=lee, engagement=None, **kw):
        r = c.post(f"/engagements/{engagement or eid}/roadmap-items", json={**WORK, **kw})
        assert r.status_code == 201, r.text
        return r.json()["roadmap_item"]["id"]

    def decide(item_id, status):
        r = cam.post(f"/roadmap-items/{item_id}/decision", json={"status": status})
        assert r.status_code == 200, r.text

    def create(c=cam, engagement=None, **kw):
        return c.post(f"/engagements/{engagement or eid}/proposals", json={**DRAFT, **kw})

    def get(prop_id, c=cam):
        return c.get(f"/proposals/{prop_id}").json()["proposal"]

    def save(prop_id, base, c=cam, **kw):
        return c.post(f"/proposals/{prop_id}/drafts", json={**DRAFT, "base_draft_id": base, **kw})

    def fix(prop_id, draft_id, c=cam):
        return c.post(f"/proposals/{prop_id}/versions", json={"draft_id": draft_id})

    def report_state():
        rep = cam.get(f"/engagements/{eid}/final-report").json()
        pk = lee.get(f"/engagements/{eid}/final-report/packages").json()["review"]
        return rep, pk

    def final_rows():
        return {t: table(t) for t in ("artifact_release_packages", "artifact_renditions",
                                      "artifact_approvals", "artifact_final_approver_designations",
                                      "artifact_releases")} | {
            "final_versions": q("SELECT v.* FROM artifact_versions v JOIN artifacts a "
                                "ON a.id = v.artifact_id WHERE a.artifact_type = 'final_report' "
                                "ORDER BY v.id")}

    # Roadmap sources: manual, Peak Method, and from a current consultant recommendation.
    assert review().status_code == 200
    r1 = recommend()
    manual = roadmap_item(title="Manual receiving work")
    method = lee.post(f"/engagements/{eid}/roadmap-items",
                      json={"template_key": "receiving_accuracy", "source_observation_ids": [oid]}
                      ).json()["roadmap_item"]["id"]
    linked = roadmap_item(source_recommendation_revision_id=r1, title="Dock scanner pilot")
    accepted = roadmap_item(title="Accepted cycle count work")
    decide(accepted, "accepted")
    deferred = roadmap_item(title="Deferred work")
    decide(deferred, "deferred")
    declined = roadmap_item(title="Declined work")
    decide(declined, "declined")
    old = roadmap_item(title="Work to be revised")
    revised = cam.post(f"/roadmap-items/{old}/revision", json={"title": "Revised work"}
                       ).json()["roadmap_item"]["id"]
    _, phase_b = p220._phase(lee, "Beta")
    other_eng = phase_b["engagement_id"]
    foreign = roadmap_item(engagement=other_eng, title="Other engagement work")

    # A Final Report package with a Lead approval exists before any proposal.
    pkg = lee.post(f"/engagements/{eid}/final-report/packages", json={}).json()["package"]
    lead = cam.post(f"/release-packages/{pkg['id']}/lead-approval", json={
        "decision": "approved", "package_hash": pkg["package_hash"], "reviewed_rendition": "web"})
    assert lead.status_code == 200, lead.text
    report_before, finals_before = report_state(), final_rows()
    roadmap_before = q("SELECT id, status, status_note, decided_by_consultant_id, decided_at "
                       "FROM roadmap_items ORDER BY id")
    phases_before, tasks_before = table("engagement_phases"), table("phase_tasks")
    revisions_before = table("consultant_recommendation_revisions")
    readiness = cam.get(f"/phases/{pid}/readiness").json()
    engagement_before = q("SELECT * FROM engagements WHERE id = ?", eid)
    supports_before = assessment()["assessment"]["recommendation_supports"]

    # 2. Creation and authority.
    check("logged out: list, create, read, save and version are refused (401)",
          anon.get(f"/engagements/{eid}/proposals").status_code == 401
          and create(anon, roadmap_item_ids=[manual]).status_code == 401
          and anon.get("/proposals/x").status_code == 401
          and anon.post("/proposals/x/drafts", json={"base_draft_id": "x"}).status_code == 401
          and anon.post("/proposals/x/versions", json={"draft_id": "x"}).status_code == 401
          and anon.get("/proposal-versions/x").status_code == 401)
    listing = cam.get(f"/engagements/{eid}/proposals").json()["proposals"]
    offered = {i["roadmap_item_id"] for i in listing["eligible_roadmap_items"]}
    check("selectable items: live proposed and accepted items with a current source only",
          offered == {manual, method, linked, accepted, revised})
    check("a cross-engagement roadmap item is refused",
          code(create(roadmap_item_ids=[manual, foreign])) == "roadmap_item_not_found")
    check("an unknown roadmap item is refused",
          code(create(roadmap_item_ids=["rmi_missing"])) == "roadmap_item_not_found")
    check("a duplicate selection is refused",
          code(create(roadmap_item_ids=[manual, manual])) == "duplicate_roadmap_item")
    check("no selection is refused", code(create(roadmap_item_ids=[])) == "invalid_field")
    for item_id, why in ((deferred, "deferred"), (declined, "declined"), (old, "superseded")):
        check(f"a {why} roadmap item is refused",
              code(create(roadmap_item_ids=[item_id])) == "roadmap_item_not_eligible")
    check("an unknown engagement is 404",
          create(engagement="eng_missing", roadmap_item_ids=[manual]).status_code == 404)
    tc = lee.post("/clients", json={"organization_label": "Synthetic test client",
                                    "internal_test": True}).json()["client"]["id"]
    te = lee.post("/engagements", json={"client_id": tc, "engagement_label": "Retired test",
                                        "internal_test": True, "internal_test_confirmed": True}
                  ).json()["engagement"]["id"]
    te_item = roadmap_item(engagement=te, title="Test work")
    assert lee.post(f"/engagements/{te}/internal-test-deletion",
                    json={"confirm_engagement_label": "Retired test"}).status_code == 200
    check("a retired engagement accepts no proposal",
          code(create(engagement=te, roadmap_item_ids=[te_item])) == "engagement_deleted")
    check("advisory boundary: audit or compliance framing refused",
          code(create(roadmap_item_ids=[manual], scope_of_services="A compliance audit of receiving"))
          == "advisory_boundary"
          and code(create(roadmap_item_ids=[manual], deliverables=["Certification report"]))
          == "advisory_boundary")
    # Phase 231 gave fees and payment terms their own structured fields; the framing still refuses
    # them (commercial_terms_in_framing), and guaranteed results are refused everywhere.
    check("commercial terms are refused in the framing: rates, fees, payment terms, guarantees",
          all(code(create(roadmap_item_ids=[manual], **kw)) == "commercial_terms_in_framing"
              for kw in ({"scope_of_services": "Two consultants at an hourly rate of 200"},
                         {"assumptions": ["A fixed fee is agreed"]},
                         {"client_dependencies": ["Payment terms of 30 days"]}))
          and code(create(roadmap_item_ids=[manual],
                          expected_outcomes="Guaranteed 20% fewer late receipts"))
          == "guaranteed_results")
    check("ordinary business words about price and cost stay allowed (validation only)",
          pr.normalize_draft({**DRAFT, "roadmap_item_ids": [manual],
                              "problem_or_opportunity": "Price changes and invoice matching lag"})
          ["problem_or_opportunity"].startswith("Price"))
    check("unknown fields (a price, a status, an author) are refused at the API",
          all(create(roadmap_item_ids=[manual], **{k: "x"}).status_code == 422
              for k in ("price", "fee", "status", "approved_for_client", "author_consultant_id")))
    check("no proposal was written by any refusal",
          table(TABLE) == [] and q("SELECT COUNT(*) FROM artifacts WHERE artifact_type = 'proposal'")
          == [(0,)])

    created = create(roadmap_item_ids=[manual, linked, method, accepted])
    prop = created.json().get("proposal", {})
    pid_ = prop.get("id")
    check("an authorized consultant creates a proposal from manual, recommendation-linked, Peak "
          "Method and accepted items (201)",
          created.status_code == 201 and prop.get("created") is True
          and [s["roadmap_item_id"] for s in prop["sources"]] == [manual, linked, method, accepted]
          and all(s["suitable"] for s in prop["sources"]))
    check("it is an artifact of type proposal, under the client and engagement, by its author",
          q("SELECT artifact_type, client_id, engagement_id, created_by_consultant_id FROM "
            "artifacts WHERE id = ?", pid_)
          == [("proposal", phase["engagement_id"] and prop["client_id"], eid, cam_id)])
    check("it is labelled an internal draft, never client-facing, approved or releasable",
          prop["delivery_status_label"] == LABEL and prop["client_delivery"] is False
          and prop["approved_for_client"] is False and prop["releasable"] is False
          and prop["authorized_work"] is False)
    check("creation writes one draft save and no version",
          len(table(TABLE)) == 1 and prop["versions"] == []
          and q("SELECT COUNT(*) FROM artifact_versions WHERE artifact_id = ?", pid_) == [(0,)])
    rec_source = next(s for s in prop["sources"] if s["roadmap_item_id"] == linked)
    check("the recommendation-linked source shows its exact revision, in current use",
          rec_source["item"]["source_recommendation"]["revision_id"] == r1
          and rec_source["item"]["source_recommendation"]["recommendation_text"] == WORDS
          and rec_source["recommendation"]["current"] is True)
    pv = prop["preview"]
    check("the preview quotes persisted roadmap framing and keeps the consultant's framing apart",
          pv["selected_work"][0]["problem_framing"] == WORK["problem_framing"]
          and pv["proposed_scope"]["scope_of_services"] == DRAFT["scope_of_services"]
          and pv["business_context"]["business_objectives"] == DRAFT["business_objectives"]
          and pv["content_provenance"]["consultant_framing"] == ["title", "business_context",
                                                                 "proposed_scope"])
    check("the preview carries the fixed advisory, not-guaranteed and no-terms statements",
          any("not guaranteed" in s for s in pv["statements"])
          and any("no fees, pricing" in s for s in pv["statements"])
          and any("advisory" in s for s in pv["statements"]))
    replay = create(roadmap_item_ids=[manual, linked, method, accepted])
    check("an accidental duplicate creation returns the same proposal and writes nothing",
          replay.status_code == 201 and replay.json()["proposal"]["id"] == pid_
          and replay.json()["proposal"]["created"] is False and len(table(TABLE)) == 1)
    other_prop = create(c=lee, roadmap_item_ids=[manual], title="A second proposal")
    check("a deliberately different proposal is separate (any consultant may create one)",
          other_prop.status_code == 201 and other_prop.json()["proposal"]["id"] != pid_)

    # 3. Persistence and versioning.
    d1 = prop["draft"]["id"]
    snap = p223._snapshot(db)
    got = get(pid_)
    cam.get(f"/engagements/{eid}/proposals")
    check("reads write nothing", p223._snapshot(db) == snap)
    check("the saved working proposal is retrieved exactly",
          got["draft"]["content"] == {**DRAFT, "roadmap_item_ids": [manual, linked, method, accepted]})
    s2 = save(pid_, d1, roadmap_item_ids=[manual, linked, method],
              scope_of_services=DRAFT["scope_of_services"] + " Two dock shifts.")
    p2 = s2.json().get("proposal", {})
    check("a revision saves a new draft (dropping an item) and creates no version",
          s2.status_code == 200 and p2.get("saved") is True and p2["draft"]["draft_number"] == 2
          and p2["versions"] == []
          and q("SELECT COUNT(*) FROM artifact_versions WHERE artifact_id = ?", pid_) == [(0,)])
    check("the earlier save is kept unchanged as history",
          [d["draft_number"] for d in p2["drafts"]] == [2, 1]
          and json.loads(q(f"SELECT draft_content FROM {TABLE} WHERE id = ?", d1)[0][0])
          == {**DRAFT, "roadmap_item_ids": [manual, linked, method, accepted]})
    check("a stale edit (from the older draft) is refused, not overwritten",
          code(save(pid_, d1, title="Late edit", roadmap_item_ids=[manual])) == "proposal_changed"
          and len(q(f"SELECT id FROM {TABLE} WHERE artifact_id = ?", pid_)) == 2)
    d2 = p2["draft"]["id"]
    same = save(pid_, d2, roadmap_item_ids=[manual, linked, method],
                scope_of_services=DRAFT["scope_of_services"] + " Two dock shifts.")
    check("an identical save (double submit) writes nothing",
          same.json()["proposal"]["saved"] is False
          and len(q(f"SELECT id FROM {TABLE} WHERE artifact_id = ?", pid_)) == 2)
    check("an ineligible item cannot be added in a revision",
          code(save(pid_, d2, roadmap_item_ids=[manual, linked, method, deferred]))
          == "roadmap_item_not_eligible")
    with factory() as session:
        row = session.get(__import__("peak.db.models", fromlist=["ProposalDraft"]).ProposalDraft, d1)
        row.draft_number = 9
        try:
            session.commit()
            immutable = False
        except PermissionError:
            immutable = True
            session.rollback()
    check("a stored draft row cannot be updated through the ORM", immutable)

    check("fixing a version needs the current draft (a stale review is refused)",
          code(fix(pid_, d1)) == "proposal_changed")
    incomplete = create(roadmap_item_ids=[accepted], title="Scope to follow", scope_of_services=None)
    inc = incomplete.json()["proposal"]
    check("fixing a version needs the scope of services",
          code(fix(inc["id"], inc["draft"]["id"])) == "proposal_incomplete"
          and inc["can_fix_version"] is False)
    v1r = fix(pid_, d2)
    v1 = v1r.json().get("version", {})
    check("a deliberate fix creates one immutable version, versioned, internal",
          v1r.status_code == 200 and v1.get("created") is True and v1["version_number"] == 1
          and v1["version_status"] == "versioned" and v1["content_format"] == pr.CONTENT_FORMAT
          and v1["delivery_status_label"] == LABEL and v1["hash_verified"] is True)
    check("the version's provenance names the draft, the roadmap items and the recommendation",
          v1["source_references"]["proposal_draft_id"] == d2
          and v1["source_references"]["roadmap_item_ids"] == [manual, linked, method]
          and v1["source_references"]["recommendation_revision_ids"] == [r1]
          and v1["source_references"]["composer"] == pr.COMPOSER)
    check("the version holds the composed preview exactly (same hash as the live draft)",
          v1["content_hash"] == p2["preview_content_hash"] and v1["content"] == p2["preview"])
    again = fix(pid_, d2).json()["version"]
    check("an identical versioning request creates no duplicate version",
          again["created"] is False and again["id"] == v1["id"]
          and q("SELECT COUNT(*) FROM artifact_versions WHERE artifact_id = ?", pid_) == [(1,)])
    stored_v1 = q("SELECT content_canonical, content_hash FROM artifact_versions WHERE id = ?",
                  v1["id"])[0]

    check("creating, saving and versioning proposals left the Final Report and its stored "
          "packages exactly as they were (content hash unchanged)",
          report_state() == report_before
          and report_before[1]["draft_matches_latest"] is True)
    check("the assessment's recommendations are unchanged by proposal work",
          assessment()["assessment"]["recommendation_supports"] == supports_before)

    # 4. Source validity: a later revision of the recommendation makes the linked item stale.
    r2 = recommend(words=WORDS + " Train the dock lead first.")
    stale = get(pid_)
    src = next(s for s in stale["sources"] if s["roadmap_item_id"] == linked)
    check("an invalidated recommendation-linked source is identified (derived, with reason)",
          src["suitable"] is False and src["suitability"] == "recommendation_not_current"
          and src["recommendation"]["status"] == "superseded"
          and src["recommendation"]["subject_current_revision_id"] == r2)
    check("the proposal requires reassessment and cannot be fixed",
          stale["requires_reassessment"] is True and stale["can_fix_version"] is False
          and code(fix(pid_, stale["draft"]["id"])) == "proposal_requires_reassessment")
    check("the draft keeps its source: no silent substitution of newer content",
          stale["draft"]["content"]["roadmap_item_ids"] == [manual, linked, method]
          and src["item"]["source_recommendation"]["revision_id"] == r1)
    check("the fixed version is not rewritten by the source change",
          q("SELECT content_canonical, content_hash FROM artifact_versions WHERE id = ?", v1["id"])[0]
          == stored_v1
          and cam.get(f"/proposal-versions/{v1['id']}").json()["version"]["content"] == v1["content"])
    check("an unrelated save may keep the stale item (flagged), and still cannot be fixed",
          save(pid_, stale["draft"]["id"], roadmap_item_ids=[manual, linked, method],
               title="Receiving proposal (stale source)").status_code == 200
          and get(pid_)["requires_reassessment"] is True)
    cur = get(pid_)
    # Deliberate reassessment: revise the roadmap item against the current recommendation, then
    # replace it in the proposal. The consultant names the new item; nothing does it for them.
    new_linked = cam.post(f"/roadmap-items/{linked}/revision",
                          json={"source_recommendation_revision_id": r2}).json()["roadmap_item"]["id"]
    sup = get(pid_)
    sup_src = next(s for s in sup["sources"] if s["roadmap_item_id"] == linked)
    check("a superseded roadmap item is identified, with its revision shown but not substituted",
          sup_src["suitability"] == "superseded" and sup_src["superseded_by_item_id"] == new_linked
          and sup["draft"]["content"]["roadmap_item_ids"] == [manual, linked, method])
    check("a removed stale item cannot be re-added",
          code(save(pid_, cur["draft"]["id"], roadmap_item_ids=[manual, method]))
          == 200 and code(save(pid_, get(pid_)["draft"]["id"],
                                roadmap_item_ids=[manual, method, linked]))
          == "roadmap_item_not_eligible")
    re_r = save(pid_, get(pid_)["draft"]["id"], roadmap_item_ids=[manual, new_linked, method])
    check("after deliberate replacement the proposal no longer needs reassessment",
          re_r.status_code == 200 and re_r.json()["proposal"]["requires_reassessment"] is False)
    v2r = fix(pid_, re_r.json()["proposal"]["draft"]["id"])
    v2 = v2r.json()["version"]
    check("a revised version is fixed, superseding the first; v1 is kept exactly",
          v2["created"] is True and v2["version_number"] == 2
          and v2["supersedes_version_id"] == v1["id"]
          and q("SELECT content_canonical, content_hash FROM artifact_versions WHERE id = ?",
                v1["id"])[0] == stored_v1)
    hist = get(pid_)["versions"]
    check("version history is listed newest first, without content",
          [v["version_number"] for v in hist] == [2, 1] and all("content" not in v for v in hist))
    check("a fixed version reconstructs exactly from stored content (hash re-verified)",
          all(cam.get(f"/proposal-versions/{v['id']}").json()["version"]["hash_verified"]
              for v in hist)
          and artifacts.content_hash(stored_v1[0]) == stored_v1[1] == v1["content_hash"])
    check("version content quotes every source fact (no current-state lookup needed)",
          all(set(w) >= {"title", "problem_framing", "rationale", "expected_outcome",
                         "source_recommendation"} for w in v1["content"]["selected_work"])
          and v1["content"]["selected_work"][1]["source_recommendation"]["recommendation_text"]
          == WORDS)

    # Deferral and declining of a selected item are identified as well.
    decide(method, "deferred")
    decide(manual, "declined")
    dd = {s["roadmap_item_id"]: s["suitability"] for s in get(pid_)["sources"]}
    check("deferred and declined sources are identified",
          dd[method] == "deferred" and dd[manual] == "declined")
    check("withdrawing the recommendation marks the linked source stale",
          recommend(action="withdraw") and next(
              s for s in get(pid_)["sources"] if s["roadmap_item_id"] == new_linked
          )["recommendation"]["status"] == "withdrawn")

    # 5. Governance: no approval, release, package, client view or publication for a proposal.
    check("a proposal version is not served by the Final Report routes",
          cam.get(f"/proposal-versions/{pkg['artifact_version_id']}").status_code == 404)
    stored_report = artifacts.final_report_from_content(
        artifacts.get_artifact_version(factory, pkg["artifact_version_id"])["content"])
    try:
        artifacts.create_final_report_version(factory, pid_, stored_report, cam_id)
        refused_final = False
    except WorkspaceError as exc:
        refused_final = exc.code == "invalid_field"
    check("the Final Report version writer refuses a proposal artifact", refused_final)
    try:
        artifacts.create_content_version(factory, pkg["artifact_id"], "final_report", "x", {}, {},
                                         cam_id)
        refused_generic = False
    except WorkspaceError:
        refused_generic = True
    check("the generic version writer refuses the Final Report", refused_generic)
    # Forge a package, renditions and approval rows onto the proposal's version, as if sharing the
    # artifact tables were enough. Every Phase 213 path must still refuse it.
    con = sqlite3.connect(db)
    stamp = ("peak_consultants", "engagement_authorized")
    fp, cid = "artpkg_forged", prop["client_id"]
    con.execute("INSERT INTO artifact_release_packages (id, artifact_id, artifact_version_id, "
                "client_id, engagement_id, package_number, content_hash, package_hash, "
                "created_by_consultant_id, owner_id, authorization_scope, review_status, "
                "lifecycle_status, created_at, updated_at) VALUES (?,?,?,?,?,1,?,?,?,?,?,"
                "'draft','draft',CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)",
                (fp, pid_, v1["id"], cid, eid, v1["content_hash"], "f" * 64, cam_id, *stamp))
    for kind in ("web", "docx"):
        con.execute("INSERT INTO artifact_renditions (id, artifact_id, artifact_version_id, "
                    "client_id, engagement_id, release_package_id, rendition_type, media_type, "
                    "rendered_by, file_name, byte_length, content_bytes, rendition_hash, owner_id, "
                    "authorization_scope, review_status, lifecycle_status, created_at, updated_at) "
                    "VALUES (?,?,?,?,?,?,?,'text/html','x','f',1,?,?,?,?,'draft','draft',"
                    "CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)",
                    (f"artrnd_{kind}", pid_, v1["id"], cid, eid, fp, kind, b"x",
                     approvals._sha256(b"x"), *stamp))
    con.commit()
    con.close()
    body = {"decision": "approved", "package_hash": "f" * 64, "reviewed_rendition": "web"}
    refusals = [code(cam.get(f"/release-packages/{fp}")),
                code(cam.get(f"/release-packages/{fp}/web")),
                code(cam.get(f"/release-packages/{fp}/docx")),
                code(cam.post(f"/release-packages/{fp}/lead-approval", json=body)),
                code(lee.post(f"/release-packages/{fp}/final-approver", json={"consultant_id": cam_id})),
                code(lee.post(f"/release-packages/{fp}/final-approval", json=body)),
                code(lee.post(f"/release-packages/{fp}/release", json={"package_hash": "f" * 64}))]
    check("a package forged onto a proposal: every read, approval, designation and release is "
          "refused (artifact_not_releasable)",
          refusals == ["artifact_not_releasable"] * 7)
    check("nothing was approved, designated or released for it",
          q("SELECT COUNT(*) FROM artifact_approvals WHERE artifact_id = ?", pid_) == [(0,)]
          and q("SELECT COUNT(*) FROM artifact_final_approver_designations WHERE artifact_id = ?",
                pid_) == [(0,)]
          and q("SELECT COUNT(*) FROM artifact_releases WHERE artifact_id = ?", pid_) == [(0,)])
    con = sqlite3.connect(db)
    con.execute("DELETE FROM artifact_renditions WHERE release_package_id = ?", (fp,))
    con.execute("DELETE FROM artifact_release_packages WHERE id = ?", (fp,))
    con.commit()
    con.close()
    # Phase 232 added GET/POST /proposals/{id}/packages; approvals and release use the shared
    # /release-packages routes. Phase 233 added GET/POST /proposals/{id}/acceptance, which records
    # the client's acceptance of a released proposal. Still nothing publishes or signs.
    check("no proposal route publishes or signs; packages and recorded acceptance are the only "
          "later routes",
          sorted(r.path for r in app.routes if "proposal" in getattr(r, "path", "")
                 and re.search(r"package|approv|release|publish|deliver|client|docx|accept|sign",
                               r.path))
          in ([], ["/proposals/{proposal_id}/packages"] * 2,
              ["/proposals/{proposal_id}/acceptance"] * 2
              + ["/proposals/{proposal_id}/packages"] * 2))
    check("proposal versions never carry approval state, and nothing is released",
          all(v["version_status"] == "versioned" for v in get(pid_)["versions"])
          and table("artifact_releases") == finals_before["artifact_releases"])
    check("no write action for proposals can publish, approve or release",
          not any(is_allowed_workspace_write(TABLE, a, ["draft_content"])
                  for a in ("publish_proposal", "approve_proposal", "release_proposal",
                            "update_proposal_draft")))

    # 6. Preservation.
    check("roadmap statuses are unchanged by proposal actions (only the test's own decisions)",
          [r for r in q("SELECT id, status, status_note, decided_by_consultant_id, decided_at "
                        "FROM roadmap_items ORDER BY id")
           if r[0] in {x[0] for x in roadmap_before} and r[0] not in (method, manual, linked)]
          == [r for r in roadmap_before if r[0] not in (method, manual, linked)])
    check("no phase or task was created, and no authorization recorded",
          table("engagement_phases") == phases_before and table("phase_tasks") == tasks_before
          and cam.get(f"/phases/{pid}/readiness").json() == readiness)
    check("the engagement row is unchanged",
          q("SELECT * FROM engagements WHERE id = ?", eid) == engagement_before)
    check("recommendation revisions were written only by the test's own recommendation acts",
          set(revisions_before) <= set(table("consultant_recommendation_revisions")))
    check("the Final Report's versions, packages, renditions, approvals and releases are unchanged",
          final_rows() == finals_before)
    return dict(factory=factory, db=db, cam=cam, lee=lee, eid=eid, report_before=report_before,
                supports_before=supports_before, pid_=pid_, cam_id=cam_id,
                report_state=report_state, assessment=assessment)


def preservation_checks(ctx):
    """Proposal content stays out of the Final Report; the Final Report path still releases."""
    print("\n[6. Final Report preservation]")
    cam, lee, eid = ctx["cam"], ctx["lee"], ctx["eid"]
    rep_now, pk_now = ctx["report_state"]()
    rep_before, pk_before = ctx["report_before"]
    check("the Final Report's text never mentions a proposal",
          "proposal" not in json.dumps(rep_now["report"]).lower()
          and "Receiving improvement proposal" not in rep_now["markdown"])
    check("the stored Final Report packages are unchanged by proposal work",
          [(p["id"], p["package_hash"], p["content_hash"]) for p in pk_now["packages"]]
          == [(p["id"], p["package_hash"], p["content_hash"]) for p in pk_before["packages"]])
    check("the proposal never becomes the engagement's Final Report artifact",
          pk_now["artifact_id"] == pk_before["artifact_id"] != ctx["pid_"])
    rep2 = cam.get(f"/engagements/{eid}/final-report").json()["report"]
    check("the report composer output has the same sections as before proposals",
          sorted(rep2) == sorted(rep_before["report"]))
    from peak.workspace import approvals
    # The Final Report approval and release path still works end to end.
    new = lee.post(f"/engagements/{eid}/final-report/packages", json={}).json()["package"]
    body = {"decision": "approved", "package_hash": new["package_hash"], "reviewed_rendition": "web"}
    ok = cam.post(f"/release-packages/{new['id']}/lead-approval", json=body).status_code == 200
    lee_id = lee.get("/auth/me").json()["consultant"]["id"]
    ok &= cam.post(f"/release-packages/{new['id']}/final-approver",
                   json={"consultant_id": lee_id}).status_code == 200
    ok &= lee.post(f"/release-packages/{new['id']}/final-approval", json={
        **body, "reviewed_rendition": "docx"}).status_code == 200
    rel = lee.post(f"/release-packages/{new['id']}/release", json={"package_hash": new["package_hash"]})
    check("the Final Report still packages, approves (two humans) and releases",
          ok and rel.status_code == 200 and rel.json()["package"]["state"] == "released"
          and approvals.get_released_package(ctx["factory"], eid)["id"] == new["id"])


# --------------------------------------------------------------------------- 7. static


def static_checks():
    print("\n[7. static]")
    src = read("peak/workspace/proposals.py")
    check("the proposal service imports no model client",
          not re.search(r"^\s*(import|from)\s+\S*(anthropic|openai|peak\.agents|llm)", src,
                        re.M | re.I))
    check("the proposal service writes only artifacts and proposal_drafts (versions via artifacts)",
          set(re.findall(r'_require_allowed\("(\w+)"', src)) == {"artifacts", "proposal_drafts"}
          and "create_content_version" in src)
    # The commercial-terms refusal patterns name what is refused; everything else is code.
    code_only = "\n".join(line for line in re.sub(r"COMMERCIAL_TERMS = \(.*?\n\)\n", "", src,
                                                    flags=re.S).splitlines()
                          if not line.lstrip().startswith("#"))
    check("no publication, pricing, billing or approval act in the service",
          not re.search(r"agentnet|publish|invoice|billing|pricing\(|record_lead_decision|"
                        r"release_package|prepare_final_report_package|designate_final_approver",
                        code_only, re.I))
    check("the proposal service never writes roadmap, phase, task, recommendation or engagement "
          "rows",
          not re.search(r"import[^\n]*\bupdate\b|execute\(update|decide_roadmap_item|create_phase|"
                        r"add_task|record_recommendation|RoadmapItem\(|EngagementPhase\(|"
                        r"PhaseTask\(|Engagement\(|ConsultantRecommendationRevision\(", src))
    check("the report composer and renderers are untouched by proposals",
          not any("proposal" in read(p).lower() for p in (
              "peak/reports/final_report.py", "peak/reports/final_report_html.py",
              "peak/reports/final_report_docx.py", "peak/reports/release_presentation.py",
              "peak/reports/internal_assessment.py")))
    check("no new account role", "proposal" not in read("peak/accounts/service.py").lower())
    check("no new dependency",
          "proposal" not in (read("requirements.txt") + read("requirements-web.txt")).lower()
          and "proposal" not in read("web/package.json").lower())
    page = read("web/app/(workspace)/engagements/[id]/proposals/[proposalId]/page.tsx")
    listing = read("web/app/(workspace)/engagements/[id]/proposals/page.tsx")
    check("the workspace shows the internal-draft label",
          "delivery_status_label" in page and "delivery_status_label" in listing)
    # Fee and payment fields arrived in Phase 231 (its harness covers them).
    # Client delivery arrived in Phase 232, in its own panel; the draft forms offer none.
    check("the draft forms and listing offer no client delivery, download or approval",
          not re.search(r"\.docx|download|release-packages|lead-approval",
                        listing + read("web/components/proposal-forms.tsx"), re.I))
    check("the engagement page and roadmap link to the proposals",
          # Phase 235: every engagement page links to them through the engagement navigation.
          "/proposals" in read("web/components/engagement-nav.tsx")
          and "/proposals" in read("web/app/(workspace)/engagements/[id]/roadmap/page.tsx"))
    check("the Phase 230 target is in make validate",
          re.search(r"^validate: .*\bvalidate-phase230\b", read("Makefile"), re.M) is not None)


def main() -> int:
    print("Phase 230 — draft commercial proposal foundation")
    with tempfile.TemporaryDirectory() as tmp:
        schema_checks(tmp)
        ctx = app_checks(tmp)
        preservation_checks(ctx)
    static_checks()
    print()
    if _failures:
        print(f"FAIL: {len(_failures)} check(s) failed")
        return 1
    print("PASS: all Phase 230 checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
