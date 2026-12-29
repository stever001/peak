#!/usr/bin/env python3
"""Phase 229 — recommendation-to-roadmap integration (offline; temporary SQLite and store only).

Proves:

1. **Schema.** Migration 028 adds one nullable, indexed, governed column to ``roadmap_items`` and
   nothing else; no data; downgrade removes it. It is written only by the create action (framing,
   fixed at creation). No new table, origin value or stored eligibility. The verifier pin stays 027.
2. **Creation and authority.** Logged out refused; any signed-in consultant may propose work from a
   consultant-authored recommendation the assessment uses now, for both evidence-backed and
   Lead-reviewed observation findings. Refused: the fixed bounded wording, a missing revision, one of
   another engagement, a retired engagement, a withdrawal, a superseded or ineligible recommendation,
   a changed finding, a template, audit framing. The item starts ``proposed``; nothing is accepted,
   authorized, created or tasked.
3. **Provenance and staleness.** The item keeps the exact revision; later revisions, withdrawal and
   ineligibility leave it in place, shown as no longer current with a reason (derived, not stored).
   An outdated item cannot be accepted or become a phase until a deliberate revision names the
   recommendation in current use; deferring and declining stay possible. Existing phases, including
   an authorized one, are unchanged.
4. **Replay.** Sending the same proposal again writes nothing; different wording is a separate item.
5. **Reports and artifacts.** Proposing changes no assessment recommendation, Final Report, stored
   package, approval or release. Reads write nothing.
6. **Existing paths.** Manual and Peak Method roadmap items and their decisions behave as before.
7. **Static.** No model client; no publication, pricing or billing; the web distinguishes linked
   items and their source status; the target is in ``make validate``.

The evidence-backed path runs through the write service with a substituted evidence assessment, as
in Phase 228: the consultant workspace still cannot create eligible evidence end to end.

Exit status: 0 all checks passed; 1 a check failed.
"""

from __future__ import annotations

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
import validate_phase227_lead_reviewed_recommendation as p227  # noqa: E402
import validate_phase228_consultant_authored_recommendations as p228  # noqa: E402

REVISION = "028_roadmap_item_recommendation_source"
COLUMN = "source_recommendation_revision_id"
WORDS = p228.WORDS
WORK = {"title": "Dock receipt logging pilot",
        "problem_framing": "Receipts post a day late because the dock log is kept on paper.",
        "rationale": "The consultant's recommendation is to log receipts on the handheld scanners.",
        "expected_outcome": "Receipts post the same shift on the pilot dock."}
_failures = []


def check(label, ok):
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    if not ok:
        _failures.append(label)


read, code, alembic = p220.read, p220.code, p220.alembic


# --------------------------------------------------------------------------- 1. schema


def schema_checks(tmp):
    print("\n[1. schema: one nullable column on the existing roadmap table]")
    import sqlalchemy as sa

    from peak.db import models as m
    from peak.persistence import allowlist

    db = os.path.join(tmp, "schema.sqlite3")
    alembic(db, "upgrade", "027_consultant_recommendation_revisions").check_returncode()
    engine = sa.create_engine(f"sqlite:///{db}")

    def columns():
        insp = sa.inspect(engine)
        return {t: sorted(c["name"] for c in insp.get_columns(t)) for t in insp.get_table_names()}

    before = columns()
    up = alembic(db, "upgrade", REVISION)
    after = columns()
    check("028 applies cleanly on top of 027", up.returncode == 0)
    changed = {t for t in after if after[t] != before.get(t)}
    check("only roadmap_items changes, by exactly one column; no table added",
          changed == {"roadmap_items"} and set(after) == set(before)
          and sorted(set(after["roadmap_items"]) - set(before["roadmap_items"])) == [COLUMN])
    insp = sa.inspect(engine)
    col = next(c for c in insp.get_columns("roadmap_items") if c["name"] == COLUMN)
    check("the column is nullable and indexed",
          col["nullable"] and any(i["column_names"] == [COLUMN]
                                  for i in insp.get_indexes("roadmap_items")))
    engine.dispose()
    down = alembic(db, "downgrade", "027_consultant_recommendation_revisions")
    check("downgrade removes only that column", down.returncode == 0 and columns() == before)
    body = read(f"alembic/versions/{REVISION}.py").split('"""', 2)[2].lower()
    check("the migration writes no data", "insert" not in body and "execute(" not in body)
    check("028 revises 027", 'down_revision = "027_consultant_recommendation_revisions"'
          in read(f"alembic/versions/{REVISION}.py"))
    check("028 is the only migration after 027 except Phase 230's 029, Phase 233's 030, "
          "Phase 234's 031 and Phase 236's 032",
          sorted(v for v in os.listdir(os.path.join(REPO_ROOT, "alembic/versions"))
                 if v.endswith(".py") and v[:3] > "027") == [f"{REVISION}.py",
                                                             "029_proposal_drafts.py",
                                                             "030_proposal_acceptances.py",
                                                             "031_proposal_work_authorizations.py",
                                                             "032_consultant_credential_recovery.py"])
    c, ref = m.RoadmapItem.__table__.c[COLUMN], m.RoadmapItem.__table__.c["supersedes_item_id"]
    check("the model declares the column as a nullable governed identifier, like supersedes_item_id",
          c.nullable and repr(c.type) == repr(ref.type))
    writers = [a for (t, a), cols in allowlist.WORKSPACE_WRITE_COLUMNS.items()
               if t == "roadmap_items" and COLUMN in cols]
    check("only the create action may write it (fixed at creation, like the framing)",
          writers == ["create_roadmap_item"] and COLUMN in allowlist.ROADMAP_ITEM_FRAMING_COLUMNS)
    check("no new origin value, table or stored eligibility",
          m.WORK_ORIGINS == ("peak_method", "consultant", "si_suggested")
          and not any(re.search(r"eligib|current|valid", c) for c in m.RoadmapItem.__table__.c.keys())
          and not any("roadmap" in t and "recommend" in t for t in m.Base.metadata.tables))
    from _schema_history import verifier_head_at_or_after

    check("the production verifier pin is 028 or a later applied head (it moved to 029 in Phase 230)",
          verifier_head_at_or_after(REPO_ROOT, read("tools/production_mysql_collation_verify.py"),
                                    REVISION))


# --------------------------------------------------------------------------- 2-6. in the app


def app_checks(tmp):
    print("\n[2-6. in the app: creation, provenance, staleness, replay, reports, existing paths]")
    from peak.workspace import consultant_recommendations as cr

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

    def review(obs=oid):
        s = cam.get(f"/observations/{obs}/lead-review").json()["lead_review"]
        return cam.post(f"/observations/{obs}/lead-review", json={
            "decision": "approve_internal", "reliability": "medium",
            "statement_hash": s["statement_hash"],
            "current_review_id": s["history"][0]["review_id"] if s["history"] else None})

    def assessment():
        return cam.get(f"/engagements/{eid}/assessment").json()

    def recommend(c=cam, action="author", words=WORDS, kind="observation", subject=None):
        s = next(x for x in assessment()["assessment"]["recommendation_supports"]
                 if x["subject_id"] == (subject or oid))
        r = c.post(f"/engagements/{eid}/recommendations", json={
            "subject_kind": kind, "subject_id": subject or oid, "action": action,
            "recommendation_text": words if action == "author" else None,
            "support_hash": s["support_hash"], "current_revision_id": s["current_revision_id"]})
        assert r.status_code == 200, r.text
        return r.json()["recommendation"]["history"][0]["revision_id"]

    def propose(c=lee, source=None, engagement=None, **kw):
        return c.post(f"/engagements/{engagement or eid}/roadmap-items",
                      json={**WORK, COLUMN: source, **kw})

    def table(name):
        con = sqlite3.connect(db)
        out = con.execute(f"SELECT * FROM {name} ORDER BY id").fetchall()
        con.close()
        return out

    def items():
        con = sqlite3.connect(db)
        out = con.execute(f"SELECT id, status, origin, {COLUMN} FROM roadmap_items ORDER BY created_at, id"
                          ).fetchall()
        con.close()
        return out

    def roadmap_item(item_id):
        r = cam.get(f"/engagements/{eid}/roadmap").json()["roadmap"]
        return next(i for i in r["items"] + r["superseded"] if i["id"] == item_id)

    def report_state():
        rep = cam.get(f"/engagements/{eid}/final-report").json()
        pk = lee.get(f"/engagements/{eid}/final-report/packages").json()["review"]
        a = assessment()["assessment"]
        return rep, pk["packages"], a["recommendations"], a["recommendation_supports"]

    assert review().status_code == 200
    bounded = assessment()["assessment"]["recommendations"]
    check("before any consultant writes, the finding has the fixed bounded recommendation",
          len(bounded) == 1 and bounded[0]["authored_revision_id"] is None)
    check("the fixed bounded recommendation cannot be the source",
          code(propose(source=bounded[0]["recommendation_id"])) == "recommendation_not_found")
    check("a missing recommendation revision is refused",
          code(propose(source="crr_missing")) == "recommendation_not_found")
    r1 = recommend()
    check("logged out: refused (401)", propose(anon, source=r1).status_code == 401)

    _, phase_b = p220._phase(lee, "Beta")
    check("a recommendation of another engagement is refused there",
          code(propose(source=r1, engagement=phase_b["engagement_id"])) == "recommendation_not_found")
    tc = lee.post("/clients", json={"organization_label": "Synthetic test client",
                                    "internal_test": True}).json()["client"]["id"]
    te = lee.post("/engagements", json={"client_id": tc, "engagement_label": "Retired test",
                                        "internal_test": True, "internal_test_confirmed": True}
                  ).json()["engagement"]["id"]
    assert lee.post(f"/engagements/{te}/internal-test-deletion",
                    json={"confirm_engagement_label": "Retired test"}).status_code == 200
    check("a retired engagement accepts no proposal",
          code(propose(source=r1, engagement=te)) == "engagement_deleted")
    check("a template cannot be combined with a recommendation source",
          code(propose(source=r1, template_key="receiving_accuracy")) == "invalid_field")
    check("advisory boundary: audit framing refused",
          code(propose(source=r1, title="Receiving compliance audit")) == "advisory_boundary")
    check("the framing is the consultant's: an empty expected outcome is refused",
          code(propose(source=r1, expected_outcome="")) == "invalid_field")
    check("no roadmap item was written by any refusal", items() == [])

    assert lee.post(f"/engagements/{eid}/final-report/packages", json={}).status_code == 201
    reports_before = report_state()
    phases_before, tasks_before = table("engagement_phases"), table("phase_tasks")
    readiness = cam.get(f"/phases/{pid}/readiness").json()
    revisions_before = table("consultant_recommendation_revisions")

    r = propose(source=r1)
    item = r.json().get("roadmap_item", {})
    check("a signed-in consultant proposes work from a recommendation in current use (201)",
          r.status_code == 201 and item.get(COLUMN) == r1)
    check("it enters the existing lifecycle as a proposed consultant item; nothing is authorized",
          item.get("status") == "proposed" and item.get("origin") == "consultant"
          and item.get("authorized_work") is False and item.get("decided_at") is None)
    check("its source is shown as current, with the recommendation's words from the revision",
          item.get("source_recommendation", {}).get("current") is True
          and item["source_recommendation"]["recommendation_text"] == WORDS
          and item["source_recommendation"]["subject_id"] == oid)
    check("the item copies none of the recommendation's text into its own framing",
          all(item[f] == WORK[f] for f in WORK))
    check("no phase or task is created; readiness is unchanged",
          table("engagement_phases") == phases_before and table("phase_tasks") == tasks_before
          and cam.get(f"/phases/{pid}/readiness").json() == readiness)
    check("no recommendation revision is written or changed",
          table("consultant_recommendation_revisions") == revisions_before)
    check("the assessment, Final Report, stored packages and approvals are unchanged",
          report_state() == reports_before)
    check("the draft still matches the latest stored package (report content hash unchanged)",
          lee.get(f"/engagements/{eid}/final-report/packages").json()["review"]["draft_matches_latest"]
          is True)

    replay = propose(source=r1)
    check("an accidental replay returns the same item and writes nothing",
          replay.status_code == 201 and replay.json()["roadmap_item"]["id"] == item["id"]
          and len(items()) == 1)
    other = propose(source=r1, title="Dock scanner training")
    check("different wording for the same recommendation is a separate proposal",
          other.status_code == 201 and other.json()["roadmap_item"]["id"] != item["id"]
          and len(items()) == 2)
    second = other.json()["roadmap_item"]["id"]

    snap = p223._snapshot(db)
    a = assessment()
    rm = cam.get(f"/engagements/{eid}/roadmap").json()["roadmap"]
    check("reads write nothing", p223._snapshot(db) == snap)
    check("beside the assessment, the recommendation shows the work proposed from it",
          sorted(x["id"] for x in a["recommendation_roadmap_items"][r1])
          == sorted([item["id"], second]))
    check("on the roadmap, the item shows its source and may be accepted",
          roadmap_item(item["id"])["source_recommendation"]["revision_id"] == r1
          and "accepted" in roadmap_item(item["id"])["decisions"])

    # The second item is accepted while its source is current (nothing is authorized by it).
    acc = cam.post(f"/roadmap-items/{second}/decision", json={"status": "accepted"})
    check("accepting while the source is current works, and authorizes nothing",
          acc.status_code == 200 and table("engagement_phases") == phases_before)

    # The recommendation is revised: both items keep revision 1, now no longer current.
    r2 = recommend(words=WORDS + " Train the dock lead first.")
    src = roadmap_item(item["id"])["source_recommendation"]
    check("a later revision leaves the item's source in place, shown as replaced (derived)",
          roadmap_item(item["id"])[COLUMN] == r1 and src["current"] is False
          and src["status"] == "superseded" and src["subject_current_revision_id"] == r2
          and src["recommendation_text"] == WORDS)
    check("the stored row still names revision 1; nothing was rewritten",
          [i[3] for i in items()] == [r1, r1])
    check("an outdated item is not offered acceptance",
          "accepted" not in roadmap_item(item["id"])["decisions"])
    check("an outdated item cannot be accepted",
          code(cam.post(f"/roadmap-items/{item['id']}/decision", json={"status": "accepted"}))
          == "recommendation_source_not_current")
    check("an accepted item whose source went out of date cannot become a phase",
          code(cam.post(f"/engagements/{eid}/phases", json={"roadmap_item_id": second}))
          == "recommendation_source_not_current"
          and roadmap_item(second)["can_create_phase"] is False)
    check("a stale submission naming the replaced revision is refused",
          code(propose(source=r1, title="Something new")) == "recommendation_not_current")

    # Deliberate reassessment: revise the proposed item against the recommendation now in use.
    rev = cam.post(f"/roadmap-items/{item['id']}/revision",
                   json={"rationale": WORK["rationale"] + " Revised for the current wording.",
                         COLUMN: r2})
    new = rev.json().get("roadmap_item", {})
    check("a deliberate revision names the current recommendation: a new proposed item",
          rev.status_code == 201 and new.get(COLUMN) == r2 and new.get("status") == "proposed"
          and new.get("supersedes_item_id") == item["id"]
          and new.get("source_recommendation", {}).get("current") is True)
    check("the earlier item is kept, superseded, still naming revision 1",
          roadmap_item(item["id"])["status"] == "superseded" and roadmap_item(item["id"])[COLUMN] == r1)
    check("a revision cannot name a recommendation that is not current",
          code(cam.post(f"/roadmap-items/{new['id']}/revision", json={COLUMN: r1}))
          == "recommendation_not_current")
    deferred = cam.post(f"/roadmap-items/{second}/decision", json={"status": "deferred"})
    check("an outdated accepted item can still be deferred (the existing transition)",
          deferred.status_code == 200)

    assert cam.post(f"/roadmap-items/{new['id']}/decision", json={"status": "accepted"}).status_code == 200
    ph = cam.post(f"/engagements/{eid}/phases", json={"roadmap_item_id": new["id"]})
    new_phase = ph.json().get("phase", {})
    check("a reassessed, accepted item becomes a planned phase by the existing rule; not authorized",
          ph.status_code == 201 and new_phase.get("status") == "planned"
          and new_phase.get("authorized") is False and new_phase.get("tasks") == [])
    assert cam.post(f"/phases/{new_phase['id']}/authorization",
                    json={"authorization_basis": "Client agreed by email (synthetic)"}).status_code == 200
    phase_view = cam.get(f"/phases/{new_phase['id']}").json()["phase"]
    phase_rows = table("engagement_phases")

    # Withdrawal: history and the authorized phase stay; the source is shown as withdrawn.
    r3 = recommend(action="withdraw")
    check("after withdrawal, the items keep their sources, shown as withdrawn",
          roadmap_item(new["id"])["source_recommendation"]["status"] == "withdrawn"
          and roadmap_item(item["id"])["source_recommendation"]["status"] == "withdrawn"
          and sorted(i[3] for i in items()) == sorted([r1, r1, r2]))
    check("an authorized phase from that item is unchanged",
          cam.get(f"/phases/{new_phase['id']}").json()["phase"] == phase_view
          and table("engagement_phases") == phase_rows)
    check("a withdrawal is not a source", code(propose(source=r3)) == "recommendation_not_current")

    r4 = recommend()
    cam.patch(f"/observations/{oid}", json={"observation_text": text + " Since March."})
    check("an ineligible supporting finding: the source is shown as not eligible and refused",
          code(propose(source=r4)) == "recommendation_not_current"
          and cr.SOURCE_STATUS_TEXT["not_eligible"] in propose(source=r4).json()["detail"]["message"])
    assert review().status_code == 200
    with factory() as session:
        status = cr.recommendation_sources(session, eid, [r4], {})[r4]["status"]
    check("re-reviewed with a new statement: the old words are shown as written for a changed finding",
          status == "finding_changed" and code(propose(source=r4)) == "recommendation_not_current")

    # Existing paths.
    manual = lee.post(f"/engagements/{eid}/roadmap-items", json={**WORK, "title": "Manual work"})
    check("manual roadmap creation is unchanged (consultant origin, no source, no replay rule)",
          manual.status_code == 201 and manual.json()["roadmap_item"][COLUMN] is None
          and "source_recommendation" not in manual.json()["roadmap_item"]
          and lee.post(f"/engagements/{eid}/roadmap-items",
                       json={**WORK, "title": "Manual work"}).status_code == 201)
    method = lee.post(f"/engagements/{eid}/roadmap-items",
                      json={"template_key": "receiving_accuracy", "source_observation_ids": [oid]})
    check("Peak Method roadmap creation is unchanged",
          method.status_code == 201 and method.json()["roadmap_item"]["origin"] == "peak_method"
          and method.json()["roadmap_item"][COLUMN] is None)
    mid = manual.json()["roadmap_item"]["id"]
    check("a manual item is accepted under the existing rule",
          cam.post(f"/roadmap-items/{mid}/decision", json={"status": "accepted"}).status_code == 200)

    from peak.persistence.allowlist import is_allowed_workspace_write

    check("no controlled write can change a stored item's source",
          not any(is_allowed_workspace_write("roadmap_items", a, [COLUMN])
                  for a in ("decide_roadmap_item", "mark_roadmap_item_superseded")))

    # The evidence path through the write service, with the evidence assessment the workflow builds.
    real = cr._assessment
    try:
        cr._assessment = lambda session, e, opts: p228._assess([], _ev_inputs(eid))
        s = next(x for x in cr._assessment(None, eid, {}).recommendation_supports
                 if x.subject_kind == "evidence")
        ev = cam.post(f"/engagements/{eid}/recommendations", json={
            "subject_kind": "evidence", "subject_id": s.subject_id, "action": "author",
            "recommendation_text": WORDS, "support_hash": s.support_hash,
            "current_revision_id": None})
        rev_e = ev.json()["recommendation"]["history"][0]["revision_id"]
        cr._assessment = lambda session, e, opts: p228._assess(
            [], _ev_inputs(eid), authored=_authored(factory, eid))
        made = propose(source=rev_e, title="Bin label correction")
        check("an evidence-backed recommendation in current use: accepted as a source",
              made.status_code == 201
              and made.json()["roadmap_item"]["source_recommendation"]["subject_kind"] == "evidence")
        cr._assessment = lambda session, e, opts: p228._assess(
            [], _ev_inputs(eid, eligible=False), authored=_authored(factory, eid))
        check("an evidence finding that is no longer eligible: refused, item shown not eligible",
              code(propose(source=rev_e, title="Another")) == "recommendation_not_current"
              and roadmap_item(made.json()["roadmap_item"]["id"])["source_recommendation"]["status"]
              == "not_eligible")
    finally:
        cr._assessment = real
    con = sqlite3.connect(db)
    governed = con.execute("SELECT (SELECT COUNT(*) FROM evidence_references) + "
                           "(SELECT COUNT(*) FROM review_records) + "
                           "(SELECT COUNT(*) FROM artifact_releases)").fetchone()[0]
    con.close()
    check("nothing is written to the governed evidence path, and nothing is released", governed == 0)


def _ev_inputs(eid, eligible=True):
    """The Phase 227 evidence-backed reporting inputs, for this engagement."""
    inputs = p227._inputs(eligible=eligible)
    inputs.engagement = {**inputs.engagement, "engagement_id": eid}
    return inputs


def _authored(factory, eid):
    from peak.db.consultant_recommendation_reader import fetch_consultant_recommendation_revisions

    with factory() as session:
        return fetch_consultant_recommendation_revisions(session.connection(), eid)


# --------------------------------------------------------------------------- 7. static


def static_checks():
    print("\n[7. static]")
    for path in ("peak/workspace/engagement_phases.py", "peak/workspace/consultant_recommendations.py"):
        src = read(path)
        check(f"{os.path.basename(path)} imports no model client",
              not re.search(r"^\s*(import|from)\s+\S*(anthropic|openai|peak\.agents|llm)", src,
                            re.M | re.I))
    src = read("peak/workspace/engagement_phases.py")
    check("no publication, pricing, fee or billing in the roadmap service",
          not re.search(r"publish|agentnet|price|pricing|\bfee|billing|invoice", src, re.I))
    check("the recommendation service still writes only its own table",
          set(re.findall(r'_require_allowed\("(\w+)"',
                         read("peak/workspace/consultant_recommendations.py")))
          == {"consultant_recommendation_revisions"})
    check("the report path is untouched by roadmap items",
          not any("roadmap" in read(p).lower() for p in (
              "peak/reports/internal_assessment.py", "peak/reports/final_report.py",
              "peak/reports/release_presentation.py", "peak/workspace/artifacts.py")))
    web = read("web/app/(workspace)/engagements/[id]/roadmap/page.tsx")
    check("the roadmap marks recommendation-linked items and whether their source is current",
          "From a consultant recommendation" in web and "source_recommendation" in web)
    check("the assessment offers the deliberate 'Propose roadmap item' action, with no prefill",
          "Propose roadmap item" in read("web/components/consultant-recommendation.tsx"))
    check("the Phase 229 target is in make validate",
          re.search(r"^validate: .*\bvalidate-phase229\b", read("Makefile"), re.M) is not None)


def main() -> int:
    print("Phase 229 — recommendation-to-roadmap integration")
    with tempfile.TemporaryDirectory() as tmp:
        schema_checks(tmp)
        app_checks(tmp)
    static_checks()
    print()
    if _failures:
        print(f"FAIL: {len(_failures)} check(s) failed")
        return 1
    print("PASS: all Phase 229 checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
