import Link from "next/link";

import { deleteInternalTestEngagement } from "@/app/workspace-actions";
import { NorthStarCard, UnfinishedInterviews } from "@/components/discovery-section";
import { Detail } from "@/components/field";
import { InternalTestBadge } from "@/components/internal-test-badge";
import { InternalTestDeleteForm } from "@/components/internal-test-delete-form";
import { PageHeader } from "@/components/page-header";
import { PhaseSetupCard } from "@/components/phase-setup-parts";
import { StatusBadge } from "@/components/status-badge";
import {
  apiGet, requireConsultant, type Discovery, type Engagement, type EngagementGuide,
  type EngagementPhaseSummary,
} from "@/lib/api";

export default async function EngagementPage(props: PageProps<"/engagements/[id]">) {
  const me = await requireConsultant();
  const { id } = await props.params;
  const [{ engagement: e }, { discovery }, { phases }, guide] = await Promise.all([
    apiGet<{ engagement: Engagement }>(`/engagements/${encodeURIComponent(id)}`),
    apiGet<{ discovery: Discovery }>(`/engagements/${encodeURIComponent(id)}/discovery`),
    apiGet<{ phases: EngagementPhaseSummary[] }>(`/engagements/${encodeURIComponent(id)}/phases`),
    // The guide card is a convenience: if the guide cannot be read, the overview still renders.
    apiGet<{ guide: EngagementGuide }>(`/engagements/${encodeURIComponent(id)}/guide`)
      .then((r) => r.guide, () => null),
  ]);
  // Phase 235: what is still open, wherever it is, so the consultant can pick any of it up.
  const openPhases = phases.filter((p) => p.status !== "completed");
  const openInterviews = discovery.sessions.some((s) => s.status === "in_progress");
  return (
    <>
      <div className="mb-6 flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <PageHeader title={e.engagement_label ?? "Untitled engagement"} />
          {e.engagement_classification === "internal_test" && <InternalTestBadge deleted={e.source_status === "deleted"} />}
        </div>
        <Link href={`/engagements/${e.id}/edit`}
              className="inline-flex min-h-touch shrink-0 items-center justify-center rounded-peak border border-line bg-surface px-6 font-medium hover:border-brand">
          Edit engagement
        </Link>
      </div>
      {e.source_status === "deleted" && (
        <p className="peak-card mb-6">
          This internal test engagement was deleted{e.deleted_at ? ` on ${e.deleted_at.slice(0, 10)}` : ""}. Its
          history is kept for audit; it accepts no new work.
        </p>
      )}
      <section className="peak-card">
        <dl className="grid gap-5 sm:grid-cols-2">
          <Detail label="Client" value={
            <Link href={`/clients/${e.client.id}`} className="inline-flex min-h-touch items-center font-medium text-brand">{e.client.name}</Link>
          } />
          <Detail label="Status" value={<StatusBadge status={e.status} />} />
          <Detail label="Assigned consultant" value={e.assigned_consultant?.name ?? "Unassigned"} />
          <Detail label="Current phase" value={e.current_phase} />
          <div className="sm:col-span-2">
            <Detail label="Objective" value={e.objective && <span className="whitespace-pre-line">{e.objective}</span>} />
          </div>
        </dl>
      </section>

      {/* Phase 237: the Engagement Guide's next step, derived from the same records. */}
      {guide && <section className="peak-card mt-6" aria-labelledby="guide-next">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h2 id="guide-next" className="text-lg font-semibold text-brand">Engagement guide</h2>
            <p className="text-sm text-ink-muted">
              {guide.progress.assessment.complete} of {guide.progress.assessment.total} stages to the Final Report complete
              {guide.current_stage ? ` · current stage: ${guide.current_stage.name}` : ""}
              {guide.report_complete ? " · Final Report released" : ""}
            </p>
            {guide.next_step && (
              <p className="mt-1"><strong>Next:</strong> {guide.next_step.label}{guide.next_step.optional ? " (optional)" : ""}</p>
            )}
          </div>
          <Link href={`/engagements/${e.id}/guide`} className="peak-button shrink-0">
            {guide.next_step ? "Continue" : "Open guide"}
          </Link>
        </div>
      </section>}

      {(openInterviews || openPhases.length > 0) && (
        <section className="mt-8 space-y-3" aria-labelledby="unfinished">
          <h2 id="unfinished" className="text-xl font-semibold text-brand">Continue where you left off</h2>
          <UnfinishedInterviews d={discovery} />
          {openPhases.length > 0 && (
            <ul className="grid gap-3 lg:grid-cols-2">
              {openPhases.map((p) => <li key={p.id}><PhaseSetupCard phase={p} /></li>)}
            </ul>
          )}
        </section>
      )}

      {discovery.discovery_enabled && (
        <div className="mt-8"><NorthStarCard engagementId={e.id} d={discovery} /></div>
      )}

      {me.role === "admin" && e.engagement_classification === "internal_test" && e.source_status === "active" && (
        <InternalTestDeleteForm action={deleteInternalTestEngagement.bind(null, e.id)}
                                label={e.engagement_label ?? ""} />
      )}
    </>
  );
}
