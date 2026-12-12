import Link from "next/link";

import { createProposal } from "@/app/proposal-actions";
import { PageHeader } from "@/components/page-header";
import { ProposalDraftForm } from "@/components/proposal-forms";
import { DeliveryLabel } from "@/components/proposal-view";
import { Pill } from "@/components/work-plan-parts";
import { apiGet, requireConsultant, type Engagement, type ProposalList } from "@/lib/api";
import { formatDate } from "@/lib/labels";
import { ROADMAP_ORIGIN_LABELS, ROADMAP_STATUS_LABELS } from "@/lib/phase-setup";

const DETAILS = "rounded-peak border border-line p-4";
const SUMMARY = "inline-flex min-h-touch cursor-pointer items-center font-medium text-brand";

/** Phase 230: the engagement's draft proposals for further consulting work, and starting a new one. */
export default async function ProposalsPage(props: PageProps<"/engagements/[id]/proposals">) {
  await requireConsultant();
  const { id } = await props.params;
  const eid = encodeURIComponent(id);
  const [{ engagement: e }, { proposals: list }] = await Promise.all([
    apiGet<{ engagement: Engagement }>(`/engagements/${eid}`),
    apiGet<{ proposals: ProposalList }>(`/engagements/${eid}/proposals`),
  ]);
  const items = list.eligible_roadmap_items.map((i) => ({
    id: i.roadmap_item_id, title: i.title, checked: false,
    detail: [ROADMAP_STATUS_LABELS[i.status], ROADMAP_ORIGIN_LABELS[i.origin],
             i.from_recommendation && "From a consultant recommendation"].filter(Boolean).join(" · "),
  }));

  return (
    <>
      <Link href={`/engagements/${e.id}`} className="mb-4 inline-flex min-h-touch items-center text-sm font-medium text-brand">
        ← {e.engagement_label ?? "Engagement"}
      </Link>
      <PageHeader title="Draft proposals"
                  intro="Describe the further consulting work Peak proposes, from work on the roadmap. A draft proposal sets out scope and, if you state them, your proposed fees and payment terms. It records no client acceptance and authorizes no work." />
      <DeliveryLabel label={list.delivery_status_label} />

      {!list.enabled ? (
        <p className="peak-card text-ink-muted">
          Proposals are available for active engagements created in the consultant workspace.
        </p>
      ) : (
        <div className="space-y-8">
          <section aria-labelledby="drafts" className="space-y-3">
            <h2 id="drafts" className="text-xl font-semibold text-brand">Proposals</h2>
            {list.proposals.length === 0 ? (
              <p className="peak-card text-ink-muted">No draft proposals yet.</p>
            ) : (
              <ul className="grid gap-3 lg:grid-cols-2">
                {list.proposals.map((p) => (
                  <li key={p.id}>
                    <Link href={`/engagements/${e.id}/proposals/${p.id}`}
                          className="peak-card flex min-h-touch flex-col gap-2 hover:border-brand">
                      <span className="flex flex-wrap gap-2">
                        <Pill tone="bg-highlight">Internal draft</Pill>
                        {p.requires_reassessment && <Pill tone="bg-attention">Needs reassessment</Pill>}
                      </span>
                      <span className="break-words text-lg font-semibold text-brand">{p.title}</span>
                      <span className="text-sm text-ink-muted">
                        {[`${p.roadmap_item_count} roadmap item${p.roadmap_item_count === 1 ? "" : "s"}`,
                          `${p.version_count} fixed version${p.version_count === 1 ? "" : "s"}`,
                          p.created_by && `Started by ${p.created_by}`, p.saved_at && `Saved ${formatDate(p.saved_at)}`]
                          .filter(Boolean).join(" · ")}
                      </span>
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </section>

          <details className={`${DETAILS} bg-surface`} open={list.proposals.length === 0}>
            <summary className={SUMMARY}>Start a draft proposal</summary>
            <div className="mt-4">
              <ProposalDraftForm action={createProposal.bind(null, e.id)} items={items} submitLabel="Create draft proposal" />
            </div>
          </details>
          <Link href={`/engagements/${e.id}/roadmap`} className="inline-flex min-h-touch items-center font-medium text-brand">
            Open the roadmap
          </Link>
        </div>
      )}
    </>
  );
}
