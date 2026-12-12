import type { ReactNode } from "react";

import { Pill } from "@/components/work-plan-parts";
import type { ProposalContent, ProposalFees } from "@/lib/api";
import { ROADMAP_ORIGIN_LABELS } from "@/lib/phase-setup";

/** Phase 230: the state label every proposal view carries. Never client-facing. */
export function DeliveryLabel({ label }: { label: string }) {
  return (
    <p role="note" className="mb-6 rounded-peak border-l-4 border-attention bg-canvas px-4 py-3 font-semibold">
      {label}
    </p>
  );
}

/** "12500.00" → "$12,500.00". Groups the digits of the exact decimal text; never converts it to a number. */
function usd(amount: string) {
  const [whole, cents = "00"] = amount.split(".");
  return `$${whole.replace(/\B(?=(\d{3})+(?!\d))/g, ",")}.${cents.padEnd(2, "0")}`;
}

/** Phase 231: the proposed fees, as composed. A fixed fee and an hourly estimate are labelled differently. */
function FeesView({ f }: { f: ProposalFees }) {
  const fixed = f.pricing_method === "fixed_fee";
  return (
    <div className="space-y-3">
      <dl className="space-y-3">
        <div>
          <dt className="text-sm text-ink-muted">Pricing method</dt>
          <dd className="mt-0.5">{fixed ? "Fixed fee" : "Hourly (estimated total)"} · {f.currency}</dd>
        </div>
        {fixed ? (
          <div>
            <dt className="text-sm text-ink-muted">Fixed fee (total)</dt>
            <dd className="mt-0.5 text-lg font-semibold">{usd(f.fixed_fee ?? "0")}</dd>
          </div>
        ) : (
          <>
            <div>
              <dt className="text-sm text-ink-muted">Hourly rate</dt>
              <dd className="mt-0.5">{usd(f.hourly_rate ?? "0")} per hour</dd>
            </div>
            <div>
              <dt className="text-sm text-ink-muted">Estimated hours</dt>
              <dd className="mt-0.5">{f.estimated_hours}</dd>
            </div>
            <div>
              <dt className="flex flex-wrap items-center gap-2 text-sm text-ink-muted">
                Estimated total fees <Pill tone="bg-line">Calculated by Peak</Pill>
              </dt>
              <dd className="mt-0.5 text-lg font-semibold">
                {usd(f.estimated_total_fees ?? "0")}{" "}
                <span className="text-sm font-normal">estimate, not a maximum</span>
              </dd>
              <dd className="text-sm text-ink-muted">{usd(f.hourly_rate ?? "0")} × {f.estimated_hours} hours</dd>
            </div>
          </>
        )}
      </dl>
      <p className="text-sm">{f.fee_statement}</p>
      <List label="Payment schedule" items={f.payment_schedule} />
      {f.payment_terms && <Pairs rows={[["Payment terms", f.payment_terms]]} />}
    </div>
  );
}

function Section({ title, source, children }: { title: string; source: "records" | "consultant"; children: ReactNode }) {
  return (
    <section className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="text-lg font-semibold text-brand">{title}</h3>
        <Pill tone={source === "records" ? "bg-line" : "bg-highlight"}>
          {source === "records" ? "From Peak's records" : "Consultant's framing"}
        </Pill>
      </div>
      {children}
    </section>
  );
}

function Pairs({ rows }: { rows: [string, string | null | undefined][] }) {
  const shown = rows.filter(([, v]) => v);
  if (!shown.length) return <p className="text-sm text-ink-muted">Nothing written yet.</p>;
  return (
    <dl className="space-y-3">
      {shown.map(([label, value]) => (
        <div key={label}>
          <dt className="text-sm text-ink-muted">{label}</dt>
          <dd className="mt-0.5 whitespace-pre-line break-words">{value}</dd>
        </div>
      ))}
    </dl>
  );
}

function List({ label, items }: { label: string; items: string[] }) {
  if (!items.length) return null;
  return (
    <div>
      <p className="text-sm text-ink-muted">{label}</p>
      <ul className="mt-1 list-disc space-y-1 pl-6">
        {items.map((t, i) => <li key={i} className="break-words">{t}</li>)}
      </ul>
    </div>
  );
}

/**
 * The composed proposal, exactly as the API composed it (live preview) or stored it (a fixed version).
 * Renders only; adds, reorders and rewrites nothing.
 */
export function ProposalContentView({ c }: { c: ProposalContent }) {
  const s = c.proposed_scope;
  return (
    <article className="peak-card space-y-8">
      <header>
        <h2 className="break-words text-xl font-semibold text-brand md:text-2xl">{c.title}</h2>
        <p className="mt-1 text-sm text-ink-muted">
          {[c.client.organization_label, c.engagement.engagement_label, c.prepared_by.name && `Prepared by ${c.prepared_by.name}`]
            .filter(Boolean).join(" · ")}
        </p>
      </header>

      <Section title="Engagement" source="records">
        <Pairs rows={[["Recorded engagement objective", c.engagement.objective], ["North Star", c.engagement.north_star]]} />
      </Section>

      <Section title="Business context" source="consultant">
        <Pairs rows={[
          ["Client's relevant business objectives", c.business_context.business_objectives],
          ["Problem or opportunity", c.business_context.problem_or_opportunity],
          ["Why this work is proposed", c.business_context.rationale],
        ]} />
      </Section>

      <Section title="Selected roadmap work" source="records">
        <ol className="space-y-4">
          {c.selected_work.map((w) => (
            <li key={w.roadmap_item_id} className="rounded-peak border border-line p-4">
              <p className="break-words font-semibold">{w.title}</p>
              <p className="mb-3 text-sm text-ink-muted">{ROADMAP_ORIGIN_LABELS[w.origin]}</p>
              <Pairs rows={[["Operational issue or opportunity", w.problem_framing], ["Why it matters", w.rationale],
                            ["Expected outcome", w.expected_outcome]]} />
              {w.source_recommendation?.recommendation_text && (
                <div className="mt-3 rounded-peak bg-canvas px-4 py-3 text-sm">
                  <p className="text-ink-muted">From a consultant recommendation (revision {w.source_recommendation.revision_number})</p>
                  <p className="mt-1 whitespace-pre-line break-words">{w.source_recommendation.recommendation_text}</p>
                </div>
              )}
            </li>
          ))}
        </ol>
      </Section>

      <Section title="Proposed scope" source="consultant">
        <Pairs rows={[["Scope of services", s.scope_of_services], ["Expected outcomes (not guaranteed results)", s.expected_outcomes]]} />
        <List label="Deliverables" items={s.deliverables} />
        <List label="Exclusions and limitations" items={s.exclusions} />
        <List label="Assumptions" items={s.assumptions} />
        <List label="Client dependencies" items={s.client_dependencies} />
      </Section>

      <Section title="Commercial terms" source="consultant">
        {c.commercial_terms ? <FeesView f={c.commercial_terms} />
          : <p className="text-sm text-ink-muted">No fees or payment terms are stated in this proposal.</p>}
      </Section>

      <section className="space-y-2 border-t border-line pt-4 text-sm text-ink-muted">
        {c.statements.map((t) => <p key={t}>{t}</p>)}
      </section>
    </article>
  );
}
