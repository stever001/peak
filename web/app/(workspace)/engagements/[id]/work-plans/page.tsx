import { PageHeader } from "@/components/page-header";
import { WorkPlanSection } from "@/components/work-plan-section";
import { apiGet, requireConsultant, type EngagementPhaseSummary, type Roadmap } from "@/lib/api";

/** Phase 235: the engagement's phases and their work plans. */
export default async function WorkPlansPage(props: PageProps<"/engagements/[id]/work-plans">) {
  await requireConsultant();
  const { id } = await props.params;
  const eid = encodeURIComponent(id);
  const [{ phases }, { roadmap }] = await Promise.all([
    apiGet<{ phases: EngagementPhaseSummary[] }>(`/engagements/${eid}/phases`),
    apiGet<{ roadmap: Roadmap }>(`/engagements/${eid}/roadmap`),
  ]);
  return (
    <>
      <PageHeader title="Work plans" />
      <WorkPlanSection engagementId={id} phases={phases} roadmap={roadmap} />
    </>
  );
}
