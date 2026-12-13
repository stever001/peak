# Phase 234: Accepted Proposal-to-Authorized-Work Integration

Back to [`PHASE_INDEX.md`](PHASE_INDEX.md). Baseline `ac3eefa`. Builds on
[`PHASE233_CLIENT_PROPOSAL_ACCEPTANCE.md`](PHASE233_CLIENT_PROPOSAL_ACCEPTANCE.md) and the Phase 217
roadmap and engagement phases.

**Status: implemented in the repository; not deployed.** It adds migration
`031_proposal_work_authorizations`, which is **not applied to production**. The production verifier
pin stays at 030 until the migration is applied.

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

## Deployment (not performed)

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
