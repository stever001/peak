"use client";

/** Phase 237: opens the browser's print dialog, where "Save as PDF" downloads the guide. Never printed. */
export function PrintButton({ label = "Print or save as PDF" }: { label?: string }) {
  return (
    <button type="button" onClick={() => window.print()} className="peak-button print:hidden">
      {label}
    </button>
  );
}
