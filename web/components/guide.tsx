import Link from "next/link";

import type { EngagementGuide, GuideStage, GuideStatus, MethodGuide, MethodStage } from "@/lib/api";

/**
 * Phase 237: the Peak Engagement Guide's shared presentation. The on-screen guide, the printable
 * guide and the engagement navigator all render the one approved wording from `GET /method-guide`;
 * the navigator adds only the status the API derived from records. Nothing here decides a status.
 */

const STATUS: Record<GuideStatus | "pending", { label: string; mark: string; tone: string }> = {
  complete: { label: "Complete", mark: "✓", tone: "border-accent bg-accent/30" },
  in_progress: { label: "In progress", mark: "◐", tone: "border-brand bg-surface" },
  not_started: { label: "Not started", mark: "○", tone: "border-line bg-canvas" },
  blocked: { label: "Blocked", mark: "✕", tone: "border-attention bg-highlight" },
  pending: { label: "Pending approval", mark: "⧗", tone: "border-brand bg-highlight/60" },
  unavailable: { label: "Not available", mark: "?", tone: "border-line bg-canvas" },
};

/** A status as a symbol and words, never colour alone. Waiting on someone's approval reads as such. */
export function GuideStatusBadge({ status, waiting = false }: { status: GuideStatus; waiting?: boolean }) {
  const s = STATUS[waiting && status === "in_progress" ? "pending" : status];
  return (
    <span className={`inline-flex shrink-0 items-center gap-1.5 rounded-full border-2 px-3 py-0.5 text-sm font-semibold text-ink ${s.tone}`}>
      <span aria-hidden="true">{s.mark}</span>{s.label}
    </span>
  );
}

function List({ items }: { items: string[] }) {
  return <ul className="list-disc space-y-1 pl-5">{items.map((i) => <li key={i}>{i}</li>)}</ul>;
}

/** One stage's approved description: purpose, activities, inputs, outputs, completion, next steps. */
export function MethodStageBody({ stage }: { stage: MethodStage }) {
  return (
    <div className="guide-stage space-y-3">
      <p>{stage.purpose}</p>
      <div className="grid gap-4 sm:grid-cols-2">
        <section><h4 className="font-semibold">What you do</h4><List items={stage.activities} /></section>
        <section>
          <h4 className="font-semibold">What you need</h4><List items={stage.inputs} />
          <h4 className="mt-3 font-semibold">What it produces</h4><List items={stage.outputs} />
        </section>
      </div>
      <p><strong>When it is complete:</strong> {stage.completion}</p>
      <p><strong>Next:</strong> {stage.next_steps}</p>
    </div>
  );
}

/**
 * The educational guide, readable without any engagement. `print` lays every section out in full;
 * on screen each stage is an expandable section, so the guide can be scanned or studied.
 */
export function MethodGuideContent({ guide, print = false, showTraining = true }: {
  guide: MethodGuide; print?: boolean; showTraining?: boolean;
}) {
  const H2 = "mt-8 mb-3 text-xl font-semibold text-brand print:break-after-avoid";
  const stages = (group: MethodStage["group"]) => guide.stages.filter((s) => s.group === group);
  const stageBlock = (s: MethodStage, n: number) => print ? (
    <section key={s.key} className="guide-print-stage mb-6 break-inside-avoid-page">
      <h3 className="mb-2 text-lg font-semibold">{n}. {s.name}</h3>
      <MethodStageBody stage={s} />
    </section>
  ) : (
    <details key={s.key} id={`stage-${s.key}`} className="peak-card scroll-mt-40">
      <summary className="flex min-h-touch cursor-pointer items-center text-lg font-semibold text-brand">
        {n}. {s.name}
      </summary>
      <div className="mt-3"><MethodStageBody stage={s} /></div>
    </details>
  );
  const assessment = stages("assessment");
  return (
    <div className="space-y-3 leading-relaxed">
      <section aria-labelledby="g-intro">
        <h2 id="g-intro" className={H2}>Introduction</h2>
        {guide.introduction.map((p) => <p key={p} className="mb-2">{p}</p>)}
      </section>
      <section aria-labelledby="g-life">
        <h2 id="g-life" className={H2}>The engagement lifecycle</h2>
        <ol className="list-decimal space-y-1 pl-5">{guide.lifecycle.map((l) => <li key={l}>{l}</li>)}</ol>
      </section>
      <section aria-labelledby="g-stages" className="space-y-3">
        <h2 id="g-stages" className={H2}>Stages to the Final Report</h2>
        {assessment.map((s, i) => stageBlock(s, i + 1))}
        <h2 className={H2}>Follow-on work</h2>
        {stages("follow_on").map((s, i) => stageBlock(s, assessment.length + i + 1))}
      </section>
      <section aria-labelledby="g-approval" className={print ? "break-inside-avoid-page" : ""}>
        <h2 id="g-approval" className={H2}>Review and approval</h2>
        {guide.review_and_approval.map((p) => <p key={p} className="mb-2">{p}</p>)}
      </section>
      <section aria-labelledby="g-ready" className={print ? "break-inside-avoid-page" : ""}>
        <h2 id="g-ready" className={H2}>Final Report readiness</h2>
        <p className="mb-2">Six separate questions decide where a report stands. Progress on one never answers another.</p>
        <dl className="space-y-2">
          {guide.report_readiness.map((r, i) => (
            <div key={r.name}><dt className="font-semibold">{i + 1}. {r.name}</dt><dd>{r.text}</dd></div>
          ))}
        </dl>
      </section>
      <section aria-labelledby="g-check" className={print ? "break-inside-avoid-page" : ""}>
        <h2 id="g-check" className={H2}>Consultant checklist</h2>
        <ul className="space-y-1">
          {guide.checklist.map((c) => <li key={c} className="flex gap-2"><span aria-hidden="true">☐</span>{c}</li>)}
        </ul>
      </section>
      {showTraining && <TrainingContent guide={guide} print={print} />}
    </div>
  );
}

/** How to practise with a training (Internal Test) engagement. */
export function TrainingContent({ guide, print = false }: { guide: MethodGuide; print?: boolean }) {
  const t = guide.training;
  const H3 = "mt-4 mb-1 font-semibold";
  return (
    <section aria-labelledby="g-training" className={print ? "break-before-page" : ""}>
      <h2 id="g-training" className="mt-8 mb-3 text-xl font-semibold text-brand">Practising with a training engagement</h2>
      <p>{t.purpose}</p>
      <h3 className={H3}>Set up a fictional client</h3><ol className="list-decimal space-y-1 pl-5">{t.setup.map((s) => <li key={s}>{s}</li>)}</ol>
      <h3 className={H3}>Complete a mock intake</h3><ol className="list-decimal space-y-1 pl-5">{t.intake.map((s) => <li key={s}>{s}</li>)}</ol>
      <h3 className={H3}>Resume unfinished work</h3><List items={t.resuming} />
      <h3 className={H3}>Move toward the Final Report</h3><ol className="list-decimal space-y-1 pl-5">{t.toward_reports.map((s) => <li key={s}>{s}</li>)}</ol>
      <h3 className={H3}>Rules for training</h3><List items={t.rules} />
    </section>
  );
}

function ActionLink({ stage }: { stage: GuideStage }) {
  const n = stage.next;
  if (!n) return null;
  const label = n.optional ? `${n.label} (optional)` : n.label;
  if (!n.href) return <p className="font-medium">{label}</p>;
  return (
    <Link href={n.href} className={n.waiting ? "inline-flex min-h-touch items-center font-medium text-brand underline" : "peak-button"}>
      {n.waiting ? `${label}: view` : label}
    </Link>
  );
}

/** One stage's live state: what is done, what is missing or blocked, and the next step. */
export function GuideStageCard({ stage, method, print = false }: {
  stage: GuideStage; method?: MethodStage; print?: boolean;
}) {
  return (
    <section aria-labelledby={`st-${stage.key}`} className={`peak-card ${print ? "mb-4 break-inside-avoid-page" : ""}`}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 id={`st-${stage.key}`} className="text-lg font-semibold">{stage.name}</h3>
        <GuideStatusBadge status={stage.status} waiting={stage.waiting_on_approval} />
      </div>
      {stage.requirements.length > 0 && (
        <div className="mt-2 text-sm text-ink-muted"><List items={stage.requirements} /></div>
      )}
      {stage.done.length > 0 && (
        <div className="mt-3"><h4 className="text-sm font-semibold">Done</h4><List items={stage.done} /></div>
      )}
      {stage.missing.length > 0 && (
        <div className="mt-3">
          <h4 className="text-sm font-semibold">{stage.status === "blocked" ? "Blocked" : "Outstanding"}</h4>
          <List items={stage.missing} />
        </div>
      )}
      {stage.readiness && <ReportReadiness r={stage.readiness} />}
      {!print && stage.next && <div className="mt-4"><ActionLink stage={stage} /></div>}
      {print && stage.next && <p className="mt-3"><strong>Next step:</strong> {stage.next.label}{stage.next.optional ? " (optional)" : ""}</p>}
      {!print && (
        <div className="mt-3 flex flex-wrap gap-x-6 gap-y-1 text-sm">
          <Link href={stage.link} className="inline-flex min-h-touch items-center font-medium text-brand underline">
            Open {stage.name}
          </Link>
          {method && (
            <details>
              <summary className="inline-flex min-h-touch cursor-pointer items-center font-medium text-brand">About this stage</summary>
              <div className="mt-2 text-base"><MethodStageBody stage={method} /></div>
            </details>
          )}
        </div>
      )}
    </section>
  );
}

function YesNo({ ok, yes, no }: { ok: boolean; yes: string; no: string }) {
  return <span><span aria-hidden="true">{ok ? "✓ " : "✕ "}</span>{ok ? yes : no}</span>;
}

const APPROVAL_SYMBOL: Record<string, string> = { recorded: "✓ ", pending: "⧗ ", rejected: "✕ ", blocked: "✕ " };

function ApprovalSummary({ status, summary }: { status?: string; summary: string }) {
  return <span><span aria-hidden="true">{APPROVAL_SYMBOL[status ?? ""] ?? ""}</span>{summary}</span>;
}

/** The six readiness questions, each answered only from the existing records and package chain. */
export function ReportReadiness({ r }: { r: NonNullable<GuideStage["readiness"]> }) {
  const a = r.authorization;
  return (
    <div className="mt-4 rounded-peak border border-line p-4">
      <h4 className="mb-2 font-semibold">Report readiness</h4>
      <ol className="list-decimal space-y-2 pl-5">
        <li><strong>Work completion:</strong>{" "}
          {r.work.summary ?? (r.work.open_items.length ? r.work.open_items.join(" ") : "No open work in interviews, reviews or recommendations.")}
          <span className="block text-sm text-ink-muted">{r.work.note}</span></li>
        <li><strong>Assessment readiness:</strong> {r.assessment.summary}</li>
        <li><strong>Report preparation:</strong>{" "}
          <YesNo ok={r.generation.eligible} yes="A release package can be prepared now." no={r.generation.reason ?? "Not available."} /></li>
        <li><strong>Approval:</strong>{" "}
          {r.approval.summary ? <ApprovalSummary status={r.approval.status} summary={r.approval.summary} />
            : r.approval.package_number === null ? "No package to approve yet."
            : <YesNo ok={r.approval.ready} yes={`Package ${r.approval.package_number} can be reviewed.`}
                     no={`Package ${r.approval.package_number} cannot be approved now.`} />}
          {r.approval.package_number !== null && !r.approval.draft_matches_package && (
            <span className="block text-sm">The live draft has changed since this package was prepared.</span>)}</li>
        <li><strong>Authorization to release:</strong>{" "}
          <YesNo ok={a.granted} yes="Both approvals are recorded."
                 no={`Not granted. Lead approval: ${a.lead_approved ? "recorded" : "not recorded"}; Final Approver: ${a.final_approver?.name ?? "not designated"}; final approval: ${a.final_approved ? "recorded" : "not recorded"}.`} /></li>
        <li><strong>Release:</strong>{" "}
          <YesNo ok={r.release.released} yes={`Package ${r.release.package_number} is released.`} no="Not released." />
          {r.release.released && !r.release.current_matches_release && (
            <span className="block text-sm">The current draft differs from the released package.</span>)}</li>
      </ol>
    </div>
  );
}

/** Overall progress, with the reminder that counting stages authorizes nothing. */
export function GuideProgress({ g }: { g: EngagementGuide }) {
  const p = g.progress;
  return (
    <div>
      <p className="font-semibold">
        Path to the Final Report: {p.assessment.complete} of {p.assessment.total} stages complete
        <span className="font-normal"> · Follow-on work: {p.follow_on.complete} of {p.follow_on.total}</span>
      </p>
      <progress className="mt-2 h-3 w-full accent-brand" max={p.assessment.total} value={p.assessment.complete}
                aria-label={`${p.assessment.complete} of ${p.assessment.total} stages to the Final Report complete`} />
      <p className="mt-1 text-sm text-ink-muted">{p.note}</p>
    </div>
  );
}
