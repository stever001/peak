import type { Metadata } from "next";
import Link from "next/link";

import { GuideProgress, GuideStageCard, MethodGuideContent } from "@/components/guide";
import { PrintButton } from "@/components/print-button";
import { apiGet, requireConsultant, type EngagementGuide, type MethodGuide } from "@/lib/api";

export const metadata: Metadata = { title: "Peak Engagement Guide" };

/** US Letter, readable margins, page numbers where the browser supports page margin boxes. */
const PRINT_CSS = `
@page { size: letter; margin: 0.75in 0.75in 0.8in;
  @bottom-left { content: "Peak Engagement Guide"; font: 9pt Calibri, Arial, sans-serif; color: #52606d; }
  @bottom-right { content: "Page " counter(page) " of " counter(pages); font: 9pt Calibri, Arial, sans-serif; color: #52606d; } }
@media print {
  html, body { background: #fff !important; font-size: 11pt; }
  a { color: inherit; text-decoration: none; }
  .peak-card { box-shadow: none !important; border: 1px solid #c9d1d9; }
  h2, h3, h4 { break-after: avoid; }
  li, p { orphans: 3; widows: 3; }
}`;

function generatedAt(now: Date) {
  return new Intl.DateTimeFormat("en-US", {
    dateStyle: "long", timeStyle: "short", timeZone: "UTC",
  }).format(now) + " UTC";
}

/**
 * Phase 237: the printable Peak Engagement Guide, outside the workspace layout so no navigation or
 * application chrome is printed. The browser's print dialog saves it as PDF. With `?engagement=`, it
 * opens with that engagement's progress as a clearly labelled point-in-time snapshot. The snapshot
 * shows names and statuses only: no record identifiers, links or account details.
 */
export default async function PrintGuidePage(props: PageProps<"/print/guide">) {
  await requireConsultant();
  const engagementParam = (await props.searchParams).engagement;
  const engagementId = typeof engagementParam === "string" && engagementParam ? engagementParam : null;
  const [{ guide }, snapshot] = await Promise.all([
    apiGet<{ guide: MethodGuide }>("/method-guide"),
    engagementId
      ? apiGet<{ guide: EngagementGuide }>(`/engagements/${encodeURIComponent(engagementId)}/guide`)
      : Promise.resolve(null),
  ]);
  const g = snapshot?.guide ?? null;
  const now = new Date();
  return (
    <div className="mx-auto max-w-3xl bg-surface px-6 py-8 text-ink print:max-w-none print:p-0">
      <style>{PRINT_CSS}</style>
      <div className="mb-6 flex flex-wrap items-center gap-4 print:hidden">
        <PrintButton />
        <Link href={g ? `/engagements/${encodeURIComponent(g.engagement.id)}/guide` : "/guide"}
              className="inline-flex min-h-touch items-center font-medium text-brand underline">Back</Link>
        <p className="text-sm text-ink-muted">Choose “Save as PDF” as the destination to download it.</p>
      </div>

      <header className="mb-8 border-b-2 border-brand pb-4">
        <p className="text-sm font-semibold uppercase tracking-wide text-ink-muted">Peak · Consultant reference</p>
        <h1 className="text-3xl font-bold text-brand">{guide.title}</h1>
        <p className="text-sm text-ink-muted">Guide edition {guide.version}</p>
      </header>

      {g && (
        <section aria-labelledby="snapshot" className="mb-8 break-after-page">
          <h2 id="snapshot" className="mb-2 text-2xl font-semibold text-brand">Engagement progress snapshot</h2>
          <p className="mb-3 rounded-peak border-2 border-ink p-3 font-semibold">
            Point-in-time record generated {generatedAt(now)}. It is not a live status report: the engagement may
            have changed since.
          </p>
          {g.training && (
            <p className="mb-3 rounded-peak border-2 border-attention p-3 text-center font-bold tracking-wide">{g.training_label}</p>
          )}
          <dl className="mb-4 grid grid-cols-[auto_1fr] gap-x-4 gap-y-1">
            <dt className="font-semibold">Client</dt><dd>{g.engagement.client ?? "Not recorded"}</dd>
            <dt className="font-semibold">Engagement</dt><dd>{g.engagement.name ?? "Untitled engagement"}</dd>
            <dt className="font-semibold">Type</dt><dd>{g.training ? "Internal Test (training)" : "Client engagement"}</dd>
            <dt className="font-semibold">Current stage</dt><dd>{g.current_stage?.name ?? "All stages to the Final Report are complete"}</dd>
            {g.report_complete && <><dt className="font-semibold">Final Report</dt><dd>Released; the Final Report workflow is complete</dd></>}
            <dt className="font-semibold">Next step</dt><dd>{g.next_step ? `${g.next_step.label}${g.next_step.optional ? " (optional)" : ""} (${g.next_step.stage_name})` : "None recorded"}</dd>
          </dl>
          <div className="mb-4"><GuideProgress g={g} /></div>
          {g.stages.map((s) => <GuideStageCard key={s.key} stage={s} print />)}
        </section>
      )}

      <MethodGuideContent guide={guide} print />
    </div>
  );
}
