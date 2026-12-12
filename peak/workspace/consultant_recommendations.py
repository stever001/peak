"""Consultant-authored recommendations (Phase 228): an eligible finding's recommendation in a
consultant's own words.

Eligible finding (Phase 117 evidence, or a Phase 226 Lead-reviewed observation)
→ the consultant writes the actionable improvement they recommend for it
→ the assessment shows it in place of the bounded Phase 118 wording while the finding's support holds
→ the existing Final Report, package and two-approval chain govern it like any other content.

**The fact recorded.** What a consultant recommends doing about one finding, in their words, or that
they withdraw it. Peak cannot derive that from the finding or its review. Each submission is a new
``consultant_recommendation_revisions`` row, numbered per subject (the evidence the finding cites or
the observation it quotes); the highest is current.

**Who.** Any signed-in consultant on an active consultant-workspace engagement, as for observations
(Phase 222) and as Contract C6 sets out: the engagement's stamped ownership and scope authorize
the work, assignment does not. The author and time are recorded. Writing a recommendation approves
nothing: the report's Lead and Final Approver approvals (Phase 213) are still required before any
client release, and no other approval exists or is needed.

**Bound to what the consultant saw.** A write must name the finding's current ``support_hash`` (its
subject, exact statement and review provenance) and the current revision it was shown. A changed
finding, a changed review, an ineligible finding, a finding of another engagement or a revision
someone else made meanwhile is refused. The row keeps the statement and provenance it was written
against, so a later change leaves it behind: it stops being used until someone writes again.
Repeating the current revision writes nothing.

**Advisory only (C21).** The text must not frame the work as an audit, compliance test,
certification or assurance, by the same deterministic check that guards roadmap and phase framing.
Nothing else judges or alters it, and no model is called.

**What it does not do.** No finding, observation, review, evidence, eligibility, task, phase,
readiness, package, approval or release changes. No eligibility is stored.
"""

from __future__ import annotations

import secrets
from typing import Optional

from peak.persistence.allowlist import WORKSPACE_ENGAGEMENT_CREATION_STAMP

from .advisory_boundary import BOUNDARY_MESSAGE, first_violation
from .discovery import _names, _require_allowed, _workspace_engagement
from .service import WorkspaceError, assessment_read_options

SUBJECT_KINDS = ("evidence", "observation")
ACTIONS = ("author", "withdraw")
TEXT_LIMIT = 4000
_FIELDS = {"subject_kind", "subject_id", "action", "recommendation_text", "support_hash",
           "current_revision_id"}


def _revisions(session, engagement_id: str, kind: str, subject_id: str) -> list:
    from sqlalchemy import select

    from peak.db.models import ConsultantRecommendationRevision as R

    return list(session.scalars(select(R).where(R.engagement_id == engagement_id,
                                                R.subject_kind == kind, R.subject_id == subject_id)
                                .order_by(R.revision_number)))


def _revision_dict(r, names: dict) -> dict:
    return {"revision_id": r.id, "revision_number": r.revision_number, "action": r.action,
            "recommendation_text": r.recommendation_text,
            "supporting_statement": r.supporting_statement,
            "author_consultant_id": r.author_consultant_id,
            "author": names.get(r.author_consultant_id),
            "created_at": r.created_at.isoformat() if r.created_at else None}


def _assessment(session, engagement_id: str, read_options: dict):
    """The engagement's internal assessment, by the same workflow the routes use. Reads only."""
    from peak.db.engagement_packet_reader import EngagementNotVisible
    from peak.workflows.consultant_assessment_workflow import build_consultant_internal_assessment

    try:
        return build_consultant_internal_assessment(session.connection(), engagement_id,
                                                    **read_options).assessment
    except (LookupError, EngagementNotVisible):
        return None


def _state(session, engagement_id: str, kind: str, subject_id: str, read_options: dict) -> dict:
    """One subject's revisions, newest first, and whether its current one is in use now."""
    assessment = _assessment(session, engagement_id, read_options)
    supports = assessment.recommendation_supports if assessment else []
    support = next((s for s in supports
                    if s.subject_kind == kind and s.subject_id == subject_id), None)
    rec = next((r for r in (assessment.recommendations if assessment else [])
                if support and r.recommendation_id == support.recommendation_id), None)
    rows = _revisions(session, engagement_id, kind, subject_id)
    names = _names(session, [r.author_consultant_id for r in rows])
    return {
        "engagement_id": engagement_id, "subject_kind": kind, "subject_id": subject_id,
        "recommendation_id": support.recommendation_id if support else None,
        "support_hash": support.support_hash if support else None,
        "current_revision_id": rows[-1].id if rows else None,
        "in_use": bool(rec and rows and rec.authored_revision_id == rows[-1].id),
        "history": [_revision_dict(r, names) for r in reversed(rows)],
    }


def record_recommendation(session_factory, engagement_id: str, data: dict,
                          consultant_id: str) -> Optional[dict]:
    """Record a consultant's recommendation for an eligible finding, or withdraw the current one."""
    from sqlalchemy import select
    from sqlalchemy.exc import IntegrityError

    from peak.db.models import ConsultantRecommendationRevision, Engagement

    unknown = set(data) - _FIELDS
    if unknown:
        raise WorkspaceError("invalid_field", f"Not a recommendation field: {sorted(unknown)[0]}")
    kind, subject_id, action = data.get("subject_kind"), data.get("subject_id"), data.get("action")
    if kind not in SUBJECT_KINDS or not isinstance(subject_id, str) or not subject_id:
        raise WorkspaceError("invalid_field", "Name the finding's evidence or observation.")
    if action not in ACTIONS:
        raise WorkspaceError("invalid_field", "The action must be author or withdraw.")
    text = data.get("recommendation_text")
    if action == "author":
        text = text.strip() if isinstance(text, str) else ""
        if not text:
            raise WorkspaceError("invalid_field", "Write the recommendation.")
        if len(text) > TEXT_LIMIT:
            raise WorkspaceError("invalid_field",
                                 f"The recommendation is longer than {TEXT_LIMIT} characters.")
        hit = first_violation({"recommendation_text": text})
        if hit:
            raise WorkspaceError("advisory_boundary", BOUNDARY_MESSAGE.format(concept=hit[1]))
    elif text not in (None, ""):
        raise WorkspaceError("invalid_field", "A withdrawal carries no text.")
    else:
        text = None
    if not isinstance(data.get("support_hash"), str) or "current_revision_id" not in data:
        raise WorkspaceError("invalid_field", "Name the finding and the current recommendation you "
                                              "were shown.")

    read_options = assessment_read_options(session_factory, engagement_id)
    with session_factory() as session:
        # Phase 232: the engagement row lock first (ignored by SQLite), as proposal writes and package
        # acts take it: a new revision can make a roadmap item's source no longer current.
        session.execute(select(Engagement.id).where(Engagement.id == engagement_id)
                        .with_for_update())
        engagement = _workspace_engagement(session, engagement_id)
        if engagement is None:
            return None
        assessment = _assessment(session, engagement_id, read_options)
        if assessment is None:
            return None
        support = next((s for s in assessment.recommendation_supports
                        if s.subject_kind == kind and s.subject_id == subject_id), None)
        if support is None:
            raise WorkspaceError("finding_not_eligible",
                                 "That finding is not currently eligible to support a recommendation "
                                 "in this engagement.")
        if data["support_hash"] != support.support_hash:
            raise WorkspaceError("finding_changed",
                                 "The finding or its review has changed since you opened it. Read it "
                                 "again.")
        rows = _revisions(session, engagement_id, kind, subject_id)
        current = rows[-1] if rows else None
        shown_before = rows[-2].id if len(rows) > 1 else None
        if (current is not None and current.action == action
                and current.recommendation_text == text
                and current.author_consultant_id == consultant_id
                and current.supporting_statement == support.statement
                and current.support_provenance == support.provenance
                and data["current_revision_id"] in (current.id, shown_before)):
            return _state(session, engagement_id, kind, subject_id, read_options)  # a repeat
        if data["current_revision_id"] != (current.id if current else None):
            raise WorkspaceError("recommendation_changed",
                                 "This finding's recommendation has changed since you opened it.")
        if action == "withdraw" and (current is None or current.action == "withdraw"):
            raise WorkspaceError("nothing_to_withdraw",
                                 "There is no consultant recommendation to withdraw for this finding.")
        values = {"id": f"crr_{secrets.token_hex(8)}", "client_id": engagement.client_id,
                  "engagement_id": engagement.id, "subject_kind": kind, "subject_id": subject_id,
                  "revision_number": len(rows) + 1, "action": action, "recommendation_text": text,
                  "supporting_statement": support.statement,
                  "support_provenance": support.provenance,
                  "author_consultant_id": consultant_id}
        _require_allowed("consultant_recommendation_revisions",
                         "create_consultant_recommendation_revision", values)
        session.add(ConsultantRecommendationRevision(**values, **WORKSPACE_ENGAGEMENT_CREATION_STAMP))
        try:
            session.commit()
        except IntegrityError:  # another revision took this number first
            raise WorkspaceError("recommendation_changed",
                                 "This finding's recommendation has changed since you opened it.") from None
        return _state(session, engagement_id, kind, subject_id, read_options)


def engagement_recommendation_history(session_factory, engagement_id: str) -> dict:
    """Every subject's revisions, newest first, keyed ``"<kind>:<subject id>"``. Reads only."""
    from sqlalchemy import select

    from peak.db.models import ConsultantRecommendationRevision as R

    with session_factory() as session:
        rows = list(session.scalars(select(R).where(R.engagement_id == engagement_id)
                                    .order_by(R.subject_kind, R.subject_id,
                                              R.revision_number.desc())))
        names = _names(session, [r.author_consultant_id for r in rows])
        out: dict = {}
        for r in rows:
            out.setdefault(f"{r.subject_kind}:{r.subject_id}", []).append(_revision_dict(r, names))
        return out


# --------------------------------------------------------------------------- Phase 229 sources
#
# A roadmap item may be proposed from one consultant recommendation revision (Phase 229). The item
# keeps that revision's id for good; whether the revision is still the recommendation the
# assessment uses is decided here, on every read, by the same assessment the routes build. Nothing
# about it is stored.

SOURCE_STATUS_TEXT = {
    "current": "The recommendation in current use for its finding.",
    "superseded": "A later revision of this recommendation replaced it.",
    "withdrawn": "The recommendation was withdrawn; its finding uses the fixed bounded wording.",
    "not_eligible": "Its finding is no longer eligible to support a recommendation.",
    "finding_changed": "Its finding or the finding's review has changed since it was written.",
    "unavailable": "The engagement's assessment cannot be read now.",
}


def recommendation_sources(session, engagement_id: str, revision_ids, read_options: dict) -> dict:
    """Each named revision of this engagement, with whether it is the recommendation in current use.

    Keyed by revision id. A revision of another engagement, or none, is left out. ``current`` is
    true only when the assessment selects exactly this revision for its finding, so a later
    revision, a withdrawal, an ineligible finding and a changed statement or review all make it
    false, each with its fixed ``status``. ``subject_current_revision_id`` names the revision now in
    use for the same finding, if there is one. Reads only.
    """
    from sqlalchemy import select

    from peak.db.models import ConsultantRecommendationRevision as R
    from peak.reports.internal_assessment import AUTHORED_UNAVAILABLE_NOT_ELIGIBLE

    ids = sorted({i for i in revision_ids if i})
    if not ids:
        return {}
    rows = list(session.scalars(select(R).where(R.id.in_(ids), R.engagement_id == engagement_id)))
    if not rows:
        return {}
    assessment = _assessment(session, engagement_id, read_options)
    selected = ({r.authored_revision_id: r.finding_id for r in assessment.recommendations
                 if r.authored_revision_id} if assessment else {})
    unavailable = ({u.revision_id: u.reason for u in assessment.unavailable_authored_recommendations}
                   if assessment else {})
    names = _names(session, [r.author_consultant_id for r in rows])
    out = {}
    for r in rows:
        latest = _revisions(session, engagement_id, r.subject_kind, r.subject_id)[-1]
        if r.id in selected:
            status = "current"
        elif latest.id != r.id:
            status = "withdrawn" if latest.action == "withdraw" else "superseded"
        elif r.action == "withdraw":
            status = "withdrawn"
        elif assessment is None:
            status = "unavailable"
        elif r.id in unavailable and unavailable[r.id] != AUTHORED_UNAVAILABLE_NOT_ELIGIBLE:
            status = "finding_changed"
        else:
            status = "not_eligible"
        out[r.id] = {
            **_revision_dict(r, names), "subject_kind": r.subject_kind, "subject_id": r.subject_id,
            "current": status == "current", "status": status,
            "status_text": SOURCE_STATUS_TEXT[status],
            "finding_id": selected.get(r.id),
            "subject_current_revision_id": latest.id if latest.id in selected else None,
        }
    return out


def require_current_source(session, engagement_id: str, revision_id, read_options: dict) -> dict:
    """The named revision, refused unless it is this engagement's recommendation in current use."""
    if not isinstance(revision_id, str) or not revision_id:
        raise WorkspaceError("invalid_field", "Name the consultant recommendation this work is for.")
    source = recommendation_sources(session, engagement_id, [revision_id], read_options).get(
        revision_id)
    if source is None:
        raise WorkspaceError("recommendation_not_found",
                             "That is not a consultant-authored recommendation of this engagement. "
                             "Only a consultant's own recommendation can be the source of proposed "
                             "work; the fixed bounded wording cannot.")
    if not source["current"]:
        raise WorkspaceError("recommendation_not_current",
                             "That recommendation is no longer the one in current use: "
                             + source["status_text"] + " Open the assessment again.")
    return source
