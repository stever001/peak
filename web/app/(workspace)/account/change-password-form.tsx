"use client";

import { useActionState } from "react";

import { changePassword } from "@/app/account-actions";
import type { FormState } from "@/app/actions";
import { FormMessage } from "@/components/form-message";

export function ChangePasswordForm() {
  const [state, action, pending] = useActionState<FormState, FormData>(changePassword, {});
  return (
    // Keyed on the success message so the password fields clear after a change.
    <form key={state.success} action={action} className="space-y-4">
      <div>
        <label htmlFor="current_password" className="peak-label">Current password</label>
        <input id="current_password" name="current_password" type="password" required
               autoComplete="current-password" maxLength={256} className="peak-input" />
      </div>
      <div>
        <label htmlFor="new_password" className="peak-label">New password</label>
        <input id="new_password" name="new_password" type="password" required minLength={12}
               maxLength={256} autoComplete="new-password" className="peak-input" />
        <p className="mt-1 text-sm text-ink-muted">At least 12 characters.</p>
      </div>
      <div>
        <label htmlFor="confirm_password" className="peak-label">Confirm new password</label>
        <input id="confirm_password" name="confirm_password" type="password" required minLength={12}
               maxLength={256} autoComplete="new-password" className="peak-input" />
      </div>
      <FormMessage state={state} />
      <button type="submit" disabled={pending} className="peak-button w-full">
        {pending ? "Changing…" : "Change Password"}
      </button>
    </form>
  );
}
