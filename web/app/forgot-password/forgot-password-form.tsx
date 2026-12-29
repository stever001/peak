"use client";

import { useActionState } from "react";

import { requestPasswordReset } from "@/app/account-actions";
import type { FormState } from "@/app/actions";
import { FormMessage } from "@/components/form-message";

export function ForgotPasswordForm() {
  const [state, action, pending] = useActionState<FormState, FormData>(requestPasswordReset, {});
  if (state.success) return <FormMessage state={state} />;
  return (
    <form action={action} className="space-y-5">
      <div>
        <label htmlFor="email" className="peak-label">Email</label>
        <input id="email" name="email" type="email" autoComplete="username" required maxLength={254}
               className="peak-input" />
      </div>
      <FormMessage state={state} />
      <button type="submit" disabled={pending} className="peak-button w-full">
        {pending ? "Sending…" : "Send reset link"}
      </button>
    </form>
  );
}
