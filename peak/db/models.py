"""SQLAlchemy models for the controlled engagement database (MySQL).

Minimal Phase 11 scaffold aligned to the Phase 8 architecture contracts and Phase 9
governance states. Schema only — **no data, no seed records, no fixtures**. IDs are
prefixed strings; governance/audit fields are real columns. Relationships are kept
simple: `client_id` / `engagement_id` are indexed string references (referential
integrity is enforced app-side for now, not via hard FK constraints).
"""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy import (
    JSON, Boolean, CheckConstraint, Date, DateTime, Index, Integer, LargeBinary, Numeric, String, Text,
    UniqueConstraint,
)
from sqlalchemy import event, false as sa_false, func, true as sa_true
from sqlalchemy.dialects import mysql
from sqlalchemy.orm import Mapped, Session, mapped_column

from .base import MYSQL_TABLE_ARGS, AuditMixin, Base, GovernanceMixin, GovernedString


class Client(Base, GovernanceMixin, AuditMixin):
    __tablename__ = "clients"
    __table_args__ = MYSQL_TABLE_ARGS
    # id convention: client_<slug>
    id: Mapped[str] = mapped_column(GovernedString(64), primary_key=True)
    organization_label: Mapped[Optional[str]] = mapped_column(String(255))  # company name
    # Phase 202 client profile — written only by the consultant workspace service
    # (peak.persistence.allowlist.WORKSPACE_WRITE_COLUMNS).
    description: Mapped[Optional[str]] = mapped_column(Text)
    address_line1: Mapped[Optional[str]] = mapped_column(String(255))
    address_line2: Mapped[Optional[str]] = mapped_column(String(255))
    city: Mapped[Optional[str]] = mapped_column(String(128))
    region: Mapped[Optional[str]] = mapped_column(String(128))
    postal_code: Mapped[Optional[str]] = mapped_column(String(32))
    country: Mapped[Optional[str]] = mapped_column(String(128))
    contact_name: Mapped[Optional[str]] = mapped_column(String(255))
    contact_title: Mapped[Optional[str]] = mapped_column(String(255))
    contact_email: Mapped[Optional[str]] = mapped_column(String(254))
    contact_phone: Mapped[Optional[str]] = mapped_column(String(64))
    # List of {name, role, email, phone}; lightweight by design (no personnel table).
    key_personnel: Mapped[Optional[list]] = mapped_column(JSON)


class Engagement(Base, GovernanceMixin, AuditMixin):
    __tablename__ = "engagements"
    __table_args__ = MYSQL_TABLE_ARGS
    # id convention: eng_<slug>
    id: Mapped[str] = mapped_column(GovernedString(64), primary_key=True)
    client_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    engagement_label: Mapped[Optional[str]] = mapped_column(String(255))
    status: Mapped[Optional[str]] = mapped_column(String(32))  # prospective/active/on_hold/complete/closed
    # Phase 56 classification — real columns, never JSON/label/scope/id-prefix. `engagement_category`
    # is governed (byte-exact) so a case variant can never read as the same category. Defaults are
    # the safe direction: an unclassified row is a real client engagement, not a hidden test record.
    engagement_category: Mapped[str] = mapped_column(
        GovernedString(24), index=True, nullable=False, default="real_client",
        server_default="real_client")  # real_client / internal_test
    real_client_data: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=sa_true())
    client_accessible: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=sa_true())
    capsule_publication_authorized: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=sa_false())
    # Phase 202 workflow fields — written only by the consultant workspace service. The assigned
    # consultant is workflow metadata, never an authorization boundary.
    objective: Mapped[Optional[str]] = mapped_column(Text)
    assigned_consultant_id: Mapped[Optional[str]] = mapped_column(GovernedString(64), index=True)
    current_phase: Mapped[Optional[str]] = mapped_column(String(128))
    # Phase 204 discovery: the consultant-defined North Star for the current discovery effort.
    north_star: Mapped[Optional[str]] = mapped_column(Text)
    north_star_context: Mapped[Optional[str]] = mapped_column(Text)
    # Phase 215: an Admin's logical deletion of an internal_test engagement. The row and every record
    # under it are kept; a set ``deleted_at`` retires the engagement from active use. Never set on a
    # real_client engagement.
    deleted_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    deleted_by_consultant_id: Mapped[Optional[str]] = mapped_column(GovernedString(64))


class EngagementRecord(Base, GovernanceMixin, AuditMixin):
    __tablename__ = "engagement_records"
    __table_args__ = MYSQL_TABLE_ARGS
    # id convention: engrec_<slug>
    id: Mapped[str] = mapped_column(GovernedString(64), primary_key=True)
    client_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    engagement_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    data_class: Mapped[Optional[str]] = mapped_column(GovernedString(32))  # live_client_data


class EvidenceReference(Base, GovernanceMixin, AuditMixin):
    __tablename__ = "evidence_references"
    # Phase 21: DB-enforced idempotency for the controlled evidence writer. The uniqueness
    # boundary includes identity context so an idempotency key cannot collide across
    # owner / client / engagement. See docs/EVIDENCE_IDEMPOTENCY_POLICY.md.
    __table_args__ = (
        UniqueConstraint(
            "owner_id",
            "client_id",
            "engagement_id",
            "idempotency_key",
            name="uq_evidence_references_idem",
        ),
        MYSQL_TABLE_ARGS,
    )
    # id convention: evid_<slug>
    id: Mapped[str] = mapped_column(GovernedString(64), primary_key=True)
    client_id: Mapped[Optional[str]] = mapped_column(GovernedString(64), index=True)
    engagement_id: Mapped[Optional[str]] = mapped_column(GovernedString(64), index=True)
    evidence_type: Mapped[Optional[str]] = mapped_column(String(48))
    source_type: Mapped[Optional[str]] = mapped_column(String(48))
    reliability: Mapped[Optional[str]] = mapped_column(String(16))
    evidence_status: Mapped[str] = mapped_column(String(32), index=True, default="collected")
    sensitive_data_flag: Mapped[bool] = mapped_column(Boolean, default=False)
    summary: Mapped[Optional[str]] = mapped_column(Text)  # non-sensitive summary only
    # Phase 21 controlled-writer fields. output_status is governance-relevant (a real
    # column, not JSON); idempotency_key + payload_fingerprint back replay/replay-conflict
    # detection. Normalized detail (title, areas, etc.) remains in details_json.
    output_status: Mapped[str] = mapped_column(String(32), index=True, default="draft")
    idempotency_key: Mapped[Optional[str]] = mapped_column(GovernedString(128), index=True)
    payload_fingerprint: Mapped[Optional[str]] = mapped_column(GovernedString(64))


class SourceSystemReference(Base, GovernanceMixin, AuditMixin):
    __tablename__ = "source_system_references"
    __table_args__ = MYSQL_TABLE_ARGS
    # id convention: src_<slug>
    id: Mapped[str] = mapped_column(GovernedString(64), primary_key=True)
    client_id: Mapped[Optional[str]] = mapped_column(GovernedString(64), index=True)
    engagement_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    source_type: Mapped[Optional[str]] = mapped_column(String(32))
    sensitivity_class: Mapped[Optional[str]] = mapped_column(GovernedString(16))
    source_system_access_status: Mapped[str] = mapped_column(String(24), index=True, default="not_requested")
    location_descriptor: Mapped[Optional[str]] = mapped_column(String(255))


class FinancialImpactEstimate(Base, GovernanceMixin, AuditMixin):
    __tablename__ = "financial_impact_estimates"
    __table_args__ = MYSQL_TABLE_ARGS
    # id convention: fie_<slug>
    id: Mapped[str] = mapped_column(GovernedString(64), primary_key=True)
    client_id: Mapped[Optional[str]] = mapped_column(GovernedString(64), index=True)
    engagement_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    related_finding_id: Mapped[Optional[str]] = mapped_column(GovernedString(64))
    impact_type: Mapped[Optional[str]] = mapped_column(String(24))
    amount_low: Mapped[Optional[float]] = mapped_column(Numeric(18, 2))
    amount_high: Mapped[Optional[float]] = mapped_column(Numeric(18, 2))
    currency: Mapped[Optional[str]] = mapped_column(String(3))
    period: Mapped[Optional[str]] = mapped_column(String(24))
    verification_status: Mapped[Optional[str]] = mapped_column(String(16))  # unverified/reported/verified
    financial_impact_status: Mapped[str] = mapped_column(String(32), index=True, default="not_assessed")
    client_facing_approved: Mapped[bool] = mapped_column(Boolean, default=False)


class ResolverCapsuleRecord(Base, GovernanceMixin, AuditMixin):
    __tablename__ = "resolver_capsule_records"
    __table_args__ = MYSQL_TABLE_ARGS
    # id convention: cap_<slug>
    id: Mapped[str] = mapped_column(GovernedString(64), primary_key=True)
    client_id: Mapped[Optional[str]] = mapped_column(GovernedString(64), index=True)
    engagement_id: Mapped[Optional[str]] = mapped_column(GovernedString(64), index=True)
    capsule_scope: Mapped[Optional[str]] = mapped_column(GovernedString(24))  # peak_methodology/client_private/fixture_test
    sensitivity_class: Mapped[Optional[str]] = mapped_column(GovernedString(16))
    capsule_status: Mapped[str] = mapped_column(String(32), index=True, default="draft_capsule")


class ReviewRecord(Base, GovernanceMixin, AuditMixin):
    __tablename__ = "review_records"
    # Phase 22: DB-enforced idempotency for the controlled review writer. The uniqueness
    # boundary includes identity context so an idempotency key cannot collide across
    # owner / client / engagement. See docs/REVIEW_IDEMPOTENCY_POLICY.md.
    __table_args__ = (
        UniqueConstraint(
            "owner_id",
            "client_id",
            "engagement_id",
            "idempotency_key",
            name="uq_review_records_idem",
        ),
        MYSQL_TABLE_ARGS,
    )
    # id convention: rev_<slug>
    id: Mapped[str] = mapped_column(GovernedString(64), primary_key=True)
    client_id: Mapped[Optional[str]] = mapped_column(GovernedString(64), index=True)
    engagement_id: Mapped[Optional[str]] = mapped_column(GovernedString(64), index=True)
    target_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    previous_status: Mapped[Optional[str]] = mapped_column(String(32))
    new_status: Mapped[Optional[str]] = mapped_column(String(32))
    reviewer: Mapped[Optional[str]] = mapped_column(GovernedString(128))
    reason: Mapped[Optional[str]] = mapped_column(Text)
    # Phase 22 controlled-writer fields. decision + authoritative are governance-relevant
    # (real columns); output_status mirrors Phases 20/21; subject_record_type disambiguates
    # the reviewed target (whose id is target_id). idempotency_key + payload_fingerprint back
    # replay/replay-conflict detection.
    decision: Mapped[Optional[str]] = mapped_column(String(48), index=True)
    subject_record_type: Mapped[Optional[str]] = mapped_column(GovernedString(48))
    authoritative: Mapped[bool] = mapped_column(Boolean, default=False)
    output_status: Mapped[str] = mapped_column(String(32), index=True, default="draft")
    idempotency_key: Mapped[Optional[str]] = mapped_column(GovernedString(128), index=True)
    payload_fingerprint: Mapped[Optional[str]] = mapped_column(GovernedString(64))


class AgentRunRecord(Base, GovernanceMixin, AuditMixin):
    __tablename__ = "agent_run_records"
    # Phase 20: DB-enforced idempotency for the controlled agent-run writer. The uniqueness
    # boundary includes identity context so an idempotency key cannot collide across
    # owner / client / engagement. See docs/AGENT_RUN_IDEMPOTENCY_POLICY.md.
    __table_args__ = (
        UniqueConstraint(
            "owner_id",
            "client_id",
            "engagement_id",
            "idempotency_key",
            name="uq_agent_run_records_idem",
        ),
        MYSQL_TABLE_ARGS,
    )
    # id convention: arun_<slug>
    id: Mapped[str] = mapped_column(GovernedString(64), primary_key=True)
    client_id: Mapped[Optional[str]] = mapped_column(GovernedString(64), index=True)
    engagement_id: Mapped[Optional[str]] = mapped_column(GovernedString(64), index=True)
    prompt_contract_ref: Mapped[Optional[str]] = mapped_column(GovernedString(255))
    model_label: Mapped[Optional[str]] = mapped_column(String(128))
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    finished_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    # Phase 20 controlled-writer fields. output_status is governance-relevant (a real
    # column, not JSON); idempotency_key + payload_fingerprint back replay/replay-conflict
    # detection. agent_name/workflow/input ids remain non-governance detail in details_json.
    output_status: Mapped[str] = mapped_column(String(32), index=True, default="draft")
    idempotency_key: Mapped[Optional[str]] = mapped_column(GovernedString(128), index=True)
    payload_fingerprint: Mapped[Optional[str]] = mapped_column(GovernedString(64))
    # input/output record ids live in details_json (non-governance detail).


class CapsulePublicationCandidate(Base, GovernanceMixin, AuditMixin):
    __tablename__ = "capsule_publication_candidates"
    __table_args__ = MYSQL_TABLE_ARGS
    # id convention: capc_<slug>
    id: Mapped[str] = mapped_column(GovernedString(64), primary_key=True)
    client_id: Mapped[Optional[str]] = mapped_column(GovernedString(64), index=True)
    engagement_id: Mapped[Optional[str]] = mapped_column(GovernedString(64), index=True)
    capsule_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    resolver_target: Mapped[Optional[str]] = mapped_column(GovernedString(32))  # public_but_segregated / private
    client_facing_approval_status: Mapped[Optional[str]] = mapped_column(String(32))
    approval_decision: Mapped[Optional[str]] = mapped_column(String(32))


class SourceIngestionRecord(Base, GovernanceMixin, AuditMixin):
    __tablename__ = "source_ingestion_records"
    # Phase 24: DB-enforced idempotency for the controlled source-ingestion writer. The
    # uniqueness boundary includes identity context so an idempotency key cannot collide
    # across owner / client / engagement. See docs/SOURCE_INGESTION_IDEMPOTENCY_POLICY.md.
    __table_args__ = (
        UniqueConstraint(
            "owner_id",
            "client_id",
            "engagement_id",
            "idempotency_key",
            name="uq_source_ingestion_records_idem",
        ),
        MYSQL_TABLE_ARGS,
    )
    # id convention: ing_<slug>
    id: Mapped[str] = mapped_column(GovernedString(64), primary_key=True)
    client_id: Mapped[Optional[str]] = mapped_column(GovernedString(64), index=True)
    engagement_id: Mapped[Optional[str]] = mapped_column(GovernedString(64), index=True)
    source_reference_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    captured_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    # Phase 24 controlled-writer fields. output_status is governance-relevant (a real column,
    # not JSON); idempotency_key + payload_fingerprint back replay/replay-conflict detection.
    # Packet metadata (schema, source type, location reference, hash) lives in details_json —
    # never the full packet payload or raw content.
    output_status: Mapped[str] = mapped_column(String(32), index=True, default="draft")
    idempotency_key: Mapped[Optional[str]] = mapped_column(GovernedString(128), index=True)
    payload_fingerprint: Mapped[Optional[str]] = mapped_column(GovernedString(64))


class AgentTaskQueueRecord(Base, GovernanceMixin, AuditMixin):
    __tablename__ = "agent_task_queue_records"
    # Phase 27: DB-enforced idempotency for the controlled agent-task-queue writer. The
    # uniqueness boundary includes identity context so an idempotency key cannot collide across
    # owner / client / engagement. See docs/AGENT_TASK_QUEUE_IDEMPOTENCY_POLICY.md.
    __table_args__ = (
        UniqueConstraint(
            "owner_id",
            "client_id",
            "engagement_id",
            "idempotency_key",
            name="uq_agent_task_queue_records_idem",
        ),
        MYSQL_TABLE_ARGS,
    )
    # id convention: atq_<slug>
    id: Mapped[str] = mapped_column(GovernedString(64), primary_key=True)
    client_id: Mapped[Optional[str]] = mapped_column(GovernedString(64), index=True)
    engagement_id: Mapped[Optional[str]] = mapped_column(GovernedString(64), index=True)
    agent_name: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    task_type: Mapped[Optional[str]] = mapped_column(String(64))
    requested_action: Mapped[Optional[str]] = mapped_column(String(64))
    source_ingestion_record_id: Mapped[Optional[str]] = mapped_column(GovernedString(64), index=True)
    # Governance / execution-posture — real columns (never JSON). "not-executed" is enforced.
    readiness_state: Mapped[Optional[str]] = mapped_column(String(48), index=True)
    output_status: Mapped[str] = mapped_column(String(32), index=True, default="draft")
    execution_status: Mapped[str] = mapped_column(String(32), index=True, default="not_executed")
    authoritative: Mapped[bool] = mapped_column(Boolean, default=False)
    client_facing_approved: Mapped[bool] = mapped_column(Boolean, default=False)
    capsule_candidate_ready: Mapped[bool] = mapped_column(Boolean, default=False)
    execution_allowed: Mapped[bool] = mapped_column(Boolean, default=False)
    llm_execution_allowed: Mapped[bool] = mapped_column(Boolean, default=False)
    agentnet_context_allowed: Mapped[bool] = mapped_column(Boolean, default=False)
    resolver_context_allowed: Mapped[bool] = mapped_column(Boolean, default=False)
    network_allowed: Mapped[bool] = mapped_column(Boolean, default=False)
    requires_human_review: Mapped[bool] = mapped_column(Boolean, default=True)
    # Phase 27 controlled-writer fields. idempotency_key + payload_fingerprint back
    # replay/replay-conflict detection. Safe references (task_input_ref, safe_input_summary,
    # evidence_reference_ids, packet_processing_run_ref, orchestration_ref, prompt_contract_path,
    # reasons, warnings) live in details_json — never raw payload/content.
    idempotency_key: Mapped[Optional[str]] = mapped_column(GovernedString(128), index=True)
    payload_fingerprint: Mapped[Optional[str]] = mapped_column(GovernedString(64))


class ReviewBundleRecord(Base, GovernanceMixin, AuditMixin):
    __tablename__ = "review_bundle_records"
    # Phase 30: DB-enforced idempotency for the controlled review-bundle writer. The uniqueness
    # boundary includes identity context so an idempotency key cannot collide across
    # owner / client / engagement. See docs/REVIEW_BUNDLE_IDEMPOTENCY_POLICY.md.
    __table_args__ = (
        UniqueConstraint(
            "owner_id",
            "client_id",
            "engagement_id",
            "idempotency_key",
            name="uq_review_bundle_records_idem",
        ),
        MYSQL_TABLE_ARGS,
    )
    # id convention: rvb_<slug>
    id: Mapped[str] = mapped_column(GovernedString(64), primary_key=True)
    client_id: Mapped[Optional[str]] = mapped_column(GovernedString(64), index=True)
    engagement_id: Mapped[Optional[str]] = mapped_column(GovernedString(64), index=True)
    packet_processing_receipt_ref: Mapped[Optional[str]] = mapped_column(GovernedString(128))
    reviewer_role: Mapped[Optional[str]] = mapped_column(String(64), index=True)
    review_reason: Mapped[Optional[str]] = mapped_column(String(255))
    review_scope: Mapped[Optional[str]] = mapped_column(GovernedString(48))
    # Governance / review-posture — real columns (never JSON). "not-approved" is enforced.
    output_status: Mapped[str] = mapped_column(String(32), index=True, default="draft")
    authoritative: Mapped[bool] = mapped_column(Boolean, default=False)
    client_facing_approved: Mapped[bool] = mapped_column(Boolean, default=False)
    capsule_candidate_ready: Mapped[bool] = mapped_column(Boolean, default=False)
    financial_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    execution_allowed: Mapped[bool] = mapped_column(Boolean, default=False)
    approval_allowed: Mapped[bool] = mapped_column(Boolean, default=False)
    publication_allowed: Mapped[bool] = mapped_column(Boolean, default=False)
    requires_human_review: Mapped[bool] = mapped_column(Boolean, default=True)
    # Phase 30 controlled-writer fields. idempotency_key + payload_fingerprint back
    # replay/replay-conflict detection. Safe references (source/evidence/task-queue ids,
    # subject_refs, reasons, warnings) live in details_json — never raw payload/content or a
    # final review decision.
    idempotency_key: Mapped[Optional[str]] = mapped_column(GovernedString(128), index=True)
    payload_fingerprint: Mapped[Optional[str]] = mapped_column(GovernedString(64))


class InternalReviewerDecisionRecord(Base, GovernanceMixin, AuditMixin):
    __tablename__ = "internal_reviewer_decision_records"
    # Phase 33: DB-enforced idempotency for the controlled internal-reviewer-decision writer. The
    # uniqueness boundary includes identity context so an idempotency key cannot collide across
    # owner / client / engagement. See docs/INTERNAL_REVIEWER_DECISION_IDEMPOTENCY_POLICY.md.
    __table_args__ = (
        UniqueConstraint(
            "owner_id",
            "client_id",
            "engagement_id",
            "idempotency_key",
            name="uq_internal_reviewer_decision_records_idem",
        ),
        MYSQL_TABLE_ARGS,
    )
    # id convention: ird_<slug>
    id: Mapped[str] = mapped_column(GovernedString(64), primary_key=True)
    client_id: Mapped[Optional[str]] = mapped_column(GovernedString(64), index=True)
    engagement_id: Mapped[Optional[str]] = mapped_column(GovernedString(64), index=True)
    # Safe upstream references (never raw content).
    review_bundle_ref: Mapped[Optional[str]] = mapped_column(GovernedString(128))
    review_bundle_record_id: Mapped[Optional[str]] = mapped_column(GovernedString(64), index=True)
    review_bundle_draft_ref: Mapped[Optional[str]] = mapped_column(GovernedString(128))
    # Reviewer selections — short safe labels only.
    reviewer_role: Mapped[Optional[str]] = mapped_column(String(64), index=True)
    decision_intent: Mapped[Optional[str]] = mapped_column(String(48), index=True)
    decision_reason_code: Mapped[Optional[str]] = mapped_column(String(64))
    safe_decision_summary: Mapped[Optional[str]] = mapped_column(String(255))
    return_to_stage: Mapped[Optional[str]] = mapped_column(String(48))
    # Deterministic routing recommendation (server-derived; no action taken).
    route_to: Mapped[Optional[str]] = mapped_column(String(64), index=True)
    routing_reason_code: Mapped[Optional[str]] = mapped_column(String(64))
    # Governance / non-approval posture — real columns (never JSON). "non-approval" is enforced.
    output_status: Mapped[str] = mapped_column(String(32), index=True, default="draft")
    authoritative: Mapped[bool] = mapped_column(Boolean, default=False)
    client_facing_approved: Mapped[bool] = mapped_column(Boolean, default=False)
    capsule_candidate_ready: Mapped[bool] = mapped_column(Boolean, default=False)
    financial_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    execution_allowed: Mapped[bool] = mapped_column(Boolean, default=False)
    approval_allowed: Mapped[bool] = mapped_column(Boolean, default=False)
    publication_allowed: Mapped[bool] = mapped_column(Boolean, default=False)
    requires_human_review: Mapped[bool] = mapped_column(Boolean, default=True)
    client_facing_output_created: Mapped[bool] = mapped_column(Boolean, default=False)
    review_approval_made: Mapped[bool] = mapped_column(Boolean, default=False)
    # Phase 33 controlled-writer fields. idempotency_key + payload_fingerprint back
    # replay/replay-conflict detection. Safe references (review-plan/evidence/source/task-queue
    # ids, requested_followup_actions, reasons, warnings) live in details_json — never raw
    # payload/content or a final review approval/decision.
    idempotency_key: Mapped[Optional[str]] = mapped_column(GovernedString(128), index=True)
    payload_fingerprint: Mapped[Optional[str]] = mapped_column(GovernedString(64))


class IntakeNoteRecord(Base, GovernanceMixin, AuditMixin):
    __tablename__ = "intake_note_records"
    # Phase 34: first-class DB-backed intake notes. DB-enforced idempotency for the controlled
    # intake-note writer; the uniqueness boundary includes identity context so an idempotency key
    # cannot collide across owner / client / engagement. Unlike prior summary-only records, this
    # table intentionally stores authorized operational note prose in ``note_text`` — acceptable
    # **only** in the managed DB, never in Git/fixtures/examples/logs/receipts. See
    # docs/INTAKE_NOTE_CONTROLLED_WRITER.md and docs/INTAKE_NOTE_IDEMPOTENCY_POLICY.md.
    __table_args__ = (
        UniqueConstraint(
            "owner_id",
            "client_id",
            "engagement_id",
            "idempotency_key",
            name="uq_intake_note_records_idem",
        ),
        MYSQL_TABLE_ARGS,
    )
    # id convention: intn_<slug>
    id: Mapped[str] = mapped_column(GovernedString(64), primary_key=True)
    client_id: Mapped[Optional[str]] = mapped_column(GovernedString(64), index=True)
    engagement_id: Mapped[Optional[str]] = mapped_column(GovernedString(64), index=True)
    note_type: Mapped[Optional[str]] = mapped_column(String(48), index=True)
    note_source: Mapped[Optional[str]] = mapped_column(String(48), index=True)
    # Authorized operational note prose — bounded; stored in the managed DB only.
    note_text: Mapped[Optional[str]] = mapped_column(Text)
    note_summary: Mapped[Optional[str]] = mapped_column(String(500))
    captured_by: Mapped[Optional[str]] = mapped_column(GovernedString(128))
    captured_role: Mapped[Optional[str]] = mapped_column(String(64))
    source_ref: Mapped[Optional[str]] = mapped_column(GovernedString(128))
    source_ingestion_record_id: Mapped[Optional[str]] = mapped_column(GovernedString(64), index=True)
    related_evidence_reference_id: Mapped[Optional[str]] = mapped_column(GovernedString(64), index=True)
    related_review_bundle_record_id: Mapped[Optional[str]] = mapped_column(GovernedString(64), index=True)
    # Governance / non-final posture — real columns (never JSON). "non-final" is enforced.
    client_facing_approved: Mapped[bool] = mapped_column(Boolean, default=False)
    financial_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    capsule_candidate_ready: Mapped[bool] = mapped_column(Boolean, default=False)
    publication_allowed: Mapped[bool] = mapped_column(Boolean, default=False)
    execution_allowed: Mapped[bool] = mapped_column(Boolean, default=False)
    requires_human_review: Mapped[bool] = mapped_column(Boolean, default=True)
    # Phase 34 controlled-writer fields. idempotency_key + payload_fingerprint back
    # replay/replay-conflict detection (the fingerprint hashes note_text, never storing it twice).
    # Safe metadata (warnings, safe refs) lives in details_json — never a second copy of note_text.
    idempotency_key: Mapped[Optional[str]] = mapped_column(GovernedString(128), index=True)
    payload_fingerprint: Mapped[Optional[str]] = mapped_column(GovernedString(64))


class InternalAssessmentReportDraftRecord(Base, GovernanceMixin, AuditMixin):
    __tablename__ = "internal_assessment_report_drafts"
    # Phase 37: the persistence counterpart to the Phase 36 internal assessment report planning
    # boundary. Stores a governed, **internal-only** report *plan* artifact — section metadata,
    # reference-only evidence traces, finding/recommendation candidate slots, open gaps, and
    # future-gate placeholders. It stores **no report prose**: no final client-facing language, no
    # raw note/packet/evidence/interview text, no generated agent output, no ROI figure, and no
    # approval decision. ``output_status`` is fixed at ``plan_persisted`` so a row can never be
    # misread as a drafted report. DB-enforced idempotency mirrors the prior writers: the
    # uniqueness boundary includes identity context so a key cannot collide across
    # owner / client / engagement. See docs/INTERNAL_ASSESSMENT_REPORT_DRAFT_CONTROLLED_WRITER.md
    # and docs/INTERNAL_ASSESSMENT_REPORT_DRAFT_IDEMPOTENCY_POLICY.md.
    __table_args__ = (
        UniqueConstraint(
            "owner_id",
            "client_id",
            "engagement_id",
            "idempotency_key",
            name="uq_internal_assessment_report_drafts_idem",
        ),
        MYSQL_TABLE_ARGS,
    )
    # id convention: iard_<slug>
    id: Mapped[str] = mapped_column(GovernedString(64), primary_key=True)
    client_id: Mapped[Optional[str]] = mapped_column(GovernedString(64), index=True)
    engagement_id: Mapped[Optional[str]] = mapped_column(GovernedString(64), index=True)
    # Provenance back to the Phase 36 plan that produced this row.
    report_plan_id: Mapped[Optional[str]] = mapped_column(GovernedString(128), index=True)
    plan_fingerprint: Mapped[Optional[str]] = mapped_column(GovernedString(64), index=True)
    requested_by: Mapped[Optional[str]] = mapped_column(GovernedString(128))
    requester_role: Mapped[Optional[str]] = mapped_column(String(64))
    report_purpose: Mapped[Optional[str]] = mapped_column(String(255))
    # Internal-only audience — a real column, never JSON. "internal" is the only accepted value.
    audience: Mapped[str] = mapped_column(GovernedString(32), index=True, default="internal")
    # Structured plan payload — references, labels, counts, and readiness states ONLY.
    sections_json: Mapped[Optional[dict]] = mapped_column(JSON)
    evidence_trace_map_json: Mapped[Optional[dict]] = mapped_column(JSON)
    finding_candidates_json: Mapped[Optional[dict]] = mapped_column(JSON)
    recommendation_candidates_json: Mapped[Optional[dict]] = mapped_column(JSON)
    open_gaps_json: Mapped[Optional[dict]] = mapped_column(JSON)
    blocked_items_json: Mapped[Optional[dict]] = mapped_column(JSON)
    # Forward-looking placeholders naming FUTURE gates. Nothing is verified or published here.
    future_financial_verification_items_json: Mapped[Optional[dict]] = mapped_column(JSON)
    future_capsule_candidate_items_json: Mapped[Optional[dict]] = mapped_column(JSON)
    reasons_json: Mapped[Optional[dict]] = mapped_column(JSON)
    warnings_json: Mapped[Optional[dict]] = mapped_column(JSON)
    # Governance / non-final posture — real columns (never JSON). "internal-only" is enforced.
    output_status: Mapped[str] = mapped_column(String(32), index=True, default="plan_persisted")
    client_facing_approved: Mapped[bool] = mapped_column(Boolean, default=False)
    financial_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    capsule_candidate_ready: Mapped[bool] = mapped_column(Boolean, default=False)
    publication_allowed: Mapped[bool] = mapped_column(Boolean, default=False)
    execution_allowed: Mapped[bool] = mapped_column(Boolean, default=False)
    requires_human_review: Mapped[bool] = mapped_column(Boolean, default=True)
    # Phase 37 controlled-writer fields. idempotency_key + payload_fingerprint back
    # replay/replay-conflict detection.
    idempotency_key: Mapped[Optional[str]] = mapped_column(GovernedString(128), index=True)
    payload_fingerprint: Mapped[Optional[str]] = mapped_column(GovernedString(64))


class InternalReportReviewPacketRecord(Base, GovernanceMixin, AuditMixin):
    __tablename__ = "internal_report_review_packets"
    # Phase 38: the internal-only review packet handed to a Peak human reviewer for a Phase 37
    # internal assessment report draft. It records **what the reviewer was shown and asked to
    # evaluate** — a section review checklist, reference-only evidence traces, open gaps, blocked
    # items, short internal reviewer questions, a readiness checklist, required follow-up actions,
    # and future-gate placeholders. It stores **no report prose**: no final client-facing language,
    # no raw note/packet/evidence/interview text, no generated agent output, no ROI figure, and no
    # approval decision. ``packet_status`` is fixed at ``ready_for_internal_review`` and
    # ``reviewer_decision_status`` at ``not_decided`` — a packet is created *before* any decision
    # exists, so it can never be misread as a review outcome. DB-enforced idempotency mirrors the
    # prior writers. See docs/INTERNAL_REPORT_REVIEW_PACKET_CONTROLLED_WRITER.md and
    # docs/INTERNAL_REPORT_REVIEW_PACKET_IDEMPOTENCY_POLICY.md.
    __table_args__ = (
        UniqueConstraint(
            "owner_id",
            "client_id",
            "engagement_id",
            "idempotency_key",
            name="uq_internal_report_review_packets_idem",
        ),
        # Named explicitly: the auto-generated
        # ``ix_internal_report_review_packets_internal_assessment_report_draft_id`` would be 69
        # characters, over MySQL's 64-character identifier limit. SQLite would accept it silently,
        # so the short name is pinned here rather than discovered in managed MySQL.
        Index("ix_internal_report_review_packets_report_draft",
              "internal_assessment_report_draft_id"),
        MYSQL_TABLE_ARGS,
    )
    # id convention: irrp_<slug>
    id: Mapped[str] = mapped_column(GovernedString(64), primary_key=True)
    client_id: Mapped[Optional[str]] = mapped_column(GovernedString(64), index=True)
    engagement_id: Mapped[Optional[str]] = mapped_column(GovernedString(64), index=True)
    # Linkage back to the Phase 37 stored report draft (verified against the stored row at write time).
    internal_assessment_report_draft_id: Mapped[Optional[str]] = mapped_column(GovernedString(64))
    source_report_draft_table: Mapped[Optional[str]] = mapped_column(GovernedString(64))
    report_plan_id: Mapped[Optional[str]] = mapped_column(GovernedString(128), index=True)
    plan_fingerprint: Mapped[Optional[str]] = mapped_column(GovernedString(64), index=True)
    report_draft_payload_fingerprint: Mapped[Optional[str]] = mapped_column(GovernedString(64))
    requested_by: Mapped[Optional[str]] = mapped_column(GovernedString(128))
    requester_role: Mapped[Optional[str]] = mapped_column(String(64))
    assigned_reviewer: Mapped[Optional[str]] = mapped_column(GovernedString(128))
    packet_purpose: Mapped[Optional[str]] = mapped_column(String(255))
    # Internal-only audience — a real column, never JSON. "internal" is the only accepted value.
    audience: Mapped[str] = mapped_column(GovernedString(32), index=True, default="internal")
    packet_status: Mapped[str] = mapped_column(
        String(32), index=True, default="ready_for_internal_review")
    # Reviewer decision linkage is populated by a *later* controlled path, never at creation.
    reviewer_decision_record_id: Mapped[Optional[str]] = mapped_column(GovernedString(64), index=True)
    reviewer_decision_status: Mapped[Optional[str]] = mapped_column(String(32), default="not_decided")
    # Structured packet payload — labels, statuses, references, and counts ONLY.
    section_review_checklist_json: Mapped[Optional[dict]] = mapped_column(JSON)
    evidence_trace_refs_json: Mapped[Optional[dict]] = mapped_column(JSON)
    open_gaps_json: Mapped[Optional[dict]] = mapped_column(JSON)
    blocked_items_json: Mapped[Optional[dict]] = mapped_column(JSON)
    reviewer_questions_json: Mapped[Optional[dict]] = mapped_column(JSON)
    readiness_checklist_json: Mapped[Optional[dict]] = mapped_column(JSON)
    required_followup_actions_json: Mapped[Optional[dict]] = mapped_column(JSON)
    # Forward-looking placeholders naming FUTURE gates. Nothing is verified or published here.
    future_financial_verification_items_json: Mapped[Optional[dict]] = mapped_column(JSON)
    future_capsule_candidate_items_json: Mapped[Optional[dict]] = mapped_column(JSON)
    reasons_json: Mapped[Optional[dict]] = mapped_column(JSON)
    warnings_json: Mapped[Optional[dict]] = mapped_column(JSON)
    # Governance / non-final posture — real columns (never JSON). "internal-only" is enforced.
    client_facing_approved: Mapped[bool] = mapped_column(Boolean, default=False)
    review_approval_made: Mapped[bool] = mapped_column(Boolean, default=False)
    financial_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    capsule_candidate_ready: Mapped[bool] = mapped_column(Boolean, default=False)
    publication_allowed: Mapped[bool] = mapped_column(Boolean, default=False)
    execution_allowed: Mapped[bool] = mapped_column(Boolean, default=False)
    requires_human_review: Mapped[bool] = mapped_column(Boolean, default=True)
    # Phase 38 controlled-writer fields. idempotency_key + payload_fingerprint back
    # replay/replay-conflict detection.
    idempotency_key: Mapped[Optional[str]] = mapped_column(GovernedString(128), index=True)
    payload_fingerprint: Mapped[Optional[str]] = mapped_column(GovernedString(64))


class InternalReportReviewPacketDecisionRecord(Base, GovernanceMixin, AuditMixin):
    __tablename__ = "internal_report_review_packet_decisions"
    # Phase 39: a Peak human reviewer's **internal-only** decision on a Phase 38
    # ``internal_report_review_packets`` row. A separate narrow table exists because the Phase 33
    # ``internal_reviewer_decision_records`` writer cannot represent this artifact: it hard-requires
    # a review-bundle reference (a packet decision has none), and its explicit record mapping has no
    # slot for packet / report-draft / plan linkage, so that provenance would be silently dropped.
    # This row therefore preserves the audit chain packet -> report draft -> report plan.
    #
    # It stores **no report prose**: no final client-facing language, no raw note/packet/evidence/
    # interview text, no generated agent output, no ROI figure, no client-facing approval, and no
    # capsule/AgentNet payload. ``decision_scope`` is fixed at ``internal_report_review_packet`` and
    # ``audience`` at ``internal``. ``review_status`` / ``lifecycle_status`` stay inside the Phase 9
    # governed vocabulary; the decision-specific axis is the separate ``decision_status`` column.
    #
    # Index naming: the table name is 39 characters, so the convention-derived
    # ``ix_internal_report_review_packet_decisions_<col>`` would reach 78 characters for the longest
    # columns — over MySQL's 64-character identifier limit. Every index therefore uses the short
    # explicit ``ix_irrpd_<col>`` prefix (max 44). See the Phase 38 identifier-length finding in
    # docs/PRODUCTION_PARITY_DB_VALIDATION.md.
    __table_args__ = (
        UniqueConstraint(
            "owner_id",
            "client_id",
            "engagement_id",
            "idempotency_key",
            name="uq_internal_report_review_packet_decisions_idem",
        ),
        Index("ix_irrpd_client_id", "client_id"),
        Index("ix_irrpd_engagement_id", "engagement_id"),
        Index("ix_irrpd_owner_id", "owner_id"),
        Index("ix_irrpd_authorization_scope", "authorization_scope"),
        Index("ix_irrpd_review_status", "review_status"),
        Index("ix_irrpd_lifecycle_status", "lifecycle_status"),
        Index("ix_irrpd_agent_run_id", "agent_run_id"),
        Index("ix_irrpd_packet_id", "internal_report_review_packet_id"),
        Index("ix_irrpd_report_draft_id", "internal_assessment_report_draft_id"),
        Index("ix_irrpd_report_plan_id", "report_plan_id"),
        Index("ix_irrpd_plan_fingerprint", "plan_fingerprint"),
        Index("ix_irrpd_audience", "audience"),
        Index("ix_irrpd_decision_scope", "decision_scope"),
        Index("ix_irrpd_decision_intent", "decision_intent"),
        Index("ix_irrpd_decision_status", "decision_status"),
        Index("ix_irrpd_idempotency_key", "idempotency_key"),
        MYSQL_TABLE_ARGS,
    )
    # id convention: irrpd_<slug>
    id: Mapped[str] = mapped_column(GovernedString(64), primary_key=True)
    client_id: Mapped[Optional[str]] = mapped_column(GovernedString(64))
    engagement_id: Mapped[Optional[str]] = mapped_column(GovernedString(64))
    # Audit chain: packet -> report draft -> report plan (all verified against stored rows).
    internal_report_review_packet_id: Mapped[Optional[str]] = mapped_column(GovernedString(64))
    source_packet_table: Mapped[Optional[str]] = mapped_column(GovernedString(64))
    internal_assessment_report_draft_id: Mapped[Optional[str]] = mapped_column(GovernedString(64))
    source_report_draft_table: Mapped[Optional[str]] = mapped_column(GovernedString(64))
    report_plan_id: Mapped[Optional[str]] = mapped_column(GovernedString(128))
    plan_fingerprint: Mapped[Optional[str]] = mapped_column(GovernedString(64))
    report_draft_payload_fingerprint: Mapped[Optional[str]] = mapped_column(GovernedString(64))
    packet_payload_fingerprint: Mapped[Optional[str]] = mapped_column(GovernedString(64))
    requested_by: Mapped[Optional[str]] = mapped_column(GovernedString(128))
    requester_role: Mapped[Optional[str]] = mapped_column(String(64))
    reviewer_ref: Mapped[Optional[str]] = mapped_column(GovernedString(128))
    # Reviewer selections — short safe labels only, from a closed vocabulary.
    decision_intent: Mapped[Optional[str]] = mapped_column(String(48))
    safe_decision_summary: Mapped[Optional[str]] = mapped_column(String(255))
    requested_followup_actions_json: Mapped[Optional[dict]] = mapped_column(JSON)
    # Decision-specific axis, server-derived from decision_intent. Kept separate so the governed
    # review_status / lifecycle_status axes stay inside the Phase 9 vocabulary.
    decision_status: Mapped[Optional[str]] = mapped_column(String(32))
    decision_scope: Mapped[str] = mapped_column(
        GovernedString(48), default="internal_report_review_packet")
    audience: Mapped[str] = mapped_column(GovernedString(32), default="internal")
    reasons_json: Mapped[Optional[dict]] = mapped_column(JSON)
    warnings_json: Mapped[Optional[dict]] = mapped_column(JSON)
    # Governance / non-approval posture — real columns (never JSON).
    client_facing_approved: Mapped[bool] = mapped_column(Boolean, default=False)
    review_approval_made: Mapped[bool] = mapped_column(Boolean, default=False)
    financial_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    capsule_candidate_ready: Mapped[bool] = mapped_column(Boolean, default=False)
    publication_allowed: Mapped[bool] = mapped_column(Boolean, default=False)
    execution_allowed: Mapped[bool] = mapped_column(Boolean, default=False)
    requires_human_review: Mapped[bool] = mapped_column(Boolean, default=True)
    # Phase 39 controlled-writer fields.
    idempotency_key: Mapped[Optional[str]] = mapped_column(GovernedString(128))
    payload_fingerprint: Mapped[Optional[str]] = mapped_column(GovernedString(64))



class Consultant(Base):
    """A consultant account for the Peak web application (Phase 201).

    Deliberately **not** a governed record: no governance/audit mixins, no client relation, and no
    assignment ACL. Every consultant can reach every client and engagement; ``role`` only gates
    consultant-account administration. ``email`` is stored normalized (trimmed, lower-cased) by
    ``peak.accounts`` and compared byte-exactly. ``password_hash`` is an Argon2id hash — never a
    plaintext password. See docs/PHASE201_CONSULTANT_WEB_SHELL_AUTH.md.
    """

    __tablename__ = "consultants"
    __table_args__ = (
        UniqueConstraint("email", name="uq_consultants_email"),
        CheckConstraint("role IN ('admin', 'consultant')", name="ck_consultants_role"),
        MYSQL_TABLE_ARGS,
    )
    # id convention: cons_<hex>
    id: Mapped[str] = mapped_column(GovernedString(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    email: Mapped[str] = mapped_column(GovernedString(254), nullable=False)
    password_hash: Mapped[str] = mapped_column(GovernedString(255), nullable=False)
    role: Mapped[str] = mapped_column(GovernedString(16), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), nullable=False)


# --- Phase 204: consultant discovery / interview workflow ----------------------------------------
# Written only by the consultant workspace service (peak.persistence.allowlist.
# WORKSPACE_WRITE_COLUMNS). Question definitions are application configuration; sessions, answers
# and observations are internal engagement work records, stamped peak_consultants /
# engagement_authorized at creation. Nothing here is client-facing and there is no delete.


class DiscoveryQuestion(Base):
    """One interview question in the editable question pool (configuration, not client data).

    Deactivated rather than deleted, so historical answers keep their question. An optional branch
    shows this question only when one earlier question's answer ``equals`` / ``not_equals`` a value.
    """

    __tablename__ = "discovery_questions"
    __table_args__ = (
        UniqueConstraint("seed_key", name="uq_discovery_questions_seed_key"),
        CheckConstraint("answer_type IN ('short_text', 'long_text', 'yes_no', 'single_choice')",
                        name="ck_discovery_questions_answer_type"),
        CheckConstraint("branch_operator IS NULL OR branch_operator IN ('equals', 'not_equals')",
                        name="ck_discovery_questions_branch_operator"),
        MYSQL_TABLE_ARGS,
    )
    # id convention: dq_<hex>
    id: Mapped[str] = mapped_column(GovernedString(64), primary_key=True)
    prompt: Mapped[str] = mapped_column(String(1000), nullable=False)
    category: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    answer_type: Mapped[str] = mapped_column(String(16), nullable=False)
    choices: Mapped[Optional[list]] = mapped_column(JSON)  # single_choice options only
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True,
                                         server_default=sa_true())
    branch_question_id: Mapped[Optional[str]] = mapped_column(GovernedString(64))
    branch_operator: Mapped[Optional[str]] = mapped_column(String(16))
    branch_value: Mapped[Optional[str]] = mapped_column(String(255))
    # Set only by tools/init_discovery_questions.py, so initialization is idempotent. A question
    # with a seed_key is canonical (Peak Method, Admin-controlled; Phase 216).
    seed_key: Mapped[Optional[str]] = mapped_column(GovernedString(64))
    # Phase 216: field-use provenance of a consultant-added (supplemental) question. Set at
    # creation and never changed: the engagement it was added in (it is asked only there), and who
    # added it. Rationale and tags say why it was asked. Never set on a canonical question by the
    # seed tool, and never a route to canonical status: promotion is a separate Admin review.
    engagement_id: Mapped[Optional[str]] = mapped_column(GovernedString(64), index=True)
    added_by_consultant_id: Mapped[Optional[str]] = mapped_column(GovernedString(64))
    rationale: Mapped[Optional[str]] = mapped_column(Text)
    domain: Mapped[Optional[str]] = mapped_column(String(128))
    finding_classes: Mapped[Optional[list]] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(),
                                                 onupdate=func.now(), nullable=False)


class DiscoverySession(Base, GovernanceMixin, AuditMixin):
    """One interview during an engagement. The interviewee is a name/title snapshot."""

    __tablename__ = "discovery_sessions"
    __table_args__ = (
        CheckConstraint("status IN ('in_progress', 'completed')", name="ck_discovery_sessions_status"),
        MYSQL_TABLE_ARGS,
    )
    # id convention: dsess_<hex>
    id: Mapped[str] = mapped_column(GovernedString(64), primary_key=True)
    client_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    engagement_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    interviewee_name: Mapped[str] = mapped_column(String(255), nullable=False)
    interviewee_title: Mapped[Optional[str]] = mapped_column(String(255))
    notes: Mapped[Optional[str]] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="in_progress")
    conducted_by_consultant_id: Mapped[str] = mapped_column(GovernedString(64), nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime)


class DiscoveryAnswer(Base, GovernanceMixin, AuditMixin):
    """One answer in a session. The prompt is snapshotted so later question edits keep history."""

    __tablename__ = "discovery_answers"
    __table_args__ = (
        UniqueConstraint("session_id", "question_id", name="uq_discovery_answers_session_question"),
        MYSQL_TABLE_ARGS,
    )
    # id convention: dans_<hex>
    id: Mapped[str] = mapped_column(GovernedString(64), primary_key=True)
    client_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    engagement_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    session_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    question_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    question_prompt_snapshot: Mapped[str] = mapped_column(String(1000), nullable=False)
    answer_text: Mapped[Optional[str]] = mapped_column(Text)


#: Phase 216: what a consultant observation rests on. A description of footing, never a promotion:
#: every basis is still discovery material, not governed evidence (Contract C4).
DISCOVERY_OBSERVATION_BASES = ("testimony", "observed", "document", "measured", "inferred")


class DiscoveryObservation(Base, GovernanceMixin, AuditMixin):
    """A consultant observation, optionally tied to an interview. Internal working note only."""

    __tablename__ = "discovery_observations"
    __table_args__ = (
        CheckConstraint("estimated_effort IS NULL OR estimated_effort IN ('low', 'medium', 'high')",
                        name="ck_discovery_observations_effort"),
        CheckConstraint("estimated_value IS NULL OR estimated_value IN ('low', 'medium', 'high')",
                        name="ck_discovery_observations_value"),
        CheckConstraint("basis IS NULL OR basis IN ('testimony', 'observed', 'document', "
                        "'measured', 'inferred')", name="ck_discovery_observations_basis"),
        MYSQL_TABLE_ARGS,
    )
    # id convention: dobs_<hex>
    id: Mapped[str] = mapped_column(GovernedString(64), primary_key=True)
    client_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    engagement_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    session_id: Mapped[Optional[str]] = mapped_column(GovernedString(64), index=True)
    category: Mapped[Optional[str]] = mapped_column(String(64))
    observation_text: Mapped[str] = mapped_column(Text, nullable=False)
    low_hanging_fruit: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False,
                                                    server_default=sa_false())
    estimated_effort: Mapped[Optional[str]] = mapped_column(String(8))
    estimated_value: Mapped[Optional[str]] = mapped_column(String(8))
    recorded_by_consultant_id: Mapped[str] = mapped_column(GovernedString(64), nullable=False)
    # Phase 216: the question that prompted this observation (a ``discovery_questions.id``), and
    # what the observation rests on (``DISCOVERY_OBSERVATION_BASES``). Both optional. Neither makes
    # the observation evidence (Contract C4); they make its origin and footing readable.
    question_id: Mapped[Optional[str]] = mapped_column(GovernedString(64), index=True)
    basis: Mapped[Optional[str]] = mapped_column(String(16))


# --- Phase 212: artifact identity and immutable artifact versions -------------------------------
#
# docs/ARTIFACT_LIFECYCLE.md is the authority. An artifact is the logical milestone output of one
# engagement phase; an artifact version is an immutable snapshot of its canonical business content.
# Written only by ``peak.workspace.artifacts`` (create actions only — no update, no delete). Both
# tables refuse ORM updates and deletes outright (listeners below); in production the runtime role
# holds only SELECT and INSERT on them.

#: The ARTIFACT_LIFECYCLE.md §4 version states. ``version_status`` records the state a version was
#: created in, always ``versioned``; it is never updated. The current state is derived (Phase 213,
#: ``peak.workspace.approvals``): approvals, rejections and release from their append-only records,
#: and ``superseded`` from a newer version's ``supersedes_version_id``. Approval and release apply
#: to a version's release packages.
ARTIFACT_VERSION_STATUSES = ("versioned", "lead_approved", "final_approved", "released",
                             "superseded", "rejected")

#: Canonical content can exceed MySQL TEXT's 64 KB, so it is LONGTEXT there.
_LongText = Text().with_variant(mysql.LONGTEXT(), "mysql", "mariadb")


class Artifact(Base, GovernanceMixin, AuditMixin):
    """The stable identity of one logical engagement artifact (e.g. a final report)."""

    __tablename__ = "artifacts"
    __table_args__ = MYSQL_TABLE_ARGS
    # id convention: art_<hex>
    id: Mapped[str] = mapped_column(GovernedString(64), primary_key=True)
    client_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    engagement_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    artifact_type: Mapped[str] = mapped_column(String(48), index=True, nullable=False)
    # Snapshot of the engagement's ``current_phase`` when the artifact was created. There is no
    # engagement-phase entity; this label is the consulting stage (AL1), not a repo phase.
    engagement_phase_label: Mapped[Optional[str]] = mapped_column(String(128))
    created_by_consultant_id: Mapped[str] = mapped_column(GovernedString(64), nullable=False)


class ArtifactVersion(Base, GovernanceMixin, AuditMixin):
    """One immutable snapshot of an artifact's canonical business content. Internal only."""

    __tablename__ = "artifact_versions"
    __table_args__ = (
        UniqueConstraint("artifact_id", "version_number", name="uq_artifact_versions_number"),
        # A version is superseded by at most one later version: the history stays a single line.
        UniqueConstraint("supersedes_version_id", name="uq_artifact_versions_supersedes"),
        CheckConstraint("version_status IN ('versioned', 'lead_approved', 'final_approved', "
                        "'released', 'superseded', 'rejected')",
                        name="ck_artifact_versions_status"),
        CheckConstraint("version_number >= 1", name="ck_artifact_versions_number"),
        MYSQL_TABLE_ARGS,
    )
    # id convention: artv_<hex>
    id: Mapped[str] = mapped_column(GovernedString(64), primary_key=True)
    artifact_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    client_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    engagement_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    # Internal sequence within the artifact. Never shown to a client (AL36).
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    # Names the canonical serialization, so a later reader knows how the hash was produced.
    content_format: Mapped[str] = mapped_column(String(64), nullable=False)
    # The canonical JSON text, stored exactly as hashed.
    content_canonical: Mapped[str] = mapped_column(_LongText, nullable=False)
    # sha256 hex of ``content_canonical`` (UTF-8).
    content_hash: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    supersedes_version_id: Mapped[Optional[str]] = mapped_column(GovernedString(64))
    version_status: Mapped[str] = mapped_column(String(24), nullable=False, default="versioned",
                                                server_default="versioned")
    created_by_consultant_id: Mapped[str] = mapped_column(GovernedString(64), nullable=False)
    # Which composer produced the content and which working-state records it referenced.
    source_references: Mapped[Optional[dict]] = mapped_column(JSON)


# --- Phase 213: release packages, renditions, two-stage approval, release ------------------------
#
# Approval applies to a release package: one immutable artifact version bound to the exact
# client-facing renditions proposed for release (ARTIFACT_LIFECYCLE.md §9A). Every table here is an
# append-only record; lifecycle state is derived from them and ``artifact_versions`` is never
# updated. Written only by ``peak.workspace.approvals`` (create actions only); the same listeners
# refuse ORM updates and deletes, and in production the runtime role holds only SELECT and INSERT.

ARTIFACT_APPROVAL_LEVELS = ("lead_consultant", "final_approver")
ARTIFACT_APPROVAL_DECISIONS = ("approved", "rejected")
ARTIFACT_RENDITION_TYPES = ("web", "docx")

#: Renditions are stored bytes and can exceed MySQL BLOB's 64 KB, so they are LONGBLOB there.
_LongBlob = LargeBinary().with_variant(mysql.LONGBLOB(), "mysql", "mariadb")


class ArtifactReleasePackage(Base, GovernanceMixin, AuditMixin):
    """One version bound to the exact renditions proposed for release. What humans approve."""

    __tablename__ = "artifact_release_packages"
    __table_args__ = (
        UniqueConstraint("artifact_id", "package_number", name="uq_artifact_packages_number"),
        # A package is superseded by at most one later package: the history stays a single line.
        UniqueConstraint("supersedes_package_id", name="uq_artifact_packages_supersedes"),
        CheckConstraint("package_number >= 1", name="ck_artifact_packages_number"),
        MYSQL_TABLE_ARGS,
    )
    # id convention: artpkg_<hex>
    id: Mapped[str] = mapped_column(GovernedString(64), primary_key=True)
    artifact_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    artifact_version_id: Mapped[str] = mapped_column(GovernedString(64), index=True,
                                                     nullable=False)
    client_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    engagement_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    # Internal sequence within the artifact. Never shown to a client (AL36, AL49).
    package_number: Mapped[int] = mapped_column(Integer, nullable=False)
    # The version's canonical content hash, and sha256 over it and every rendition hash.
    content_hash: Mapped[str] = mapped_column(GovernedString(64), nullable=False)
    package_hash: Mapped[str] = mapped_column(GovernedString(64), nullable=False)
    supersedes_package_id: Mapped[Optional[str]] = mapped_column(GovernedString(64))
    created_by_consultant_id: Mapped[str] = mapped_column(GovernedString(64), nullable=False)


class ArtifactRendition(Base, GovernanceMixin, AuditMixin):
    """The exact rendered bytes of one rendition of a package. Stored, never regenerated."""

    __tablename__ = "artifact_renditions"
    __table_args__ = (
        UniqueConstraint("release_package_id", "rendition_type",
                         name="uq_artifact_renditions_type"),
        CheckConstraint("rendition_type IN ('web', 'docx')", name="ck_artifact_renditions_type"),
        MYSQL_TABLE_ARGS,
    )
    # id convention: artrnd_<hex>
    id: Mapped[str] = mapped_column(GovernedString(64), primary_key=True)
    artifact_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    artifact_version_id: Mapped[str] = mapped_column(GovernedString(64), index=True,
                                                     nullable=False)
    client_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    engagement_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    release_package_id: Mapped[str] = mapped_column(GovernedString(64), nullable=False)
    rendition_type: Mapped[str] = mapped_column(String(16), nullable=False)
    media_type: Mapped[str] = mapped_column(String(128), nullable=False)
    # The renderer that produced the bytes, e.g. ``peak.reports.final_report_docx``.
    rendered_by: Mapped[str] = mapped_column(String(128), nullable=False)
    file_name: Mapped[Optional[str]] = mapped_column(String(255))
    byte_length: Mapped[int] = mapped_column(Integer, nullable=False)
    content_bytes: Mapped[bytes] = mapped_column(_LongBlob, nullable=False)
    # sha256 hex of ``content_bytes``.
    rendition_hash: Mapped[str] = mapped_column(GovernedString(64), nullable=False)


class ArtifactApproval(Base, GovernanceMixin, AuditMixin):
    """One approval-level decision on one release package, bound to the hashes the approver saw."""

    __tablename__ = "artifact_approvals"
    __table_args__ = (
        # Each level is decided once per package: an approval cannot be repeated or reversed, and a
        # rejection is final for that package (a revision is a new package, AL45).
        UniqueConstraint("release_package_id", "approval_level",
                         name="uq_artifact_approvals_level"),
        CheckConstraint("approval_level IN ('lead_consultant', 'final_approver')",
                        name="ck_artifact_approvals_level"),
        CheckConstraint("decision IN ('approved', 'rejected')",
                        name="ck_artifact_approvals_decision"),
        CheckConstraint("reviewed_rendition_type IN ('web', 'docx')",
                        name="ck_artifact_approvals_reviewed"),
        MYSQL_TABLE_ARGS,
    )
    # id convention: artappr_<hex>
    id: Mapped[str] = mapped_column(GovernedString(64), primary_key=True)
    artifact_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    artifact_version_id: Mapped[str] = mapped_column(GovernedString(64), index=True,
                                                     nullable=False)
    release_package_id: Mapped[str] = mapped_column(GovernedString(64), index=True,
                                                    nullable=False)
    client_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    engagement_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    approval_level: Mapped[str] = mapped_column(String(24), nullable=False)
    decision: Mapped[str] = mapped_column(String(16), nullable=False)
    approver_consultant_id: Mapped[str] = mapped_column(GovernedString(64), nullable=False)
    content_hash: Mapped[str] = mapped_column(GovernedString(64), nullable=False)
    package_hash: Mapped[str] = mapped_column(GovernedString(64), nullable=False)
    # Which client-facing rendition the human reviewed (AL51). The decision is still on the package.
    reviewed_rendition_type: Mapped[str] = mapped_column(String(16), nullable=False)
    decision_note: Mapped[Optional[str]] = mapped_column(Text)
    # Final decisions only: the designation the Final Approver acted under.
    designation_id: Mapped[Optional[str]] = mapped_column(GovernedString(64))


class ArtifactFinalApproverDesignation(Base, GovernanceMixin, AuditMixin):
    """Who is designated Final Approver of one package. Reassignment supersedes, never overwrites."""

    __tablename__ = "artifact_final_approver_designations"
    __table_args__ = (
        UniqueConstraint("release_package_id", "designation_number",
                         name="uq_artifact_designations_number"),
        UniqueConstraint("supersedes_designation_id", name="uq_artifact_designations_supersedes"),
        CheckConstraint("designation_number >= 1", name="ck_artifact_designations_number"),
        MYSQL_TABLE_ARGS,
    )
    # id convention: artdsg_<hex>
    id: Mapped[str] = mapped_column(GovernedString(64), primary_key=True)
    artifact_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    artifact_version_id: Mapped[str] = mapped_column(GovernedString(64), index=True,
                                                     nullable=False)
    release_package_id: Mapped[str] = mapped_column(GovernedString(64), index=True,
                                                    nullable=False)
    client_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    engagement_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    designation_number: Mapped[int] = mapped_column(Integer, nullable=False)
    designated_consultant_id: Mapped[str] = mapped_column(GovernedString(64), nullable=False)
    designated_by_consultant_id: Mapped[str] = mapped_column(GovernedString(64), nullable=False)
    supersedes_designation_id: Mapped[Optional[str]] = mapped_column(GovernedString(64))


class ArtifactRelease(Base, GovernanceMixin, AuditMixin):
    """The release of one package (AL26, AL46): who, when, and the approvals and hashes it rested on."""

    __tablename__ = "artifact_releases"
    __table_args__ = (
        UniqueConstraint("release_package_id", name="uq_artifact_releases_package"),
        MYSQL_TABLE_ARGS,
    )
    # id convention: artrel_<hex>
    id: Mapped[str] = mapped_column(GovernedString(64), primary_key=True)
    artifact_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    artifact_version_id: Mapped[str] = mapped_column(GovernedString(64), index=True,
                                                     nullable=False)
    release_package_id: Mapped[str] = mapped_column(GovernedString(64), nullable=False)
    client_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    engagement_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    released_by_consultant_id: Mapped[str] = mapped_column(GovernedString(64), nullable=False)
    content_hash: Mapped[str] = mapped_column(GovernedString(64), nullable=False)
    package_hash: Mapped[str] = mapped_column(GovernedString(64), nullable=False)
    lead_approval_id: Mapped[str] = mapped_column(GovernedString(64), nullable=False)
    final_approval_id: Mapped[str] = mapped_column(GovernedString(64), nullable=False)


#: Every artifact-lifecycle model: insert-only.
_IMMUTABLE_ARTIFACT_MODELS = (Artifact, ArtifactVersion, ArtifactReleasePackage,
                              ArtifactRendition, ArtifactApproval,
                              ArtifactFinalApproverDesignation, ArtifactRelease)


def _refuse_artifact_change(mapper, connection, target):
    raise PermissionError(f"{target.__tablename__} rows are immutable: no update or delete.")


for _model in _IMMUTABLE_ARTIFACT_MODELS:
    event.listen(_model, "before_update", _refuse_artifact_change)
    event.listen(_model, "before_delete", _refuse_artifact_change)


@event.listens_for(Session, "do_orm_execute")
def _refuse_bulk_artifact_change(state):
    """Also refuse ``session.execute(update(...))`` / ``delete(...)`` aimed at artifact tables."""
    if (state.is_update or state.is_delete) and any(
            m.class_ in _IMMUTABLE_ARTIFACT_MODELS for m in state.all_mappers):
        raise PermissionError("artifact rows are immutable: no update or delete.")


# --- Phase 217: engagement roadmap, engagement phases, guided work plans -------------------------
#
# docs/PHASE217_ENGAGEMENT_ROADMAP_WORK_PLAN.md is the record. A roadmap item is advisory: proposed
# future consulting work derived from discovery. An engagement phase is one separately authorized,
# sellable unit of consulting work (the "Engagement Phase" of Contract C9 / ARTIFACT_LIFECYCLE AL1,
# as a record). Its guided work plan is its ordered tasks; the consultant records what actually
# happened as task records. Written only by ``peak.workspace.engagement_phases``. Every framing
# field stays inside the advisory boundary (Contract C21, docs/ADVISORY_ENGAGEMENT_BOUNDARY.md).

#: Roadmap item lifecycle. ``proposed`` is a suggestion; ``accepted`` means the client wants this
#: phase proposed to them, not that it is authorized. ``superseded`` is set only by a revision.
ROADMAP_ITEM_STATUSES = ("proposed", "accepted", "deferred", "declined", "superseded")
#: Who framed a roadmap item or a task. ``peak_method`` is a deterministic Peak Method template;
#: ``si_suggested`` is reserved for a synthesis proposal and always enters as a suggestion.
WORK_ORIGINS = ("peak_method", "consultant", "si_suggested")
#: Engagement phase lifecycle. ``planned`` is scoped but not authorized; work is recorded only once
#: ``authorized``; ``completed`` is set only when the deterministic readiness check passes.
ENGAGEMENT_PHASE_STATUSES = ("planned", "authorized", "completed")
ENGAGEMENT_PHASE_ORIGINS = ("roadmap_item", "manual")
#: Task states. ``suggested`` is not part of the plan until a consultant accepts it.
PHASE_TASK_STATUSES = ("suggested", "open", "in_progress", "completed", "not_applicable")
#: What a consultant may record against a task. The media kinds are reserved for future evidence
#: capture (iPad photos included); the service refuses them until storage exists.
PHASE_TASK_RECORD_KINDS = ("note", "interview_response", "measurement", "mismatch", "photo",
                           "document_photo", "document")


def _in(column: str, values) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


class RoadmapItem(Base, GovernanceMixin, AuditMixin):
    """One proposed future phase of consulting work. Advisory; never authorized work by itself.

    Framing is fixed at creation: a revision is a new item that supersedes this one, so a roadmap
    is never silently rewritten. Only the lifecycle columns change.
    """

    __tablename__ = "roadmap_items"
    __table_args__ = (
        UniqueConstraint("supersedes_item_id", name="uq_roadmap_items_supersedes"),
        CheckConstraint(_in("status", ROADMAP_ITEM_STATUSES), name="ck_roadmap_items_status"),
        CheckConstraint(_in("origin", WORK_ORIGINS), name="ck_roadmap_items_origin"),
        CheckConstraint("sequence >= 1", name="ck_roadmap_items_sequence"),
        MYSQL_TABLE_ARGS,
    )
    # id convention: rmi_<hex>
    id: Mapped[str] = mapped_column(GovernedString(64), primary_key=True)
    client_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    engagement_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    problem_framing: Mapped[str] = mapped_column(Text, nullable=False)
    rationale: Mapped[str] = mapped_column(Text, nullable=False)
    expected_outcome: Mapped[str] = mapped_column(Text, nullable=False)
    # The discovery observations (``discovery_observations.id``) this item rests on, as a list.
    source_observation_ids: Mapped[Optional[list]] = mapped_column(JSON)
    origin: Mapped[str] = mapped_column(String(16), nullable=False)
    # The Peak Method phase template, when ``origin`` is ``peak_method``.
    template_key: Mapped[Optional[str]] = mapped_column(GovernedString(64))
    method_version: Mapped[Optional[str]] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="proposed")
    status_note: Mapped[Optional[str]] = mapped_column(Text)
    supersedes_item_id: Mapped[Optional[str]] = mapped_column(GovernedString(64))
    created_by_consultant_id: Mapped[str] = mapped_column(GovernedString(64), nullable=False)
    decided_by_consultant_id: Mapped[Optional[str]] = mapped_column(GovernedString(64))
    decided_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    # Phase 229: the exact consultant recommendation revision
    # (``consultant_recommendation_revisions.id``) this item was proposed from, if any. Fixed at
    # creation. Whether it is still the recommendation in current use is derived, never stored.
    source_recommendation_revision_id: Mapped[Optional[str]] = mapped_column(GovernedString(64),
                                                                             index=True)


class EngagementPhase(Base, GovernanceMixin, AuditMixin):
    """One separately authorized unit of consulting work. Its tasks are its guided work plan.

    A future proposal or final-report artifact binds to a phase through the artifact, not here.
    Authorization is a recorded human act; nothing derives it.
    """

    __tablename__ = "engagement_phases"
    __table_args__ = (
        # A roadmap item becomes at most one phase.
        UniqueConstraint("roadmap_item_id", name="uq_engagement_phases_roadmap_item"),
        CheckConstraint(_in("status", ENGAGEMENT_PHASE_STATUSES),
                        name="ck_engagement_phases_status"),
        CheckConstraint(_in("origin", ENGAGEMENT_PHASE_ORIGINS),
                        name="ck_engagement_phases_origin"),
        MYSQL_TABLE_ARGS,
    )
    # id convention: ephase_<hex>
    id: Mapped[str] = mapped_column(GovernedString(64), primary_key=True)
    client_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    engagement_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    origin: Mapped[str] = mapped_column(String(16), nullable=False)
    roadmap_item_id: Mapped[Optional[str]] = mapped_column(GovernedString(64))
    # Why a manually created phase exists (required when ``origin`` is ``manual``).
    origin_note: Mapped[Optional[str]] = mapped_column(Text)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    scope_summary: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="planned")
    created_by_consultant_id: Mapped[str] = mapped_column(GovernedString(64), nullable=False)
    # What the client agreed to and where it is recorded (e.g. a signed proposal), as told by the
    # authorizing consultant. A structured proposal/fee binding is later work.
    authorization_basis: Mapped[Optional[str]] = mapped_column(Text)
    authorization_reference: Mapped[Optional[str]] = mapped_column(String(255))
    authorized_by_consultant_id: Mapped[Optional[str]] = mapped_column(GovernedString(64))
    authorized_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    completed_by_consultant_id: Mapped[Optional[str]] = mapped_column(GovernedString(64))
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime)


class PhaseTask(Base, GovernanceMixin, AuditMixin):
    """One ordered step of a phase's guided work plan: what to do, observe, ask and record."""

    __tablename__ = "phase_tasks"
    __table_args__ = (
        UniqueConstraint("phase_id", "sequence", name="uq_phase_tasks_sequence"),
        CheckConstraint(_in("status", PHASE_TASK_STATUSES), name="ck_phase_tasks_status"),
        CheckConstraint(_in("origin", WORK_ORIGINS), name="ck_phase_tasks_origin"),
        CheckConstraint("condition_record_kind IS NULL OR "
                        + _in("condition_record_kind", PHASE_TASK_RECORD_KINDS),
                        name="ck_phase_tasks_condition_kind"),
        CheckConstraint("sequence >= 1", name="ck_phase_tasks_sequence"),
        MYSQL_TABLE_ARGS,
    )
    # id convention: ptask_<hex>
    id: Mapped[str] = mapped_column(GovernedString(64), primary_key=True)
    client_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    engagement_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    phase_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    instructions: Mapped[str] = mapped_column(Text, nullable=False)
    why_it_matters: Mapped[Optional[str]] = mapped_column(Text)
    what_to_observe: Mapped[Optional[str]] = mapped_column(Text)
    # Lists: record kinds that would help, and questions to ask.
    suggested_evidence: Mapped[Optional[list]] = mapped_column(JSON)
    follow_up_questions: Mapped[Optional[list]] = mapped_column(JSON)
    expected_result: Mapped[Optional[str]] = mapped_column(Text)
    required: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True,
                                           server_default=sa_true())
    # Completing the task needs at least one record against it.
    requires_record: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False,
                                                  server_default=sa_false())
    # Task ids (same phase) that must be resolved first.
    depends_on_task_ids: Mapped[Optional[list]] = mapped_column(JSON)
    # Conditional follow-up: the task applies only if this earlier task has a record of this kind.
    condition_task_id: Mapped[Optional[str]] = mapped_column(GovernedString(64))
    condition_record_kind: Mapped[Optional[str]] = mapped_column(String(24))
    origin: Mapped[str] = mapped_column(String(16), nullable=False)
    template_key: Mapped[Optional[str]] = mapped_column(GovernedString(64))
    inclusion_reason: Mapped[Optional[str]] = mapped_column(Text)
    # True when the task joined the plan after the phase was authorized: visible scope change.
    added_after_authorization: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False,
                                                            server_default=sa_false())
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="open")
    consultant_notes: Mapped[Optional[str]] = mapped_column(Text)
    result_summary: Mapped[Optional[str]] = mapped_column(Text)
    not_applicable_reason: Mapped[Optional[str]] = mapped_column(Text)
    created_by_consultant_id: Mapped[str] = mapped_column(GovernedString(64), nullable=False)
    completed_by_consultant_id: Mapped[Optional[str]] = mapped_column(GovernedString(64))
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime)


class PhaseTaskRecord(Base, GovernanceMixin, AuditMixin):
    """What the consultant recorded while doing a task. Insert-only; a correction supersedes.

    Consultant working material, not governed evidence (Contract C4 applies in the same way).
    """

    __tablename__ = "phase_task_records"
    __table_args__ = (
        UniqueConstraint("supersedes_record_id", name="uq_phase_task_records_supersedes"),
        CheckConstraint(_in("record_kind", PHASE_TASK_RECORD_KINDS),
                        name="ck_phase_task_records_kind"),
        CheckConstraint("basis IS NULL OR " + _in("basis", DISCOVERY_OBSERVATION_BASES),
                        name="ck_phase_task_records_basis"),
        MYSQL_TABLE_ARGS,
    )
    # id convention: ptrec_<hex>
    id: Mapped[str] = mapped_column(GovernedString(64), primary_key=True)
    client_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    engagement_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    phase_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    task_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    record_kind: Mapped[str] = mapped_column(String(24), nullable=False)
    record_text: Mapped[str] = mapped_column(Text, nullable=False)
    # Kind-specific fields (e.g. a mismatch's reference, expected, observed, resolution).
    structured: Mapped[Optional[dict]] = mapped_column(JSON)
    basis: Mapped[Optional[str]] = mapped_column(String(16))
    supersedes_record_id: Mapped[Optional[str]] = mapped_column(GovernedString(64))
    recorded_by_consultant_id: Mapped[str] = mapped_column(GovernedString(64), nullable=False)


def _refuse_task_record_change(mapper, connection, target):
    raise PermissionError("phase_task_records rows are immutable: no update or delete.")


event.listen(PhaseTaskRecord, "before_update", _refuse_task_record_change)
event.listen(PhaseTaskRecord, "before_delete", _refuse_task_record_change)


@event.listens_for(Session, "do_orm_execute")
def _refuse_bulk_task_record_change(state):
    if (state.is_update or state.is_delete) and any(
            m.class_ is PhaseTaskRecord for m in state.all_mappers):
        raise PermissionError("phase_task_records rows are immutable: no update or delete.")


# --- Phase 220: guided evidence capture -----------------------------------------------------------
#
# docs/PHASE220_GUIDED_EVIDENCE_CAPTURE.md is the record. A photo or document photo the consultant
# captured while doing a task. Field evidence material only: never an observation, a finding, a
# recommendation or governed assessment evidence (``evidence_references`` is a separate chain), and
# its content is never read or interpreted. Original bytes live in object storage under
# ``storage_key``; this row holds metadata, linkage and provenance. Written only by
# ``peak.workspace.phase_evidence``.

#: What the consultant says the capture is. A document photo is a photo of a paper document.
PHASE_TASK_EVIDENCE_KINDS = ("photo", "document_photo")
#: Media types accepted, decided from the file's own bytes (never its name or declared type).
PHASE_TASK_EVIDENCE_MEDIA_TYPES = ("image/jpeg", "image/png", "image/heic", "image/heif")
#: Where the original bytes are kept (``peak.workspace.evidence_storage``).
PHASE_TASK_EVIDENCE_STORAGE_BACKENDS = ("filesystem", "r2")


class PhaseTaskEvidence(Base, GovernanceMixin, AuditMixin):
    """One captured photo or document photo for a task. Insert-only; a replacement supersedes.

    Optionally linked to one task record of the same task, when it supports that record.
    """

    __tablename__ = "phase_task_evidence"
    __table_args__ = (
        UniqueConstraint("supersedes_evidence_id", name="uq_phase_task_evidence_supersedes"),
        UniqueConstraint("storage_key", name="uq_phase_task_evidence_storage_key"),
        CheckConstraint(_in("evidence_kind", PHASE_TASK_EVIDENCE_KINDS),
                        name="ck_phase_task_evidence_kind"),
        CheckConstraint(_in("media_type", PHASE_TASK_EVIDENCE_MEDIA_TYPES),
                        name="ck_phase_task_evidence_media_type"),
        CheckConstraint(_in("storage_backend", PHASE_TASK_EVIDENCE_STORAGE_BACKENDS),
                        name="ck_phase_task_evidence_storage_backend"),
        CheckConstraint("byte_length > 0", name="ck_phase_task_evidence_byte_length"),
        MYSQL_TABLE_ARGS,
    )
    # id convention: ptevd_<hex>
    id: Mapped[str] = mapped_column(GovernedString(64), primary_key=True)
    client_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    engagement_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    phase_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    task_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    task_record_id: Mapped[Optional[str]] = mapped_column(GovernedString(64), index=True)
    evidence_kind: Mapped[str] = mapped_column(String(24), nullable=False)
    caption: Mapped[Optional[str]] = mapped_column(Text)
    media_type: Mapped[str] = mapped_column(String(64), nullable=False)
    byte_length: Mapped[int] = mapped_column(Integer, nullable=False)
    # sha256 hex of the original bytes, computed by the API on receipt.
    content_hash: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    storage_backend: Mapped[str] = mapped_column(String(16), nullable=False)
    # Server-generated object key; never derived from anything the browser sent.
    storage_key: Mapped[str] = mapped_column(GovernedString(255), nullable=False)
    # The file name the device sent, kept for provenance only and never shown or used as a path.
    file_name: Mapped[Optional[str]] = mapped_column(String(255))
    supersedes_evidence_id: Mapped[Optional[str]] = mapped_column(GovernedString(64))
    uploaded_by_consultant_id: Mapped[str] = mapped_column(GovernedString(64), nullable=False)


def _refuse_task_evidence_change(mapper, connection, target):
    raise PermissionError("phase_task_evidence rows are immutable: no update or delete.")


event.listen(PhaseTaskEvidence, "before_update", _refuse_task_evidence_change)
event.listen(PhaseTaskEvidence, "before_delete", _refuse_task_evidence_change)


@event.listens_for(Session, "do_orm_execute")
def _refuse_bulk_task_evidence_change(state):
    if (state.is_update or state.is_delete) and any(
            m.class_ is PhaseTaskEvidence for m in state.all_mappers):
        raise PermissionError("phase_task_evidence rows are immutable: no update or delete.")


# --- Phase 221: evidence referencing ----------------------------------------------------------------
#
# docs/PHASE221_EVIDENCE_REFERENCING.md is the record. A consultant's statement that one captured
# item (``phase_task_evidence``) supports one of their observations (``discovery_observations``) in
# the same engagement. The observation stays the consultant's own words and discovery material; the
# link creates no finding, recommendation or governed evidence and changes no readiness. Insert-only:
# a link names the exact capture chosen and is never moved to a later replacement. Written only by
# ``peak.workspace.observation_evidence``.


class ObservationEvidenceLink(Base, GovernanceMixin, AuditMixin):
    """One captured item a consultant linked to one of their observations. Insert-only."""

    __tablename__ = "observation_evidence_links"
    __table_args__ = (
        UniqueConstraint("observation_id", "evidence_id", name="uq_observation_evidence_links_pair"),
        MYSQL_TABLE_ARGS,
    )
    # id convention: oevl_<hex>
    id: Mapped[str] = mapped_column(GovernedString(64), primary_key=True)
    client_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    engagement_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    observation_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    evidence_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    linked_by_consultant_id: Mapped[str] = mapped_column(GovernedString(64), nullable=False)


def _refuse_observation_evidence_link_change(mapper, connection, target):
    raise PermissionError("observation_evidence_links rows are immutable: no update or delete.")


event.listen(ObservationEvidenceLink, "before_update", _refuse_observation_evidence_link_change)
event.listen(ObservationEvidenceLink, "before_delete", _refuse_observation_evidence_link_change)


@event.listens_for(Session, "do_orm_execute")
def _refuse_bulk_observation_evidence_link_change(state):
    if (state.is_update or state.is_delete) and any(
            m.class_ is ObservationEvidenceLink for m in state.all_mappers):
        raise PermissionError("observation_evidence_links rows are immutable: no update or delete.")


# --- Phase 222: guided work observations -----------------------------------------------------------
#
# docs/PHASE222_GUIDED_WORK_OBSERVATIONS.md is the record. Where an observation was made: the phase
# task the consultant was doing when they wrote it. The observation itself is an ordinary
# ``discovery_observations`` row (the consultant's own words, edited in place as before); this row
# only records its origin, once, at creation. It creates no finding or recommendation, and changes
# no task status or readiness. Insert-only: an origin is provenance and never moves. Written only by
# ``peak.workspace.task_observations``.


class ObservationTaskOrigin(Base, GovernanceMixin, AuditMixin):
    """The phase task an observation was recorded during. At most one per observation. Insert-only."""

    __tablename__ = "observation_task_origins"
    __table_args__ = (
        UniqueConstraint("observation_id", name="uq_observation_task_origins_observation"),
        MYSQL_TABLE_ARGS,
    )
    # id convention: otor_<hex>
    id: Mapped[str] = mapped_column(GovernedString(64), primary_key=True)
    client_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    engagement_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    observation_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    phase_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    task_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)


def _refuse_observation_task_origin_change(mapper, connection, target):
    raise PermissionError("observation_task_origins rows are immutable: no update or delete.")


event.listen(ObservationTaskOrigin, "before_update", _refuse_observation_task_origin_change)
event.listen(ObservationTaskOrigin, "before_delete", _refuse_observation_task_origin_change)


@event.listens_for(Session, "do_orm_execute")
def _refuse_bulk_observation_task_origin_change(state):
    if (state.is_update or state.is_delete) and any(
            m.class_ is ObservationTaskOrigin for m in state.all_mappers):
        raise PermissionError("observation_task_origins rows are immutable: no update or delete.")


# --- Phase 226: Lead review of an observation ------------------------------------------------------
#
# docs/PHASE226_OBSERVATION_LEAD_REVIEW.md is the record. The engagement's Lead Consultant's decision
# on one ``discovery_observations`` row, exactly as it was worded when reviewed: approve it for
# internal reliance as an operational finding at a stated reliability, or decline. The observation is
# never changed; a newer, higher-numbered review supersedes the current one, and earlier ones stay. A review
# creates no finding, recommendation or report content: recommendation eligibility is derived from it
# on each read (``peak.reports.discovery_assessment``). Insert-only. Written only by
# ``peak.workspace.observation_reviews``.

#: Mirrors the Phase 117 reliability vocabulary on evidence references.
OBSERVATION_LEAD_REVIEW_DECISIONS = ("approve_internal", "decline")
OBSERVATION_LEAD_REVIEW_RELIABILITY = ("low", "medium", "high")


class ObservationLeadReview(Base, GovernanceMixin, AuditMixin):
    """The Lead's review of one observation as worded at that moment. Insert-only."""

    __tablename__ = "observation_lead_reviews"
    __table_args__ = (
        CheckConstraint("decision IN ('approve_internal', 'decline')",
                        name="ck_observation_lead_reviews_decision"),
        CheckConstraint("(decision = 'approve_internal' AND reliability IN ('low', 'medium', "
                        "'high')) OR (decision = 'decline' AND reliability IS NULL)",
                        name="ck_observation_lead_reviews_reliability"),
        CheckConstraint("review_number >= 1", name="ck_observation_lead_reviews_number"),
        UniqueConstraint("observation_id", "review_number", name="uq_observation_lead_reviews_number"),
        MYSQL_TABLE_ARGS,
    )
    # id convention: olr_<hex>
    id: Mapped[str] = mapped_column(GovernedString(64), primary_key=True)
    client_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    engagement_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    observation_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    reviewer_consultant_id: Mapped[str] = mapped_column(GovernedString(64), nullable=False)
    decision: Mapped[str] = mapped_column(String(24), nullable=False)
    reliability: Mapped[Optional[str]] = mapped_column(String(8))
    # The observation text the Lead was shown, exactly. A later edit leaves the review behind.
    reviewed_statement: Mapped[str] = mapped_column(Text, nullable=False)
    # 1, 2, 3 per observation. The highest is the current review; the unique pair means two Leads
    # acting at once cannot both become current.
    review_number: Mapped[int] = mapped_column(Integer, nullable=False)


def _refuse_observation_lead_review_change(mapper, connection, target):
    raise PermissionError("observation_lead_reviews rows are immutable: no update or delete.")


event.listen(ObservationLeadReview, "before_update", _refuse_observation_lead_review_change)
event.listen(ObservationLeadReview, "before_delete", _refuse_observation_lead_review_change)


@event.listens_for(Session, "do_orm_execute")
def _refuse_bulk_observation_lead_review_change(state):
    if (state.is_update or state.is_delete) and any(
            m.class_ is ObservationLeadReview for m in state.all_mappers):
        raise PermissionError("observation_lead_reviews rows are immutable: no update or delete.")


#: Phase 228: what a consultant-authored recommendation revision rests on, and what it does.
RECOMMENDATION_SUBJECT_KINDS = ("evidence", "observation")
RECOMMENDATION_REVISION_ACTIONS = ("author", "withdraw")


class ConsultantRecommendationRevision(Base, GovernanceMixin, AuditMixin):
    """A consultant's own recommendation for one eligible finding, or its withdrawal. Insert-only.

    Phase 228. The finding is named by its stable subject: the evidence it cites or the observation
    it quotes. ``supporting_statement`` and ``support_provenance`` are what the consultant wrote
    against; a revision applies only while the finding still has exactly that support.
    """

    __tablename__ = "consultant_recommendation_revisions"
    __table_args__ = (
        CheckConstraint("subject_kind IN ('evidence', 'observation')",
                        name="ck_consultant_recommendation_revisions_kind"),
        CheckConstraint("(action = 'author' AND recommendation_text IS NOT NULL) OR "
                        "(action = 'withdraw' AND recommendation_text IS NULL)",
                        name="ck_consultant_recommendation_revisions_action"),
        CheckConstraint("revision_number >= 1",
                        name="ck_consultant_recommendation_revisions_number"),
        UniqueConstraint("engagement_id", "subject_kind", "subject_id", "revision_number",
                         name="uq_consultant_recommendation_revisions_number"),
        MYSQL_TABLE_ARGS,
    )
    # id convention: crr_<hex>
    id: Mapped[str] = mapped_column(GovernedString(64), primary_key=True)
    client_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    engagement_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    subject_kind: Mapped[str] = mapped_column(String(16), nullable=False)
    subject_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    # 1, 2, 3 per subject in the engagement. The highest is current; the unique key means two
    # consultants acting at once cannot both become current.
    revision_number: Mapped[int] = mapped_column(Integer, nullable=False)
    action: Mapped[str] = mapped_column(String(16), nullable=False)
    # The consultant's words, exactly as submitted. Null for a withdrawal.
    recommendation_text: Mapped[Optional[str]] = mapped_column(Text)
    # The finding statement the consultant was shown, exactly, and the review provenance behind it.
    supporting_statement: Mapped[str] = mapped_column(Text, nullable=False)
    support_provenance: Mapped[dict] = mapped_column(JSON, nullable=False)
    author_consultant_id: Mapped[str] = mapped_column(GovernedString(64), nullable=False)


def _refuse_consultant_recommendation_change(mapper, connection, target):
    raise PermissionError("consultant_recommendation_revisions rows are immutable: no update or delete.")


event.listen(ConsultantRecommendationRevision, "before_update", _refuse_consultant_recommendation_change)
event.listen(ConsultantRecommendationRevision, "before_delete", _refuse_consultant_recommendation_change)


@event.listens_for(Session, "do_orm_execute")
def _refuse_bulk_consultant_recommendation_change(state):
    if (state.is_update or state.is_delete) and any(
            m.class_ is ConsultantRecommendationRevision for m in state.all_mappers):
        raise PermissionError("consultant_recommendation_revisions rows are immutable: no update or delete.")


# --- Phase 230: a draft proposal's saved working state ------------------------------------------


class ProposalDraft(Base, GovernanceMixin, AuditMixin):
    """One deliberate save of a draft proposal's working state. Insert-only.

    Phase 230. The proposal is an ``artifacts`` row of type ``proposal``; its fixed versions are
    ``artifact_versions`` rows. This row is mutable working state (AL4) made durable by appending:
    the highest ``draft_number`` is the current working draft, and earlier saves stay as history.
    ``draft_content`` is the consultant's framing and the ordered roadmap item ids they selected.
    Whether a selected item is still suitable is derived on read, never stored.
    """

    __tablename__ = "proposal_drafts"
    __table_args__ = (
        CheckConstraint("draft_number >= 1", name="ck_proposal_drafts_number"),
        # Two saves from the same base draft cannot both become current.
        UniqueConstraint("artifact_id", "draft_number", name="uq_proposal_drafts_number"),
        MYSQL_TABLE_ARGS,
    )
    # id convention: pdr_<hex>
    id: Mapped[str] = mapped_column(GovernedString(64), primary_key=True)
    client_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    engagement_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    artifact_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    draft_number: Mapped[int] = mapped_column(Integer, nullable=False)
    draft_content: Mapped[dict] = mapped_column(JSON, nullable=False)
    saved_by_consultant_id: Mapped[str] = mapped_column(GovernedString(64), nullable=False)


def _refuse_proposal_draft_change(mapper, connection, target):
    raise PermissionError("proposal_drafts rows are immutable: no update or delete.")


event.listen(ProposalDraft, "before_update", _refuse_proposal_draft_change)
event.listen(ProposalDraft, "before_delete", _refuse_proposal_draft_change)


@event.listens_for(Session, "do_orm_execute")
def _refuse_bulk_proposal_draft_change(state):
    if (state.is_update or state.is_delete) and any(
            m.class_ is ProposalDraft for m in state.all_mappers):
        raise PermissionError("proposal_drafts rows are immutable: no update or delete.")


# --- Phase 233: a client's acceptance of a released proposal, as recorded by a consultant --------


class ProposalAcceptance(Base, GovernanceMixin, AuditMixin):
    """One deliberate record about a proposal's client acceptance. Insert-only.

    Phase 233. Every row binds the exact released package it concerns: the package, its release,
    the version and both hashes. ``action`` is ``accept`` (the client accepted that released
    proposal), ``correct`` (the current acceptance's details were recorded wrongly) or ``void`` (the
    current acceptance was recorded in error). Records of one proposal are numbered; the highest is
    current and earlier ones stay as history. ``verification_status`` is always
    ``consultant_recorded``: a consultant states what the client did; no signature is verified.
    Acceptance authorizes no work.
    """

    __tablename__ = "proposal_acceptances"
    __table_args__ = (
        CheckConstraint("record_number >= 1", name="ck_proposal_acceptances_number"),
        CheckConstraint("action IN ('accept', 'correct', 'void')",
                        name="ck_proposal_acceptances_action"),
        CheckConstraint(
            "(action = 'void' AND accepted_by_name IS NULL AND accepted_by_capacity IS NULL "
            "AND accepted_on IS NULL AND acceptance_method IS NULL "
            "AND supporting_reference IS NULL) OR "
            "(action <> 'void' AND accepted_by_name IS NOT NULL "
            "AND accepted_by_capacity IS NOT NULL AND accepted_on IS NOT NULL "
            "AND acceptance_method IS NOT NULL AND supporting_reference IS NOT NULL)",
            name="ck_proposal_acceptances_details"),
        CheckConstraint("(action = 'accept' AND reason IS NULL) OR "
                        "(action <> 'accept' AND reason IS NOT NULL)",
                        name="ck_proposal_acceptances_reason"),
        CheckConstraint("acceptance_method IS NULL OR acceptance_method IN "
                        "('signed_agreement', 'email_confirmation', 'written_confirmation')",
                        name="ck_proposal_acceptances_method"),
        CheckConstraint("verification_status = 'consultant_recorded'",
                        name="ck_proposal_acceptances_verification"),
        # Two records made from the same current record cannot both become current.
        UniqueConstraint("artifact_id", "record_number", name="uq_proposal_acceptances_number"),
        MYSQL_TABLE_ARGS,
    )
    # id convention: pacc_<hex>
    id: Mapped[str] = mapped_column(GovernedString(64), primary_key=True)
    client_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    engagement_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    artifact_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    record_number: Mapped[int] = mapped_column(Integer, nullable=False)
    action: Mapped[str] = mapped_column(String(16), nullable=False)
    supersedes_acceptance_id: Mapped[Optional[str]] = mapped_column(GovernedString(64))
    artifact_version_id: Mapped[str] = mapped_column(GovernedString(64), nullable=False)
    release_package_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    release_id: Mapped[str] = mapped_column(GovernedString(64), nullable=False)
    content_hash: Mapped[str] = mapped_column(GovernedString(64), nullable=False)
    package_hash: Mapped[str] = mapped_column(GovernedString(64), nullable=False)
    # Free text written by the consultant (ordinary text: no binary collation, like interviewee_name).
    accepted_by_name: Mapped[Optional[str]] = mapped_column(String(200))
    accepted_by_capacity: Mapped[Optional[str]] = mapped_column(String(200))
    accepted_on = mapped_column(Date)
    acceptance_method: Mapped[Optional[str]] = mapped_column(String(32))
    supporting_reference: Mapped[Optional[str]] = mapped_column(Text)
    reason: Mapped[Optional[str]] = mapped_column(Text)
    verification_status: Mapped[str] = mapped_column(String(32), nullable=False)
    recorded_by_consultant_id: Mapped[str] = mapped_column(GovernedString(64), nullable=False)


def _refuse_proposal_acceptance_change(mapper, connection, target):
    raise PermissionError("proposal_acceptances rows are immutable: no update or delete.")


event.listen(ProposalAcceptance, "before_update", _refuse_proposal_acceptance_change)
event.listen(ProposalAcceptance, "before_delete", _refuse_proposal_acceptance_change)


@event.listens_for(Session, "do_orm_execute")
def _refuse_bulk_proposal_acceptance_change(state):
    if (state.is_update or state.is_delete) and any(
            m.class_ is ProposalAcceptance for m in state.all_mappers):
        raise PermissionError("proposal_acceptances rows are immutable: no update or delete.")


class ProposalWorkAuthorization(Base, GovernanceMixin, AuditMixin):
    """One phase authorized from a client's recorded acceptance of a proposal. Insert-only.

    Phase 234. Binds the exact acceptance record, proposal version, release package and release
    (with both hashes), the roadmap item and the phase. The phase's own authorization is the
    existing ``record_phase_authorization`` update; this row is its proposal provenance. A later
    acceptance correction or void, or a proposal revision, changes nothing here: the record is
    shown for review instead.
    """

    __tablename__ = "proposal_work_authorizations"
    __table_args__ = (
        # A roadmap item, and a phase, are authorized from a proposal at most once.
        UniqueConstraint("roadmap_item_id", name="uq_proposal_work_authorizations_item"),
        UniqueConstraint("phase_id", name="uq_proposal_work_authorizations_phase"),
        MYSQL_TABLE_ARGS,
    )
    # id convention: pwork_<hex>
    id: Mapped[str] = mapped_column(GovernedString(64), primary_key=True)
    client_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    engagement_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    artifact_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    acceptance_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    artifact_version_id: Mapped[str] = mapped_column(GovernedString(64), nullable=False)
    release_package_id: Mapped[str] = mapped_column(GovernedString(64), nullable=False)
    release_id: Mapped[str] = mapped_column(GovernedString(64), nullable=False)
    content_hash: Mapped[str] = mapped_column(GovernedString(64), nullable=False)
    package_hash: Mapped[str] = mapped_column(GovernedString(64), nullable=False)
    roadmap_item_id: Mapped[str] = mapped_column(GovernedString(64), nullable=False)
    phase_id: Mapped[str] = mapped_column(GovernedString(64), nullable=False)
    phase_reused: Mapped[bool] = mapped_column(Boolean, nullable=False)
    authorization_basis: Mapped[str] = mapped_column(Text, nullable=False)
    authorization_reference: Mapped[Optional[str]] = mapped_column(String(255))
    authorized_by_consultant_id: Mapped[str] = mapped_column(GovernedString(64), nullable=False)


def _refuse_proposal_work_authorization_change(mapper, connection, target):
    raise PermissionError("proposal_work_authorizations rows are immutable: no update or delete.")


event.listen(ProposalWorkAuthorization, "before_update", _refuse_proposal_work_authorization_change)
event.listen(ProposalWorkAuthorization, "before_delete", _refuse_proposal_work_authorization_change)


@event.listens_for(Session, "do_orm_execute")
def _refuse_bulk_proposal_work_authorization_change(state):
    if (state.is_update or state.is_delete) and any(
            m.class_ is ProposalWorkAuthorization for m in state.all_mappers):
        raise PermissionError("proposal_work_authorizations rows are immutable: no update or "
                              "delete.")


# --- Phase 236: consultant credentials, account status, recovery and sessions ----------------------
#
# docs/PHASE236_CONSULTANT_PASSWORD_MANAGEMENT_RECOVERY.md is the record. Every table below is
# insert-only: the runtime holds no UPDATE on any of them, and none on ``consultants``. Current
# state is derived from the latest row (by ``sequence_number``, unique per consultant, so two
# concurrent writers cannot both become current). Like ``consultants``, these are account records,
# not governed engagement records: no governance/audit mixins. Written only by ``peak.accounts``.

#: Account lifecycle. A consultant with no status row is ``active`` (every account created before
#: Phase 236). ``pending_activation`` is an invited account that has not set its first password.
ACCOUNT_STATUSES = ("pending_activation", "active", "suspended", "disabled")
#: Why an account status row was written.
ACCOUNT_STATUS_CHANGE_TYPES = ("invited", "activation_completed", "admin_suspended",
                               "admin_disabled", "admin_reinstated")
#: Who acted. ``self_service`` is the consultant (or an anonymous requester for a recovery
#: request); ``operator`` is a migration-credential tool run by hand.
ACCOUNT_ACTOR_TYPES = ("self_service", "admin", "system", "operator")
#: How a credential was established.
CREDENTIAL_SOURCE_TYPES = ("password_change", "password_reset", "activation", "operator_reset")
#: What a recovery token is for. A token is valid for exactly one of these.
RECOVERY_TOKEN_TYPES = ("password_reset", "activation")
#: Terminal recovery outcomes. A request with no outcome row is pending (or, past ``expires_at``,
#: expired even before an ``expired`` row is written).
RECOVERY_OUTCOME_STATES = ("completed", "expired", "revoked", "failed")
RECOVERY_OUTCOME_TYPES = ("redeemed", "expired", "superseded", "admin_revoked",
                          "account_ineligible", "password_changed", "operator_reset",
                          "not_applicable")
SESSION_REVOCATION_TYPES = ("password_changed", "password_reset", "operator_reset",
                            "admin_revoked", "account_suspended", "account_disabled")
#: The audit vocabulary. Never carries a token, password, hash or recovery URL.
ACCOUNT_EVENT_TYPES = (
    "recovery_requested", "recovery_request_refused", "recovery_request_unmatched",
    "token_issued", "token_revoked", "token_expired", "token_redeemed", "token_rejected",
    "recovery_failed", "delivery_failed", "admin_recovery_initiated", "activation_invited",
    "activation_completed", "password_changed", "password_change_refused", "sessions_revoked",
    "account_status_changed", "operator_password_reset",
)


class ConsultantAccountStatusChange(Base):
    """One account-lifecycle status for a consultant. Insert-only; the highest sequence is current."""

    __tablename__ = "consultant_account_status_changes"
    __table_args__ = (
        UniqueConstraint("consultant_id", "sequence_number",
                         name="uq_consultant_account_status_changes_seq"),
        CheckConstraint(_in("account_status", ACCOUNT_STATUSES),
                        name="ck_consultant_account_status_changes_status"),
        CheckConstraint(_in("change_type", ACCOUNT_STATUS_CHANGE_TYPES),
                        name="ck_consultant_account_status_changes_change"),
        CheckConstraint(_in("actor_type", ACCOUNT_ACTOR_TYPES),
                        name="ck_consultant_account_status_changes_actor"),
        CheckConstraint("sequence_number >= 1", name="ck_consultant_account_status_changes_number"),
        MYSQL_TABLE_ARGS,
    )
    # id convention: cas_<hex>
    id: Mapped[str] = mapped_column(GovernedString(64), primary_key=True)
    consultant_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    sequence_number: Mapped[int] = mapped_column(Integer, nullable=False)
    account_status: Mapped[str] = mapped_column(GovernedString(24), nullable=False)
    change_type: Mapped[str] = mapped_column(String(32), nullable=False)
    actor_type: Mapped[str] = mapped_column(String(16), nullable=False)
    actor_consultant_id: Mapped[Optional[str]] = mapped_column(GovernedString(64))
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class ConsultantCredential(Base):
    """One password a consultant established after Phase 236. Insert-only.

    The highest sequence is the current credential; with none, ``consultants.password_hash`` is.
    ``password_hash`` is an Argon2id hash. A recovery request establishes at most one credential.
    """

    __tablename__ = "consultant_credentials"
    __table_args__ = (
        UniqueConstraint("consultant_id", "sequence_number",
                         name="uq_consultant_credentials_seq"),
        UniqueConstraint("recovery_request_id", name="uq_consultant_credentials_request"),
        CheckConstraint(_in("source_type", CREDENTIAL_SOURCE_TYPES),
                        name="ck_consultant_credentials_source"),
        CheckConstraint(_in("actor_type", ACCOUNT_ACTOR_TYPES),
                        name="ck_consultant_credentials_actor"),
        CheckConstraint("sequence_number >= 1", name="ck_consultant_credentials_number"),
        MYSQL_TABLE_ARGS,
    )
    # id convention: ccr_<hex>
    id: Mapped[str] = mapped_column(GovernedString(64), primary_key=True)
    consultant_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    sequence_number: Mapped[int] = mapped_column(Integer, nullable=False)
    password_hash: Mapped[str] = mapped_column(GovernedString(255), nullable=False)
    source_type: Mapped[str] = mapped_column(String(24), nullable=False)
    recovery_request_id: Mapped[Optional[str]] = mapped_column(GovernedString(64))
    actor_type: Mapped[str] = mapped_column(String(16), nullable=False)
    actor_consultant_id: Mapped[Optional[str]] = mapped_column(GovernedString(64))
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class ConsultantRecoveryRequest(Base):
    """One issued recovery token (password reset or activation). Insert-only.

    Only the purpose-bound SHA-256 digest of the token is stored. ``sequence_number`` is shared by
    both token types, so at most one issuance per consultant can win a race.
    """

    __tablename__ = "consultant_recovery_requests"
    __table_args__ = (
        UniqueConstraint("consultant_id", "sequence_number",
                         name="uq_consultant_recovery_requests_seq"),
        UniqueConstraint("token_digest", name="uq_consultant_recovery_requests_digest"),
        CheckConstraint(_in("token_type", RECOVERY_TOKEN_TYPES),
                        name="ck_consultant_recovery_requests_token_type"),
        CheckConstraint(_in("initiator_type", ACCOUNT_ACTOR_TYPES),
                        name="ck_consultant_recovery_requests_initiator"),
        CheckConstraint("sequence_number >= 1", name="ck_consultant_recovery_requests_number"),
        MYSQL_TABLE_ARGS,
    )
    # id convention: crq_<hex>
    id: Mapped[str] = mapped_column(GovernedString(64), primary_key=True)
    consultant_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    sequence_number: Mapped[int] = mapped_column(Integer, nullable=False)
    token_type: Mapped[str] = mapped_column(GovernedString(16), nullable=False)
    token_digest: Mapped[str] = mapped_column(GovernedString(64), nullable=False)
    initiator_type: Mapped[str] = mapped_column(String(16), nullable=False)
    initiator_consultant_id: Mapped[Optional[str]] = mapped_column(GovernedString(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class ConsultantRecoveryOutcome(Base):
    """The one terminal outcome of a recovery request. Insert-only.

    The unique ``recovery_request_id`` is the single-use guarantee: of two concurrent redemptions
    (or a redemption racing a revocation) exactly one can commit.
    """

    __tablename__ = "consultant_recovery_outcomes"
    __table_args__ = (
        UniqueConstraint("recovery_request_id", name="uq_consultant_recovery_outcomes_request"),
        CheckConstraint(_in("outcome_state", RECOVERY_OUTCOME_STATES),
                        name="ck_consultant_recovery_outcomes_state"),
        CheckConstraint(_in("outcome_type", RECOVERY_OUTCOME_TYPES),
                        name="ck_consultant_recovery_outcomes_type"),
        CheckConstraint(_in("actor_type", ACCOUNT_ACTOR_TYPES),
                        name="ck_consultant_recovery_outcomes_actor"),
        MYSQL_TABLE_ARGS,
    )
    # id convention: cro_<hex>
    id: Mapped[str] = mapped_column(GovernedString(64), primary_key=True)
    recovery_request_id: Mapped[str] = mapped_column(GovernedString(64), nullable=False)
    consultant_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    outcome_state: Mapped[str] = mapped_column(String(16), nullable=False)
    outcome_type: Mapped[str] = mapped_column(String(24), nullable=False)
    actor_type: Mapped[str] = mapped_column(String(16), nullable=False)
    actor_consultant_id: Mapped[Optional[str]] = mapped_column(GovernedString(64))
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class ConsultantSessionRevocation(Base):
    """One revocation of every session a consultant held. Insert-only.

    The highest ``sequence_number`` is the consultant's session generation. A session token carries
    the generation it was issued under and is valid only while that is still current.
    """

    __tablename__ = "consultant_session_revocations"
    __table_args__ = (
        UniqueConstraint("consultant_id", "sequence_number",
                         name="uq_consultant_session_revocations_seq"),
        CheckConstraint(_in("revocation_type", SESSION_REVOCATION_TYPES),
                        name="ck_consultant_session_revocations_type"),
        CheckConstraint(_in("actor_type", ACCOUNT_ACTOR_TYPES),
                        name="ck_consultant_session_revocations_actor"),
        CheckConstraint("sequence_number >= 1", name="ck_consultant_session_revocations_number"),
        MYSQL_TABLE_ARGS,
    )
    # id convention: csr_<hex>
    id: Mapped[str] = mapped_column(GovernedString(64), primary_key=True)
    consultant_id: Mapped[str] = mapped_column(GovernedString(64), index=True, nullable=False)
    sequence_number: Mapped[int] = mapped_column(Integer, nullable=False)
    revocation_type: Mapped[str] = mapped_column(String(24), nullable=False)
    actor_type: Mapped[str] = mapped_column(String(16), nullable=False)
    actor_consultant_id: Mapped[Optional[str]] = mapped_column(GovernedString(64))
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class ConsultantAccountEvent(Base):
    """One account-security audit event. Insert-only.

    Never holds a token, password, password hash, recovery URL or submitted email. An unmatched
    recovery request is recorded with no consultant. ``correlation_id`` groups the events of one
    operation; ``detail_type`` is a short closed reason (never free text from a request).
    """

    __tablename__ = "consultant_account_events"
    __table_args__ = (
        CheckConstraint(_in("event_type", ACCOUNT_EVENT_TYPES),
                        name="ck_consultant_account_events_type"),
        CheckConstraint(_in("actor_type", ACCOUNT_ACTOR_TYPES),
                        name="ck_consultant_account_events_actor"),
        MYSQL_TABLE_ARGS,
    )
    # id convention: cae_<hex>
    id: Mapped[str] = mapped_column(GovernedString(64), primary_key=True)
    consultant_id: Mapped[Optional[str]] = mapped_column(GovernedString(64), index=True)
    event_type: Mapped[str] = mapped_column(String(32), nullable=False)
    detail_type: Mapped[Optional[str]] = mapped_column(String(32))
    actor_type: Mapped[str] = mapped_column(String(16), nullable=False)
    actor_consultant_id: Mapped[Optional[str]] = mapped_column(GovernedString(64))
    recovery_request_id: Mapped[Optional[str]] = mapped_column(GovernedString(64))
    correlation_id: Mapped[str] = mapped_column(GovernedString(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


#: Every Phase 236 account model: insert-only.
ACCOUNT_RECORD_MODELS = (ConsultantAccountStatusChange, ConsultantCredential,
                         ConsultantRecoveryRequest, ConsultantRecoveryOutcome,
                         ConsultantSessionRevocation, ConsultantAccountEvent)


def _refuse_account_record_change(mapper, connection, target):
    raise PermissionError(f"{target.__tablename__} rows are immutable: no update or delete.")


for _model in ACCOUNT_RECORD_MODELS:
    event.listen(_model, "before_update", _refuse_account_record_change)
    event.listen(_model, "before_delete", _refuse_account_record_change)


@event.listens_for(Session, "do_orm_execute")
def _refuse_bulk_account_record_change(state):
    if (state.is_update or state.is_delete) and any(
            m.class_ in ACCOUNT_RECORD_MODELS for m in state.all_mappers):
        raise PermissionError("account security records are immutable: no update or delete.")


# Convenience list of all model classes (used by tooling/validation).
ALL_MODELS = [
    Client,
    Engagement,
    EngagementRecord,
    EvidenceReference,
    SourceSystemReference,
    FinancialImpactEstimate,
    ResolverCapsuleRecord,
    ReviewRecord,
    AgentRunRecord,
    CapsulePublicationCandidate,
    SourceIngestionRecord,
    AgentTaskQueueRecord,
    ReviewBundleRecord,
    InternalReviewerDecisionRecord,
    IntakeNoteRecord,
    InternalAssessmentReportDraftRecord,
    InternalReportReviewPacketRecord,
    InternalReportReviewPacketDecisionRecord,
    Consultant,
    DiscoveryQuestion,
    DiscoverySession,
    DiscoveryAnswer,
    DiscoveryObservation,
    Artifact,
    ArtifactVersion,
    ArtifactReleasePackage,
    ArtifactRendition,
    ArtifactApproval,
    ArtifactFinalApproverDesignation,
    ArtifactRelease,
    RoadmapItem,
    EngagementPhase,
    PhaseTask,
    PhaseTaskRecord,
    PhaseTaskEvidence,
    ObservationEvidenceLink,
    ObservationTaskOrigin,
    ObservationLeadReview,
    ConsultantRecommendationRevision,
    ProposalDraft,
    ProposalAcceptance,
    ProposalWorkAuthorization,
    ConsultantAccountStatusChange,
    ConsultantCredential,
    ConsultantRecoveryRequest,
    ConsultantRecoveryOutcome,
    ConsultantSessionRevocation,
    ConsultantAccountEvent,
]
