import type { Metadata } from "next";

import { AuthCard } from "@/components/auth-card";
import { LinkPasswordForm } from "@/components/link-password-form";

// No referrer ever leaves this page; the token is in the fragment, never in a request URL.
export const metadata: Metadata = { title: "Activate account · Peak", referrer: "no-referrer" };

export default function ActivatePage() {
  return (
    <AuthCard title="Activate your account">
      <LinkPasswordForm kind="activation" />
    </AuthCard>
  );
}
