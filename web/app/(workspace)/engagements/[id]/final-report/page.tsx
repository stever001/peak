import { ArtifactReviewPanel } from "@/components/artifact-review-panel";
import { FinalReportView } from "@/components/final-report-view";
import { InternalTestBadge } from "@/components/internal-test-badge";
import { PageHeader } from "@/components/page-header";
import {
  apiGet, requireConsultant, type ConsultantOption, type FinalReportResponse, type FinalReportReview,
} from "@/lib/api";

/**
 * The engagement's internal Final Report. The draft is derived on every request from the internal
 * assessment and is never written by viewing it. The internal review panel (Phase 213) prepares a release
 * package only when a consultant asks: an immutable version with its web page and DOCX rendered once and
 * stored. Approvers review those stored files, and the two approvals and the release apply to that package.
 */
export default async function FinalReportPage(props: PageProps<"/engagements/[id]/final-report">) {
  const me = await requireConsultant();
  const { id } = await props.params;
  const path = `/engagements/${encodeURIComponent(id)}/final-report`;
  const [{ engagement, report, markdown }, { review }, { consultants }] = await Promise.all([
    apiGet<FinalReportResponse>(path),
    apiGet<{ review: FinalReportReview }>(`${path}/packages`),
    apiGet<{ consultants: ConsultantOption[] }>("/consultant-options"),
  ]);
  return (
    <>
      <div className="mb-6 flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <PageHeader title="Final report (internal draft)" />
          {engagement.engagement_classification === "internal_test" && (
            <InternalTestBadge deleted={engagement.source_status === "deleted"} />
          )}
        </div>
        <div className="flex flex-col gap-3 sm:flex-row sm:flex-wrap sm:justify-end">
          {/* A plain link, not <Link>: the route handler answers with a file attachment. */}
          <a href={`/engagements/${engagement.id}/final-report/docx`} download className="peak-button shrink-0">
            Download DOCX
          </a>
        </div>
      </div>
      <ArtifactReviewPanel review={review} engagementId={engagement.id} meId={me.id}
                           lead={engagement.assigned_consultant} options={consultants}
                           internalTest={engagement.engagement_classification === "internal_test"} />
      <h2 className="mb-3 text-xl font-semibold text-brand">Live draft (working state)</h2>
      <FinalReportView r={report} markdown={markdown} engagementId={engagement.id} />
    </>
  );
}
