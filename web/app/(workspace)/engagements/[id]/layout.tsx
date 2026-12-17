import { EngagementNav } from "@/components/engagement-nav";

/** Phase 235: every engagement page carries the engagement navigation; the path selects the section. */
export default async function EngagementLayout(props: LayoutProps<"/engagements/[id]">) {
  const { id } = await props.params;
  return (
    <>
      <EngagementNav engagementId={id} />
      {props.children}
    </>
  );
}
