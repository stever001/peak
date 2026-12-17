import { DiscoveryUnavailable, InterviewsPanel } from "@/components/discovery-section";
import { PageHeader } from "@/components/page-header";
import { apiGet, requireConsultant, type Discovery } from "@/lib/api";

/** Phase 235: every interview of the engagement, unfinished first, each resumable. */
export default async function InterviewsPage(props: PageProps<"/engagements/[id]/interviews">) {
  await requireConsultant();
  const { id } = await props.params;
  const { discovery } = await apiGet<{ discovery: Discovery }>(`/engagements/${encodeURIComponent(id)}/discovery`);
  return (
    <>
      <PageHeader title="Interviews" />
      {discovery.discovery_enabled ? <InterviewsPanel engagementId={id} d={discovery} /> : <DiscoveryUnavailable />}
    </>
  );
}
