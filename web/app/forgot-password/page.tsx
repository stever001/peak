import type { Metadata } from "next";
import Link from "next/link";

import { AuthCard } from "@/components/auth-card";
import { ForgotPasswordForm } from "./forgot-password-form";

export const metadata: Metadata = { title: "Forgot password · Peak" };

export default function ForgotPasswordPage() {
  return (
    <AuthCard title="Forgot password?">
      <p className="mb-5 text-sm text-ink-muted">
        Enter the email you sign in with. If it belongs to an active Peak account, we will email a
        one-time link to choose a new password.
      </p>
      <ForgotPasswordForm />
      <p className="mt-6 text-sm">
        <Link href="/login" className="font-medium text-brand underline">Back to sign in</Link>
      </p>
    </AuthCard>
  );
}
