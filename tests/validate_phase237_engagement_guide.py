#!/usr/bin/env python3
"""Phase 237 — the Peak Engagement Guide (offline; temporary SQLite only).

Proves:

1. **One source of wording.** ``METHOD_GUIDE`` covers every navigator stage with purpose, activities,
   inputs, outputs, completion and next steps; consultant language only (no identifiers); the web
   reads it from the API and does not restate it.
2. **Pure calculation.** No activity, partial activity and unreadable sources give the right statuses
   (``unavailable`` is never guessed); a missing Lead blocks.
3. **In the app, as an ordinary Consultant on a training engagement.** Every stage moves as the real
   work is done through the existing routes; the next step links to the existing screen; waiting on
   someone else's approval reads as pending approval; the six readiness answers follow the package
   chain exactly; reading the guide writes nothing; release is still refused until both approvals.
4. **Training labels.** A training engagement's report and proposal files, and its draft DOCX, carry
   "INTERNAL TEST — NOT FOR CLIENT USE" and stay client-clean; a client engagement's files never do
   and are byte-identical to the unlabelled renderer.
5. **Edges.** Client engagement without a Lead; a retired training engagement; access when logged out.
6. **Static.** Every link the guide can produce is an existing page; the print page sits outside the
   workspace layout and hides its button; the nav links the guide; the target is in validate.

Exit status: 0 all checks passed; 1 a check failed.
"""

from __future__ import annotations

import io
import os
import re
import sqlite3
import sys
import tempfile
import zipfile

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TESTS = os.path.join(REPO_ROOT, "tests")
for p in (REPO_ROOT, TESTS):
    if p not in sys.path:
        sys.path.insert(0, p)

import validate_phase220_guided_evidence_capture as p220  # noqa: E402  (shared fixtures)
import validate_phase230_draft_commercial_proposal_foundation as p230  # noqa: E402
import validate_phase233_client_proposal_acceptance as p233  # noqa: E402

LABEL = "INTERNAL TEST — NOT FOR CLIENT USE"
STAGE_KEYS = ["setup", "north_star", "interviews", "observations", "lead_review",
              "recommendations", "final_report", "roadmap", "work_plans", "proposals"]
_failures = []


def check(label, ok):
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    if not ok:
        _failures.append(label)


read = p220.read


def _docx_text(data: bytes) -> str:
    from peak.reports.release_presentation import rendition_text

    return rendition_text("docx", data)


# --------------------------------------------------------------------------- 1. content


def content_checks():
    print("\n[1. one approved source of wording]")
    from peak.workspace import method_guide as mg
    from peak.reports.release_presentation import TRAINING_LABEL

    g = mg.METHOD_GUIDE
    check("the guide describes exactly the navigator's stages, in working order",
          [s["key"] for s in g["stages"]] == STAGE_KEYS)
    fields = ("purpose", "activities", "inputs", "outputs", "completion", "next_steps")
    check("every stage has purpose, activities, inputs, outputs, completion and next steps",
          all(all(s.get(f) for f in fields) for s in g["stages"]))
    check("introduction, lifecycle, review and approval, six readiness questions, checklist, "
          "training", all(g[k] for k in ("introduction", "lifecycle", "review_and_approval",
                                         "checklist", "training"))
          and [r["name"] for r in g["report_readiness"]] == [
              "Work completion", "Assessment readiness", "Report preparation", "Approval",
              "Authorization to release", "Release"])
    text = repr(g)
    check("consultant language only: no phase numbers, record ids, routes or table names",
          not re.search(r"Phase \d|_id\b|/engagements|\bSQL|\btable\b|internal_test", text))
    check("the training label is defined once and shared",
          mg.TRAINING_LABEL is TRAINING_LABEL and TRAINING_LABEL == LABEL)
    check("the wording restates the real rules (no content minimum; different approvers except "
          "training; release only after both approvals)",
          "Any active engagement can prepare a release package at any time." in text
          and "must come from different people" in text and "one person may give both" in text
          and "both the Lead approval and the Final Approver's approval" in text)
    web = "".join(read(os.path.join("web", d, f)) for d, f in (
        ("components", "guide.tsx"), ("app/(workspace)/guide", "page.tsx"),
        ("app/(workspace)/engagements/[id]/guide", "page.tsx"), ("app/print/guide", "page.tsx")))
    check("the web does not restate any stage description (it renders the API's)",
          not any(s["purpose"][:60] in web or s["completion"][:60] in web for s in g["stages"]))


# --------------------------------------------------------------------------- 2. pure


def pure_checks():
    print("\n[2. the calculation: pure, derived, never guessed]")
    from peak.workspace import engagement_guide as eg

    eng = {"id": "e1", "engagement_label": "E", "client": {"name": "C"},
           "assigned_consultant": None, "engagement_classification": "real_client",
           "source_status": "active"}
    empty = dict(engagement=eng, discovery={"discovery_enabled": True}, assessment={},
                 report_review={"packages": []}, roadmap={}, phases=[], proposals=[],
                 proposal_reviews={}, viewer={"id": "c1", "role": "consultant"})
    g = eg.compute_guide(**empty)
    st = {s["key"]: s for s in g["stages"]}
    check("no activity: every work stage not started; the missing Lead blocks setup",
          st["setup"]["status"] == "blocked"
          and all(st[k]["status"] == "not_started" for k in STAGE_KEYS if k != "setup"))
    check("a consultant cannot assign a Lead: the step names who can, with no link",
          st["setup"]["next"]["href"] is None and "Administrator" in st["setup"]["next"]["label"])
    check("the report can be prepared with no content (no invented minimum)",
          st["final_report"]["readiness"]["generation"]["eligible"] is True
          and st["final_report"]["next"]["label"] == "Prepare the release package")
    check("progress counts stages and says it authorizes nothing",
          g["progress"]["assessment"] == {"complete": 0, "total": 7}
          and "does not approve, authorize or release" in g["progress"]["note"])
    u = eg.compute_guide(**{**empty, "discovery": None, "assessment": None, "roadmap": None})
    us = {s["key"]: s["status"] for s in u["stages"]}
    check("an unreadable source makes its stages unavailable, never a guessed status",
          all(us[k] == "unavailable" for k in ("setup", "north_star", "interviews",
                                               "observations", "lead_review", "recommendations",
                                               "final_report", "roadmap"))
          and us["work_plans"] == "not_started")
    check("statuses are only the five documented values",
          set(eg.STATUSES) == {"not_started", "in_progress", "complete", "blocked",
                               "unavailable"})


# --------------------------------------------------------------------------- 3-5. app


def app_checks(tmp):
    from peak import accounts

    app, factory, _, client, db = p220._setup(tmp)  # lee = Admin, cam = Consultant
    accounts.create_consultant(factory, name="Dan Other", email="dan@example.com",
                               role="consultant", password=p220.PASSWORD)
    lee, cam, dan, anon = client("lee"), client("cam"), client("dan"), client()
    cam_id = cam.get("/auth/me").json()["consultant"]["id"]

    print("\n[3. access]")
    check("logged out: the guide and the method content are refused (401)",
          anon.get("/method-guide").status_code == 401
          and anon.get("/engagements/x/guide").status_code == 401)
    check("an ordinary Consultant reads the method guide",
          cam.get("/method-guide").status_code == 200
          and cam.get("/method-guide").json()["guide"]["title"] == "Peak Engagement Guide")

    # A Consultant's training engagement, through the existing Phase 215 routes.
    cid = cam.post("/clients", json={"organization_label": "Practice Co (fictional)",
                                     "internal_test": True}).json()["client"]["id"]
    eid = cam.post("/engagements", json={"client_id": cid, "engagement_label": "Practice run",
                                         "internal_test": True, "internal_test_confirmed": True}
                   ).json()["engagement"]["id"]
    base = f"/engagements/{eid}"

    def guide(c=cam, e=eid):
        r = c.get(f"/engagements/{e}/guide")
        assert r.status_code == 200, r.text
        return r.json()["guide"]

    def stages(g):
        return {s["key"]: s for s in g["stages"]}

    def counts():
        return p220._counts(db)

    print("\n[3a. a new training engagement]")
    before = counts()
    g = guide()
    s = stages(g)
    check("an ordinary Consultant opens it: training, Lead is the creator",
          g["training"] and g["training_label"] == LABEL and g["viewer_is_lead"]
          and g["engagement"] == {"id": eid, "name": "Practice run",
                                  "client": "Practice Co (fictional)", "training": True,
                                  "deleted": False})
    check("setup complete (a Lead); contacts are offered as optional",
          s["setup"]["status"] == "complete" and s["setup"]["next"]["optional"])
    check("the recommended next step is the first required one: set the North Star, on the "
          "overview", g["next_step"]["stage"] == "north_star"
          and g["next_step"]["href"] == f"{base}#north-star")
    check("reading the guide writes nothing", counts() == before)

    print("\n[3b. intake: North Star, an unfinished interview, then completed]")
    assert cam.patch(f"{base}/north-star", json={"north_star": "Same-day receiving"}
                     ).status_code == 200
    sid = cam.post(f"{base}/sessions", json={"interviewee_name": "Pat Fictional"}
                   ).json()["session"]["id"]
    s = stages(guide())
    check("North Star complete; the unfinished interview is in progress and links to resume it",
          s["north_star"]["status"] == "complete" and s["interviews"]["status"] == "in_progress"
          and s["interviews"]["next"]["href"] == f"/interviews/{sid}"
          and "Pat Fictional" in s["interviews"]["next"]["label"])
    done = cam.post(f"/sessions/{sid}/complete")  # the temporary database seeds no questions
    assert done.status_code == 200, done.text
    check("a completed interview completes the stage",
          stages(guide())["interviews"]["status"] == "complete")

    print("\n[3c. observation and Lead review]")
    oid = cam.post(f"{base}/observations", json={"observation_text": "Receipts are keyed a day "
                                                 "late."}).json()["observation"]["id"]
    g = guide()
    s = stages(g)
    check("observation recorded; Lead review in progress, linking to the observation",
          s["observations"]["status"] == "complete" and s["lead_review"]["status"] == "in_progress"
          and s["lead_review"]["next"]["href"] == f"/observations/{oid}/edit"
          and not s["lead_review"]["waiting_on_approval"])
    sd = stages(guide(dan))
    check("another consultant sees it as pending the Lead's approval, not missing work",
          sd["lead_review"]["waiting_on_approval"] and sd["lead_review"]["next"]["waiting"])
    check("no eligible finding yet: recommendations not started",
          s["recommendations"]["status"] == "not_started")
    from peak.workspace.engagement_guide import _sentences
    w = s["final_report"]["readiness"]["work"]
    check("work completion reads as sentences: no stray '.;', each item ends with one full stop",
          len(w["open_items"]) == 2 and ";" not in w["summary"] and ".." not in w["summary"]
          and w["summary"] == _sentences(w["open_items"]) and w["summary"].endswith(".")
          and _sentences(["No interview yet.", "1 observation not yet reviewed"])
          == "No interview yet. 1 observation not yet reviewed.")
    st = cam.get(f"/observations/{oid}/lead-review").json()["lead_review"]
    assert cam.post(f"/observations/{oid}/lead-review", json={
        "decision": "approve_internal", "reliability": "medium",
        "statement_hash": st["statement_hash"], "current_review_id": None}).status_code == 200
    s = stages(guide())
    check("after the Lead approves: review complete, one recommendation",
          s["lead_review"]["status"] == "complete" and s["recommendations"]["status"] == "complete"
          and s["final_report"]["readiness"]["assessment"]["recommendations"] == 1)

    print("\n[3d. Final Report: the six readiness answers follow the package chain]")
    r = s["final_report"]["readiness"]
    check("before a package: preparable, nothing to approve, not authorized, not released",
          s["final_report"]["status"] == "not_started" and r["generation"]["eligible"]
          and r["approval"]["package_number"] is None and not r["authorization"]["granted"]
          and not r["release"]["released"])
    pkg = cam.post(f"{base}/final-report/packages").json()["package"]
    refused = cam.post(f"/release-packages/{pkg['id']}/release",
                       json={"package_hash": pkg["package_hash"]})
    check("the guide does not open the gate: release before approvals is still refused",
          refused.status_code == 422 and p220.code(refused) == "approvals_required")
    s = stages(guide())
    r = s["final_report"]["readiness"]
    check("prepared: approvable, the next step is the Lead approval, not yet authorized",
          s["final_report"]["status"] == "in_progress" and r["approval"]["ready"]
          and not r["authorization"]["granted"]
          and s["final_report"]["next"]["href"] == f"{base}/final-report"
          and "Lead approval" in s["final_report"]["next"]["label"])
    check("prepared: the approval answer says the package awaits the Lead approval",
          r["approval"]["status"] == "pending"
          and r["approval"]["summary"] == "Package 1 is awaiting the Lead approval.")
    sd = stages(guide(dan))
    check("to anyone else the Lead approval reads as pending approval",
          sd["final_report"]["waiting_on_approval"])
    body = {"decision": "approved", "package_hash": pkg["package_hash"], "reviewed_rendition": "web"}
    assert cam.post(f"/release-packages/{pkg['id']}/lead-approval", json=body).status_code == 200
    s = stages(guide())
    check("Lead approved: designate a Final Approver (training allows yourself)",
          s["final_report"]["readiness"]["authorization"]["lead_approved"]
          and s["final_report"]["next"]["label"] == "Designate the Final Approver"
          and any("may designate themselves" in m for m in s["final_report"]["missing"]))
    assert cam.post(f"/release-packages/{pkg['id']}/final-approver",
                    json={"consultant_id": cam_id}).status_code == 200
    assert cam.post(f"/release-packages/{pkg['id']}/final-approval", json=body).status_code == 200
    s = stages(guide())
    r = s["final_report"]["readiness"]
    check("both approvals: authorized, not yet released; next is the release",
          r["authorization"]["granted"] and not r["release"]["released"]
          and s["final_report"]["next"]["label"] == "Release the report")
    check("both approvals: the approval answer states the recorded approvals, not 'can be reviewed'",
          r["approval"]["status"] == "recorded"
          and r["approval"]["summary"].startswith("Both approvals are recorded for package 1")
          and "can be reviewed" not in r["approval"]["summary"] and not guide()["report_complete"])
    assert cam.post(f"/release-packages/{pkg['id']}/release",
                    json={"package_hash": pkg["package_hash"]}).status_code == 200
    g = guide()
    s = stages(g)
    check("released: the stage is complete, the path to the report is complete",
          s["final_report"]["status"] == "complete"
          and s["final_report"]["readiness"]["release"]["current_matches_release"]
          and g["progress"]["assessment"]["complete"] == 7 and g["current_stage"] is None)
    n = g["next_step"]
    check("released: the report workflow is complete; the next step is optional follow-on work, "
          "labelled optional, never an earlier intake step",
          g["report_complete"] and n is not None and n["optional"]
          and n["stage"] in ("roadmap", "work_plans", "proposals")
          and n["stage"] not in ("setup", "north_star", "interviews"))
    cam.post(f"{base}/observations", json={"observation_text": "Dock doors are unlabelled."})
    g = guide()
    check("after a later change the report is no longer complete",
          not g["report_complete"] and g["progress"]["assessment"]["complete"] < 7)
    s = stages(g)
    check("a later change to the draft: a new package is needed, with its own approvals",
          s["final_report"]["status"] == "in_progress"
          and s["final_report"]["next"]["label"] == "Prepare a new release package"
          and s["final_report"]["readiness"]["release"]["released"]
          and not s["final_report"]["readiness"]["release"]["current_matches_release"])

    print("\n[4. training labels in generated files]")
    web = cam.get(f"/release-packages/{pkg['id']}/web")
    docx = cam.get(f"/release-packages/{pkg['id']}/docx")
    full = cam.get(f"/release-packages/{pkg['id']}").json()["package"]
    check("the training report's web and DOCX files carry the label (banner and footer)",
          web.text.count(LABEL) == 2 and _docx_text(docx.content).count(LABEL) == 2)
    check("and are still client-clean, so approval and release worked unchanged",
          full["client_problems"] == [] and full["state"] == "released")
    check("the training DOCX file name says so",
          'filename="internal-test-' in docx.headers["content-disposition"])
    draft = cam.get(f"{base}/final-report.docx")
    check("the training draft DOCX carries the label too",
          LABEL in _docx_text(draft.content)
          and 'filename="internal-test-final-report-' in draft.headers["content-disposition"])

    # A client engagement: Admin creates it under a real client and assigns the Consultant.
    rcid = lee.post("/clients", json={"organization_label": "Acme (synthetic)"}).json()["client"]["id"]
    reid = lee.post("/engagements", json={"client_id": rcid, "engagement_label": "Acme review",
                                          "assigned_consultant_id": cam_id}
                    ).json()["engagement"]["id"]
    rpkg = cam.post(f"/engagements/{reid}/final-report/packages").json()["package"]
    rweb = cam.get(f"/release-packages/{rpkg['id']}/web")
    rdocx = cam.get(f"/release-packages/{rpkg['id']}/docx")
    check("a client engagement's files never carry the label",
          LABEL not in rweb.text and LABEL not in _docx_text(rdocx.content)
          and LABEL not in _docx_text(cam.get(f"/engagements/{reid}/final-report.docx").content)
          and 'filename="internal-test-' not in rdocx.headers["content-disposition"])
    from peak.workspace import approvals, artifacts

    con = sqlite3.connect(db)
    content = con.execute("SELECT content_canonical FROM artifact_versions WHERE id = ?",
                          (rpkg["artifact_version_id"],)).fetchone()[0]
    con.close()
    import json

    plain = approvals.render_final_report_renditions(
        artifacts.final_report_from_content(json.loads(content)))
    check("and are byte-identical to the unlabelled renderer",
          plain["web"][3] == rweb.content and plain["docx"][3] == rdocx.content)
    rg = guide(cam, reid)
    check("the client engagement's guide: no training label, different approvers required",
          not rg["training"] and rg["training_label"] is None
          and any("different people" in q for q in stages(rg)["final_report"]["requirements"]))

    # Proposals use the same label rule.
    from peak.reports import proposal_document as pd

    item = cam.post(f"{base}/roadmap-items", json=p230.WORK).json()["roadmap_item"]["id"]
    prop = cam.post(f"{base}/proposals", json={**p230.DRAFT, "roadmap_item_ids": [item],
                                                "commercial_terms": p233.FIXED}).json()["proposal"]
    ver = cam.post(f"/proposals/{prop['id']}/versions",
                   json={"draft_id": prop["draft"]["id"]}).json()["version"]
    ppkg = cam.post(f"/proposals/{prop['id']}/packages",
                    json={"artifact_version_id": ver["id"]}).json()["package"]
    pweb = cam.get(f"/release-packages/{ppkg['id']}/web")
    pdocx = cam.get(f"/release-packages/{ppkg['id']}/docx")
    check("a training proposal's files carry the label and stay client-clean",
          pweb.text.count(LABEL) == 2 and _docx_text(pdocx.content).count(LABEL) == 2
          and ppkg["client_problems"] == [])
    s = stages(guide())
    check("the guide follows the proposal's own chain (next: its Lead approval)",
          s["proposals"]["status"] == "in_progress"
          and s["proposals"]["next"]["href"] == f"{base}/proposals/{prop['id']}"
          and "Lead approval" in s["proposals"]["next"]["label"])
    from peak.reports.final_report_html import training_banner_html

    con = sqlite3.connect(db)
    pcontent = json.loads(con.execute("SELECT content_canonical FROM artifact_versions WHERE id = ?",
                                      (ver["id"],)).fetchone()[0])
    con.close()
    plain_web = pd.renditions(pcontent)["web"][3].decode("utf-8")
    labelled = pweb.content.decode("utf-8")
    check("the label is the only difference: the labelled file minus banner and footer label is "
          "the unlabelled file, byte for byte",
          LABEL not in plain_web and labelled.replace(training_banner_html(), "", 1)
          .replace(f"{LABEL} · ", "", 1) == plain_web)

    print("\n[5. edges]")
    nolead = lee.post("/engagements", json={"client_id": rcid, "engagement_label": "No lead"}
                      ).json()["engagement"]["id"]
    s = stages(guide(cam, nolead))
    check("no Lead: a Consultant is told an Administrator assigns one; an Admin gets the edit page",
          s["setup"]["status"] == "blocked" and s["setup"]["next"]["href"] is None
          and stages(guide(lee, nolead))["setup"]["next"]["href"]
          == f"/engagements/{nolead}/edit")
    assert lee.post(f"{base}/internal-test-deletion",
                    json={"confirm_engagement_label": "Practice run"}).status_code == 200
    g = guide()
    check("a retired training engagement: readable, accepts no work, no next step",
          g["engagement"]["deleted"] and not g["accepts_work"] and g["next_step"] is None
          and stages(g)["final_report"]["status"] == "blocked")
    before = counts()
    for who in (cam, dan, lee):
        guide(who), guide(who, reid), guide(who, nolead)
    check("reading the guide, by anyone and for any engagement, writes no row", counts() == before)


# --------------------------------------------------------------------------- 6. static


def _route_exists(href: str) -> bool:
    """Does an existing web page serve this guide link?"""
    path = href.split("#")[0].split("?")[0]
    patterns = [
        (r"^/engagements/[^/]+$", "app/(workspace)/engagements/[id]/page.tsx"),
        (r"^/engagements/[^/]+/(contacts|interviews|observations|assessment|roadmap|proposals|"
         r"work-plans|final-report|guide|edit)$", None),
        (r"^/engagements/[^/]+/interviews/new$",
         "app/(workspace)/engagements/[id]/interviews/new/page.tsx"),
        (r"^/engagements/[^/]+/proposals/[^/]+$",
         "app/(workspace)/engagements/[id]/proposals/[proposalId]/page.tsx"),
        (r"^/interviews/[^/]+$", "app/(workspace)/interviews/[id]/page.tsx"),
        (r"^/observations/[^/]+/edit$", "app/(workspace)/observations/[id]/edit/page.tsx"),
        (r"^/phases/[^/]+$", "app/(workspace)/phases/[id]/page.tsx"),
        (r"^/phases/[^/]+/setup$", "app/(workspace)/phases/[id]/setup/page.tsx"),
    ]
    for pattern, page in patterns:
        m = re.match(pattern, path)
        if m:
            if page is None:
                page = f"app/(workspace)/engagements/[id]/{m.group(1)}/page.tsx"
            return os.path.exists(os.path.join(REPO_ROOT, "web", page))
    return False


def static_checks():
    print("\n[6. static: links, print page, navigation, validate]")
    src = read("peak/workspace/engagement_guide.py")
    hrefs = set(re.findall(r'f"(\{base\}[^"]*|/(?:interviews|observations|phases)/[^"]*)"', src))
    concrete = {h.replace("{base}", "/engagements/E").replace("{s['id']}", "S")
                .replace("{awaiting[0]['observation_id']}", "O")
                .replace("{active[0]['id']}", "P").replace("{planned[0]['id']}", "P")
                .replace("{p['id']}", "Q") for h in hrefs}
    check(f"every link the guide produces ({len(concrete)}) is an existing page",
          concrete and all(_route_exists(h) for h in concrete))
    check("the guide writes nothing: no session.add, commit or insert in the calculation",
          not re.search(r"session\.add|\.commit\(|\bsa\.insert|_require_allowed|\.execute\(", src))
    print_page = read("web/app/print/guide/page.tsx")
    check("the print page is outside the workspace layout (no navigation or chrome printed)",
          os.path.exists(os.path.join(REPO_ROOT, "web/app/print/guide/page.tsx"))
          and not os.path.exists(os.path.join(REPO_ROOT, "web/app/(workspace)/print")))
    check("US Letter, page numbers, a point-in-time snapshot label, and a button hidden in print",
          "size: letter" in print_page and "counter(page)" in print_page
          and "Point-in-time record" in print_page
          and "print:hidden" in read("web/components/print-button.tsx"))
    check("the snapshot shows names and statuses, never record ids or links",
          "GuideStageCard key={s.key} stage={s} print" in print_page
          and "{!print && stage.next" in read("web/components/guide.tsx"))
    check("statuses are shown with a symbol and words, not colour alone",
          all(w in read("web/components/guide.tsx") for w in
              ("Complete", "In progress", "Not started", "Blocked", "Pending approval")))
    check("the guide is in the main navigation and the engagement navigation",
          'href: "/guide"' in read("web/components/workspace-nav.tsx")
          and "/guide`" in read("web/components/engagement-nav.tsx"))
    check("the overview shows the next step with a Continue link",
          "Continue" in read("web/app/(workspace)/engagements/[id]/page.tsx")
          and "/guide`" in read("web/app/(workspace)/engagements/[id]/page.tsx"))
    check("make validate runs this check",
          "tests/validate_phase237_engagement_guide.py" in read("Makefile"))


def main() -> int:
    content_checks()
    pure_checks()
    with tempfile.TemporaryDirectory() as tmp:
        app_checks(tmp)
    static_checks()
    print(f"\nPhase 237 engagement guide: {'FAIL' if _failures else 'PASS'} "
          f"({len(_failures)} failure(s))")
    return 1 if _failures else 0


if __name__ == "__main__":
    sys.exit(main())
