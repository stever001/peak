# Phase 230 — Draft Commercial Proposal Foundation

Back to [`PHASE_INDEX.md`](PHASE_INDEX.md). Baseline `5b3b7bd`.

**Status: CLOSED in production (2026-12-12)**, with operational acceptance deferred (see *Production
cutover and closure*). Implementation `d1a5723`; migration `029_proposal_drafts` applied 2026-12-12;
verifier pin `d9c972c` (029); Render API live at `d9c972c`.

## Purpose

One business outcome: **a consultant can prepare, save, revise and internally review a draft
proposal for further consulting services, based on selected engagement roadmap items.**

The proposal describes the work Peak proposes to perform for the client. It does not set fees or
commercial terms. It records no client acceptance, and it gives no authority to perform the work.

```
roadmap item (Phase 217; optionally from a recommendation, Phase 229)
  → selected into a draft proposal (Phase 230: working draft → fixed internal version)
  … pricing, terms, client acceptance, release: later, separate phases
  … accepted → engagement phase → authorized (Phase 217, unchanged and independent)
```

## Exact business gap

- A roadmap item (Phase 217) frames one piece of proposed work: title, problem, rationale and
  expected outcome. Nothing groups several items into the description of an offer to the client.
- Nothing records Peak's **scope of services**, deliverables, exclusions, assumptions or client
  dependencies, or how the consultant frames the client's objectives for the offer. None of this
  can be derived from the roadmap, the assessment or the engagement record.
- Nothing fixes such a description as an exact, reviewable snapshot that stays stable when the
  roadmap or recommendations later change.

[`ARTIFACT_LIFECYCLE.md`](ARTIFACT_LIFECYCLE.md) §13 already anticipates a *proposal for next phase*
artifact. Phase 230 implements its internal draft part only.

## Existing artifact capabilities reused

| Need | Reused as is |
|---|---|
| Stable proposal identity, client and engagement scope, author, consulting stage | `artifacts` row (Phase 212), new `artifact_type = 'proposal'`; `engagement_phase_label` snapshots the engagement's `current_phase` (AL1 consulting stage) |
| Immutable fixed versions, numbering, supersession, content hash, source references | `artifact_versions` (Phase 212): same columns, same `create_artifact_version` allowlist action, `version_status = 'versioned'`, deterministic `canonical_json` + SHA-256 |
| Identical-content deduplication and concurrent-version refusal | Same rule as `create_final_report_version`, in a sibling `create_content_version` |
| Proposed work and its framing | `roadmap_items` (Phase 217), read only |
| Recommendation provenance and whether it is still current | Phase 228 revision rows and the Phase 229 derived `source_recommendation` (`_sources`) |
| Advisory framing | `advisory_boundary.first_violation` (Contract C21) |
| Serializing writes per engagement | `SELECT … FOR UPDATE` on the engagement row (Phases 213, 229) |
| Authority | Any signed-in consultant on an active workspace engagement (C6), as for the roadmap |

## Persistence and migration decision

**What the existing tables cannot hold.** AL4–AL6 require mutable working state between deliberate
versions. That state must not be an artifact version, so `artifact_versions` cannot hold it.
`artifacts` is append-only, and a mutable column on it would need a new UPDATE grant on the artifact
identity table. No other table holds proposal framing.

**Selected: one append-only table, `proposal_drafts` (migration `029_proposal_drafts`).** Each row
is one deliberate save:

- `artifact_id`, `client_id`, `engagement_id`;
- `draft_number`: 1, 2, 3 per proposal, unique with `artifact_id`;
- `draft_content`: JSON, the consultant's framing and the ordered selected roadmap item ids;
- `saved_by_consultant_id`;
- the standard governance and audit columns.

The highest number is the current working draft; earlier saves are history. The table is
create-only in the allowlist (`create_proposal_draft`) and `append_only` in the runtime
classification, so there is no UPDATE grant. ORM update and delete are refused. **No suitability,
validity or status is stored.**

`artifacts` and `artifact_versions` gain no action and no column. No existing table is altered.

### Alternatives rejected

- **Working state in `artifact_versions`.** That would contradict AL6: every save would become an
  immutable version.
- **A mutable `proposals` table, or `artifacts.details_json`.** It loses save history, needs a
  table-level UPDATE grant, and `details_json` is a forbidden governance column.
- **A join table from proposals to roadmap items.** The selection is part of the draft's content and
  changes with each save. A link table would add a second record and a second write action.
- **A stored "stale" or "valid" flag.** It goes stale the moment a source changes, so suitability is
  derived instead.
- **Reusing the Final Report composer or schema.** C7 keeps one report composer, and the Final Report
  must not change.
- **An idempotency-key column.** It would add a twelfth idempotency boundary in production. Content
  equality under the engagement lock suffices.

## Proposal working state

| | Working draft | Fixed version |
|---|---|---|
| Where | latest `proposal_drafts` row | `artifact_versions` row |
| Holds | consultant framing + selected item ids | fully composed content, every source fact copied in |
| Mutable? | superseded by the next save (rows never edited) | never (AL5) |
| Created by | every deliberate save | only an explicit "fix version" act on the reviewed draft |
| Approval? | none | none in Phase 230 (no package, approval or release) |

A live **preview** composes the current draft with the records it quotes on every read. It is
working output (AL9). It is never stored, and it is labelled with the delivery-status label.

## Canonical content model (`peak.proposal.canonical_json.v1`)

Composed by `peak.workspace.proposals.compose_proposal`, a pure deterministic function:

| Key | Kind | Content |
|---|---|---|
| `kind`, `proposal_id`, `title` | identity / consultant | `"draft_proposal"`, the artifact id, the consultant's title |
| `client` | source fact | `client_id`, `organization_label` |
| `engagement` | source fact | `engagement_id`, `engagement_label`, `objective`, `north_star` |
| `prepared_by` | source fact | the artifact author's id and name |
| `business_context` | consultant framing | `business_objectives`, `problem_or_opportunity`, `rationale` (each optional) |
| `selected_work` | source fact | per item, in the consultant's order: id, title, problem framing, rationale, expected outcome, origin, template, method version, source observation ids, and the source recommendation (revision id, number, subject, text, statement, author) or null |
| `proposed_scope` | consultant framing | `scope_of_services`, `expected_outcomes` (text); `deliverables`, `exclusions`, `assumptions`, `client_dependencies` (lists) |
| `content_provenance` | fixed | which keys are source facts and which are consultant framing |
| `statements` | fixed | advisory not audit; expected outcomes are not guaranteed results; no fees, pricing, payment or contractual terms and no agreement; inclusion accepts and authorizes nothing; which parts are quoted records |

**Only the title is required to save a draft. To fix a version, the title, the scope of services and
at least one roadmap item are needed.** No customary commercial field is required. Nothing is
generated, inferred, summarized, priced or rewritten. Missing facts stay missing. Draft-state
labels, such as the delivery-status label, are not stored in content. This follows the Phase 212
precedent, so a later approval path never contradicts frozen content.

**Commercial-terms boundary.** The consultant's framing is refused (`commercial_terms_deferred`) if
it states rates, per-hour or per-day pricing, fixed or professional fees, a retainer, payment terms
or a schedule, terms and conditions, or guaranteed results. The list is deliberately narrow.
Ordinary business words such as price, cost, invoice and discount describe client operations and
stay allowed.

*Superseded in Phase 231* ([`PHASE231_PROPOSAL_FEES_COMMERCIAL_TERMS.md`](PHASE231_PROPOSAL_FEES_COMMERCIAL_TERMS.md)).
Fees and payment terms now have structured fields. The framing still refuses the same commercial
wording, now as `commercial_terms_in_framing`. Guaranteed results are refused everywhere as
`guaranteed_results`. An unpriced proposal still composes exactly as described above.

## Selected roadmap provenance

- The draft keeps the **exact roadmap item ids**. A roadmap item's framing is fixed at creation, and
  a revision is a different item. A recommendation revision is insert-only. So one item id always
  quotes the same words.
- A fixed version **copies** every quoted fact into its content. Its `source_references` record the
  composer, the draft id and number, the roadmap item ids, each item's roadmap status when the
  version was fixed, and the recommendation revision ids.
- A version therefore reconstructs from `content_canonical` alone, and re-hashes to its stored
  `content_hash`. It never reads current state.

## Identity and versioning

- **Hierarchy.** Client → Engagement → (consulting stage: `engagement_phase_label`) → Artifact
  (`proposal`) → Artifact Version. No `engagement_phases` row is created or referenced. An engagement
  phase is authorized work (Phase 217), and a proposal precedes any authorization.
- **Create:** `POST /engagements/{id}/proposals` creates the artifact and draft 1 in one transaction.
- **Save:** `POST /proposals/{id}/drafts` with `base_draft_id`.
  - A save based on an older draft is refused (`proposal_changed`). The unique key catches a race.
  - Content identical to the current draft writes nothing (`saved: false`).
- **Fix:** `POST /proposals/{id}/versions` with the `draft_id` reviewed.
  - It must be the current draft. Otherwise the request is refused (`proposal_changed`).
  - Refused while a source is not suitable (`proposal_requires_reassessment`), or while the title or
    scope is missing (`proposal_incomplete`).
  - Content identical to the latest version returns that version (`created: false`).
  - A new version supersedes the previous one. Earlier versions are untouched.
- **Duplicate creation:** the same draft sent again by the same consultant, while one of their
  proposals on the engagement has exactly that content, returns that proposal.

## Source suitability and stale drafts

Suitability is derived for each selected item on every read:

| Suitability | Meaning |
|---|---|
| `suitable` | live item of the engagement, `proposed` or `accepted`, and any source recommendation is the one in current use (Phase 229) |
| `superseded` | the item was revised. The live successor is shown (`superseded_by_item_id`) and never substituted |
| `deferred` / `declined` | the client position recorded on the roadmap |
| `recommendation_not_current` | its recommendation was revised, withdrawn, or no longer eligible, with the Phase 229 status and reason |
| `not_found` | not on this engagement's roadmap (refused at save) |

- **Selection rule.** A new selection must be suitable now. An item already in the draft may stay
  after it stops being suitable, flagged. Once it is removed, it cannot be added back while it is
  unsuitable. Accepted items may be selected; acceptance is never required, and a status is never
  changed by inclusion.
- **Stale drafts.** The proposal shows `requires_reassessment` and lists each affected source with
  its reason. Saved drafts and fixed versions are never rewritten. A new version cannot be fixed
  until the consultant deliberately removes or replaces the item and saves.
- **Provenance and suitability are kept apart.** *Historical provenance* is what a draft or version
  recorded, and it is fixed. *Current suitability* is derived. Existing engagement phases are never
  touched.

## Authority and governance

| Rule | How it holds |
|---|---|
| C1 | Internal consultant workspace only; no client surface |
| C2 | Drafts, artifact and versions are canonical persisted state; suitability is derived from it |
| C3 | Deterministic composition; no model creates, reads, rewrites or evaluates anything |
| C4 | Discovery is unchanged; a proposal quotes roadmap framing, never turns observations into evidence |
| C5 | Recommendations are quoted from their immutable revisions, never created, reworded or approved |
| C6 | Any signed-in consultant on an active consultant-workspace engagement; retired and non-workspace engagements refused; no new account role |
| C9 | Proposal identity is an artifact; each version a stable immutable identity |
| C12/C13 | Authoring approves nothing. No package, approval or release exists for a proposal (below) |
| C18/C19 | Draft id, item ids, recommendation revisions and composer recorded; versions immutable and reconstructible |
| C21 | All consultant framing passes the advisory boundary; fixed statement says the work is advisory |

## Internal presentation

- `/engagements/{id}/proposals` lists the engagement's proposals, flagging any that need
  reassessment, and starts a new one. The consultant selects suitable roadmap items and writes the
  framing; every field starts empty.
- `/engagements/{id}/proposals/{proposalId}` shows:
  - the reassessment panel, when needed;
  - the working-draft form (select, add or remove items, framing, lists one per line);
  - the composed preview, with "From Peak's records" and "Consultant's framing" marked on each
    section;
  - "Fix version for internal review", with a confirmation and the reasons it is blocked;
  - fixed versions, newest first, and the saved-draft history.
- `/engagements/{id}/proposals/{proposalId}/versions/{versionId}` shows the stored version exactly.
- Every page shows **"Internal draft — Not approved for client delivery"**. There is no DOCX, no
  download and no client view. A generic renderer would mean a second renderer path, so DOCX is
  deferred.
- The engagement page has a **Draft proposals** link. The roadmap links to it below its items.
- The layouts are responsive (one column on iPad portrait, two on wide desktop) and use touch-sized
  targets.

## Approval and release restrictions

- `artifacts.RELEASABLE_ARTIFACT_TYPES = ("final_report",)`. In `peak.workspace.approvals`, every
  package-addressed read or act checks the package's artifact type and refuses any other type with
  `artifact_not_releasable`. That covers the package view, both renditions, Lead approval, Final
  Approver designation, final approval and release. This holds even if a package row were written
  against a proposal by some other means; the harness forges one to prove it.
- Packages are prepared only by `prepare_final_report_package`. That still selects the Final Report
  artifact by type, and `create_final_report_version` still refuses any other artifact type. The new
  `create_content_version` refuses the Final Report.
- No proposal route names packages, approval, release, delivery or publication. The allowlist has no
  such action. Nothing reaches AgentNet.

## Existing report and artifact preservation

The Final Report composer, renderers, presentation layer and approval module paths are unchanged.
The only change to approvals is the added type guard. `create_final_report_version` is unchanged, and
the Final Report's artifact is still found by type, so a proposal can never be mistaken for it. The
harness confirms all of the following:

- report content and hash are identical before and after creating, saving and versioning proposals;
- every Final Report version, package, rendition, approval and release row is unchanged;
- the Final Report text never mentions a proposal;
- the Final Report still packages, gets two approvals and releases end to end.

## Architecture challenge

1. **New business facts.** The consultant's proposal framing, the selection and its order, each
   deliberate save, and each deliberately fixed snapshot.
2. **Already in existing records.** Roadmap framing, recommendation text and provenance, the
   engagement objective and North Star, client name, and author.
3. **Artifact reuse.** Yes. `artifacts` and `artifact_versions` are used with no schema change.
4. **New table.** One, and only for working state: no existing table can hold it without violating
   AL6, or without an UPDATE grant on the artifact identity table.
5. **Working state versus versions.** Separate tables. Saves never create versions, and a version is
   an explicit act on the reviewed draft id.
6. **Roadmap provenance.** Exact item ids in every draft; full quoted facts and ids in each version.
7. **Reconstruction.** A version reconstructs from its stored canonical content alone, hash-verified.
8. **Stale sources.** The draft is flagged, the reason given, no substitution happens, and a new
   version is blocked until the consultant acts.
9. **Accidental approval or release.** No. The type guard sits in every package path, and the harness
   proves it with a forged package.
10. **Does creating a proposal authorize work?** No. No roadmap, phase, task, recommendation or
    engagement row is written.
11. **Final Report.** Unaffected: content, hashes, stored records and workflow are all unchanged.
12. **Could it be smaller?**
    - Proposal identity and versions add no table.
    - The draft table is the minimum for AL4–AL6.
    - Per-item consultant notes, DOCX, a proposal status machine and proposal approval were
      deliberately left out.

## Non-goals

Fees, rates, pricing calculations, cost estimates, discounts, taxes, payment terms, financial
commitments, ROI, guaranteed results, contractual terms, client acceptance, e-signature, billing,
invoicing, DOCX or client delivery, proposal approval or release, AgentNet publication, LLM drafting,
automatic proposal creation, a workflow engine, and new account roles.

## Validation

`tests/validate_phase230_draft_commercial_proposal_foundation.py` (`make validate-phase230`, in
`make validate`) covers:

- **schema:** one table, nothing altered, no data, downgrade, create-only and append-only, no stored
  suitability; the verifier pin is 029 (it was 028 at implementation and moved in `d9c972c` only
  after 029 was applied to production);
- **creation and authority:** 401 logged out; manual, Peak Method, recommendation-linked and accepted
  sources; cross-engagement, unknown, duplicate, deferred, declined, superseded, retired-engagement,
  advisory and commercial refusals; unknown fields refused;
- **persistence and versioning:** retrieve, revise, history; no version on save; stale base refused;
  identical save, create and version are no-ops; immutable rows; version requires the current draft
  and scope; exact reconstruction;
- **source validity:** revised, withdrawn and superseded recommendations; superseded, deferred and
  declined items; no substitution; versions not rewritten; deliberate replacement unblocks;
- **governance:** forged-package refusal on all seven package routes; no approval, release,
  publication or delivery route or action;
- **preservation:** roadmap statuses, phases, tasks, readiness, engagement and recommendations
  unchanged; Final Report content, hash and stored records unchanged; Final Report end-to-end release;
- **static:** no model client, no pricing or billing or approval act, no writes to other workflow
  tables, report modules untouched, no new role or dependency, web labels and links.

Earlier harnesses updated for the new migration and type:

- Phase 11 lists the new table.
- Phase 212's "unknown type" example becomes `accepted_proposal`, which is still unimplemented.
- Phases 224, 225, 227 and 229 accept 029 as a later migration.

The model now has **462 governed columns** (452 + 10), all pinned.

## Production sequencing (performed 2026-12-12; record below)

1. Read-only preflight:
   - head 028 and 40 base tables;
   - verifier at 028 from a `5b3b7bd` worktree;
   - the Phase 50 gate;
   - the preservation snapshot compared with `prod_snapshot_229_postdeploy.json`, kept in the
     operator's private snapshot directory.
2. Apply 029 with the migration credential under the production guard. Expect 41 base tables, an
   empty `proposal_drafts`, and no existing table changed. No grant change: the schema-wide SELECT
   and INSERT cover it, and the runtime must hold no UPDATE on it.
3. Move the verifier pin to 029 in a docs and tools commit, and rerun the verifier. Expect 462/462
   governed columns and 11/11 idempotency boundaries.
4. Manual Render API deploy, with Auto-Deploy off. **The API must not run before 029 is applied**,
   because proposal reads touch the new table. Then deploy the web (Vercel).
5. Read-only checks:
   - `/healthz` returns 200;
   - logged out, `GET /engagements/x/proposals` and `POST /proposals/x/versions` return 401;
   - preservation is unchanged and Phase 50 passes.

No synthetic proposal is created for acceptance.

## Production cutover and closure (2026-12-12)

**Status: complete. Phase 230 is CLOSED in production**, with operational acceptance deferred (below).
No proposal, draft, artifact, version, roadmap item or recommendation was created in production; no
synthetic data.

**Preflight (read-only, 2026-12-12T17:27Z).** The repository was clean at `d1a5723`, with HEAD equal to
`origin/main`. As the read-only account:
- head `028_roadmap_item_recommendation_source`, 40 base tables;
- verifier at 028, run from a `5b3b7bd` worktree (the implementation commit already expects the new
  table): `verified_safe_no_remediation_required`, 452/452 governed columns deterministic, 11/11
  idempotency boundaries safe, 0 at risk, no warnings;
- all 40 tables identical in count, checksum, creation time, engine and collation to the Phase 229
  post-deploy snapshot (file SHA-256 `f903a579…2823`, table-data digest `1c70d2fc…ef1`, both
  recomputed); the `roadmap_items` structure and value digest identical.

As the runtime account, grants were identical to the Phase 229 record and the Phase 50 gate passed.
`/healthz` returned 200; the proposal routes returned 404 against the Phase 229 API (`35027576`).

**Migration (2026-12-12T17:27Z).** `028_roadmap_item_recommendation_source` → `029_proposal_drafts`,
applied with the migration credential under the production guard. The runtime credential was not
used. Afterwards, read-only:
- head `029`, 41 base tables; the one new table is `proposal_drafts`, 0 rows;
- its 17 columns as the migration defines them (identifier and text columns `utf8mb4_bin`, the two
  governance status columns at the table default as in every governed table, `draft_number` `int`,
  `draft_content` `json`); primary key, `uq_proposal_drafts_number` (`artifact_id`, `draft_number`),
  check `ck_proposal_drafts_number` (`draft_number >= 1`), eight non-unique indexes, no trigger;
- every pre-existing table identical to the preflight snapshot except `alembic_version`, which the
  migration updates; the `roadmap_items` structure and value digest unchanged.

**Grants and immutability.** The runtime grants are unchanged. No grant names `proposal_drafts`: the
schema-wide SELECT and INSERT cover it, and the runtime holds **no UPDATE or DELETE** on it, so saved
drafts are append-only in the database as well as in the application. No ALL PRIVILEGES or GRANT
OPTION. Phase 50 gate PASS.

**Verifier pin.** `d9c972c` moves `EXPECTED_ALEMBIC_HEAD` to `029_proposal_drafts`. The Phase 229
harness now accepts 028 or a later applied head, and the Phase 230 harness expects 029. The live
verifier at 029: `verified_safe_no_remediation_required`, 41 base tables, head matches, 462/462
governed columns deterministic, 11/11 idempotency boundaries safe, 0 at risk, no warnings. Full
`make validate` exit 0 after the local pin commit and before the push.

**Release (as read from Render by the operator).**
- Render API `peak-consultant-api`, deploy `dep-dceobec9v7es73bng1mg` of
  `d9c972c94b9cdee6fc7ae44a5266618e6dddeb89` (contains `d1a5723`), replacing
  `dep-dcd47im8bjmc73b8hn6g` (`35027576`). Deployed only after 029 was applied.
- Instance `srv-dan03c3tqb8s73a39tgg-qwdn4`. Started 2026-12-12T17:34:49Z, finished 17:36:02Z, status
  **Live**. Auto-Deploy off.
- Startup and repeated health checks were normal; logs through 2026-12-12T17:41:15Z show 0 errors,
  0 warnings and 0 critical events.
- Vercel deployed the web automatically on each push: `d1a5723` on 2026-12-10 and `d9c972c` on
  2026-12-12, both `success`. The proposal pages were therefore live on Vercel before the API, and
  their API calls returned 404 until the Render deploy; no data could be written in that window.

**Post-deploy checks (read-only, 2026-12-12T18:20Z).**
- `/healthz` 200 on three consecutive requests.
- Logged out, all six proposal routes return 401 (404 before the deploy):
  `GET` and `POST /engagements/{id}/proposals`, `GET /proposals/{id}`, `POST /proposals/{id}/drafts`,
  `POST /proposals/{id}/versions`, `GET /proposal-versions/{id}`.
- Logged out, the Final Report routes return 401: the report, its DOCX, package list and creation, the
  released view, and every release-package route (view, web, DOCX, Lead approval, Final Approver,
  final approval, release). An unknown route returns 404.
- Head `029`, 41 base tables; `proposal_drafts` 0 rows; `artifacts` and `artifact_versions` still 2
  rows each. All 41 tables identical to the capture taken right after the migration; against the
  preflight, only `alembic_version` changed and `proposal_drafts` is new.
- Grants identical to the preflight. Phase 50 PASS. Verifier 462/462 and 11/11, 0 at risk, no
  warnings.

**Operational snapshots.** These are kept outside Git, in the operator's private snapshot directory
(directory 700, files 600), in the Phase 229 format, with the `proposal_drafts` column, index and
constraint definitions added once the table exists. The table-data digest is the SHA-256 of
`{table: {count, checksum}}` as sorted-key JSON.

| File | Captured | File SHA-256 | Table-data digest |
|---|---|---|---|
| `prod_snapshot_230_preflight.json` (head 028, 40 tables) | 2026-12-12T17:27:08Z | `e37f4c70d65a8829f23ed204aa8e4f60969d58cb1f872ab2a9f47043b533619c` | `1c70d2fc6750cfa5cee1ec19295f28f69868b4536805b645e2454fe91232bef1` |
| `prod_snapshot_230_postdeploy.json` (head 029, 41 tables) | 2026-12-12T18:20:56Z | `52d5c0fefcb5b0e07c08fd86f3cffede8a543269845a79c23241d81a97763b9f` | `64d8644ed1ff7c1e0bfe8cc3e0983e5e6fc41b4a5de9de673d14764504e0d3bb` |

**Deferred operational acceptance.** This is not unfinished implementation. The behaviour is built and
validated offline (`make validate-phase230`). Production has no roadmap item, so no proposal can be
drafted yet. When legitimate engagement work produces suitable roadmap items and a consultant
prepares the first real proposal, confirm that:
- the proposal is created from suitable items only, with the internal-draft label on every page;
- saves append numbered drafts, a save from an older draft is refused, and an identical save,
  creation or version request writes nothing;
- fixing a version stores immutable `artifact_versions` content that reconstructs exactly and
  matches its hash, and an unchanged draft does not create a second version;
- when a selected item is superseded, deferred or declined, or its recommendation is no longer
  current, the draft flags it with the reason, nothing is substituted, no new version can be fixed
  until the consultant removes or replaces it, and earlier versions stay unchanged;
- no roadmap item, phase, task, recommendation or engagement changes, and no fee, term, approval,
  release or authorization of work appears;
- the package and approval routes refuse the proposal, and Final Report content, hashes, packages,
  approvals and releases are unaffected.

**Limitations.**
- **MySQL concurrency not demonstrated.** The harness runs on SQLite, which ignores the engagement
  row lock (`SELECT … FOR UPDATE`). Serialization of concurrent saves and version requests under
  MySQL row locks has not been shown empirically; the unique `(artifact_id, draft_number)` key, the
  stale-base check and the identical-content check are the backstops, and fixing a version re-reads
  in a second transaction that those keys cover.
- The recommendation-linked source path was exercised offline only, as in Phase 229.
- R2 objects and Render or Vercel environment settings were not inspected directly. No change was
  made to them. Render details are as read by the operator.
