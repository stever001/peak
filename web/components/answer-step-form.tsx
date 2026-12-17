"use client";

import { useActionState, useEffect, useRef, useState } from "react";

import type { FormState } from "@/app/actions";
import { FormMessage } from "@/components/form-message";
import type { InterviewSession } from "@/lib/api";
import { dropDraft, readDraft, writeDraft, type Draft } from "@/lib/interview-drafts";

type Action = (prev: FormState, formData: FormData) => Promise<FormState>;
type Step = InterviewSession["questions"][number];

const UNSAVED = "This answer has not been saved. Leave without saving it?";
const SAVING = "This answer is still being saved. Leave before the save finishes?";

/** The Navigation API, where the browser has it (absent from older browsers and TS DOM libs). */
type NavigateEvent = Event & { navigationType: string; cancelable: boolean };
type NavigationLike = {
  addEventListener(type: "navigate", fn: (e: NavigateEvent) => void): void;
  removeEventListener(type: "navigate", fn: (e: NavigateEvent) => void): void;
};

function Choice({ value, label, answer, onPick }: {
  value: string; label: string; answer: string; onPick: (v: string) => void;
}) {
  return (
    <label className="flex min-h-touch cursor-pointer items-center gap-3 rounded-peak border border-line bg-surface px-4 py-3 has-[:checked]:border-brand has-[:checked]:bg-canvas has-[:disabled]:cursor-default">
      <input type="radio" name="answer" value={value} checked={answer === value} onChange={() => onPick(value)}
             className="size-5 accent-brand" />
      <span className="text-base">{label}</span>
    </label>
  );
}

/**
 * Phase 235: while an answer is unsaved or still saving, ask before anything would drop it:
 * - a link (the engagement navigation, the question list), or another form on the page (e.g.
 *   Complete interview);
 * - browser Back / Forward inside the app, through the Navigation API's cancelable `navigate`
 *   event, which runs before the router sees the move and adds no history entries. Where the
 *   browser does not allow cancelling (no Navigation API, or no recent user interaction), the move
 *   happens and the draft above is offered on return;
 * - closing or reloading the tab (beforeunload).
 */
function useUnsavedGuard(active: boolean, saving: boolean, form: React.RefObject<HTMLFormElement | null>) {
  const message = useRef(UNSAVED);
  useEffect(() => {
    message.current = saving ? SAVING : UNSAVED;
  }, [saving]);
  useEffect(() => {
    if (!active) return;
    const leave = () => window.confirm(message.current);
    const cancel = (e: Event) => {
      if (leave()) return;
      e.preventDefault();
      e.stopImmediatePropagation();
    };
    const onClick = (e: MouseEvent) => {
      if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
      const a = (e.target as Element | null)?.closest?.("a[href]") as HTMLAnchorElement | null;
      if (!a || a.target === "_blank" || a.hasAttribute("download") || form.current?.contains(a)) return;
      if (new URL(a.href, window.location.href).href === window.location.href) return;
      cancel(e);
    };
    const onSubmit = (e: SubmitEvent) => {
      if (e.target !== form.current) cancel(e);
    };
    const onNavigate = (e: NavigateEvent) => {
      // Only history moves: the app's own pushes (links, the redirect after a save) are handled above.
      if (e.navigationType === "traverse" && e.cancelable && !leave()) e.preventDefault();
    };
    const onUnload = (e: BeforeUnloadEvent) => {
      e.preventDefault();
      e.returnValue = "";
    };
    const nav = (window as unknown as { navigation?: NavigationLike }).navigation;
    window.addEventListener("click", onClick, true);
    window.addEventListener("submit", onSubmit, true);
    window.addEventListener("beforeunload", onUnload);
    nav?.addEventListener("navigate", onNavigate);
    return () => {
      window.removeEventListener("click", onClick, true);
      window.removeEventListener("submit", onSubmit, true);
      window.removeEventListener("beforeunload", onUnload);
      nav?.removeEventListener("navigate", onNavigate);
    };
  }, [active, form]);
}

/** One question: a large answer control and Back / Save / Save & next / Save & exit. */
/** What this question opens with: the saved answer, a restored draft, or a draft awaiting a choice. */
function opening(saved: string, draft: Draft | undefined) {
  if (!draft || draft.text.trim() === saved.trim()) return { answer: saved, restored: false, conflict: null };
  // The draft was written over this same saved answer: restore it, marked, with Discard.
  if (draft.base.trim() === saved.trim()) return { answer: draft.text, restored: true, conflict: null };
  // An answer was saved since the draft was written: show the saved answer; the consultant chooses.
  return { answer: saved, restored: false, conflict: draft };
}

export function AnswerStepForm({ action, step, hasPrev, exitTo, consultantId, sessionId }: {
  action: Action; step: Step; hasPrev: boolean;
  /** Phase 235: where "Save & exit" goes; the interview stays unfinished. */
  exitTo: string;
  /** Phase 235: the signed-in consultant and the interview, which scope the in-memory draft. */
  consultantId: string;
  sessionId: string;
}) {
  const [state, formAction, pending] = useActionState<FormState, FormData>(action, {});
  const saved = step.answer ?? "";
  const [start] = useState(() => opening(saved, readDraft(consultantId, sessionId, step.id)));
  // Controlled, so a refused save never resets what the consultant entered.
  const [answer, setAnswer] = useState(start.answer);
  const [conflict, setConflict] = useState<Draft | null>(start.conflict);
  // Whitespace the server trims is not an unsaved change.
  const dirty = answer.trim() !== saved.trim();
  const restored = start.restored;
  useEffect(() => {
    if (conflict) return; // keep the earlier draft until the consultant chooses
    if (dirty) writeDraft(consultantId, sessionId, step.id, { text: answer, base: saved });
    else dropDraft(consultantId, sessionId, step.id);
  }, [conflict, dirty, answer, saved, consultantId, sessionId, step.id]);
  const form = useRef<HTMLFormElement>(null);
  // Active while unsaved, including while a save is in flight and after a refused save.
  useUnsavedGuard(dirty, pending, form);
  const edit = (value: string) => {
    if (!pending) setAnswer(value);
  };
  return (
    <form ref={form} action={formAction} className="space-y-5">
      <input type="hidden" name="dirty" value={dirty ? "1" : "0"} />
      <input type="hidden" name="exit_to" value={exitTo} />
      {/* Read-only while saving, so the answer being saved is the one on screen. */}
      <fieldset disabled={pending} className="space-y-5">
        {step.answer_type === "yes_no" && (
          <div className="grid gap-3 sm:grid-cols-2">
            <Choice value="yes" label="Yes" answer={answer} onPick={edit} />
            <Choice value="no" label="No" answer={answer} onPick={edit} />
          </div>
        )}
        {step.answer_type === "single_choice" && (
          <div className="grid gap-3">
            {step.choices.map((c) => <Choice key={c} value={c} label={c} answer={answer} onPick={edit} />)}
          </div>
        )}
        {step.answer_type === "short_text" && (
          <input name="answer" aria-label="Answer" maxLength={1000} value={answer}
                 onChange={(e) => edit(e.target.value)} className="peak-input" autoFocus />
        )}
        {step.answer_type === "long_text" && (
          <textarea name="answer" aria-label="Answer" rows={6} value={answer}
                    onChange={(e) => edit(e.target.value)} className="peak-input min-h-40 py-3" autoFocus />
        )}
      </fieldset>
      {conflict && (
        <div className="rounded-peak border-l-4 border-attention bg-canvas px-4 py-3 text-sm" role="status">
          <p>An unsaved answer from earlier in this visit was written before this answer was last saved.
            The saved answer is shown.</p>
          <div className="mt-2 flex flex-wrap gap-x-4">
            <button type="button" className="min-h-touch font-medium text-brand"
                    onClick={() => { setAnswer(conflict.text); setConflict(null); }}>
              Use my unsaved answer
            </button>
            <button type="button" className="min-h-touch font-medium text-brand"
                    onClick={() => { dropDraft(consultantId, sessionId, step.id); setConflict(null); }}>
              Keep the saved answer
            </button>
          </div>
        </div>
      )}
      {dirty && (
        <p className="flex flex-wrap items-center gap-x-3 text-sm font-medium text-ink-muted" role="status">
          {pending ? "Saving…" : restored ? "Unsaved answer restored from earlier in this visit" : "Unsaved answer"}
          {!pending && (
            <button type="button" onClick={() => setAnswer(saved)}
                    className="min-h-touch font-medium text-brand">
              {saved ? "Discard changes" : "Clear"}
            </button>
          )}
        </p>
      )}
      <FormMessage state={state} />
      <div className="grid grid-cols-2 gap-3 sm:flex sm:flex-wrap">
        <button type="submit" name="intent" value="prev" disabled={pending || !hasPrev}
                className="min-h-touch rounded-peak border border-line bg-surface px-5 font-medium disabled:opacity-40">
          Back
        </button>
        <button type="submit" name="intent" value="exit" disabled={pending}
                className="min-h-touch rounded-peak border border-line bg-surface px-5 font-medium sm:ml-auto">
          Save &amp; exit
        </button>
        <div className="col-span-2 row-start-1 grid grid-cols-2 gap-3 sm:col-span-1 sm:row-start-auto sm:flex">
          <button type="submit" name="intent" value="stay" disabled={pending}
                  className="min-h-touch rounded-peak border border-line bg-surface px-5 font-medium">
            Save
          </button>
          <button type="submit" name="intent" value="next" disabled={pending} className="peak-button">
            {pending ? "Saving…" : "Save & next"}
          </button>
        </div>
      </div>
    </form>
  );
}
