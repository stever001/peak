import { DiscoveryUnavailable, ObservationsPanel } from "@/components/discovery-section";
import { PageHeader } from "@/components/page-header";
import { apiGet, apiPublicUrl, getEngagementEvidence, requireConsultant, type Discovery } from "@/lib/api";

/** Phase 235: record an observation and see the engagement's observations. */
export default async function ObservationsPage(props: PageProps<"/engagements/[id]/observations">) {
  await requireConsultant();
  const { id } = await props.params;
  const [{ discovery }, ev] = await Promise.all([
    apiGet<{ discovery: Discovery }>(`/engagements/${encodeURIComponent(id)}/discovery`),
    getEngagementEvidence(id),
  ]);
  return (
    <>
      <PageHeader title="Observations" />
      {discovery.discovery_enabled
        ? <ObservationsPanel engagementId={id} d={discovery} evidence={ev && { ev, apiUrl: apiPublicUrl() }} />
        : <DiscoveryUnavailable />}
    </>
  );
}
