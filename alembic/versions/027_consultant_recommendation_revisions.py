"""Phase 228: consultant-authored recommendations (schema only, no data).

Creates one new table and nothing else: no existing table or column is altered.

- ``consultant_recommendation_revisions``: a consultant's actionable recommendation for one
  currently eligible finding of an engagement, in their own words, or the withdrawal of one.
  Insert-only. The finding is named by its stable subject: the evidence it cites
  (``subject_kind = 'evidence'``) or the consultant observation it quotes (``'observation'``).
  Revisions of one subject are numbered 1, 2, 3 per engagement
  (``uq_consultant_recommendation_revisions_number``); the highest is current and the earlier ones
  stay as history. Each revision keeps the statement and the review provenance it was written
  against, so a later change to the finding leaves it behind rather than letting it carry over.
  No eligibility is stored: it is derived on every read.

There are **no INSERTs, no seed data, and no data of any kind**. See
docs/PHASE228_CONSULTANT_AUTHORED_RECOMMENDATIONS.md.

Production note: the runtime role needs SELECT and INSERT only (already granted schema-wide). The
table is append-only, so it needs **no UPDATE grant** and the Phase 50 gate fails on one.

Revision ID: 027_consultant_recommendation_revisions
Revises: 026_observation_lead_reviews
Create Date: (static; no timestamp committed)
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision = "027_consultant_recommendation_revisions"
down_revision = "026_observation_lead_reviews"
branch_labels = None
depends_on = None

#: Mirrors ``peak.db.base.GOVERNED_COLLATION``; kept as a literal so the migration never imports
#: application code. Applied only on dialects that can express a MySQL collation.
GOVERNED_COLLATION = "utf8mb4_bin"
_COLLATING_DIALECTS = {"mysql", "mariadb"}

_TABLE = "consultant_recommendation_revisions"


def _governed(length: int):
    """A governed string on MySQL, plain VARCHAR elsewhere."""
    if op.get_bind().dialect.name in _COLLATING_DIALECTS:
        return sa.String(length, collation=GOVERNED_COLLATION)
    return sa.String(length)


def upgrade() -> None:
    op.create_table(
        _TABLE,
        sa.Column("id", _governed(64), primary_key=True),
        sa.Column("client_id", _governed(64), nullable=False),
        sa.Column("engagement_id", _governed(64), nullable=False),
        sa.Column("subject_kind", sa.String(16), nullable=False),
        sa.Column("subject_id", _governed(64), nullable=False),
        sa.Column("revision_number", sa.Integer(), nullable=False),
        sa.Column("action", sa.String(16), nullable=False),
        sa.Column("recommendation_text", sa.Text(), nullable=True),
        sa.Column("supporting_statement", sa.Text(), nullable=False),
        sa.Column("support_provenance", sa.JSON(), nullable=False),
        sa.Column("author_consultant_id", _governed(64), nullable=False),
        # GovernanceMixin and AuditMixin columns, as every governed table carries them.
        sa.Column("owner_id", _governed(128), nullable=True),
        sa.Column("authorization_scope", _governed(48), nullable=True),
        sa.Column("review_status", sa.String(32), nullable=False, server_default="draft"),
        sa.Column("lifecycle_status", sa.String(32), nullable=False, server_default="draft"),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.Column("created_by", _governed(128), nullable=True),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_by", _governed(128), nullable=True),
        sa.Column("agent_run_id", _governed(64), nullable=True),
        sa.Column("details_json", sa.JSON(), nullable=True),
        sa.CheckConstraint("subject_kind IN ('evidence', 'observation')",
                           name="ck_consultant_recommendation_revisions_kind"),
        sa.CheckConstraint("(action = 'author' AND recommendation_text IS NOT NULL) OR "
                           "(action = 'withdraw' AND recommendation_text IS NULL)",
                           name="ck_consultant_recommendation_revisions_action"),
        sa.CheckConstraint("revision_number >= 1",
                           name="ck_consultant_recommendation_revisions_number"),
        sa.UniqueConstraint("engagement_id", "subject_kind", "subject_id", "revision_number",
                            name="uq_consultant_recommendation_revisions_number"),
        mysql_engine="InnoDB", mysql_charset="utf8mb4",
    )
    for column in ("owner_id", "authorization_scope", "review_status", "lifecycle_status",
                   "agent_run_id", "client_id", "engagement_id", "subject_id"):
        op.create_index(f"ix_{_TABLE}_{column}", _TABLE, [column])


def downgrade() -> None:
    op.drop_table(_TABLE)
