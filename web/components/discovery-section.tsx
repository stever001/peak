import Link from "next/link";

import { createObservation, saveNorthStar } from "@/app/discovery-actions";
import { LinkedEvidenceList } from "@/components/linked-evidence";
import { NorthStarForm } from "@/components/north-star-form";
import { ObservedDuring } from "@/components/observed-during";
import { ObservationForm } from "@/components/observation-form";
import type { Discovery, EngagementEvidence, Observation } from "@/lib/api";
import { BASIS_LABELS, formatDate, LEVEL_LABELS } from "@/lib/labels";

function Pill({ children, tone = "bg-line" }: { children: React.ReactNode; tone?: string }) {
  return <span className={`inline-flex rounded-full px-3 py-1 text-xs font-semibold text-ink ${tone}`}>{children}</span>;
}

/** Phase 221: the engagement's captures and links, and the API origin that serves them. */
type Evidence = { ev: EngagementEvidence; apiUrl: string } | null;

/** One observation. ``hereTask`` is the task page it is shown on, which needs no "Observed during". */
export function ObservationCard({ o, evidence, hereTask }: { o: Observation; evidence: Evidence; hereTask?: string }) {
  return (
    <li className="rounded-peak border border-line bg-surface p-4">
      <div className="mb-2 flex flex-wrap items-center gap-2">
        {o.origin && <Pill tone="bg-canvas border border-line">Work observation</Pill>}
        {o.origin?.written_after_work && <Pill tone="bg-canvas border border-line">Written after the work</Pill>}
        {o.low_hanging_fruit && <Pill tone="bg-highlight">Low-hanging fruit</Pill>}
        {o.estimated_value && <Pill>Value: {LEVEL_LABELS[o.estimated_value]}</Pill>}
        {o.estimated_effort && <Pill>Effort: {LEVEL_LABELS[o.estimated_effort]}</Pill>}
        {o.category && <span className="text-sm text-ink-muted">{o.category}</span>}
      </div>
      <p className="whitespace-pre-line">{o.observation_text}</p>
      {o.origin && o.origin.task_id !== hereTask && (
        <div className="mt-2 text-sm text-ink-muted"><ObservedDuring origin={o.origin} /></div>
      )}
      <p className="mt-2 text-sm text-ink-muted">
        {[`Basis: ${o.basis ? BASIS_LABELS[o.basis] : "not recorded"}`,
          o.question ? `Prompted by: "${o.question.prompt ?? "a question no longer active"}"` : null,
        ].filter(Boolean).join(" · ")}
      </p>
      {evidence && <LinkedEvidenceList items={evidence.ev.links[o.id] ?? []} apiUrl={evidence.apiUrl} />}
      <div className="mt-3 flex flex-wrap items-center justify-between gap-2 text-sm text-ink-muted">
        <span>
          {[o.recorded_by, formatDate(o.created_at),
            o.session ? `from interview with ${o.session.interviewee_name}` : null].filter(Boolean).join(" · ")}
        </span>
        <Link href={`/observations/${o.id}/edit`} className="inline-flex min-h-touch items-center font-medium text-brand">
          Edit
        </Link>
      </div>
    </li>
  );
}

/** Shown in place of a Discovery part for an engagement not created in the consultant workspace. */
export function DiscoveryUnavailable() {
  return (
    <p className="peak-card text-ink-muted">
      Discovery is available for engagements created in the consultant workspace.
    </p>
  );
}

/** One interview as a large tap target: unfinished ones say so and resume where they stopped. */
function InterviewLink({ s }: { s: Discovery["sessions"][number] }) {
  const done = s.status === "completed";
  return (
    <Link href={`/interviews/${s.id}`}
          className="flex min-h-20 flex-col gap-1 rounded-peak border border-line bg-surface px-5 py-4 hover:border-brand">
      <span className="flex items-start justify-between gap-3">
        <span className="font-semibold text-brand">{s.interviewee_name}</span>
        <Pill tone={done ? "bg-line" : "bg-highlight"}>{done ? "Completed" : "Unfinished"}</Pill>
      </span>
      <span className="text-sm text-ink-muted">
        {[s.interviewee_title, `${s.answered_count} answered`, s.conducted_by,
          formatDate(s.started_at)].filter(Boolean).join(" · ")}
      </span>
      <span className="text-sm font-medium text-brand">{done ? "Review answers →" : "Resume →"}</span>
    </Link>
  );
}

/** Phase 235: the engagement's interviews, unfinished first. Any number may be unfinished at once. */
export function InterviewsPanel({ engagementId, d }: { engagementId: string; d: Discovery }) {
  const unfinished = d.sessions.filter((s) => s.status === "in_progress");
  const completed = d.sessions.filter((s) => s.status === "completed");
  const list = (items: Discovery["sessions"]) => (
    <ul className="grid gap-3 lg:grid-cols-2">{items.map((s) => <li key={s.id}><InterviewLink s={s} /></li>)}</ul>
  );
  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:justify-end">
        <Link href={`/questions/new?engagement=${encodeURIComponent(engagementId)}&return_to=${encodeURIComponent(`/engagements/${engagementId}/interviews`)}`}
              className="inline-flex min-h-touch items-center justify-center rounded-peak border border-line bg-surface px-4 font-medium">
          Add supplemental question
        </Link>
        <Link href={`/engagements/${engagementId}/interviews/new`} className="peak-button">Start interview</Link>
      </div>
      {d.sessions.length === 0 ? <p className="peak-card text-ink-muted">No interviews yet.</p> : (
        <>
          <section className="space-y-3">
            <h2 className="text-lg font-semibold">Unfinished ({unfinished.length})</h2>
            {unfinished.length ? list(unfinished) : <p className="text-ink-muted">None. Every interview is completed.</p>}
          </section>
          {completed.length > 0 && (
            <section className="space-y-3">
              <h2 className="text-lg font-semibold">Completed ({completed.length})</h2>
              {list(completed)}
            </section>
          )}
        </>
      )}
    </div>
  );
}

/** Unfinished interviews only, for the engagement overview; nothing when there are none. */
export function UnfinishedInterviews({ d }: { d: Discovery }) {
  const unfinished = d.sessions.filter((s) => s.status === "in_progress");
  if (!unfinished.length) return null;
  return (
    <ul className="grid gap-3 lg:grid-cols-2">{unfinished.map((s) => <li key={s.id}><InterviewLink s={s} /></li>)}</ul>
  );
}

/** Phase 235: low-hanging fruit, then all observations with the form to record one. */
export function ObservationsPanel({ engagementId, d, evidence = null }: {
  engagementId: string;
  d: Discovery;
  /** Phase 221: null when linking is unavailable; observations then show and save as before. */
  evidence?: Evidence;
}) {
  const lhf = d.observations.filter((o) => o.low_hanging_fruit);
  return (
    <div className="space-y-6">
      <div id="record-observation" className="peak-card scroll-mt-40">
        <h2 className="mb-4 text-lg font-semibold">Record observation</h2>
        <ObservationForm action={createObservation.bind(null, engagementId)} sessions={d.sessions}
                         questions={d.questions} submitLabel="Record observation"
                         evidence={evidence ? { available: evidence.ev.available, linkedIds: [], apiUrl: evidence.apiUrl } : undefined} />
      </div>

      <div className="peak-card">
        <h2 className="mb-4 text-lg font-semibold">Low-hanging fruit ({lhf.length})</h2>
        {lhf.length === 0 ? (
          <p className="text-ink-muted">Flag an observation as low-hanging fruit to list it here.</p>
        ) : <ul className="grid gap-3 lg:grid-cols-2">{lhf.map((o) => <ObservationCard key={o.id} o={o} evidence={evidence} />)}</ul>}
      </div>

      <div className="peak-card">
        <h2 className="mb-4 text-lg font-semibold">All observations ({d.observations.length})</h2>
        {d.observations.length === 0 ? <p className="text-ink-muted">No observations yet.</p> : (
          <ul className="grid gap-3 lg:grid-cols-2">{d.observations.map((o) => <ObservationCard key={o.id} o={o} evidence={evidence} />)}</ul>
        )}
      </div>
    </div>
  );
}

/** The engagement's North Star, shown and edited on the overview. */
export function NorthStarCard({ engagementId, d }: { engagementId: string; d: Discovery }) {
  return (
    <div id="north-star" className="peak-card scroll-mt-40">
      <h2 className="text-lg font-semibold">North Star</h2>
      {d.north_star ? (
        <>
          <p className="mt-2 text-lg">{d.north_star}</p>
          {d.north_star_context && <p className="mt-1 whitespace-pre-line text-ink-muted">{d.north_star_context}</p>}
        </>
      ) : <p className="mt-2 text-ink-muted">Not set yet. What outcome is this discovery effort aiming at?</p>}
      <details className="mt-3">
        <summary className="inline-flex min-h-touch cursor-pointer items-center font-medium text-brand">
          {d.north_star ? "Edit North Star" : "Set North Star"}
        </summary>
        <NorthStarForm action={saveNorthStar.bind(null, engagementId)}
                       northStar={d.north_star} context={d.north_star_context} />
      </details>
    </div>
  );
}
