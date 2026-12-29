"use server";

import { cookies } from "next/headers";
import { redirect } from "next/navigation";

import { apiFetch, SESSION_COOKIE, secureCookies } from "@/lib/api";

export type FormState = { error?: string; success?: string };

export async function login(_prev: FormState, formData: FormData): Promise<FormState> {
  const email = String(formData.get("email") ?? "");
  const password = String(formData.get("password") ?? "");
  let res: Response;
  try {
    res = await apiFetch("/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    });
  } catch {
    return { error: "Peak is unavailable. Try again shortly." };
  }
  if (res.status === 401 || res.status === 422) return { error: "Incorrect email or password." };
  if (res.status === 429) {
    return { error: "Too many sign-in attempts for this email. Try again in 15 minutes." };
  }
  if (!res.ok) return { error: "Sign-in failed. Try again shortly." };

  const { token, max_age } = await res.json();
  (await cookies()).set(SESSION_COOKIE, token, {
    httpOnly: true,
    sameSite: "lax",
    secure: secureCookies(),
    path: "/",
    maxAge: max_age,
  });
  redirect("/dashboard");
}

export async function logout(): Promise<void> {
  try {
    await apiFetch("/auth/logout", { method: "POST" });
  } catch {
    // The session token is stateless; clearing the cookie below is what signs the user out.
  }
  (await cookies()).delete(SESSION_COOKIE);
  redirect("/login");
}

// Phase 236: consultants are invited (app/account-actions.ts inviteConsultant); no Admin sets a password.
