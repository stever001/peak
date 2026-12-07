"""Read-only fetch of an engagement's consultant recommendation revisions (Phase 228).

Retrieves the stored ``consultant_recommendation_revisions`` rows of one engagement in the shape
:func:`peak.reports.internal_assessment.build_internal_assessment` consumes as ``authored``. It
follows the rules of :mod:`peak.db.discovery_assessment_reader`: one ``select()`` over an explicit
column list, no write of any kind, no session, engine, credential or environment read. The caller
owns the connection and has already passed the engagement's visibility check.

Nothing is decided here: which revision is current, and whether it still applies, are derived by the
assessment builder on every read. Output is plain dicts in a stable order.
"""

from __future__ import annotations

from typing import Dict, List

from sqlalchemy import select

from .models import ConsultantRecommendationRevision as R


def fetch_consultant_recommendation_revisions(connection, engagement_id: str
                                              ) -> List[Dict[str, object]]:
    """Every revision of this engagement, by subject then revision number. ``created_at`` orders
    nothing: which revision is current comes from ``revision_number``."""
    statement = select(
        R.id.label("revision_id"),
        R.engagement_id,
        R.subject_kind,
        R.subject_id,
        R.revision_number,
        R.action,
        R.recommendation_text,
        R.supporting_statement,
        R.support_provenance,
        R.author_consultant_id,
    ).where(R.engagement_id == engagement_id
            ).order_by(R.subject_kind, R.subject_id, R.revision_number)
    return [dict(row._mapping) for row in connection.execute(statement)]
