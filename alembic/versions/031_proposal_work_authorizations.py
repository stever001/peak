"""Phase 234: work authorized from a client's recorded acceptance of a proposal (schema only).

Creates one new table and nothing else: no existing table or column is altered.

- ``proposal_work_authorizations``: one row per phase a Lead Consultant or Administrator authorized
  on the strength of a recorded client acceptance. Insert-only. Each row binds the exact acceptance
  record, the proposal version, the release package and release (with both hashes), the roadmap
  item and the phase it authorized, what the client agreed to and who authorized it.
  ``phase_reused`` says whether an existing planned phase was authorized or a new one was created.
  A roadmap item and a phase are each authorized from a proposal at most once
  (``uq_proposal_work_authorizations_item``, ``uq_proposal_work_authorizations_phase``).

The phase itself is authorized by the existing ``record_phase_authorization`` update of
``engagement_phases``; nothing else changes. There are **no INSERTs, no seed data, and no data of any
kind**. See docs/PHASE234_ACCEPTED_PROPOSAL_WORK_AUTHORIZATION.md.

Production note: the runtime role needs SELECT and INSERT only (already granted schema-wide). The
table is append-only, so it needs **no UPDATE grant** and the Phase 50 gate fails on one.

Revision ID: 031_proposal_work_authorizations
Revises: 030_proposal_acceptances
Create Date: (static; no timestamp committed)
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision = "031_proposal_work_authorizations"
down_revision = "030_proposal_acceptances"
branch_labels = None
depends_on = None

#: Mirrors ``peak.db.base.GOVERNED_COLLATION``; kept as a literal so the migration never imports
#: application code. Applied only on dialects that can express a MySQL collation.
GOVERNED_COLLATION = "utf8mb4_bin"
_COLLATING_DIALECTS = {"mysql", "mariadb"}

_TABLE = "proposal_work_authorizations"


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
        sa.Column("acceptance_id", _governed(64), nullable=False),
        sa.Column("artifact_version_id", _governed(64), nullable=False),
        sa.Column("release_package_id", _governed(64), nullable=False),
        sa.Column("release_id", _governed(64), nullable=False),
        sa.Column("content_hash", _governed(64), nullable=False),
        sa.Column("package_hash", _governed(64), nullable=False),
        sa.Column("roadmap_item_id", _governed(64), nullable=False),
        sa.Column("phase_id", _governed(64), nullable=False),
        sa.Column("phase_reused", sa.Boolean(), nullable=False),
        # Ordinary free text, as on engagement_phases.
        sa.Column("authorization_basis", sa.Text(), nullable=False),
        sa.Column("authorization_reference", sa.String(255), nullable=True),
        sa.Column("authorized_by_consultant_id", _governed(64), nullable=False),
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
        sa.UniqueConstraint("roadmap_item_id", name="uq_proposal_work_authorizations_item"),
        sa.UniqueConstraint("phase_id", name="uq_proposal_work_authorizations_phase"),
        mysql_engine="InnoDB", mysql_charset="utf8mb4",
    )
    for column in ("owner_id", "authorization_scope", "review_status", "lifecycle_status",
                   "agent_run_id", "client_id", "engagement_id", "artifact_id", "acceptance_id"):
        op.create_index(f"ix_{_TABLE}_{column}", _TABLE, [column])


def downgrade() -> None:
    op.drop_table(_TABLE)
