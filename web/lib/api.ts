import "server-only";

import { cache } from "react";
import { cookies } from "next/headers";
import { notFound, redirect } from "next/navigation";

/** Session cookie shared with the Python API (it signs and verifies the token). */
export const SESSION_COOKIE = "peak_session";

export type Role = "admin" | "consultant";
export type Consultant = { id: string; name: string; email: string; role: Role };

/** Phase 236: account lifecycle, independent of any recovery in progress. */
export type AccountStatus = "pending_activation" | "active" | "suspended" | "disabled";
/** Phase 236: what the Admin list shows for each account. Never a token, password or hash. */
export type ConsultantAccount = Consultant & {
  account_status: AccountStatus;
  recovery: {
    token_type: "password_reset" | "activation";
    state: "pending" | "completed" | "expired" | "revoked" | "failed";
    label: string;
    initiator_type: string;
    created_at: string;
    expires_at: string;
  } | null;
  password_changed_at: string | null;
};

/** Server-only: the Python API base URL. Never exposed to browser JavaScript. */
function apiBaseUrl(): string {
  return process.env.PEAK_API_BASE_URL ?? "http://127.0.0.1:8000";
}

/** Secure cookies everywhere except explicit local-HTTP development. */
export function secureCookies(): boolean {
  return process.env.PEAK_WEB_INSECURE_COOKIE !== "1";
}

/** Call the Python API from the Next.js server, forwarding the session cookie. */
export async function apiFetch(path: string, init: RequestInit = {}): Promise<Response> {
  const token = (await cookies()).get(SESSION_COOKIE)?.value;
  const headers = new Headers(init.headers);
  if (token) headers.set("cookie", `${SESSION_COOKIE}=${token}`);
  if (init.body) headers.set("content-type", "application/json");
  return fetch(`${apiBaseUrl()}${path}`, { ...init, headers, cache: "no-store" });
}

/**
 * The signed-in consultant, verified by the Python API on every request.
 * Redirects to /login when there is no valid session. Memoized per render pass.
 */
export const requireConsultant = cache(async (): Promise<Consultant> => {
  const res = await apiFetch("/auth/me");
  if (res.status === 401) redirect("/login");
  if (!res.ok) throw new Error(`Peak API /auth/me failed (${res.status})`);
  return (await res.json()).consultant as Consultant;
});

// --- Phase 202: client and engagement workspace ----------------------------------------------

export type KeyPerson = { name: string; role: string | null; email: string | null; phone: string | null };
export type EngagementStatus = "active" | "on_hold" | "closed";

export type ClientSummary = {
  id: string;
  organization_label: string;
  city: string | null;
  country: string | null;
  contact_name: string | null;
  /** Phase 215: an Admin-created internal test client (reserved namespace). */
  internal_test: boolean;
  /** Active (not retired) engagements only. */
  engagement_count: number;
};

/** Phase 215: machine-readable source state; `internal_test` marks test material, never real-client data. */
export type SourceMarker = {
  engagement_classification: "real_client" | "internal_test";
  source_status: "active" | "deleted";
};

export type Engagement = {
  id: string;
  engagement_label: string | null;
  objective: string | null;
  status: string | null;
  current_phase: string | null;
  client: { id: string; name: string | null };
  assigned_consultant: { id: string; name: string | null } | null;
  deleted_at: string | null;
} & SourceMarker;

export type Client = {
  id: string;
  internal_test: boolean;
  organization_label: string;
  description: string | null;
  address_line1: string | null;
  address_line2: string | null;
  city: string | null;
  region: string | null;
  postal_code: string | null;
  country: string | null;
  contact_name: string | null;
  contact_title: string | null;
  contact_email: string | null;
  contact_phone: string | null;
  key_personnel: KeyPerson[];
  engagements: Engagement[];
};

export type ConsultantOption = { id: string; name: string };

/** Phase 235: one GET per path per render pass, so a shared layout (the engagement navigation) and its
 *  page read the same record once. Results are read-only; a new request (e.g. after an action) refetches. */
const getOnce = cache(async (path: string): Promise<{ status: number; ok: boolean; body: unknown }> => {
  const res = await apiFetch(path);
  return { status: res.status, ok: res.ok, body: res.ok ? await res.json() : null };
});

/** GET a workspace resource: 401 -> /login, 404 -> not-found page. */
export async function apiGet<T>(path: string): Promise<T> {
  const res = await getOnce(path);
  if (res.status === 401) redirect("/login");
  if (res.status === 404) notFound();
  if (!res.ok) throw new Error(`Peak API ${path} failed (${res.status})`);
  return res.body as T;
}

// --- Phase 204: discovery / interview workflow ------------------------------------------------

export type AnswerType = "short_text" | "long_text" | "yes_no" | "single_choice";
export type Level = "low" | "medium" | "high";

export type Question = {
  id: string;
  prompt: string;
  category: string;
  answer_type: AnswerType;
  choices: string[];
  display_order: number;
  active: boolean;
  branch: { question_id: string; operator: "equals" | "not_equals"; value: string } | null;
  /** Phase 216: seeded Peak Method question, editable only by an Admin. */
  canonical: boolean;
  seed_key: string | null;
  /** Canonical or global (no engagement): created, edited and deactivated only by an Admin. */
  admin_controlled: boolean;
  /** Supplemental-question provenance: the engagement it was added in (asked only there). */
  engagement_id: string | null;
  added_by_consultant_id: string | null;
  rationale: string | null;
  domain: string | null;
  finding_classes: string[];
  created_at: string | null;
  /** Derived, never stored: answers with text, and observations that name the question. */
  usage?: { answered: number; observations: number };
};

/** Phase 216: what a consultant observation rests on. Never makes it evidence. */
export type ObservationBasis = "testimony" | "observed" | "document" | "measured" | "inferred";

export type SessionSummary = {
  id: string;
  interviewee_name: string;
  interviewee_title: string | null;
  status: "in_progress" | "completed";
  conducted_by: string | null;
  started_at: string;
  answered_count: number;
};

export type Observation = {
  id: string;
  engagement_id: string;
  category: string | null;
  observation_text: string;
  low_hanging_fruit: boolean;
  estimated_effort: Level | null;
  estimated_value: Level | null;
  basis: ObservationBasis | null;
  question: { id: string; prompt: string | null; category: string | null } | null;
  session: { id: string; interviewee_name: string } | null;
  /** Phase 222: the phase task it was recorded during; null or absent for other observations. */
  origin?: ObservationOrigin | null;
  recorded_by: string | null;
  created_at: string | null;
};

/** Phase 222: where a work observation was made. Titles are null if the record cannot be read. */
export type ObservationOrigin = {
  phase_id: string;
  phase_title: string | null;
  task_id: string;
  task_title: string | null;
  task_sequence: number | null;
  /** Phase 224: written after the task resolved or the phase completed. Derived on each read. */
  written_after_work?: boolean;
};

export type QuestionOption = { id: string; prompt: string; category: string };

export type Discovery = {
  engagement_id: string;
  discovery_enabled: boolean;
  north_star: string | null;
  north_star_context: string | null;
  key_personnel: KeyPerson[];
  sessions: SessionSummary[];
  observations: Observation[];
  questions: QuestionOption[];
};

export type InterviewSession = {
  id: string;
  status: "in_progress" | "completed";
  interviewee_name: string;
  interviewee_title: string | null;
  notes: string | null;
  conducted_by: string | null;
  started_at: string;
  completed_at: string | null;
  engagement: { id: string; name: string | null };
  client: { id: string; name: string | null };
  questions: (Question & { answer: string | null })[];
  history: { question_id: string; prompt: string; answer: string | null }[];
};

// --- Phase 206: internal assessment (read-only, derived) --------------------------------------

/** Where one piece of discovery material came from. Names first; raw ids for detail only. */
export type DiscoveryTrace = {
  session_id: string | null;
  interviewee_name: string | null;
  observation_id: string | null;
  question_id: string | null;
  answer_id: string | null;
  question_prompt: string | null;
  recorded_by: string | null;
  recorded_by_consultant_id: string | null;
};

/**
 * A consultant-recorded discovery finding. Deliberately has no `recommendation_eligible`,
 * `review_status` or `reliability`: those belong to evidence-backed findings only.
 */
export type DiscoveryFinding = {
  finding_id: string;
  statement: string;
  category: string | null;
  source_type: "discovery_observation" | "direct_structured_answer";
  source_ids: string[];
  trace: DiscoveryTrace;
  low_hanging_fruit: boolean;
  estimated_effort: Level | null;
  estimated_value: Level | null;
  basis: ObservationBasis | null;
  status: string;
  internal_only: boolean;
  requires_human_review: boolean;
};

export type LowHangingFruitCandidate = {
  finding_id: string;
  statement: string;
  category: string | null;
  estimated_effort: Level | null;
  estimated_value: Level | null;
  trace: DiscoveryTrace;
  basis: ObservationBasis | null;
  internal_only: boolean;
  requires_human_review: boolean;
};

export type InterviewCoverage = {
  total_sessions: number;
  completed_sessions: number;
  in_progress_sessions: number;
  interviewees: string[];
  interviewee_titles: string[];
  answered_questions: number;
  active_questions: number;
  unbranched_active_questions: number;
  answered_unbranched_questions: number;
  /** True when follow-up branching makes a single pool-wide percentage misleading. */
  branching_makes_percentage_ambiguous: boolean;
  sessions: {
    session_id: string;
    interviewee_name: string;
    interviewee_title: string | null;
    status: string;
    conducted_by: string | null;
    answered_count: number;
  }[];
};

export type DiscoveryAssessmentContext = {
  engagement_id: string | null;
  available: boolean;
  north_star: string | null;
  north_star_context: string | null;
  workspace_stamped: boolean;
  coverage: InterviewCoverage;
  findings: DiscoveryFinding[];
  low_hanging_fruit: LowHangingFruitCandidate[];
  /** Phase 226: one per finding, derived from the Lead's reviews. Absent before the Phase 226 API. */
  recommendation_eligibility?: DiscoveryRecommendationEligibility[];
  status: string;
  internal_only: boolean;
  requires_human_review: boolean;
};

// --- Phase 226: Lead review of an observation ---------------------------------------------------

export type LeadReviewDecision = "approve_internal" | "decline";

export type LeadReviewView = {
  review_id: string;
  review_number: number;
  decision: LeadReviewDecision;
  reliability: Level | null;
  reviewer: string | null;
  reviewer_consultant_id: string | null;
  statement_matches: boolean;
};

/** Whether a discovery-derived finding may support a recommendation. Derived; drafts nothing. */
export type DiscoveryRecommendationEligibility = {
  finding_id: string;
  observation_id: string | null;
  recommendation_eligible: boolean;
  recommendation_blocked_reasons: string[];
  lead_review: LeadReviewView | null;
  reviewed_by_author: boolean;
  internal_only: boolean;
};

export type LeadReviewState = {
  observation_id: string;
  engagement_id: string;
  statement_hash: string;
  lead: { id: string; name: string | null } | null;
  you_are_lead: boolean;
  history: {
    review_id: string; review_number: number; decision: LeadReviewDecision; reliability: Level | null;
    reviewer: string | null; statement_matches: boolean; created_at: string | null;
  }[];
  eligibility: DiscoveryRecommendationEligibility | null;
};

/** An observation's Lead reviews, or null when the API predates Phase 226 or cannot be read. */
export async function getLeadReview(observationId: string): Promise<LeadReviewState | null> {
  let res: Response;
  try {
    res = await apiFetch(`/observations/${encodeURIComponent(observationId)}/lead-review`);
  } catch {
    return null;
  }
  if (res.status === 401) redirect("/login");
  if (!res.ok) return null;
  const state = (await res.json().catch(() => null))?.lead_review;
  return state && typeof state.statement_hash === "string" ? (state as LeadReviewState) : null;
}

/** An evidence-backed finding. This is the governed side: it carries review and eligibility. */
export type AssessmentFinding = {
  finding_id: string;
  evidence_id: string;
  statement: string | null;
  statement_available: boolean;
  source_reference_ids: string[];
  review_status: string;
  stored_review_status: string | null;
  supporting_review_ids: string[];
  reliability: string | null;
  claim_scope: string | null;
  recommendation_eligible: boolean;
  recommendation_blocked_reasons: string[];
  recommendation_id: string | null;
};

export type InternalRecommendation = {
  recommendation_id: string;
  finding_id: string;
  text: string;
  supporting_evidence_ids: string[];
  supporting_source_ids: string[];
  supporting_review_ids: string[];
  internal_only: boolean;
  requires_human_review: boolean;
  /** Phase 227: set only for a recommendation resting on a Lead-reviewed observation (not evidence). */
  supporting_observation_ids?: string[];
  supporting_lead_review_ids?: string[];
  /** Phase 228: set only when the text is a consultant's own words, from this stored revision. */
  authored_revision_id?: string | null;
  authored_by_consultant_id?: string | null;
};

// --- Phase 228: consultant-authored recommendations -------------------------------------------

export type RecommendationSubjectKind = "evidence" | "observation";

/** What one eligible finding's recommendation rests on. Derived; a write must name `support_hash`. */
export type RecommendationSupport = {
  recommendation_id: string;
  finding_id: string;
  subject_kind: RecommendationSubjectKind;
  subject_id: string;
  statement: string;
  provenance: Record<string, string[]>;
  support_hash: string;
  current_revision_id: string | null;
  current_revision_number: number;
};

/** A consultant's current recommendation that cannot be used now, kept as history. */
export type UnavailableAuthoredRecommendation = {
  revision_id: string;
  subject_kind: RecommendationSubjectKind;
  subject_id: string;
  recommendation_text: string;
  authored_by_consultant_id: string | null;
  reason: string;
  finding_id: string | null;
};

export type RecommendationRevision = {
  revision_id: string;
  revision_number: number;
  action: "author" | "withdraw";
  recommendation_text: string | null;
  supporting_statement: string;
  author_consultant_id: string;
  author: string | null;
  created_at: string | null;
};

export type InternalAssessment = {
  engagement_id: string | null;
  client_id: string | null;
  owner_id: string | null;
  authorization_scope: string | null;
  audience: string;
  status: string;
  client_facing: boolean;
  requires_human_review: boolean;
  findings: AssessmentFinding[];
  confidence_notes: string[];
  excluded_evidence: { evidence_id: string; reason: string }[];
  limitations: string[];
  recommendation_status: string;
  recommendation_blocked_reasons: string[];
  recommendations: InternalRecommendation[];
  /** Phase 228: absent before 228. */
  recommendation_supports?: RecommendationSupport[];
  unavailable_authored_recommendations?: UnavailableAuthoredRecommendation[];
  /** Null when the engagement has no discovery material. */
  discovery: DiscoveryAssessmentContext | null;
};

export type AssessmentResponse = {
  engagement: Engagement;
  assessment: InternalAssessment;
  markdown: string;
  /** Phase 221: captures each observation's consultant linked, by observation id. Absent before 221. */
  observation_evidence?: Record<string, LinkedEvidence[]>;
  /** Phase 222: the phase task each work observation was recorded during. Absent before 222. */
  observation_origins?: Record<string, ObservationOrigin>;
  /** Phase 228: each finding's consultant recommendation revisions, newest first, keyed "kind:subject". */
  recommendation_history?: Record<string, RecommendationRevision[]>;
  /** Phase 229: roadmap items proposed from each recommendation revision, keyed by revision id. */
  recommendation_roadmap_items?: Record<string, LinkedRoadmapItem[]>;
};

/** Phase 229: a roadmap item proposed from a recommendation, as listed beside the assessment. */
export type LinkedRoadmapItem = { id: string; title: string; status: RoadmapStatus };

/** Phase 229: whether a roadmap item's source recommendation is still the one in use, and why not. */
export type RecommendationSourceStatus =
  | "current" | "superseded" | "withdrawn" | "not_eligible" | "finding_changed" | "unavailable";

/** Phase 229: the exact recommendation revision a roadmap item was proposed from. Derived on each read. */
export type RecommendationSource = RecommendationRevision & {
  subject_kind: "evidence" | "observation";
  subject_id: string;
  current: boolean;
  status: RecommendationSourceStatus;
  status_text: string;
  finding_id: string | null;
  /** The revision now in use for the same finding, if there is one. */
  subject_current_revision_id: string | null;
};

// --- Phase 208: final report foundation (internal, derived, read-only) -------------------------

export type ReportSectionKey =
  | "executive_overview"
  | "discovery_summary"
  | "low_hanging_fruit"
  | "evidence_findings"
  | "recommendations"
  | "limitations";

/** Consecutive candidates sharing the consultant's entered value and effort. Not a tier or rank. */
export type LowHangingFruitGroup = {
  estimated_value: Level | null;
  estimated_effort: Level | null;
  label: string;
  candidates: LowHangingFruitCandidate[];
};

export type FinalReport = {
  kind: string;
  status: string;
  audience: string;
  client_facing: boolean;
  approved_for_client: boolean;
  requires_human_review: boolean;
  section_order: ReportSectionKey[];
  section_titles: Record<ReportSectionKey, string>;
  executive_overview: {
    engagement_id: string | null;
    engagement_label: string | null;
    client_id: string | null;
    client_name: string | null;
    north_star: string | null;
    north_star_context: string | null;
    summary: string[];
  };
  discovery_summary: {
    material: string;
    available: boolean;
    coverage: InterviewCoverage | null;
    findings: DiscoveryFinding[];
    limitations: string[];
  };
  low_hanging_fruit: {
    material: string;
    grouping_note: string;
    not_ranked_note: string;
    groups: LowHangingFruitGroup[];
  };
  evidence_findings: {
    material: string;
    findings: AssessmentFinding[];
    confidence_notes: string[];
    excluded_evidence: { evidence_id: string; reason: string }[];
  };
  recommendations: {
    material: string;
    status: string;
    recommendations: InternalRecommendation[];
    blocked_reasons: string[];
  };
  limitations: {
    boundary_statements: string[];
    assessment_limitations: string[];
    discovery_limitations: string[];
  };
};

export type FinalReportResponse = {
  engagement: Engagement;
  report: FinalReport;
  markdown: string;
};

// --- Phase 213: release packages, two-stage approval and release (internal only) -------------

export type PackageState =
  | "prepared" | "lead_approved" | "final_approved" | "released" | "superseded" | "rejected";

export type PersonRef = { id: string; name: string | null };

export type ApprovalDecision = {
  id: string;
  decision: "approved" | "rejected";
  by: PersonRef;
  at: string | null;
  note: string | null;
  package_hash: string;
  content_hash: string;
  /** The client-facing rendition this person reviewed; the decision covers the whole package. */
  reviewed_rendition: "web" | "docx";
  designation_id: string | null;
};

export type Designation = {
  id: string;
  number: number;
  consultant: PersonRef;
  by: PersonRef;
  at: string | null;
  supersedes_designation_id: string | null;
};

export type Rendition = {
  id: string;
  media_type: string;
  file_name: string | null;
  rendered_by: string;
  byte_length: number;
  rendition_hash: string;
};

/**
 * One release package: an immutable report version bound to its stored web and DOCX renditions,
 * and its approval chain. Internal: never part of client-facing output.
 */
export type ReleasePackage = {
  id: string;
  artifact_id: string;
  engagement_id: string;
  package_number: number;
  artifact_version_id: string;
  version_number: number | null;
  content_hash: string;
  package_hash: string;
  hash_verified: boolean;
  /** Why the stored renditions are not client-facing; empty when the package can be approved. */
  client_problems: string[];
  renditions: { web?: Rendition; docx?: Rendition };
  created_by: PersonRef | null;
  created_at: string | null;
  supersedes_package_id: string | null;
  superseded_by_package_id: string | null;
  state: PackageState;
  lead_decision: ApprovalDecision | null;
  final_decision: ApprovalDecision | null;
  current_designation: { id: string; consultant: PersonRef; by: PersonRef; at: string | null } | null;
  designations: Designation[];
  release: { id: string; by: PersonRef; at: string | null; package_hash: string } | null;
  source: SourceMarker | null;
};

export type FinalReportReview = {
  engagement_id: string;
  artifact_id: string | null;
  packages: ReleasePackage[];
  draft_content_hash: string | null;
  draft_matches_latest: boolean;
};

/** Phase 232: a proposal's release packages (the Phase 213 chain) and whether its latest version can be packaged. */
export type ProposalReview = {
  proposal_id: string;
  engagement_id: string;
  latest_version: { id: string; version_number: number; content_hash: string } | null;
  can_prepare: boolean;
  prepare_blockers: string[];
  latest_package_matches_latest_version: boolean;
  released_package_id: string | null;
  packages: ReleasePackage[];
  /** Phase 233: whether a consultant-recorded client acceptance is in force. */
  client_acceptance: boolean;
  /** Phase 234: whether any phase was authorized from this proposal's recorded acceptance. */
  authorized_work: boolean;
};

/** Phase 233: one append-only record of a client's acceptance of a released proposal. */
export type AcceptanceRecord = {
  id: string;
  record_number: number;
  action: "accept" | "correct" | "void";
  supersedes_acceptance_id: string | null;
  release_package_id: string;
  release_id: string;
  artifact_version_id: string;
  package_number: number | null;
  version_number: number | null;
  content_hash: string;
  package_hash: string;
  accepted_by_name: string | null;
  accepted_by_capacity: string | null;
  accepted_on: string | null;
  acceptance_method: string | null;
  acceptance_method_label: string | null;
  supporting_reference: string | null;
  reason: string | null;
  verification_status: "consultant_recorded";
  recorded_by: PersonRef;
  recorded_at: string | null;
  /** Whether the record concerns the proposal's current release. */
  for_current_release: boolean;
};

/** Phase 233: a proposal's client-acceptance state and its full record history (newest first). */
export type ProposalAcceptanceState = {
  proposal_id: string;
  engagement_id: string;
  current_release: {
    release_package_id: string; package_number: number; version_number: number; release_id: string;
    package_hash: string; released_at: string | null;
  } | null;
  current_acceptance_id: string | null;
  acceptance: AcceptanceRecord | null;
  history: AcceptanceRecord[];
  can_record: boolean;
  record_blockers: string[];
  authorized_consultant_ids: string[];
  status: {
    released: boolean;
    client_acceptance_recorded: boolean;
    acceptance_applies_to_current_release: boolean;
  } & WorkAuthorizationStatus;
  verification_text: string;
  no_work_authorized_text: string;
  methods: Record<string, string>;
};

/** Phase 234: derived from persisted work authorization records only. */
export type WorkAuthorizationStatus = {
  work_authorized: boolean;
  authorized_phase_count: number;
  authorizations_for_superseded_acceptance: number;
};

/** Phase 234: one roadmap item of the accepted proposal, its phase, and whether it may be authorized now. */
export type WorkItem = {
  roadmap_item_id: string;
  title: string | null;
  roadmap_status: string | null;
  suitability: string;
  phase: { id: string; title: string; status: PhaseStatus; authorized_at: string | null } | null;
  authorization_id: string | null;
  eligible: boolean;
  can_authorize: boolean;
  blockers: string[];
};

/** Phase 234: one phase authorized from a recorded client acceptance. Immutable; flagged for review, never rewritten. */
export type WorkAuthorizationRecord = {
  id: string;
  acceptance_id: string;
  acceptance_record_number: number | null;
  artifact_version_id: string;
  release_package_id: string;
  release_id: string;
  content_hash: string;
  package_hash: string;
  roadmap_item_id: string;
  roadmap_item_title: string | null;
  phase_id: string;
  phase_title: string | null;
  phase_status: PhaseStatus | null;
  phase_reused: boolean;
  authorization_basis: string;
  authorization_reference: string | null;
  authorized_by: { id: string; name: string | null };
  authorized_at: string | null;
  needs_review: boolean;
  review_reasons: string[];
};

/** Phase 234: work authorization from an accepted proposal. */
export type ProposalWorkState = {
  proposal_id: string;
  engagement_id: string;
  acceptance: {
    id: string; record_number: number; release_package_id: string; artifact_version_id: string;
    package_hash: string; accepted_by_name: string; accepted_by_capacity: string; accepted_on: string;
    acceptance_method: string; acceptance_method_label: string | null; supporting_reference: string;
  } | null;
  blockers: string[];
  can_authorize: boolean;
  actor_may_authorize: boolean;
  items: WorkItem[];
  history: WorkAuthorizationRecord[];
  status: WorkAuthorizationStatus;
  separate_act_text: string;
};

/** The stored web rendition's exact HTML, for review. Never re-rendered. */
export async function getWebRendition(packageId: string): Promise<string> {
  const res = await apiFetch(`/release-packages/${encodeURIComponent(packageId)}/web`);
  if (res.status === 401) redirect("/login");
  if (!res.ok) throw new Error(`Peak API web rendition failed (${res.status})`);
  return res.text();
}

// --- Phase 217/218: engagement phases and guided work plans ------------------------------------

export type PhaseStatus = "planned" | "authorized" | "completed";
export type TaskStatus = "suggested" | "open" | "in_progress" | "completed" | "not_applicable";
/** The record kinds a consultant can enter today. Photo and document capture is reserved. */
export type WorkRecordKind = "note" | "interview_response" | "measurement" | "mismatch";
export type RecordKind = WorkRecordKind | "photo" | "document_photo" | "document";

export type PhaseAuthorization = {
  basis: string | null;
  reference: string | null;
  authorized_by: string | null;
  authorized_at: string | null;
};

export type EngagementPhaseSummary = {
  id: string;
  engagement_id: string;
  title: string;
  scope_summary: string;
  status: PhaseStatus;
  origin: "roadmap_item" | "manual";
  roadmap_item_id: string | null;
  origin_note: string | null;
  authorized: boolean;
  authorization: PhaseAuthorization | null;
  work_plan_status: "not_started" | "draft" | "active" | "closed";
  completed_at: string | null;
  created_at: string | null;
};

/** What a consultant recorded while doing a task. Insert-only; a correction supersedes. */
export type TaskRecord = {
  id: string;
  task_id: string;
  record_kind: RecordKind;
  record_text: string;
  structured: Record<string, string | number>;
  basis: ObservationBasis | null;
  supersedes_record_id: string | null;
  superseded_by: string | null;
  recorded_by: string | null;
  created_at: string | null;
};

export type TaskRef = { task_id: string; sequence: number; title: string };

/** Decided by the API's rules; the UI shows it and never re-derives it. */
export type TaskWorkState = {
  /** Conditional task: true/false once its condition task is resolved, null while pending. */
  applies: boolean | null;
  prerequisites: (TaskRef & { resolved: boolean })[];
  condition_task: TaskRef | null;
  record_missing: boolean;
  completion_blockers: { code: string; message: string }[];
};

export type PhaseTask = {
  id: string;
  phase_id: string;
  sequence: number;
  title: string;
  instructions: string;
  why_it_matters: string | null;
  what_to_observe: string | null;
  suggested_evidence: RecordKind[];
  follow_up_questions: string[];
  expected_result: string | null;
  required: boolean;
  requires_record: boolean;
  condition: { task_id: string; record_kind: RecordKind } | null;
  origin: "peak_method" | "consultant" | "si_suggested";
  /** Template step key ("template.step") for a Peak Method task; null otherwise. */
  template_key: string | null;
  inclusion_reason: string | null;
  added_after_authorization: boolean;
  status: TaskStatus;
  result_summary: string | null;
  not_applicable_reason: string | null;
  completed_by: string | null;
  completed_at: string | null;
  records: TaskRecord[];
  work_state: TaskWorkState;
};

export type ReadinessItem = {
  code: string;
  reason_text: string | null;
  task_id?: string;
  sequence?: number;
  title?: string;
};

export type PhaseReadiness = {
  ready: boolean;
  phase_status: PhaseStatus;
  required_tasks: number;
  required_resolved: number;
  blocking: ReadinessItem[];
  notes: ReadinessItem[];
  rule: string;
};

export type EngagementPhaseDetail = EngagementPhaseSummary & {
  roadmap_item: { id: string; title: string; status: string } | null;
  tasks: PhaseTask[];
  readiness: PhaseReadiness;
};

// --- Phase 219: roadmap and phase setup ----------------------------------------------------------

export type RoadmapStatus = "proposed" | "accepted" | "deferred" | "declined" | "superseded";
export type RoadmapDecision = "proposed" | "accepted" | "deferred" | "declined";

/** Proposed future work, stored on the engagement's roadmap. Advisory: never authorized work. */
export type RoadmapItem = {
  id: string;
  sequence: number;
  title: string;
  problem_framing: string;
  rationale: string;
  expected_outcome: string;
  source_observation_ids: string[];
  origin: "peak_method" | "consultant" | "si_suggested";
  template_key: string | null;
  status: RoadmapStatus;
  status_note: string | null;
  supersedes_item_id: string | null;
  decided_at: string | null;
  created_at: string | null;
  /** Decided by the API's rules: the statuses a decision may set now. */
  decisions: RoadmapDecision[];
  revisable: boolean;
  /** The phase created from this item, if any. */
  phase_id: string | null;
  decided_by: string | null;
  /** Phase 229: the recommendation revision this item was proposed from, kept for good. */
  source_recommendation_revision_id?: string | null;
  /** Phase 229: that revision, and whether it is still the recommendation in use. */
  source_recommendation?: RecommendationSource | null;
  /** Phase 229: decided by the API's rules: whether a phase may be created from this item now. */
  can_create_phase?: boolean;
};

/** Computed by Peak from discovery observations each time; nothing is stored until it is added. */
export type RoadmapSuggestion = {
  template_key: string;
  title: string;
  problem_framing: string;
  rationale: string;
  expected_outcome: string;
  source_observation_ids: string[];
  grounding: string;
};

export type Roadmap = {
  engagement_id: string;
  /** False for engagements created outside the consultant workspace (no roadmap work there). */
  enabled: boolean;
  items: RoadmapItem[];
  superseded: RoadmapItem[];
  suggestions: RoadmapSuggestion[];
};

/** A Peak Method phase template: the starting work plan for a phase. */
export type PhaseTemplate = {
  template_key: string;
  title: string;
  problem_framing: string;
  expected_outcome: string;
  scope_summary: string;
  tasks: { sequence: number; title: string; required: boolean }[];
};

// --- Phase 220: guided evidence capture ----------------------------------------------------------

export type EvidenceKind = "photo" | "document_photo";

/** A photo or document photo captured on a task. Material only: Peak draws no conclusion from it. */
export type TaskEvidence = {
  id: string;
  task_id: string;
  phase_id: string;
  evidence_kind: EvidenceKind;
  caption: string | null;
  media_type: string;
  byte_length: number;
  content_hash: string;
  task_record: { id: string; record_kind: RecordKind; created_at: string | null } | null;
  supersedes_evidence_id: string | null;
  superseded_by: string | null;
  uploaded_by: string | null;
  created_at: string | null;
  interpreted: false;
  /** API-relative, short-lived signed path to view the original bytes. */
  content_path: string;
};

export type EvidenceUpload =
  | { available: true; path: string; grant: string; max_bytes: number; media_types: string[] }
  | { available: false; reason: string };

export type TaskEvidenceResponse = {
  task_id: string;
  phase_id: string;
  evidence: TaskEvidence[];
  upload: EvidenceUpload;
};

/**
 * Phase 220: a task's captured evidence, or null when it cannot be had right now: the API is
 * unreachable, does not have the evidence route yet (an API deployed before Phase 220), errors, or
 * answers with something else. Evidence is optional on the task page, so this never calls
 * notFound() or throws; only a missing session still goes to /login. A plain GET: reads only.
 */
export async function getTaskEvidence(taskId: string): Promise<TaskEvidenceResponse | null> {
  let res: Response;
  try {
    res = await apiFetch(`/tasks/${encodeURIComponent(taskId)}/evidence`);
  } catch {
    return null;
  }
  if (res.status === 401) redirect("/login");
  if (!res.ok) return null;
  const ev = (await res.json().catch(() => null))?.task_evidence;
  return ev && Array.isArray(ev.evidence) && ev.upload ? (ev as TaskEvidenceResponse) : null;
}

/** Phase 222: the observations recorded during one task, and whether recording is open now. */
export type TaskObservations = {
  task_id: string;
  phase_id: string;
  engagement_id: string;
  observations: Observation[];
  recording_closed: { code: string; message: string } | null;
};

/** Optional: null when the API cannot list them (for example an API before Phase 222). */
export async function getTaskObservations(taskId: string): Promise<TaskObservations | null> {
  let res: Response;
  try {
    res = await apiFetch(`/tasks/${encodeURIComponent(taskId)}/observations`);
  } catch {
    return null;
  }
  if (res.status === 401) redirect("/login");
  if (!res.ok) return null;
  const out = (await res.json().catch(() => null))?.task_observations;
  return out && Array.isArray(out.observations) ? (out as TaskObservations) : null;
}

/**
 * Server-only: the API origin the browser reaches for evidence uploads and views. Photos go straight
 * to the API because the web tier's request and response size limits are too small for them.
 */
export function apiPublicUrl(): string {
  return (process.env.PEAK_API_PUBLIC_URL ?? apiBaseUrl()).replace(/\/+$/, "");
}

// --- Phase 221: evidence referencing -------------------------------------------------------------

/** A capture as a reference from an observation: what it is and where it came from. */
export type EvidenceReference = {
  id: string;
  evidence_kind: EvidenceKind;
  caption: string | null;
  media_type: string;
  task: { id: string; title: string | null; phase_id: string };
  uploaded_by: string | null;
  created_at: string | null;
  /** True once the capture was replaced on its task. A link stays on the capture chosen. */
  superseded: boolean;
  superseded_by: string | null;
  interpreted: false;
  /** API-relative, short-lived signed path to view the original bytes. */
  content_path: string;
};

export type LinkedEvidence = EvidenceReference & { linked_by: string | null; linked_at: string | null };

export type EngagementEvidence = {
  engagement_id: string;
  /** Current captures (not replaced) an observation can link, newest first. */
  available: EvidenceReference[];
  /** Each observation's linked captures, by when linked, then when captured. */
  links: Record<string, LinkedEvidence[]>;
};

/**
 * Phase 221: an engagement's linkable captures and observation links, or null when they cannot be
 * had right now (an API before Phase 221, an error, or no answer). Linking is optional on every
 * page that uses it, so this never calls notFound() or throws; a missing session goes to /login.
 */
export async function getEngagementEvidence(engagementId: string): Promise<EngagementEvidence | null> {
  let res: Response;
  try {
    res = await apiFetch(`/engagements/${encodeURIComponent(engagementId)}/evidence`);
  } catch {
    return null;
  }
  if (res.status === 401) redirect("/login");
  if (!res.ok) return null;
  const ev = (await res.json().catch(() => null))?.engagement_evidence;
  return ev && Array.isArray(ev.available) && ev.links ? (ev as EngagementEvidence) : null;
}

// --- Phase 223: phase work record ----------------------------------------------------------------

export type WorkOutcome = "completed" | "not_applicable" | "does_not_apply" | "open";

/** One agreed task as recorded: its outcome and what was recorded, captured and observed on it. */
export type WorkRecordTask = {
  id: string;
  sequence: number;
  title: string;
  required: boolean;
  status: TaskStatus;
  outcome: WorkOutcome;
  added_after_authorization: boolean;
  result_summary: string | null;
  not_applicable_reason: string | null;
  completed_by: string | null;
  completed_at: string | null;
  /** Every record, corrections included; earlier versions carry ``superseded_by``. */
  records: TaskRecord[];
  /** Current captures (not replaced), oldest first. */
  captures: EvidenceReference[];
  replaced_captures: number;
  /** Observations written during this task, oldest first. */
  observations: Observation[];
};

/** Phase 224: what has and has not been written as an observation. Derived; never a state. */
export type AssessmentHandoff = {
  open: boolean;
  observations: number;
  written_after_work: number;
  without_observation: { task_id: string; sequence: number; title: string }[];
  rule: string;
  stored: false;
  interpreted: false;
};

/**
 * Phase 223: everything recorded during one phase, composed by the API on request from the Phase
 * 217–222 records. Nothing in it is generated, summarized or stored.
 */
export type PhaseWorkRecord = {
  phase: EngagementPhaseSummary & {
    completed_by: string | null;
    roadmap_item: { id: string; title: string } | null;
  };
  engagement: { id: string; engagement_label: string | null; client_name: string | null };
  readiness: PhaseReadiness;
  totals: {
    tasks: number; completed: number; not_applicable: number; does_not_apply: number; open: number;
    records: number; corrected_records: number; captures: number; replaced_captures: number;
    observations: number; linked_captures: number;
  };
  tasks: WorkRecordTask[];
  suggested_not_accepted: number;
  /** Each observation's linked captures, as in Phase 221. */
  evidence_links: Record<string, LinkedEvidence[]>;
  composition: { rule: string; stored: false; interpreted: false };
  /** Absent from an API before Phase 224. */
  assessment_handoff?: AssessmentHandoff;
};

/** Optional: null when the API cannot compose it (for example an API before Phase 223). */
export async function getPhaseWorkRecord(phaseId: string): Promise<PhaseWorkRecord | null> {
  let res: Response;
  try {
    res = await apiFetch(`/phases/${encodeURIComponent(phaseId)}/work-record`);
  } catch {
    return null;
  }
  if (res.status === 401) redirect("/login");
  if (!res.ok) return null;
  const out = (await res.json().catch(() => null))?.work_record;
  return out && Array.isArray(out.tasks) && out.totals ? (out as PhaseWorkRecord) : null;
}

// --- Phase 230: draft proposals (internal; never client-facing) ------------------------------

/** Phase 231: the fees and payment terms a consultant proposes, as saved. Amounts are exact decimal text. */
export type ProposalCommercialTerms = {
  pricing_method: "fixed_fee" | "hourly";
  currency: "USD";
  fixed_fee?: string;
  hourly_rate?: string;
  estimated_hours?: string;
  payment_schedule: string[];
  payment_terms: string | null;
};

/** Phase 231: the composed fee block. A fixed fee is the total; an hourly total is always an estimate. */
export type ProposalFees = {
  currency: "USD";
  pricing_method: "fixed_fee" | "hourly";
  fixed_fee?: string;
  total_fees?: string;
  hourly_rate?: string;
  estimated_hours?: string;
  estimated_total_fees?: string;
  calculation?: string;
  total_is_estimate: boolean;
  fee_statement: string;
  payment_schedule: string[];
  payment_terms: string | null;
};

/** The consultant's working content: framing, the selected roadmap item ids and (Phase 231) any commercial terms. */
export type ProposalDraftContent = {
  title: string;
  roadmap_item_ids: string[];
  business_objectives: string | null;
  problem_or_opportunity: string | null;
  rationale: string | null;
  scope_of_services: string | null;
  expected_outcomes: string | null;
  deliverables: string[];
  exclusions: string[];
  assumptions: string[];
  client_dependencies: string[];
  commercial_terms?: ProposalCommercialTerms;
};

/** A roadmap item as quoted into a proposal: persisted framing, never rewritten. */
export type ProposalWorkItem = {
  roadmap_item_id: string;
  title: string;
  problem_framing: string;
  rationale: string;
  expected_outcome: string;
  origin: RoadmapItem["origin"];
  template_key: string | null;
  method_version: string | null;
  source_observation_ids: string[];
  source_recommendation: {
    revision_id: string;
    revision_number?: number;
    subject_kind?: "evidence" | "observation";
    subject_id?: string;
    recommendation_text?: string | null;
    supporting_statement?: string;
    author_consultant_id?: string;
  } | null;
};

/** The composed proposal: the same shape for the live preview and every fixed version. */
export type ProposalContent = {
  kind: "draft_proposal";
  proposal_id: string;
  title: string;
  client: { client_id: string; organization_label: string | null };
  engagement: { engagement_id: string; engagement_label: string | null; objective: string | null; north_star: string | null };
  prepared_by: { consultant_id: string; name: string | null };
  business_context: { business_objectives: string | null; problem_or_opportunity: string | null; rationale: string | null };
  selected_work: ProposalWorkItem[];
  proposed_scope: {
    scope_of_services: string | null; expected_outcomes: string | null;
    deliverables: string[]; exclusions: string[]; assumptions: string[]; client_dependencies: string[];
  };
  content_provenance: { source_facts: string[]; consultant_framing: string[]; calculated?: string[] };
  statements: string[];
  /** Phase 231: present only when the proposal states commercial terms (content format v2). */
  commercial_terms?: ProposalFees;
};

export type ProposalSuitability =
  | "suitable" | "superseded" | "deferred" | "declined" | "recommendation_not_current" | "not_found";

/** A selected roadmap item and whether it is still suitable. Derived on every read. */
export type ProposalSource = {
  roadmap_item_id: string;
  suitability: ProposalSuitability;
  suitable: boolean;
  suitability_text: string;
  item?: ProposalWorkItem;
  roadmap_status?: RoadmapStatus;
  sequence?: number;
  phase_id?: string | null;
  superseded_by_item_id?: string | null;
  recommendation?: {
    revision_id: string; current: boolean; status: RecommendationSourceStatus; status_text: string;
    author: string | null; subject_current_revision_id: string | null;
  };
};

export type ProposalEligibleItem = {
  roadmap_item_id: string; title: string; status: RoadmapStatus; sequence: number;
  origin: RoadmapItem["origin"]; expected_outcome: string; from_recommendation: boolean;
};

export type ProposalVersionSummary = {
  id: string; version_number: number; content_hash: string; content_format: string;
  version_status: string; supersedes_version_id: string | null; superseded_by_version_id: string | null;
  created_by_consultant_id: string; created_at: string | null;
};

export type ProposalVersion = ProposalVersionSummary & {
  artifact_id: string;
  content: ProposalContent;
  hash_verified: boolean;
  delivery_status_label: string;
  source_references: {
    proposal_draft_id: string; proposal_draft_number: number; roadmap_item_ids: string[];
    roadmap_item_statuses: Record<string, RoadmapStatus>; recommendation_revision_ids: string[];
  };
};

export type FixBlocker = { code: "source_not_suitable" | "missing_field"; text: string; roadmap_item_id?: string; field?: string };

export type Proposal = {
  id: string;
  engagement_id: string;
  engagement_phase_label: string | null;
  created_by: string | null;
  created_at: string | null;
  delivery_status_label: string;
  enabled: boolean;
  draft: { id: string; draft_number: number; content: ProposalDraftContent; saved_by: string | null; saved_at: string | null };
  drafts: { id: string; draft_number: number; saved_by: string | null; saved_at: string | null }[];
  sources: ProposalSource[];
  requires_reassessment: boolean;
  can_fix_version: boolean;
  fix_blockers: FixBlocker[];
  preview: ProposalContent;
  preview_content_format: string;
  latest_version_matches_draft: boolean;
  versions: ProposalVersionSummary[];
  eligible_roadmap_items: ProposalEligibleItem[];
};

export type ProposalSummary = {
  id: string; title: string; draft_number: number; saved_at: string | null; created_by: string | null;
  created_at: string | null; roadmap_item_count: number; version_count: number; requires_reassessment: boolean;
};

export type ProposalList = {
  engagement_id: string;
  enabled: boolean;
  delivery_status_label: string;
  proposals: ProposalSummary[];
  eligible_roadmap_items: ProposalEligibleItem[];
};

// --- Phase 237: the Engagement Guide (read-only) ----------------------------------------------

/** One stage of the Peak Method as the guide describes it: the single approved wording. */
export type MethodStage = {
  key: string;
  name: string;
  group: "assessment" | "follow_on";
  purpose: string;
  activities: string[];
  inputs: string[];
  outputs: string[];
  completion: string;
  next_steps: string;
};

export type MethodGuide = {
  title: string;
  version: string;
  introduction: string[];
  lifecycle: string[];
  stages: MethodStage[];
  review_and_approval: string[];
  report_readiness: { name: string; text: string }[];
  checklist: string[];
  training: {
    purpose: string;
    setup: string[];
    intake: string[];
    resuming: string[];
    toward_reports: string[];
    rules: string[];
  };
};

export type GuideStatus = "not_started" | "in_progress" | "complete" | "blocked" | "unavailable";

export type GuideAction = {
  label: string;
  href: string | null;
  optional: boolean;
  waiting: boolean;
};

export type GuideStage = {
  key: string;
  name: string;
  group: "assessment" | "follow_on";
  status: GuideStatus;
  waiting_on_approval: boolean;
  requirements: string[];
  done: string[];
  missing: string[];
  next: GuideAction | null;
  link: string;
  explanation: string;
  readiness?: {
    work: { open_items: string[]; note: string; summary?: string };
    assessment: { evidence_findings: number; observations: number; eligible_findings: number;
                  recommendations: number; summary: string };
    generation: { eligible: boolean; reason: string | null };
    approval: {
      ready: boolean; package_number: number | null; draft_matches_package: boolean;
      /** Words for the recorded approvals of the latest package (post-Phase 237 correction). */
      status?: "none" | "pending" | "recorded" | "rejected" | "blocked"; summary?: string;
    };
    authorization: { granted: boolean; lead_approved: boolean; final_approver: PersonRef | null;
                     final_approved: boolean };
    release: { released: boolean; package_number: number | null; current_matches_release: boolean };
  };
};

export type EngagementGuide = {
  engagement: { id: string; name: string | null; client: string | null; training: boolean;
                deleted: boolean };
  training: boolean;
  training_label: string | null;
  accepts_work: boolean;
  lead: PersonRef | null;
  viewer_is_lead: boolean;
  current_stage: { key: string; name: string } | null;
  next_step: (GuideAction & { stage: string; stage_name: string }) | null;
  /** The Final Report is released and the draft still matches it. */
  report_complete?: boolean;
  progress: {
    assessment: { complete: number; total: number };
    follow_on: { complete: number; total: number };
    note: string;
  };
  counts: Record<GuideStatus, number>;
  stages: GuideStage[];
  guide_version: string;
};
