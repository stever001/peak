"use client";

import { useActionState } from "react";

import { inviteConsultant } from "@/app/account-actions";
import type { FormState } from "@/app/actions";
import { FormMessage } from "@/components/form-message";

/** Phase 236: an Admin invites; the consultant sets their own password from the emailed link. */
export function AddConsultantForm() {
  const [state, action, pending] = useActionState<FormState, FormData>(inviteConsultant, {});
  return (
    // Keyed on the success message so the fields reset after each invitation.
    <form key={state.success} action={action} className="space-y-4">
      <div>
        <label htmlFor="name" className="peak-label">Name</label>
        <input id="name" name="name" required maxLength={255} autoComplete="off" className="peak-input" />
      </div>
      <div>
        <label htmlFor="email" className="peak-label">Email</label>
        <input id="email" name="email" type="email" required autoComplete="off" className="peak-input" />
      </div>
      <div>
        <label htmlFor="role" className="peak-label">Role</label>
        <select id="role" name="role" defaultValue="consultant" className="peak-input">
          <option value="consultant">Consultant</option>
          <option value="admin">Admin</option>
        </select>
      </div>
      <p className="text-sm text-ink-muted">
        Peak emails an activation link. The new consultant chooses their own password; you never see
        or set it. The account cannot sign in until it is activated.
      </p>
      <FormMessage state={state} />
      <button type="submit" disabled={pending} className="peak-button w-full">
        {pending ? "Inviting…" : "Invite consultant"}
      </button>
    </form>
  );
}
