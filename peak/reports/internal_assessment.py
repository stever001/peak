"""Consultant-readable internal assessment (Phase 116) — reporting inputs in, a document out.

Turns the Phase 111 :class:`~peak.reports.packet_view_report.PacketViewReportInputs` into an
:class:`InternalAssessment` — a small, immutable-in-practice object a consultant can read — and
renders it as deterministic Markdown. This is the end of the persisted-state route: stored records
supply identity, relationships, review targets, the governed claim scope (Phase 114), and the
finding statement (Phase 115), and this module arranges them into something usable.

**It composes; it never writes.** Every sentence in the output is either a fixed label from this
module or a value that came from a stored record. Nothing is generated, paraphrased, inferred, or
filled in: a finding with no persisted statement says so, and stays in the document. There is **no
LLM call, no severity, no priority, no ranking, no root cause, no ROI, no inventory-accuracy figure,
no source-of-record claim, and no operational prescription** — none of those are supported by the
current evidence posture, so none appear.

**Recommendations are bounded (Phase 118).** Each finding carries its Phase 117 eligibility (eligible
/ blocked, with the bridge's blocker reasons). Only an eligible finding receives one
:class:`InternalRecommendation`, built from the fixed :data:`RECOMMENDATION_TEMPLATE` around its
persisted statement, quoted verbatim — no root cause, no prescribed fix, no LLM. A blocked finding
receives none. Recommendations are internal-only and always require human review.

**Phase 227: a Lead-reviewed observation enters the same path.** A discovery-derived finding whose
Phase 226 eligibility has no blocker receives one recommendation from the same template, quoting its
statement. Its provenance is the observation and the Lead review, never evidence, a source record
or a review record. Every other discovery finding receives none.

**Phase 228: a consultant may write the recommendation for an eligible finding.** The builder is
given the engagement's stored consultant recommendation revisions. For each finding that has a
recommendation above, the current revision for its subject (the evidence it cites, or the
observation it quotes) replaces the bounded wording **only while the finding still has exactly the
statement and review provenance the consultant wrote against**; the recommendation keeps its id and
provenance and names its author and revision. Otherwise the bounded wording stays, and a current
revision that no longer applies is listed as unavailable with a fixed reason. A withdrawal restores
the bounded wording. Nothing here judges, edits or generates the consultant's text, and no finding
becomes eligible because a consultant wrote for it.

**Internal only.** ``audience`` is internal, ``status`` is internal draft, ``client_facing`` is
always false, and human review is always required.

**Discovery material sits beside evidence, never inside it (Phase 206).** An optional
:class:`~peak.reports.discovery_assessment.DiscoveryAssessmentContext` adds the engagement's North
Star, interview coverage, consultant-recorded discovery findings, and low-hanging-fruit candidates
under their own clearly labelled headings. Discovery never enters ``findings``, and never changes a
review status, reliability, claim scope, or the Phase 117 eligibility of any evidence-backed finding;
only a Phase 226-eligible observation produces an :class:`InternalRecommendation` (Phase 227). An
assessment built without it renders exactly as before, minus a short line saying no discovery
material was recorded.

Side-effect boundary: pure functions over an in-memory ``PacketViewReportInputs``. No database
connection, no SQLAlchemy / ``peak.db`` import, no environment read, no file or network access, no
writer, no agent execution, and no LLM. Output is deterministic — fixed section order, records in
the order the bridge already sorted them, and no timestamp or random id. See
docs/PHASE116_CONSULTANT_INTERNAL_ASSESSMENT.md.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from .contracts import AUDIENCE_INTERNAL, SECTION_OPERATIONAL_FINDINGS, SECTION_TITLES
from .discovery_assessment import (
    discovery_not_evidence_text,
    lead_reviewed,
    LEAD_APPROVE,
    LOW_HANGING_FRUIT_GROUPING_TEXT,
    NO_DISCOVERY_TEXT,
    DiscoveryAssessmentContext,
    basis_label,
)

#: The only status this document can carry. It is a working document, not a deliverable.
STATUS_INTERNAL_DRAFT = "internal_draft"

#: Recommendation statuses. "internal_draft" only when an eligible finding produced a recommendation.
RECOMMENDATIONS_BLOCKED = "blocked"
RECOMMENDATIONS_INTERNAL_DRAFT = "internal_draft"

#: The only recommendation wording this module produces (Phase 118). It asks for investigation and
#: validation of the finding as stated, and names no cause, fix, cost, or priority.
RECOMMENDATION_TEMPLATE = 'Investigate and validate corrective action for the finding: "{statement}"'

#: The packet view already spells a missing section as "... (not supplied)"; strip that so the
#: limitation line does not say it twice.
_SUPPLY_SUFFIX = " (not supplied)"

#: Phase 206 headings. Each names which kind of material it holds, so a reader never has to infer
#: whether a section is governed evidence or consultant working material.
DISCOVERY_SECTION_TITLE = "Discovery summary (consultant working material)"
DISCOVERY_FINDINGS_SECTION_TITLE = "Discovery-derived findings (consultant working material)"
LOW_HANGING_FRUIT_SECTION_TITLE = "Low-hanging-fruit candidates (consultant working material)"
NORTH_STAR_SECTION_TITLE = "North Star"
EVIDENCE_MATERIAL_LABEL = "Evidence-backed, governed material."
NO_NORTH_STAR_TEXT = "No North Star has been recorded for this engagement."
NO_DISCOVERY_FINDINGS_TEXT = "No consultant observation has been recorded for this engagement."
NO_LOW_HANGING_FRUIT_TEXT = "The consultant has flagged no low-hanging fruit for this engagement."

#: Phase 227: the evidence-status line of a discovery finding with no Phase 226 blocker.
OBSERVATION_ELIGIBLE_EVIDENCE_LINE = (
    "- Evidence status: none. This is not reviewed evidence; its Lead review makes it eligible for "
    "one bounded internal recommendation.")

NO_STATEMENT_TEXT = "No persisted finding statement is available for this evidence."
NO_FINDINGS_TEXT = "No evidence currently supports an operational finding for this engagement."
NOT_CLIENT_FACING_TEXT = (
    "Internal working document. Not client-facing, not approved, and not a deliverable. "
    "Every finding below requires human review before it is used with a client.")


@dataclass
class AssessmentFinding:
    """One readable finding: its persisted statement and the posture of the evidence behind it."""

    finding_id: str
    evidence_id: str
    statement: Optional[str] = None  # persisted; None means the evidence carries none
    statement_available: bool = False
    source_reference_ids: List[str] = field(default_factory=list)
    review_status: str = ""  # effective, derived from reviews that target this evidence
    stored_review_status: Optional[str] = None
    supporting_review_ids: List[str] = field(default_factory=list)
    reliability: Optional[str] = None
    claim_scope: Optional[str] = None
    recommendation_eligible: bool = False  # Phase 117: decided by the bridge, never here
    recommendation_blocked_reasons: List[str] = field(default_factory=list)
    recommendation_id: Optional[str] = None  # Phase 118: set only for an eligible finding


@dataclass
class InternalRecommendation:
    """One bounded internal recommendation for one eligible finding (Phase 118). Never client-facing.

    Phase 227: a recommendation for a Lead-reviewed observation names that observation and its Lead
    review in the last two fields and has no evidence, source or review-record ids. They are empty
    for an evidence-backed recommendation, and a stored version omits them then.
    """

    recommendation_id: str
    finding_id: str
    text: str
    supporting_evidence_ids: List[str] = field(default_factory=list)
    supporting_source_ids: List[str] = field(default_factory=list)
    supporting_review_ids: List[str] = field(default_factory=list)
    internal_only: bool = True
    requires_human_review: bool = True
    supporting_observation_ids: List[str] = field(default_factory=list)
    supporting_lead_review_ids: List[str] = field(default_factory=list)
    #: Phase 228: set only when the text is a consultant's own, from this stored revision.
    authored_revision_id: Optional[str] = None
    authored_by_consultant_id: Optional[str] = None


#: Phase 227: the provenance fields a stored version omits when empty, so evidence-backed content
#: and every version stored before them keep their exact canonical form.
OBSERVATION_PROVENANCE_FIELDS = ("supporting_observation_ids", "supporting_lead_review_ids")
#: Phase 228: the authorship fields a stored version omits when empty, for the same reason.
AUTHORSHIP_FIELDS = ("authored_revision_id", "authored_by_consultant_id")
#: Every optional recommendation field a stored version omits when empty.
OPTIONAL_RECOMMENDATION_FIELDS = OBSERVATION_PROVENANCE_FIELDS + AUTHORSHIP_FIELDS

#: Phase 228: what a recommendation can rest on, as stored on a consultant revision.
SUBJECT_EVIDENCE = "evidence"
SUBJECT_OBSERVATION = "observation"
ACTION_AUTHOR = "author"
ACTION_WITHDRAW = "withdraw"

#: Phase 228: why a consultant's current recommendation is not in current use. Stable wording.
AUTHORED_UNAVAILABLE_NOT_ELIGIBLE = (
    "The finding it was written for is not currently eligible to support a recommendation.")
AUTHORED_UNAVAILABLE_STATEMENT_CHANGED = (
    "The finding's statement has changed since it was written; write it again for the current "
    "statement.")
AUTHORED_UNAVAILABLE_SUPPORT_CHANGED = (
    "The review behind the finding has changed since it was written; write it again for the current "
    "review.")


@dataclass
class RecommendationSupport:
    """Phase 228: what one eligible finding's recommendation rests on, for a consultant to write against.

    Derived on every read. ``support_hash`` is what a write must name, so a consultant's text is
    never recorded against a statement or review they were not shown.
    """

    recommendation_id: str
    finding_id: str
    subject_kind: str
    subject_id: str
    statement: str
    provenance: Dict[str, List[str]] = field(default_factory=dict)
    support_hash: str = ""
    #: The subject's newest stored revision, whatever it says, or ``None`` when it has none.
    current_revision_id: Optional[str] = None
    current_revision_number: int = 0


@dataclass
class UnavailableAuthoredRecommendation:
    """Phase 228: a consultant's current recommendation that cannot be used now, and why. Kept as
    history; it never reaches the recommendations, the Final Report or a package."""

    revision_id: str
    subject_kind: str
    subject_id: str
    recommendation_text: str
    authored_by_consultant_id: Optional[str]
    reason: str
    finding_id: Optional[str] = None


def support_hash(subject_kind: str, subject_id: str, statement: str,
                 provenance: Dict[str, List[str]]) -> str:
    """The SHA-256 of a finding's support, in a canonical form. Deterministic."""
    canonical = json.dumps({"kind": subject_kind, "subject_id": subject_id, "statement": statement,
                            "provenance": provenance}, sort_keys=True, separators=(",", ":"),
                           ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def consultant_authored(rec: "InternalRecommendation") -> bool:
    """Phase 228: whether ``rec`` is in a consultant's own words rather than the bounded wording."""
    return bool(rec.authored_revision_id)


def recommendation_id_for(finding_id: str) -> str:
    """The deterministic id of the one recommendation a finding can have."""
    return f"rec_{finding_id}"


def from_lead_reviewed_observation(rec: InternalRecommendation) -> bool:
    """Whether ``rec`` rests on a Lead-reviewed consultant observation rather than evidence."""
    return bool(rec.supporting_observation_ids)


@dataclass
class InternalAssessment:
    """A consultant-readable internal assessment assembled from persisted state."""

    engagement_id: Optional[str] = None
    client_id: Optional[str] = None
    owner_id: Optional[str] = None
    authorization_scope: Optional[str] = None
    audience: str = AUDIENCE_INTERNAL
    status: str = STATUS_INTERNAL_DRAFT
    client_facing: bool = False
    requires_human_review: bool = True
    findings: List[AssessmentFinding] = field(default_factory=list)
    confidence_notes: List[str] = field(default_factory=list)
    excluded_evidence: List[Dict[str, str]] = field(default_factory=list)
    limitations: List[str] = field(default_factory=list)
    recommendation_status: str = RECOMMENDATIONS_BLOCKED
    recommendation_blocked_reasons: List[str] = field(default_factory=list)
    recommendations: List[InternalRecommendation] = field(default_factory=list)
    #: Phase 228: one per recommendation, what it rests on (derived; never in the Final Report).
    recommendation_supports: List[RecommendationSupport] = field(default_factory=list)
    #: Phase 228: consultant recommendations that no longer apply, with the reason.
    unavailable_authored_recommendations: List[UnavailableAuthoredRecommendation] = field(
        default_factory=list)
    #: Phase 206 consultant discovery material, or ``None`` when the engagement has none. It is
    #: displayed beside the evidence-backed sections and never merged into them.
    discovery: Optional[DiscoveryAssessmentContext] = None


def _recommendation_for(finding: AssessmentFinding) -> Optional[InternalRecommendation]:
    """The bounded recommendation for an eligible finding with a statement; otherwise ``None``."""
    if not finding.recommendation_eligible or not finding.statement_available:
        return None
    return InternalRecommendation(
        recommendation_id=recommendation_id_for(finding.finding_id),
        finding_id=finding.finding_id,
        text=RECOMMENDATION_TEMPLATE.format(statement=finding.statement),
        supporting_evidence_ids=[finding.evidence_id],
        supporting_source_ids=list(finding.source_reference_ids),
        supporting_review_ids=list(finding.supporting_review_ids),
    )


def _observation_recommendations(discovery: Optional[DiscoveryAssessmentContext]
                                 ) -> List[InternalRecommendation]:
    """Phase 227: the bounded recommendation for each discovery finding with no Phase 226 blocker.

    Same template, same id rule. Provenance is the observation and its current Lead review only.
    """
    return [rec for rec, _ in _observation_recommendations_with_statements(discovery)]


def _observation_recommendations_with_statements(discovery: Optional[DiscoveryAssessmentContext]):
    """``(recommendation, statement)`` for each Phase 226-eligible discovery finding."""
    if discovery is None:
        return []
    eligibility = {e.finding_id: e for e in discovery.recommendation_eligibility}
    out = []
    for finding in discovery.findings:
        e = eligibility.get(finding.finding_id)
        if (e is None or not e.recommendation_eligible or e.recommendation_blocked_reasons
                or e.lead_review is None or not e.lead_review.statement_matches
                or not e.observation_id):
            continue
        out.append((InternalRecommendation(
            recommendation_id=recommendation_id_for(finding.finding_id),
            finding_id=finding.finding_id,
            text=RECOMMENDATION_TEMPLATE.format(statement=finding.statement),
            supporting_observation_ids=[e.observation_id],
            supporting_lead_review_ids=[e.lead_review.review_id],
        ), finding.statement))
    return out


def _support(rec: InternalRecommendation, statement: str) -> RecommendationSupport:
    """What ``rec`` rests on: its subject, the exact statement, and its review provenance."""
    if from_lead_reviewed_observation(rec):
        kind, subject = SUBJECT_OBSERVATION, rec.supporting_observation_ids[0]
        provenance = {"observation_ids": sorted(rec.supporting_observation_ids),
                      "lead_review_ids": sorted(rec.supporting_lead_review_ids)}
    else:
        kind, subject = SUBJECT_EVIDENCE, rec.supporting_evidence_ids[0]
        provenance = {"evidence_ids": sorted(rec.supporting_evidence_ids),
                      "source_ids": sorted(rec.supporting_source_ids),
                      "review_ids": sorted(rec.supporting_review_ids)}
    return RecommendationSupport(
        recommendation_id=rec.recommendation_id, finding_id=rec.finding_id, subject_kind=kind,
        subject_id=subject, statement=statement, provenance=provenance,
        support_hash=support_hash(kind, subject, statement, provenance))


def _current_revisions(authored, engagement_id: Optional[str]) -> Dict[tuple, dict]:
    """The highest-numbered stored revision per subject of this engagement."""
    current: Dict[tuple, dict] = {}
    for r in authored or []:
        if engagement_id and r.get("engagement_id") not in (None, engagement_id):
            continue  # another engagement's revision never counts
        key = (r.get("subject_kind"), r.get("subject_id"))
        if key not in current or (r.get("revision_number") or 0) > (
                current[key].get("revision_number") or 0):
            current[key] = r
    return current


def _apply_authored(assessment: "InternalAssessment", statements: Dict[str, str], authored) -> None:
    """Phase 228: put each still-valid consultant recommendation in place of the bounded wording.

    One recommendation per finding either way: the text is replaced, never added. A current
    revision written against other support is listed as unavailable, with a fixed reason.
    """
    current = _current_revisions(authored, assessment.engagement_id)
    supported = set()
    for rec in assessment.recommendations:
        support = _support(rec, statements[rec.recommendation_id])
        key = (support.subject_kind, support.subject_id)
        supported.add(key)
        r = current.get(key)
        if r is not None:
            support.current_revision_id = r.get("revision_id")
            support.current_revision_number = r.get("revision_number") or 0
        assessment.recommendation_supports.append(support)
        if r is None or r.get("action") != ACTION_AUTHOR:
            continue
        if (r.get("supporting_statement") == support.statement
                and r.get("support_provenance") == support.provenance):
            rec.text = r["recommendation_text"]
            rec.authored_revision_id = r["revision_id"]
            rec.authored_by_consultant_id = r.get("author_consultant_id")
            continue
        reason = (AUTHORED_UNAVAILABLE_STATEMENT_CHANGED
                  if r.get("supporting_statement") != support.statement
                  else AUTHORED_UNAVAILABLE_SUPPORT_CHANGED)
        assessment.unavailable_authored_recommendations.append(
            _unavailable(r, reason, rec.finding_id))
    for key in sorted(k for k in current if k not in supported):
        r = current[key]
        if r.get("action") == ACTION_AUTHOR:
            assessment.unavailable_authored_recommendations.append(
                _unavailable(r, AUTHORED_UNAVAILABLE_NOT_ELIGIBLE, None))


def _unavailable(r: dict, reason: str, finding_id: Optional[str]) -> UnavailableAuthoredRecommendation:
    return UnavailableAuthoredRecommendation(
        revision_id=r["revision_id"], subject_kind=r.get("subject_kind"),
        subject_id=r.get("subject_id"), recommendation_text=r.get("recommendation_text") or "",
        authored_by_consultant_id=r.get("author_consultant_id"), reason=reason,
        finding_id=finding_id)


def _confidence_notes(findings: List[AssessmentFinding]) -> List[str]:
    """State the confidence position as a fact about the cited evidence, never as a judgement."""
    if not findings:
        return []
    notes = []
    unreviewed = [f.evidence_id for f in findings if f.review_status == "unreviewed"]
    if unreviewed:
        notes.append(f"{len(unreviewed)} of {len(findings)} finding(s) cite evidence that no review "
                     f"has targeted; their review status is unreviewed.")
    low = [f.evidence_id for f in findings if f.reliability == "low"]
    if low:
        notes.append(f"{len(low)} of {len(findings)} finding(s) cite evidence recorded at low "
                     f"reliability.")
    missing = [f.evidence_id for f in findings if not f.statement_available]
    if missing:
        notes.append(f"{len(missing)} of {len(findings)} finding(s) have no persisted statement; "
                     f"no wording was generated for them.")
    return notes


def build_internal_assessment(report_inputs,
                              discovery: Optional[DiscoveryAssessmentContext] = None,
                              authored: Optional[List[dict]] = None) -> InternalAssessment:
    """Build an :class:`InternalAssessment` from Phase 111 reporting inputs.

    Findings keep the order the bridge produced, so the same inputs always yield the same document.
    Nothing is added that the inputs did not already carry.

    ``discovery`` (Phase 206) is attached as-is. It never reaches ``findings``,
    ``confidence_notes``, or ``limitations``. Phase 227: each of its findings with no Phase 226
    blocker adds one recommendation after the evidence-backed ones. Passing ``None`` — or a context
    with no eligible observation — leaves the assessment exactly as Phases 116–118 produced it.

    ``authored`` (Phase 228) is the engagement's stored consultant recommendation revisions. Each
    replaces the bounded wording of its finding's one recommendation while its support still
    holds. ``None`` or an empty list leaves every recommendation in the bounded wording.
    """
    engagement = report_inputs.engagement or {}
    assessment = InternalAssessment(
        engagement_id=engagement.get("engagement_id"),
        client_id=engagement.get("client_id"),
        owner_id=engagement.get("owner_id"),
        authorization_scope=engagement.get("authorization_scope"),
        audience=report_inputs.audience,
        client_facing=bool(report_inputs.client_facing_allowed),
        # Blocked unless an eligible finding produces a recommendation below.
        recommendation_status=RECOMMENDATIONS_BLOCKED,
        recommendation_blocked_reasons=list(report_inputs.recommendations_blocked_reasons),
    )

    for item in report_inputs.finding_inputs:
        assessment.findings.append(AssessmentFinding(
            finding_id=item.finding_candidate_id,
            evidence_id=item.cited_evidence_id,
            statement=item.finding_statement,
            statement_available=item.finding_statement is not None,
            source_reference_ids=[item.source_reference_id] if item.source_reference_id else [],
            review_status=item.effective_review_status,
            stored_review_status=item.stored_review_status,
            supporting_review_ids=list(item.review_support_refs),
            reliability=item.reliability,
            claim_scope=item.claim_scope,
            recommendation_eligible=bool(item.recommendation_eligible),
            recommendation_blocked_reasons=list(item.recommendation_blocked_reasons),
        ))

    statements: Dict[str, str] = {}
    for finding in assessment.findings:
        recommendation = _recommendation_for(finding)
        if recommendation is not None:
            finding.recommendation_id = recommendation.recommendation_id
            assessment.recommendations.append(recommendation)
            statements[recommendation.recommendation_id] = finding.statement
    for recommendation, statement in _observation_recommendations_with_statements(discovery):
        assessment.recommendations.append(recommendation)
        statements[recommendation.recommendation_id] = statement
    _apply_authored(assessment, statements, authored)
    if assessment.recommendations:
        assessment.recommendation_status = RECOMMENDATIONS_INTERNAL_DRAFT

    assessment.confidence_notes = _confidence_notes(assessment.findings)
    assessment.excluded_evidence = [{"evidence_id": x.evidence_id, "reason": x.reason}
                                    for x in report_inputs.excluded_evidence]

    # Limitations are carried through from what the reporting inputs already established, plus the
    # posture of each finding. Nothing new is asserted about the engagement.
    limitations = list(report_inputs.strict_engagement_packet_reasons)
    for section in report_inputs.missing_sections:
        label = section[:-len(_SUPPLY_SUFFIX)] if section.endswith(_SUPPLY_SUFFIX) else section
        limitations.append(f"not supplied: {label}")
    for finding in assessment.findings:
        if finding.review_status == "unreviewed":
            limitations.append(
                f"{finding.evidence_id} has not been reviewed, so this finding is unconfirmed.")
        if not finding.statement_available:
            limitations.append(f"{finding.evidence_id} carries no persisted statement.")
    for excluded in assessment.excluded_evidence:
        limitations.append(f"{excluded['evidence_id']} backs no finding: {excluded['reason']}.")
    assessment.limitations = limitations

    # Attached last, and only after every evidence decision above is final, so there is no order in
    # which discovery material could influence one. Its recommendations were added above from its own
    # Phase 226 eligibility only.
    assessment.discovery = discovery
    return assessment


def _trace_line(trace) -> str:
    """One readable provenance line: the person and interview first, identifiers after.

    A consultant reading this should be able to answer "where did this come from?" without knowing
    what a governance id is, so the interviewee's name leads and the raw ids follow in parentheses.
    """
    parts = []
    if trace.interviewee_name:
        parts.append(f"interview with {trace.interviewee_name}")
    elif trace.session_id:
        parts.append("recorded outside an interview")
    else:
        parts.append("recorded outside an interview")
    if trace.question_prompt:
        parts.append(f'question "{trace.question_prompt}"')
    if trace.recorded_by:
        parts.append(f"recorded by {trace.recorded_by}")
    ids = [f"observation {trace.observation_id}" if trace.observation_id else "",
           f"session {trace.session_id}" if trace.session_id else "",
           f"question {trace.question_id}" if trace.question_id else "",
           f"answer {trace.answer_id}" if trace.answer_id else ""]
    ids = [i for i in ids if i]
    line = "; ".join(parts)
    return f"{line} ({', '.join(ids)})" if ids else line


def _render_north_star(discovery: Optional[DiscoveryAssessmentContext]) -> List[str]:
    """The North Star, for orientation. It scores nothing and claims no alignment."""
    lines = [f"## {NORTH_STAR_SECTION_TITLE}", ""]
    if discovery is None or not discovery.north_star:
        return lines + [f"_{NO_NORTH_STAR_TEXT}_", ""]
    lines += [discovery.north_star, ""]
    if discovery.north_star_context:
        lines += [discovery.north_star_context, ""]
    return lines


def _render_discovery_summary(discovery: Optional[DiscoveryAssessmentContext],
                              recommended: bool = False, authored: bool = False) -> List[str]:
    """Interview coverage as counts. No completeness percentage over an ambiguous denominator."""
    lines = [f"## {DISCOVERY_SECTION_TITLE}", "",
             discovery_not_evidence_text(discovery.findings if discovery else None,
                                         lead_reviewed(discovery), recommended, authored), ""]
    if discovery is None or not discovery.available:
        return lines + [f"_{NO_DISCOVERY_TEXT}_", ""]
    coverage = discovery.coverage
    lines += [
        f"- Interviews: {coverage.total_sessions} "
        f"({coverage.completed_sessions} completed, {coverage.in_progress_sessions} in progress)",
        f"- People interviewed: {len(coverage.interviewees)}"
        + (f" — {', '.join(coverage.interviewees)}" if coverage.interviewees else ""),
    ]
    if coverage.interviewee_titles:
        lines.append(f"- Roles represented: {', '.join(coverage.interviewee_titles)}")
    lines.append(f"- Distinct questions answered: {coverage.answered_questions} "
                 f"(of {coverage.active_questions} active question(s) in the pool)")
    if coverage.branching_makes_percentage_ambiguous:
        lines.append(
            f"- Of the {coverage.unbranched_active_questions} question(s) every interview sees, "
            f"{coverage.answered_unbranched_questions} have been answered. A single percentage "
            f"across the whole pool is not reported: branching means follow-up questions are shown "
            f"only to some interviewees, so the denominator would be ambiguous.")
    lines.append("")
    for interview in coverage.sessions:
        title = f" ({interview.interviewee_title})" if interview.interviewee_title else ""
        conducted = f", conducted by {interview.conducted_by}" if interview.conducted_by else ""
        lines.append(f"- {interview.interviewee_name}{title} — {interview.status}, "
                     f"{interview.answered_count} question(s) answered{conducted}")
    lines.append("")
    return lines


def _render_discovery_findings(discovery: Optional[DiscoveryAssessmentContext]) -> List[str]:
    """Consultant observations, quoted. Each says plainly that it is not evidence."""
    lines = [f"## {DISCOVERY_FINDINGS_SECTION_TITLE}", ""]
    findings = discovery.findings if discovery else []
    if not findings:
        return lines + [f"_{NO_DISCOVERY_FINDINGS_TEXT}_", ""]
    eligibility = {e.finding_id: e for e in discovery.recommendation_eligibility}
    for index, finding in enumerate(findings, start=1):
        lines += [f"### Discovery finding {index} — {finding.finding_id}", "", finding.statement, ""]
        lines.append(f"- Category: {finding.category or 'none recorded'}")
        lines.append(f"- Source: {finding.source_type}")
        lines.append(f"- Basis: {basis_label(finding.basis)}")
        lines.append(f"- Where this came from: {_trace_line(finding.trace)}")
        if finding.low_hanging_fruit:
            lines.append(f"- Consultant flagged as low-hanging fruit: effort "
                         f"{finding.estimated_effort or 'not stated'}, value "
                         f"{finding.estimated_value or 'not stated'}")
        e = eligibility.get(finding.finding_id)
        lines += [f"- Status: {finding.status}",
                  OBSERVATION_ELIGIBLE_EVIDENCE_LINE if e is not None and e.recommendation_eligible
                  else "- Evidence status: none. This is not reviewed evidence and supports no "
                  "formal recommendation.",
                  f"- Internal only: {'yes' if finding.internal_only else 'no'}",
                  f"- Requires human review: "
                  f"{'yes' if finding.requires_human_review else 'no'}"]
        lines += _lead_review_lines(e) + [""]
    return lines


def _lead_review_lines(e) -> List[str]:
    """Phase 226: a reviewed observation's Lead review and derived eligibility. Nothing otherwise,
    so an assessment with no Lead review reads exactly as before."""
    r = e.lead_review if e is not None else None
    if r is None:
        return []
    author = ", who recorded it" if e.reviewed_by_author else ""
    if r.decision == LEAD_APPROVE:
        lines = [f"- Lead review: approved for internal reliance, reliability {r.reliability}, by "
                 f"{r.reviewer or 'an unnamed consultant'}{author}"]
    else:
        lines = [f"- Lead review: declined by {r.reviewer or 'an unnamed consultant'}{author}"]
    lines.append(f"- Recommendation eligibility: "
                 f"{'eligible' if e.recommendation_eligible else 'blocked'}")
    lines += [f"  - {reason}" for reason in e.recommendation_blocked_reasons]
    if e.recommendation_eligible:
        lines.append(f"- Internal recommendation: {recommendation_id_for(e.finding_id)}")
    return lines


def _render_low_hanging_fruit(discovery: Optional[DiscoveryAssessmentContext]) -> List[str]:
    """Consultant-flagged candidates, grouped for reading. Explicitly not a ranking."""
    lines = [f"## {LOW_HANGING_FRUIT_SECTION_TITLE}", ""]
    candidates = discovery.low_hanging_fruit if discovery else []
    if not candidates:
        return lines + [f"_{NO_LOW_HANGING_FRUIT_TEXT}_", ""]
    lines += [LOW_HANGING_FRUIT_GROUPING_TEXT, ""]
    for candidate in candidates:
        lines += [f"### {candidate.finding_id}", "", candidate.statement, ""]
        lines += [f"- Category: {candidate.category or 'none recorded'}",
                  f"- Consultant-entered effort: {candidate.estimated_effort or 'not stated'}",
                  f"- Consultant-entered value: {candidate.estimated_value or 'not stated'}",
                  f"- Where this came from: {_trace_line(candidate.trace)}",
                  "- Not an approved recommendation. The consultant's own flag on their own "
                  "observation; it requires human review before it is used with a client.", ""]
    return lines


def render_internal_assessment_markdown(assessment: InternalAssessment) -> str:
    """Render the assessment as deterministic Markdown a consultant can read or copy directly.

    The persisted statement is written **exactly as stored** — never re-wrapped, re-worded, or
    summarised. Every other line is a fixed label from this module or a stored value.
    """
    lines: List[str] = [
        f"# Internal assessment — {assessment.engagement_id}",
        "",
        f"- Status: {assessment.status}",
        f"- Audience: {assessment.audience}",
        f"- Client-facing: {'yes' if assessment.client_facing else 'no'}",
        f"- Requires human review: {'yes' if assessment.requires_human_review else 'no'}",
        f"- Owner: {assessment.owner_id}",
        f"- Client: {assessment.client_id}",
        f"- Authorization scope: {assessment.authorization_scope}",
        "",
        NOT_CLIENT_FACING_TEXT,
        "",
    ]

    # Phase 206: discovery material first, for orientation, each section labelled as consultant
    # working material. Everything after this point is the evidence-backed document, unchanged.
    lines += _render_north_star(assessment.discovery)
    lines += _render_discovery_summary(
        assessment.discovery,
        any(from_lead_reviewed_observation(r) for r in assessment.recommendations),
        any(from_lead_reviewed_observation(r) and consultant_authored(r)
            for r in assessment.recommendations))
    lines += _render_discovery_findings(assessment.discovery)
    lines += _render_low_hanging_fruit(assessment.discovery)

    lines += [f"## {SECTION_TITLES[SECTION_OPERATIONAL_FINDINGS]} "
              f"(evidence-backed, governed material)", "", EVIDENCE_MATERIAL_LABEL, ""]

    if not assessment.findings:
        lines += [NO_FINDINGS_TEXT, ""]
    for index, finding in enumerate(assessment.findings, start=1):
        lines.append(f"### Finding {index} — {finding.finding_id}")
        lines.append("")
        lines.append(finding.statement if finding.statement_available else f"_{NO_STATEMENT_TEXT}_")
        lines.append("")
        lines.append(f"- Evidence: {finding.evidence_id}")
        sources = ", ".join(finding.source_reference_ids) or "none recorded"
        lines.append(f"- Source: {sources}")
        lines.append(f"- Review status: {finding.review_status} "
                     f"(stored on the evidence record: {finding.stored_review_status})")
        supporting = ", ".join(finding.supporting_review_ids) or "none"
        lines.append(f"- Supporting reviews: {supporting}")
        lines.append(f"- Reliability: {finding.reliability}")
        lines.append(f"- Claim scope: {finding.claim_scope}")
        lines.append(f"- Recommendation eligibility: "
                     f"{'eligible' if finding.recommendation_eligible else 'blocked'}")
        lines += [f"  - {reason}" for reason in finding.recommendation_blocked_reasons]
        if finding.recommendation_id:
            lines.append(f"- Internal recommendation: {finding.recommendation_id}")
        lines.append("")

    lines += ["## Evidence and confidence", ""]
    lines += [f"- {note}" for note in assessment.confidence_notes] or (
        ["- No additional evidence-confidence caveats."] if assessment.findings
        else ["- No findings to assess."])
    lines.append("")

    lines += ["## Open limitations and unresolved questions", ""]
    lines += [f"- {item}" for item in assessment.limitations] or ["- None recorded."]
    lines.append("")

    lines += ["## Recommendations", ""]
    if not assessment.recommendations:
        lines += [f"**{assessment.recommendation_status.capitalize()}.** No recommendation is "
                  f"available from the current evidence posture, and none was drafted.", ""]
        lines += [f"- {reason}" for reason in assessment.recommendation_blocked_reasons]
        lines.append("")
    elif any(consultant_authored(r) for r in assessment.recommendations):
        authored = sum(1 for r in assessment.recommendations if consultant_authored(r))
        lines += [f"**Internal draft.** {len(assessment.recommendations)} internal "
                  f"recommendation(s), only for recommendation-eligible findings: {authored} in a "
                  f"consultant's own words, the rest in the fixed bounded wording. Internal only; "
                  f"each requires human review.", ""]
    else:
        lines += [f"**Internal draft.** {len(assessment.recommendations)} bounded internal "
                  f"recommendation(s), only for recommendation-eligible findings. Internal only; each "
                  f"requires human review.", ""]
    for rec in assessment.recommendations:
        lines += [f"### {rec.recommendation_id} — for {rec.finding_id}", "", rec.text, ""]
        if consultant_authored(rec):
            lines.append(f"- {authorship_line(rec)}")
        if from_lead_reviewed_observation(rec):
            lines += [f"- Consultant observation: {', '.join(rec.supporting_observation_ids)} "
                      f"(not evidence)",
                      f"- Lead review: {', '.join(rec.supporting_lead_review_ids)}"]
        else:
            lines += [f"- Evidence: {', '.join(rec.supporting_evidence_ids)}",
                      f"- Source: {', '.join(rec.supporting_source_ids) or 'none recorded'}",
                      f"- Supporting reviews: {', '.join(rec.supporting_review_ids) or 'none'}"]
        lines += [f"- Internal only: {'yes' if rec.internal_only else 'no'}",
                  f"- Requires human review: {'yes' if rec.requires_human_review else 'no'}", ""]
    if assessment.unavailable_authored_recommendations:
        lines += ["### Consultant recommendations not in current use", "",
                  "Kept as history. They are not in the recommendations above, the Final Report or "
                  "any new package.", ""]
        for u in assessment.unavailable_authored_recommendations:
            lines += [f"- {u.recommendation_text}",
                      f"  - For {u.subject_kind} {u.subject_id}; revision {u.revision_id} by "
                      f"consultant {u.authored_by_consultant_id or 'not recorded'}",
                      f"  - Not in use: {u.reason}"]
        lines.append("")
    return "\n".join(lines)


def authorship_line(rec: InternalRecommendation) -> str:
    """Phase 228: who wrote a consultant-authored recommendation, by identifier."""
    return (f"Written by consultant {rec.authored_by_consultant_id or 'not recorded'} "
            f"(revision {rec.authored_revision_id}); a consultant's own recommendation, not "
            f"generated by Peak")
