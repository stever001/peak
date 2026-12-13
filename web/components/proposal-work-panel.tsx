import Link from "next/link";

import { authorizeProposalWork } from "@/app/proposal-actions";
import { WorkAuthorizationForm } from "@/components/proposal-work-form";
import { Pill } from "@/components/work-plan-parts";
import type { ProposalWorkState, WorkAuthorizationRecord } from "@/lib/api";

const when = (iso: string | null) => (iso ? new Date(iso).toLocaleString("en-US", { timeZone: "UTC" }) + " UTC" : "—");
const PHASE_LABEL = { planned: "Planned", authorized: "Authorized", completed: "Completed" } as const;

function HistoryEntry({ r }: { r: WorkAuthorizationRecord }) {
  return (
    <li className="space-y-1 text-sm">
      <p className="font-medium">
        {r.roadmap_item_title ?? r.roadmap_item_id}: phase{" "}
        <Link href={`/phases/${r.phase_id}`} className="text-brand">{r.phase_title ?? r.phase_id}</Link>
        {r.phase_status && ` (${PHASE_LABEL[r.phase_status]})`}
      </p>
      <p>
        Authorized by {r.authorized_by.name ?? "Unknown consultant"} · {when(r.authorized_at)} · from acceptance record{" "}
        {r.acceptance_record_number ?? "?"} · {r.phase_reused ? "existing planned phase" : "phase created for this authorization"}
      </p>
      <p className="whitespace-pre-wrap text-ink-muted">{r.authorization_basis}
        {r.authorization_reference && ` (${r.authorization_reference})`}</p>
      <p className="break-all font-mono text-xs text-ink-muted">Package hash {r.package_hash}</p>
      {r.needs_review && (
        <div className="rounded-peak border-l-4 border-attention bg-canvas px-3 py-2">
          <p className="font-medium">Needs review. Nothing was changed or cancelled automatically.</p>
          <ul className="list-disc pl-5">{r.review_reasons.map((x) => <li key={x}>{x}</li>)}</ul>
        </div>
      )}
    </li>
  );
}

/**
 * Phase 234: authorizing work from the client's recorded acceptance. Lists the accepted proposal's roadmap items with
 * their phases and blockers, offers the Lead or an Admin a deliberate authorization for each eligible item, and shows
 * every authorization made from this proposal. Earlier authorizations are never rewritten: after a correction, void
 * or revision they are flagged for review.
 */
export function ProposalWorkPanel({ work: w, engagementId }: { work: ProposalWorkState; engagementId: string }) {
  const acc = w.acceptance;
  const basis = acc
    ? `Client acceptance recorded on ${acc.accepted_on} (${acc.acceptance_method_label ?? acc.acceptance_method}) by ` +
      `${acc.accepted_by_name}, ${acc.accepted_by_capacity}.`
    : "";
  const reference = acc ? acc.supporting_reference.slice(0, 255) : "";
  return (
    <section className="space-y-4 rounded-peak border border-line p-4" aria-labelledby="work-heading">
      <div className="flex flex-wrap items-center gap-2">
        <h3 id="work-heading" className="font-semibold">Authorized work</h3>
        <Pill>{w.status.work_authorized ? `${w.status.authorized_phase_count} phase(s) authorized` : "No work authorized"}</Pill>
      </div>
      <p className="text-sm text-ink-muted">{w.separate_act_text}</p>
      {w.blockers.length > 0 && (
        <ul className="list-disc pl-5 text-sm text-ink-muted">{w.blockers.map((b) => <li key={b}>{b}</li>)}</ul>
      )}
      {acc && !w.actor_may_authorize && (
        <p className="text-sm text-ink-muted">Only the engagement&apos;s Lead Consultant or an Administrator authorizes work.</p>
      )}

      {w.items.length > 0 && (
        <ul className="space-y-3">
          {w.items.map((i) => (
            <li key={i.roadmap_item_id} className="space-y-2 rounded-peak bg-canvas p-3">
              <p className="font-medium">{i.title ?? i.roadmap_item_id}</p>
              <p className="text-sm text-ink-muted">
                Roadmap: {i.roadmap_status ?? "not found"} · {i.phase
                  ? <>phase <Link href={`/phases/${i.phase.id}`} className="text-brand">{i.phase.title}</Link> ({PHASE_LABEL[i.phase.status]})</>
                  : "no phase yet"}
              </p>
              {i.blockers.length > 0 && (
                <ul className="list-disc pl-5 text-sm">{i.blockers.map((b) => <li key={b}>{b}</li>)}</ul>
              )}
              {i.can_authorize && acc && (
                <details>
                  <summary className="cursor-pointer text-sm font-medium text-brand">
                    Authorize this work{i.phase ? " (uses the existing planned phase)" : " (creates its planned phase)"}
                  </summary>
                  <div className="mt-3">
                    <WorkAuthorizationForm
                      action={authorizeProposalWork.bind(null, engagementId, w.proposal_id, acc.id, acc.package_hash,
                                                         i.roadmap_item_id, i.phase?.id ?? null)}
                      itemId={i.roadmap_item_id} basis={basis} reference={reference} />
                  </div>
                </details>
              )}
            </li>
          ))}
        </ul>
      )}

      {w.history.length > 0 && (
        <details className="rounded-peak border border-line p-3" open={w.history.some((r) => r.needs_review)}>
          <summary className="cursor-pointer font-medium">Work authorization history ({w.history.length})</summary>
          <ol className="mt-3 space-y-4">{w.history.map((r) => <HistoryEntry key={r.id} r={r} />)}</ol>
        </details>
      )}
    </section>
  );
}
