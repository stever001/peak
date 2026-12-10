#!/usr/bin/env python3
"""Phase 228 — consultant-authored recommendations (offline; temporary SQLite and store only).

Proves:

1. **Schema.** Migration 027 adds exactly one append-only table, alters nothing and writes no data;
   one create-only allowlist action; classified append-only; rows cannot be updated or deleted.
2. **The rule.** A stored consultant revision replaces the bounded wording of its finding's one
   recommendation only while the finding still has exactly the statement and review provenance it
   was written against; otherwise the bounded wording stays and the revision is listed as
   unavailable with a fixed reason. Evidence and observation findings alike; no duplicates; mixed
   provenance kept; a withdrawal restores the fallback; another engagement's revision never counts;
   no revisions gives exactly the Phase 227 output.
3. **Report and renditions.** The consultant's words appear in the assessment, the Final Report, the
   web and DOCX renditions; the wording that would become false is corrected; client renditions carry
   no identifiers; stored content round-trips and bounded content keeps its exact form.
4. **In the app.** Authority (logged out, cross-engagement, ineligible findings refused; any signed-in
   consultant may write); binding (stale support, stale revision refused; replay writes nothing);
   advisory boundary; revise, withdraw and history; an edit to the finding takes it out of use until
   someone writes again; packages: stored unchanged, draft stale, nothing approved, a new package
   unapproved and client-clean; reads write nothing; observation, review, readiness unchanged.
5. **Static.** No model client; the service writes only its own table; the web distinguishes the
   consultant's words from the fixed wording; the target is in ``make validate``.

Exit status: 0 all checks passed; 1 a check failed.
"""

from __future__ import annotations

import dataclasses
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
import validate_phase226_observation_lead_review as p226  # noqa: E402
import validate_phase227_lead_reviewed_recommendation as p227  # noqa: E402

REVISION = "027_consultant_recommendation_revisions"
TABLE = "consultant_recommendation_revisions"
STATEMENT = p227.STATEMENT
WORDS = "Move dock receipt logging to the handheld scanners so receipts post the same shift."
_failures = []


def check(label, ok):
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    if not ok:
        _failures.append(label)


read, code, alembic = p220.read, p220.code, p220.alembic
_review = p226._review


def _rev(n=1, kind="observation", subject="dobs_a", action="author", text=WORDS,
         statement=STATEMENT, provenance=None, engagement="e1", author="c2"):
    """A stored revision as the reader returns it."""
    if provenance is None:
        provenance = ({"observation_ids": [subject], "lead_review_ids": [f"olr_{subject}_1"]}
                      if kind == "observation" else
                      {"evidence_ids": [subject], "source_ids": ["src_1"], "review_ids": ["rev_1"]})
    return {"revision_id": f"crr_{subject}_{n}", "engagement_id": engagement, "subject_kind": kind,
            "subject_id": subject, "revision_number": n, "action": action,
            "recommendation_text": text if action == "author" else None,
            "supporting_statement": statement, "support_provenance": provenance,
            "author_consultant_id": author}


def _assess(reviews, inputs=None, authored=None):
    from peak.reports.discovery_assessment import build_discovery_assessment_context
    from peak.reports.internal_assessment import build_internal_assessment

    return build_internal_assessment(inputs or p227._inputs(eligible=False),
                                     build_discovery_assessment_context(p226._summaries(True, reviews)),
                                     authored=authored)


EV_STATEMENT = "Bin labels do not match the WMS location."


# --------------------------------------------------------------------------- 1. schema


def schema_checks(tmp):
    print("\n[1. schema: one additive, append-only table]")
    import sqlalchemy as sa

    from peak.db import models as m
    from peak.persistence import allowlist, runtime_persistence as rp

    db = os.path.join(tmp, "schema.sqlite3")
    alembic(db, "upgrade", "026_observation_lead_reviews").check_returncode()
    engine = sa.create_engine(f"sqlite:///{db}")

    def columns():
        insp = sa.inspect(engine)
        return {t: sorted(c["name"] for c in insp.get_columns(t)) for t in insp.get_table_names()}

    before = columns()
    up = alembic(db, "upgrade", REVISION)
    after = columns()
    check("upgrade to 027 creates exactly consultant_recommendation_revisions",
          up.returncode == 0 and set(after) - set(before) == {TABLE})
    check("no existing table or column is altered", all(after[t] == before[t] for t in before))
    check("the migrated columns match the model",
          set(after[TABLE]) == set(m.Base.metadata.tables[TABLE].columns.keys()))
    check("027 revises 026",
          'down_revision = "026_observation_lead_reviews"' in read(f"alembic/versions/{REVISION}.py"))
    down = alembic(db, "downgrade", "026_observation_lead_reviews")
    check("downgrade removes only that table", down.returncode == 0 and columns() == before)
    engine.dispose()
    body = read(f"alembic/versions/{REVISION}.py").split('"""', 2)[2].lower()
    check("the migration writes no data", "insert" not in body and "execute(" not in body)
    check("no eligibility state is stored",
          not any("eligib" in c for c in m.Base.metadata.tables[TABLE].columns.keys()))
    from _schema_history import verifier_head_at_or_after

    check("the production verifier pin is 027 or a later applied head (it moved to 028 in Phase 229)",
          verifier_head_at_or_after(REPO_ROOT, read("tools/production_mysql_collation_verify.py"),
                                    REVISION))
    actions = [(t, a) for (t, a) in allowlist.WORKSPACE_WRITE_COLUMNS if t == TABLE]
    check("one create action, with exactly the revision's columns",
          actions == [(TABLE, "create_consultant_recommendation_revision")]
          and allowlist.WORKSPACE_WRITE_COLUMNS[actions[0]] == frozenset(
              {"id", "client_id", "engagement_id", "subject_kind", "subject_id", "revision_number",
               "action", "recommendation_text", "supporting_statement", "support_provenance",
               "author_consultant_id"}))
    check("classified append-only: no UPDATE grant is needed",
          rp.RUNTIME_TABLE_PERSISTENCE[TABLE] == rp.APPEND_ONLY)
    check("no allowlist action writes a finding, observation, review or evidence for it",
          not any("recommendation" in a and t != TABLE for (t, a) in allowlist.WORKSPACE_WRITE_COLUMNS))


# --------------------------------------------------------------------------- 2. rule


def rule_checks():
    print("\n[2. the rule: consultant words only while the support holds]")
    from peak.reports import internal_assessment as ia

    base = _assess([_review()], p227._inputs())
    check("no revisions: exactly the Phase 227 recommendations",
          [dataclasses.asdict(r) for r in _assess([_review()], p227._inputs(), []).recommendations]
          == [dataclasses.asdict(r) for r in base.recommendations]
          and base.unavailable_authored_recommendations == [])
    for name, assessment in p227.pinned_scenarios().items():
        check(f"{name}: assessment, report and content hash still equal the baseline's",
              p227._hashes(assessment) == p227.BASELINE_HASHES[name])
    check("each eligible finding exposes its support: subject, exact statement, provenance, hash",
          [(s.subject_kind, s.subject_id, s.statement) for s in base.recommendation_supports]
          == [("evidence", "evid_1", EV_STATEMENT), ("observation", "dobs_a", STATEMENT)]
          and all(len(s.support_hash) == 64 for s in base.recommendation_supports))

    ob = _assess([_review()], authored=[_rev()])
    rec = ob.recommendations[0]
    check("a Lead-reviewed observation: the consultant's words replace the bounded wording",
          len(ob.recommendations) == 1 and rec.text == WORDS
          and rec.recommendation_id == "rec_disc_dobs_a" and rec.authored_revision_id == "crr_dobs_a_1"
          and rec.authored_by_consultant_id == "c2")
    check("its provenance is unchanged: the observation and Lead review, no evidence",
          rec.supporting_observation_ids == ["dobs_a"] and rec.supporting_lead_review_ids
          == ["olr_dobs_a_1"] and rec.supporting_evidence_ids == [] and rec.supporting_review_ids == [])
    ev = _assess([], p227._inputs(), [_rev(kind="evidence", subject="evid_1", statement=EV_STATEMENT)])
    check("an evidence-backed finding: the consultant's words replace the bounded wording",
          [(r.recommendation_id, r.text, r.supporting_evidence_ids) for r in ev.recommendations]
          == [("rec_fc_1", WORDS, ["evid_1"])])
    mixed = _assess([_review()], p227._inputs(),
                    [_rev(kind="evidence", subject="evid_1", statement=EV_STATEMENT)])
    check("mixed: one per finding, each with its own provenance and wording",
          [(r.recommendation_id, ia.consultant_authored(r)) for r in mixed.recommendations]
          == [("rec_fc_1", True), ("rec_disc_dobs_a", False)]
          and mixed.recommendations[1].text == ia.RECOMMENDATION_TEMPLATE.format(statement=STATEMENT)
          and mixed.recommendations[0].supporting_observation_ids == [])
    check("the same records give the same recommendation",
          [dataclasses.asdict(r) for r in _assess([_review()], authored=[_rev()]).recommendations]
          == [dataclasses.asdict(r) for r in ob.recommendations])

    def outcome(reviews, authored, inputs=None):
        a = _assess(reviews, inputs, authored)
        return ([r.text for r in a.recommendations],
                [u.reason for u in a.unavailable_authored_recommendations])

    bounded = ia.RECOMMENDATION_TEMPLATE.format(statement=STATEMENT)
    check("written against an earlier statement: bounded wording, listed as statement changed",
          outcome([_review()], [_rev(statement="Receipts are keyed late.")])
          == ([bounded], [ia.AUTHORED_UNAVAILABLE_STATEMENT_CHANGED]))
    check("written against an earlier Lead review: bounded wording, listed as support changed",
          outcome([_review(), _review(2)], [_rev()])
          == ([bounded], [ia.AUTHORED_UNAVAILABLE_SUPPORT_CHANGED]))
    for label, reviews in (("unreviewed", []), ("declined", [_review(decision="decline", reliability=None)]),
                           ("low reliability", [_review(reliability="low")])):
        check(f"{label} observation: no recommendation; the revision is listed as not eligible",
              outcome(reviews, [_rev()]) == ([], [ia.AUTHORED_UNAVAILABLE_NOT_ELIGIBLE]))
    check("an ineligible evidence finding: none; listed as not eligible",
          outcome([], [_rev(kind="evidence", subject="evid_1", statement=EV_STATEMENT)],
                  p227._inputs(eligible=False)) == ([], [ia.AUTHORED_UNAVAILABLE_NOT_ELIGIBLE]))
    check("a withdrawal restores the bounded wording and lists nothing",
          outcome([_review()], [_rev(), _rev(2, action="withdraw")]) == ([bounded], []))
    check("the highest revision is current",
          outcome([_review()], [_rev(text="first"), _rev(2, text="second")]) == (["second"], []))
    check("another engagement's revision never counts",
          outcome([_review()], [_rev(engagement="e2")]) == ([bounded], []))
    check("a finding never becomes eligible because a consultant wrote for it",
          outcome([], [_rev()])[0] == [] and _assess([], authored=[_rev()]).recommendation_status
          == "blocked")


# --------------------------------------------------------------------------- 3. report


def report_checks():
    print("\n[3. the Final Report and its renditions]")
    from peak.reports import final_report as fr
    from peak.reports.discovery_assessment import AUTHORED_TAIL, RECOMMENDED_TAIL
    from peak.reports.final_report_docx import render_final_report_docx
    from peak.reports.final_report_html import render_final_report_html
    from peak.reports.internal_assessment import render_internal_assessment_markdown
    from peak.reports.release_presentation import (
        CLIENT_AUTHORED_RECOMMENDATION_LINE, client_presentation, client_presentation_problems,
        rendition_text,
    )
    from peak.workspace.approvals import report_content_hash
    from peak.workspace.artifacts import final_report_content, final_report_from_content

    a = _assess([_review()], authored=[_rev()])
    plain = _assess([_review()])
    report = fr.compose_final_report(a, {"id": "e1", "engagement_label": "L"})
    md, amd = fr.render_final_report_markdown(report), render_internal_assessment_markdown(a)
    check("the assessment shows the consultant's words and who wrote them",
          WORDS in amd and "Written by consultant c2 (revision crr_dobs_a_1)" in amd
          and "1 in a consultant's own words" in amd)
    check("the Final Report carries the same recommendation, once, with its authorship",
          [r.text for r in report.recommendations.recommendations] == [WORDS]
          and md.count(WORDS) == 1 and "Written by consultant c2" in md)
    check("the wording that would become false is corrected",
          fr.RECOMMENDATIONS_BOUNDARY_LEAD_REVIEWED not in md
          and fr.RECOMMENDATIONS_BOUNDARY_LEAD_REVIEWED_AUTHORED in md
          and fr.CONSULTANT_AUTHORED_BOUNDARY in md and AUTHORED_TAIL in md
          and RECOMMENDED_TAIL not in md)
    ev_report = fr.compose_final_report(
        _assess([], p227._inputs(), [_rev(kind="evidence", subject="evid_1", statement=EV_STATEMENT)]),
        {"id": "e1"})
    check("an evidence-backed consultant recommendation keeps the evidence-only wording plus the "
          "authorship statement", fr.BOUNDARY_STATEMENTS[2] in ev_report.limitations.boundary_statements
          and fr.CONSULTANT_AUTHORED_BOUNDARY in ev_report.limitations.boundary_statements)
    check("the observation is still discovery material, never evidence",
          [f.finding_id for f in report.evidence_findings.findings] == ["fc_1"]
          and "dobs_a (not evidence)" in md)
    check("still an internal draft, not client-facing, not approved",
          report.client_facing is False and report.approved_for_client is False)
    check("the content hash changes because the wording changed",
          report_content_hash(report) != report_content_hash(
              fr.compose_final_report(plain, {"id": "e1", "engagement_label": "L"})))
    content = final_report_content(report)
    check("a stored version round-trips with its authorship",
          final_report_content(final_report_from_content(content)) == content
          and content["recommendations"]["recommendations"][0]["authored_revision_id"] == "crr_dobs_a_1")
    bounded = final_report_content(fr.compose_final_report(plain, {"id": "e1"}))
    check("bounded content omits the authorship fields, so earlier versions rebuild exactly",
          all("authored_revision_id" not in r and "authored_by_consultant_id" not in r
              for r in bounded["recommendations"]["recommendations"])
          and final_report_content(final_report_from_content(bounded)) == bounded)
    stored = final_report_from_content(content)
    internal = {"web": render_final_report_html(stored), "docx": render_final_report_docx(stored)}
    client = {"web": render_final_report_html(stored, client_presentation(stored)),
              "docx": render_final_report_docx(stored, client_presentation(stored))}
    check("assessment, web and DOCX agree on the consultant's words and authorship",
          all(WORDS in rendition_text(k, v) and "crr_dobs_a_1" in rendition_text(k, v)
              for k, v in internal.items()))
    check("client renditions carry the words, mark them as the consultant's, and no identifier",
          client_presentation_problems(client, content) == []
          and all(WORDS in rendition_text(k, v) and CLIENT_AUTHORED_RECOMMENDATION_LINE
                  in rendition_text(k, v) and "crr_" not in rendition_text(k, v)
                  for k, v in client.items()))


# --------------------------------------------------------------------------- 4. app


def app_checks(tmp):
    print("\n[4. in the app: authority, binding, packages, state]")
    from peak.workspace import consultant_recommendations as cr

    app, factory, store, client, db = p220._setup(tmp)
    lee, cam, anon = client("lee"), client("cam"), client()
    cam_id = cam.get("/auth/me").json()["consultant"]["id"]
    lee_id = lee.get("/auth/me").json()["consultant"]["id"]
    pid, phase = p220._phase(lee, "Alpha")
    eid = phase["engagement_id"]
    task = phase["tasks"][0]
    text = "Receipts are keyed a day late because the dock log is on paper."
    oid = cam.post(f"/tasks/{task['id']}/observations",
                   json={"observation_text": text, "basis": "observed"}).json()["observation"]["id"]
    oid2 = cam.post(f"/tasks/{task['id']}/observations",
                    json={"observation_text": "Cycle counts skip overflow.", "basis": "observed"}
                    ).json()["observation"]["id"]
    assert lee.patch(f"/engagements/{eid}", json={"assigned_consultant_id": cam_id}).status_code == 200

    def review(obs, **kw):
        s = cam.get(f"/observations/{obs}/lead-review").json()["lead_review"]
        body = {"decision": "approve_internal", "reliability": "medium",
                "statement_hash": s["statement_hash"],
                "current_review_id": s["history"][0]["review_id"] if s["history"] else None}
        body.update(kw)
        return cam.post(f"/observations/{obs}/lead-review", json=body)

    def assessment(c=cam, engagement=None):
        return c.get(f"/engagements/{engagement or eid}/assessment").json()

    def support(obs=None):
        a = assessment()["assessment"]
        return next((s for s in a["recommendation_supports"] if s["subject_id"] == (obs or oid)), None)

    def post(c, body=None, engagement=None, obs=None, **kw):
        s = support(obs) or {"support_hash": "0" * 64, "current_revision_id": None}
        data = {"subject_kind": "observation", "subject_id": obs or oid, "action": "author",
                "recommendation_text": WORDS, "support_hash": s["support_hash"],
                "current_revision_id": s["current_revision_id"]}
        data.update(body or {}, **kw)
        return c.post(f"/engagements/{engagement or eid}/recommendations", json=data)

    def rows():
        con = sqlite3.connect(db)
        out = con.execute(f"SELECT * FROM {TABLE} ORDER BY revision_number").fetchall()
        con.close()
        return out

    def lead_rows():
        con = sqlite3.connect(db)
        out = con.execute("SELECT * FROM observation_lead_reviews ORDER BY review_number").fetchall()
        con.close()
        return out

    check("an unreviewed observation: refused as not eligible", code(post(cam)) == "finding_not_eligible")
    assert review(oid).status_code == 200
    assert review(oid2, reliability="low").status_code == 200
    check("a low-reliability observation: refused as not eligible",
          code(post(cam, obs=oid2)) == "finding_not_eligible")
    check("logged out: refused (401)", post(anon).status_code == 401)
    _, phase_b = p220._phase(lee, "Beta")
    check("a finding of another engagement: refused as not eligible there",
          code(post(cam, engagement=phase_b["engagement_id"])) == "finding_not_eligible")
    check("a stale view of the finding: refused", code(post(cam, support_hash="f" * 64)) == "finding_changed")
    check("advisory boundary: audit framing refused",
          code(post(cam, recommendation_text="Audit the receiving controls.")) == "advisory_boundary")
    check("nothing to withdraw yet: refused",
          code(post(cam, action="withdraw", recommendation_text=None)) == "nothing_to_withdraw")
    check("no row was written by any refusal", rows() == [])

    assert lee.post(f"/engagements/{eid}/final-report/packages", json={}).status_code == 201
    pkgs_before = lee.get(f"/engagements/{eid}/final-report/packages").json()["review"]
    readiness = cam.get(f"/phases/{pid}/readiness").json()
    leads = lead_rows()
    obs_before = cam.get(f"/observations/{oid}").json()["observation"]

    r = post(lee)
    check("any signed-in consultant may write for an eligible finding (not only the Lead)",
          r.status_code == 200 and r.json()["recommendation"]["in_use"] is True
          and len(rows()) == 1)
    row = rows()[0]
    check("authorship, time, subject, statement and provenance are recorded",
          lee_id in row and row[0].startswith("crr_") and text in row and WORDS in row
          and any(isinstance(v, str) and leads[0][0] in v for v in row))
    replay = post(lee, current_revision_id=None)
    check("an identical replay writes nothing", replay.status_code == 200 and len(rows()) == 1)
    check("a stale revision is refused",
          code(post(cam, recommendation_text="Something else.", current_revision_id=None))
          == "recommendation_changed")

    snap = p223._snapshot(db)
    a = assessment()
    rep = cam.get(f"/engagements/{eid}/final-report").json()
    docx = cam.get(f"/engagements/{eid}/final-report.docx")
    pkgs_after = lee.get(f"/engagements/{eid}/final-report/packages").json()["review"]
    check("reads write nothing", p223._snapshot(db) == snap)
    rec = a["assessment"]["recommendations"]
    check("the assessment's one recommendation is in the consultant's words, with its authorship",
          len(rec) == 1 and rec[0]["text"] == WORDS and rec[0]["authored_by_consultant_id"] == lee_id
          and rec[0]["supporting_observation_ids"] == [oid])
    check("the history is shown beside the assessment",
          [h["revision_number"] for h in a["recommendation_history"][f"observation:{oid}"]] == [1])
    check("the Final Report carries it and the DOCX renders",
          [x["text"] for x in rep["report"]["recommendations"]["recommendations"]] == [WORDS]
          and docx.status_code == 200)
    check("the stored package is unchanged; the draft no longer matches it",
          pkgs_after["packages"] == pkgs_before["packages"] and pkgs_after["draft_matches_latest"] is False)
    check("drafting approved and released nothing",
          all(p["lead_decision"] is None and p["final_decision"] is None for p in pkgs_after["packages"])
          and cam.get(f"/engagements/{eid}/final-report/released").status_code == 404)
    created = lee.post(f"/engagements/{eid}/final-report/packages", json={})
    newest = lee.get(f"/engagements/{eid}/final-report/packages").json()["review"]["packages"][0]
    check("a new package holds it, starts unapproved, intact and client-clean",
          created.status_code == 201 and newest["lead_decision"] is None
          and newest["final_decision"] is None and newest["hash_verified"] is True
          and newest["client_problems"] == []
          and newest["content_hash"] != pkgs_before["packages"][0]["content_hash"])

    revised = post(cam, recommendation_text=WORDS + " Train the dock lead first.")
    check("a revision keeps the history and becomes current",
          revised.status_code == 200 and len(rows()) == 2
          and assessment()["assessment"]["recommendations"][0]["text"].endswith("dock lead first."))
    withdrawn = post(cam, action="withdraw", recommendation_text=None)
    check("a withdrawal restores the fixed wording and keeps the history",
          withdrawn.status_code == 200 and len(rows()) == 3
          and assessment()["assessment"]["recommendations"][0]["authored_revision_id"] is None
          and assessment()["assessment"]["recommendations"][0]["text"].startswith("Investigate"))
    assert post(cam).status_code == 200
    check("the observation, the Lead review rows, readiness, tasks and phases are unchanged",
          cam.get(f"/observations/{oid}").json()["observation"] == obs_before
          and lead_rows()[:1] == leads[:1] and cam.get(f"/phases/{pid}/readiness").json() == readiness)

    cam.patch(f"/observations/{oid}", json={"observation_text": text + " Since March."})
    a = assessment()["assessment"]
    check("an edit to the finding takes the recommendation out of use, shown with its reason",
          a["recommendations"] == [] and [u["reason"] for u in a["unavailable_authored_recommendations"]]
          == ["The finding it was written for is not currently eligible to support a recommendation."])
    assert review(oid).status_code == 200
    a = assessment()["assessment"]
    check("a new Lead review of the revised text: the fixed wording, not the old words",
          len(a["recommendations"]) == 1 and a["recommendations"][0]["text"].endswith('Since March."')
          and a["recommendations"][0]["authored_revision_id"] is None
          and len(a["unavailable_authored_recommendations"]) == 1)
    check("written again for the revised finding: in use again",
          post(cam).status_code == 200
          and assessment()["assessment"]["recommendations"][0]["text"] == WORDS)

    from peak.db.models import ConsultantRecommendationRevision as R

    refused = []
    with factory() as session:
        obj = session.get(R, rows()[0][0])
        for change in ("update", "delete"):
            try:
                if change == "update":
                    obj.recommendation_text = "changed"
                else:
                    session.delete(obj)
                session.flush()
            except PermissionError:
                refused.append(change)
            session.rollback()
    check("stored revisions cannot be updated or deleted", refused == ["update", "delete"])

    # The evidence path through the write service, with the evidence assessment the workflow builds.
    real = cr._assessment
    try:
        cr._assessment = lambda session, e, opts: _assess([], p227._inputs())
        s = next(x for x in cr._assessment(None, eid, {}).recommendation_supports
                 if x.subject_kind == "evidence")
        body = {"subject_kind": "evidence", "subject_id": "evid_1", "action": "author",
                "recommendation_text": WORDS, "support_hash": s.support_hash,
                "current_revision_id": None}
        check("an evidence-backed eligible finding: accepted", post(cam, body).status_code == 200)
        cr._assessment = lambda session, e, opts: _assess([], p227._inputs(eligible=False))
        check("an ineligible evidence finding: refused",
              code(post(cam, dict(body, subject_id="evid_1", current_revision_id=None)))
              == "finding_not_eligible")
    finally:
        cr._assessment = real
    con = sqlite3.connect(db)
    governed = con.execute("SELECT (SELECT COUNT(*) FROM evidence_references) + "
                           "(SELECT COUNT(*) FROM review_records)").fetchone()[0]
    con.close()
    check("nothing is written to the governed evidence path", governed == 0)


# --------------------------------------------------------------------------- 5. static


def static_checks():
    print("\n[5. static]")
    for path in ("peak/workspace/consultant_recommendations.py", "peak/reports/internal_assessment.py",
                 "peak/reports/final_report.py", "peak/db/consultant_recommendation_reader.py"):
        check(f"{os.path.basename(path)} imports no model client",
              not re.search(r"^\s*(import|from)\s+\S*(anthropic|openai|peak\.agents|llm)",
                            read(path), re.M | re.I))
    src = read("peak/workspace/consultant_recommendations.py")
    check("the service writes only its own table",
          set(re.findall(r'_require_allowed\("(\w+)"', src)) == {TABLE}
          and src.count("session.add(") == 1)
    check("the report path writes nothing",
          not any(re.search(r"_require_allowed|session\.add|\.commit\(", read(p))
                  for p in ("peak/reports/internal_assessment.py", "peak/reports/final_report.py",
                            "peak/reports/release_presentation.py")))
    check("no separate recommendation approval exists",
          not re.search(r"recommendation[_-]approv", read("peak/consultant_api/app.py"), re.I))
    check("the web distinguishes the consultant's words from the fixed wording, with no prefill",
          "Consultant-authored" in read("web/components/assessment-view.tsx")
          and "Fixed bounded wording" in read("web/components/assessment-view.tsx")
          and 'defaultValue={authored ? rec.text : ""}' in read("web/components/consultant-recommendation.tsx"))
    check("the Phase 228 target is in make validate",
          re.search(r"^validate: .*\bvalidate-phase228\b", read("Makefile"), re.M) is not None)


def main() -> int:
    print("Peak Phase 228 consultant-authored recommendations check")
    print("=" * 56)
    try:
        import argon2, fastapi, httpx, itsdangerous, multipart, sqlalchemy  # noqa: F401,E401
    except ImportError:
        print("  [skip] web dependencies not installed — run with PYTHON=.venv/bin/python")
        return 0
    with tempfile.TemporaryDirectory(prefix="peak_phase228_") as tmp:
        schema_checks(tmp)
        rule_checks()
        report_checks()
        app_checks(tmp)
    static_checks()

    print("\nSummary")
    print(f"  failures : {len(_failures)}")
    print("RESULT: " + ("PASS" if not _failures else "FAIL"))
    return 0 if not _failures else 1


if __name__ == "__main__":
    sys.exit(main())
