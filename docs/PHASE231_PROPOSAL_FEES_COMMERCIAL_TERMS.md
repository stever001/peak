# Phase 231: Proposal Fees and Commercial Terms

Back to [`PHASE_INDEX.md`](PHASE_INDEX.md). Baseline `a0bc7e4`. Builds on
[`PHASE230_DRAFT_COMMERCIAL_PROPOSAL_FOUNDATION.md`](PHASE230_DRAFT_COMMERCIAL_PROPOSAL_FOUNDATION.md).

**Status: CLOSED in production (2026-12-12)**, with first-use acceptance deferred (see *Production
cutover and closure*). Implementation `ef9fd2b`; no migration and no schema change, so production
stays at head `029` with the verifier pin at 029. Render API live at `ef9fd2b`.

## Outcome

A consultant can state the proposed fees and payment terms inside an existing draft proposal:

- a **fixed fee**; or
- **hourly** pricing, with an hourly rate and estimated hours;
- a payment schedule and payment terms, written by the consultant.

Amounts are in US dollars. Peak calculates only the hourly estimate. The proposal stays an internal
draft, labelled "Internal draft — Not approved for client delivery".

## Persistence: no new table or migration

Phase 230 already stores governed, append-only working content (`proposal_drafts.draft_content`,
JSON), immutable versions and content hashes (`artifact_versions`). Commercial terms are one more key
in that content:

- **Working state.** `draft_content.commercial_terms` is present only when the consultant states
  terms. Saving, the stale-base refusal, identical-save no-ops and draft history are unchanged.
- **Versions.** These are fixed through the unchanged `artifacts.create_content_version`, with the
  same hashing, numbering, supersession and identical-content rule.
- No column, table, grant, allowlist action or runtime policy changes. The verifier stays at 462/462
  governed columns.

## Working-state shape

```json
"commercial_terms": {
  "pricing_method": "fixed_fee" | "hourly",
  "currency": "USD",
  "fixed_fee": "12500.00",                          // fixed fee only
  "hourly_rate": "187.50", "estimated_hours": "37.25", // hourly only
  "payment_schedule": ["..."],                      // up to 20 lines, each up to 1000 characters
  "payment_terms": "..." | null                     // up to 4000 characters
}
```

Nothing is defaulted. The consultant chooses the method and enters every amount. With no method
chosen, the proposal states no terms and remains a valid draft.

## Money rules

- **Exact decimal text in, `Decimal` throughout.** The API reads amounts as strict strings, so a
  JSON number is refused and no binary float is ever read. The service never converts an amount to
  `float`. The web sends the text as typed, and the view groups digits by string manipulation only.
- **Accepted form.** Digits with an optional point and up to two decimals. Signs, exponents,
  currency symbols, thousands separators, NaN and Infinity are refused (`invalid_amount`).
- **Limits.** Fee and rate are greater than 0 and at most 9,999,999.99. Hours are greater than 0
  and at most 10,000.
- **Normalization.** Money is stored to the cent (`12500` → `12500.00`); hours are stored without
  trailing zeros (`40.50` → `40.5`). Equal amounts are therefore equal content.
- **Refused as `invalid_commercial_terms`.** Another currency, an unknown method, and inputs that
  belong to the other method. Those inputs are not silently ignored.
- **Calculation.** A fixed fee is the total. The hourly estimate is `rate × hours`, rounded half up
  to the cent. For example, 187.50 × 37.25 = 6984.375, stored as 6984.38.

## Canonical content: two formats

| Proposal | Format | Content |
|---|---|---|
| No commercial terms | `peak.proposal.canonical_json.v1` | Exactly the Phase 230 content and statements, byte for byte |
| With commercial terms | `peak.proposal.canonical_json.v2` | The v1 content, a `commercial_terms` block, and the priced statement |

What v2 adds:

- **The `commercial_terms` block.** For a fixed fee: `fixed_fee`, `total_fees` and
  `total_is_estimate: false`. For hourly pricing: `hourly_rate`, `estimated_hours`,
  `estimated_total_fees`, `calculation` and `total_is_estimate: true`. Both carry `currency`, a
  fixed `fee_statement`, `payment_schedule` and `payment_terms`.
- **The hourly statement** says the total is an estimate, "not a fixed fee and not a maximum".
- **Provenance.** `commercial_terms` is listed as consultant framing, and
  `commercial_terms.estimated_total_fees` as calculated.
- **Statements.** "No fees, pricing, payment or contractual terms" is replaced by a statement that
  the fees are the consultant's proposal for internal review: not accepted by the client and not an
  agreement.

Because unpriced content is unchanged, every Phase 230 version still reconstructs and verifies. An
unpriced draft still matches its earlier version's hash. Removing the terms from a priced draft
composes byte-identically to the unpriced version.

## Boundaries

This replaces the Phase 230 prohibition narrowly:

- **Framing fields** (context and scope) still refuse rates, fees, a retainer, payment terms and
  terms and conditions, now as `commercial_terms_in_framing`, pointing to the Commercial terms
  section. Prices live only where they are checked and calculated.
- **Payment fields** may state payment wording, such as "invoices due within 30 days".
- **Every field** refuses guaranteed results and wording that turns an estimate into a ceiling ("not
  to exceed", "fee cap", "capped", "maximum fee"), as `guaranteed_results`. The advisory boundary
  (`advisory_boundary`) also covers the payment fields.

Not implemented: automated pricing recommendations, discounts, taxes, invoicing, payment collection,
client acceptance, proposal approval, release, delivery and work authorization. Only the Final
Report is releasable, so a priced proposal is still refused by every package path. Final Report
code is unchanged.

## Interface

- **Workspace form.** A *Commercial terms* section with a method choice (no fees stated / fixed fee /
  hourly) that starts unselected. It shows only that method's amount inputs, plus the payment
  schedule and payment terms.
- **Preview and fixed-version view.** These show the method, the inputs, and the fixed fee or the
  estimated total. The estimated total is marked "Calculated by Peak" and "estimate, not a maximum",
  with its calculation. The fee statement and the payment schedule and terms follow.
- The internal-draft label is unchanged on every page.

## Validation

`tests/validate_phase231_proposal_fees_commercial_terms.py` (`make validate-phase231`, in
`make validate`) covers:

- **Calculation:** fixed, hourly, exact decimal (1.10 × 3 = 3.30), half-up rounding, the largest
  inputs.
- **Invalid input:** 24 refusals with their codes, including JSON numbers, and nothing written.
- **Saving and revising:** no defaults, unpriced drafts, fixed and hourly saves, normalized identical
  saves, stale base, clearing the terms.
- **Versions:** v1 and v2 formats, a verified hash equal to the stored canonical text, identical-fix
  no-ops, earlier versions byte-identical, unpriced recomposition equal to the Phase 230 version.
- **Boundaries:** framing, guarantee, fee-ceiling and advisory refusals; logged-out 401; the release
  guard; no package, approval, invoice, payment or acceptance route.
- **Static:** no migration, table or column; `Decimal` and no float; no tax, discount or invoice
  act; UI labels.

The Phase 230 harness now expects the renamed refusal codes. Its UI check no longer forbids the fee
inputs.

## Deployment (performed 2026-12-12; record below)

There is no migration, verifier-pin or grant change. Deploy with a manual Render API deploy of the
Phase 231 commit, then the web (Vercel). The API and web are compatible in either order: an older API
refuses the new `commercial_terms` field (422), and the newer API accepts drafts without it. Checks:
`/healthz` 200, the proposal routes 401 when logged out, schema 029 and preservation unchanged.

## Limitations

- The form does not calculate the estimate live; the preview shows it after saving. This avoids
  client-side numeric conversion.
- The payment schedule is free text and is not reconciled with the fee.
- USD only, as specified.
- As in Phase 230, MySQL row-lock concurrency is not demonstrated (SQLite harness).

## Production cutover and closure (2026-12-12)

**Status: complete. Phase 231 is CLOSED in production**, with first-use acceptance deferred (below).
This was a deployment only: no migration, verifier-pin, grant or configuration change. No proposal,
draft, version or other record was created in production; no synthetic data.

**Preflight (read-only, 2026-12-12, before the deploy).**
- The repository was clean at `ef9fd2b`, with HEAD equal to `origin/main`.
- Head `029`, 41 base tables. The verifier reported `verified_safe_no_remediation_required`:
  462/462 governed columns, 11/11 idempotency boundaries, 0 at risk, no warnings.
- Phase 50 PASS, and runtime grants identical to the Phase 230 post-deploy snapshot.
- All 41 tables matched that snapshot (file SHA-256 `52d5c0fe…b9f`; table-data digest `64d8644e…bb`,
  recomputed). `proposal_drafts` had 0 rows.
- Vercel had deployed `ef9fd2b` automatically on push (`success`), so the Phase 231 web ran briefly
  against the Phase 230 API. Saves with commercial terms would have been refused (422); nothing could
  be written incorrectly.

**Release (as read from Render by the operator).**
- Render API `peak-consultant-api`, deploy `dep-dceps4afngtc73dsq36g` of
  `ef9fd2b0252931102077554d83230f3139949c4a`, replacing `dep-dceobec9v7es73bng1mg` (`d9c972c`).
- Started 2026-12-12T19:18:41Z, finished 19:19:42Z, status **Live**. Auto-Deploy off.
- Startup was normal with repeated health checks returning 200. Logs through 19:22:22Z show
  0 errors, 0 warnings and 0 critical events.

**Post-deploy checks (read-only, 2026-12-12T19:24Z).**
- `/healthz` 200 on three consecutive requests.
- Logged out, all six proposal routes, the Final Report and a release package return 401; an unknown
  route returns 404.
- The Render deployment of `ef9fd2b` and the Vercel production deployment of `ef9fd2b` are both
  `success`.
- Head `029`, 41 base tables. Verifier 462/462 and 11/11, 0 at risk, no warnings. Phase 50 PASS.
- Grants are identical to the Phase 230 post-deploy snapshot.
- All 41 tables are identical to that snapshot in count, checksum, creation time, engine and
  collation. The table-data digest is unchanged at `64d8644e…bb`, and the `proposal_drafts` and
  `roadmap_items` structures are unchanged. `proposal_drafts` has 0 rows; `artifacts` and
  `artifact_versions` still have 2 rows each.

**Operational snapshot.** This is kept outside Git, in the operator's private snapshot directory
(directory 700, file 600), in the Phase 230 format. No preflight snapshot was saved: nothing changed
between the Phase 230 post-deploy capture and this one.

| File | Captured | File SHA-256 | Table-data digest |
|---|---|---|---|
| `prod_snapshot_231_postdeploy.json` (head 029, 41 tables) | 2026-12-12T19:23:56Z | `2c6dbe314cc739cdceb7888de5a588f2e6fa8c04dfde9b268f803d0e7a5ab0b1` | `64d8644ed1ff7c1e0bfe8cc3e0983e5e6fc41b4a5de9de673d14764504e0d3bb` |

**Deferred first-use acceptance.** This is not unfinished implementation. The behaviour is built and
validated offline (`make validate-phase231`). Production has no roadmap item and no proposal, so
there are no commercial terms to observe yet. When a consultant first states terms on a real draft
proposal, confirm that:
- a fixed fee and an hourly rate with estimated hours save as typed amounts, normalized to the cent,
  with no defaults;
- the hourly estimated total is calculated exactly and shown as an estimate, not a maximum, and a
  fixed fee is shown as the total;
- invalid amounts are refused with a clear message, and nothing is written;
- revising or clearing the terms appends drafts. A fixed version stores the v2 content with a
  verified hash, and earlier versions, including unpriced ones, are unchanged;
- the proposal keeps the internal-draft label, is refused by every package and release path, and
  leaves Final Report content, hashes, packages, approvals and releases unaffected.

**Limitations at closure.**
- MySQL row-lock serialization of concurrent proposal saves and version requests is still not
  demonstrated empirically. The SQLite harness ignores the engagement row lock. The unique
  `(artifact_id, draft_number)` key, the stale-base check and the identical-content checks remain the
  backstops.
- Render details are as read by the operator. Render and Vercel environment settings were not
  inspected directly, and no change was made to them.
