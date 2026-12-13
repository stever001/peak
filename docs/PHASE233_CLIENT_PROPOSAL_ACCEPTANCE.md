# Phase 233: Client Agreement and Acceptance

Back to [`PHASE_INDEX.md`](PHASE_INDEX.md). Baseline `b526809`. Builds on
[`PHASE232_PROPOSAL_APPROVAL_CLIENT_DELIVERY.md`](PHASE232_PROPOSAL_APPROVAL_CLIENT_DELIVERY.md) and
[`ARTIFACT_LIFECYCLE.md`](ARTIFACT_LIFECYCLE.md) §13 ("accepted proposal").

**Status: CLOSED in production (2026-12-13)**, with first-use operational acceptance deferred (see
*Production cutover and closure*). Implementation `3bc6ba9`. Migration `030_proposal_acceptances`
was applied to production on 2026-12-13, and the verifier pin was moved to 030 in `1289255`. Render
API live at `1289255`.

## Outcome

A consultant can record that the client accepted a released commercial proposal. The record binds the
exact release:

- the release package, its release record and the proposal version;
- the content hash and the package hash.

It also states:

- who accepted for the client, and their position or capacity;
- the acceptance date and method (signed agreement, e-mail confirmation or other written
  confirmation);
- a supporting reference, such as a signed agreement's file reference or an e-mail's sender, date and
  subject.

Peak adds the recording consultant and the time.

**Recorded, not verified.** Every record has `verification_status = consultant_recorded` (the only
value the schema allows). Peak stores the consultant's statement of what the client did. It holds no
client document, verifies no signature and contacts nobody. The interface says so beside every
acceptance.

**Recording acceptance authorizes no work.** The proposal workspace shows three separate states:

| State | Meaning |
|---|---|
| Released | The proposal's current release exists (Phase 232). |
| Client acceptance recorded | A consultant-recorded acceptance is in force, for this release or an earlier one. |
| Work authorized | Always **No**. Recording acceptance creates or changes no phase, task, roadmap item or engagement. |

## Persistence: migration 030, one append-only table

`proposal_acceptances` is insert-only. ORM updates, deletes and bulk changes are refused. It has one
create-only allowlist action (`create_proposal_acceptance`) and is classified `append_only`, so the
runtime needs only SELECT and INSERT, which it already holds schema-wide. There is no grant change,
and the Phase 50 gate would fail on an UPDATE grant. No existing table or column changes.

Columns:
- **Identity:** `id` (`pacc_…`), `client_id`, `engagement_id`, `artifact_id`.
- **History:** `record_number` (unique per proposal), `action`, `supersedes_acceptance_id`.
- **Exact release:** `artifact_version_id`, `release_package_id`, `release_id`, `content_hash`,
  `package_hash`.
- **Details:** `accepted_by_name`, `accepted_by_capacity`, `accepted_on` (date),
  `acceptance_method`, `supporting_reference`, `reason`.
- **Recorder:** `verification_status`, `recorded_by_consultant_id`, and the standard governance and
  audit columns (`created_at` is the recording time).

Check constraints enforce:
- the action values;
- details present unless voided;
- a reason on every correction or void, and none on an acceptance;
- the method values;
- the single verification status.

No new artifact type: the accepted proposal is the released package the record points to.

## Records and history

Records of one proposal are numbered 1, 2, 3. The highest number is current; earlier records stay as
history and nothing is overwritten.

| Action | When | Effect |
|---|---|---|
| `accept` | The proposal has a current release and no acceptance of that release is in force. | The client accepted that release. |
| `correct` | An acceptance is in force. | Restates its details, with the reason, for the **same** package. |
| `void` | An acceptance is in force. | Records that it was made in error, with the reason. A new acceptance may follow. |

**No transfer.** An acceptance is never moved to another package. A correction naming another
package is refused. If the proposal is revised and released again, the earlier acceptance stays bound
to its package and is shown as "for an earlier release". The new release needs its own acceptance.

## Rules (all under the engagement row lock)

`record_acceptance` reads the proposal's engagement id, rolls back and takes the engagement row lock
as the first statement of a new transaction (the Phase 230 form). It then checks, in order:

1. **Current release.** For `accept`, the package is the proposal's latest, it is released, and its
   version is the latest. Refusal codes:
   - `proposal_not_released`: an unreleased package;
   - `proposal_superseded`: an older package, or a newer version fixed since release;
   - `invalid_field`: another proposal's package or a Final Report package.
2. **Exact package.** The submitted package hash equals the package's hash, and every stored hash
   still verifies (`hash_mismatch`).
3. **Authorized consultant.** The engagement's Lead Consultant, or the Lead or Final Approver of that
   release (`not_authorized`). Logged-out requests get 401.
4. **Details.** All are required. The date may not be in the future or before the release (one day's
   grace for time zones). The method must be one of the three listed (`invalid_field`).
5. **Replay and conflict.** The request names the current record the consultant was shown. An exact
   replay of the record now current returns `recorded: false` and writes nothing. A stale record id
   is refused (`acceptance_changed`), as is a second acceptance of the same release
   (`acceptance_already_recorded`) and a correction that changes nothing (`nothing_to_correct`). The
   unique `(artifact_id, record_number)` key backstops concurrent writes.

Phase 232 releases take the same engagement lock, so a release and an acceptance never interleave.

## API and interface

- **Routes.** `GET /proposals/{id}/acceptance` returns the state, blockers, authorized consultants
  and full history. `POST /proposals/{id}/acceptance` takes `{action, release_package_id,
  package_hash, current_acceptance_id, details…, reason}`.
- **Review flag.** The Phase 232 proposal review's `client_acceptance` now reports whether an
  acceptance is in force; `authorized_work` stays `false`.
- **Workspace.** The released-proposal delivery panel gains a *Client acceptance* section:
  - the three states;
  - the acceptance in force, with the verification note;
  - **Record client acceptance**, for authorized consultants, with a confirmation that it
    authorizes no work;
  - correct and void forms;
  - the history.
- **Older API.** The page tolerates an API without Phase 233 (404): the section is simply absent.

## Boundaries

Not implemented:
- a client portal, electronic signatures or signature verification;
- document upload or storage;
- e-mail or any automated sending;
- billing, invoicing or payment collection;
- phase creation or work authorization.

Artifact versions, packages, renditions, approvals, designations, releases and the Final Report are
unchanged. The harness checks every artifact table row-for-row across the acceptance writes.

## Validation

`tests/validate_phase233_client_proposal_acceptance.py` (`make validate-phase233`, in
`make validate`) covers:

- **Migration 030:** creates only the table and alters nothing. Record numbers are unique per
  proposal, downgrade removes only the table, it writes no data and revises 029. The verifier pin is
  not advanced. There is one create-only action, classified append-only.
- **Eligibility:**
  - no package, or an unreleased package, is refused;
  - logged-out requests, an unauthorized consultant, a wrong hash and a Final Report package are
    refused;
  - missing details, future or pre-release dates, a reason on an acceptance, an unknown method and a
    stale current record are refused;
  - nothing is written by any refusal.
- **The record:**
  - exact binding to the package, release, version and both hashes;
  - all the details, the consultant and the time;
  - consultant-recorded verification and no work authorized;
  - the delivery review's acceptance flag.
- **Replay and conflict:** an exact replay writes nothing; stale, cross-consultant and second
  acceptances are refused.
- **History:**
  - correction refusals (no reason, unchanged details, stale record, unauthorized);
  - a correction is a new record; the original row stays byte-identical;
  - the correction replay is idempotent;
  - void rules; nothing can be corrected after a void; re-acceptance after a void;
  - ORM update, delete and bulk update are refused;
  - no artifact-table change.
- **No transfer:**
  - a newer version blocks acceptance while the recorded one stays;
  - an unreleased new package is refused;
  - after the new release, the old acceptance is shown as for an earlier release and cannot be moved;
  - the new release takes its own record while the original stays unchanged.
- **No work:** phases, tasks, roadmap items and engagements are unchanged, and there is no signature,
  e-mail, payment, phase or authorization route.
- **Static:**
  - the lock is the first statement;
  - the service writes only this table;
  - the panel shows the three states and the notes;
  - the Makefile target is present.

Earlier harnesses updated for the intended change:
- Phases 11, 224, 225, 227, 229, 230, 231 and 232 accept migration 030 and the new table.
- Phases 230, 231 and 232 accept the acceptance route in their route boundary checks. Signature,
  e-mail, payment and authorization routes are still refused.

## Deployment (performed 2026-12-13; record below)

1. Read-only preflight; then apply `030_proposal_acceptances` with the migration credential (no
   grant change).
2. Advance the verifier pin to 030 (one more table), in a separate commit after the migration.
3. Manual Render API deploy, then Vercel.
4. Checks: `/healthz` 200; `GET` and `POST /proposals/{id}/acceptance` return 401 logged out; head
   030, 42 tables; verifier and Phase 50 PASS; the new table empty; every other table unchanged.

**Order.**
- **Migrate before the API deploy.** The new API reads the table on the proposal review.
- **The web may go first.** Against an older API it hides the section.

## Limitations

- The acceptance is the consultant's statement. Peak does not verify signatures, hold the client's
  document or confirm the representative's authority.
- MySQL row-lock serialization is designed but not demonstrated (SQLite harness; static
  lock-placement check). The unique record-number key and the current-record check are the
  backstops.
- The acceptance date is checked against the UTC date with one day's grace; local time zones are not
  modelled.
- A recorded acceptance does not block later revisions or releases of the proposal. It simply stays
  bound to its own release.

## Production cutover and closure (2026-12-13)

**Status: complete. Phase 233 is CLOSED in production**, with first-use operational acceptance
deferred (below). The migration, pin and deploy were done as planned. There was no grant or
configuration change. No acceptance or other record was created in production; no synthetic data.

**Preflight (read-only, 2026-12-13T04:31Z).**
- The repository was clean at `3bc6ba9`, with HEAD equal to `origin/main`. `/healthz` returned 200
  three times.
- The API was still `ed0c799`: `/proposals/{id}/acceptance` returned 404 and the package routes 401.
- Head `029`, 41 base tables. Verifier 462/462 and 11/11, 0 at risk, no warnings.
  - It was run from a temporary worktree at `b526809`, because the Phase 233 models already expect
    42 tables. The worktree was then removed.
- Phase 50 PASS.
- All 41 tables and the runtime grants were identical to the Phase 232 post-deploy snapshot (file
  SHA-256 `e2f52c4a…8e93`; table-data digest `64d8644e…bb`, recomputed).

**Migration (2026-12-13T04:31:45Z).**
- `029_proposal_drafts → 030_proposal_acceptances` applied by the migration credential under the
  production guard (`PEAK_ALEMBIC_TARGET=production` with both confirmations); exit 0.
- Head `030`, 42 base tables, and `proposal_acceptances` created empty.
- Every pre-existing table is identical to the preflight snapshot apart from the `alembic_version`
  row. The `proposal_drafts` and `roadmap_items` structures are unchanged.
- Grants are unchanged: SELECT and INSERT schema-wide, plus the existing table-level UPDATEs. The
  runtime holds no UPDATE or DELETE on the new table.
- Verifier at 030 (pin commit `1289255`): 42 tables, 478/478 governed columns (the committed model's
  count; the new table adds 16), 11/11 idempotency boundaries, 0 at risk, no warnings. Phase 50 PASS.

**Release (as read from Render by the operator).**
- Render API `peak-consultant-api`, deploy `dep-dcf22jc0916s739kd73g` of
  `12892557bae3cc5e521db99316899e64185b1437`, replacing `dep-dcf0aodg1s2s73907iqg` (`ed0c799`).
- Started 2026-12-13T04:38:37Z, finished 04:39:37Z, status **Live**. Auto-Deploy off.
- Startup was normal with repeated health checks returning 200. Logs through 04:40:16Z show
  0 errors, 0 warnings and 0 critical events.
- The migration preceded the deploy, as required: the API reads the new table on the proposal review.

**Post-deploy checks (read-only, 2026-12-13T04:41Z).**
- `/healthz` 200 on three consecutive requests.
- Logged out, `GET` and `POST /proposals/{id}/acceptance` now return 401 (404 before). The other
  proposal routes, the package routes, the Final Report and the release-package routes (record,
  DOCX, release) return 401. An unknown route returns 404.
- The Render deployment of `1289255` and the Vercel production deployment of `1289255` are both
  `success`.
- Head `030`, 42 base tables. Verifier 478/478 and 11/11, 0 at risk, no warnings. Phase 50 PASS.
- Grants are identical to the preflight snapshot.
- `proposal_acceptances` has 0 rows. All 41 pre-existing tables are identical to the preflight
  snapshot apart from `alembic_version`, and all 42 match the post-migration capture.

**Operational snapshots.** These are kept outside Git, in the operator's private snapshot directory
(directory 700, files 600), in the Phase 230 format.

| File | Captured | File SHA-256 | Table-data digest |
|---|---|---|---|
| `prod_snapshot_233_preflight.json` (head 029, 41 tables) | 2026-12-13T04:31:19Z | `5e26c7d7a0cb8c093df5a1536a0947e99ccecc76d79a6877cd96db8e7d1425c8` | `64d8644ed1ff7c1e0bfe8cc3e0983e5e6fc41b4a5de9de673d14764504e0d3bb` |
| `prod_snapshot_233_postdeploy.json` (head 030, 42 tables) | 2026-12-13T04:41:41Z | `774d8dd8e28d94422dfdcbb612fe5c5e9f3705161acdf42d1c81a59ab204d1c7` | `70a7e4d56474ebfce0dfbf24626c90e958a17d69ebac2130430ebd2c63906966` |

The digest changed only through the `alembic_version` row and the new empty table.

**Deferred first-use acceptance.** This is not unfinished implementation. The behaviour is built and
validated offline (`make validate-phase233`). Production has no released proposal, so there is no
acceptance to record yet. When a consultant first records a real client's acceptance, confirm that:
- the record binds the exact current release (package, release, version and both hashes) with the
  representative, capacity, date, method, reference, consultant and time;
- only the Lead Consultant or an approver of that release can record it;
- a replay writes nothing, and a conflicting or stale request is refused;
- corrections and voids append with reasons and the history is intact;
- the screen shows Released, Client acceptance recorded and Work authorized: No, and no phase, task
  or roadmap item changes.

**Consultant-recorded, not verified client agreement.** A record is the consultant's statement of
the client's confirmation (`verification_status = consultant_recorded`, the only value allowed). It
is not an independently verified client agreement or signature. Peak verifies no signature, holds no
client document and does not confirm the representative's authority. Any contractual reliance must
rest on the document named in the supporting reference, outside Peak.

**Limitations at closure.**
- MySQL row-lock serialization of acceptance writes against releases and other proposal writes is
  designed but not demonstrated empirically. The SQLite harness ignores the engagement row lock and
  checks only where the lock is placed. The unique `(artifact_id, record_number)` key and the
  current-record check remain the backstops.
- Render details are as read by the operator. Render and Vercel environment settings were not
  inspected directly, and no change was made to them.
