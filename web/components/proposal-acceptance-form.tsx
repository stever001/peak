"use client";

import { useActionState } from "react";

import type { FormState } from "@/app/actions";
import { FormMessage } from "@/components/form-message";
import type { AcceptanceRecord } from "@/lib/api";

type Action = (prev: FormState, formData: FormData) => Promise<FormState>;

const secondary =
  "inline-flex min-h-touch items-center justify-center rounded-peak border border-line bg-surface px-6 font-medium hover:border-brand disabled:opacity-60";

/**
 * Phase 233: record the client's acceptance (``accept``), restate its details (``correct``, with a reason) or void
 * it (``void``, reason only). Every field is the consultant's statement of what the client did.
 */
export function AcceptanceForm({ action, kind, methods, initial, today }: {
  action: Action; kind: "accept" | "correct" | "void"; methods: Record<string, string>;
  initial?: AcceptanceRecord | null; today: string;
}) {
  const [state, formAction, pending] = useActionState<FormState, FormData>(action, {});
  const id = (name: string) => `${kind}-${name}`;
  return (
    <form action={formAction} className="space-y-3">
      {kind !== "void" && (
        <>
          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label htmlFor={id("name")} className="peak-label">Client representative who accepted</label>
              <input id={id("name")} name="accepted_by_name" required maxLength={200} className="peak-input"
                     defaultValue={initial?.accepted_by_name ?? ""} />
            </div>
            <div>
              <label htmlFor={id("capacity")} className="peak-label">Their position or capacity</label>
              <input id={id("capacity")} name="accepted_by_capacity" required maxLength={200} className="peak-input"
                     defaultValue={initial?.accepted_by_capacity ?? ""} />
            </div>
            <div>
              <label htmlFor={id("date")} className="peak-label">Date the client accepted</label>
              <input id={id("date")} name="accepted_on" type="date" required max={today} className="peak-input"
                     defaultValue={initial?.accepted_on ?? ""} />
            </div>
            <div>
              <label htmlFor={id("method")} className="peak-label">How the client accepted</label>
              <select id={id("method")} name="acceptance_method" required className="peak-input"
                      defaultValue={initial?.acceptance_method ?? ""}>
                <option value="" disabled>Select</option>
                {Object.entries(methods).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
              </select>
            </div>
          </div>
          <div>
            <label htmlFor={id("reference")} className="peak-label">Supporting reference</label>
            <p className="mb-1 text-sm text-ink-muted">
              Where the client&apos;s confirmation is kept, for example the signed agreement&apos;s file reference or the
              e-mail&apos;s sender, date and subject. Peak does not store or verify the document.
            </p>
            <textarea id={id("reference")} name="supporting_reference" required rows={2} maxLength={2000}
                      className="peak-input min-h-20 py-3" defaultValue={initial?.supporting_reference ?? ""} />
          </div>
        </>
      )}
      {kind !== "accept" && (
        <div>
          <label htmlFor={id("reason")} className="peak-label">
            {kind === "correct" ? "Why the recorded details are wrong" : "Why this acceptance was recorded in error"}
          </label>
          <textarea id={id("reason")} name="reason" required rows={2} maxLength={2000} className="peak-input min-h-20 py-3" />
        </div>
      )}
      {kind === "accept" && (
        <label className="flex min-h-touch items-start gap-2 text-sm">
          <input type="checkbox" name="confirm" value="yes" required className="mt-1" />
          The client accepted this released proposal, as shown above. I understand this records their acceptance only
          and authorizes no work.
        </label>
      )}
      <button type="submit" disabled={pending} className={kind === "accept" ? "peak-button" : secondary}>
        {pending ? "Recording…" : kind === "accept" ? "Record client acceptance"
          : kind === "correct" ? "Record correction" : "Void this acceptance"}
      </button>
      <FormMessage state={state} />
    </form>
  );
}
