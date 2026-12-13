"""Phase 233: a client's acceptance of a released proposal, as recorded by a consultant (schema only).

Creates one new table and nothing else: no existing table or column is altered.

- ``proposal_acceptances``: one row per deliberate record about a proposal's client acceptance.
  Insert-only. Each row binds the exact released package it concerns (package, release, version,
  content hash and package hash). ``action`` is ``accept`` (the client accepted this released
  proposal), ``correct`` (the details of the current acceptance were recorded wrongly; the reason is
  stated) or ``void`` (the current acceptance was recorded in error; the reason is stated). Records
  of one proposal are numbered 1, 2, 3 (``uq_proposal_acceptances_number``); the highest is current
  and earlier ones stay as history. ``verification_status`` is always ``consultant_recorded``: the
  consultant states what the client did; no signature is verified.

There are **no INSERTs, no seed data, and no data of any kind**. See
docs/PHASE233_CLIENT_PROPOSAL_ACCEPTANCE.md.

Production note: the runtime role needs SELECT and INSERT only (already granted schema-wide). The
table is append-only, so it needs **no UPDATE grant** and the Phase 50 gate fails on one.

Revision ID: 030_proposal_acceptances
Revises: 029_proposal_drafts
Create Date: (static; no timestamp committed)
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision = "030_proposal_acceptances"
down_revision = "029_proposal_drafts"
branch_labels = None
depends_on = None

#: Mirrors ``peak.db.base.GOVERNED_COLLATION``; kept as a literal so the migration never imports
#: application code. Applied only on dialects that can express a MySQL collation.
GOVERNED_COLLATION = "utf8mb4_bin"
_COLLATING_DIALECTS = {"mysql", "mariadb"}

_TABLE = "proposal_acceptances"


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
        sa.Column("record_number", sa.Integer(), nullable=False),
        sa.Column("action", sa.String(16), nullable=False),
        sa.Column("supersedes_acceptance_id", _governed(64), nullable=True),
        sa.Column("artifact_version_id", _governed(64), nullable=False),
        sa.Column("release_package_id", _governed(64), nullable=False),
        sa.Column("release_id", _governed(64), nullable=False),
        sa.Column("content_hash", _governed(64), nullable=False),
        sa.Column("package_hash", _governed(64), nullable=False),
        # Ordinary free text (no binary collation), as the model declares it.
        sa.Column("accepted_by_name", sa.String(200), nullable=True),
        sa.Column("accepted_by_capacity", sa.String(200), nullable=True),
        sa.Column("accepted_on", sa.Date(), nullable=True),
        sa.Column("acceptance_method", sa.String(32), nullable=True),
        sa.Column("supporting_reference", sa.Text(), nullable=True),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("verification_status", sa.String(32), nullable=False),
        sa.Column("recorded_by_consultant_id", _governed(64), nullable=False),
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
        sa.CheckConstraint("record_number >= 1", name="ck_proposal_acceptances_number"),
        sa.CheckConstraint("action IN ('accept', 'correct', 'void')",
                           name="ck_proposal_acceptances_action"),
        sa.CheckConstraint(
            "(action = 'void' AND accepted_by_name IS NULL AND accepted_by_capacity IS NULL "
            "AND accepted_on IS NULL AND acceptance_method IS NULL "
            "AND supporting_reference IS NULL) OR "
            "(action <> 'void' AND accepted_by_name IS NOT NULL "
            "AND accepted_by_capacity IS NOT NULL AND accepted_on IS NOT NULL "
            "AND acceptance_method IS NOT NULL AND supporting_reference IS NOT NULL)",
            name="ck_proposal_acceptances_details"),
        sa.CheckConstraint("(action = 'accept' AND reason IS NULL) OR "
                           "(action <> 'accept' AND reason IS NOT NULL)",
                           name="ck_proposal_acceptances_reason"),
        sa.CheckConstraint("acceptance_method IS NULL OR acceptance_method IN "
                           "('signed_agreement', 'email_confirmation', 'written_confirmation')",
                           name="ck_proposal_acceptances_method"),
        sa.CheckConstraint("verification_status = 'consultant_recorded'",
                           name="ck_proposal_acceptances_verification"),
        sa.UniqueConstraint("artifact_id", "record_number", name="uq_proposal_acceptances_number"),
        mysql_engine="InnoDB", mysql_charset="utf8mb4",
    )
    for column in ("owner_id", "authorization_scope", "review_status", "lifecycle_status",
                   "agent_run_id", "client_id", "engagement_id", "artifact_id",
                   "release_package_id"):
        op.create_index(f"ix_{_TABLE}_{column}", _TABLE, [column])


def downgrade() -> None:
    op.drop_table(_TABLE)
