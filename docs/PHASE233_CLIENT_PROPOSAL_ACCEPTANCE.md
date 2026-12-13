# Phase 233: Client Agreement and Acceptance

Back to [`PHASE_INDEX.md`](PHASE_INDEX.md). Baseline `b526809`. Builds on
[`PHASE232_PROPOSAL_APPROVAL_CLIENT_DELIVERY.md`](PHASE232_PROPOSAL_APPROVAL_CLIENT_DELIVERY.md) and
[`ARTIFACT_LIFECYCLE.md`](ARTIFACT_LIFECYCLE.md) §13 ("accepted proposal").

**Status: implemented in the repository; not deployed.** It adds migration
`030_proposal_acceptances`, which is **not applied to production**. The production verifier pin stays
at 029 until the migration is applied.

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

## Deployment (not performed)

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
