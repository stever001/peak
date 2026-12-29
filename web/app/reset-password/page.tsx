import type { Metadata } from "next";

import { AuthCard } from "@/components/auth-card";
import { LinkPasswordForm } from "@/components/link-password-form";

// No referrer ever leaves this page; the token is in the fragment, never in a request URL.
export const metadata: Metadata = { title: "Reset password · Peak", referrer: "no-referrer" };

export default function ResetPasswordPage() {
  return (
    <AuthCard title="Choose a new password">
      <LinkPasswordForm kind="reset" />
    </AuthCard>
  );
}
