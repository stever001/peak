"use server";

import { redirect } from "next/navigation";
import { revalidatePath } from "next/cache";

import { apiFetch, type InterviewSession } from "@/lib/api";
import type { FormState } from "@/app/actions";

async function send(path: string, method: "POST" | "PATCH" | "PUT", body?: unknown) {
  return apiFetch(path, { method, body: body === undefined ? undefined : JSON.stringify(body) });
}

async function refusal(res: Response): Promise<FormState> {
  if (res.status === 401) redirect("/login");
  if (res.status === 404) return { error: "That record no longer exists." };
  const detail = (await res.json().catch(() => null))?.detail;
  if (typeof detail?.message === "string") return { error: detail.message };
  return { error: "Check the details and try again." };
}

const text = (formData: FormData, name: string) => String(formData.get(name) ?? "");
const level = (formData: FormData, name: string) => text(formData, name) || null;

// --- North Star --------------------------------------------------------------------------------

export async function saveNorthStar(
  engagementId: string, _prev: FormState, formData: FormData,
): Promise<FormState> {
  const res = await send(`/engagements/${encodeURIComponent(engagementId)}/north-star`, "PATCH", {
    north_star: text(formData, "north_star"),
    north_star_context: text(formData, "north_star_context"),
  });
  if (!res.ok) return refusal(res);
  revalidatePath(`/engagements/${engagementId}`, "layout");
  return { success: "North Star saved." };
}

// --- Interviews --------------------------------------------------------------------------------

export async function startInterview(
  engagementId: string, _prev: FormState, formData: FormData,
): Promise<FormState> {
  const res = await send(`/engagements/${encodeURIComponent(engagementId)}/sessions`, "POST", {
    interviewee_name: text(formData, "interviewee_name"),
    interviewee_title: text(formData, "interviewee_title"),
    notes: text(formData, "notes"),
  });
  if (!res.ok) return refusal(res);
  const { session } = await res.json();
  revalidatePath(`/engagements/${engagementId}`, "layout");
  redirect(`/interviews/${session.id}`);
}

/** Save one answer, then move to the next / previous shown question, stay, or leave (Phase 235). */
export async function saveAnswer(
  sessionId: string, questionId: string, _prev: FormState, formData: FormData,
): Promise<FormState> {
  const intent = text(formData, "intent");
  if (intent === "exit") {
    // Save & exit: save only an answer that changed, and leave the interview unfinished.
    const to = text(formData, "exit_to");
    const exitTo = to.startsWith("/engagements/") ? to : "/engagements";
    if (text(formData, "dirty") === "1") {
      const res = await send(
        `/sessions/${encodeURIComponent(sessionId)}/answers/${encodeURIComponent(questionId)}`, "PUT",
        { answer: text(formData, "answer") },
      );
      if (!res.ok) return refusal(res);
    }
    revalidatePath(`/interviews/${sessionId}`);
    revalidatePath(exitTo.split(/[?#]/)[0], "layout");
    redirect(exitTo);
  }
  const res = await send(
    `/sessions/${encodeURIComponent(sessionId)}/answers/${encodeURIComponent(questionId)}`, "PUT",
    { answer: text(formData, "answer") },
  );
  if (!res.ok) return refusal(res);
  const { session } = (await res.json()) as { session: InterviewSession };
  const ids = session.questions.map((q) => q.id);
  const at = ids.indexOf(questionId);
  const target = intent === "prev" ? ids[at - 1] : intent === "next" ? ids[at + 1] : questionId;
  revalidatePath(`/interviews/${sessionId}`);
  redirect(target ? `/interviews/${sessionId}?q=${target}` : `/interviews/${sessionId}?review=1`);
}

export async function completeInterview(sessionId: string): Promise<void> {
  const res = await send(`/sessions/${encodeURIComponent(sessionId)}/complete`, "POST");
  if (res.status === 401) redirect("/login");
  const engagementId = res.ok ? (await res.json().catch(() => null))?.session?.engagement?.id : null;
  if (engagementId) revalidatePath(`/engagements/${engagementId}`, "layout");
  revalidatePath(`/interviews/${sessionId}`);
  redirect(`/interviews/${sessionId}`);
}

// --- Observations ------------------------------------------------------------------------------

function observationBody(formData: FormData) {
  return {
    category: text(formData, "category"),
    observation_text: text(formData, "observation_text"),
    low_hanging_fruit: formData.get("low_hanging_fruit") === "on",
    estimated_effort: level(formData, "estimated_effort"),
    estimated_value: level(formData, "estimated_value"),
    // Phase 216: the prompting question and the basis; empty clears either.
    question_id: text(formData, "question_id") || null,
    basis: text(formData, "basis") || null,
    // Phase 221: captures to link. Sent only when chosen, so an API before 221 is never sent it.
    ...evidenceIds(formData),
  };
}

function evidenceIds(formData: FormData) {
  const ids = formData.getAll("evidence_ids").map(String).filter(Boolean);
  return ids.length > 0 ? { evidence_ids: ids } : {};
}

export async function createObservation(
  engagementId: string, _prev: FormState, formData: FormData,
): Promise<FormState> {
  const sessionId = text(formData, "session_id");
  const res = await send(`/engagements/${encodeURIComponent(engagementId)}/observations`, "POST", {
    ...observationBody(formData), ...(sessionId ? { session_id: sessionId } : {}),
  });
  if (!res.ok) return refusal(res);
  revalidatePath(`/engagements/${engagementId}`, "layout");
  return { success: "Observation recorded." };
}

/** Phase 222: an observation the consultant writes while doing a phase task. */
export async function createTaskObservation(
  phaseId: string, taskId: string, engagementId: string, _prev: FormState, formData: FormData,
): Promise<FormState> {
  const res = await send(`/tasks/${encodeURIComponent(taskId)}/observations`, "POST",
                         observationBody(formData));
  if (!res.ok) return refusal(res);
  revalidatePath(`/phases/${phaseId}/tasks/${taskId}`);
  revalidatePath(`/phases/${phaseId}/record`);
  revalidatePath(`/phases/${phaseId}`);
  revalidatePath(`/engagements/${engagementId}`, "layout");
  return { success: "Observation recorded." };
}

/** Phase 226: the Lead approves the observation they were shown for internal reliance, or declines. */
export async function recordLeadReview(
  observationId: string, engagementId: string, _prev: FormState, formData: FormData,
): Promise<FormState> {
  const decision = text(formData, "decision");
  const res = await send(`/observations/${encodeURIComponent(observationId)}/lead-review`, "POST", {
    decision,
    reliability: decision === "approve_internal" ? level(formData, "reliability") : null,
    statement_hash: text(formData, "statement_hash"),
    current_review_id: text(formData, "current_review_id") || null,
  });
  if (!res.ok) return refusal(res);
  revalidatePath(`/observations/${observationId}/edit`);
  revalidatePath(`/engagements/${engagementId}/assessment`);
  return { success: decision === "decline" ? "Review recorded: declined." : "Review recorded: approved for internal reliance." };
}

/** Phase 228: a consultant's own recommendation for an eligible finding, or its withdrawal. */
export async function recordRecommendation(
  engagementId: string, subjectKind: string, subjectId: string, _prev: FormState, formData: FormData,
): Promise<FormState> {
  const action = text(formData, "action");
  const res = await send(`/engagements/${encodeURIComponent(engagementId)}/recommendations`, "POST", {
    subject_kind: subjectKind,
    subject_id: subjectId,
    action,
    recommendation_text: action === "author" ? text(formData, "recommendation_text") : null,
    support_hash: text(formData, "support_hash"),
    current_revision_id: text(formData, "current_revision_id") || null,
  });
  if (!res.ok) return refusal(res);
  revalidatePath(`/engagements/${engagementId}/assessment`);
  revalidatePath(`/engagements/${engagementId}/final-report`);
  return { success: action === "withdraw" ? "Withdrawn. The fixed wording applies again." : "Recommendation saved." };
}

export async function updateObservation(
  observationId: string, engagementId: string, _prev: FormState, formData: FormData,
): Promise<FormState> {
  const res = await send(`/observations/${encodeURIComponent(observationId)}`, "PATCH",
                         observationBody(formData));
  if (!res.ok) return refusal(res);
  revalidatePath(`/engagements/${engagementId}`, "layout");
  redirect(`/engagements/${engagementId}/observations`);
}

// --- Question pool -----------------------------------------------------------------------------

function questionBody(formData: FormData, editing: boolean) {
  const answerType = text(formData, "answer_type");
  const choices = text(formData, "choices").split("\n").map((c) => c.trim()).filter(Boolean);
  const branchQuestion = text(formData, "branch_question_id");
  const order = text(formData, "display_order").trim();
  return {
    prompt: text(formData, "prompt"),
    category: text(formData, "category"),
    answer_type: answerType,
    choices: answerType === "single_choice" ? choices : null,
    ...(order ? { display_order: Number(order) } : {}),
    ...(editing ? { active: formData.get("active") === "on" } : {}),
    branch: branchQuestion
      ? { question_id: branchQuestion, operator: text(formData, "branch_operator"),
          value: text(formData, "branch_value") }
      : null,
    // Phase 216 supplemental-question provenance; the engagement is fixed at creation.
    ...(formData.has("rationale") ? {
      rationale: text(formData, "rationale"),
      domain: text(formData, "domain"),
      finding_classes: formData.getAll("finding_classes").map(String),
    } : {}),
    ...(!editing && text(formData, "engagement_id") ? { engagement_id: text(formData, "engagement_id") } : {}),
  };
}

/** A same-site path to return to after saving, or the question pool. */
function returnPath(formData: FormData) {
  const to = text(formData, "return_to");
  return to.startsWith("/") && !to.startsWith("//") ? to : "/questions";
}

export async function createQuestion(_prev: FormState, formData: FormData): Promise<FormState> {
  const res = await send("/questions", "POST", questionBody(formData, false));
  if (!res.ok) return refusal(res);
  revalidatePath("/questions");
  redirect(returnPath(formData));
}

export async function updateQuestion(
  questionId: string, _prev: FormState, formData: FormData,
): Promise<FormState> {
  const res = await send(`/questions/${encodeURIComponent(questionId)}`, "PATCH",
                         questionBody(formData, true));
  if (!res.ok) return refusal(res);
  revalidatePath("/questions");
  redirect(returnPath(formData));
}
