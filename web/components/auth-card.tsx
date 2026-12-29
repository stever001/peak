import type { ReactNode } from "react";

import { PeakMark } from "@/components/peak-mark";

/** The centred card used by sign-in and the public account pages (Phase 236). */
export function AuthCard({ title, children }: { title: string; children: ReactNode }) {
  return (
    <main className="flex min-h-dvh items-center justify-center bg-brand px-4 py-10">
      <div className="w-full max-w-md rounded-peak bg-surface p-6 shadow-xl sm:p-10">
        <div className="mb-8 flex items-center gap-3">
          <PeakMark />
          <div>
            <p className="text-xl font-semibold text-brand">Peak</p>
            <p className="text-sm text-ink-muted">Consultant Workspace</p>
          </div>
        </div>
        <h1 className="mb-6 text-2xl font-semibold">{title}</h1>
        {children}
      </div>
    </main>
  );
}
