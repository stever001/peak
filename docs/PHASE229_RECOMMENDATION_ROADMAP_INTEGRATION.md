# Phase 229 — Recommendation-to-Roadmap Integration

Back to [`PHASE_INDEX.md`](PHASE_INDEX.md). Baseline `a388d1c`.

**Status: CLOSED in production (2026-12-10)**, with operational acceptance deferred (see *Production
cutover and closure*). Implementation `a908174`; migration `028_roadmap_item_recommendation_source`
applied 2026-12-10; verifier pin `3502757` (028); Render API live at `3502757`.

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

## Production sequencing (performed 2026-12-10; record below)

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

## Production cutover and closure (2026-12-10)

**Status: complete. Phase 229 is CLOSED in production**, with operational acceptance deferred (below).
No roadmap item, recommendation, observation or review was created in production; no synthetic data.

**Preflight (read-only, 2026-12-10T06:06Z).** The repository was clean at `a908174`, with HEAD equal to
`origin/main`. As the read-only account:
- head `027_consultant_recommendation_revisions`, 40 base tables;
- verifier at 027, run from an `a388d1c` worktree: `verified_safe_no_remediation_required`, 451/451
  governed columns deterministic, 11/11 idempotency boundaries safe, 0 at risk, no warnings;
- all 40 tables identical in count, checksum, creation time, engine and collation to the Phase 228
  post-deploy snapshot (file SHA-256 `ee30369a…f5a`, table-data digest `a428fef2…bef9`, both
  recomputed).

As the runtime account, grants were identical to the Phase 228 record and the Phase 50 gate passed.
`/healthz` returned 200. Logged out, the roadmap, recommendation, assessment and phase routes
returned 401. The Vercel production deployment of `a908174` was `success`.

**Migration (2026-12-10T06:07Z).** `027_consultant_recommendation_revisions` →
`028_roadmap_item_recommendation_source`, applied with the migration credential (`peak_prod_migrate`)
under the production guard. The runtime credential was not used. Afterwards, read-only:
- head `028`, still 40 base tables, no new table;
- `roadmap_items.source_recommendation_revision_id`: `varchar(64)`, nullable, `utf8mb4_bin`, no
  default, as the migration defines it; index `ix_roadmap_items_source_recommendation_revision_id`
  (non-unique, that one column);
- every other table identical to the preflight snapshot except `alembic_version`, which the
  migration updates.

**The altered table.** `roadmap_items` had 0 rows before and after, so no existing value could change
and no row carries a source.
- All 28 existing column definitions are unchanged, and the digest of their row values is identical.
- The 9 existing indexes are intact.
- The primary key, `uq_roadmap_items_supersedes` and the three checks (`ck_roadmap_items_origin`,
  `_sequence`, `_status`, with identical clauses) are intact. There is no trigger.
- Its checksum stays 0 (empty table). Its `CREATE_TIME` moved from 2026-10-23 21:36:46 to
  2026-12-10 06:07:09: MySQL rebuilt the table for the `ALTER TABLE`. That is the expected effect of
  this migration, and the value has not changed since.

**Grants and immutability.** The grants are unchanged, with no new UPDATE or DELETE and no ALL
PRIVILEGES or GRANT OPTION. Phase 50 gate PASS. The schema-wide INSERT covers the new column when an
item is created.

The existing table-level UPDATE on `roadmap_items`, kept for the decision and supersede actions,
**technically covers the new column as well**. The source reference is fixed by the application, not
by a database privilege: the controlled-write allowlist lets only the create action write it, and the
decision and supersede actions cannot.

**Verifier pin.** `3502757` moves `EXPECTED_ALEMBIC_HEAD` to `028_roadmap_item_recommendation_source`.
The Phase 228 harness now accepts 027 or a later applied head, and the Phase 229 harness expects 028.
The verifier at 028 was run twice with identical output: `verified_safe_no_remediation_required`,
40 base tables, head matches, 452/452 governed columns deterministic, 11/11 idempotency boundaries
safe, 0 at risk, no warnings. Full `make validate` exit 0 (104 harnesses) after the local pin commit
and before the push.

**Release (as read from Render by the operator).**
- Render API `peak-consultant-api`, deploy `dep-dcd47im8bjmc73b8hn6g` of
  `35027576fc82c88cd89613880e078c416a6f9c1c` (contains `a908174`), manual API trigger, replacing
  `dep-dccdarnlot8c73cgtttg` (`e7c26ad`). The build cache was kept.
- Instance `srv-dan03c3tqb8s73a39tgg-7v2q9`. Started 2026-12-10T06:16:42Z, finished 06:17:35Z,
  status **Live**. Auto-Deploy off.
- Startup was normal (Uvicorn on port 10000). Logs through 2026-12-10T06:22:41Z show 0 errors,
  0 warnings and 0 critical events. No Render configuration or environment change.
- Phase 229 extends existing routes, so no 404-to-401 transition was expected. The exact deployed SHA
  is what establishes the deployment.

**Post-deploy checks (read-only, 2026-12-10T06:42–06:45Z).**
- `/healthz` 200 on three consecutive requests.
- Logged out, these return 401:
  - the roadmap read, create, decision and revision routes;
  - phase list, creation and detail;
  - the recommendation write and the Lead review;
  - the assessment, Final Report, package list, release package and DOCX;
  - the engagement list and detail, and `/auth/me`.
- An unknown route returns 404. The Vercel production deployment of `35027576` is `success`.
- Head `028`, 40 base tables. Every table other than `roadmap_items` and `alembic_version` matches the
  preflight snapshot, and all 40 match the capture taken right after the migration.
- The 30-table baseline is still at 133 rows, with counts and checksums identical to the Phase 227
  snapshot. The only creation-time difference across all tables is the `roadmap_items` rebuild above.
- The seven Phase 217–222 tables (including `roadmap_items`), `observation_lead_reviews` and
  `consultant_recommendation_revisions` all have 0 rows.
- Grants are identical to the preflight. Phase 50 PASS. The verifier result is as at the pin.

**Operational snapshots.** These are kept outside Git, in the operator's private snapshot directory
(directory 700, files 600). Each holds per-table count, `CHECKSUM TABLE`, creation time, engine and
collation; the head and the runtime grants; and the `roadmap_items` column, index and constraint
definitions with a digest of its row values. The table-data digest is the SHA-256 of
`{table: {count, checksum}}` as sorted-key JSON.

| File | Captured | File SHA-256 | Table-data digest |
|---|---|---|---|
| `prod_snapshot_229_preflight.json` (head 027, 40 tables) | 2026-12-10T06:06:34Z | `369c841632472d24b4b54a8451920955d25d54954984067e94146f4a660cc8e2` | `a428fef2747dd9e55bd2dbed728d15f338188f8c799928b33d5ed3c225957fc9` |
| `prod_snapshot_229_postdeploy.json` (head 028, 40 tables) | 2026-12-10T06:44:49Z | `f903a57971966e6c76c7f2409c693d8add47785aa4934902e83b8886a2e49823` | `1c70d2fc6750cfa5cee1ec19295f28f69868b4536805b645e2454fe91232bef1` |

**Deferred operational acceptance.** This is not unfinished implementation. The behaviour is built
and validated offline (`make validate-phase229`). Production has no consultant-authored
recommendation and no roadmap item, so there is nothing to observe yet. When legitimate engagement
work produces one, confirm that:
- a current consultant-authored recommendation can support a proposed roadmap item;
- the exact recommendation revision is kept;
- an identical replay creates no duplicate, while deliberately different proposals remain possible;
- a stale recommendation cannot support acceptance or new phase creation;
- a consultant can revise a stale proposal against the recommendation now in use;
- historical provenance stays resolvable;
- previously authorized phases are unchanged;
- a proposal authorizes no work and creates no tasks;
- Final Report content, its hashes, packages, approvals and releases are unaffected.

**Limitations.**
- The evidence-backed recommendation path was exercised offline with a substituted assessment,
  because the consultant workspace cannot yet create eligible evidence end to end.
- The SQLite harness demonstrates the replay rule. It does not demonstrate MySQL row-lock
  serialization under concurrent Phase 229 requests, which has not been shown empirically.
- R2 objects and Render or Vercel environment settings were not inspected directly. No change was
  made to them, and the operator reports no Render change. Render details are as read by the
  operator.
