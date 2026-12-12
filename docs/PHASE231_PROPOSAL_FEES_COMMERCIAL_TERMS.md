# Phase 231: Proposal Fees and Commercial Terms

Back to [`PHASE_INDEX.md`](PHASE_INDEX.md). Baseline `a0bc7e4`. Builds on
[`PHASE230_DRAFT_COMMERCIAL_PROPOSAL_FOUNDATION.md`](PHASE230_DRAFT_COMMERCIAL_PROPOSAL_FOUNDATION.md).

**Status: implemented in the repository; not deployed.** There is no migration and no schema
change. Production stays at head `029` with the verifier pin at 029. Deploying needs only the API
and web code (see *Deployment*).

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

## Deployment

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
