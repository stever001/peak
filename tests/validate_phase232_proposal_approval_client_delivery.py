#!/usr/bin/env python3
"""Phase 232: proposal approval and client delivery (offline; temporary SQLite and store only).

Proves:

1. **Eligibility.** Only the latest fixed proposal version with scope, fees and payment terms can be
   packaged; unpriced and incomplete versions, older versions and stale roadmap sources are refused.
2. **Renditions.** Web and DOCX come from one block model of the stored version: the same words in
   the same order, exact fees and the hourly-estimate wording, and no identifier, provenance,
   internal-draft label or approval history. Deterministic; the stored bytes are served unchanged.
3. **Approvals.** The Phase 213 chain, unchanged: the Lead Consultant, then a different designated
   Final Approver, each bound to the exact package hash (version content hash and both rendition
   hashes); wrong actor, order, hash, anonymous and premature acts refused.
4. **Currency at every act.** A newer version, or a source that stops being suitable, refuses the
   approvals and the release. A change needs a new package with new approvals.
5. **Release and history.** Release is recorded; the released package, its renditions and its
   approval history never change, also after newer packages. Release is not acceptance: no phase,
   task, roadmap or engagement change, and no acceptance, signature, payment or e-mail route.
6. **Final Report.** It still packages, approves and releases end to end, and its modules are
   untouched.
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
import validate_phase230_draft_commercial_proposal_foundation as p230  # noqa: E402

read, code = p220.read, p220.code
DRAFT = p230.DRAFT
HOURLY = {"pricing_method": "hourly", "hourly_rate": "187.50", "estimated_hours": "37.25",
          "payment_schedule": ["Monthly, for hours worked"],
          "payment_terms": "Invoices are due within 30 days of issue."}
FIXED = {"pricing_method": "fixed_fee", "fixed_fee": "12500",
         "payment_terms": "50% at the start, 50% on delivery of the handover notes."}
_failures = []


def check(label, ok):
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    if not ok:
        _failures.append(label)


def in_order(text: str, parts) -> bool:
    """Every part occurs in ``text``, in the given order."""
    at = 0
    for part in parts:
        found = text.find(part, at)
        if found < 0:
            return False
        at = found + len(part)
    return True


def app_checks(tmp):
    from peak.reports import proposal_document as pd
    from peak.reports.release_presentation import rendition_text
    from peak.workspace import approvals, artifacts, proposals as pr

    app, factory, store, client, db = p220._setup(tmp)
    lee, cam, anon = client("lee"), client("cam"), client()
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

    def item(title):
        r = lee.post(f"/engagements/{eid}/roadmap-items", json={**p230.WORK, "title": title})
        return r.json()["roadmap_item"]["id"]

    def proposal(item_id, **kw):
        return cam.post(f"/engagements/{eid}/proposals",
                        json={**DRAFT, "roadmap_item_ids": [item_id], **kw}).json()["proposal"]

    def revise(prop, **kw):
        body = {**DRAFT, "roadmap_item_ids": prop["draft"]["content"]["roadmap_item_ids"],
                "base_draft_id": prop["draft"]["id"], **kw}
        return cam.post(f"/proposals/{prop['id']}/drafts", json=body).json()["proposal"]

    def fix(prop):
        return cam.post(f"/proposals/{prop['id']}/versions",
                        json={"draft_id": prop["draft"]["id"]}).json()["version"]

    def review(pid):
        return cam.get(f"/proposals/{pid}/packages").json()["review"]

    def prepare(pid, version_id, c=cam):
        return c.post(f"/proposals/{pid}/packages", json={"artifact_version_id": version_id})

    def decide(c, pkg, level, hash_=None, decision="approved", rendition="web"):
        return c.post(f"/release-packages/{pkg['id']}/{level}",
                      json={"decision": decision, "package_hash": hash_ or pkg["package_hash"],
                            "reviewed_rendition": rendition})

    def designate(c, pkg, who):
        return c.post(f"/release-packages/{pkg['id']}/final-approver", json={"consultant_id": who})

    def release(c, pkg, hash_=None):
        return c.post(f"/release-packages/{pkg['id']}/release",
                      json={"package_hash": hash_ or pkg["package_hash"]})

    def history(pkg_id):
        return {t: q(f"SELECT * FROM {t} WHERE release_package_id = ? ORDER BY id", pkg_id)
                for t in ("artifact_renditions", "artifact_approvals",
                          "artifact_final_approver_designations", "artifact_releases")} | {
            "package": q("SELECT * FROM artifact_release_packages WHERE id = ?", pkg_id)}

    workflow_before = {t: q(f"SELECT * FROM {t} ORDER BY id") for t in (
        "engagement_phases", "phase_tasks", "engagements")}

    # ------------------------------------------------------------------ 1. eligibility
    print("\n[1. eligibility]")
    a_item = item("Dock scanner pilot")
    a = proposal(a_item)
    pid = a["id"]
    v1 = fix(a)
    rv = review(pid)
    check("an unpriced version cannot be packaged; the review says why",
          rv["can_prepare"] is False and any("fees" in b for b in rv["prepare_blockers"])
          and code(prepare(pid, v1["id"])) == "artifact_not_releasable")
    a = revise(a, commercial_terms={**FIXED, "payment_terms": None})
    v2 = fix(a)
    check("a priced version without payment terms cannot be packaged",
          code(prepare(pid, v2["id"])) == "artifact_not_releasable"
          and any("payment terms" in b for b in review(pid)["prepare_blockers"]))
    a = revise(a, commercial_terms=HOURLY)
    v3 = fix(a)
    check("an older version cannot be packaged once a newer one exists",
          code(prepare(pid, v1["id"])) in ("artifact_not_releasable", "proposal_version_superseded")
          and code(prepare(pid, v2["id"])) in ("artifact_not_releasable",
                                                "proposal_version_superseded"))
    check("a version of another proposal, or none, is refused; logged out is refused",
          code(prepare(pid, "artv_nope")) == "invalid_field"
          and anon.post(f"/proposals/{pid}/packages",
                        json={"artifact_version_id": v3["id"]}).status_code == 401)
    check("no package was written by any refusal",
          q("SELECT COUNT(*) FROM artifact_release_packages") == [(0,)])
    rv = review(pid)
    check("the complete latest version is eligible",
          rv["can_prepare"] is True and rv["prepare_blockers"] == []
          and rv["latest_version"]["id"] == v3["id"])
    r = prepare(pid, v3["id"])
    p1 = r.json()["package"]
    check("a package is prepared for it: version, content hash, two stored renditions",
          r.status_code == 201 and p1["created"] is True and p1["state"] == "prepared"
          and p1["artifact_version_id"] == v3["id"] and p1["content_hash"] == v3["content_hash"]
          and p1["hash_verified"] is True and p1["client_problems"] == []
          and set(p1["renditions"]) == {"web", "docx"})
    check("preparing the same package again creates nothing",
          prepare(pid, v3["id"]).json()["package"]["created"] is False
          and q("SELECT COUNT(*) FROM artifact_release_packages") == [(1,)])

    # Stale source: a second proposal whose roadmap item is declined.
    b_item = item("Cycle count work")
    b = revise(proposal(b_item), commercial_terms=FIXED)
    bv = fix(b)
    b_pkg = prepare(b["id"], bv["id"]).json()["package"]
    check("the second proposal's package is prepared, and the Lead approves it",
          decide(cam, b_pkg, "lead-approval").status_code == 200)
    assert cam.post(f"/roadmap-items/{b_item}/decision", json={"status": "declined"}).status_code == 200
    assert designate(cam, b_pkg, lee_id).status_code == 200
    check("a stale roadmap source refuses the final approval",
          code(decide(lee, b_pkg, "final-approval")) == "proposal_requires_reassessment")
    check("a stale source refuses a new package and the review explains it",
          code(prepare(b["id"], bv["id"])) == "proposal_requires_reassessment"
          and review(b["id"])["can_prepare"] is False
          and any("no longer suitable" in x for x in review(b["id"])["prepare_blockers"]))
    check("a rejection is still possible for the stale package",
          decide(lee, b_pkg, "final-approval", decision="rejected").json()["package"]["state"]
          == "rejected")

    # ------------------------------------------------------------------ 2. renditions
    print("\n[2. client renditions]")
    web = cam.get(f"/release-packages/{p1['id']}/web")
    docx = cam.get(f"/release-packages/{p1['id']}/docx")
    stored = {"web": web.content, "docx": docx.content}
    texts = {k: rendition_text(k, v) for k, v in stored.items()}
    content = cam.get(f"/proposal-versions/{v3['id']}").json()["version"]["content"]
    blocks = pd.client_blocks(content)
    words = []
    for kind, value in blocks:
        if kind == "bullets":
            words += value
        elif kind == "table":
            words += [x for row in value for x in row]
        else:
            words.append(value)
    words = [" ".join(w.split()) for w in words if w]
    check("both renditions carry every block of the one client document, in the same order",
          web.status_code == docx.status_code == 200
          and in_order(texts["web"], words) and in_order(texts["docx"], words))
    web_body = rendition_text("web", re.search(rb"<main>.*</main>", web.content, re.S).group(0))
    check("the web page body and the DOCX have exactly the same text, apart from page numbers",
          web_body + " · Page PAGE 1 of NUMPAGES 1" == texts["docx"])
    fee = ["Hourly", "$187.50 per hour", "37.25", "$6,984.38 (estimate, not a maximum)", "USD",
           pr.HOURLY_FEE_STATEMENT, "Monthly, for hours worked", HOURLY["payment_terms"]]
    check("fees are exact: rate, hours, the calculated estimate and its qualification, terms",
          all(in_order(texts[k], fee) for k in texts)
          and content["commercial_terms"]["estimated_total_fees"] == "6984.38")
    check("scope, deliverables, exclusions and the recorded roadmap framing are carried as stored",
          all(x in texts["web"] and x in texts["docx"] for x in (
              DRAFT["scope_of_services"], DRAFT["deliverables"][0], DRAFT["exclusions"][0],
              p230.WORK["problem_framing"], p230.WORK["expected_outcome"],
              pr.STATEMENTS[0], pr.STATEMENTS[1])))
    ids = {pid, eid, a_item, cam_id, lee_id, v3["id"], p1["id"], p1["package_hash"],
           content["client"]["client_id"], v3["content_hash"]}
    check("no identifier, hash, provenance map or internal-draft label in either rendition",
          not any(i in texts[k] for i in ids for k in texts)
          and not any(m in texts[k] for m in (pr.DELIVERY_STATUS_LABEL, pr.STATEMENTS[4],
                                               pr.STATEMENTS[3], pr.PRICED_TERMS_STATEMENT,
                                               "source_facts", "consultant_framing")
                      for k in texts))
    check("no approval history in the renditions (approver names, decisions, fingerprints)",
          not any(x in texts[k] for x in ("Lead Consultant", "Final Approver", "Approved by",
                                          "Lee Lead") for k in texts))
    check("renditions are deterministic: re-rendering the stored content gives the stored bytes",
          pd.render_html(content) == stored["web"] and pd.render_docx(content) == stored["docx"]
          and approvals._sha256(stored["web"]) == p1["renditions"]["web"]["rendition_hash"])
    check("the DOCX is named for the client and title, and served as an attachment",
          docx.headers["content-disposition"].startswith("attachment")
          and p1["renditions"]["docx"]["file_name"].startswith("proposal-")
          and "Synthetic Alpha".lower().replace(" ", "-") in p1["renditions"]["docx"]["file_name"])
    check("renditions are served only to signed-in consultants",
          anon.get(f"/release-packages/{p1['id']}/web").status_code == 401
          and anon.get(f"/release-packages/{p1['id']}/docx").status_code == 401)

    # ------------------------------------------------------------------ 3. approvals
    print("\n[3. sequential approvals bound to the exact package]")
    check("nothing before the Lead: no designation, final approval or release",
          code(designate(cam, p1, lee_id)) == "lead_approval_required"
          and code(decide(lee, p1, "final-approval")) == "lead_approval_required"
          and code(release(cam, p1)) == "approvals_required")
    check("only the engagement's Lead Consultant gives the Lead approval",
          code(decide(lee, p1, "lead-approval")) == "not_lead_consultant"
          and anon.post(f"/release-packages/{p1['id']}/lead-approval",
                        json={"decision": "approved"}).status_code == 401)
    check("an approval for a different package hash is refused",
          code(decide(cam, p1, "lead-approval", hash_="0" * 64)) == "hash_mismatch")
    lead = decide(cam, p1, "lead-approval", rendition="docx").json()["package"]
    check("the Lead approval is recorded on the exact version and package hash",
          lead["state"] == "lead_approved"
          and lead["lead_decision"]["package_hash"] == p1["package_hash"]
          and lead["lead_decision"]["content_hash"] == v3["content_hash"]
          and lead["lead_decision"]["reviewed_rendition"] == "docx")
    check("the Lead cannot also be the Final Approver (real client engagement)",
          code(designate(cam, p1, cam_id)) == "same_human")
    assert designate(cam, p1, lee_id).status_code == 200
    check("only the designated Final Approver decides, on the same package hash",
          code(decide(cam, p1, "final-approval")) in ("same_human", "not_designated_final_approver")
          and code(decide(lee, p1, "final-approval", hash_="0" * 64)) == "hash_mismatch")
    final = decide(lee, p1, "final-approval").json()["package"]
    check("the Final Approver approves the same package",
          final["state"] == "final_approved"
          and final["final_decision"]["package_hash"] == final["lead_decision"]["package_hash"]
          == p1["package_hash"])

    # ------------------------------------------------------------------ 4/5. release and history
    print("\n[4-5. release, currency and history]")
    check("release needs the exact package hash and an approver",
          code(release(lee, p1, hash_="0" * 64)) == "hash_mismatch")
    rel = release(lee, p1)
    released = rel.json()["package"]
    check("the Final Approver releases it; the release binds both approvals and the package hash",
          rel.status_code == 200 and released["state"] == "released"
          and released["release"]["package_hash"] == p1["package_hash"]
          and q("SELECT lead_approval_id, final_approval_id FROM artifact_releases "
                "WHERE release_package_id = ?", p1["id"])
          == [(released["lead_decision"]["id"], released["final_decision"]["id"])])
    rv = review(pid)
    check("the review shows the released package; release is not acceptance or authorization",
          rv["released_package_id"] == p1["id"] and rv["client_acceptance"] is False
          and rv["authorized_work"] is False)
    check("a released package takes no further act",
          code(decide(cam, p1, "lead-approval")) == "already_released"
          and code(release(lee, p1)) == "already_released")
    p1_history = history(p1["id"])
    check("release created no phase or task and changed no engagement or roadmap status",
          {t: q(f"SELECT * FROM {t} ORDER BY id") for t in workflow_before} == workflow_before
          and q("SELECT status FROM roadmap_items WHERE id = ?", a_item) == [("proposed",)])

    # A change to the content needs a new version, a new package and new approvals.
    a = revise(a, commercial_terms={**HOURLY, "estimated_hours": "40"})
    v4 = fix(a)
    p2 = prepare(pid, v4["id"]).json()["package"]
    check("a changed proposal gets a new package that supersedes the released one, with no "
          "approvals carried over",
          p2["created"] is True and p2["supersedes_package_id"] == p1["id"]
          and p2["state"] == "prepared" and p2["lead_decision"] is None
          and p2["package_hash"] != p1["package_hash"])
    a = revise(a, commercial_terms={**HOURLY, "estimated_hours": "41"})
    fix(a)
    check("an approval of a package whose version is no longer the latest is refused",
          code(decide(cam, p2, "lead-approval")) == "proposal_version_superseded"
          and q("SELECT COUNT(*) FROM artifact_approvals WHERE release_package_id = ?",
                p2["id"]) == [(0,)])
    check("the released package, its renditions and its approval history are unchanged",
          history(p1["id"]) == p1_history
          and cam.get(f"/release-packages/{p1['id']}").json()["package"]["state"] == "released"
          and cam.get(f"/release-packages/{p1['id']}/web").content == stored["web"]
          and review(pid)["released_package_id"] == p1["id"])
    check("stored versions are unchanged and still verify",
          all(cam.get(f"/proposal-versions/{v['id']}").json()["version"]["hash_verified"]
              for v in (v1, v2, v3, v4)))
    from peak.db.models import ArtifactVersion
    from peak.workspace.service import WorkspaceError

    refused = []
    with factory() as session:
        for vid in (v1["id"], v2["id"], None):
            try:
                approvals._require_releasable(session, pid, session.get(ArtifactVersion, vid)
                                              if vid else None)
                refused.append(False)
            except WorkspaceError as exc:
                refused.append(exc.code == "artifact_not_releasable")
    check("the release guard still refuses an unpriced or incomplete proposal version, or none",
          refused == [True, True, True])
    return dict(lee=lee, cam=cam, eid=eid, factory=factory, app=app, pid=pid, cam_id=cam_id,
                lee_id=lee_id)


def final_report_checks(ctx):
    print("\n[6. Final Report compatibility]")
    from peak.workspace import approvals

    lee, cam, eid = ctx["lee"], ctx["cam"], ctx["eid"]
    review = cam.get(f"/engagements/{eid}/final-report/packages").json()["review"]
    check("the Final Report review lists no proposal package",
          all(p["artifact_id"] != ctx["pid"] for p in review["packages"]))
    new = cam.post(f"/engagements/{eid}/final-report/packages").json()["package"]
    body = {"decision": "approved", "package_hash": new["package_hash"], "reviewed_rendition": "web"}
    ok = cam.post(f"/release-packages/{new['id']}/lead-approval", json=body).status_code == 200
    ok &= cam.post(f"/release-packages/{new['id']}/final-approver",
                   json={"consultant_id": ctx["lee_id"]}).status_code == 200
    ok &= lee.post(f"/release-packages/{new['id']}/final-approval", json=body).status_code == 200
    rel = lee.post(f"/release-packages/{new['id']}/release",
                   json={"package_hash": new["package_hash"]})
    check("the Final Report still packages, approves (two humans) and releases",
          ok and rel.status_code == 200 and rel.json()["package"]["state"] == "released"
          and approvals.get_released_package(ctx["factory"], eid)["id"] == new["id"]
          and new["client_problems"] == [])
    check("the Final Report modules do not mention proposals",
          not any("proposal" in read(p).lower() for p in (
              "peak/reports/final_report.py", "peak/reports/final_report_html.py",
              "peak/reports/final_report_docx.py", "peak/reports/release_presentation.py",
              "peak/reports/internal_assessment.py")))


def static_checks(ctx):
    print("\n[7. boundaries and static]")
    app = ctx["app"]
    # Phase 233 later added /proposals/{id}/acceptance: a recorded client acceptance, still with
    # no signature, e-mail, payment, phase, public link or work authorization. Phase 234 later
    # added /proposals/{id}/work-authorization: a deliberate Lead or Admin act, never automatic.
    check("no signature, e-mail, payment, invoice, phase or public-link route for proposals",
          not [r.path for r in app.routes if "proposal" in getattr(r, "path", "")
               and re.search(r"accept|sign|email|mail|payment|invoice|phase|task|public|share|"
                             r"portal|authoriz", r.path)
               and r.path not in ("/proposals/{proposal_id}/acceptance",
                                  "/proposals/{proposal_id}/work-authorization")])
    check("exactly two new proposal routes; approvals use the existing release-package routes",
          sorted({r.path for r in app.routes if "/proposals/{proposal_id}/packages" in
                  getattr(r, "path", "")}) == ["/proposals/{proposal_id}/packages"])
    versions = sorted(f for f in os.listdir(os.path.join(REPO_ROOT, "alembic", "versions"))
                      if f.endswith(".py"))
    check("no migration in Phase 232: 029 is the latest before Phase 233's 030, 234's 031 and "
          "236's 032",
          [v for v in versions if v[:3] > "029"] in ([], ["030_proposal_acceptances.py"],
                                                     ["030_proposal_acceptances.py",
                                                      "031_proposal_work_authorizations.py"],
                                                     ["030_proposal_acceptances.py",
                                                      "031_proposal_work_authorizations.py",
                                                      "032_consultant_credential_recovery.py"]))
    doc = read("peak/reports/proposal_document.py")
    check("the proposal renderer composes nothing: no database, model or float",
          not re.search(r"^\s*(?:from|import)\s+peak\.db|anthropic|openai|\bfloat\(", doc, re.M)
          and "Decimal" in doc)
    src = read("peak/workspace/approvals.py")
    check("approvals and release still write only the Phase 213 tables",
          set(re.findall(r'"(artifact_\w+)",\s*"create_', src)) == {
              "artifact_release_packages", "artifact_renditions", "artifact_approvals",
              "artifact_final_approver_designations", "artifact_releases"})
    panel = read("web/components/proposal-delivery-panel.tsx")
    check("the workspace offers preparation, approval, release and the stored renditions",
          "prepareProposalPackage" in panel and "PackageHistory" in panel
          and "not client acceptance" in panel)
    check("the proposal page shows the delivery panel and keeps the internal-draft label",
          "ProposalDeliveryPanel" in read(
              "web/app/(workspace)/engagements/[id]/proposals/[proposalId]/page.tsx")
          and "delivery_status_label" in read(
              "web/app/(workspace)/engagements/[id]/proposals/[proposalId]/page.tsx"))
    # Concurrency: each act that rechecks a proposal's currency, and each write that can change it
    # (a newer version, a roadmap status, a recommendation revision), takes the engagement row lock
    # as the first statement of its transaction. MySQL behaviour itself is not exercised here.
    lock = r"(?:_lock_engagement\(session|_lock_item_engagement\(session_factory, session|_lock\(session|" \
           r"session\.execute\(select\(Engagement\.id\))"
    acts = {"peak/workspace/approvals.py": ("record_lead_decision", "designate_final_approver",
                                            "record_final_decision", "release_package"),
            "peak/workspace/proposals.py": ("create_proposal", "save_proposal_draft",
                                            "fix_proposal_version"),
            "peak/workspace/engagement_phases.py": ("decide_roadmap_item", "revise_roadmap_item",
                                                    "_create_from_recommendation"),
            "peak/workspace/consultant_recommendations.py": ("record_recommendation",),
            # Recommendation eligibility and provenance: the Lead review, and the observation text
            # it approved (only a text change can end eligibility; links, trace and new
            # observations cannot).
            "peak/workspace/observation_reviews.py": ("record_lead_review",),
            "peak/workspace/discovery.py": ("update_observation",)}
    unlocked = []
    for path, names in acts.items():
        text = read(path)
        for name in names:
            body = re.search(rf"^def {name}\(.*?(?=^def |\Z)", text, re.M | re.S).group(0)
            m = re.search(r"with session_factory\(\) as session:\n((?:\s*#.*\n)*)\s*(.*)", body)
            # Phase 230 form: read the immutable engagement id, roll back, lock in a new transaction.
            if not (m and re.match(lock, m.group(2))
                    or re.search(r"session\.rollback\(\)\n\s*" + lock, body)):
                unlocked.append(name)
    upd = re.search(r"^def update_observation\(.*?(?=^def |\Z)", read("peak/workspace/discovery.py"),
                    re.M | re.S).group(0)
    if not re.search(r'if "observation_text" in values:[\s\S]*?session\.rollback\(\)\n\s*'
                     + lock, upd):
        unlocked.append("update_observation (text change)")
    store = re.search(r"^def _store_package\(.*?(?=^def |\Z)", src, re.M | re.S).group(0)
    check("currency rechecks and the writes that change currency share the engagement lock, "
          "taken first in the transaction",
          unlocked == [] and re.search(r"with session_factory\(\) as session:\n\s*if engagement_id"
                                       r" is not None:\n\s*_lock_engagement\(session", store)
          is not None)
    check("the recheck runs inside the locked transaction, before the approval or release is "
          "written",
          all(re.search(r"_require_proposal_current\(session_factory, session, version\)"
                        r"[\s\S]*?_insert\(session", re.search(
                            rf"^def {n}\(.*?(?=^def |\Z)", src, re.M | re.S).group(0))
              for n in ("record_lead_decision", "record_final_decision", "release_package")))
    check("the Phase 232 target is in make validate",
          re.search(r"^validate: .*\bvalidate-phase232\b", read("Makefile"), re.M) is not None)


def main() -> int:
    print("Phase 232: proposal approval and client delivery")
    with tempfile.TemporaryDirectory() as tmp:
        ctx = app_checks(tmp)
        final_report_checks(ctx)
        static_checks(ctx)
    print()
    if _failures:
        print(f"FAIL: {len(_failures)} check(s) failed")
        return 1
    print("PASS: all Phase 232 checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
