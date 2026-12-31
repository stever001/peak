import Link from "next/link";

import { GuideProgress, GuideStageCard, TrainingContent } from "@/components/guide";
import { InternalTestBadge } from "@/components/internal-test-badge";
import { PageHeader } from "@/components/page-header";
import { apiGet, requireConsultant, type EngagementGuide, type MethodGuide } from "@/lib/api";

/**
 * Phase 237: the engagement navigator. Every status comes from `GET /engagements/{id}/guide`, derived
 * on each request from the same records the section pages read; nothing here is entered or stored.
 * Each step links to the existing screen where it is done, and that screen still enforces every rule.
 */
export default async function EngagementGuidePage(props: PageProps<"/engagements/[id]/guide">) {
  await requireConsultant();
  const { id } = await props.params;
  const eid = encodeURIComponent(id);
  const [{ guide: g }, { guide: method }] = await Promise.all([
    apiGet<{ guide: EngagementGuide }>(`/engagements/${eid}/guide`),
    apiGet<{ guide: MethodGuide }>("/method-guide"),
  ]);
  const byKey = Object.fromEntries(method.stages.map((s) => [s.key, s]));
  const section = (group: "assessment" | "follow_on") => g.stages.filter((s) => s.group === group);
  return (
    <>
      <div className="mb-6 flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <PageHeader title="Engagement guide" />
          <p className="text-ink-muted">{g.engagement.client ?? "Client"} · {g.engagement.name ?? "Untitled engagement"}</p>
          <div className="mt-2">
            {g.training ? <InternalTestBadge deleted={g.engagement.deleted} />
              : <span className="inline-flex rounded-full border border-line px-3 py-1 text-xs font-semibold">Client engagement</span>}
          </div>
        </div>
        <div className="flex flex-col gap-2 sm:items-end">
          <Link href={`/print/guide?engagement=${eid}`} className="peak-button shrink-0">Download / Print with progress</Link>
          <Link href="/print/guide" className="text-sm font-medium text-brand underline">Print the guide only</Link>
        </div>
      </div>

      {g.training && (
        <section className="mb-6 rounded-peak border-2 border-attention bg-highlight/40 p-4" aria-labelledby="training-note">
          <h2 id="training-note" className="font-semibold">Training engagement: {g.training_label}</h2>
          <p className="mt-1">{method.training.purpose}</p>
          <details className="mt-2">
            <summary className="inline-flex min-h-touch cursor-pointer items-center font-medium text-brand">How to practise</summary>
            <TrainingContent guide={method} />
          </details>
        </section>
      )}

      <section className="peak-card mb-6 space-y-4" aria-labelledby="where">
        <h2 id="where" className="text-xl font-semibold text-brand">Where this engagement stands</h2>
        <GuideProgress g={g} />
        {g.current_stage && <p><strong>Current stage:</strong> {g.current_stage.name}</p>}
        {g.report_complete && (
          <p role="status">
            <span aria-hidden="true">✓ </span><strong>The Final Report workflow is complete:</strong> the report is
            released. Everything after this is optional.{" "}
            <Link href={`/engagements/${g.engagement.id}/final-report`} className="font-medium text-brand underline">Open the released report</Link>
          </p>
        )}
        {!g.accepts_work && <p>This engagement was deleted. Its history can be read; it accepts no new work.</p>}
        {g.next_step && (
          <div className="rounded-peak border-l-4 border-brand bg-canvas p-4">
            <p className="text-sm font-semibold uppercase tracking-wide text-ink-muted">
              {g.next_step.optional ? "Optional next step" : "Recommended next step"} · {g.next_step.stage_name}
            </p>
            {g.next_step.href ? (
              <Link href={g.next_step.href} className="mt-2 inline-flex min-h-touch items-center text-lg font-semibold text-brand underline">
                {g.next_step.label}{g.next_step.optional ? " (optional)" : ""}{g.next_step.waiting ? ": view" : ""}
              </Link>
            ) : <p className="mt-2 text-lg font-semibold">{g.next_step.label}</p>}
          </div>
        )}
        <p className="text-sm text-ink-muted">
          Statuses are read from the engagement&apos;s records each time this page opens. Do the work on the linked
          screen, then come back here to see the updated progress.
        </p>
      </section>

      <h2 className="mb-3 text-xl font-semibold text-brand">Stages to the Final Report</h2>
      <div className="space-y-4">{section("assessment").map((s) => <GuideStageCard key={s.key} stage={s} method={byKey[s.key]} />)}</div>
      <h2 className="mt-8 mb-3 text-xl font-semibold text-brand">Follow-on work</h2>
      <div className="space-y-4">{section("follow_on").map((s) => <GuideStageCard key={s.key} stage={s} method={byKey[s.key]} />)}</div>
      <p className="mt-6"><Link href="/guide" className="font-medium text-brand underline">Read the full Engagement Guide</Link></p>
    </>
  );
}
