import { AssessmentView } from "@/components/assessment-view";
import { PageHeader } from "@/components/page-header";
import { apiGet, apiPublicUrl, requireConsultant, type AssessmentResponse } from "@/lib/api";

/**
 * The engagement's internal assessment, derived on every request from persisted records. Phase 228:
 * the one thing written here is a consultant's own recommendation for an eligible finding.
 */
export default async function AssessmentPage(props: PageProps<"/engagements/[id]/assessment">) {
  await requireConsultant();
  const { id } = await props.params;
  const {
    engagement, assessment, observation_evidence, observation_origins, recommendation_history, recommendation_roadmap_items,
  } = await apiGet<AssessmentResponse>(
    `/engagements/${encodeURIComponent(id)}/assessment`,
  );
  return (
    <>
      <PageHeader title="Internal assessment" />
      <AssessmentView a={assessment} engagementId={engagement.id}
                      evidence={observation_evidence ? { links: observation_evidence, apiUrl: apiPublicUrl() } : undefined}
                      origins={observation_origins} history={recommendation_history}
                      roadmap={recommendation_roadmap_items} />
    </>
  );
}
