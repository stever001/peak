"use client";

import { useActionState, useEffect, useRef, useState } from "react";

import type { FormState } from "@/app/actions";
import { FormMessage } from "@/components/form-message";
import type { InterviewSession } from "@/lib/api";

type Action = (prev: FormState, formData: FormData) => Promise<FormState>;
type Step = InterviewSession["questions"][number];

const UNSAVED = "This answer has not been saved. Leave without saving it?";

function Choice({ value, label, answer, onPick }: {
  value: string; label: string; answer: string; onPick: (v: string) => void;
}) {
  return (
    <label className="flex min-h-touch cursor-pointer items-center gap-3 rounded-peak border border-line bg-surface px-4 py-3 has-[:checked]:border-brand has-[:checked]:bg-canvas">
      <input type="radio" name="answer" value={value} checked={answer === value} onChange={() => onPick(value)}
             className="size-5 accent-brand" />
      <span className="text-base">{label}</span>
    </label>
  );
}

/**
 * Phase 235: while the answer differs from the saved one, ask before anything would drop it: a link
 * (the engagement navigation, the question list), another form on the page (e.g. Complete
 * interview), or closing / reloading the tab. Nothing is kept in browser storage.
 */
function useUnsavedGuard(dirty: boolean, form: React.RefObject<HTMLFormElement | null>) {
  useEffect(() => {
    if (!dirty) return;
    const cancel = (e: Event) => {
      if (window.confirm(UNSAVED)) return;
      e.preventDefault();
      e.stopImmediatePropagation();
    };
    const onClick = (e: MouseEvent) => {
      if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
      const a = (e.target as Element | null)?.closest?.("a[href]") as HTMLAnchorElement | null;
      if (!a || a.target === "_blank" || a.hasAttribute("download") || form.current?.contains(a)) return;
      const to = new URL(a.href, window.location.href);
      if (to.href === window.location.href) return;
      cancel(e);
    };
    const onSubmit = (e: SubmitEvent) => {
      if (e.target !== form.current) cancel(e);
    };
    const onUnload = (e: BeforeUnloadEvent) => {
      e.preventDefault();
      e.returnValue = "";
    };
    window.addEventListener("click", onClick, true);
    window.addEventListener("submit", onSubmit, true);
    window.addEventListener("beforeunload", onUnload);
    return () => {
      window.removeEventListener("click", onClick, true);
      window.removeEventListener("submit", onSubmit, true);
      window.removeEventListener("beforeunload", onUnload);
    };
  }, [dirty, form]);
}

/** One question: a large answer control and Back / Save / Save & next / Save & exit. */
export function AnswerStepForm({ action, step, hasPrev, exitTo }: {
  action: Action; step: Step; hasPrev: boolean;
  /** Phase 235: where "Save & exit" goes; the interview stays unfinished. */
  exitTo: string;
}) {
  const [state, formAction, pending] = useActionState<FormState, FormData>(action, {});
  const saved = step.answer ?? "";
  // Controlled, so a refused save never resets what the consultant entered.
  const [answer, setAnswer] = useState(saved);
  const dirty = answer !== saved;
  const form = useRef<HTMLFormElement>(null);
  useUnsavedGuard(dirty && !pending, form);
  return (
    <form ref={form} action={formAction} className="space-y-5">
      <input type="hidden" name="dirty" value={dirty ? "1" : "0"} />
      <input type="hidden" name="exit_to" value={exitTo} />
      {step.answer_type === "yes_no" && (
        <div className="grid gap-3 sm:grid-cols-2">
          <Choice value="yes" label="Yes" answer={answer} onPick={setAnswer} />
          <Choice value="no" label="No" answer={answer} onPick={setAnswer} />
        </div>
      )}
      {step.answer_type === "single_choice" && (
        <div className="grid gap-3">
          {step.choices.map((c) => <Choice key={c} value={c} label={c} answer={answer} onPick={setAnswer} />)}
        </div>
      )}
      {step.answer_type === "short_text" && (
        <input name="answer" aria-label="Answer" maxLength={1000} value={answer}
               onChange={(e) => setAnswer(e.target.value)} className="peak-input" autoFocus />
      )}
      {step.answer_type === "long_text" && (
        <textarea name="answer" aria-label="Answer" rows={6} value={answer}
                  onChange={(e) => setAnswer(e.target.value)} className="peak-input min-h-40 py-3" autoFocus />
      )}
      {dirty && <p className="text-sm font-medium text-ink-muted" role="status">Unsaved answer</p>}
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
