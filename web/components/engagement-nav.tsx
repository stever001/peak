import { ContextNav, type ContextNavSection } from "@/components/context-nav";
import { apiGet, type Discovery, type Engagement, type EngagementPhaseSummary } from "@/lib/api";

/** Phase 235: the engagement sections, in working order. Keys are used by pages outside /engagements/[id]. */
export type EngagementSection =
  | "overview" | "contacts" | "interviews" | "observations" | "assessment" | "roadmap" | "proposals"
  | "work-plans" | "reports" | "guide";

/** Where a quick action that needs no page of its own lands. */
export function engagementPaths(id: string) {
  const base = `/engagements/${id}`;
  return {
    base,
    addContact: `${base}/contacts#add-contact`,
    startInterview: `${base}/interviews/new`,
    recordObservation: `${base}/observations#record-observation`,
    supplementalQuestion: (returnTo: string) =>
      `/questions/new?engagement=${encodeURIComponent(id)}&return_to=${encodeURIComponent(returnTo)}`,
  };
}

/**
 * The persistent engagement navigation: client and engagement, every section, the number of
 * unfinished interviews and phases, and the quick actions. Read-only; it reads the same records
 * the pages read (deduplicated per request) and gates nothing.
 */
export async function EngagementNav({ engagementId, active }: {
  engagementId: string;
  /** Needed only on pages outside /engagements/[id]; there the path selects the section. */
  active?: EngagementSection;
}) {
  const eid = encodeURIComponent(engagementId);
  const [{ engagement: e }, { discovery }, { phases }] = await Promise.all([
    apiGet<{ engagement: Engagement }>(`/engagements/${eid}`),
    apiGet<{ discovery: Discovery }>(`/engagements/${eid}/discovery`),
    apiGet<{ phases: EngagementPhaseSummary[] }>(`/engagements/${eid}/phases`),
  ]);
  const p = engagementPaths(e.id);
  const sections: ContextNavSection[] = [
    { key: "overview", label: "Overview", href: p.base, exact: true, match: [`${p.base}/edit`] },
    { key: "contacts", label: "Contacts", href: `${p.base}/contacts` },
    { key: "interviews", label: "Interviews", href: `${p.base}/interviews`,
      unfinished: discovery.sessions.filter((s) => s.status === "in_progress").length },
    { key: "observations", label: "Observations", href: `${p.base}/observations` },
    { key: "assessment", label: "Assessment", href: `${p.base}/assessment` },
    { key: "roadmap", label: "Roadmap", href: `${p.base}/roadmap` },
    { key: "proposals", label: "Proposals", href: `${p.base}/proposals` },
    { key: "work-plans", label: "Work plans", href: `${p.base}/work-plans`,
      unfinished: phases.filter((ph) => ph.status !== "completed").length },
    { key: "reports", label: "Reports", href: `${p.base}/final-report` },
    // Phase 237: progress and the next step, read from the same records.
    { key: "guide", label: "Guide", href: `${p.base}/guide` },
  ];
  // Quick actions go to the existing forms; the supplemental question returns to the interviews list.
  const actions = discovery.discovery_enabled && e.source_status !== "deleted" ? [
    { label: "Add key contact", href: p.addContact },
    { label: "Start new interview", href: p.startInterview },
    { label: "Record observation", href: p.recordObservation },
    { label: "Add supplemental question", href: p.supplementalQuestion(`${p.base}/interviews`) },
  ] : [{ label: "Add key contact", href: p.addContact }];
  return (
    <ContextNav label="Engagement"
                context={{ text: e.client.name ?? "Client", href: `/clients/${e.client.id}` }}
                title={{ text: e.engagement_label ?? "Untitled engagement", href: p.base }}
                sections={sections} active={active} actions={actions} />
  );
}
