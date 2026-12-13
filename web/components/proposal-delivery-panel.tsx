import { prepareProposalPackage } from "@/app/proposal-actions";
import { PackageHistory } from "@/components/artifact-review-panel";
import { SubmitVersionForm } from "@/components/artifact-review-forms";
import { InternalTestBadge } from "@/components/internal-test-badge";
import { ProposalAcceptancePanel } from "@/components/proposal-acceptance-panel";
import { ProposalWorkPanel } from "@/components/proposal-work-panel";
import { Pill } from "@/components/work-plan-parts";
import type {
  ConsultantOption, PersonRef, ProposalAcceptanceState, ProposalReview, ProposalWorkState,
} from "@/lib/api";

/**
 * Phase 232: review and client delivery of a commercial proposal, through the same release packages as the Final
 * Report (Phase 213). A package holds the proposal's latest fixed version with its client-facing web page and DOCX,
 * rendered once and stored. The Lead Consultant approves, then a designated Final Approver, then one of them
 * releases. The released files are available here to signed-in consultants only; nothing is sent to anyone.
 * Release is not client acceptance and authorizes no work.
 */
export async function ProposalDeliveryPanel({ review, acceptance, work, engagementId, meId, lead, options, internalTest }: {
  review: ProposalReview; acceptance: ProposalAcceptanceState | null; work: ProposalWorkState | null;
  engagementId: string; meId: string;
  lead: PersonRef | null; options: ConsultantOption[]; internalTest: boolean;
}) {
  const latest = review.latest_version;
  const [latestPackage] = review.packages;
  const prepare = latest ? prepareProposalPackage.bind(null, engagementId, review.proposal_id, latest.id) : null;
  return (
    <section className="peak-card mt-8 space-y-5" aria-labelledby="delivery">
      <div className="flex flex-wrap items-center gap-2">
        <h2 id="delivery" className="text-xl font-semibold text-brand">Review and client delivery</h2>
        <Pill>Internal only</Pill>
        {internalTest && <InternalTestBadge />}
      </div>
      <p className="text-sm text-ink-muted">
        Approval applies to a release package: the latest fixed version of this proposal with its exact client-facing
        web page and DOCX file, stored when the package is prepared. The client files leave out internal identifiers,
        record details and approvals. The Lead Consultant approves first, then {internalTest
          ? "the consultant designated as Final Approver, who on an Internal Test engagement may be the Lead"
          : "a different consultant designated as Final Approver"}. Release makes the files available here for
        delivery; it is not client acceptance and does not authorize any work.
      </p>

      {review.released_package_id && (
        <p className="rounded-peak bg-canvas px-4 py-3 text-sm font-medium">
          A package of this proposal is released for client delivery. Its files are kept exactly as approved.
        </p>
      )}

      {/* Phase 233: shown once a release exists (or an acceptance was ever recorded). */}
      {acceptance && (acceptance.current_release || acceptance.history.length > 0) && (
        <ProposalAcceptancePanel acceptance={acceptance} engagementId={engagementId} meId={meId} />
      )}
      {/* Phase 234: shown once an acceptance was ever recorded. */}
      {work && acceptance && acceptance.history.length > 0 && (
        <ProposalWorkPanel work={work} engagementId={engagementId} />
      )}

      {!review.can_prepare ? (
        review.prepare_blockers.length > 0 && (
          <div className="space-y-2 rounded-peak border-l-4 border-attention bg-canvas px-4 py-3 text-sm">
            <p className="font-medium">
              {latest ? `Version ${latest.version_number} can't be packaged for client delivery yet:` : "Nothing to package yet:"}
            </p>
            <ul className="list-disc pl-5">{review.prepare_blockers.map((b) => <li key={b}>{b}</li>)}</ul>
          </div>
        )
      ) : review.latest_package_matches_latest_version ? (
        <p className="text-sm">The latest package holds version {latest!.version_number}, the latest fixed version.</p>
      ) : (
        <div className="space-y-3">
          <p className="text-sm">
            {latestPackage
              ? `Version ${latest!.version_number} is newer than package ${latestPackage.package_number}. To deliver it, prepare a new package; approvals never carry over.`
              : `Version ${latest!.version_number} has its scope, fees and payment terms. Prepare a package to start review.`}
          </p>
          {prepare && <SubmitVersionForm action={prepare} label="Prepare release package" />}
        </div>
      )}

      <PackageHistory packages={review.packages} reviewPath={`/engagements/${engagementId}/proposals/${review.proposal_id}`}
                      noun="proposal" meId={meId} lead={lead} options={options} internalTest={internalTest} />
    </section>
  );
}
