import Link from "next/link";

import { fixProposalVersion, saveProposalDraft } from "@/app/proposal-actions";
import { PageHeader } from "@/components/page-header";
import { FixVersionForm, ProposalDraftForm, type SelectableItem } from "@/components/proposal-forms";
import { ProposalDeliveryPanel } from "@/components/proposal-delivery-panel";
import { DeliveryLabel, ProposalContentView } from "@/components/proposal-view";
import { Pill } from "@/components/work-plan-parts";
import {
  apiFetch, apiGet, requireConsultant, type ConsultantOption, type Engagement, type Proposal,
  type ProposalAcceptanceState, type ProposalReview, type ProposalWorkState,
} from "@/lib/api";
import { formatDate } from "@/lib/labels";
import { ROADMAP_ORIGIN_LABELS, ROADMAP_STATUS_LABELS } from "@/lib/phase-setup";

const DETAILS = "rounded-peak border border-line p-4";
const SUMMARY = "inline-flex min-h-touch cursor-pointer items-center font-medium text-brand";

/**
 * Phase 230: one draft proposal. Review the roadmap work it quotes, revise and save the working draft, and
 * deliberately fix a version for internal review. The working draft is never client-facing. Phase 232: a complete
 * fixed version can be packaged, approved and released for client delivery in the panel below the preview.
 * Phase 233: the client's acceptance of a release can be recorded there too; it authorizes no work.
 * Phase 234: from that acceptance, the Lead or an Admin deliberately authorizes work, one phase at a time.
 */
export default async function ProposalPage(props: PageProps<"/engagements/[id]/proposals/[proposalId]">) {
  const me = await requireConsultant();
  const { id, proposalId } = await props.params;
  const [{ proposal: p }, delivery, accepted, work, { engagement }, { consultants }] = await Promise.all([
    apiGet<{ proposal: Proposal }>(`/proposals/${encodeURIComponent(proposalId)}`),
    // Null while an API without Phase 232 is live (404): the page then shows no delivery panel.
    apiFetch(`/proposals/${encodeURIComponent(proposalId)}/packages`)
      .then(async (res) => (res.ok ? (await res.json()) as { review: ProposalReview } : null)),
    // Null while an API without Phase 233 is live (404): the delivery panel then shows no acceptance section.
    apiFetch(`/proposals/${encodeURIComponent(proposalId)}/acceptance`)
      .then(async (res) => (res.ok ? (await res.json()) as { acceptance: ProposalAcceptanceState } : null)),
    // Null while an API without Phase 234 is live (404): no work authorization section is shown.
    apiFetch(`/proposals/${encodeURIComponent(proposalId)}/work-authorization`)
      .then(async (res) => (res.ok ? (await res.json()) as { work: ProposalWorkState } : null)),
    apiGet<{ engagement: Engagement }>(`/engagements/${encodeURIComponent(id)}`),
    apiGet<{ consultants: ConsultantOption[] }>("/consultant-options"),
  ]);
  const base = `/engagements/${p.engagement_id}/proposals`;
  const stale = p.sources.filter((s) => !s.suitable);

  const items: SelectableItem[] = [
    ...p.sources.map((s) => ({
      id: s.roadmap_item_id, title: s.item?.title ?? s.roadmap_item_id, checked: true,
      detail: [s.roadmap_status && ROADMAP_STATUS_LABELS[s.roadmap_status], s.item && ROADMAP_ORIGIN_LABELS[s.item.origin]]
        .filter(Boolean).join(" · "),
      warning: s.suitable ? undefined
        : `${s.suitability_text} Untick it to remove it; once removed it cannot be added back.`,
    })),
    ...p.eligible_roadmap_items.map((i) => ({
      id: i.roadmap_item_id, title: i.title, checked: false,
      detail: [ROADMAP_STATUS_LABELS[i.status], ROADMAP_ORIGIN_LABELS[i.origin],
               i.from_recommendation && "From a consultant recommendation"].filter(Boolean).join(" · "),
    })),
  ];

  return (
    <>
      <Link href={base} className="mb-4 inline-flex min-h-touch items-center text-sm font-medium text-brand">
        ← Draft proposals
      </Link>
      <PageHeader title={p.draft.content.title}
                  intro={[`Draft ${p.draft.draft_number}`, p.draft.saved_by && `saved by ${p.draft.saved_by}`,
                          formatDate(p.draft.saved_at)].filter(Boolean).join(" · ")} />
      <DeliveryLabel label={p.delivery_status_label} />

      {stale.length > 0 && (
        <section className="peak-card mb-6 space-y-3 border-attention" aria-labelledby="reassess">
          <h2 id="reassess" className="text-lg font-semibold">This proposal needs reassessment</h2>
          <p className="text-sm">
            Selected roadmap work has changed since it was chosen. The draft keeps it as it was; nothing is replaced
            for you. Remove it, or add its current version, then save before fixing a new version.
          </p>
          <ul className="space-y-2 text-sm">
            {stale.map((s) => (
              <li key={s.roadmap_item_id} className="rounded-peak bg-canvas px-4 py-3">
                <span className="font-medium">{s.item?.title ?? s.roadmap_item_id}</span>: {s.suitability_text}
                {s.recommendation && !s.recommendation.current && ` ${s.recommendation.status_text}`}
                {s.superseded_by_item_id && (
                  <Link href={`/engagements/${id}/roadmap#item-${s.superseded_by_item_id}`}
                        className="ml-1 font-medium text-brand">See the revised item on the roadmap</Link>
                )}
              </li>
            ))}
          </ul>
        </section>
      )}

      <div className="grid gap-8 xl:grid-cols-2">
        <section aria-labelledby="edit" className="space-y-3">
          <h2 id="edit" className="text-xl font-semibold text-brand">Working draft</h2>
          {p.enabled ? (
            <div className="peak-card">
              <ProposalDraftForm action={saveProposalDraft.bind(null, p.engagement_id, p.id, p.draft.id)}
                                 draft={p.draft.content} items={items} submitLabel="Save draft" />
            </div>
          ) : (
            <p className="peak-card text-ink-muted">This engagement accepts no new work; the proposal is kept for the record.</p>
          )}
        </section>

        <section aria-labelledby="preview" className="space-y-3">
          <h2 id="preview" className="text-xl font-semibold text-brand">Preview of the saved draft</h2>
          <p className="text-sm text-ink-muted">
            Composed from the saved draft and Peak&apos;s records each time this page opens. It is not stored until you
            fix a version.
          </p>
          <ProposalContentView c={p.preview} />

          <div className="peak-card space-y-3">
            <h3 className="text-lg font-semibold text-brand">Fix a version for internal review</h3>
            <p className="text-sm text-ink-muted">
              A fixed version is an exact, unchangeable copy of this draft for internal review. It is not approved for
              client delivery and is not sent to anyone.
            </p>
            {p.latest_version_matches_draft && (
              <p className="text-sm font-medium">The latest fixed version already matches this draft.</p>
            )}
            {p.fix_blockers.length > 0 && (
              <ul className="list-disc space-y-1 pl-6 text-sm">
                {p.fix_blockers.map((b, i) => <li key={i}>{b.text}</li>)}
              </ul>
            )}
            <FixVersionForm action={fixProposalVersion.bind(null, p.engagement_id, p.id, p.draft.id)}
                            disabled={!p.can_fix_version} />
          </div>
        </section>
      </div>

      {delivery && (
        <ProposalDeliveryPanel review={delivery.review} acceptance={accepted?.acceptance ?? null}
                               work={work?.work ?? null}
                               engagementId={p.engagement_id} meId={me.id}
                               lead={engagement.assigned_consultant} options={consultants}
                               internalTest={engagement.engagement_classification === "internal_test"} />
      )}

      <section aria-labelledby="versions" className="mt-8 space-y-3">
        <h2 id="versions" className="text-xl font-semibold text-brand">Fixed versions</h2>
        {p.versions.length === 0 ? (
          <p className="peak-card text-ink-muted">No version fixed yet.</p>
        ) : (
          <ul className="grid gap-3 lg:grid-cols-2">
            {p.versions.map((v) => (
              <li key={v.id}>
                <Link href={`${base}/${p.id}/versions/${v.id}`}
                      className="peak-card flex min-h-touch items-center justify-between gap-3 hover:border-brand">
                  <span>
                    <span className="font-semibold">Version {v.version_number}</span>
                    <span className="block text-sm text-ink-muted">{formatDate(v.created_at)}</span>
                  </span>
                  {v.superseded_by_version_id ? <Pill>Earlier version</Pill> : <Pill tone="bg-highlight">Latest</Pill>}
                </Link>
              </li>
            ))}
          </ul>
        )}
        <details className={DETAILS}>
          <summary className={SUMMARY}>Saved drafts ({p.drafts.length})</summary>
          <ul className="mt-2 space-y-1 text-sm">
            {p.drafts.map((d) => (
              <li key={d.id}>Draft {d.draft_number} · {[d.saved_by, formatDate(d.saved_at)].filter(Boolean).join(" · ")}</li>
            ))}
          </ul>
        </details>
      </section>
    </>
  );
}
