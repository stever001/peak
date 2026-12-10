"use client";

import Link from "next/link";
import { useActionState, useState } from "react";

import type { FormState } from "@/app/actions";
import { recordRecommendation } from "@/app/discovery-actions";
import { proposeRoadmapItem } from "@/app/phase-setup-actions";
import { FormMessage } from "@/components/form-message";
import { RoadmapItemForm } from "@/components/phase-setup-forms";
import type {
  InternalRecommendation, LinkedRoadmapItem, RecommendationRevision, RecommendationSupport,
} from "@/lib/api";
import { consultantAuthored } from "@/lib/labels";
import { ROADMAP_STATUS_LABELS } from "@/lib/phase-setup";

const secondary =
  "inline-flex min-h-touch items-center justify-center rounded-peak border border-line bg-surface px-6 font-medium hover:border-brand disabled:opacity-60";

/**
 * Phase 228: the consultant's own recommendation for one eligible finding. The fixed bounded wording is
 * the default; a consultant may write the actual improvement they recommend in its place, revise it, or
 * withdraw it. Nothing is suggested or prefilled for them, and saving approves nothing.
 */
export function ConsultantRecommendation({ engagementId, rec, support, history, roadmap = {} }: {
  engagementId: string;
  rec: InternalRecommendation;
  support: RecommendationSupport;
  history: RecommendationRevision[];
  /** Phase 229: roadmap items proposed from each recommendation revision, keyed by revision id. */
  roadmap?: Record<string, LinkedRoadmapItem[]>;
}) {
  const authored = consultantAuthored(rec);
  const current = history[0];
  const [open, setOpen] = useState(false);
  const action = recordRecommendation.bind(null, engagementId, support.subject_kind, support.subject_id);
  const [state, formAction, pending] = useActionState<FormState, FormData>(action, {});
  return (
    <div className="mt-3 space-y-3 border-t border-line pt-3">
      <p className="text-sm text-ink-muted">
        {authored
          ? `In ${current?.author ?? "a consultant"}’s own words${current?.created_at ? `, ${new Date(current.created_at).toLocaleDateString()}` : ""}. Written for this finding exactly as it reads now; if the finding or its review changes, it stops being used until someone writes it again.`
          : "Fixed bounded wording. A consultant may write the actionable improvement they recommend for this finding in its place."}
      </p>
      {!open ? (
        <button type="button" className={secondary} onClick={() => setOpen(true)}>
          {authored ? "Revise or withdraw" : "Write the recommendation"}
        </button>
      ) : (
        <form action={formAction} className="space-y-3">
          <input type="hidden" name="support_hash" value={support.support_hash} />
          <input type="hidden" name="current_revision_id" value={support.current_revision_id ?? ""} />
          <label className="block">
            <span className="peak-label">Recommendation for: “{support.statement}”</span>
            <textarea name="recommendation_text" required maxLength={4000} defaultValue={authored ? rec.text : ""}
                      className="peak-input min-h-24 py-3"
                      placeholder="The process improvement you recommend, in your own words." />
          </label>
          <p className="text-sm text-ink-muted">
            Advisory improvement only, not an audit or compliance conclusion. It appears in the draft Final Report
            and still needs the Lead and Final Approver approvals before any client release.
          </p>
          <div className="flex flex-col gap-3 sm:flex-row">
            <button type="submit" name="action" value="author" disabled={pending} className="peak-button">
              Save recommendation
            </button>
            {authored && (
              <button type="submit" name="action" value="withdraw" formNoValidate disabled={pending} className={secondary}>
                Withdraw (use the fixed wording)
              </button>
            )}
            <button type="button" className={secondary} onClick={() => setOpen(false)}>Cancel</button>
          </div>
          <FormMessage state={state} />
        </form>
      )}
      {authored && rec.authored_revision_id && (
        <RoadmapFromRecommendation engagementId={engagementId} revisionId={rec.authored_revision_id}
                                   history={history} roadmap={roadmap} />
      )}
      {history.length > 0 && (
        <details className="text-sm text-ink-muted">
          <summary className="cursor-pointer">History ({history.length})</summary>
          <ul className="mt-2 space-y-1">
            {history.map((h) => (
              <li key={h.revision_id}>
                Revision {h.revision_number}: {h.action === "withdraw" ? "withdrawn" : "written"} by {h.author ?? "an unnamed consultant"}
                {h.created_at ? `, ${new Date(h.created_at).toLocaleString()}` : ""}
                {h.supporting_statement !== support.statement ? " — for an earlier wording of the finding" : ""}
              </li>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}

/**
 * Phase 229: the consulting work proposed from this recommendation, and the deliberate action to propose
 * more. The recommendation says what should improve; the roadmap item says what consulting work would do
 * it, so its framing starts empty and is the consultant's own. A proposal is only proposed work: nothing
 * is accepted, authorized or created by it.
 */
function RoadmapFromRecommendation({ engagementId, revisionId, history, roadmap }: {
  engagementId: string;
  revisionId: string;
  history: RecommendationRevision[];
  roadmap: Record<string, LinkedRoadmapItem[]>;
}) {
  const [open, setOpen] = useState(false);
  const linked = history.flatMap((h) => (roadmap[h.revision_id] ?? [])
    .map((item) => ({ item, current: h.revision_id === revisionId, number: h.revision_number })));
  return (
    <div className="space-y-3 rounded-peak bg-canvas p-3">
      <p className="text-sm font-medium">Roadmap work</p>
      {linked.length === 0 ? (
        <p className="text-sm text-ink-muted">No roadmap work has been proposed from this recommendation yet.</p>
      ) : (
        <ul className="space-y-2 text-sm">
          {linked.map(({ item, current, number }) => (
            <li key={item.id}>
              <Link href={`/engagements/${engagementId}/roadmap#item-${item.id}`}
                    className="inline-flex min-h-touch items-center font-medium text-brand">
                {item.title}
              </Link>
              <span className="text-ink-muted">
                {" · "}{ROADMAP_STATUS_LABELS[item.status]}
                {current ? "" : ` · proposed from revision ${number}, no longer in use`}
              </span>
            </li>
          ))}
        </ul>
      )}
      {!open ? (
        <button type="button" className={secondary} onClick={() => setOpen(true)}>Propose roadmap item</button>
      ) : (
        <div className="space-y-3">
          <p className="text-sm text-ink-muted">
            Describe the consulting work that would carry out this recommendation. It is added to the roadmap as
            proposed work, linked to this exact recommendation. It is not accepted, no phase is created and no work
            is authorized.
          </p>
          <RoadmapItemForm action={proposeRoadmapItem.bind(null, engagementId, revisionId)}
                           submitLabel="Add to roadmap as proposed work" />
          <button type="button" className={secondary} onClick={() => setOpen(false)}>Close</button>
        </div>
      )}
    </div>
  );
}
