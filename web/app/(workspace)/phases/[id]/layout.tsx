import { EngagementNav } from "@/components/engagement-nav";
import { apiGet, type EngagementPhaseDetail } from "@/lib/api";

/** Phase 235: a phase's pages (setup, work plan, tasks, record) sit under its engagement's Work plans. */
export default async function PhaseLayout(props: LayoutProps<"/phases/[id]">) {
  const { id } = await props.params;
  const { phase } = await apiGet<{ phase: EngagementPhaseDetail }>(`/phases/${encodeURIComponent(id)}`);
  return (
    <>
      <EngagementNav engagementId={phase.engagement_id} active="work-plans" />
      {props.children}
    </>
  );
}
