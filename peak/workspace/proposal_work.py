"""Phase 234: authorizing consulting work from a client's recorded acceptance of a proposal.

Recording a client's acceptance (Phase 233) authorizes nothing. Here the engagement's Lead
Consultant or an Administrator deliberately authorizes the work, one phase at a time, for a roadmap
item the accepted proposal covers. Each act:

- needs the acceptance in force (not voided or superseded by a correction) of the proposal's
  current release, named exactly (its record id and the package hash the consultant was shown);
- needs the roadmap item to be in that accepted version, **accepted on the roadmap** (it is never
  accepted on the consultant's behalf) and still suitable (its source recommendation current);
- reuses the item's existing planned phase, or creates the planned phase the roadmap already
  allows (one phase per item), and authorizes it through the existing ``record_phase_authorization``
  update: the same human act and the same columns as authorizing a phase by hand;
- appends one ``proposal_work_authorizations`` row binding the acceptance record, version, release
  package, release, both hashes, roadmap item and phase.

A phase that is already authorized or completed is shown as a conflict and never authorized again;
an item is authorized from a proposal at most once. An exact replay writes nothing. Every act takes
the engagement row lock first, like proposal, package and acceptance writes.

**History is never rewritten.** A later acceptance correction or void, a revised and re-released
proposal, or a roadmap change leaves earlier authorizations and their phases exactly as they are;
they are shown as needing review. Nothing cancels or re-authorizes work automatically, and no
further work can be authorized against an acceptance that is no longer in force. No task is
generated, nothing is executed, billed, signed, sent or collected.
"""

from __future__ import annotations

import secrets
from datetime import datetime
from typing import Optional

from peak.persistence.allowlist import WORKSPACE_ENGAGEMENT_CREATION_STAMP, is_allowed_workspace_write

from . import artifacts
from . import proposal_acceptance as pacc
from .service import ASSIGNMENT_ROLE, WorkspaceError

TABLE = "proposal_work_authorizations"
ACTION = "create_proposal_work_authorization"
BASIS_LIMIT = 4000
REFERENCE_LIMIT = 255
_FIELDS = {"acceptance_id", "package_hash", "roadmap_item_id", "phase_id", "authorization_basis",
           "authorization_reference", "confirm"}
SEPARATE_ACT_TEXT = ("Authorizing work is a separate, deliberate act by the engagement's Lead "
                     "Consultant or an Administrator, one phase at a time. It creates no tasks and "
                     "bills nothing.")


def _refuse(code: str, message: str):
    raise WorkspaceError(code, message)


def _text(value, label: str, limit: int, required: bool) -> Optional[str]:
    if value is None or (isinstance(value, str) and not value.strip()):
        if required:
            _refuse("invalid_field", f"{label} is required.")
        return None
    if not isinstance(value, str):
        _refuse("invalid_field", f"{label} must be text.")
    value = value.strip()
    if len(value) > limit:
        _refuse("invalid_field", f"{label} must be at most {limit} characters.")
    return value


def _now() -> datetime:
    return datetime.utcnow().replace(microsecond=0)


def links(session, artifact_id: str) -> list:
    """This proposal's work authorizations, oldest first."""
    from sqlalchemy import select

    from peak.db.models import ProposalWorkAuthorization as W

    return list(session.scalars(select(W).where(W.artifact_id == artifact_id)
                                .order_by(W.created_at, W.id)))


def _version_item_ids(session, version_id: Optional[str]) -> list:
    from peak.db.models import ArtifactVersion

    version = session.get(ArtifactVersion, version_id) if version_id else None
    return list(((version.source_references if version else None) or {})
                .get("roadmap_item_ids") or [])


def _phases(session, engagement_id: str) -> dict:
    """``{roadmap item id: phase}`` for the engagement's phases made from roadmap items."""
    from sqlalchemy import select

    from peak.db.models import EngagementPhase

    return {p.roadmap_item_id: p for p in session.scalars(
        select(EngagementPhase).where(EngagementPhase.engagement_id == engagement_id,
                                      EngagementPhase.roadmap_item_id.is_not(None)))}


def _all_item_links(session, engagement_id: str) -> dict:
    """``{roadmap item id: authorization}`` across every proposal of the engagement."""
    from sqlalchemy import select

    from peak.db.models import ProposalWorkAuthorization as W

    return {w.roadmap_item_id: w for w in session.scalars(
        select(W).where(W.engagement_id == engagement_id))}


def _basis(session, artifact, engagement, records):
    """``(acceptance in force for the current release or None, loaded package, blockers)``."""
    active = pacc._active(records)
    loaded, release_blockers = pacc._current_release(session, artifact.id)
    if active is None:
        voided = bool(records) and records[-1].action == pacc.VOID
        return None, loaded, ["The client's acceptance was voided. Work cannot be authorized "
                              "against it." if voided else
                              "No client acceptance is recorded. Record the client's acceptance "
                              "of the released proposal first."]
    if release_blockers or loaded is None or loaded[0].id != active.release_package_id:
        return None, loaded, ["The recorded acceptance is of an earlier release of this proposal. "
                              "Work can be authorized only from an acceptance of the current "
                              "release."]
    if engagement is None or engagement.deleted_at is not None:
        return None, loaded, ["This engagement is closed."]
    return active, loaded, []


def _item_rows(session_factory, session, artifact, item_ids, phases, item_links, can_act) -> list:
    from . import proposals

    roadmap = proposals._roadmap(session, artifact.engagement_id)
    states = proposals._source_state(session_factory, session, artifact.engagement_id, roadmap,
                                     item_ids)
    out = []
    for item_id in item_ids:
        item, suitability, _ = states[item_id]
        phase = phases.get(item_id)
        link = item_links.get(item_id)
        blockers = []
        if link is not None:
            blockers.append("Work for this item is already authorized from "
                            + ("this proposal." if link.artifact_id == artifact.id
                               else "another proposal."))
        elif phase is not None and phase.status != "planned":
            blockers.append(f"This item's phase is already {phase.status} outside this proposal. "
                            "Review that phase; it is not authorized again.")
        if item is None or suitability != "suitable":
            blockers.append(proposals.SUITABILITY_TEXT.get(suitability, "Not available."))
        elif item.status != "accepted":
            blockers.append("Accept this roadmap item on the roadmap first. Authorizing work "
                            "never accepts a roadmap item for you.")
        out.append({
            "roadmap_item_id": item_id,
            "title": item.title if item is not None else None,
            "roadmap_status": item.status if item is not None else None,
            "suitability": suitability,
            "phase": ({"id": phase.id, "title": phase.title, "status": phase.status,
                       "authorized_at": phase.authorized_at.isoformat()
                       if phase.authorized_at else None} if phase is not None else None),
            "authorization_id": link.id if link is not None else None,
            "eligible": not blockers,
            "can_authorize": can_act and not blockers,
            "blockers": blockers,
        })
    return out


def _link_dict(session, w, records_by_id, active, current_package_id, roadmap, phases) -> dict:
    from . import approvals

    names = approvals._names(session, [w.authorized_by_consultant_id])
    acc = records_by_id.get(w.acceptance_id)
    review = []
    if active is None or active.id != w.acceptance_id:
        latest = list(records_by_id.values())[-1] if records_by_id else None
        if latest is not None and latest.action == pacc.VOID:
            review.append("The client's acceptance was voided after this work was authorized.")
        else:
            review.append("The client's acceptance was corrected after this work was authorized. "
                          "Check the work still matches what the client accepted.")
    if current_package_id != w.release_package_id:
        review.append("The proposal has been revised since this work was authorized. The "
                      "authorized work still follows the version the client accepted.")
    item = roadmap.get(w.roadmap_item_id)
    if item is None or item.status != "accepted":
        review.append("The roadmap item is no longer accepted"
                      + (f" (it is now {item.status})." if item is not None else "."))
    phase = phases.get(w.roadmap_item_id)
    return {
        "id": w.id, "acceptance_id": w.acceptance_id,
        "acceptance_record_number": acc.record_number if acc is not None else None,
        "artifact_version_id": w.artifact_version_id, "release_package_id": w.release_package_id,
        "release_id": w.release_id, "content_hash": w.content_hash, "package_hash": w.package_hash,
        "roadmap_item_id": w.roadmap_item_id,
        "roadmap_item_title": item.title if item is not None else None,
        "phase_id": w.phase_id,
        "phase_title": phase.title if phase is not None and phase.id == w.phase_id else None,
        "phase_status": phase.status if phase is not None and phase.id == w.phase_id else None,
        "phase_reused": w.phase_reused,
        "authorization_basis": w.authorization_basis,
        "authorization_reference": w.authorization_reference,
        "authorized_by": {"id": w.authorized_by_consultant_id,
                          "name": names.get(w.authorized_by_consultant_id)},
        "authorized_at": approvals._when(w.created_at),
        "needs_review": bool(review),
        "review_reasons": review,
    }


def summary(session, artifact_id: str, records: Optional[list] = None) -> dict:
    """The derived work-authorization status, from persisted records only."""
    found = links(session, artifact_id)
    records = pacc._records(session, artifact_id) if records is None else records
    active = pacc._active(records)
    stale = sum(1 for w in found if active is None or active.id != w.acceptance_id)
    return {"work_authorized": bool(found), "authorized_phase_count": len(found),
            "authorizations_for_superseded_acceptance": stale}


def _state(session_factory, session, artifact, engagement, actor_id, actor_role) -> dict:
    from . import proposals

    records = pacc._records(session, artifact.id)
    active, loaded, blockers = _basis(session, artifact, engagement, records)
    can_act = bool(engagement is not None and (actor_role == ASSIGNMENT_ROLE
                                               or actor_id == engagement.assigned_consultant_id))
    current_package_id = loaded[0].id if loaded is not None and loaded[5] is not None else None
    version_id = (active.artifact_version_id if active is not None
                  else (loaded[1].id if loaded is not None else None))
    phases = _phases(session, artifact.engagement_id)
    item_links = _all_item_links(session, artifact.engagement_id)
    items = _item_rows(session_factory, session, artifact, _version_item_ids(session, version_id),
                       phases, item_links, can_act and active is not None)
    if active is None:
        for row in items:
            row["eligible"], row["can_authorize"] = False, False
    roadmap = proposals._roadmap(session, artifact.engagement_id)
    by_id = {r.id: r for r in records}
    history = [_link_dict(session, w, by_id, active, current_package_id, roadmap, phases)
               for w in reversed(links(session, artifact.id))]
    return {
        "proposal_id": artifact.id, "engagement_id": artifact.engagement_id,
        "acceptance": ({"id": active.id, "record_number": active.record_number,
                        "release_package_id": active.release_package_id,
                        "artifact_version_id": active.artifact_version_id,
                        "package_hash": active.package_hash,
                        "accepted_by_name": active.accepted_by_name,
                        "accepted_by_capacity": active.accepted_by_capacity,
                        "accepted_on": active.accepted_on.isoformat(),
                        "acceptance_method": active.acceptance_method,
                        "acceptance_method_label": pacc.METHODS.get(active.acceptance_method),
                        "supporting_reference": active.supporting_reference}
                       if active is not None else None),
        "blockers": blockers,
        "can_authorize": can_act and active is not None,
        "actor_may_authorize": can_act,
        "items": items,
        "history": history,
        "status": summary(session, artifact.id, records),
        "separate_act_text": SEPARATE_ACT_TEXT,
    }


def get_work_authorization(session_factory, proposal_id: str, actor_id: str,
                           actor_role: Optional[str]) -> Optional[dict]:
    """The accepted proposal's roadmap items, their phases, what may be authorized now, blockers,
    and every work authorization made from it (newest first). Reads only."""
    from peak.db.models import Engagement

    from .approvals import _proposal_artifact

    with session_factory() as session:
        artifact = _proposal_artifact(session, proposal_id)
        if artifact is None:
            return None
        engagement = session.get(Engagement, artifact.engagement_id)
        return _state(session_factory, session, artifact, engagement, actor_id, actor_role)


def authorize_work(session_factory, proposal_id: str, data: dict, actor_id: str,
                   actor_role: Optional[str]) -> Optional[dict]:
    """Authorize the phase for one roadmap item of the accepted proposal. Returns the state with
    ``recorded``.

    ``acceptance_id`` and ``package_hash`` name the acceptance in force and its package as shown;
    ``phase_id`` names the item's existing planned phase as shown (``None`` when it has none, and
    one is created); ``confirm`` must be ``True``.
    """
    from sqlalchemy import select
    from sqlalchemy.exc import IntegrityError

    from peak.db.models import (
        Artifact,
        Engagement,
        EngagementPhase,
        ProposalWorkAuthorization,
        RoadmapItem,
    )

    from . import approvals, engagement_phases, proposals

    unknown = set(data) - _FIELDS
    if unknown:
        _refuse("invalid_field", f"Not a work authorization field: {sorted(unknown)[0]}")
    if data.get("confirm") is not True:
        _refuse("confirmation_required", "Confirm that the client agreed to this work and that you "
                                         "are authorizing it.")
    for key in ("acceptance_id", "package_hash", "roadmap_item_id"):
        if not isinstance(data.get(key), str) or not data[key]:
            _refuse("invalid_field", "Name the acceptance, its package and the roadmap item you "
                                     "were shown.")
    if "phase_id" not in data:
        _refuse("invalid_field", "Name the item's current phase as shown (none if it has none).")
    basis = _text(data.get("authorization_basis"), "What the client agreed to", BASIS_LIMIT, True)
    reference = _text(data.get("authorization_reference"), "Reference", REFERENCE_LIMIT, False)
    item_id = data["roadmap_item_id"]

    with session_factory() as session:
        found = session.get(Artifact, proposal_id)
        if found is None or found.artifact_type != artifacts.ARTIFACT_TYPE_PROPOSAL:
            return None
        engagement_id = found.engagement_id
        session.rollback()
        # The engagement row lock first (Phase 230 form; ignored by SQLite): the acceptance, the
        # release, the roadmap item and its phase are all read under it.
        session.execute(select(Engagement.id).where(Engagement.id == engagement_id)
                        .with_for_update())
        artifact = approvals._proposal_artifact(session, proposal_id)
        engagement = artifacts._workspace_engagement(session, engagement_id)
        if actor_role != ASSIGNMENT_ROLE and actor_id != engagement.assigned_consultant_id:
            _refuse("lead_or_admin_required", "Only the engagement's Lead Consultant or an "
                                              "Administrator authorizes work.")

        # An exact replay of an authorization already made writes nothing.
        prior = session.scalar(select(ProposalWorkAuthorization)
                               .where(ProposalWorkAuthorization.roadmap_item_id == item_id))
        if (prior is not None and prior.artifact_id == artifact.id
                and prior.acceptance_id == data["acceptance_id"]
                and prior.package_hash == data["package_hash"]
                and prior.authorized_by_consultant_id == actor_id
                and prior.authorization_basis == basis
                and prior.authorization_reference == reference
                and (data["phase_id"] is None or data["phase_id"] == prior.phase_id)):
            session.rollback()
            return {**get_work_authorization(session_factory, proposal_id, actor_id, actor_role),
                    "recorded": False}

        # The acceptance in force, of the current release, exactly as named.
        records = pacc._records(session, artifact.id)
        named = next((r for r in records if r.id == data["acceptance_id"]), None)
        if named is None:
            _refuse("invalid_field", "That is not an acceptance record of this proposal.")
        active, loaded, blockers = _basis(session, artifact, engagement, records)
        in_force = pacc._active(records)
        if in_force is None:
            _refuse("acceptance_voided", blockers[0])
        if in_force.id != named.id:
            _refuse("acceptance_changed", "The client's acceptance was corrected since you opened "
                                          "it. Reload it and review what the client accepted.")
        if active is None:
            _refuse("acceptance_not_current_release", blockers[0])
        package, version, renditions, _, _, release, _ = loaded
        approvals._require_hash(package, version, renditions, data["package_hash"])

        # The roadmap item: in the accepted version, accepted on the roadmap, still suitable.
        if item_id not in _version_item_ids(session, version.id):
            _refuse("roadmap_item_not_in_proposal",
                    "That roadmap item is not part of the proposal the client accepted.")
        item = session.get(RoadmapItem, item_id)
        _, suitability, _ = proposals._source_state(
            session_factory, session, engagement_id, proposals._roadmap(session, engagement_id),
            [item_id])[item_id]
        if item is None or suitability != "suitable":
            _refuse("roadmap_item_not_eligible", proposals.SUITABILITY_TEXT.get(
                suitability, "That roadmap item is not available."))
        if item.status != "accepted":
            _refuse("roadmap_item_not_accepted",
                    "Accept this roadmap item on the roadmap first. Authorizing work never accepts "
                    "a roadmap item for you.")
        if prior is not None:
            _refuse("work_already_authorized", "Work for this roadmap item is already authorized "
                                               "from a proposal. It is not authorized again.")

        # The item's phase: reuse a planned one, never re-authorize, or create the planned phase.
        phase = session.scalar(select(EngagementPhase)
                               .where(EngagementPhase.roadmap_item_id == item.id))
        if data["phase_id"] != (phase.id if phase is not None else None):
            _refuse("phase_changed", "This roadmap item's phase has changed since you opened the "
                                     "proposal. Reload it and try again.")
        if phase is not None and phase.status != "planned":
            _refuse("phase_already_authorized",
                    f"This item's phase is already {phase.status}. It is not authorized again; "
                    "review that phase instead.")
        reused = phase is not None
        if phase is None:
            tmpl = (engagement_phases.method.BY_KEY.get(item.template_key)
                    if item.template_key else None)
            values = {"id": f"ephase_{secrets.token_hex(8)}", "client_id": engagement.client_id,
                      "engagement_id": engagement.id, "origin": "roadmap_item",
                      "roadmap_item_id": item.id, "title": item.title,
                      "scope_summary": tmpl["scope_summary"] if tmpl else item.expected_outcome,
                      "origin_note": "Created when this work was authorized from the client's "
                                     "recorded acceptance of the proposal.",
                      "status": "planned", "created_by_consultant_id": actor_id}
            engagement_phases._require_advisory(values, {"title", "scope_summary", "origin_note"})
            engagement_phases._require_allowed("engagement_phases", "create_engagement_phase",
                                               values)
            phase = EngagementPhase(**values, **WORKSPACE_ENGAGEMENT_CREATION_STAMP)
            session.add(phase)
            try:
                session.flush()
            except IntegrityError:  # the roadmap item's unique phase binding
                session.rollback()
                _refuse("phase_changed", "A phase for this roadmap item was created just now. "
                                         "Reload and try again.")

        # The existing phase authorization (the same update, columns and planned-only guard as
        # authorizing by hand).
        auth = {"status": "authorized", "authorization_basis": basis,
                "authorization_reference": reference, "authorized_by_consultant_id": actor_id,
                "authorized_at": _now()}
        if engagement_phases.record_authorization(session, phase.id, auth) != 1:
            session.rollback()
            _refuse("phase_already_authorized", "This item's phase was authorized just now. It is "
                                                "not authorized again.")

        values = {"id": f"pwork_{secrets.token_hex(8)}", "client_id": artifact.client_id,
                  "engagement_id": artifact.engagement_id, "artifact_id": artifact.id,
                  "acceptance_id": active.id, "artifact_version_id": version.id,
                  "release_package_id": package.id, "release_id": release.id,
                  "content_hash": package.content_hash, "package_hash": package.package_hash,
                  "roadmap_item_id": item.id, "phase_id": phase.id, "phase_reused": reused,
                  "authorization_basis": basis, "authorization_reference": reference,
                  "authorized_by_consultant_id": actor_id}
        if not is_allowed_workspace_write(TABLE, ACTION, values.keys()):
            _refuse("write_not_permitted", f"{TABLE}/{ACTION} may not write these fields.")
        session.add(ProposalWorkAuthorization(**values, **WORKSPACE_ENGAGEMENT_CREATION_STAMP))
        try:
            session.commit()
        except IntegrityError:  # the item or phase was authorized from a proposal just now
            session.rollback()
            _refuse("work_already_authorized", "Work for this roadmap item was authorized just "
                                               "now. It is not authorized again.")
    return {**get_work_authorization(session_factory, proposal_id, actor_id, actor_role),
            "recorded": True}
