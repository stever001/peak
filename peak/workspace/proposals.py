"""Draft proposals for further consulting work (Phase 230).

A consultant selects roadmap items of one engagement and frames the consulting work Peak proposes
to perform for the client. The proposal describes scope only. It sets no fee, price, payment or
contractual term, records no client acceptance, and authorizes nothing.

**Where it lives** (docs/ARTIFACT_LIFECYCLE.md §2, §3):

- the proposal's identity is an ``artifacts`` row of type ``proposal``, under the client and
  engagement, with the engagement's consulting-stage label as its phase (AL1). No engagement phase
  is created to hold it;
- its **working state** (AL4) is the latest ``proposal_drafts`` row. Every deliberate save appends a
  row; nothing is edited in place, so earlier saves stay as history;
- its **fixed versions** (AL5-AL8) are ordinary ``artifact_versions`` rows, created only when the
  consultant deliberately fixes the current draft for internal review. A version holds the composed
  canonical content, with every roadmap and recommendation fact it quotes copied in, so it
  reconstructs without reading current state. Identical content creates no second version.

**Composition is deterministic** (Contract C3). :func:`compose_proposal` quotes the persisted
roadmap items (title, problem framing, rationale, expected outcome), any source recommendation
revision, and the engagement's recorded objective, and places the consultant's own framing beside
them under separate headings. Nothing is generated, inferred, priced or rewritten. No model is used.

**Source suitability is derived, never stored.** A selected item is suitable while it is a live
(not superseded), proposed or accepted item of the engagement and, if it was proposed from a
consultant recommendation (Phase 229), that recommendation is still the one in current use. An item
that stops being suitable stays in the draft and in every stored version; the draft is shown as
needing reassessment and cannot be fixed as a version until the consultant removes or replaces it.
Nothing substitutes a newer item.

**Nothing else changes.** Creating, saving or versioning a proposal writes only ``artifacts``,
``proposal_drafts`` and ``artifact_versions``. Roadmap statuses, engagement phases, tasks,
recommendations and the engagement are never written. A proposal has no release package, approval
or release: ``peak.workspace.approvals`` refuses every artifact type but the Final Report.

Authority: any signed-in consultant on an active consultant-workspace engagement, as for the
roadmap (Contract C6). Every write names its (table, action) pair and is checked by
``is_allowed_workspace_write``; rows carry the workspace stamp.
"""

from __future__ import annotations

import re
import secrets
from typing import Optional

from peak.persistence.allowlist import (
    WORKSPACE_ENGAGEMENT_CREATION_STAMP,
    is_allowed_workspace_write,
)

from . import artifacts
from .advisory_boundary import BOUNDARY_MESSAGE, first_violation
from .service import WorkspaceError, _clean

CONTENT_FORMAT = "peak.proposal.canonical_json.v1"
COMPOSER = "peak.workspace.proposals.compose_proposal"
#: Shown with every draft, preview and version. A label of state, never part of stored content.
DELIVERY_STATUS_LABEL = "Internal draft — Not approved for client delivery"

TITLE_LIMIT = 255
TEXT_LIMIT = 4000
LIST_ITEM_LIMIT = 1000
MAX_LIST_ITEMS = 20
MAX_SELECTED_ITEMS = 20

#: The consultant's own framing. Every one is optional while drafting except the title.
CONTEXT_FIELDS = ("business_objectives", "problem_or_opportunity", "rationale")
SCOPE_TEXT_FIELDS = ("scope_of_services", "expected_outcomes")
SCOPE_LIST_FIELDS = ("deliverables", "exclusions", "assumptions", "client_dependencies")
DRAFT_FIELDS = ("title", "roadmap_item_ids") + CONTEXT_FIELDS + SCOPE_TEXT_FIELDS \
    + SCOPE_LIST_FIELDS
LABELS = {
    "title": "Proposal title", "business_objectives": "Client's relevant business objectives",
    "problem_or_opportunity": "Problem or opportunity", "rationale": "Why this work is proposed",
    "scope_of_services": "Scope of services", "expected_outcomes": "Expected outcomes",
    "deliverables": "Deliverables", "exclusions": "Exclusions and limitations",
    "assumptions": "Assumptions", "client_dependencies": "Client dependencies",
}
#: Needed before a draft can be fixed as a version: what the proposal is, and what work it covers.
REQUIRED_FOR_VERSION = ("title", "scope_of_services")

#: Roadmap statuses a selected item may have. Proposed work need not be accepted to be proposed.
SUITABLE_ROADMAP_STATUSES = ("proposed", "accepted")
SUITABILITY_TEXT = {
    "suitable": "Suitable for this proposal.",
    "superseded": "This roadmap item was revised; the revision is a different item.",
    "deferred": "This roadmap item was deferred.",
    "declined": "This roadmap item was declined.",
    "recommendation_not_current": "The recommendation this work was proposed from is no longer the "
                                  "one in current use.",
    "not_found": "This roadmap item is not on this engagement's roadmap.",
}

#: Fixed statements carried in every composed proposal (and so in every version).
STATEMENTS = (
    "This proposal describes advisory, improvement-oriented consulting work Peak proposes to "
    "perform. It is not an audit, compliance determination, certification, attestation or "
    "assurance engagement.",
    "Expected outcomes describe what the proposed work aims to achieve. They are not guaranteed "
    "results.",
    "This proposal sets out proposed scope only. It contains no fees, pricing, payment or "
    "contractual terms, and it does not establish an agreement.",
    "Including roadmap work in this proposal does not accept that work or authorize any "
    "engagement phase.",
    "Client, engagement, roadmap and recommendation details are quoted from Peak's records. The "
    "business context and proposed scope are the consultant's own framing.",
)

#: Commercial terms belong to a later, separate capability. A draft proposal refuses them rather
#: than carrying an unpriced or partly priced offer. Narrow on purpose: ordinary business words
#: (price, cost, invoice, discount) describe client operations and stay allowed.
COMMERCIAL_TERMS = (
    (re.compile(r"\b(?:hourly|billing|day|daily)\s+rates?\b", re.IGNORECASE), "rates"),
    (re.compile(r"\bper\s+(?:hour|day)\b", re.IGNORECASE), "rates"),
    (re.compile(r"\b(?:fixed|flat|consulting|professional|engagement)\s+fees?\b", re.IGNORECASE),
     "fees"),
    (re.compile(r"\bretainer\b", re.IGNORECASE), "a retainer"),
    (re.compile(r"\bpayment\s+(?:terms|schedule|plan)\b", re.IGNORECASE), "payment terms"),
    (re.compile(r"\bterms\s+and\s+conditions\b", re.IGNORECASE), "contractual terms"),
    (re.compile(r"\bguarantee(?:d|s)?\b", re.IGNORECASE), "guaranteed results"),
)
COMMERCIAL_MESSAGE = (
    "A draft proposal describes the proposed work only. Fees, rates, payment and contractual terms "
    "and guaranteed results are not part of it. Remove {concept}; describe what the work is "
    "expected to achieve instead.")


def _require_allowed(table: str, action: str, values: dict) -> None:
    if not is_allowed_workspace_write(table, action, values.keys()):
        raise WorkspaceError("write_not_permitted", f"{table}/{action} may not write these fields.")


def _iso(value) -> Optional[str]:
    return value.isoformat() if value else None


# --------------------------------------------------------------------------- draft content


def _text_list(value, label: str) -> list:
    if value is None:
        return []
    if not isinstance(value, list) or len(value) > MAX_LIST_ITEMS:
        raise WorkspaceError("invalid_field", f"{label} must be a list of at most "
                                              f"{MAX_LIST_ITEMS} items.")
    return [t for t in (_clean(v, LIST_ITEM_LIMIT, label) for v in value) if t]


def _item_ids(value) -> list:
    if not isinstance(value, list) or not value or not all(isinstance(v, str) and v
                                                           for v in value):
        raise WorkspaceError("invalid_field", "Select at least one roadmap item.")
    if len(value) > MAX_SELECTED_ITEMS:
        raise WorkspaceError("invalid_field",
                             f"A proposal may cover at most {MAX_SELECTED_ITEMS} roadmap items.")
    if len(set(value)) != len(value):
        raise WorkspaceError("duplicate_roadmap_item",
                             "Each roadmap item can be selected only once in a proposal.")
    return list(value)


def _commercial_violation(values: dict):
    for field in sorted(values):
        texts = values[field] if isinstance(values[field], list) else [values[field]]
        for text in texts:
            for pattern, concept in COMMERCIAL_TERMS:
                if isinstance(text, str) and pattern.search(text):
                    return field, concept
    return None


def normalize_draft(data: dict) -> dict:
    """The draft's content in its one canonical shape, every field present. Refuses bad input.

    Pure: checks shape, length, the advisory boundary (Contract C21) and the commercial-terms
    boundary. Whether the roadmap items exist and are suitable is checked against the database.
    """
    unknown = set(data) - set(DRAFT_FIELDS)
    if unknown:
        raise WorkspaceError("invalid_field", f"Not a proposal field: {sorted(unknown)[0]}")
    title = _clean(data.get("title"), TITLE_LIMIT, LABELS["title"])
    if not title:
        raise WorkspaceError("invalid_field", "Proposal title is required.")
    out = {"title": title, "roadmap_item_ids": _item_ids(data.get("roadmap_item_ids"))}
    for field in CONTEXT_FIELDS + SCOPE_TEXT_FIELDS:
        out[field] = _clean(data.get(field), TEXT_LIMIT, LABELS[field])
    for field in SCOPE_LIST_FIELDS:
        out[field] = _text_list(data.get(field), LABELS[field])
    framing = {k: v for k, v in out.items() if k != "roadmap_item_ids" and v}
    hit = first_violation(framing)
    if hit:
        raise WorkspaceError("advisory_boundary", BOUNDARY_MESSAGE.format(concept=hit[1]))
    hit = _commercial_violation(framing)
    if hit:
        raise WorkspaceError("commercial_terms_deferred", COMMERCIAL_MESSAGE.format(concept=hit[1]))
    return out


# --------------------------------------------------------------------------- composition


def compose_proposal(proposal_id: str, draft: dict, facts: dict, selected: list) -> dict:
    """The proposal's canonical content: persisted source facts beside the consultant's framing.

    Pure and deterministic. ``facts`` is the client and engagement record and the preparing
    consultant (:func:`_facts`); ``selected`` is the source snapshot of each selected roadmap item in
    the draft's order (:func:`_item_snapshot`). Nothing is added that is not in one of them.
    """
    return {
        "kind": "draft_proposal",
        "proposal_id": proposal_id,
        "title": draft["title"],
        "client": facts["client"],
        "engagement": facts["engagement"],
        "prepared_by": facts["prepared_by"],
        "business_context": {f: draft[f] for f in CONTEXT_FIELDS},
        "selected_work": list(selected),
        "proposed_scope": {f: draft[f] for f in SCOPE_TEXT_FIELDS + SCOPE_LIST_FIELDS},
        "content_provenance": {
            "source_facts": ["client", "engagement", "prepared_by", "selected_work"],
            "consultant_framing": ["title", "business_context", "proposed_scope"],
        },
        "statements": list(STATEMENTS),
    }


def _item_snapshot(item, source: Optional[dict]) -> dict:
    """What a roadmap item says, as persisted. Its framing is fixed at creation (Phase 217), and a
    recommendation revision is insert-only (Phase 228), so this never changes for one item id."""
    rec = None
    if item.source_recommendation_revision_id:
        rec = {"revision_id": item.source_recommendation_revision_id}
        if source:
            rec.update({k: source[k] for k in (
                "revision_number", "subject_kind", "subject_id", "recommendation_text",
                "supporting_statement", "author_consultant_id")})
    return {
        "roadmap_item_id": item.id, "title": item.title, "problem_framing": item.problem_framing,
        "rationale": item.rationale, "expected_outcome": item.expected_outcome,
        "origin": item.origin, "template_key": item.template_key,
        "method_version": item.method_version,
        "source_observation_ids": list(item.source_observation_ids or []),
        "source_recommendation": rec,
    }


def _facts(session, engagement, prepared_by_id: str) -> dict:
    from peak.db.models import Client

    from .discovery import _names

    client = session.get(Client, engagement.client_id)
    return {
        "client": {"client_id": engagement.client_id,
                   "organization_label": client.organization_label if client else None},
        "engagement": {"engagement_id": engagement.id,
                       "engagement_label": engagement.engagement_label,
                       "objective": engagement.objective, "north_star": engagement.north_star},
        "prepared_by": {"consultant_id": prepared_by_id,
                        "name": _names(session, [prepared_by_id]).get(prepared_by_id)},
    }


# --------------------------------------------------------------------------- derived suitability


def _roadmap(session, engagement_id: str) -> dict:
    from sqlalchemy import select

    from peak.db.models import RoadmapItem

    return {i.id: i for i in session.scalars(
        select(RoadmapItem).where(RoadmapItem.engagement_id == engagement_id))}


def _suitability(item, sources: dict) -> str:
    if item is None:
        return "not_found"
    if item.status in ("superseded", "deferred", "declined"):
        return item.status
    if item.status not in SUITABLE_ROADMAP_STATUSES:
        return "not_found"
    rid = item.source_recommendation_revision_id
    if rid and not (sources.get(rid) or {}).get("current", False):
        return "recommendation_not_current"
    return "suitable"


def _source_state(session_factory, session, engagement_id: str, roadmap: dict, ids) -> dict:
    """``{item id: (item or None, suitability, source recommendation or None)}`` for ``ids``.

    Reads only. The assessment is built only when a named item has a source recommendation.
    """
    from .engagement_phases import _sources

    items = [roadmap[i] for i in ids if i in roadmap]
    sources = _sources(session_factory, session, engagement_id, items)
    return {i: (roadmap.get(i), _suitability(roadmap.get(i), sources),
                sources.get(roadmap[i].source_recommendation_revision_id) if i in roadmap else None)
            for i in ids}


def _successor(roadmap: dict, item_id: str) -> Optional[str]:
    """The live revision that (eventually) replaced a superseded item, for the consultant to
    consider. Shown, never substituted."""
    by_predecessor = {i.supersedes_item_id: i for i in roadmap.values() if i.supersedes_item_id}
    seen, current = set(), by_predecessor.get(item_id)
    while current is not None and current.status == "superseded" and current.id not in seen:
        seen.add(current.id)
        current = by_predecessor.get(current.id)
    return current.id if current is not None else None


def _source_dict(item_id: str, state: tuple, roadmap: dict, phase_ids: dict) -> dict:
    item, suitability, source = state
    out = {"roadmap_item_id": item_id, "suitability": suitability,
           "suitable": suitability == "suitable",
           "suitability_text": SUITABILITY_TEXT[suitability]}
    if item is None:
        return out
    out.update({"item": _item_snapshot(item, source), "roadmap_status": item.status,
                "sequence": item.sequence, "phase_id": phase_ids.get(item.id),
                "superseded_by_item_id": _successor(roadmap, item.id)
                if item.status == "superseded" else None})
    if source:
        out["recommendation"] = {k: source[k] for k in ("revision_id", "current", "status",
                                                        "status_text", "author",
                                                        "subject_current_revision_id")}
    return out


def _require_new_items_suitable(states: dict, previous_ids=()) -> None:
    """An item may be added only while it is suitable. One already in the draft may stay after it
    stops being suitable (it is flagged); it cannot come back once removed."""
    for item_id, (item, suitability, _) in states.items():
        if item is None:
            raise WorkspaceError("roadmap_item_not_found",
                                 "Every selected roadmap item must be on this engagement's roadmap.")
        if item_id not in previous_ids and suitability != "suitable":
            raise WorkspaceError("roadmap_item_not_eligible",
                                 f"“{item.title}” cannot be added: {SUITABILITY_TEXT[suitability]}")


# --------------------------------------------------------------------------- reads


def _engagement(session, engagement_id: str):
    return artifacts._workspace_engagement(session, engagement_id)


def _proposal_artifact(session, artifact_id: str):
    from peak.db.models import Artifact

    a = session.get(Artifact, artifact_id)
    return a if a is not None and a.artifact_type == artifacts.ARTIFACT_TYPE_PROPOSAL else None


def _drafts(session, artifact_id: str) -> list:
    from sqlalchemy import select

    from peak.db.models import ProposalDraft

    return list(session.scalars(select(ProposalDraft).where(ProposalDraft.artifact_id == artifact_id)
                                .order_by(ProposalDraft.draft_number)))


def _phase_ids(session, engagement_id: str) -> dict:
    from sqlalchemy import select

    from peak.db.models import EngagementPhase

    return dict(session.execute(
        select(EngagementPhase.roadmap_item_id, EngagementPhase.id)
        .where(EngagementPhase.engagement_id == engagement_id,
               EngagementPhase.roadmap_item_id.is_not(None))).all())


def _eligible_items(session_factory, session, engagement_id: str, roadmap: dict,
                    exclude=()) -> list:
    """Roadmap items a consultant may add now, in roadmap order."""
    live = sorted((i for i in roadmap.values() if i.status in SUITABLE_ROADMAP_STATUSES
                   and i.id not in exclude), key=lambda i: (i.sequence, _iso(i.created_at) or "",
                                                            i.id))
    states = _source_state(session_factory, session, engagement_id, roadmap, [i.id for i in live])
    return [{"roadmap_item_id": i.id, "title": i.title, "status": i.status,
             "sequence": i.sequence, "origin": i.origin, "expected_outcome": i.expected_outcome,
             "from_recommendation": bool(i.source_recommendation_revision_id)}
            for i in live if states[i.id][1] == "suitable"]


def _blockers(draft_content: dict, sources: list) -> list:
    out = [{"code": "source_not_suitable", "roadmap_item_id": s["roadmap_item_id"],
            "text": s["suitability_text"]} for s in sources if not s["suitable"]]
    out += [{"code": "missing_field", "field": f, "text": f"{LABELS[f]} is required to fix a version."}
            for f in REQUIRED_FOR_VERSION if not draft_content.get(f)]
    return out


def _proposal_dict(session_factory, session, artifact, engagement) -> dict:
    from .discovery import _names

    drafts = _drafts(session, artifact.id)
    current = drafts[-1]
    content = current.draft_content
    roadmap = _roadmap(session, artifact.engagement_id)
    states = _source_state(session_factory, session, artifact.engagement_id, roadmap,
                           content["roadmap_item_ids"])
    phase_ids = _phase_ids(session, artifact.engagement_id)
    sources = [_source_dict(i, states[i], roadmap, phase_ids) for i in content["roadmap_item_ids"]]
    blockers = _blockers(content, sources)
    preview = compose_proposal(
        artifact.id, content, _facts(session, engagement, artifact.created_by_consultant_id),
        [s["item"] for s in sources if "item" in s])
    preview_hash = artifacts.content_hash(artifacts.canonical_json(preview))
    names = _names(session, [artifact.created_by_consultant_id]
                   + [d.saved_by_consultant_id for d in drafts])
    record = artifacts.get_artifact(session_factory, artifact.id) or {"versions": []}
    versions = record["versions"]
    return {
        "id": artifact.id, "artifact_type": artifact.artifact_type,
        "client_id": artifact.client_id, "engagement_id": artifact.engagement_id,
        "engagement_phase_label": artifact.engagement_phase_label,
        "created_by_consultant_id": artifact.created_by_consultant_id,
        "created_by": names.get(artifact.created_by_consultant_id),
        "created_at": _iso(artifact.created_at),
        # A draft proposal is never client-facing and has no approval or release path.
        "delivery_status_label": DELIVERY_STATUS_LABEL, "client_delivery": False,
        "approved_for_client": False, "releasable": False, "authorized_work": False,
        "enabled": engagement.deleted_at is None,
        "draft": {"id": current.id, "draft_number": current.draft_number, "content": content,
                  "saved_by_consultant_id": current.saved_by_consultant_id,
                  "saved_by": names.get(current.saved_by_consultant_id),
                  "saved_at": _iso(current.created_at)},
        "drafts": [{"id": d.id, "draft_number": d.draft_number,
                    "saved_by": names.get(d.saved_by_consultant_id), "saved_at": _iso(d.created_at)}
                   for d in reversed(drafts)],
        "sources": sources,
        "requires_reassessment": any(not s["suitable"] for s in sources),
        "can_fix_version": not blockers and engagement.deleted_at is None,
        "fix_blockers": blockers,
        "preview": preview, "preview_content_hash": preview_hash,
        "latest_version_matches_draft": bool(versions)
        and versions[-1]["content_hash"] == preview_hash,
        "versions": list(reversed(versions)),
        "eligible_roadmap_items": _eligible_items(session_factory, session, artifact.engagement_id,
                                                  roadmap, exclude=set(content["roadmap_item_ids"])),
    }


def get_proposal(session_factory, artifact_id: str) -> Optional[dict]:
    """The proposal, its current working draft with derived source suitability, a live preview
    composed from that draft, its saves and its fixed versions. Reads only."""
    from peak.db.models import Engagement

    with session_factory() as session:
        artifact = _proposal_artifact(session, artifact_id)
        if artifact is None:
            return None
        return _proposal_dict(session_factory, session, artifact,
                              session.get(Engagement, artifact.engagement_id))


def list_proposals(session_factory, engagement_id: str) -> Optional[dict]:
    """The engagement's proposals, newest first, and the roadmap items a new one may select."""
    from sqlalchemy import select

    from peak.db.models import Artifact, Engagement

    from .discovery import _names
    from .engagement_phases import _stamped

    with session_factory() as session:
        engagement = session.get(Engagement, engagement_id)
        if engagement is None:
            return None
        rows = list(session.scalars(select(Artifact).where(
            Artifact.engagement_id == engagement_id,
            Artifact.artifact_type == artifacts.ARTIFACT_TYPE_PROPOSAL)
            .order_by(Artifact.created_at.desc(), Artifact.id.desc())))
        roadmap = _roadmap(session, engagement_id)
        latest = {a.id: _drafts(session, a.id)[-1] for a in rows}
        all_ids = sorted({i for d in latest.values() for i in d.draft_content["roadmap_item_ids"]})
        states = _source_state(session_factory, session, engagement_id, roadmap, all_ids)
        names = _names(session, [a.created_by_consultant_id for a in rows])
        proposals = []
        for a in rows:
            d = latest[a.id]
            record = artifacts.get_artifact(session_factory, a.id)
            proposals.append({
                "id": a.id, "title": d.draft_content["title"], "draft_number": d.draft_number,
                "saved_at": _iso(d.created_at), "created_by": names.get(a.created_by_consultant_id),
                "created_at": _iso(a.created_at),
                "roadmap_item_count": len(d.draft_content["roadmap_item_ids"]),
                "version_count": len(record["versions"]),
                "requires_reassessment": any(states[i][1] != "suitable"
                                             for i in d.draft_content["roadmap_item_ids"]),
            })
        enabled = engagement.deleted_at is None and _stamped(engagement)
        return {"engagement_id": engagement_id, "enabled": enabled,
                "delivery_status_label": DELIVERY_STATUS_LABEL, "proposals": proposals,
                "eligible_roadmap_items": _eligible_items(session_factory, session, engagement_id,
                                                          roadmap) if enabled else []}


def get_proposal_version(session_factory, version_id: str) -> Optional[dict]:
    """One fixed proposal version, exactly as stored and re-hashed. Never recomposed."""
    from peak.db.models import ArtifactVersion

    with session_factory() as session:
        v = session.get(ArtifactVersion, version_id)
        if v is None or _proposal_artifact(session, v.artifact_id) is None:
            return None
    out = artifacts.get_artifact_version(session_factory, version_id)
    return {**out, "delivery_status_label": DELIVERY_STATUS_LABEL, "client_delivery": False,
            "approved_for_client": False, "releasable": False}


# --------------------------------------------------------------------------- writes


def _lock(session, engagement_id: str) -> None:
    """Serialize proposal writes on one engagement (``SELECT ... FOR UPDATE``; ignored by SQLite).
    First statement of the transaction, as in Phases 213 and 229."""
    from sqlalchemy import select

    from peak.db.models import Engagement

    session.execute(select(Engagement.id).where(Engagement.id == engagement_id).with_for_update())


def _same(a: dict, b: dict) -> bool:
    return artifacts.canonical_json(a) == artifacts.canonical_json(b)


def create_proposal(session_factory, engagement_id: str, data: dict,
                    consultant_id: str) -> Optional[dict]:
    """Create a draft proposal from selected roadmap items: the artifact and its first save.

    Every selected item must be on this engagement's roadmap and suitable now. Sending the same
    draft again, while one of this consultant's proposals on the engagement still has exactly that
    content, returns it and writes nothing.
    """
    from sqlalchemy import select

    from peak.db.models import Artifact, ProposalDraft

    content = normalize_draft(data)
    with session_factory() as session:
        _lock(session, engagement_id)
        engagement = _engagement(session, engagement_id)
        if engagement is None:
            return None
        roadmap = _roadmap(session, engagement.id)
        _require_new_items_suitable(_source_state(session_factory, session, engagement.id, roadmap,
                                                  content["roadmap_item_ids"]))
        for a in session.scalars(select(Artifact).where(
                Artifact.engagement_id == engagement.id,
                Artifact.artifact_type == artifacts.ARTIFACT_TYPE_PROPOSAL,
                Artifact.created_by_consultant_id == consultant_id)):
            if _same(_drafts(session, a.id)[-1].draft_content, content):
                session.rollback()  # an accidental repeat of the same submission
                return {**get_proposal(session_factory, a.id), "created": False}
        artifact = {"id": f"art_{secrets.token_hex(8)}", "client_id": engagement.client_id,
                    "engagement_id": engagement.id,
                    "artifact_type": artifacts.ARTIFACT_TYPE_PROPOSAL,
                    "engagement_phase_label": engagement.current_phase,
                    "created_by_consultant_id": consultant_id}
        draft = {"id": f"pdr_{secrets.token_hex(8)}", "client_id": engagement.client_id,
                 "engagement_id": engagement.id, "artifact_id": artifact["id"], "draft_number": 1,
                 "draft_content": content, "saved_by_consultant_id": consultant_id}
        _require_allowed("artifacts", "create_artifact", artifact)
        _require_allowed("proposal_drafts", "create_proposal_draft", draft)
        session.add(Artifact(**artifact, **WORKSPACE_ENGAGEMENT_CREATION_STAMP))
        session.add(ProposalDraft(**draft, **WORKSPACE_ENGAGEMENT_CREATION_STAMP))
        session.commit()
    return {**get_proposal(session_factory, artifact["id"]), "created": True}


def save_proposal_draft(session_factory, artifact_id: str, data: dict, base_draft_id,
                        consultant_id: str) -> Optional[dict]:
    """Save a revised working draft. No artifact version is created.

    ``base_draft_id`` is the draft the consultant was editing; if another save has happened since,
    the save is refused (``proposal_changed``) rather than overwrite it. Content identical to the
    current draft writes nothing. Items may be added only while suitable; one already selected may
    stay after it stops being suitable, and is flagged.
    """
    from sqlalchemy.exc import IntegrityError

    from peak.db.models import Artifact, ProposalDraft

    content = normalize_draft(data)
    with session_factory() as session:
        found = session.get(Artifact, artifact_id)
        if found is None or found.artifact_type != artifacts.ARTIFACT_TYPE_PROPOSAL:
            return None
        engagement_id = found.engagement_id
        session.rollback()
        _lock(session, engagement_id)
        artifact = _proposal_artifact(session, artifact_id)
        engagement = _engagement(session, engagement_id)
        current = _drafts(session, artifact.id)[-1]
        if _same(current.draft_content, content):
            session.rollback()
            return {**get_proposal(session_factory, artifact_id), "saved": False}
        if base_draft_id != current.id:
            raise WorkspaceError("proposal_changed",
                                 "This proposal was saved by someone else since you opened it. "
                                 "Reload it and make your changes again.")
        roadmap = _roadmap(session, engagement.id)
        _require_new_items_suitable(
            _source_state(session_factory, session, engagement.id, roadmap,
                          content["roadmap_item_ids"]),
            previous_ids=set(current.draft_content["roadmap_item_ids"]))
        draft = {"id": f"pdr_{secrets.token_hex(8)}", "client_id": artifact.client_id,
                 "engagement_id": artifact.engagement_id, "artifact_id": artifact.id,
                 "draft_number": current.draft_number + 1, "draft_content": content,
                 "saved_by_consultant_id": consultant_id}
        _require_allowed("proposal_drafts", "create_proposal_draft", draft)
        session.add(ProposalDraft(**draft, **WORKSPACE_ENGAGEMENT_CREATION_STAMP))
        try:
            session.commit()
        except IntegrityError:
            session.rollback()
            raise WorkspaceError("proposal_changed", "This proposal was just saved by someone else. "
                                                     "Reload it and try again.") from None
    return {**get_proposal(session_factory, artifact_id), "saved": True}


def fix_proposal_version(session_factory, artifact_id: str, draft_id,
                         consultant_id: str) -> Optional[dict]:
    """Deliberately fix the current working draft as an immutable version for internal review.

    ``draft_id`` must be the current draft (the one the consultant reviewed). Refused while any
    selected item is not suitable (the consultant reassesses first) or the title or scope of
    services is missing. Content identical to the latest version creates nothing. The version
    starts ``versioned`` and stays internal: no package, approval or release exists for it.
    """
    from peak.db.models import Artifact

    with session_factory() as session:
        found = session.get(Artifact, artifact_id)
        if found is None or found.artifact_type != artifacts.ARTIFACT_TYPE_PROPOSAL:
            return None
        engagement_id = found.engagement_id
        session.rollback()
        _lock(session, engagement_id)
        artifact = _proposal_artifact(session, artifact_id)
        engagement = _engagement(session, engagement_id)
        current = _drafts(session, artifact.id)[-1]
        if draft_id != current.id:
            raise WorkspaceError("proposal_changed",
                                 "The proposal changed since you reviewed it. Review the current "
                                 "draft, then fix it as a version.")
        content = current.draft_content
        roadmap = _roadmap(session, engagement.id)
        states = _source_state(session_factory, session, engagement.id, roadmap,
                               content["roadmap_item_ids"])
        sources = [_source_dict(i, states[i], roadmap, {}) for i in content["roadmap_item_ids"]]
        blockers = _blockers(content, sources)
        if any(b["code"] == "source_not_suitable" for b in blockers):
            raise WorkspaceError("proposal_requires_reassessment",
                                 "Some selected roadmap work is no longer suitable for this "
                                 "proposal. Remove it or replace it with current work, save the "
                                 "draft, then fix the version.")
        if blockers:
            raise WorkspaceError("proposal_incomplete", blockers[0]["text"])
        composed = compose_proposal(artifact.id, content,
                                    _facts(session, engagement, artifact.created_by_consultant_id),
                                    [s["item"] for s in sources])
        references = {
            "composer": COMPOSER, "proposal_draft_id": current.id,
            "proposal_draft_number": current.draft_number,
            "roadmap_item_ids": list(content["roadmap_item_ids"]),
            "roadmap_item_statuses": {i: states[i][0].status for i in content["roadmap_item_ids"]},
            "recommendation_revision_ids": sorted(
                s["item"]["source_recommendation"]["revision_id"] for s in sources
                if s["item"]["source_recommendation"]),
        }
        session.rollback()
    version = artifacts.create_content_version(
        session_factory, artifact_id, artifacts.ARTIFACT_TYPE_PROPOSAL, CONTENT_FORMAT, composed,
        references, consultant_id)
    return {"version": {**version, "delivery_status_label": DELIVERY_STATUS_LABEL},
            "proposal": get_proposal(session_factory, artifact_id)}
