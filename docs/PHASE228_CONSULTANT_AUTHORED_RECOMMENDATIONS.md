# Phase 228 — Consultant-Authored Recommendations

Back to [`PHASE_INDEX.md`](PHASE_INDEX.md). Baseline `7a0a624`.

**Status: implemented in the repository; not deployed.** Production stays on Phase 227 (`19f313e`,
head `026`). Migration `027_consultant_recommendation_revisions` is not applied; the verifier pin
stays at `026`.

## Purpose

One business outcome: **a consultant can write the actionable improvement they recommend for a
currently eligible finding, and it flows through the existing assessment, Final Report, package and
approval governance in place of the fixed bounded wording.**

## Exact gap

Phases 118 and 227 give each eligible finding one deterministic recommendation:
`Investigate and validate corrective action for the finding: "<statement>"`. That is a safe default,
but it never says what the consultant actually recommends doing. What a consultant recommends is a
new business fact: it cannot be derived from the finding, its evidence or its Lead review, and no
existing record holds it.

## Authority and the C5 reconciliation

| Rule | How it holds |
|---|---|
| **C5** — formal recommendations stay subject to the evidence, review and reliability rules; no composition, rendering, export or model output may create, widen or reword one outside them | A consultant recommendation is accepted, and used, **only for a finding that is eligible now** under the unchanged Phase 117 (evidence) or Phase 226 (Lead-reviewed observation) rule, and only while that finding has exactly the statement and review provenance it was written against. It never makes a finding eligible, never adds a second recommendation, and is never produced by composition, rendering, export or a model: it is a recorded human act with an author and a time. The composer selects it; renderers only render it. |
| **C3** — least autonomous mechanism | Deterministic selection; no model reads, judges, suggests or rewrites the text. |
| **C4** — discovery is not evidence | Unchanged. An observation-based recommendation keeps its observation and Lead-review provenance and is still named "not evidence". |
| **C6** — authorization from stamped ownership, not assignment | Any signed-in consultant may write on an active consultant-workspace engagement, as for observations (Phase 222). The author is recorded. |
| **C7/C11** — one composition, identical renderings | `compose_final_report` carries the recommendation; web, DOCX and client renditions render the same content. |
| **C12/C13** — two approvals before release | Unchanged. Writing approves nothing. Changed text changes the content hash, so an earlier package goes stale and its approvals do not carry over. |
| **C18/C19** — provenance; issued artifacts immutable | The revision id and author are in the stored content and source references; stored versions, packages and renditions are never rewritten. |
| **C21** — advisory boundary | The text is refused if it frames the work as audit, compliance, certification, assurance, attestation, deficiency, material weakness or violation (the Phase 217 deterministic check, `advisory_boundary.first_violation`). The report statement calls it an advisory process-improvement recommendation. |

No separate recommendation approval is added: no normative authority requires one, and C12 already
requires two human approvals of the exact content before any client use. The Contract is not amended:
C5 governs composition and model output, and this capability stays inside its eligibility rules.
This document holds the interim detail under C5, beside Phases 117/118.

## Selected mechanism

**Persistence: one append-only table, `consultant_recommendation_revisions` (migration 027).** Each
row is one revision: client, engagement, subject (`subject_kind` = `evidence` | `observation`,
`subject_id` = the evidence id or observation id), `revision_number` (1, 2, 3 per subject, unique
with engagement and subject), `action` (`author` with text, or `withdraw` without),
`recommendation_text`, `supporting_statement` (exact), `support_provenance` (the evidence, source
and review ids, or the observation and Lead-review ids), and `author_consultant_id`, plus the
standard governance and audit columns (`created_at` is the time). Create-only in the allowlist,
`APPEND_ONLY` in the runtime classification (no UPDATE grant), and ORM update/delete refused. **No
eligibility is stored.**

**Binding.** Evidence finding ids (`fnd_000`) are positional, so a revision names the stable
subject, never the finding id. The current revision (highest number) applies only when the finding
for that subject is eligible now **and** its statement and provenance equal the stored ones. Any
change — an edited statement, a new or different Lead review, different evidence reviews — leaves
the text behind; it is never inherited by a revised finding.

**Derivation (`build_internal_assessment(..., authored=...)`).** After the Phase 118/227
recommendations are built, each one's support is computed
(`RecommendationSupport`: subject, statement, provenance, `support_hash`, current revision). A valid
current `author` revision replaces that recommendation's text in place and sets
`authored_revision_id` and `authored_by_consultant_id`; id, finding and provenance are unchanged, so
there is never a duplicate. Otherwise the bounded text stays. A current `author` revision that does
not apply is listed in `unavailable_authored_recommendations` with one of three fixed reasons (not
eligible; statement changed; review changed). A withdrawal restores the fallback.
`peak/db/consultant_recommendation_reader.py` reads the rows; the workflow passes them in.

## Alternatives rejected

- **A recommendation table with mutable text or status** — loses history and needs UPDATE.
- **Storing eligibility or a "valid" flag** — a second, stale copy of a derived fact.
- **Keying on finding id** — evidence finding ids are positions, not identities.
- **A second recommendation beside the bounded one** — duplicates per finding.
- **A recommendation approval workflow** — C12 already governs client use.
- **Editing the Phase 118 template or rendering-time substitution** — would violate C5/C7.

## Write path, revision and withdrawal

`POST /engagements/{id}/recommendations` (`subject_kind`, `subject_id`, `action`,
`recommendation_text`, `support_hash`, `current_revision_id`), any signed-in consultant.
Refusals (422 with a stable code): not a workspace engagement or deleted; `finding_not_eligible`
(not eligible now, or not in this engagement's assessment — covers cross-engagement);
`finding_changed` (stale `support_hash`); `recommendation_changed` (stale `current_revision_id`, or a
concurrent revision took the number); `nothing_to_withdraw`; `advisory_boundary`; empty or over 4000
characters. Logged out: 401. An identical replay by the same consultant writes nothing. The service
computes the assessment by the same workflow the routes use and writes only its own table.

Withdrawal is allowed while the finding is eligible; a recommendation whose finding is not eligible
is already out of use and returns only if the same support recurs.

## Assessment, Final Report and wording

- **Assessment:** the recommendation shows the consultant's words, author and revision; the header
  counts how many are in a consultant's own words; a "not in current use" list appears only when
  needed. The route also returns each finding's revision history beside the assessment.
- **Final Report:** same recommendations section and id. Wording changes **only when a report holds a
  consultant-authored recommendation**: the Phase 227 third boundary statement drops "which use the
  same bounded wording"; a fixed `CONSULTANT_AUTHORED_BOUNDARY` statement says whose words they are,
  that they are advisory and that they need the same review and approval; the discovery sentence
  (`AUTHORED_TAIL`) says an eligible observation supports one recommendation in either wording. The
  internal source line names the author and revision.
- **Client renditions:** the consultant's text, the line "The consultant's own recommendation", and
  client wording for the new statements; no ids or approval metadata
  (`client_presentation_problems` passes).
- Reports without consultant recommendations are byte-identical (pinned by the Phase 227 hashes).

## Artifacts

Stored content omits the two authorship fields when empty, so every earlier version still rebuilds
exactly. Source references gain `recommendation_revision_ids` only when present. A new or changed
consultant recommendation changes the draft hash, so the existing package is reported stale; a new
package starts unapproved. Nothing stored is rewritten.

## Web

The assessment's recommendations section labels each "Consultant-authored" or "Fixed bounded
wording"; an eligible finding has "Write the recommendation" (empty box, no suggested text) or
"Revise or withdraw" (the consultant's own current text), its history, and the advisory and approval
note. The "not in current use" list shows the reason. The Final Report view marks the wording; the
Lead-review panel no longer says only fixed wording is possible.

## Non-goals

AI-generated or AI-evaluated recommendations; automatic approval; ranking, scoring or priority;
ROI, cost or implementation plans; roadmap or task creation; client acceptance; proposals; billing;
AgentNet publication; a recommendation-management system.

## Validation

`tests/validate_phase228_consultant_authored_recommendations.py` (`make validate-phase228`, in
`make validate`): schema (one table, nothing altered, no data, create-only, append-only, immutable
rows, verifier pin unchanged); the rule (evidence and observation replacement, statement/review
changes, unreviewed/declined/low/ineligible evidence, withdrawal, current revision, other
engagement, no eligibility created, Phase 227 pinned output); report (assessment, Markdown, web,
DOCX and client agree; corrected wording; round-trip; bounded content unchanged); the app (401,
cross-engagement, stale support and revision, replay, advisory boundary, revise, withdraw, edit and
re-review, packages stale, nothing approved, new package unapproved and client-clean, reads write
nothing, observation, reviews and readiness unchanged, evidence path accepted and refused); static
(no model client, one table written, no approval route, web labels). Phase 113 stubs the new reader;
Phases 224, 225 and 227 accept migration 027; Phase 42 classifies `subject_kind` and `action` as
closed vocabularies (451 governed columns in the model).

## Production sequencing (proposed, not performed)

1. Read-only preflight: head 026, 39 base tables, verifier at 026 from a `7a0a624` worktree, Phase 50
   gate, the 30-table/133-row snapshot (Phase 227 snapshot as reference), workflow and Lead-review
   counts.
2. Apply 027 with the migration credential under the production guard. Expect 40 base tables, the new
   table empty, no existing table changed. No grant change.
3. Move the verifier pin to 027 (docs/tools commit) and rerun: expect 451/451 governed columns.
4. Manual Render API deploy of the implementation (or pin) commit, Auto-Deploy off. The API must not
   run before 027 is applied: the assessment reads the new table.
5. Read-only checks: `/healthz` 200; `POST /engagements/{id}/recommendations` 404 before and 401 after
   logged out; preservation unchanged; Phase 50 PASS.

No synthetic recommendation is created for acceptance.
