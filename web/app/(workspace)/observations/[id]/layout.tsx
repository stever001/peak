import { EngagementNav } from "@/components/engagement-nav";
import { apiGet, type Observation } from "@/lib/api";

/** Phase 235: editing an observation stays inside its engagement's Observations. */
export default async function ObservationLayout(props: LayoutProps<"/observations/[id]">) {
  const { id } = await props.params;
  const { observation } = await apiGet<{ observation: Observation }>(`/observations/${encodeURIComponent(id)}`);
  return (
    <>
      <EngagementNav engagementId={observation.engagement_id} active="observations" />
      {props.children}
    </>
  );
}
