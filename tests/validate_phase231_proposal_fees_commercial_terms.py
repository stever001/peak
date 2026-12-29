#!/usr/bin/env python3
"""Phase 231: proposal fees and commercial terms (offline; temporary SQLite and store only).

Proves:

1. **Calculation.** A fixed fee is the total as entered. An hourly total is rate x estimated hours
   in exact decimal arithmetic, rounded half up to the cent, and is always marked as an estimate.
2. **Invalid input.** JSON numbers, signs, exponents, symbols, separators, zero, too many decimals,
   amounts over the limit, another currency, the other method's inputs, a missing amount or method
   and unknown fields are refused, and nothing is written.
3. **Saving and revising.** No pricing remains a valid draft with no defaults. Terms are saved,
   revised and cleared as ordinary appended drafts; stale-base and identical-save rules hold.
4. **Versions.** A priced version is fixed in format v2 with a verified hash and exact
   reconstruction. Earlier versions, including an unpriced Phase 230 one, keep their stored bytes.
   An unpriced draft still composes byte-identically to its Phase 230 version.
5. **Boundaries.** Framing may not state fees, and no field may promise guaranteed results or a fee
   ceiling; payment wording is allowed in the payment fields. Logged-out requests are refused, and a
   priced proposal is still not releasable.
6. **Static.** No new table, migration or column; Decimal arithmetic with no float; no tax,
   discount, invoice or payment-collection act; the UI shows the fees and the internal-draft label.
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
LABEL = p230.LABEL
FIXED = {"pricing_method": "fixed_fee", "currency": "USD", "fixed_fee": "12500",
         "payment_schedule": ["50% when the work starts", "50% on delivery of the handover notes"],
         "payment_terms": "Invoices are due within 30 days of issue."}
HOURLY = {"pricing_method": "hourly", "hourly_rate": "187.50", "estimated_hours": "37.25",
          "payment_terms": "Billed monthly for hours worked."}
_failures = []


def check(label, ok):
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    if not ok:
        _failures.append(label)


def calculation_checks():
    print("\n[1. calculation]")
    from decimal import Decimal

    from peak.workspace import proposals as pr

    fixed = pr.calculate_fees(pr.normalize_commercial_terms(FIXED))
    check("a fixed fee is normalized to cents and is the total, not an estimate",
          fixed["fixed_fee"] == fixed["total_fees"] == "12500.00"
          and fixed["total_is_estimate"] is False and "estimated_total_fees" not in fixed
          and fixed["fee_statement"] == pr.FIXED_FEE_STATEMENT)
    hourly = pr.calculate_fees(pr.normalize_commercial_terms(HOURLY))
    check("hourly: 187.50 x 37.25 = 6984.375, rounded half up to 6984.38, marked an estimate",
          hourly["estimated_total_fees"] == "6984.38" and hourly["total_is_estimate"] is True
          and "total_fees" not in hourly and hourly["calculation"] == "187.50 x 37.25 = 6984.38")
    exact = pr.calculate_fees(pr.normalize_commercial_terms(
        {"pricing_method": "hourly", "hourly_rate": "1.10", "estimated_hours": "3"}))
    check("decimal, not binary floating point: 1.10 x 3 = 3.30 (float gives 3.3000000000000003)",
          exact["estimated_total_fees"] == "3.30" and 1.10 * 3 != 3.3)
    check("hours are kept as entered without trailing zeros; rates in cents",
          pr.normalize_commercial_terms({"pricing_method": "hourly", "hourly_rate": "200",
                                         "estimated_hours": "40.50"})
          == {"pricing_method": "hourly", "currency": "USD", "hourly_rate": "200.00",
              "estimated_hours": "40.5", "payment_schedule": [], "payment_terms": None})
    check("the largest inputs calculate exactly",
          pr.calculate_fees(pr.normalize_commercial_terms(
              {"pricing_method": "hourly", "hourly_rate": "9999999.99", "estimated_hours": "10000"})
          )["estimated_total_fees"] == str(Decimal("9999999.99") * 10000))
    check("the hourly statement says the estimate is not a maximum",
          "not a maximum" in pr.HOURLY_FEE_STATEMENT and "estimate" in pr.HOURLY_FEE_STATEMENT)
    check("no commercial terms means none: nothing is defaulted",
          pr.normalize_commercial_terms(None) is None
          and "commercial_terms" not in pr.normalize_draft({**DRAFT, "roadmap_item_ids": ["x"]}))


def app_checks(tmp):
    print("\n[2-5. in the app]")
    from peak.db.session import create_session_factory  # noqa: F401  (import check only)
    from peak.workspace import approvals, artifacts, proposals as pr
    from peak.workspace.service import WorkspaceError

    app, factory, store, client, db = p220._setup(tmp)
    lee, cam, anon = client("lee"), client("cam"), client()
    _, phase = p220._phase(lee, "Alpha")
    eid = phase["engagement_id"]
    item = lee.post(f"/engagements/{eid}/roadmap-items", json=p230.WORK).json()["roadmap_item"]["id"]

    def q(sql, *args):
        con = sqlite3.connect(db)
        out = con.execute(sql, args).fetchall()
        con.close()
        return out

    def drafts():
        return q("SELECT COUNT(*) FROM proposal_drafts")[0][0]

    def create(**kw):
        return cam.post(f"/engagements/{eid}/proposals",
                        json={**DRAFT, "roadmap_item_ids": [item], **kw})

    def get(pid):
        return cam.get(f"/proposals/{pid}").json()["proposal"]

    def save(pid, base, **kw):
        return cam.post(f"/proposals/{pid}/drafts",
                        json={**DRAFT, "roadmap_item_ids": [item], "base_draft_id": base, **kw})

    def fix(pid, draft_id):
        return cam.post(f"/proposals/{pid}/versions", json={"draft_id": draft_id})

    def stored(version_id):
        return q("SELECT content_format, content_canonical, content_hash FROM artifact_versions "
                 "WHERE id = ?", version_id)[0]

    # 2. Invalid input: refused before anything is written.
    bad = [({**FIXED, "fixed_fee": 12500}, 422),  # a JSON number, so never a float
           ({**FIXED, "fixed_fee": 12500.5}, 422),
           ({**FIXED, "fixed_fee": "-100"}, "invalid_amount"),
           ({**FIXED, "fixed_fee": "0"}, "invalid_amount"),
           ({**FIXED, "fixed_fee": "0.00"}, "invalid_amount"),
           ({**FIXED, "fixed_fee": "1e4"}, "invalid_amount"),
           ({**FIXED, "fixed_fee": "$12500"}, "invalid_amount"),
           ({**FIXED, "fixed_fee": "12,500"}, "invalid_amount"),
           ({**FIXED, "fixed_fee": "12500.005"}, "invalid_amount"),
           ({**FIXED, "fixed_fee": "NaN"}, "invalid_amount"),
           ({**FIXED, "fixed_fee": "Infinity"}, "invalid_amount"),
           ({**FIXED, "fixed_fee": "10000000"}, "invalid_amount"),
           ({**FIXED, "fixed_fee": ""}, "invalid_amount"),
           ({k: v for k, v in FIXED.items() if k != "fixed_fee"}, "invalid_amount"),
           ({**HOURLY, "estimated_hours": "10000.01"}, "invalid_amount"),
           ({**HOURLY, "estimated_hours": "0"}, "invalid_amount"),
           ({**HOURLY, "hourly_rate": None}, "invalid_amount"),
           ({**FIXED, "currency": "EUR"}, "invalid_commercial_terms"),
           ({**FIXED, "hourly_rate": "200"}, "invalid_commercial_terms"),
           ({**HOURLY, "fixed_fee": "5000"}, "invalid_commercial_terms"),
           ({**FIXED, "pricing_method": "retainer"}, "invalid_commercial_terms"),
           ({**FIXED, "discount": "10"}, 422),
           ({**FIXED, "tax_rate": "8"}, 422),
           ({"payment_terms": "Net 30"}, 422)]
    results = [code(create(commercial_terms=terms)) for terms, _ in bad]
    check("invalid monetary inputs and terms are refused with the expected code "
          f"({len(bad)} cases)", results == [expected for _, expected in bad])
    check("nothing was written by any refusal", drafts() == 0)
    check("logged out, terms cannot be created or saved",
          anon.post(f"/engagements/{eid}/proposals",
                    json={**DRAFT, "roadmap_item_ids": [item], "commercial_terms": FIXED}
                    ).status_code == 401)

    # 5a. Boundaries on wording.
    check("framing may not state fees, rates or payment terms; they belong in Commercial terms",
          all(code(create(**kw)) == "commercial_terms_in_framing" for kw in (
              {"scope_of_services": "Pilot work at an hourly rate of 200"},
              {"assumptions": ["A fixed fee of 12500"]})))
    check("no guaranteed results or fee ceiling, in the framing or the payment fields",
          all(code(create(**kw)) == "guaranteed_results" for kw in (
              {"expected_outcomes": "Guaranteed same-shift receipts"},
              {"commercial_terms": {**HOURLY, "payment_terms": "Not to exceed 40 hours"}},
              {"commercial_terms": {**HOURLY, "payment_schedule": ["Maximum fee of 7000"]}},
              {"commercial_terms": {**FIXED, "payment_terms": "Results guaranteed"}})))
    check("the advisory boundary covers the payment fields",
          code(create(commercial_terms={**FIXED, "payment_terms": "Payable after the compliance "
                                                                  "audit"})) == "advisory_boundary")
    check("nothing was written by the wording refusals", drafts() == 0)

    # 3. Saving and revising. An unpriced Phase 230 draft first, fixed as version 1.
    r = create()
    p = r.json()["proposal"]
    pid = p["id"]
    check("a proposal without pricing is a valid draft with no commercial terms and no defaults",
          r.status_code == 201 and "commercial_terms" not in p["draft"]["content"]
          and "commercial_terms" not in p["preview"]
          and p["preview_content_format"] == pr.CONTENT_FORMAT
          and pr.NO_TERMS_STATEMENT in p["preview"]["statements"] and p["can_fix_version"])
    v1 = fix(pid, p["draft"]["id"]).json()["version"]
    v1_stored = stored(v1["id"])
    check("the unpriced version is fixed in the Phase 230 format",
          v1["content_format"] == pr.CONTENT_FORMAT and v1["hash_verified"]
          and v1_stored[0] == "peak.proposal.canonical_json.v1")

    r = save(pid, p["draft"]["id"], commercial_terms=FIXED)
    p2 = r.json()["proposal"]
    check("saving a fixed fee appends draft 2 with normalized terms; no version is created",
          r.status_code == 200 and r.json()["proposal"]["saved"] is True
          and p2["draft"]["draft_number"] == 2
          and p2["draft"]["content"]["commercial_terms"]
          == {**pr.normalize_commercial_terms(FIXED), "fixed_fee": "12500.00"}
          and len(p2["versions"]) == 1)
    pv = p2["preview"]
    check("the preview shows the fixed fee, schedule, terms and the priced statement",
          pv["commercial_terms"]["total_fees"] == "12500.00"
          and pv["commercial_terms"]["payment_schedule"] == FIXED["payment_schedule"]
          and pv["commercial_terms"]["payment_terms"] == FIXED["payment_terms"]
          and pr.PRICED_TERMS_STATEMENT in pv["statements"]
          and pr.NO_TERMS_STATEMENT not in pv["statements"]
          and "commercial_terms" in pv["content_provenance"]["consultant_framing"]
          and p2["preview_content_format"] == pr.PRICED_CONTENT_FORMAT
          and p2["delivery_status_label"] == LABEL)
    again = save(pid, p2["draft"]["id"], commercial_terms={**FIXED, "fixed_fee": "12500.00"})
    check("an identical save (12500 and 12500.00 are the same amount) writes nothing",
          again.json()["proposal"]["saved"] is False and drafts() == 2)
    check("a save from an older draft is refused, not overwritten",
          code(save(pid, p["draft"]["id"], commercial_terms=HOURLY)) == "proposal_changed"
          and drafts() == 2)

    # 4. Versions.
    v2r = fix(pid, p2["draft"]["id"])
    v2 = v2r.json()["version"]
    v2_stored = stored(v2["id"])
    check("the priced version is fixed in format v2, hash verified, content equal to the preview",
          v2r.status_code == 200 and v2["created"] and v2["version_number"] == 2
          and v2["content_format"] == pr.PRICED_CONTENT_FORMAT and v2["hash_verified"]
          and v2["content"] == pv and v2["content_hash"] == p2["preview_content_hash"]
          and v2["supersedes_version_id"] == v1["id"]
          and v2["delivery_status_label"] == LABEL)
    check("the stored hash is the SHA-256 of the stored canonical text",
          artifacts.content_hash(v2_stored[1]) == v2_stored[2] == v2["content_hash"]
          and artifacts.canonical_json(v2["content"]) == v2_stored[1])
    check("fixing the same draft again creates no second version",
          fix(pid, p2["draft"]["id"]).json()["version"]["created"] is False)

    p3 = save(pid, p2["draft"]["id"], commercial_terms=HOURLY).json()["proposal"]
    v3 = fix(pid, p3["draft"]["id"]).json()["version"]
    ct = v3["content"]["commercial_terms"]
    check("revising to hourly: version 3 shows the rate, hours and calculated estimate",
          v3["version_number"] == 3 and ct["pricing_method"] == "hourly"
          and ct["hourly_rate"] == "187.50" and ct["estimated_hours"] == "37.25"
          and ct["estimated_total_fees"] == "6984.38" and ct["total_is_estimate"] is True
          and v3["content"]["content_provenance"]["calculated"]
          == ["commercial_terms.estimated_total_fees"])
    check("earlier versions keep their stored bytes and reconstruct exactly",
          stored(v1["id"]) == v1_stored and stored(v2["id"]) == v2_stored
          and cam.get(f"/proposal-versions/{v1['id']}").json()["version"]["content"]
          == v1["content"]
          and cam.get(f"/proposal-versions/{v2['id']}").json()["version"]["hash_verified"] is True)

    p4 = save(pid, p3["draft"]["id"], commercial_terms=None).json()["proposal"]
    check("clearing the terms saves draft 4 and composes byte-identically to the Phase 230 version 1",
          p4["draft"]["draft_number"] == 4 and "commercial_terms" not in p4["draft"]["content"]
          and p4["preview_content_hash"] == v1["content_hash"]
          and artifacts.canonical_json(p4["preview"]) == v1_stored[1])
    check("the proposal stays internal: the label is unchanged on every read",
          get(pid)["delivery_status_label"] == LABEL and get(pid)["releasable"] is False
          and cam.get(f"/proposal-versions/{v3['id']}").json()["version"]["releasable"] is False)

    # 5b. Release boundary. Phase 232 made a complete priced version releasable through a release
    # package; the proposal itself, without a version, is still refused by the guard.
    with factory() as session:
        try:
            approvals._require_releasable(session, pid)
            refused = False
        except WorkspaceError as exc:
            refused = exc.code == "artifact_not_releasable"
    check("the release guard refuses a proposal without a complete version",
          refused and artifacts.RELEASABLE_ARTIFACT_TYPES == ("final_report", "proposal"))
    # Phase 233 added /proposals/{id}/acceptance (a recorded client acceptance, not a signature).
    check("no invoice, payment, signature, tax or discount route exists for proposals",
          not [r.path for r in app.routes if "proposal" in getattr(r, "path", "")
               and re.search(r"invoice|payment|accept|sign|tax|discount", r.path)
               and r.path != "/proposals/{proposal_id}/acceptance"])
    check("nothing was packaged, approved or released",
          q("SELECT COUNT(*) FROM artifact_release_packages") == [(0,)]
          and q("SELECT COUNT(*) FROM artifact_approvals") == [(0,)]
          and q("SELECT COUNT(*) FROM artifact_releases") == [(0,)])


def static_checks():
    print("\n[6. static]")
    src = read("peak/workspace/proposals.py")
    versions = sorted(f for f in os.listdir(os.path.join(REPO_ROOT, "alembic", "versions"))
                      if f.endswith(".py"))
    check("no new migration: 029 is still the latest (Phases 233, 234 and 236 later added 030, "
          "031, 032)",
          [v for v in versions if v[:3] > "029"] in ([], ["030_proposal_acceptances.py"],
                                                     ["030_proposal_acceptances.py",
                                                      "031_proposal_work_authorizations.py"],
                                                     ["030_proposal_acceptances.py",
                                                      "031_proposal_work_authorizations.py",
                                                      "032_consultant_credential_recovery.py"]))
    from peak.db import models as m

    check("no new table or column: proposal_drafts keeps its Phase 230 columns",
          "commercial" not in " ".join(m.Base.metadata.tables)
          and not any(re.search(r"fee|price|rate|amount|payment", c)
                      for c in m.ProposalDraft.__table__.c.keys()))
    body = src[src.index("# --------------------------------------------------------------------------- Phase 231"):
               src.index("def _require_allowed")]
    check("fees use Decimal; no float conversion anywhere in the service",
          "Decimal(" in body and "ROUND_HALF_UP" in body
          and not re.search(r"\bfloat\(|\bround\(", src))
    # Docstrings and comments say what is not done; only definitions, calls and fields count.
    check("no tax, discount, invoice, payment collection or pricing recommendation in the service",
          not re.search(r"\b\w*(?:tax|discount|invoice|collect|charge|recommend_price|suggest_fee|"
                        r"default_fee)\w*\s*\(|[\"'](?:tax\w*|discount\w*|invoice\w*)[\"']\s*:",
                        src, re.I))
    check("no model client", not re.search(r"^\s*(import|from)\s+\S*(anthropic|openai|llm)", src,
                                           re.M | re.I))
    app_src = read("peak/consultant_api/app.py")
    check("the API reads amounts as strict text (JSON numbers refused)",
          re.search(r"class ProposalCommercialTermsIn\(BaseModel\):.*?strict=True", app_src, re.S)
          is not None)
    view = read("web/components/proposal-view.tsx")
    forms = read("web/components/proposal-forms.tsx")
    check("the preview and version view show the commercial terms, fixed and estimated apart",
          "Commercial terms" in view and "Estimated total fees" in view
          and "not a maximum" in view and "Fixed fee" in view and "parseFloat" not in view
          and "Number(" not in view)
    check("the form offers no default method or amount",
          '"none"' in forms and 'name="fixed_fee"' in forms and 'name="hourly_rate"' in forms
          and 'name="estimated_hours"' in forms and "defaultValue={value ?? \"\"}" in forms)
    check("the version page and workspace keep the internal-draft label",
          "delivery_status_label" in read(
              "web/app/(workspace)/engagements/[id]/proposals/[proposalId]/page.tsx")
          and "delivery_status_label" in read(
              "web/app/(workspace)/engagements/[id]/proposals/[proposalId]/versions/[versionId]/page.tsx"))
    check("the Final Report modules are untouched by fees",
          not any(re.search(r"commercial_terms|fixed_fee|hourly_rate", read(p)) for p in (
              "peak/reports/final_report.py", "peak/workspace/approvals.py",
              "peak/workspace/artifacts.py")))
    check("the Phase 231 target is in make validate",
          re.search(r"^validate: .*\bvalidate-phase231\b", read("Makefile"), re.M) is not None)


def main() -> int:
    print("Phase 231: proposal fees and commercial terms")
    calculation_checks()
    with tempfile.TemporaryDirectory() as tmp:
        app_checks(tmp)
    static_checks()
    print()
    if _failures:
        print(f"FAIL: {len(_failures)} check(s) failed")
        return 1
    print("PASS: all Phase 231 checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
