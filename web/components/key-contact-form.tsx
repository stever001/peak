"use client";

import { useActionState } from "react";

import type { FormState } from "@/app/actions";
import { Field } from "@/components/field";
import { FormMessage } from "@/components/form-message";

type Action = (prev: FormState, formData: FormData) => Promise<FormState>;

/** Phase 235: add one key contact without leaving the engagement. */
export function KeyContactForm({ action, returnTo }: { action: Action; returnTo?: string }) {
  const [state, formAction, pending] = useActionState<FormState, FormData>(action, {});
  return (
    <form action={formAction} className="space-y-4">
      {returnTo && <input type="hidden" name="return_to" value={returnTo} />}
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Name" htmlFor="kc-name">
          <input id="kc-name" name="name" required maxLength={255} className="peak-input" />
        </Field>
        <Field label="Role / title" htmlFor="kc-role">
          <input id="kc-role" name="role" maxLength={255} className="peak-input" />
        </Field>
        <Field label="Email" htmlFor="kc-email">
          <input id="kc-email" name="email" type="email" className="peak-input" />
        </Field>
        <Field label="Phone" htmlFor="kc-phone">
          <input id="kc-phone" name="phone" type="tel" maxLength={64} className="peak-input" />
        </Field>
      </div>
      <FormMessage state={state} />
      <div className="flex justify-end">
        <button type="submit" disabled={pending} className="peak-button">
          {pending ? "Saving…" : returnTo ? "Save and return" : "Add key contact"}
        </button>
      </div>
    </form>
  );
}
