"use client";

import { useActionState } from "react";

import { consultantAction, setAccountStatus } from "@/app/account-actions";
import type { FormState } from "@/app/actions";
import { FormMessage } from "@/components/form-message";
import type { ConsultantAccount } from "@/lib/api";

type Action = (prev: FormState, formData: FormData) => Promise<FormState>;

const secondary =
  "inline-flex min-h-touch items-center justify-center rounded-peak border border-line px-4 text-sm font-medium hover:bg-canvas disabled:opacity-50";

function ActionButton({ action, label, pendingLabel }: { action: Action; label: string; pendingLabel: string }) {
  const [state, formAction, pending] = useActionState<FormState, FormData>(action, {});
  return (
    <form action={formAction} className="space-y-2">
      <button type="submit" disabled={pending} className={secondary}>{pending ? pendingLabel : label}</button>
      <FormMessage state={state} />
    </form>
  );
}

function StatusForm({ consultant }: { consultant: ConsultantAccount }) {
  const [state, formAction, pending] = useActionState<FormState, FormData>(
    setAccountStatus.bind(null, consultant.id), {});
  const s = consultant.account_status;
  const options = [
    ...(s === "active" ? [["suspend", "Suspend (temporary; signs out)"]] : []),
    ...(s !== "disabled" ? [["disable", "Disable (deactivate; signs out)"]] : []),
    ...(s === "suspended" || s === "disabled" ? [["reinstate", "Reinstate"]] : []),
  ];
  if (!options.length) return null;
  return (
    <form action={formAction} className="space-y-2">
      <div className="flex flex-wrap items-center gap-2">
        <label htmlFor={`status-${consultant.id}`} className="sr-only">Account status action</label>
        <select id={`status-${consultant.id}`} name="action" defaultValue="" required className="peak-input max-w-xs">
          <option value="" disabled>Change account status…</option>
          {options.map(([value, text]) => <option key={value} value={value}>{text}</option>)}
        </select>
        <button type="submit" disabled={pending} className={secondary}>{pending ? "Saving…" : "Apply"}</button>
      </div>
      <FormMessage state={state} />
    </form>
  );
}

/**
 * Phase 236 Admin controls for one account. Send Password Reset only emails a one-time link: it
 * never changes the password, and the Admin never sees or chooses one.
 */
export function AccountControls({ consultant, isSelf }: { consultant: ConsultantAccount; isSelf: boolean }) {
  const id = consultant.id;
  const pendingLink = consultant.recovery?.state === "pending";
  return (
    <details className="mt-3 rounded-peak border border-line px-4 py-3">
      <summary className="cursor-pointer text-sm font-medium">Account and security</summary>
      <div className="mt-3 space-y-4">
        {consultant.account_status === "active" && (
          <div className="space-y-1">
            <ActionButton action={consultantAction.bind(null, id, "password-reset")}
                          label="Send Password Reset" pendingLabel="Sending…" />
            <p className="text-xs text-ink-muted">
              Emails a one-time link (60 minutes). It does not change the password: the current one keeps
              working until they choose a new one.
            </p>
          </div>
        )}
        {consultant.account_status === "pending_activation" && (
          <ActionButton action={consultantAction.bind(null, id, "invitation")}
                        label="Resend invitation" pendingLabel="Sending…" />
        )}
        {pendingLink && (
          <ActionButton action={consultantAction.bind(null, id, "recovery/revoke")}
                        label="Cancel pending link" pendingLabel="Cancelling…" />
        )}
        <div className="space-y-1">
          <ActionButton action={consultantAction.bind(null, id, "sessions/revoke")}
                        label="Revoke Sessions" pendingLabel="Revoking…" />
          <p className="text-xs text-ink-muted">
            Signs this account out of every browser{isSelf ? ", including this one" : ""}. The password is unchanged.
          </p>
        </div>
        {!isSelf && <StatusForm consultant={consultant} />}
      </div>
    </details>
  );
}
