"""Phase 233: recording a client's acceptance of a released commercial proposal.

A consultant records that the client accepted a proposal **as released**: the exact Phase 232 release
package (its release, version, content hash and package hash), who accepted it for the client and in
what capacity, on what date, how (signed agreement, e-mail confirmation or other written
confirmation), and the supporting reference. Peak stores the consultant's statement
(``verification_status = consultant_recorded``); it verifies no signature and holds no client
document.

Records are append-only (``proposal_acceptances``), numbered per proposal; the highest is current:

- ``accept``: the client accepted the proposal's current release (the latest package, released,
  of the latest version). Refused while an acceptance of that same package is current.
- ``correct``: the current acceptance's details were recorded wrongly. A new record restates them,
  with the reason, for the same package. Nothing is overwritten.
- ``void``: the current acceptance was recorded in error. The reason is recorded.

An acceptance is never moved to another package: a revised proposal needs its own release and its
own acceptance. Every write names the current record the consultant was shown, so a stale or
conflicting request is refused and an exact replay writes nothing. Each write takes the engagement
row lock first, like package acts and proposal writes.

**Recording acceptance authorizes no work.** It creates no phase or task, changes no roadmap item,
engagement, artifact, package, approval or release, and sends, signs, bills or collects nothing.
"""

from __future__ import annotations

import secrets
from datetime import date, datetime, timedelta, timezone
from typing import Optional

from peak.persistence.allowlist import WORKSPACE_ENGAGEMENT_CREATION_STAMP, is_allowed_workspace_write

from . import artifacts
from .service import WorkspaceError

TABLE = "proposal_acceptances"
ACTION = "create_proposal_acceptance"
ACCEPT, CORRECT, VOID = "accept", "correct", "void"
ACTIONS = (ACCEPT, CORRECT, VOID)
METHODS = {
    "signed_agreement": "Signed agreement",
    "email_confirmation": "E-mail confirmation",
    "written_confirmation": "Other written confirmation",
}
CONSULTANT_RECORDED = "consultant_recorded"
VERIFICATION_TEXT = ("Recorded by a consultant from the client's confirmation. Peak has not "
                     "independently verified a signature.")
NO_WORK_AUTHORIZED_TEXT = ("Recording the client's acceptance does not authorize any work. No phase, "
                           "task or roadmap decision is created or changed.")
NAME_LIMIT = 200
TEXT_LIMIT = 2000
_DETAILS = ("accepted_by_name", "accepted_by_capacity", "accepted_on", "acceptance_method",
            "supporting_reference")
_FIELDS = {"action", "release_package_id", "package_hash", "current_acceptance_id", "reason",
           *_DETAILS}


def _refuse(code: str, message: str):
    raise WorkspaceError(code, message)


def _text(value, label: str, limit: int, one_line: bool = False) -> str:
    if not isinstance(value, str) or not value.strip():
        _refuse("invalid_field", f"{label} is required.")
    value = " ".join(value.split()) if one_line else value.strip()
    if len(value) > limit:
        _refuse("invalid_field", f"{label} must be at most {limit} characters.")
    return value


def _date(value) -> date:
    try:
        return date.fromisoformat(value) if isinstance(value, str) and len(value) == 10 else None
    except ValueError:
        return None


def _details(data: dict, released_at: datetime) -> dict:
    """The acceptance details, validated. The date may not be after today or before the release
    (one day's grace either way for time zones)."""
    on = _date(data.get("accepted_on"))
    if on is None:
        _refuse("invalid_field", "Give the acceptance date as YYYY-MM-DD.")
    today = datetime.now(timezone.utc).date()
    if on > today + timedelta(days=1):
        _refuse("invalid_field", "The acceptance date cannot be in the future.")
    if released_at is not None and on < released_at.date() - timedelta(days=1):
        _refuse("invalid_field", "The acceptance date cannot be before the proposal was released.")
    method = data.get("acceptance_method")
    if method not in METHODS:
        _refuse("invalid_field", "Choose how the client accepted: a signed agreement, an e-mail "
                                 "confirmation or other written confirmation.")
    return {
        "accepted_by_name": _text(data.get("accepted_by_name"), "The client representative's name",
                                  NAME_LIMIT, one_line=True),
        "accepted_by_capacity": _text(data.get("accepted_by_capacity"),
                                      "The representative's position or capacity", NAME_LIMIT,
                                      one_line=True),
        "accepted_on": on,
        "acceptance_method": method,
        "supporting_reference": _text(data.get("supporting_reference"), "The supporting reference",
                                      TEXT_LIMIT),
    }


def _records(session, artifact_id: str) -> list:
    from sqlalchemy import select

    from peak.db.models import ProposalAcceptance

    return list(session.scalars(select(ProposalAcceptance)
                                .where(ProposalAcceptance.artifact_id == artifact_id)
                                .order_by(ProposalAcceptance.record_number)))


def _active(records: list):
    """The current record, if it is an acceptance in force (accept or correct), else ``None``."""
    current = records[-1] if records else None
    return current if current is not None and current.action != VOID else None


def _current_release(session, artifact_id: str):
    """``(loaded package, blockers)`` for the proposal's current release: its latest package, which
    must be released and of the latest version. ``loaded`` is the Phase 213 tuple, or ``None``."""
    from . import approvals

    packages = approvals._packages(session, artifact_id)
    if not packages:
        return None, ["The proposal has no release package yet."]
    loaded = approvals._load(session, packages[0].id)
    package, version, _, _, _, release, _ = loaded
    latest = approvals._latest_version(session, artifact_id)
    if release is None:
        return loaded, ["The proposal's latest package has not been released. Only a released "
                        "proposal can be accepted."]
    if latest is None or latest.id != version.id:
        return loaded, ["A newer version of the proposal exists. Release it before recording "
                        "acceptance."]
    return loaded, []


def _record_dict(session, r, packages: dict, current_release_package_id) -> dict:
    from . import approvals

    names = approvals._names(session, [r.recorded_by_consultant_id])
    p = packages.get(r.release_package_id) or {}
    return {
        "id": r.id, "record_number": r.record_number, "action": r.action,
        "supersedes_acceptance_id": r.supersedes_acceptance_id,
        "release_package_id": r.release_package_id, "release_id": r.release_id,
        "artifact_version_id": r.artifact_version_id,
        "package_number": p.get("package_number"), "version_number": p.get("version_number"),
        "content_hash": r.content_hash, "package_hash": r.package_hash,
        "accepted_by_name": r.accepted_by_name, "accepted_by_capacity": r.accepted_by_capacity,
        "accepted_on": r.accepted_on.isoformat() if r.accepted_on else None,
        "acceptance_method": r.acceptance_method,
        "acceptance_method_label": METHODS.get(r.acceptance_method),
        "supporting_reference": r.supporting_reference, "reason": r.reason,
        "verification_status": r.verification_status,
        "recorded_by": {"id": r.recorded_by_consultant_id,
                        "name": names.get(r.recorded_by_consultant_id)},
        "recorded_at": approvals._when(r.created_at),
        "for_current_release": r.release_package_id == current_release_package_id,
    }


def _authorized(engagement, loaded) -> set:
    """Who may record acceptance of this release: the engagement's Lead Consultant and the two
    consultants who approved the released package."""
    from . import approvals

    _, _, _, decisions, _, _, _ = loaded
    return {i for i in (engagement.assigned_consultant_id,
                        getattr(decisions.get(approvals.LEAD), "approver_consultant_id", None),
                        getattr(decisions.get(approvals.FINAL), "approver_consultant_id", None)) if i}


def _state(session, artifact, engagement) -> dict:
    from peak.db.models import ArtifactReleasePackage, ArtifactVersion

    records = _records(session, artifact.id)
    loaded, blockers = _current_release(session, artifact.id)
    current_release = None
    if loaded is not None and not blockers:
        package, version, _, _, _, release, _ = loaded
        current_release = {"release_package_id": package.id, "package_number": package.package_number,
                           "version_number": version.version_number, "release_id": release.id,
                           "package_hash": package.package_hash,
                           "released_at": release.created_at.isoformat()
                           if release.created_at else None}
    packages = {}
    for pid in {r.release_package_id for r in records}:
        p = session.get(ArtifactReleasePackage, pid)
        v = session.get(ArtifactVersion, p.artifact_version_id) if p else None
        packages[pid] = {"package_number": p.package_number if p else None,
                         "version_number": v.version_number if v else None}
    cur_id = current_release["release_package_id"] if current_release else None
    history = [_record_dict(session, r, packages, cur_id) for r in reversed(records)]
    active = _active(records)
    active_dict = next((h for h in history if active is not None and h["id"] == active.id), None)
    if current_release and active is not None and active.release_package_id == cur_id:
        blockers = ["The client's acceptance of this release is already recorded. Correct or void "
                    "that record if it is wrong."]
    return {
        "proposal_id": artifact.id, "engagement_id": artifact.engagement_id,
        "current_release": current_release,
        "current_acceptance_id": records[-1].id if records else None,
        "acceptance": active_dict,
        "history": history,
        "can_record": current_release is not None and not blockers
        and engagement.deleted_at is None,
        "record_blockers": blockers,
        # Who may record against the current release (the UI offers the form only to them).
        "authorized_consultant_ids": sorted(_authorized(engagement, loaded))
        if current_release else [],
        "status": {
            "released": current_release is not None,
            "client_acceptance_recorded": active_dict is not None,
            "acceptance_applies_to_current_release": bool(active_dict
                                                          and active_dict["for_current_release"]),
            # Phase 234: derived from persisted work authorizations, never from the acceptance.
            **_work_summary(session, artifact.id, records),
        },
        "verification_text": VERIFICATION_TEXT,
        "no_work_authorized_text": NO_WORK_AUTHORIZED_TEXT,
        "methods": METHODS,
    }


def _work_summary(session, artifact_id: str, records: list) -> dict:
    from .proposal_work import summary

    return summary(session, artifact_id, records)


def get_acceptance(session_factory, proposal_id: str) -> Optional[dict]:
    """The proposal's acceptance state and full record history, newest first. Reads only."""
    from peak.db.models import Engagement

    from .approvals import _proposal_artifact

    with session_factory() as session:
        artifact = _proposal_artifact(session, proposal_id)
        if artifact is None:
            return None
        engagement = session.get(Engagement, artifact.engagement_id)
        return _state(session, artifact, engagement)


def _same_details(r, details: dict) -> bool:
    return all(getattr(r, k) == details[k] for k in _DETAILS)


def record_acceptance(session_factory, proposal_id: str, data: dict,
                      consultant_id: str) -> Optional[dict]:
    """Append one acceptance record (accept, correct or void). Returns the state with ``recorded``.

    ``current_acceptance_id`` must name the current record the consultant was shown (``None`` when
    there is none). ``package_hash`` must be the package's own hash: for ``accept`` the proposal's
    current release; for ``correct`` and ``void`` the package of the acceptance in force.
    """
    from sqlalchemy import select
    from sqlalchemy.exc import IntegrityError

    from peak.db.models import Artifact, Engagement, ProposalAcceptance

    from . import approvals

    unknown = set(data) - _FIELDS
    if unknown:
        _refuse("invalid_field", f"Not an acceptance field: {sorted(unknown)[0]}")
    action = data.get("action")
    if action not in ACTIONS:
        _refuse("invalid_field", "The action must be accept, correct or void.")
    if "current_acceptance_id" not in data or not isinstance(data.get("package_hash"), str):
        _refuse("invalid_field", "Name the released package and the current acceptance record you "
                                 "were shown.")
    reason = None
    if action == ACCEPT:
        if data.get("reason") not in (None, ""):
            _refuse("invalid_field", "An acceptance carries no reason; it is the client's decision.")
    else:
        reason = _text(data.get("reason"), "The reason", TEXT_LIMIT)
    if action == VOID and any(data.get(k) not in (None, "") for k in _DETAILS):
        _refuse("invalid_field", "A void record carries no acceptance details.")

    with session_factory() as session:
        found = session.get(Artifact, proposal_id)
        if found is None or found.artifact_type != artifacts.ARTIFACT_TYPE_PROPOSAL:
            return None
        engagement_id = found.engagement_id
        session.rollback()
        # The engagement row lock first (Phase 230 form; ignored by SQLite), as package acts and
        # proposal writes take it: the release state and the current record are read under it.
        session.execute(select(Engagement.id).where(Engagement.id == engagement_id)
                        .with_for_update())
        artifact = approvals._proposal_artifact(session, proposal_id)
        engagement = artifacts._workspace_engagement(session, engagement_id)
        records = _records(session, artifact.id)
        current, active = (records[-1] if records else None), _active(records)

        # The package this record binds, and its Phase 213 state.
        if action == ACCEPT:
            loaded, blockers = _current_release(session, artifact.id)
            if loaded is None or data.get("release_package_id") != loaded[0].id:
                pkg = approvals._load(session, data.get("release_package_id") or "") \
                    if data.get("release_package_id") else None
                if pkg is None or pkg[0].artifact_id != artifact.id:
                    _refuse("invalid_field", "That is not a release package of this proposal.")
                if pkg[5] is None:
                    _refuse("proposal_not_released",
                            "Only a released proposal can be accepted. This package has not been "
                            "released.")
                _refuse("proposal_superseded",
                        "A newer package of this proposal exists. Record acceptance of the current "
                        "release, if the client accepted that.")
            if blockers:
                code = ("proposal_not_released" if loaded[5] is None
                        else "proposal_superseded")
                _refuse(code, blockers[0])
        else:
            if active is None:
                # A replay of the same void is recognized below; otherwise nothing is in force.
                loaded = (approvals._load(session, current.release_package_id)
                          if current is not None else None)
                if not (current is not None and current.action == VOID
                        and data["current_acceptance_id"] == current.supersedes_acceptance_id):
                    _refuse("no_acceptance_recorded", "No client acceptance is recorded to "
                                                      "correct or void.")
            else:
                loaded = approvals._load(session, active.release_package_id)
                if data.get("release_package_id") not in (None, "", active.release_package_id):
                    _refuse("invalid_field", "A correction or void concerns the package of the "
                                             "acceptance in force; an acceptance is never moved to "
                                             "another package.")
        package, version, renditions, _, _, release, _ = loaded
        approvals._require_hash(package, version, renditions, data.get("package_hash"))
        if consultant_id not in _authorized(engagement, loaded):
            _refuse("not_authorized",
                    "Only the engagement's Lead Consultant or a consultant who approved this "
                    "release can record the client's acceptance.")
        details = (_details(data, release.created_at) if action != VOID
                   else {k: None for k in _DETAILS})

        # An exact replay of the record that is now current writes nothing.
        if (current is not None and current.action == action
                and current.release_package_id == package.id
                and current.recorded_by_consultant_id == consultant_id
                and current.reason == reason and _same_details(current, details)
                and data["current_acceptance_id"] == current.supersedes_acceptance_id):
            session.rollback()
            return {**get_acceptance(session_factory, proposal_id), "recorded": False}
        if data["current_acceptance_id"] != (current.id if current else None):
            _refuse("acceptance_changed", "The proposal's acceptance record has changed since you "
                                          "opened it. Reload it and try again.")
        if action == ACCEPT and active is not None and active.release_package_id == package.id:
            _refuse("acceptance_already_recorded",
                    "The client's acceptance of this release is already recorded. Correct or void "
                    "that record instead.")
        if action == CORRECT and _same_details(active, details):
            _refuse("nothing_to_correct", "These details are the same as the recorded acceptance.")

        values = {"id": f"pacc_{secrets.token_hex(8)}", "client_id": artifact.client_id,
                  "engagement_id": artifact.engagement_id, "artifact_id": artifact.id,
                  "record_number": len(records) + 1, "action": action,
                  "supersedes_acceptance_id": current.id if current else None,
                  "artifact_version_id": version.id, "release_package_id": package.id,
                  "release_id": release.id, "content_hash": package.content_hash,
                  "package_hash": package.package_hash, **details, "reason": reason,
                  "verification_status": CONSULTANT_RECORDED,
                  "recorded_by_consultant_id": consultant_id}
        if not is_allowed_workspace_write(TABLE, ACTION, values.keys()):
            _refuse("write_not_permitted", f"{TABLE}/{ACTION} may not write these fields.")
        session.add(ProposalAcceptance(**values, **WORKSPACE_ENGAGEMENT_CREATION_STAMP))
        try:
            session.commit()
        except IntegrityError:  # another record took this number first
            session.rollback()
            _refuse("acceptance_changed", "The proposal's acceptance record changed just now. "
                                          "Reload it and try again.")
    return {**get_acceptance(session_factory, proposal_id), "recorded": True}
