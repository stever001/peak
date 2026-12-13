import { recordProposalAcceptance } from "@/app/proposal-actions";
import { AcceptanceForm } from "@/components/proposal-acceptance-form";
import { Pill } from "@/components/work-plan-parts";
import type { AcceptanceRecord, ProposalAcceptanceState } from "@/lib/api";

const when = (iso: string | null) => (iso ? new Date(iso).toLocaleString("en-US", { timeZone: "UTC" }) + " UTC" : "—");
const ACTION_LABEL: Record<AcceptanceRecord["action"], string> = {
  accept: "Acceptance recorded", correct: "Details corrected", void: "Voided (recorded in error)",
};

function StatusRow({ label, value, detail }: { label: string; value: string; detail?: string }) {
  return (
    <div className="rounded-peak border border-line p-3">
      <dt className="text-sm text-ink-muted">{label}</dt>
      <dd className="mt-0.5 font-medium">{value}</dd>
      {detail && <dd className="mt-0.5 text-sm text-ink-muted">{detail}</dd>}
    </div>
  );
}

function RecordDetails({ r }: { r: AcceptanceRecord }) {
  return (
    <dl className="grid gap-3 text-sm sm:grid-cols-2">
      {r.action !== "void" && (
        <>
          <div><dt className="text-ink-muted">Accepted by</dt><dd>{r.accepted_by_name}, {r.accepted_by_capacity}</dd></div>
          <div><dt className="text-ink-muted">Date and method</dt><dd>{r.accepted_on} · {r.acceptance_method_label}</dd></div>
          <div className="sm:col-span-2"><dt className="text-ink-muted">Supporting reference</dt>
            <dd className="whitespace-pre-wrap">{r.supporting_reference}</dd></div>
        </>
      )}
      {r.reason && <div className="sm:col-span-2"><dt className="text-ink-muted">Reason</dt><dd className="whitespace-pre-wrap">{r.reason}</dd></div>}
      <div><dt className="text-ink-muted">Release</dt>
        <dd>Package {r.package_number} · proposal version {r.version_number}</dd></div>
      <div><dt className="text-ink-muted">Recorded</dt>
        <dd>{r.recorded_by.name ?? "Unknown consultant"} · {when(r.recorded_at)}</dd></div>
      <div className="sm:col-span-2"><dt className="text-ink-muted">Package hash</dt>
        <dd className="break-all font-mono text-xs">{r.package_hash}</dd></div>
    </dl>
  );
}

/**
 * Phase 233: the client's acceptance of a released proposal, as recorded by a consultant. Shows three separate
 * states (released, client acceptance recorded, work authorized), the acceptance in force, its full append-only
 * history, and, for the Lead Consultant or a consultant who approved the release, the forms to record, correct or
 * void it. Recording acceptance authorizes no work, and no signature is verified.
 */
export function ProposalAcceptancePanel({ acceptance: a, engagementId, meId }: {
  acceptance: ProposalAcceptanceState; engagementId: string; meId: string;
}) {
  const release = a.current_release;
  const current = a.acceptance;
  const mayRecord = a.authorized_consultant_ids.includes(meId);
  const today = new Date().toISOString().slice(0, 10);
  const act = (kind: "accept" | "correct" | "void", packageId: string, hash: string) =>
    recordProposalAcceptance.bind(null, engagementId, a.proposal_id, kind, packageId, hash, a.current_acceptance_id);
  return (
    <section className="space-y-4 rounded-peak border border-line p-4" aria-labelledby="acceptance-heading">
      <div className="flex flex-wrap items-center gap-2">
        <h3 id="acceptance-heading" className="font-semibold">Client acceptance</h3>
        <Pill>Consultant-recorded</Pill>
      </div>
      <dl className="grid gap-3 sm:grid-cols-3">
        <StatusRow label="Released" value={release ? "Yes" : "No"}
                   detail={release ? `Package ${release.package_number}, proposal version ${release.version_number}` : undefined} />
        <StatusRow label="Client acceptance recorded"
                   value={!current ? "No" : a.status.acceptance_applies_to_current_release ? "Yes" : "Yes, for an earlier release"}
                   detail={current ? a.verification_text : undefined} />
        {/* Phase 234: derived from persisted work authorization records, never from the acceptance itself. */}
        <StatusRow label="Work authorized"
                   value={a.status.work_authorized ? `Yes, ${a.status.authorized_phase_count} phase(s)` : "No"}
                   detail={a.status.authorizations_for_superseded_acceptance > 0
                     ? `${a.status.authorizations_for_superseded_acceptance} authorization(s) rest on an acceptance that was later corrected or voided and need review.`
                     : a.no_work_authorized_text} />
      </dl>

      {current && (
        <div className="space-y-2 rounded-peak bg-canvas p-3">
          <p className="text-sm font-medium">
            {current.for_current_release
              ? "The client's acceptance of this release is recorded."
              : `The recorded acceptance is for package ${current.package_number}, an earlier release. It does not carry over to the current release.`}
          </p>
          <RecordDetails r={current} />
        </div>
      )}

      {a.can_record && release && (mayRecord ? (
        <div className="space-y-2">
          <h4 className="font-semibold">Record client acceptance</h4>
          <p className="text-sm text-ink-muted">
            Record that the client accepted package {release.package_number} exactly as released. Peak records your
            statement of the client&apos;s confirmation; it does not verify a signature, contact the client or authorize
            work.
          </p>
          <AcceptanceForm action={act("accept", release.release_package_id, release.package_hash)} kind="accept"
                          methods={a.methods} today={today} />
        </div>
      ) : (
        <p className="text-sm text-ink-muted">
          The engagement&apos;s Lead Consultant or a consultant who approved this release can record the client&apos;s acceptance.
        </p>
      ))}
      {!a.can_record && a.record_blockers.length > 0 && (
        <ul className="list-disc pl-5 text-sm text-ink-muted">{a.record_blockers.map((b) => <li key={b}>{b}</li>)}</ul>
      )}

      {current && mayRecord && (
        <details className="rounded-peak border border-line p-3">
          <summary className="cursor-pointer font-medium">Correct or void the recorded acceptance</summary>
          <p className="mt-2 text-sm text-ink-muted">
            Nothing is overwritten: a correction or void is added to the history with its reason. An acceptance cannot be
            moved to another package.
          </p>
          <div className="mt-3 grid gap-6 lg:grid-cols-2">
            <div className="space-y-2">
              <h4 className="font-semibold">Correct the details</h4>
              <AcceptanceForm action={act("correct", current.release_package_id, current.package_hash)} kind="correct"
                              methods={a.methods} initial={current} today={today} />
            </div>
            <div className="space-y-2">
              <h4 className="font-semibold">Void (recorded in error)</h4>
              <AcceptanceForm action={act("void", current.release_package_id, current.package_hash)} kind="void"
                              methods={a.methods} today={today} />
            </div>
          </div>
        </details>
      )}

      {a.history.length > 0 && (
        <details className="rounded-peak border border-line p-3">
          <summary className="cursor-pointer font-medium">Acceptance history ({a.history.length})</summary>
          <ol className="mt-3 space-y-4">
            {a.history.map((r) => (
              <li key={r.id} className="space-y-2">
                <p className="text-sm font-medium">Record {r.record_number}: {ACTION_LABEL[r.action]}</p>
                <RecordDetails r={r} />
              </li>
            ))}
          </ol>
        </details>
      )}
    </section>
  );
}
