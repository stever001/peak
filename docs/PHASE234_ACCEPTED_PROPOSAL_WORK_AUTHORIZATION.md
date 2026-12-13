# Phase 234: Accepted Proposal-to-Authorized-Work Integration

Back to [`PHASE_INDEX.md`](PHASE_INDEX.md). Baseline `ac3eefa`. Builds on
[`PHASE233_CLIENT_PROPOSAL_ACCEPTANCE.md`](PHASE233_CLIENT_PROPOSAL_ACCEPTANCE.md) and the Phase 217
roadmap and engagement phases.

**Status: CLOSED in production (2026-12-13)**, with first-use operational acceptance deferred (see
*Production cutover and closure*). Implementation `b84fb98`. Migration
`031_proposal_work_authorizations` was applied to production on 2026-12-13, and the verifier pin was
moved to 031 in `dd351d9`. Render API live at `dd351d9`.

## Outcome

The engagement's Lead Consultant or an Administrator can turn a recorded client acceptance into
explicitly authorized consulting work, one phase at a time. **Client acceptance alone still
authorizes nothing.** Each authorization is a separate, confirmed human act for one roadmap item of
the accepted proposal.

## The act

`POST /proposals/{id}/work-authorization` names:

- the acceptance record in force and its package hash, as the consultant was shown them;
- the roadmap item;
- the item's current phase as shown (`null` when it has none);
- what the client agreed to, an optional reference and an explicit confirmation.

Under the engagement row lock (taken first, Phase 230 form), the service requires all of these:

| Requirement | Refusal |
|---|---|
| The actor is the engagement's Lead Consultant or an Administrator (the existing phase-authorization rule) | `lead_or_admin_required` (403) |
| The named acceptance is the one in force: not voided, not superseded by a correction | `acceptance_voided`, `acceptance_changed` |
| That acceptance is of the proposal's current release | `acceptance_not_current_release` |
| The package hash matches, and the stored package still verifies | `hash_mismatch` |
| The item is part of the accepted proposal version | `roadmap_item_not_in_proposal` |
| The item is still suitable (not superseded, deferred or declined; its source recommendation current) | `roadmap_item_not_eligible` |
| The item is **accepted on the roadmap**. It is never accepted on the consultant's behalf. | `roadmap_item_not_accepted` |
| The item's work was not already authorized from a proposal | `work_already_authorized` |
| The item's phase is as shown, and still planned | `phase_changed`, `phase_already_authorized` |

The phase is then authorized:

- **Reuse.** An existing planned phase for the item is reused. Otherwise the one planned phase the
  roadmap already allows is created, so there is never a duplicate phase (unique per roadmap item).
- **The same update as by hand.** `engagement_phases.record_authorization` is the planned-only
  `record_phase_authorization` update that manual authorization uses, with the same columns: basis,
  reference, authorizing consultant and time.
- **Provenance.** One `proposal_work_authorizations` row is appended. It binds the exact acceptance
  record, proposal version, release package, release, content and package hashes, roadmap item and
  phase, with whether the phase was reused.

An exact replay writes nothing (`recorded: false`). No task is generated.

**Conflicts are shown, not resolved.** A phase already authorized or completed, whether by hand or
from another proposal, appears as a blocker on that item. It is never authorized again.

## Historical integrity

Authorization records and their phases are never changed by later events. Instead, each record is
**flagged for review** with the reason:

- the acceptance was corrected after authorization;
- the acceptance was voided;
- the proposal was revised and re-released;
- the roadmap item is no longer accepted.

Nothing is cancelled or re-authorized automatically. No further work can be authorized against an
acceptance that is no longer in force or that is of an earlier release. A corrected acceptance may
authorize further work only under its new record id.

## Derived status

"Work authorized" is derived from persisted records, replacing Phase 233's constant "No":

- the acceptance status (`work_authorized`, `authorized_phase_count`,
  `authorizations_for_superseded_acceptance`);
- the delivery review's `authorized_work`.

Both come from `proposal_work_authorizations`.

## Interface

Below the client acceptance panel, an **Authorized work** panel shows:

- the accepted proposal's roadmap items, with roadmap status, existing phase and phase status;
- each item's blockers;
- for the Lead or an Admin, **Authorize this work** on each eligible item. The form is prefilled
  from the acceptance and requires confirmation.
- the authorization history, with review flags.

The acceptance panel's "Work authorized" row reads from the records.

## Persistence

Migration `031_proposal_work_authorizations` creates one append-only table:

- 13 governed identifier and hash columns;
- `phase_reused`;
- the ordinary-text basis and reference;
- the governance and audit columns;
- unique constraints on `roadmap_item_id` and on `phase_id`.

It adds one create-only allowlist action (`create_proposal_work_authorization`) and is `APPEND_ONLY`
in the runtime persistence map. ORM listeners refuse updates and deletes. The runtime needs SELECT
and INSERT only (already schema-wide) and **no grant change**: the phase update uses the existing
`engagement_phases` UPDATE grant.

## Boundaries

- Manual phase creation and authorization are unchanged.
- No task generation, work execution, billing, payment collection, client portal, e-signature or
  agent.
- No change to artifact versions, approvals, releases, acceptance records or the Final Report.

## Validation

`tests/validate_phase234_accepted_proposal_work_authorization.py` (in `make validate`, temporary
SQLite only) covers:

- migration 031 and its uniqueness;
- acceptance alone authorizing nothing;
- each refusal, with nothing written;
- valid authorization by the Lead (phase created) and by an Admin (planned phase reused);
- exact provenance, no tasks, replay and duplicate refusal;
- correction, void and revision preserving history and blocking further authorization;
- row immutability;
- unchanged manual authorization;
- the lock, the single shared phase update and the interface.

Earlier harnesses were updated only where they enumerate migrations or proposal routes. Phase 233's
status check now reads the derived keys.

## Deployment (performed 2026-12-13; record below)

1. **Preflight**, read-only, from a worktree at the pre-234 SHA (`ac3eefa`), because the verifier's
   expected tables come from the models.
2. **Apply 031** with the migration credential under the production guard. Expect 43 base tables,
   the new table empty, every other table unchanged apart from `alembic_version`, and grants
   unchanged.
3. **Advance the verifier pin to 031** in a separate commit.
4. **Deploy the Render API after the migration.** The acceptance and proposal-review reads now query
   the new table. The web may go first: against an older API it hides the section.

## Limitations

- MySQL row-lock serialization is designed but not demonstrated empirically; SQLite ignores the lock.
  The unique keys and the planned-only update are the backstops.
- A phase authorized by hand before this phase has no proposal provenance; it is shown as a
  conflict, not linked.
- The phase page does not yet show the proposal provenance; it is on the proposal's panel.
- Authorization records are ordered by time; two in the same second have no defined order.
- An acceptance is consultant-recorded, so authorized work rests on the consultant's statement of
  the client's agreement.

## Production cutover and closure (2026-12-13)

**Status: complete. Phase 234 is CLOSED in production**, with first-use operational acceptance
deferred (below). The migration, pin and deploy were done as planned. There was no grant or
configuration change. No work authorization, phase or other record was created in production; no
synthetic data.

**Preflight (read-only, 2026-12-13T05:13Z).**
- The repository was clean at `b84fb98`, with HEAD equal to `origin/main`. `/healthz` returned 200
  three times.
- The API was still `1289255`: `/proposals/{id}/work-authorization` returned 404 and
  `/acceptance` 401.
- Head `030`, 42 base tables. Verifier 478/478 and 11/11, 0 at risk, no warnings.
  - It was run from a temporary worktree at `ac3eefa`, because the Phase 234 models already expect
    43 tables. The worktree was then removed.
- Phase 50 PASS.
- All 42 tables and the runtime grants were identical to the Phase 233 post-deploy snapshot (file
  SHA-256 `774d8dd8…d1c7`; table-data digest `70a7e4d5…06966`, as expected).

**Migration (2026-12-13T05:13:37Z).**
- `030_proposal_acceptances → 031_proposal_work_authorizations` applied by the migration credential
  under the production guard; exit 0.
- Head `031`, 43 base tables, and `proposal_work_authorizations` created empty.
- Every pre-existing table is identical to the preflight snapshot apart from the `alembic_version`
  row. The `proposal_drafts` and `roadmap_items` structures are unchanged.
- Grants are unchanged. The runtime holds no UPDATE or DELETE on the new table and no table-level
  grant on it.
- Verifier at 031 (pin commit `dd351d9`): 43 tables, 496/496 governed columns (478 plus the new
  table's 18, the committed model's count), 11/11 idempotency boundaries, 0 at risk, no warnings.
  Phase 50 PASS.

**Release (as read from Render by the operator).**
- Render API deploy `dep-dcf2mb3l550s73fopt2g` of `dd351d9abf2a22f00f2f0f795378a9ef81521f41`,
  replacing `dep-dcf22jc0916s739kd73g` (`1289255`).
- Started 2026-12-13T05:20:44Z, finished 05:21:36Z, status **Live**. Auto-Deploy off.
- Startup was normal with repeated health checks returning 200. Logs through 05:23:27Z show
  0 errors, 0 warnings and 0 critical events.
- The migration preceded the deploy, as required.

**Post-deploy checks (read-only, 2026-12-13T05:24Z).**
- `/healthz` 200 on three consecutive requests.
- Logged out, `GET` and `POST /proposals/{id}/work-authorization` now return 401 (404 before).
- The acceptance, proposal, package and release-package routes, phase read, phase authorization and
  Final Report routes return 401. An unknown route returns 404.
- The Render deployment of `dd351d9` and the Vercel production deployment of `dd351d9` are both
  `success`.
- Head `031`, 43 base tables. Verifier 496/496 and 11/11, 0 at risk, no warnings. Phase 50 PASS.
- Grants are identical to the preflight snapshot.
- `proposal_work_authorizations` has 0 rows. All 42 pre-existing tables are identical to the
  preflight snapshot apart from `alembic_version`, and all 43 match the post-migration capture
  (digest `64218bfe…32cc`, as expected).

**Operational snapshots.** These are kept outside Git, in the operator's private snapshot directory
(directory 700, files 600), in the Phase 230 format.

| File | Captured | File SHA-256 | Table-data digest |
|---|---|---|---|
| `prod_snapshot_234_preflight.json` (head 030, 42 tables) | 2026-12-13T05:13:15Z | `33c4d7969e46d4c6aeb8e4f87a044595233d148e959a9408490d1825eb95d914` | `70a7e4d56474ebfce0dfbf24626c90e958a17d69ebac2130430ebd2c63906966` |
| `prod_snapshot_234_postdeploy.json` (head 031, 43 tables) | 2026-12-13T05:24:19Z | `cdda6ce251ce3f33ae8459f33818a0d0c31ddeec0c0e2c0efcbe2860e43fa95c` | `64218bfe60b2a4b4b37e9ac98a4a80d5d155d3c23997f6af811c742e3c8732cc` |

The digest changed only through the `alembic_version` row and the new empty table.

**Deferred first-use acceptance.** This is not unfinished implementation. The behaviour is built and
validated offline (`make validate-phase234`). Production has no recorded client acceptance, so no work
can yet be authorized from one. When the Lead or an Administrator first authorizes work from a real
acceptance, confirm that:
- the record binds the exact acceptance record, version, release package, release, hashes, roadmap
  item and phase;
- the phase is reused or created once, and authorized with the stated basis;
- no task is created, and the roadmap item was already accepted;
- a replay writes nothing, and a duplicate or a phase already authorized is refused and shown;
- the acceptance panel's "Work authorized" reflects the record.

**Limitations at closure** (as reported at implementation).
- MySQL row-lock serialization is designed but not demonstrated empirically. The unique keys and the
  planned-only update are the backstops.
- A phase authorized by hand before this phase has no proposal provenance; it is shown as a
  conflict, not linked.
- The phase page does not yet show proposal provenance; it is on the proposal's panel.
- Two authorizations made in the same second have no defined order in the history.
- Authorized work rests on a consultant-recorded acceptance, not an independently verified client
  agreement or signature.
- Render details are as read by the operator. Render and Vercel environment settings were not
  inspected directly, and no change was made to them.
