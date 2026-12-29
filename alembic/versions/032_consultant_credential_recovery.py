"""Phase 236: consultant password management, recovery, activation and sessions (schema only).

Creates six new tables and nothing else: no existing table or column is altered, and
``consultants`` is untouched (its ``password_hash`` stays the credential of every account that has
not changed its password since).

- ``consultant_account_status_changes``: account lifecycle (pending_activation, active, suspended,
  disabled). A consultant with no row is active, as every account created before this phase is.
- ``consultant_credentials``: each password established after this phase (Argon2id hash). The
  latest row is current; with none, ``consultants.password_hash`` is.
- ``consultant_recovery_requests``: each issued password-reset or activation token, stored only as a
  purpose-bound SHA-256 digest, with its expiry.
- ``consultant_recovery_outcomes``: the one terminal outcome of a request (completed, expired,
  revoked, failed). ``recovery_request_id`` is unique: single use is a database guarantee.
- ``consultant_session_revocations``: each revocation of a consultant's sessions. The latest
  sequence is the session generation a valid session token must carry.
- ``consultant_account_events``: the security audit trail. No token, password, hash, recovery URL
  or submitted email is ever stored.

Every table is insert-only. Per-consultant ``sequence_number`` columns are unique, so concurrent
writers cannot both become current. There are **no INSERTs, no seed data, and no data of any
kind**. See docs/PHASE236_CONSULTANT_PASSWORD_MANAGEMENT_RECOVERY.md.

Production note: the runtime role needs SELECT and INSERT only (already granted schema-wide). No
table here is updated, so it needs **no UPDATE grant** and the Phase 50 gate fails on one.

Revision ID: 032_consultant_credential_recovery
Revises: 031_proposal_work_authorizations
Create Date: (static; no timestamp committed)
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision = "032_consultant_credential_recovery"
down_revision = "031_proposal_work_authorizations"
branch_labels = None
depends_on = None

#: Mirrors ``peak.db.base.GOVERNED_COLLATION``; kept as a literal so the migration never imports
#: application code. Applied only on dialects that can express a MySQL collation.
GOVERNED_COLLATION = "utf8mb4_bin"
_COLLATING_DIALECTS = {"mysql", "mariadb"}

# Literal copies of the closed vocabularies in ``peak.db.models`` (Phase 236 section).
ACCOUNT_STATUSES = ("pending_activation", "active", "suspended", "disabled")
ACCOUNT_STATUS_CHANGE_TYPES = ("invited", "activation_completed", "admin_suspended",
                               "admin_disabled", "admin_reinstated")
ACCOUNT_ACTOR_TYPES = ("self_service", "admin", "system", "operator")
CREDENTIAL_SOURCE_TYPES = ("password_change", "password_reset", "activation", "operator_reset")
RECOVERY_TOKEN_TYPES = ("password_reset", "activation")
RECOVERY_OUTCOME_STATES = ("completed", "expired", "revoked", "failed")
RECOVERY_OUTCOME_TYPES = ("redeemed", "expired", "superseded", "admin_revoked",
                          "account_ineligible", "password_changed", "operator_reset",
                          "not_applicable")
SESSION_REVOCATION_TYPES = ("password_changed", "password_reset", "operator_reset",
                            "admin_revoked", "account_suspended", "account_disabled")
ACCOUNT_EVENT_TYPES = (
    "recovery_requested", "recovery_request_refused", "recovery_request_unmatched",
    "token_issued", "token_revoked", "token_expired", "token_redeemed", "token_rejected",
    "recovery_failed", "delivery_failed", "admin_recovery_initiated", "activation_invited",
    "activation_completed", "password_changed", "password_change_refused", "sessions_revoked",
    "account_status_changed", "operator_password_reset",
)

TABLES = (
    "consultant_account_status_changes",
    "consultant_credentials",
    "consultant_recovery_requests",
    "consultant_recovery_outcomes",
    "consultant_session_revocations",
    "consultant_account_events",
)


def _governed(length: int):
    """A governed string on MySQL, plain VARCHAR elsewhere."""
    if op.get_bind().dialect.name in _COLLATING_DIALECTS:
        return sa.String(length, collation=GOVERNED_COLLATION)
    return sa.String(length)


def _in(column: str, values) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


def _table(name, *columns, checks=(), uniques=()):
    op.create_table(
        name,
        sa.Column("id", _governed(64), primary_key=True),
        *columns,
        sa.Column("created_at", sa.DateTime(), nullable=False),
        *[sa.CheckConstraint(sql, name=f"ck_{name}_{suffix}") for suffix, sql in checks],
        *[sa.UniqueConstraint(*cols, name=f"uq_{name}_{suffix}") for suffix, cols in uniques],
        mysql_engine="InnoDB",
        mysql_charset="utf8mb4",
    )


def _actor():
    return [sa.Column("actor_type", sa.String(16), nullable=False),
            sa.Column("actor_consultant_id", _governed(64), nullable=True)]


# Closed vocabularies (``*_type``, ``outcome_state``) are CHECK-constrained enums: plain VARCHAR,
# as the collation policy requires. ``account_status`` decides authentication and ``token_type``
# the purpose a token authorizes, so both are governed scopes and pin the binary collation, like
# ``consultants.role``.


def upgrade() -> None:
    _table(
        "consultant_account_status_changes",
        sa.Column("consultant_id", _governed(64), nullable=False),
        sa.Column("sequence_number", sa.Integer(), nullable=False),
        sa.Column("account_status", _governed(24), nullable=False),
        sa.Column("change_type", sa.String(32), nullable=False),
        *_actor(),
        checks=(("status", _in("account_status", ACCOUNT_STATUSES)),
                ("change", _in("change_type", ACCOUNT_STATUS_CHANGE_TYPES)),
                ("actor", _in("actor_type", ACCOUNT_ACTOR_TYPES)),
                ("number", "sequence_number >= 1")),
        uniques=(("seq", ("consultant_id", "sequence_number")),),
    )
    _table(
        "consultant_credentials",
        sa.Column("consultant_id", _governed(64), nullable=False),
        sa.Column("sequence_number", sa.Integer(), nullable=False),
        sa.Column("password_hash", _governed(255), nullable=False),
        sa.Column("source_type", sa.String(24), nullable=False),
        sa.Column("recovery_request_id", _governed(64), nullable=True),
        *_actor(),
        checks=(("source", _in("source_type", CREDENTIAL_SOURCE_TYPES)),
                ("actor", _in("actor_type", ACCOUNT_ACTOR_TYPES)),
                ("number", "sequence_number >= 1")),
        uniques=(("seq", ("consultant_id", "sequence_number")),
                 ("request", ("recovery_request_id",))),
    )
    _table(
        "consultant_recovery_requests",
        sa.Column("consultant_id", _governed(64), nullable=False),
        sa.Column("sequence_number", sa.Integer(), nullable=False),
        sa.Column("token_type", _governed(16), nullable=False),
        sa.Column("token_digest", _governed(64), nullable=False),
        sa.Column("initiator_type", sa.String(16), nullable=False),
        sa.Column("initiator_consultant_id", _governed(64), nullable=True),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        checks=(("token_type", _in("token_type", RECOVERY_TOKEN_TYPES)),
                ("initiator", _in("initiator_type", ACCOUNT_ACTOR_TYPES)),
                ("number", "sequence_number >= 1")),
        uniques=(("seq", ("consultant_id", "sequence_number")),
                 ("digest", ("token_digest",))),
    )
    _table(
        "consultant_recovery_outcomes",
        sa.Column("recovery_request_id", _governed(64), nullable=False),
        sa.Column("consultant_id", _governed(64), nullable=False),
        sa.Column("outcome_state", sa.String(16), nullable=False),
        sa.Column("outcome_type", sa.String(24), nullable=False),
        *_actor(),
        checks=(("state", _in("outcome_state", RECOVERY_OUTCOME_STATES)),
                ("type", _in("outcome_type", RECOVERY_OUTCOME_TYPES)),
                ("actor", _in("actor_type", ACCOUNT_ACTOR_TYPES))),
        uniques=(("request", ("recovery_request_id",)),),
    )
    _table(
        "consultant_session_revocations",
        sa.Column("consultant_id", _governed(64), nullable=False),
        sa.Column("sequence_number", sa.Integer(), nullable=False),
        sa.Column("revocation_type", sa.String(24), nullable=False),
        *_actor(),
        checks=(("type", _in("revocation_type", SESSION_REVOCATION_TYPES)),
                ("actor", _in("actor_type", ACCOUNT_ACTOR_TYPES)),
                ("number", "sequence_number >= 1")),
        uniques=(("seq", ("consultant_id", "sequence_number")),),
    )
    _table(
        "consultant_account_events",
        sa.Column("consultant_id", _governed(64), nullable=True),
        sa.Column("event_type", sa.String(32), nullable=False),
        sa.Column("detail_type", sa.String(32), nullable=True),
        *_actor(),
        sa.Column("recovery_request_id", _governed(64), nullable=True),
        sa.Column("correlation_id", _governed(64), nullable=False),
        checks=(("type", _in("event_type", ACCOUNT_EVENT_TYPES)),
                ("actor", _in("actor_type", ACCOUNT_ACTOR_TYPES))),
    )
    for table in TABLES:
        op.create_index(f"ix_{table}_consultant_id", table, ["consultant_id"])


def downgrade() -> None:
    for table in reversed(TABLES):
        op.drop_table(table)
