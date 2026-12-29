"use server";

import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { revalidatePath } from "next/cache";

import { apiFetch, SESSION_COOKIE, secureCookies } from "@/lib/api";
import type { FormState } from "@/app/actions";

/**
 * Phase 236: password management and recovery. Every rule (current-password check, token validity,
 * eligibility, Admin role) is enforced by the Python API; these actions only relay and phrase.
 * Nothing here logs a password or a token.
 */

type LinkKind = "reset" | "activation";
const LINK_PATH: Record<LinkKind, string> = {
  reset: "/auth/password-reset",
  activation: "/auth/activation",
};

const LINK_MESSAGES: Record<string, string> = {
  invalid_link: "This link is not valid or can no longer be used. Request a new one.",
  expired_link: "This link has expired. Request a new one.",
  revoked_link: "This link was cancelled or replaced by a newer one. Use the most recent email, or request a new link.",
  used_link: "This link has already been used. Sign in with your new password, or request a new link.",
};

async function detail(res: Response): Promise<{ code?: string; message?: string }> {
  const body = await res.json().catch(() => null);
  return typeof body?.detail === "object" && body.detail ? body.detail : {};
}

// --- My Account → Security -------------------------------------------------------------------

export async function changePassword(_prev: FormState, formData: FormData): Promise<FormState> {
  const body = {
    current_password: String(formData.get("current_password") ?? ""),
    new_password: String(formData.get("new_password") ?? ""),
    confirm_password: String(formData.get("confirm_password") ?? ""),
  };
  if (body.new_password !== body.confirm_password) return { error: "The new passwords do not match." };
  let res: Response;
  try {
    res = await apiFetch("/auth/password", { method: "POST", body: JSON.stringify(body) });
  } catch {
    return { error: "Peak is unavailable. Try again shortly." };
  }
  if (res.status === 401) redirect("/login");
  if (res.status === 429) return { error: "Too many incorrect attempts. Try again in 15 minutes." };
  if (!res.ok) {
    const d = await detail(res);
    if (d.code === "incorrect_current_password") return { error: "Your current password is incorrect." };
    return { error: d.message ?? "Check the details: a new password of 12 to 256 characters, entered twice." };
  }
  // Every other session was revoked; keep this browser signed in under the new session.
  const { token, max_age } = await res.json();
  (await cookies()).set(SESSION_COOKIE, token, {
    httpOnly: true, sameSite: "lax", secure: secureCookies(), path: "/", maxAge: max_age,
  });
  return { success: "Password changed. You were signed out everywhere else." };
}

// --- Forgot password? (public) ----------------------------------------------------------------

export async function requestPasswordReset(_prev: FormState, formData: FormData): Promise<FormState> {
  const email = String(formData.get("email") ?? "").trim();
  try {
    const res = await apiFetch("/auth/password-reset/request", {
      method: "POST", body: JSON.stringify({ email: email.slice(0, 254) }),
    });
    if (!res.ok && res.status !== 202) return { error: "Peak is unavailable. Try again shortly." };
  } catch {
    return { error: "Peak is unavailable. Try again shortly." };
  }
  // The same answer whether or not an account exists.
  return {
    success: "If an active Peak account uses that email, we have sent a link to reset its password. "
      + "It works once and expires in 60 minutes. Check your inbox and spam folder.",
  };
}

// --- Reset and activation links (public) -------------------------------------------------------

export type LinkState = FormState & { done?: boolean };

export async function checkLink(kind: LinkKind, token: string): Promise<{ ok: boolean; message?: string }> {
  try {
    const res = await apiFetch(`${LINK_PATH[kind]}/check`, {
      method: "POST", body: JSON.stringify({ token: token.slice(0, 128) }),
    });
    if (res.ok) return { ok: true };
    if (res.status === 429) return { ok: false, message: "Too many attempts. Try again in 15 minutes." };
    const d = await detail(res);
    return { ok: false, message: LINK_MESSAGES[d.code ?? ""] ?? LINK_MESSAGES.invalid_link };
  } catch {
    return { ok: false, message: "Peak is unavailable. Try again shortly." };
  }
}

export async function completeLink(kind: LinkKind, token: string, _prev: LinkState,
                                   formData: FormData): Promise<LinkState> {
  const body = {
    token: token.slice(0, 128),
    new_password: String(formData.get("new_password") ?? ""),
    confirm_password: String(formData.get("confirm_password") ?? ""),
  };
  if (body.new_password !== body.confirm_password) return { error: "The passwords do not match." };
  let res: Response;
  try {
    res = await apiFetch(`${LINK_PATH[kind]}/complete`, { method: "POST", body: JSON.stringify(body) });
  } catch {
    return { error: "Peak is unavailable. Try again shortly." };
  }
  if (res.status === 429) return { error: "Too many attempts. Try again in 15 minutes." };
  if (!res.ok) {
    const d = await detail(res);
    if (d.code && LINK_MESSAGES[d.code]) return { error: LINK_MESSAGES[d.code], done: true };
    return { error: d.message ?? "Choose a password of 12 to 256 characters, entered twice." };
  }
  // No automatic sign-in: any session this browser held is gone; sign in normally.
  (await cookies()).delete(SESSION_COOKIE);
  return {
    done: true,
    success: kind === "activation"
      ? "Your account is active. Sign in with your email and new password."
      : "Your password was changed and every session was signed out. Sign in with your new password.",
  };
}

// --- Admin → Consultants -----------------------------------------------------------------------

const ADMIN_SUCCESS: Record<string, string> = {
  "password-reset": "Reset link emailed. The current password keeps working until they choose a new one.",
  invitation: "Activation link emailed.",
  "recovery/revoke": "The pending link was cancelled.",
  "sessions/revoke": "Every session for this account was signed out. The password is unchanged.",
};

async function adminPost(path: string, body?: unknown): Promise<Response> {
  return apiFetch(path, { method: "POST", ...(body ? { body: JSON.stringify(body) } : {}) });
}

async function adminRefusal(res: Response): Promise<FormState> {
  if (res.status === 401) redirect("/login");
  if (res.status === 403) return { error: "Only an Admin can do this." };
  const d = await detail(res);
  return { error: d.message ?? "That action could not be completed. Refresh and try again." };
}

/** Bound with (consultantId, action); the form state and data it is then called with are unused. */
export async function consultantAction(consultantId: string,
                                       action: keyof typeof ADMIN_SUCCESS): Promise<FormState> {
  const res = await adminPost(`/consultants/${encodeURIComponent(consultantId)}/${action}`);
  if (!res.ok) return adminRefusal(res);
  revalidatePath("/consultants");
  return { success: ADMIN_SUCCESS[action] };
}

export async function setAccountStatus(consultantId: string, _prev: FormState,
                                       formData: FormData): Promise<FormState> {
  const action = String(formData.get("action") ?? "");
  if (!["suspend", "disable", "reinstate"].includes(action)) return { error: "Choose an action." };
  const res = await adminPost(`/consultants/${encodeURIComponent(consultantId)}/status`, { action });
  if (!res.ok) return adminRefusal(res);
  const { account_status } = await res.json();
  revalidatePath("/consultants");
  return { success: `Account is now ${String(account_status).replace("_", " ")}.` };
}

export async function inviteConsultant(_prev: FormState, formData: FormData): Promise<FormState> {
  const name = String(formData.get("name") ?? "").trim();
  const email = String(formData.get("email") ?? "").trim();
  const role = String(formData.get("role") ?? "consultant");
  const res = await adminPost("/consultants", { name, email, role });
  if (res.status === 401) redirect("/login");
  if (res.status === 403) return { error: "Only an Admin can add consultants." };
  if (!res.ok) {
    const d = await detail(res);
    return { error: d.message ?? "Check the details: a name and a valid email." };
  }
  const { invitation } = await res.json();
  revalidatePath("/consultants");
  return invitation === "sent"
    ? { success: `Invitation emailed to ${email}. The link expires in 72 hours.` }
    : { error: `${name}'s account was created, but the invitation email could not be sent. Use Resend invitation once email is working.` };
}
