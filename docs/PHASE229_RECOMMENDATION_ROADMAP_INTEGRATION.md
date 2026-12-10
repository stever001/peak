# Phase 229 — Recommendation-to-Roadmap Integration

Back to [`PHASE_INDEX.md`](PHASE_INDEX.md). Baseline `a388d1c`.

**Status: implemented in the repository; not deployed.** Production stays on Phase 228 (`e7c26ad`,
head `027`). Migration `028_roadmap_item_recommendation_source` is not applied; the verifier pin
stays at `027`.

## Purpose

One business outcome: **a consultant can propose an engagement roadmap item explicitly linked to a
valid, current, consultant-authored recommendation.**

```
Discovery and observations → governed finding → actionable recommendation (Phase 228)
                           → proposed roadmap item (Phase 229)
                           → accepted → engagement phase → authorized → guided work (Phase 217)
```

Phase 229 ends at the proposed item. Everything after it is the unchanged Phase 217 lifecycle.

## Exact gap

- A Phase 217 roadmap item says what consulting work is proposed. It can cite discovery
  observations, a Peak Method template or nothing. It cannot say which recommendation it carries out.
- A Phase 228 recommendation says what should improve for one eligible finding. Nothing records what
  consulting work was proposed for it.
- The missing business fact is this: **this proposed work was put forward for that exact
  recommendation revision, by this consultant, at this time.** It cannot be derived from the
  recommendation, which says nothing about consulting work, nor from the roadmap item's framing,
  which the consultant writes freely. The recommendation's ID (`rec_<finding>`) is no substitute:
  evidence finding IDs are positional, and the wording behind one ID changes with each revision.

## Existing capabilities reused

| Need | Reused as is |
|---|---|
| The proposed work | `roadmap_items` (Phase 217): title, problem framing, rationale, expected outcome, sequence; `proposed` → `accepted` / `deferred` / `declined`; revision is a new item that supersedes the old one |
| Who proposed it, and when | `created_by_consultant_id`, `created_at`, plus the workspace stamp (`client_id`, `engagement_id`, owner, scope) |
| Acceptance, phase creation, authorization, tasks, readiness | The Phase 217 rules, unchanged; only the gates below are added |
| The recommendation and its provenance | The immutable Phase 228 `consultant_recommendation_revisions` row: text, statement, review provenance, author, time |
| Is that recommendation in use now? | The Phase 228 assessment selection (`authored_revision_id`, `unavailable_authored_recommendations`), built by the same workflow the routes use |
| Advisory framing | The existing advisory boundary check (Contract C21) on roadmap framing |
| Serializing concurrent writes | `SELECT … FOR UPDATE` on the engagement row, as Phase 213 approvals use |

## Selected mechanism

One nullable column on the existing table: **`roadmap_items.source_recommendation_revision_id`**
(migration `028`). It is a governed identifier, indexed, and null for every existing, manual, Peak
Method or synthesis item.

- It is written only by the create action. It sits in `ROADMAP_ITEM_FRAMING_COLUMNS`, which the
  allowlist forbids any non-create action from writing. A revision is a new item.
- The origin stays `consultant`. No new origin value, table, status or approval is added.
- Creation reuses `POST /engagements/{id}/roadmap-items`, with one optional field. Deliberate
  reassessment reuses `POST /roadmap-items/{id}/revision`, with the same field.

### Alternatives rejected

- **A link table (item ↔ revision).** It adds a second record of a fact fixed at creation, needs its
  own allowlist action, and lets links be added later. That would be a silent rebinding path.
- **Binding to `rec_<finding>` or the subject.** Finding IDs are positional, and a subject has many
  revisions. The exact revision is the only stable reference.
- **Copying the recommendation text or support into the item.** This duplicates the immutable
  Phase 228 row. The item's framing is the consultant's description of the work, not the
  recommendation's words.
- **A new origin value (`recommendation`).** That would change a CHECK constraint and every reader
  of origin, for no gain: the column already distinguishes linked items.
- **A stored "source current" flag.** It would go stale the moment a finding changed. Validity is
  derived on each read.
- **An idempotency-key column.** It would add a twelfth idempotency boundary to production. The
  replay rule below needs no new column.

## Persistence and provenance

What is kept, and where:

| Fact | Where |
|---|---|
| Exact recommendation revision | `roadmap_items.source_recommendation_revision_id` |
| Recommendation text, statement, review provenance, author, time | The Phase 228 revision row (insert-only, so always resolvable) |
| Engagement and client scope | `roadmap_items.engagement_id`, `client_id` (the revision must belong to the same engagement) |
| Roadmap item identity | `roadmap_items.id` |
| Who proposed it, and when | `created_by_consultant_id`, `created_at` |

Nothing is duplicated and no eligibility is stored. Revising, withdrawing or invalidating the
recommendation never touches the roadmap row.

## Eligibility at creation

A source is accepted only when **the assessment selects exactly that revision for its finding
now**. That means it is consultant-authored and is the latest revision for its subject. It must also
not be a withdrawal, its finding must be eligible now (Phase 117 evidence or Phase 226 Lead-reviewed
observation), its statement and review provenance must match exactly, and it must belong to the same
active workspace engagement.

The check is resolved inside the write, by the same assessment workflow the routes use. Refusals
(HTTP 422 with a code; 401 logged out):

| Case | Code |
|---|---|
| Fixed bounded recommendation (`rec_…`), unknown ID, or another engagement's revision | `recommendation_not_found` |
| Withdrawal, superseded revision, ineligible finding, or changed statement or review (also a stale client view) | `recommendation_not_current`, with the reason |
| Retired (deleted internal test) engagement | `engagement_deleted` |
| Non-workspace engagement | `not_a_workspace_engagement` |
| Template combined with a source | `invalid_field` |
| Audit, compliance, certification or assurance framing | `advisory_boundary` |

## Current-source validity (derived)

Every roadmap read derives, for each item with a source, a `source_recommendation` object. It holds
the revision's text, statement, author and time; `current`; and a fixed `status`:

| Status | Meaning |
|---|---|
| `current` | The assessment uses exactly this revision |
| `superseded` | A later revision of the recommendation replaced it |
| `withdrawn` | The recommendation was withdrawn |
| `not_eligible` | The finding is no longer eligible |
| `finding_changed` | The finding's statement or review changed after it was written |
| `unavailable` | The assessment cannot be read |

It also carries `subject_current_revision_id`, the revision now in use for the same finding, if
any. The assessment is built only when some item has a source, so roadmaps without linked items read
exactly as before.

### Four distinct things

| Concept | Recorded by | Changes when the recommendation changes? |
|---|---|---|
| **Historical provenance** | `source_recommendation_revision_id`, fixed | Never |
| **Current recommendation validity** | Derived on read | Yes, immediately |
| **Roadmap proposal acceptance** | `roadmap_items.status`, a consultant's recorded decision | No. It only gates new acceptance |
| **Engagement phase authorization** | `engagement_phases` authorization, a Lead or Admin act | Never. Existing phases are not touched |

## Stale proposal handling

When the source is no longer current:

- **The item stays**, with its original source. Nothing replaces the source with a newer revision.
- **Its decisions omit `accepted`**, and acceptance is refused (`recommendation_source_not_current`).
- **An accepted item without a phase cannot become a phase** (`can_create_phase: false`; same code).
- **Deferring and declining stay available** (existing transitions). So does returning a deferred
  item to proposed.
- **Deliberate reassessment** is the existing revision. The consultant revises the item and names
  the recommendation now in use (`source_recommendation_revision_id`, validated as current). The new
  item supersedes the old one, and the old one keeps its source as history. A revision that names no
  source keeps the old one, still stale. An accepted item is first deferred, then revised, as
  Phase 217 already requires.
- **Existing phases are unaffected.** A phase already created or authorized from the item is never
  cancelled, revoked or changed.

## Creation and replay

The write locks the engagement row first (`SELECT … FOR UPDATE`; ignored on SQLite), so concurrent
proposals on one engagement are serialized. Every later read sees any proposal committed before it.

- **An accidental replay** is a live (not superseded) item on the engagement with the same source
  revision and the same title, problem framing, rationale and expected outcome (and sequence, if
  given). The write returns that item and writes nothing.
- **A deliberate separate proposal** is the same recommendation with different wording. It creates
  a new item. There is no one-recommendation, one-item rule: distinct consulting work may address
  the same recommendation.
- **A stale submission** names a revision that is no longer current, and is refused.
- Manual and Peak Method creation have no replay rule, exactly as before.

## Authority and governance

- **Who may propose:** any signed-in consultant on an active workspace engagement, as for every
  Phase 217 roadmap action (C6). No new human authority.
- **C2:** the link is canonical persisted state. Validity is derived from canonical state.
- **C3:** a deterministic gate and a human act. No automation creates, accepts or frames anything.
- **C4:** discovery is still not evidence. The source must already be a governed finding's
  recommendation.
- **C5:** recommendations are unchanged. A roadmap item creates, rewords or approves none.
- **C18 / C19:** the exact revision is referenced, both rows are immutable in what matters, and
  history survives revision and withdrawal.
- **C21:** roadmap framing passes the advisory boundary. Proposed work is never an audit,
  compliance determination, certification or assurance engagement.

No LLM is used, and nothing is published, priced or billed.

## API and UI

**API.**
- `POST /engagements/{id}/roadmap-items` accepts `source_recommendation_revision_id`.
- `POST /roadmap-items/{id}/revision` accepts it as a deliberate rebind.
- Roadmap items now carry `source_recommendation_revision_id`. Roadmap reads also add
  `source_recommendation` and `can_create_phase`.
- `GET /engagements/{id}/assessment` adds `recommendation_roadmap_items`, keyed by revision ID,
  beside the assessment and outside it.

**Assessment page.** Each consultant-authored recommendation shows the roadmap work proposed from it,
linked to the roadmap, with work from earlier revisions marked as no longer in use. It also offers
**Propose roadmap item**: the existing roadmap form, empty, because the work's framing is the
consultant's own. The bounded wording offers no proposal.

**Roadmap page.** A linked item shows "From a consultant recommendation", whether that
recommendation is in current use (and why not), the revision's words, and a link to the
recommendation and its history in the assessment. A stale item asks for reassessment. Its revision
form offers "Base this revision on the recommendation now in use". If it is accepted, phase creation
is replaced by that instruction. Item cards have anchors, and the layout keeps the existing
touch-target classes for desktop and iPad.

No recommendation dashboard is added.

## Effect on reports and artifacts

None. The assessment's recommendations, the Final Report, its content hash, stored versions,
packages, approvals and releases are unchanged by proposing, revising or deciding roadmap items. The
report path reads no roadmap data. A roadmap proposal is not a commercial proposal artifact.

## Non-goals

No automatic roadmap creation; no AI framing; no prioritization, scoring, financial impact, ROI,
pricing or fees; no commercial proposal document, client acceptance, e-signature or billing; no
automatic phase creation, authorization or tasks; no implementation planning; no AgentNet
publication; no generalized workflow engine.

## Validation

`tests/validate_phase229_recommendation_roadmap_integration.py` (`make validate-phase229`, in
`make validate`) covers schema, creation and authority, provenance and staleness, replay, reports and
artifacts, existing paths, and static checks.

- **Evidence-backed path.** It runs through the write service with a substituted evidence assessment,
  as in Phase 228, because the consultant workspace still cannot create eligible evidence end to end.
- **Concurrency.** The `FOR UPDATE` serialization is MySQL behaviour and is not exercised by the
  SQLite harness. The replay rule itself is tested.
- **Harness updates.** Phases 224, 225 and 227 now accept migration 028.

The neutral wording for the Phase 228 snapshot location in `IMPLEMENTATION_PLAN.md` and
`PHASE_INDEX.md` restores the existing Phase 47–84 documentation rule (no credential-directory path
in those documents). That rule was broken by the Phase 228 closure commit `a388d1c`.

## Production sequencing (proposed, not performed)

1. Read-only preflight: head `027`, 40 base tables, verifier at 027 from an `a388d1c` worktree,
   Phase 50 gate. Compare every table with the Phase 228 post-deploy snapshot (file SHA-256
   `ee30369a…f5a`). `roadmap_items` is still empty.
2. Apply `028` with the migration credential under the production guard. Expect 40 base tables,
   one new nullable `utf8mb4_bin` column and one index on `roadmap_items`, and every other table
   unchanged. No grant change: INSERT is schema-wide, and the existing table-level UPDATE on
   `roadmap_items` is used only by actions that never write the column.
3. Move the verifier pin to `028` (a docs and tools commit) and rerun. Expect 452/452 governed
   columns and 11/11 idempotency boundaries.
4. Manual Render API deploy, Auto-Deploy off. The API must not run before `028`, because roadmap
   reads select the new column.
5. Read-only checks: `/healthz` 200, the roadmap routes 401 logged out, preservation unchanged,
   Phase 50 PASS.

No synthetic roadmap item or recommendation is created for acceptance.
