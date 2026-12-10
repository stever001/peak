import Link from "next/link";

import { PageHeader } from "@/components/page-header";
import { DeliveryLabel, ProposalContentView } from "@/components/proposal-view";
import { apiGet, requireConsultant, type ProposalVersion } from "@/lib/api";
import { formatDate } from "@/lib/labels";

/** Phase 230: one fixed proposal version, exactly as stored. Never recomposed from current records. */
export default async function ProposalVersionPage(
  props: PageProps<"/engagements/[id]/proposals/[proposalId]/versions/[versionId]">,
) {
  await requireConsultant();
  const { id, proposalId, versionId } = await props.params;
  const { version: v } = await apiGet<{ version: ProposalVersion }>(`/proposal-versions/${encodeURIComponent(versionId)}`);
  return (
    <>
      <Link href={`/engagements/${id}/proposals/${proposalId}`}
            className="mb-4 inline-flex min-h-touch items-center text-sm font-medium text-brand">
        ← Working draft
      </Link>
      <PageHeader title={`Version ${v.version_number}`}
                  intro={`Fixed ${formatDate(v.created_at)} from draft ${v.source_references.proposal_draft_number}. Shown exactly as stored; later changes to the roadmap or the draft do not change it.`} />
      <DeliveryLabel label={v.delivery_status_label} />
      {!v.hash_verified && (
        <p role="alert" className="peak-card mb-6 font-semibold">The stored content no longer matches its recorded hash.</p>
      )}
      <ProposalContentView c={v.content} />
    </>
  );
}
