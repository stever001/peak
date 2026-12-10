"""Phase 230: a draft proposal's saved working state (schema only, no data).

Creates one new table and nothing else: no existing table or column is altered.

- ``proposal_drafts``: one row per deliberate save of a draft proposal's working state. Insert-only.
  The proposal itself is an existing ``artifacts`` row (``artifact_type = 'proposal'``); its fixed,
  immutable versions are existing ``artifact_versions`` rows. This table holds only what neither of
  those can: the mutable working proposal between fixed versions (ARTIFACT_LIFECYCLE.md AL4-AL6).
  Saves of one proposal are numbered 1, 2, 3 (``uq_proposal_drafts_number``); the highest is the
  current working draft and earlier ones stay as history. ``draft_content`` holds the consultant's
  framing and the ordered roadmap item ids they selected. Nothing about whether a selected item is
  still suitable is stored: it is derived on every read.

There are **no INSERTs, no seed data, and no data of any kind**. See
docs/PHASE230_DRAFT_COMMERCIAL_PROPOSAL_FOUNDATION.md.

Production note: the runtime role needs SELECT and INSERT only (already granted schema-wide). The
table is append-only, so it needs **no UPDATE grant** and the Phase 50 gate fails on one.

Revision ID: 029_proposal_drafts
Revises: 028_roadmap_item_recommendation_source
Create Date: (static; no timestamp committed)
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision = "029_proposal_drafts"
down_revision = "028_roadmap_item_recommendation_source"
branch_labels = None
depends_on = None

#: Mirrors ``peak.db.base.GOVERNED_COLLATION``; kept as a literal so the migration never imports
#: application code. Applied only on dialects that can express a MySQL collation.
GOVERNED_COLLATION = "utf8mb4_bin"
_COLLATING_DIALECTS = {"mysql", "mariadb"}

_TABLE = "proposal_drafts"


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
        sa.Column("artifact_id", _governed(64), nullable=False),
        sa.Column("draft_number", sa.Integer(), nullable=False),
        sa.Column("draft_content", sa.JSON(), nullable=False),
        sa.Column("saved_by_consultant_id", _governed(64), nullable=False),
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
        sa.CheckConstraint("draft_number >= 1", name="ck_proposal_drafts_number"),
        sa.UniqueConstraint("artifact_id", "draft_number", name="uq_proposal_drafts_number"),
        mysql_engine="InnoDB", mysql_charset="utf8mb4",
    )
    for column in ("owner_id", "authorization_scope", "review_status", "lifecycle_status",
                   "agent_run_id", "client_id", "engagement_id", "artifact_id"):
        op.create_index(f"ix_{_TABLE}_{column}", _TABLE, [column])


def downgrade() -> None:
    op.drop_table(_TABLE)
