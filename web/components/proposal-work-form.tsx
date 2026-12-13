"use client";

import { useActionState } from "react";

import type { FormState } from "@/app/actions";
import { FormMessage } from "@/components/form-message";

type Action = (prev: FormState, formData: FormData) => Promise<FormState>;

/**
 * Phase 234: authorize one roadmap item's phase from the client's recorded acceptance. The consultant states what the
 * client agreed to and confirms the act; nothing is authorized without it.
 */
export function WorkAuthorizationForm({ action, itemId, basis, reference }: {
  action: Action; itemId: string; basis: string; reference: string;
}) {
  const [state, formAction, pending] = useActionState<FormState, FormData>(action, {});
  const id = (name: string) => `work-${itemId}-${name}`;
  return (
    <form action={formAction} className="space-y-3">
      <div>
        <label htmlFor={id("basis")} className="peak-label">What the client agreed to</label>
        <textarea id={id("basis")} name="authorization_basis" required rows={2} maxLength={4000}
                  className="peak-input min-h-20 py-3" defaultValue={basis} />
      </div>
      <div>
        <label htmlFor={id("reference")} className="peak-label">Reference (optional)</label>
        <input id={id("reference")} name="authorization_reference" maxLength={255} className="peak-input"
               defaultValue={reference} />
      </div>
      <label className="flex min-h-touch items-start gap-2 text-sm">
        <input type="checkbox" name="confirm" value="yes" required className="mt-1" />
        The client agreed to this work, and I am authorizing this phase now.
      </label>
      <button type="submit" disabled={pending} className="peak-button">
        {pending ? "Authorizing…" : "Authorize this work"}
      </button>
      <FormMessage state={state} />
    </form>
  );
}
