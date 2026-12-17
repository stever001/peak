"use client";

import { clearDrafts } from "@/lib/interview-drafts";

/** Sign out. Phase 235: also forgets this tab's unsaved interview drafts before the session ends. */
export function SignOutForm({ action, className }: { action: () => Promise<void>; className: string }) {
  return (
    <form action={action} onSubmit={() => clearDrafts()}>
      <button type="submit" className={className}>Sign out</button>
    </form>
  );
}
