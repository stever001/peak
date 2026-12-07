"use client";

import { useActionState, useState } from "react";

import type { FormState } from "@/app/actions";
import { recordRecommendation } from "@/app/discovery-actions";
import { FormMessage } from "@/components/form-message";
import type { InternalRecommendation, RecommendationRevision, RecommendationSupport } from "@/lib/api";
import { consultantAuthored } from "@/lib/labels";

const secondary =
  "inline-flex min-h-touch items-center justify-center rounded-peak border border-line bg-surface px-6 font-medium hover:border-brand disabled:opacity-60";

/**
 * Phase 228: the consultant's own recommendation for one eligible finding. The fixed bounded wording is
 * the default; a consultant may write the actual improvement they recommend in its place, revise it, or
 * withdraw it. Nothing is suggested or prefilled for them, and saving approves nothing.
 */
export function ConsultantRecommendation({ engagementId, rec, support, history }: {
  engagementId: string;
  rec: InternalRecommendation;
  support: RecommendationSupport;
  history: RecommendationRevision[];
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
