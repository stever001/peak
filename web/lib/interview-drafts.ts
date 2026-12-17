/**
 * Phase 235: unsaved interview answers kept in this browser tab's JavaScript memory only — never
 * localStorage, sessionStorage, cookies or IndexedDB, never sent anywhere.
 *
 * - Scoped to the signed-in consultant, the interview and the question. A different consultant
 *   (sign-in as someone else in the same tab) clears every draft before anything is read.
 * - Cleared on sign-out and whenever the sign-in page is shown (e.g. after a session expires).
 * - Each draft remembers the saved answer it was written over (`base`), so a draft is never applied
 *   over an answer saved since: the consultant chooses.
 * - Lifetime: until saved, discarded, signed out, or the tab is reloaded or closed. A draft kept
 *   after leaving an interview is lost if the tab is then reloaded or closed (the reload/close
 *   warning applies only while the interview page itself is open).
 *
 * Client-only: on the server every read is empty and nothing is written.
 */
export type Draft = { text: string; base: string };

const drafts = new Map<string, Draft>();
let owner: string | null = null;

/** In the browser only, switch to ``consultantId``'s drafts, dropping anyone else's. */
function scope(consultantId: string): boolean {
  if (typeof window === "undefined") return false;
  if (owner !== consultantId) {
    drafts.clear();
    owner = consultantId;
  }
  return true;
}

const key = (sessionId: string, questionId: string) => `${sessionId}\u0000${questionId}`;

export function readDraft(consultantId: string, sessionId: string, questionId: string): Draft | undefined {
  return scope(consultantId) ? drafts.get(key(sessionId, questionId)) : undefined;
}

export function writeDraft(consultantId: string, sessionId: string, questionId: string, draft: Draft) {
  if (scope(consultantId)) drafts.set(key(sessionId, questionId), draft);
}

export function dropDraft(consultantId: string, sessionId: string, questionId: string) {
  if (scope(consultantId)) drafts.delete(key(sessionId, questionId));
}

/** Sign-out, sign-in page: forget every draft and whose they were. */
export function clearDrafts() {
  drafts.clear();
  owner = null;
}

/** Test and diagnosis aid: how many drafts the tab holds (no content). */
export function draftCount(): number {
  return drafts.size;
}
