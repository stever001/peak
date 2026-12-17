import { EngagementNav } from "@/components/engagement-nav";
import { apiGet, type InterviewSession } from "@/lib/api";

/** Phase 235: an interview keeps its engagement's navigation, so the consultant can leave and return. */
export default async function InterviewLayout(props: LayoutProps<"/interviews/[id]">) {
  const { id } = await props.params;
  const { session } = await apiGet<{ session: InterviewSession }>(`/sessions/${encodeURIComponent(id)}`);
  return (
    <>
      <EngagementNav engagementId={session.engagement.id} active="interviews" />
      {props.children}
    </>
  );
}
