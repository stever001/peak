import type { Metadata } from "next";
import Link from "next/link";

import { AuthCard } from "@/components/auth-card";
import { LoginForm } from "./login-form";

export const metadata: Metadata = { title: "Sign in · Peak" };

export default function LoginPage() {
  return (
    <AuthCard title="Sign in">
      <LoginForm />
      <p className="mt-4 text-sm">
        <Link href="/forgot-password" className="font-medium text-brand underline">Forgot password?</Link>
      </p>
      <p className="mt-6 text-sm text-ink-muted">
        Accounts are created by a Peak Admin. There is no self-registration.
      </p>
    </AuthCard>
  );
}
