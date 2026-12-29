"use client";

import Link from "next/link";
import { useActionState, useEffect, useMemo, useState } from "react";

import { checkLink, completeLink, type LinkState } from "@/app/account-actions";
import { FormMessage } from "@/components/form-message";

type Kind = "reset" | "activation";
type Phase = { step: "reading" } | { step: "invalid"; message: string } | { step: "ready"; token: string };

/** Remove any fragment from the address bar and the current history entry. Idempotent. */
function clearFragment(): void {
  if (window.location.hash) window.history.replaceState(null, "", window.location.pathname);
}

/** Read the token from the fragment once, then remove it from the address bar and history. */
function takeTokenFromFragment(): string {
  const match = /(?:^#|&)token=([A-Za-z0-9_-]{32,128})(?:&|$)/.exec(window.location.hash);
  clearFragment();
  return match ? match[1] : "";
}

function PasswordForm({ kind, token }: { kind: Kind; token: string }) {
  const action = useMemo(() => completeLink.bind(null, kind, token), [kind, token]);
  const [state, formAction, pending] = useActionState<LinkState, FormData>(action, {});
  // The router can restore its stored URL (with the fragment) after an action; clear it again.
  useEffect(clearFragment, [state]);
  if (state.done) {
    return (
      <div className="space-y-5">
        <FormMessage state={state} />
        <Link href={state.success ? "/login" : kind === "reset" ? "/forgot-password" : "/login"}
              className="peak-button inline-flex w-full items-center justify-center">
          {state.success ? "Go to sign in" : kind === "reset" ? "Request a new link" : "Back to sign in"}
        </Link>
      </div>
    );
  }
  return (
    <form action={formAction} className="space-y-5">
      <div>
        <label htmlFor="new_password" className="peak-label">
          {kind === "activation" ? "Choose a password" : "New password"}
        </label>
        <input id="new_password" name="new_password" type="password" required minLength={12} maxLength={256}
               autoComplete="new-password" className="peak-input" />
        <p className="mt-1 text-sm text-ink-muted">At least 12 characters.</p>
      </div>
      <div>
        <label htmlFor="confirm_password" className="peak-label">Confirm password</label>
        <input id="confirm_password" name="confirm_password" type="password" required minLength={12}
               maxLength={256} autoComplete="new-password" className="peak-input" />
      </div>
      <FormMessage state={state} />
      <button type="submit" disabled={pending} className="peak-button w-full">
        {pending ? "Saving…" : kind === "activation" ? "Activate account" : "Change password"}
      </button>
    </form>
  );
}

/**
 * Phase 236: the page a reset or activation email links to. The token is in the URL fragment,
 * which browsers never send to a server, so it stays out of request logs; it is sent only in the
 * body of the check and completion calls. Completing does not sign in: the consultant then signs in
 * normally.
 */
export function LinkPasswordForm({ kind }: { kind: Kind }) {
  const [phase, setPhase] = useState<Phase>({ step: "reading" });
  useEffect(() => {
    const token = takeTokenFromFragment();
    const checked = token
      ? checkLink(kind, token)
      : Promise.resolve({ ok: false, message: "This link is incomplete. Open the link from your email again." });
    checked.then((r) => {
      clearFragment();
      setPhase(r.ok ? { step: "ready", token } : { step: "invalid", message: r.message ?? "This link is not valid." });
    });
  }, [kind]);

  if (phase.step === "reading") return <p className="text-sm text-ink-muted">Checking your link…</p>;
  if (phase.step === "invalid") {
    return (
      <div className="space-y-5">
        <FormMessage state={{ error: phase.message }} />
        <Link href={kind === "reset" ? "/forgot-password" : "/login"}
              className="peak-button inline-flex w-full items-center justify-center">
          {kind === "reset" ? "Request a new link" : "Back to sign in"}
        </Link>
      </div>
    );
  }
  return <PasswordForm kind={kind} token={phase.token} />;
}
