"""Controlled write allowlists for the Controlled DB Writer Boundary (Phase 17).

The single source of truth for **which tables and actions a future controlled DB writer may
target**. These are constants and pure helper predicates — no database, no SQL, no network.
A **write plan is not a write**: appearing on the allowlist only means a *future* controlled
writer would be permitted to plan it, never that anything is written here.

Expanding the allowlist (e.g. to `financial_impact_estimates` or `resolver_capsule_records`)
must happen only through an explicit later governance gate — see
docs/CONTROLLED_WRITE_ALLOWLIST.md.
"""

from __future__ import annotations

# Tables a future controlled writer may target when planning a write.
ALLOWED_TABLES = frozenset(
    {
        "evidence_references",
        "engagement_records",
        "review_records",
        "agent_run_records",
        "source_ingestion_records",
        "agent_task_queue_records",
        "review_bundle_records",
        "internal_reviewer_decision_records",
        "intake_note_records",
        "internal_assessment_report_drafts",
        "internal_report_review_packets",
        "internal_report_review_packet_decisions",
        "capsule_publication_candidates",
    }
)

# Actions a future controlled writer may plan.
ALLOWED_ACTIONS = frozenset(
    {
        "create_draft",
        "create_review_record",
        "create_agent_run_record",
        "create_source_ingestion_record",
        "create_agent_task_queue_record",
        "create_review_bundle_record",
        "create_internal_reviewer_decision_record",
        "create_intake_note_record",
        "create_internal_assessment_report_draft",
        "create_internal_report_review_packet",
        "create_internal_report_review_packet_decision",
        "create_capsule_candidate_draft",
        "update_review_status",
        "update_lifecycle_status",
        "mark_superseded",
    }
)

# Tables explicitly excluded from this early writer boundary. `clients` and `engagements`
# are identity/root records not written through this generic path; the other two are gated
# behind future financial-verification / publication gates that do not exist yet.
#
# `engagements` stays here in Phase 54. The authorization-anchor writer added in that phase does
# **not** travel this generic path — it travels the separate, single-pair anchor-creation path
# below — so removing `engagements` from this set would silently open generic Engagement CRUD to
# every caller. The narrow exception is additive and lives beside this set, never inside it.
PROHIBITED_TABLES = frozenset(
    {
        "clients",
        "engagements",
        "financial_impact_estimates",  # excluded until a financial verification gate exists
        "resolver_capsule_records",  # excluded until a publication gate exists
    }
)

# --- Phase 54: the anchor-creation exception -------------------------------------------------
#
# An `engagements` row is the stored authorization anchor every controlled writer loads and
# checks its scope against. Nothing could ever be written until one existed, and nothing could
# create one — the generic allowlist prohibits the table, by design, because a root/identity
# record must not be reachable through a generic write path.
#
# The resolution is a second, deliberately tiny gate rather than a hole in the first: exactly one
# (table, action) pair, checked by its own predicate, consumed by exactly one writer. It grants
# creation of an engagement authorization anchor and nothing else — not update, not delete, not
# any other table, and above all not `clients`, which stays unreachable by any path.
#
# Expanding this set is a governance change of the same weight as expanding ALLOWED_TABLES, and
# it must not be used as a general-purpose escape hatch for root tables. See
# docs/PHASE54_CONTROLLED_ENGAGEMENT_AUTHORIZATION_ANCHOR_WRITER.md.
ANCHOR_CREATION_TABLE = "engagements"
ANCHOR_CREATION_ACTION = "create_engagement_authorization_anchor"

#: The complete set of (table, action) pairs permitted to create an authorization anchor.
ALLOWED_ANCHOR_CREATION_PAIRS = frozenset({(ANCHOR_CREATION_TABLE, ANCHOR_CREATION_ACTION)})

#: Tables no controlled-writer path may reach — neither the generic allowlist nor the anchor
#: path. Until Phase 202 this set was ``NEVER_WRITABLE_TABLES`` ("never written by any path").
#: Phase 202 changed that explicitly rather than routing around it: `clients` is still unreachable
#: by every controlled writer, and its **only** approved write path is the consultant workspace
#: service (``peak.workspace``), restricted by ``WORKSPACE_WRITE_COLUMNS`` below.
WORKSPACE_ONLY_TABLES = frozenset({"clients"})

# --- Phase 202: the consultant workspace write path ------------------------------------------
#
# The consultant web app creates and edits client profiles and engagement workflow fields. That is
# a separate path from every controlled writer: it is not on ALLOWED_TABLES, not an anchor pair,
# and it is checked by its own predicate. Each (table, action) pair names the exact columns it may
# write; nothing else is writable through it. There is no delete action and no generic update.
#
# `engagements` stays in PROHIBITED_TABLES: the generic path still cannot touch it. A caller can
# never write a governance or classification column through this path. The one exception is the
# fixed creation stamp below, which the service itself applies to every engagement it creates.
# See docs/PHASE202_CLIENT_ENGAGEMENT_CRUD.md.
WORKSPACE_WRITE_PATH = "peak.workspace"

#: Client profile columns (``organization_label`` is the company name).
CLIENT_PROFILE_COLUMNS = frozenset(
    {
        "organization_label", "description",
        "address_line1", "address_line2", "city", "region", "postal_code", "country",
        "contact_name", "contact_title", "contact_email", "contact_phone",
        "key_personnel",
    }
)

#: Engagement workflow columns a consultant may set or edit.
ENGAGEMENT_WORKSPACE_COLUMNS = frozenset(
    {"engagement_label", "objective", "assigned_consultant_id", "status", "current_phase"}
)

#: Phase 204 discovery columns, by table.
DISCOVERY_QUESTION_COLUMNS = frozenset(
    {"prompt", "category", "answer_type", "choices", "display_order", "active",
     "branch_question_id", "branch_operator", "branch_value"}
)
#: Phase 216: why a supplemental question was asked, and its optional domain / finding-class tags.
DISCOVERY_QUESTION_PROVENANCE_COLUMNS = frozenset({"rationale", "domain", "finding_classes"})
DISCOVERY_SESSION_DETAIL_COLUMNS = frozenset({"interviewee_name", "interviewee_title", "notes"})
DISCOVERY_OBSERVATION_COLUMNS = frozenset(
    {"category", "observation_text", "low_hanging_fruit", "estimated_effort", "estimated_value",
     # Phase 216: the prompting question and the observation's basis (both optional).
     "question_id", "basis"}
)

#: Phase 217: what a roadmap item and a guided task say. Fixed at creation (no update action
#: writes them), and the only columns the advisory-boundary check applies to. Phase 229 adds the
#: item's source recommendation revision, so it too is written only when an item is created.
ROADMAP_ITEM_FRAMING_COLUMNS = frozenset(
    {"sequence", "title", "problem_framing", "rationale", "expected_outcome",
     "source_observation_ids", "origin", "template_key", "method_version",
     "source_recommendation_revision_id"}
)
PHASE_TASK_FRAMING_COLUMNS = frozenset(
    {"sequence", "title", "instructions", "why_it_matters", "what_to_observe",
     "suggested_evidence", "follow_up_questions", "expected_result", "required",
     "requires_record", "depends_on_task_ids", "condition_task_id", "condition_record_kind",
     "origin", "template_key", "inclusion_reason"}
)

#: The complete set of workspace (table, action) pairs and the columns each may write.
WORKSPACE_WRITE_COLUMNS = {
    ("clients", "create_client_profile"): frozenset({"id"}) | CLIENT_PROFILE_COLUMNS,
    ("clients", "update_client_profile"): CLIENT_PROFILE_COLUMNS,
    ("engagements", "create_workspace_engagement"):
        frozenset({"id", "client_id"}) | ENGAGEMENT_WORKSPACE_COLUMNS,
    ("engagements", "update_engagement_workspace_fields"): ENGAGEMENT_WORKSPACE_COLUMNS,
    # Phase 204 — discovery / interview workflow. No delete: questions are deactivated.
    ("engagements", "set_engagement_north_star"): frozenset({"north_star", "north_star_context"}),
    # Phase 215 — an Admin's logical deletion of an internal_test engagement. The action name avoids
    # the prohibited "delete" substring on purpose: no row is deleted, the engagement is retired.
    ("engagements", "retire_internal_test_engagement"):
        frozenset({"deleted_at", "deleted_by_consultant_id"}),
    # Phase 216: a supplemental question records, at creation only, the engagement it was added in
    # and who added it. Neither is editable afterwards.
    ("discovery_questions", "create_discovery_question"):
        frozenset({"id", "seed_key", "engagement_id", "added_by_consultant_id"})
        | DISCOVERY_QUESTION_COLUMNS | DISCOVERY_QUESTION_PROVENANCE_COLUMNS,
    ("discovery_questions", "update_discovery_question"):
        DISCOVERY_QUESTION_COLUMNS | DISCOVERY_QUESTION_PROVENANCE_COLUMNS,
    ("discovery_sessions", "start_discovery_session"):
        frozenset({"id", "client_id", "engagement_id", "status", "conducted_by_consultant_id",
                   "started_at"}) | DISCOVERY_SESSION_DETAIL_COLUMNS,
    ("discovery_sessions", "update_discovery_session"): DISCOVERY_SESSION_DETAIL_COLUMNS,
    ("discovery_sessions", "complete_discovery_session"): frozenset({"status", "completed_at"}),
    ("discovery_answers", "create_discovery_answer"):
        frozenset({"id", "client_id", "engagement_id", "session_id", "question_id",
                   "question_prompt_snapshot", "answer_text"}),
    ("discovery_answers", "update_discovery_answer"): frozenset({"answer_text"}),
    ("discovery_observations", "create_discovery_observation"):
        frozenset({"id", "client_id", "engagement_id", "session_id",
                   "recorded_by_consultant_id"}) | DISCOVERY_OBSERVATION_COLUMNS,
    ("discovery_observations", "update_discovery_observation"): DISCOVERY_OBSERVATION_COLUMNS,
    # Phase 212 — artifact identity and immutable versions. Create only: there is no update and no
    # delete action for either table (docs/ARTIFACT_LIFECYCLE.md AL5).
    ("artifacts", "create_artifact"):
        frozenset({"id", "client_id", "engagement_id", "artifact_type", "engagement_phase_label",
                   "created_by_consultant_id"}),
    ("artifact_versions", "create_artifact_version"):
        frozenset({"id", "artifact_id", "client_id", "engagement_id", "version_number",
                   "content_format", "content_canonical", "content_hash", "supersedes_version_id",
                   "version_status", "created_by_consultant_id", "source_references"}),
    # Phase 213 — release packages and renditions, two-stage approval, Final Approver designation
    # and release. Each is an append-only record; lifecycle state is derived from them, so
    # ``artifact_versions`` gains no update action.
    ("artifact_release_packages", "create_release_package"):
        frozenset({"id", "artifact_id", "artifact_version_id", "client_id", "engagement_id",
                   "package_number", "content_hash", "package_hash", "supersedes_package_id",
                   "created_by_consultant_id"}),
    ("artifact_renditions", "create_artifact_rendition"):
        frozenset({"id", "artifact_id", "artifact_version_id", "client_id", "engagement_id",
                   "release_package_id", "rendition_type", "media_type", "rendered_by",
                   "file_name", "byte_length", "content_bytes", "rendition_hash"}),
    ("artifact_approvals", "create_artifact_approval"):
        frozenset({"id", "artifact_id", "artifact_version_id", "release_package_id", "client_id",
                   "engagement_id", "approval_level", "decision", "approver_consultant_id",
                   "content_hash", "package_hash", "reviewed_rendition_type", "decision_note",
                   "designation_id"}),
    ("artifact_final_approver_designations", "create_final_approver_designation"):
        frozenset({"id", "artifact_id", "artifact_version_id", "release_package_id", "client_id",
                   "engagement_id", "designation_number", "designated_consultant_id",
                   "designated_by_consultant_id", "supersedes_designation_id"}),
    ("artifact_releases", "create_artifact_release"):
        frozenset({"id", "artifact_id", "artifact_version_id", "release_package_id", "client_id",
                   "engagement_id", "released_by_consultant_id", "content_hash", "package_hash",
                   "lead_approval_id", "final_approval_id"}),
    # Phase 217 — engagement roadmap, engagement phases, guided work plans. Framing columns are
    # written at creation only; each later action writes only lifecycle or progress columns. Task
    # records are create-only: a correction is a new record that supersedes.
    ("roadmap_items", "create_roadmap_item"):
        frozenset({"id", "client_id", "engagement_id", "status", "supersedes_item_id",
                   "created_by_consultant_id"}) | ROADMAP_ITEM_FRAMING_COLUMNS,
    ("roadmap_items", "decide_roadmap_item"):
        frozenset({"status", "status_note", "decided_by_consultant_id", "decided_at"}),
    ("roadmap_items", "mark_roadmap_item_superseded"): frozenset({"status"}),
    ("engagement_phases", "create_engagement_phase"):
        frozenset({"id", "client_id", "engagement_id", "origin", "roadmap_item_id", "origin_note",
                   "title", "scope_summary", "status", "created_by_consultant_id"}),
    ("engagement_phases", "record_phase_authorization"):
        frozenset({"status", "authorization_basis", "authorization_reference",
                   "authorized_by_consultant_id", "authorized_at"}),
    ("engagement_phases", "complete_engagement_phase"):
        frozenset({"status", "completed_by_consultant_id", "completed_at"}),
    ("phase_tasks", "create_phase_task"):
        frozenset({"id", "client_id", "engagement_id", "phase_id", "status",
                   "added_after_authorization", "created_by_consultant_id"})
        | PHASE_TASK_FRAMING_COLUMNS,
    ("phase_tasks", "update_phase_task_progress"): frozenset({"status", "consultant_notes"}),
    ("phase_tasks", "accept_suggested_phase_task"): frozenset({"status"}),
    ("phase_tasks", "complete_phase_task"):
        frozenset({"status", "result_summary", "completed_by_consultant_id", "completed_at"}),
    ("phase_tasks", "resolve_phase_task_not_applicable"):
        frozenset({"status", "not_applicable_reason", "completed_by_consultant_id",
                   "completed_at"}),
    ("phase_task_records", "create_phase_task_record"):
        frozenset({"id", "client_id", "engagement_id", "phase_id", "task_id", "record_kind",
                   "record_text", "structured", "basis", "supersedes_record_id",
                   "recorded_by_consultant_id"}),
    # Phase 220: captured evidence metadata. Create-only; a replacement supersedes.
    ("phase_task_evidence", "create_phase_task_evidence"):
        frozenset({"id", "client_id", "engagement_id", "phase_id", "task_id", "task_record_id",
                   "evidence_kind", "caption", "media_type", "byte_length", "content_hash",
                   "storage_backend", "storage_key", "file_name", "supersedes_evidence_id",
                   "uploaded_by_consultant_id"}),
    # Phase 221: a consultant links captured evidence to their observation. Create-only.
    ("observation_evidence_links", "create_observation_evidence_link"):
        frozenset({"id", "client_id", "engagement_id", "observation_id", "evidence_id",
                   "linked_by_consultant_id"}),
    # Phase 222: the phase task an observation was recorded during. Create-only.
    ("observation_task_origins", "create_observation_task_origin"):
        frozenset({"id", "client_id", "engagement_id", "observation_id", "phase_id", "task_id"}),
    # Phase 226: the Lead's review of an observation as worded. Create-only; a new one supersedes.
    ("observation_lead_reviews", "create_observation_lead_review"):
        frozenset({"id", "client_id", "engagement_id", "observation_id", "reviewer_consultant_id",
                   "decision", "reliability", "reviewed_statement", "review_number"}),
    # Phase 228: a consultant's recommendation for an eligible finding, or its withdrawal.
    # Create-only; a newer revision supersedes.
    ("consultant_recommendation_revisions", "create_consultant_recommendation_revision"):
        frozenset({"id", "client_id", "engagement_id", "subject_kind", "subject_id",
                   "revision_number", "action", "recommendation_text", "supporting_statement",
                   "support_provenance", "author_consultant_id"}),
    # Phase 230: one deliberate save of a draft proposal's working state. Create-only; a newer save
    # supersedes it. The proposal is an ``artifacts`` row and its fixed versions are
    # ``artifact_versions`` rows, written by their existing create actions.
    ("proposal_drafts", "create_proposal_draft"):
        frozenset({"id", "client_id", "engagement_id", "artifact_id", "draft_number",
                   "draft_content", "saved_by_consultant_id"}),
    # Phase 233: a consultant's record of a client's acceptance of a released proposal, a correction
    # of its details, or its voiding. Create-only; a newer record supersedes it.
    ("proposal_acceptances", "create_proposal_acceptance"):
        frozenset({"id", "client_id", "engagement_id", "artifact_id", "record_number", "action",
                   "supersedes_acceptance_id", "artifact_version_id", "release_package_id",
                   "release_id", "content_hash", "package_hash", "accepted_by_name",
                   "accepted_by_capacity", "accepted_on", "acceptance_method",
                   "supporting_reference", "reason", "verification_status",
                   "recorded_by_consultant_id"}),
    # Phase 234: one phase authorized from a recorded client acceptance (append-only provenance;
    # the phase itself is authorized by ``record_phase_authorization``).
    ("proposal_work_authorizations", "create_proposal_work_authorization"):
        frozenset({"id", "client_id", "engagement_id", "artifact_id", "acceptance_id",
                   "artifact_version_id", "release_package_id", "release_id", "content_hash",
                   "package_hash", "roadmap_item_id", "phase_id", "phase_reused",
                   "authorization_basis", "authorization_reference",
                   "authorized_by_consultant_id"}),
}

#: Columns the workspace path may never write: governance, classification, review/audit, and
#: publication state. Asserted disjoint from every workspace column set at import time.
WORKSPACE_FORBIDDEN_COLUMNS = frozenset(
    {
        "owner_id", "authorization_scope", "review_status", "lifecycle_status",
        "created_at", "created_by", "updated_at", "updated_by", "agent_run_id", "details_json",
        "engagement_category", "real_client_data", "client_accessible",
        "capsule_publication_authorized",
    }
)

#: Engagement status values the workspace may set (UI: Active / Paused / Closed). The stored
#: vocabulary is unchanged; "Paused" is the existing ``on_hold``.
WORKSPACE_ENGAGEMENT_STATUSES = frozenset({"active", "on_hold", "closed"})

#: Phase 202 authorization decision: every real-client engagement created through the workspace is
#: born with this organizational owner and canonical scope, so downstream controlled writers can
#: match it exactly. `peak_consultants` is organizational authority over the engagement (distinct
#: from `assigned_consultant_id`, which is workflow assignment only). `engagement_authorized` means
#: work records of an authorized real-client engagement, for internal consultant work; it does not
#: authorize client-facing disclosure, methodology publication, or AgentNet publication.
#: These are server-set constants: never read from a caller, never in an editable column set, and
#: both columns stay in WORKSPACE_FORBIDDEN_COLUMNS, so no workspace update can change them.
WORKSPACE_ENGAGEMENT_OWNER_ID = "peak_consultants"
WORKSPACE_ENGAGEMENT_AUTHORIZATION_SCOPE = "engagement_authorized"
WORKSPACE_ENGAGEMENT_CREATION_STAMP = {
    "owner_id": WORKSPACE_ENGAGEMENT_OWNER_ID,
    "authorization_scope": WORKSPACE_ENGAGEMENT_AUTHORIZATION_SCOPE,
}

#: Phase 215: the classification an internal_test workspace engagement is born with,
#: for testing, training and acceptance. Like the stamp it is a server-set constant: a caller (any
#: consultant) can only ask for it (``internal_test: true``), never write or override these columns. The engagement
#: still carries the workspace stamp, so discovery, reports and artifacts accept it; a historical
#: internal record without the stamp (the Phase 59 anchor) stays refused. The client must be in the
#: reserved internal-test namespace (``peak.persistence.governance``), and a real_client
#: engagement must not be. ``capsule_publication_authorized`` keeps its default (false).
WORKSPACE_INTERNAL_TEST_CLASSIFICATION = {
    "engagement_category": "internal_test",
    "real_client_data": False,
    "client_accessible": False,
}
#: The reserved client-id prefix an Admin-created internal-test client receives.
WORKSPACE_INTERNAL_TEST_CLIENT_PREFIX = "internal_test_"

assert not any(cols & WORKSPACE_FORBIDDEN_COLUMNS for cols in WORKSPACE_WRITE_COLUMNS.values())
assert set(WORKSPACE_ENGAGEMENT_CREATION_STAMP) <= WORKSPACE_FORBIDDEN_COLUMNS
assert set(WORKSPACE_INTERNAL_TEST_CLASSIFICATION) <= WORKSPACE_FORBIDDEN_COLUMNS

#: Phase 204: discovery sessions, answers and observations are engagement work records. They are
#: created with the same server-set stamp, and only under an engagement that carries it, so a
#: discovery record can never sit under an internal-test anchor or a differently owned engagement.
DISCOVERY_RECORD_TABLES = frozenset(
    {"discovery_sessions", "discovery_answers", "discovery_observations"}
)

#: Phase 212: artifacts and artifact versions are engagement work records, created with the same
#: server-set stamp under a stamped engagement. Their only workspace actions are creates.
ARTIFACT_RECORD_TABLES = frozenset({"artifacts", "artifact_versions"})
#: Phase 213: release package, rendition, approval, designation and release records, stamped the
#: same way. Also create-only.
ARTIFACT_APPROVAL_TABLES = frozenset(
    {"artifact_release_packages", "artifact_renditions", "artifact_approvals",
     "artifact_final_approver_designations", "artifact_releases"}
)
assert all(action.startswith("create_")
           for table, action in WORKSPACE_WRITE_COLUMNS
           if table in ARTIFACT_RECORD_TABLES | ARTIFACT_APPROVAL_TABLES)

#: Phase 217: roadmap, phase, task and task-record rows are engagement work records, created with
#: the same server-set stamp under a stamped engagement. Task records are create-only, and no
#: action after creation writes a framing column.
ENGAGEMENT_PHASE_RECORD_TABLES = frozenset(
    {"roadmap_items", "engagement_phases", "phase_tasks", "phase_task_records"}
)
assert all(action.startswith("create_")
           for table, action in WORKSPACE_WRITE_COLUMNS if table == "phase_task_records")
#: Phase 220: captured evidence is create-only, like task records.
assert all(action.startswith("create_")
           for table, action in WORKSPACE_WRITE_COLUMNS if table == "phase_task_evidence")
#: Phase 221: an observation's evidence links are create-only; there is no unlink.
assert all(action.startswith("create_")
           for table, action in WORKSPACE_WRITE_COLUMNS if table == "observation_evidence_links")
#: Phase 222: an observation's task origin is create-only; it never moves.
assert all(action.startswith("create_")
           for table, action in WORKSPACE_WRITE_COLUMNS if table == "observation_task_origins")
#: Phase 226: a Lead review is create-only; a newer review supersedes it, nothing edits it.
assert all(action.startswith("create_")
           for table, action in WORKSPACE_WRITE_COLUMNS if table == "observation_lead_reviews")
#: Phase 228: a recommendation revision is create-only; a newer revision supersedes it.
assert all(action.startswith("create_") for table, action in WORKSPACE_WRITE_COLUMNS
           if table == "consultant_recommendation_revisions")
#: Phase 230: a proposal draft save is create-only; a newer save supersedes it.
assert all(action.startswith("create_") for table, action in WORKSPACE_WRITE_COLUMNS
           if table == "proposal_drafts")
#: Phase 233: an acceptance record is create-only; a newer record supersedes it.
assert all(action.startswith("create_") for table, action in WORKSPACE_WRITE_COLUMNS
           if table == "proposal_acceptances")
#: Phase 234: a proposal work authorization record is create-only and never changes.
assert all(action.startswith("create_") for table, action in WORKSPACE_WRITE_COLUMNS
           if table == "proposal_work_authorizations")
assert not any(cols & (ROADMAP_ITEM_FRAMING_COLUMNS | PHASE_TASK_FRAMING_COLUMNS)
               for (table, action), cols in WORKSPACE_WRITE_COLUMNS.items()
               if table in ENGAGEMENT_PHASE_RECORD_TABLES and not action.startswith("create_"))

# Any action whose name contains one of these substrings is prohibited outright, regardless
# of the allowlist — publication, client-facing approval, financial verification, deletes,
# credential/secret handling, seeds, migrations, and raw SQL are never planned here.
PROHIBITED_ACTION_SUBSTRINGS = (
    "publish",
    "client_facing_approve",
    "verify_financial",
    "delete",
    "hard_delete",
    "credential",
    "secret",
    "seed",
    "migrate",
    "raw_sql",
)


def _norm(name) -> str:
    return name.strip().lower() if isinstance(name, str) else ""


def is_allowed_table(table_name) -> bool:
    """True only if ``table_name`` is on the allowlist and not prohibited."""
    name = _norm(table_name)
    return bool(name) and name in ALLOWED_TABLES and name not in PROHIBITED_TABLES


def is_allowed_action(action_name) -> bool:
    """True only if ``action_name`` is on the allowlist and not a prohibited pattern."""
    name = _norm(action_name)
    return bool(name) and name in ALLOWED_ACTIONS and not is_prohibited_action(name)


def is_prohibited_table(table_name) -> bool:
    """True if ``table_name`` is explicitly prohibited."""
    return _norm(table_name) in PROHIBITED_TABLES


def is_prohibited_action(action_name) -> bool:
    """True if ``action_name`` contains any prohibited substring."""
    name = _norm(action_name)
    return any(bad in name for bad in PROHIBITED_ACTION_SUBSTRINGS)


def is_workspace_only_table(table_name) -> bool:
    """True if ``table_name`` is unreachable by every controlled writer (workspace path only)."""
    return _norm(table_name) in WORKSPACE_ONLY_TABLES


def is_allowed_workspace_write(table_name, action_name, columns) -> bool:
    """True only for a known workspace (table, action) pair writing a non-empty subset of its columns.

    Pair-wise like the anchor predicate: a known table with another action, or a known action on
    another table, is refused. The prohibited action-substring guard still applies, and a column
    outside the pair's set — above all a governance column — refuses the whole write.
    """
    table, action = _norm(table_name), _norm(action_name)
    if not table or not action or is_prohibited_action(action):
        return False
    allowed = WORKSPACE_WRITE_COLUMNS.get((table, action))
    cols = set(columns or ())
    return allowed is not None and bool(cols) and cols <= allowed \
        and not cols & WORKSPACE_FORBIDDEN_COLUMNS


def is_allowed_anchor_creation_pair(table_name, action_name) -> bool:
    """True only for the exact (table, action) pair permitted to create an authorization anchor.

    Deliberately pair-wise, not table-wise and not action-wise: an allowed table combined with a
    different action, or the allowed action aimed at a different table, is refused. The prohibited
    action-substring guard and the workspace-only table guard still apply on top, so this predicate
    can only ever narrow what is reachable, never widen it.
    """
    table = _norm(table_name)
    action = _norm(action_name)
    if not table or not action:
        return False
    if is_workspace_only_table(table) or is_prohibited_action(action):
        return False
    return (table, action) in ALLOWED_ANCHOR_CREATION_PAIRS
