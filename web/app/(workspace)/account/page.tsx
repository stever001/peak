import type { Metadata } from "next";

import { PageHeader } from "@/components/page-header";
import { RoleBadge } from "@/components/role-badge";
import { requireConsultant } from "@/lib/api";
import { ChangePasswordForm } from "./change-password-form";

export const metadata: Metadata = { title: "My Account · Peak" };

export default async function AccountPage() {
  const me = await requireConsultant();
  return (
    <>
      <PageHeader title="My Account" intro="Your sign-in details and security." />
      <div className="grid gap-6 lg:grid-cols-2 lg:items-start">
        <section className="peak-card space-y-2">
          <h2 className="text-lg font-semibold">Profile</h2>
          <p className="font-medium">{me.name}</p>
          <p className="break-all text-sm text-ink-muted">{me.email}</p>
          <RoleBadge role={me.role} />
        </section>
        <section className="peak-card" aria-labelledby="security-heading">
          <h2 id="security-heading" className="mb-1 text-lg font-semibold">Security</h2>
          <p className="mb-4 text-sm text-ink-muted">
            Changing your password signs you out of every other browser and device. This one stays signed in.
          </p>
          <ChangePasswordForm />
        </section>
      </div>
    </>
  );
}
