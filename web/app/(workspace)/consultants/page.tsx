import { redirect } from "next/navigation";

import { PageHeader } from "@/components/page-header";
import { RoleBadge } from "@/components/role-badge";
import { apiFetch, requireConsultant, type AccountStatus, type ConsultantAccount } from "@/lib/api";
import { AccountControls } from "./account-controls";
import { AddConsultantForm } from "./add-consultant-form";

const STATUS_LABEL: Record<AccountStatus, string> = {
  pending_activation: "Pending activation",
  active: "Active",
  suspended: "Suspended",
  disabled: "Disabled",
};

const RECOVERY_LABEL: Record<string, string> = {
  pending: "link pending",
  completed: "completed",
  expired: "link expired",
  revoked: "link cancelled",
  failed: "link failed",
};

function when(iso: string): string {
  return new Date(`${iso}Z`).toLocaleString("en-US", { dateStyle: "medium", timeStyle: "short", timeZone: "UTC" }) + " UTC";
}

export default async function ConsultantsPage() {
  const me = await requireConsultant();
  // The Python API decides: 403 for anyone who is not an Admin.
  const res = await apiFetch("/consultants");
  if (res.status === 401) redirect("/login");
  if (res.status === 403) redirect("/dashboard");
  if (!res.ok) throw new Error(`Peak API /consultants failed (${res.status})`);
  const { consultants, delivery_configured } =
    (await res.json()) as { consultants: ConsultantAccount[]; delivery_configured?: boolean };

  return (
    <>
      <PageHeader title="Consultants"
                  intro="Admins invite consultants, send password-reset links, revoke sessions and manage account status. No Admin can see or set a consultant's password." />
      {delivery_configured === false && (
        <p role="status" className="mb-6 rounded-peak border-l-4 border-attention bg-canvas px-4 py-3 text-sm">
          Email delivery is not configured yet, so invitations and reset links cannot be sent.
        </p>
      )}
      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_22rem] lg:items-start">
        <section className="peak-card">
          <h2 className="mb-4 text-lg font-semibold">
            {consultants.length} {consultants.length === 1 ? "account" : "accounts"}
          </h2>
          <ul className="divide-y divide-line">
            {consultants.map((c) => (
              <li key={c.id} className="py-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="min-w-0">
                    <p className="font-medium">{c.name}</p>
                    <p className="break-all text-sm text-ink-muted">{c.email}</p>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="rounded-peak border border-line px-2 py-0.5 text-xs font-medium">
                      {STATUS_LABEL[c.account_status] ?? c.account_status}
                    </span>
                    <RoleBadge role={c.role} />
                  </div>
                </div>
                {c.recovery && (
                  <p className="mt-1 text-xs text-ink-muted">
                    {c.recovery.token_type === "activation" ? "Activation" : "Password reset"}:{" "}
                    {RECOVERY_LABEL[c.recovery.state] ?? c.recovery.state}
                    {c.recovery.state === "pending" && ` (expires ${when(c.recovery.expires_at)})`}
                  </p>
                )}
                <AccountControls consultant={c} isSelf={c.id === me.id} />
              </li>
            ))}
          </ul>
        </section>
        <section className="peak-card">
          <h2 className="mb-4 text-lg font-semibold">Invite consultant</h2>
          <AddConsultantForm />
        </section>
      </div>
    </>
  );
}
