"use server";

import { redirect } from "next/navigation";
import { revalidatePath } from "next/cache";

import type { FormState } from "@/app/actions";
import { apiFetch } from "@/lib/api";

/**
 * Phase 230: draft proposal actions. Each calls one proposal endpoint; the API decides every rule
 * (suitable roadmap items, stale edits, the advisory and no-guarantee boundaries, valid amounts, when a
 * version may be fixed) and its refusals are shown as given. Nothing here approves, releases, invoices or
 * delivers anything; fees are the consultant's own (Phase 231).
 */

async function send(path: string, body: unknown) {
  return apiFetch(path, { method: "POST", body: JSON.stringify(body) });
}

async function refusal(res: Response): Promise<FormState> {
  if (res.status === 401) redirect("/login");
  if (res.status === 404) return { error: "That proposal or engagement no longer exists." };
  const detail = (await res.json().catch(() => null))?.detail;
  if (typeof detail?.message === "string") return { error: detail.message };
  return { error: "Check the details and try again." };
}

const text = (formData: FormData, name: string) => String(formData.get(name) ?? "").trim();
/** One entry per line; blank lines dropped. */
const lines = (formData: FormData, name: string) =>
  text(formData, name).split(/\r?\n/).map((s) => s.trim()).filter(Boolean);

/**
 * Phase 231: the commercial terms the form carries, or null when no pricing method is chosen. Amounts go as the
 * text typed (never converted to a number); only the chosen method's inputs are sent.
 */
function commercialTerms(formData: FormData) {
  const method = text(formData, "pricing_method");
  if (method !== "fixed_fee" && method !== "hourly") return null;
  const amounts = method === "fixed_fee"
    ? { fixed_fee: text(formData, "fixed_fee") }
    : { hourly_rate: text(formData, "hourly_rate"), estimated_hours: text(formData, "estimated_hours") };
  return {
    pricing_method: method, currency: "USD", ...amounts,
    payment_schedule: lines(formData, "payment_schedule"),
    payment_terms: text(formData, "payment_terms") || null,
  };
}

/** The draft fields the form carries, in the API's shape. Empty text is sent as null. */
function draftPayload(formData: FormData) {
  const optional = (name: string) => text(formData, name) || null;
  return {
    title: text(formData, "title"),
    roadmap_item_ids: formData.getAll("roadmap_item_ids").map(String).filter(Boolean),
    business_objectives: optional("business_objectives"),
    problem_or_opportunity: optional("problem_or_opportunity"),
    rationale: optional("rationale"),
    scope_of_services: optional("scope_of_services"),
    expected_outcomes: optional("expected_outcomes"),
    deliverables: lines(formData, "deliverables"),
    exclusions: lines(formData, "exclusions"),
    assumptions: lines(formData, "assumptions"),
    client_dependencies: lines(formData, "client_dependencies"),
    commercial_terms: commercialTerms(formData),
  };
}

const proposalsPath = (engagementId: string) => `/engagements/${engagementId}/proposals`;

export async function createProposal(
  engagementId: string, _prev: FormState, formData: FormData,
): Promise<FormState> {
  const res = await send(`/engagements/${encodeURIComponent(engagementId)}/proposals`, draftPayload(formData));
  if (!res.ok) return refusal(res);
  const { proposal } = await res.json();
  revalidatePath(proposalsPath(engagementId));
  redirect(`${proposalsPath(engagementId)}/${proposal.id}`);
}

/** Save the working draft. Saving never creates a version. */
export async function saveProposalDraft(
  engagementId: string, proposalId: string, baseDraftId: string, _prev: FormState, formData: FormData,
): Promise<FormState> {
  const res = await send(`/proposals/${encodeURIComponent(proposalId)}/drafts`,
                         { ...draftPayload(formData), base_draft_id: baseDraftId });
  if (!res.ok) return refusal(res);
  const { proposal } = await res.json();
  revalidatePath(`${proposalsPath(engagementId)}/${proposalId}`);
  revalidatePath(proposalsPath(engagementId));
  return { success: proposal.saved ? "Draft saved. No version was created." : "No changes to save." };
}

/** Fix the reviewed draft as an immutable internal version. */
export async function fixProposalVersion(
  engagementId: string, proposalId: string, draftId: string, _prev: FormState, formData: FormData,
): Promise<FormState> {
  if (formData.get("confirm") !== "yes") {
    return { error: "Confirm that you reviewed this draft before fixing it as a version." };
  }
  const res = await send(`/proposals/${encodeURIComponent(proposalId)}/versions`, { draft_id: draftId });
  if (!res.ok) return refusal(res);
  const { version } = await res.json();
  revalidatePath(`${proposalsPath(engagementId)}/${proposalId}`);
  revalidatePath(proposalsPath(engagementId));
  return {
    success: version.created
      ? `Version ${version.version_number} fixed for internal review.`
      : `This draft is already fixed as version ${version.version_number}; no new version was created.`,
  };
}

/**
 * Phase 232: prepare a release package for the proposal version the consultant reviewed. The API refuses an
 * incomplete or older version and stale roadmap work. Approvals and release then use the shared package acts.
 */
export async function prepareProposalPackage(
  engagementId: string, proposalId: string, versionId: string,
): Promise<FormState> {
  const res = await send(`/proposals/${encodeURIComponent(proposalId)}/packages`, { artifact_version_id: versionId });
  if (!res.ok) return refusal(res);
  const { package: pkg } = await res.json();
  revalidatePath(`${proposalsPath(engagementId)}/${proposalId}`);
  return {
    success: pkg.created ? "Release package prepared for review." : "Nothing changed; the latest package already holds this version.",
  };
}

/**
 * Phase 233: record the client's acceptance of the released package shown (or correct or void the acceptance in
 * force), naming the package hash and the current record the consultant was shown. The API checks the release,
 * the hash, who may record, and conflicts. Recording acceptance authorizes no work.
 */
export async function recordProposalAcceptance(
  engagementId: string, proposalId: string, action: "accept" | "correct" | "void",
  releasePackageId: string, packageHash: string, currentAcceptanceId: string | null,
  _prev: FormState, formData: FormData,
): Promise<FormState> {
  const details = action === "void" ? {} : {
    accepted_by_name: text(formData, "accepted_by_name"),
    accepted_by_capacity: text(formData, "accepted_by_capacity"),
    accepted_on: text(formData, "accepted_on"),
    acceptance_method: text(formData, "acceptance_method") || null,
    supporting_reference: text(formData, "supporting_reference"),
  };
  if (action === "accept" && formData.get("confirm") !== "yes") {
    return { error: "Confirm that the client accepted this released proposal before recording it." };
  }
  const res = await send(`/proposals/${encodeURIComponent(proposalId)}/acceptance`, {
    action, release_package_id: releasePackageId, package_hash: packageHash,
    current_acceptance_id: currentAcceptanceId, ...details,
    reason: action === "accept" ? null : text(formData, "reason"),
  });
  if (!res.ok) return refusal(res);
  const { acceptance } = await res.json();
  revalidatePath(`${proposalsPath(engagementId)}/${proposalId}`);
  if (!acceptance.recorded) return { success: "Nothing changed; this record is already the current one." };
  return {
    success: action === "accept" ? "Client acceptance recorded. No work is authorized by it."
      : action === "correct" ? "Correction recorded. The earlier record is kept." : "Acceptance voided. The earlier records are kept.",
  };
}

/**
 * Phase 234: the Lead's or an Admin's deliberate authorization of one roadmap item's phase from the client's recorded
 * acceptance, naming the acceptance, its package hash and the item's phase as shown. The API decides every rule (who
 * may authorize, the acceptance in force, the item accepted on the roadmap, conflicts) and refuses a stale view. It
 * never accepts a roadmap item, creates tasks or bills anything.
 */
export async function authorizeProposalWork(
  engagementId: string, proposalId: string, acceptanceId: string, packageHash: string, roadmapItemId: string,
  phaseId: string | null, _prev: FormState, formData: FormData,
): Promise<FormState> {
  if (formData.get("confirm") !== "yes") {
    return { error: "Confirm that the client agreed to this work and that you are authorizing it." };
  }
  const res = await send(`/proposals/${encodeURIComponent(proposalId)}/work-authorization`, {
    acceptance_id: acceptanceId, package_hash: packageHash, roadmap_item_id: roadmapItemId, phase_id: phaseId,
    authorization_basis: text(formData, "authorization_basis"),
    authorization_reference: text(formData, "authorization_reference") || null, confirm: true,
  });
  if (!res.ok) return refusal(res);
  const { work } = await res.json();
  revalidatePath(`${proposalsPath(engagementId)}/${proposalId}`);
  if (!work.recorded) return { success: "Nothing changed; this work is already authorized." };
  return { success: "Work authorized. The phase is ready for its work plan; no tasks were created." };
}
