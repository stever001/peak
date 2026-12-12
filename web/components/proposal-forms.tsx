"use client";

import { useActionState, useState } from "react";

import type { FormState } from "@/app/actions";
import { Field } from "@/components/field";
import { FormMessage } from "@/components/form-message";
import type { ProposalCommercialTerms, ProposalDraftContent } from "@/lib/api";

type FormAction = (prev: FormState, formData: FormData) => Promise<FormState>;

/** A roadmap item the consultant may tick. A selected item that is no longer suitable stays ticked, flagged. */
export type SelectableItem = {
  id: string;
  title: string;
  detail: string;
  checked: boolean;
  /** Why a selected item is no longer suitable; once unticked and saved it cannot be added back. */
  warning?: string;
};

function TextArea({ id, name, label, hint, value, rows = 3 }: {
  id: string; name: string; label: string; hint?: string; value?: string | null; rows?: number;
}) {
  return (
    <Field label={label} htmlFor={id} hint={hint}>
      <textarea id={id} name={name} rows={rows} maxLength={4000} defaultValue={value ?? ""}
                className="peak-input min-h-24 py-3" />
    </Field>
  );
}

function ListArea({ id, name, label, hint, value }: {
  id: string; name: string; label: string; hint: string; value?: string[];
}) {
  return (
    <Field label={label} htmlFor={id} hint={`${hint} One per line.`}>
      <textarea id={id} name={name} rows={3} defaultValue={(value ?? []).join("\n")}
                className="peak-input min-h-24 py-3" />
    </Field>
  );
}

function AmountInput({ id, name, label, hint, value }: {
  id: string; name: string; label: string; hint: string; value?: string;
}) {
  return (
    <Field label={label} htmlFor={id} hint={hint}>
      <input id={id} name={name} inputMode="decimal" autoComplete="off" maxLength={13} required
             pattern="[0-9]+(\.[0-9]{1,2})?" defaultValue={value ?? ""} className="peak-input" />
    </Field>
  );
}

/**
 * Phase 231: the fees and payment terms the consultant proposes. Nothing is filled in for them: no pricing method,
 * amount or term is defaulted. Amounts are sent as typed; the API checks them and calculates the hourly estimate.
 */
function CommercialTermsFields({ terms, id }: { terms?: ProposalCommercialTerms; id: (name: string) => string }) {
  const [method, setMethod] = useState<string>(terms?.pricing_method ?? "none");
  const options: [string, string, string][] = [
    ["none", "No fees stated yet", "The proposal describes the work only."],
    ["fixed_fee", "Fixed fee", "One total fee for the scope of services."],
    ["hourly", "Hourly", "An hourly rate and estimated hours. The total is an estimate, not a maximum."],
  ];
  return (
    <fieldset className="space-y-4">
      <legend className="text-lg font-semibold text-brand">Commercial terms (your proposal, in US dollars)</legend>
      <div role="radiogroup" aria-label="Pricing method" className="space-y-2">
        {options.map(([value, label, detail]) => (
          <label key={value} className="flex min-h-touch cursor-pointer items-start gap-3 rounded-peak border border-line px-4 py-3">
            <input type="radio" name="pricing_method" value={value} checked={method === value}
                   onChange={() => setMethod(value)} className="mt-1 size-5 shrink-0" />
            <span className="min-w-0 break-words">
              <span className="font-medium">{label}</span>
              <span className="mt-0.5 block text-sm text-ink-muted">{detail}</span>
            </span>
          </label>
        ))}
      </div>
      {method === "fixed_fee" && (
        <AmountInput id={id("fixed-fee")} name="fixed_fee" label="Fixed fee (USD)" value={terms?.fixed_fee}
                     hint="The total fee for the scope, such as 12500 or 12500.00. No $ sign or commas." />
      )}
      {method === "hourly" && (
        <>
          <AmountInput id={id("hourly-rate")} name="hourly_rate" label="Hourly rate (USD)" value={terms?.hourly_rate}
                       hint="Such as 225 or 225.50. No $ sign or commas." />
          <AmountInput id={id("estimated-hours")} name="estimated_hours" label="Estimated hours"
                       value={terms?.estimated_hours}
                       hint="Your estimate, up to two decimal places. The preview shows the estimated total once saved; it is not a maximum." />
        </>
      )}
      {method !== "none" && (
        <>
          <ListArea id={id("payment-schedule")} name="payment_schedule" value={terms?.payment_schedule}
                    label="Payment schedule (optional)" hint="When payments would fall due, in your words." />
          <TextArea id={id("payment-terms")} name="payment_terms" value={terms?.payment_terms}
                    label="Payment terms (optional)"
                    hint="Your payment terms. No guaranteed results and no fee ceiling for hourly work." />
        </>
      )}
      <p className="text-sm text-ink-muted">
        No discount, tax, invoice or payment is calculated or recorded here.
      </p>
    </fieldset>
  );
}

/**
 * Phase 230: create or revise a draft proposal. Every framing field is the consultant's own and starts empty
 * (or as last saved); Peak fills in nothing. Saving keeps a working draft and never creates a version.
 */
export function ProposalDraftForm({ action, draft, items, submitLabel }: {
  action: FormAction;
  draft?: ProposalDraftContent;
  items: SelectableItem[];
  submitLabel: string;
}) {
  const [state, formAction, pending] = useActionState<FormState, FormData>(action, {});
  const id = (name: string) => `proposal-${name}`;
  return (
    <form action={formAction} className="space-y-6">
      <fieldset className="space-y-2">
        <legend className="peak-label">Roadmap work this proposal covers</legend>
        <p className="text-sm text-ink-muted">
          Proposed or accepted items on this engagement&apos;s roadmap. Including an item does not accept it or
          authorize any work.
        </p>
        {items.length === 0 ? (
          <p className="rounded-peak bg-canvas px-4 py-3 text-sm">
            No roadmap work can be proposed now. Add or revise work on the roadmap first.
          </p>
        ) : (
          <ul className="space-y-2">
            {items.map((i) => (
              <li key={i.id}>
                <label className={`flex min-h-touch cursor-pointer items-start gap-3 rounded-peak border px-4 py-3 ${i.warning ? "border-attention" : "border-line"}`}>
                  <input type="checkbox" name="roadmap_item_ids" value={i.id} defaultChecked={i.checked}
                         className="mt-1 size-5 shrink-0" />
                  <span className="min-w-0 break-words">
                    <span className="font-medium">{i.title}</span>
                    <span className="mt-0.5 block text-sm text-ink-muted">{i.detail}</span>
                    {i.warning && <span className="mt-1 block text-sm font-medium">{i.warning}</span>}
                  </span>
                </label>
              </li>
            ))}
          </ul>
        )}
      </fieldset>

      <Field label="Proposal title" htmlFor={id("title")} hint="What the client would call this work.">
        <input id={id("title")} name="title" required maxLength={255} defaultValue={draft?.title ?? ""}
               className="peak-input" />
      </Field>

      <fieldset className="space-y-4">
        <legend className="text-lg font-semibold text-brand">Business context (your framing)</legend>
        <TextArea id={id("objectives")} name="business_objectives" value={draft?.business_objectives}
                  label="Client's relevant business objectives (optional)"
                  hint="Only what the client has told you. The engagement's recorded objective is shown in the preview." />
        <TextArea id={id("problem")} name="problem_or_opportunity" value={draft?.problem_or_opportunity}
                  label="Problem or opportunity being addressed (optional)" />
        <TextArea id={id("rationale")} name="rationale" value={draft?.rationale}
                  label="Why this consulting work is proposed (optional)" />
      </fieldset>

      <fieldset className="space-y-4">
        <legend className="text-lg font-semibold text-brand">Proposed scope (your framing)</legend>
        <TextArea id={id("scope")} name="scope_of_services" value={draft?.scope_of_services} rows={5}
                  label="Scope of services"
                  hint="The consulting work Peak proposes to perform. Needed before a version can be fixed. Advisory work only: not an audit, compliance, certification or assurance engagement." />
        <TextArea id={id("outcomes")} name="expected_outcomes" value={draft?.expected_outcomes}
                  label="Expected outcomes (optional)"
                  hint="What the work aims to achieve. These are expectations, not guaranteed results." />
        <ListArea id={id("deliverables")} name="deliverables" value={draft?.deliverables}
                  label="Proposed deliverables (optional)" hint="What the client would receive." />
        <ListArea id={id("exclusions")} name="exclusions" value={draft?.exclusions}
                  label="Exclusions and limitations (optional)" hint="What this work does not cover." />
        <ListArea id={id("assumptions")} name="assumptions" value={draft?.assumptions}
                  label="Assumptions (optional)" hint="Only assumptions you would state to the client." />
        <ListArea id={id("dependencies")} name="client_dependencies" value={draft?.client_dependencies}
                  label="Client dependencies (optional)" hint="What the client would need to provide." />
      </fieldset>

      <CommercialTermsFields terms={draft?.commercial_terms} id={id} />

      <FormMessage state={state} />
      <button type="submit" disabled={pending} className="peak-button w-full sm:w-auto">
        {pending ? "Saving…" : submitLabel}
      </button>
    </form>
  );
}

/** Deliberately fix the reviewed draft as an immutable internal version. */
export function FixVersionForm({ action, disabled }: { action: FormAction; disabled: boolean }) {
  const [state, formAction, pending] = useActionState<FormState, FormData>(action, {});
  return (
    <form action={formAction} className="space-y-3">
      <label className="flex min-h-touch cursor-pointer items-start gap-3 rounded-peak border border-line px-4 py-3">
        <input type="checkbox" name="confirm" value="yes" disabled={disabled} className="mt-1 size-5 shrink-0" />
        <span className="min-w-0 break-words">
          I reviewed this draft as shown in the preview. Fix it as a version for internal review.
        </span>
      </label>
      <FormMessage state={state} />
      <button type="submit" disabled={pending || disabled} className="peak-button w-full sm:w-auto">
        {pending ? "Fixing…" : "Fix version for internal review"}
      </button>
    </form>
  );
}
