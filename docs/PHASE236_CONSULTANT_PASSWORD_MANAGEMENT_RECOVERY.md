# Phase 236: Consultant Password Management and Recovery

Baseline `98e2428` (Phase 235 closed). Migration `032_consultant_credential_recovery`.

## Outcome

- **My Account → Security**: a signed-in consultant changes their password (current, new, confirm).
  Every other session is revoked; this browser is re-issued a session under the new generation.
- **Forgot password?** on the sign-in page: the same neutral answer for every email. An active
  account receives a one-time, 60-minute link by email.
- **Reset link**: a form to choose and confirm a new password. Completion is atomic, revokes every
  session and does **not** sign in; the consultant signs in normally.
- **Activation**: an Admin now *invites* a consultant (name, email, role; no password). The account
  is Pending Activation until the consultant sets their first password from a 72-hour link.
- **Admin → Consultants → Account and security**: Send Password Reset, Resend invitation, Cancel
  pending link, Revoke Sessions, and Suspend / Disable / Reinstate. No Admin can see, retrieve or
  choose a consultant's password.

## Decisions made at the start (operator)

Peak had no email channel, no account status and no session revocation. Three decisions were
taken before implementation:

1. **Email**: a standard-library SMTP adapter (no new dependency), configured by Render environment
   variables later. Until configured every send fails safely as a retryable delivery failure and
   no link is issued.
2. **Lifecycle**: add Pending Activation, Active, Suspended and Disabled as an append-only status
   history, with Admin Suspend / Disable / Reinstate.
3. **Onboarding**: invitation only. The API refuses a `password` field on account creation.

## Account status (mapping to the specification)

Before this phase every consultant row was, in effect, Active. Nothing defined another status, so
there was no conflicting definition to preserve.

| Specification | Peak (`consultant_account_status_changes.account_status`) |
|---|---|
| Invited / Pending Activation | `pending_activation` |
| Active | `active`, **and every consultant with no status row** (all pre-236 accounts, bootstrap) |
| Suspended | `suspended` (temporary; Reinstate returns it to active) |
| Disabled / Deactivated | `disabled` (Reinstate is possible, by an Admin only) |

The current status is the row with the highest `sequence_number`. Only the Admin lifecycle actions
and a completed activation write a status. **Password recovery never writes one**, so it cannot
reactivate, unsuspend or enable an account. Reinstate returns an invited account that never
activated to `pending_activation`, not `active`. No Admin can change their own status, and the last
active Admin cannot be suspended or disabled.

## Recovery state model (as implemented)

Recovery is a separate dimension: one `consultant_recovery_requests` row per issued token, and at
most one `consultant_recovery_outcomes` row per request (unique `recovery_request_id`).

| Specification | Derived from | Notes |
|---|---|---|
| `NONE` | no request for the consultant | |
| `RESET_PENDING` | request, no outcome, `now < expires_at` | |
| `RESET_COMPLETED` | outcome `completed` / `redeemed` | |
| `RESET_EXPIRED` | outcome `expired`, **or** no outcome and `now >= expires_at` | expiry is enforced at read time; the row is written lazily |
| `RESET_REVOKED` | outcome `revoked` / `superseded`, `admin_revoked`, `account_ineligible`, `password_changed`, `operator_reset` | |
| `RESET_FAILED` | outcome `failed` / `not_applicable` | only when the request can never complete |

Activation requests use the same records with `token_type = 'activation'` and the labels
`ACTIVATION_*`. The Admin list shows the label of the latest request. Terminal outcomes are per
request: a new request starts a new lifecycle.

**Transitions.** Each is one transaction.

| From | Event | To |
|---|---|---|
| `NONE` / terminal | eligible request accepted, link delivered | `RESET_PENDING` |
| `RESET_PENDING` | valid link redeemed, password set | `RESET_COMPLETED` |
| `RESET_PENDING` | `expires_at` passes | `RESET_EXPIRED` (recorded on next touch) |
| `RESET_PENDING` | a new link issued | prior → `RESET_REVOKED` (`superseded`); new → `RESET_PENDING` |
| `RESET_PENDING` | Admin Cancel pending link | `RESET_REVOKED` (`admin_revoked`) |
| `RESET_PENDING` | account suspended or disabled | `RESET_REVOKED` (`account_ineligible`) |
| `RESET_PENDING` | redemption finds the account ineligible | `RESET_REVOKED` (`account_ineligible`) |
| `RESET_PENDING` | the consultant changes their password | `RESET_REVOKED` (`password_changed`) |
| `RESET_PENDING` | operator break-glass reset | `RESET_REVOKED` (`operator_reset`) |
| `ACTIVATION_PENDING` | activation can no longer apply (account already active by another path) | `ACTIVATION_FAILED` (`not_applicable`) |

What is **not** a terminal outcome:
- Failed attempts (bad token, wrong password, mismatch) are rate-limited only.
- A refused new password leaves the link usable.
- A delivery failure records no issuance. It is a `delivery_failed` audit event, the earlier pending
  link stays valid, and the send can be retried.
- A failed credential write rolls the whole redemption back, and the link stays pending.

## Eligibility (enforced at issue and again at redemption)

| Status | Request reset | Redeem reset | Sign in | Activation |
|---|---|---|---|---|
| active | yes | yes | yes | refused (`failed`) |
| pending_activation | no (neutral answer; Admin: 409 "use activation") | no | no | yes |
| suspended | no | no | no | no |
| disabled | no | no | no | no |
| unknown email | neutral answer, nothing sent | — | no | — |

A session is valid only while the account is `active` **and** its generation is current.

## Token and session controls

- 256-bit tokens (`secrets.token_urlsafe(32)`). Only `sha256("peak-<purpose>:<token>")` is stored, so
  a token is bound to one consultant and one purpose. A reset token is never an activation token,
  and neither is ever a session token, nor the other way round.
- The token travels in the URL **fragment** (`/reset-password#token=…`). Browsers never send it to
  a server, so it stays out of Vercel and Render logs. The page removes it from the address bar and
  sends it only in request bodies. The link host is always `PEAK_WEB_BASE_URL` (HTTPS outside local
  development) plus a fixed path. There is no redirect parameter. Pages send no referrer.
- Single use: the unique outcome key means two concurrent redemptions cannot both commit. The
  outcome, credential, session revocation, status change and audit events commit together or not
  at all.
- At most one pending link per consultant: issuing revokes all earlier pending links in the same
  transaction, and the per-consultant unique `sequence_number` makes a concurrent issuance fail
  *before* any message is sent.
- Sessions stay stateless signed cookies (`itsdangerous`, 8 hours) and now carry a generation. The
  latest `consultant_session_revocations.sequence_number` is the current generation. A password
  change, reset, Revoke Sessions, suspension, disabling or operator reset each bumps it. Cookies
  issued before this phase read as generation 0, so nobody is signed out by the deploy, and they
  are revoked by the first revocation.
- Limits:
  - Public recovery requests: 5 per email per 15 minutes in memory (answered neutrally), and
    durably 3 issued links per account per rolling hour (self-service and Admin together).
  - Bad links: 30 per 15 minutes, process-wide, then 429.
  - Wrong current password: 5 per consultant per 15 minutes, then 429.
- The public request is answered *before* the lookup and send run, so response time does not
  reveal whether an account exists. Sign-in runs the same Argon2 check for unknown and ineligible
  accounts.
- Audit (`consultant_account_events`, insert-only): requested, refused (with status, Admin-visible
  only), unmatched (no consultant, no email), issued, revoked, expired, redeemed, rejected, failed,
  delivery failed, Admin-initiated, activation invited and completed, password changed, change
  refused, sessions revoked, status changed, operator reset. Each event carries actor type, actor,
  consultant, request id and a correlation id. No token, password, hash, URL or submitted email is
  ever stored.

## Database and API

**Migration 032:** six new insert-only tables. No existing table or column changes. No data.
- `consultant_account_status_changes`
- `consultant_credentials` (current password = latest row, else `consultants.password_hash`)
- `consultant_recovery_requests`
- `consultant_recovery_outcomes`
- `consultant_session_revocations`
- `consultant_account_events`

All six are `append_only` in `peak/persistence/runtime_persistence.py`, and their ORM models refuse
update and delete. The runtime needs SELECT and INSERT only, which it already holds, so **no grant
change**. `consultants` is never updated by the runtime. Collation: identifiers and digests are
governed; `account_status` and `token_type` are governed scopes (exact entries in the audit tool);
the other closed vocabularies are plain enums.

**API** (`peak/consultant_api/app.py`, logic in `peak/accounts/security.py`):

| Route | Who |
|---|---|
| `POST /auth/password` | signed in |
| `POST /auth/password-reset/request` | public, always 202 with the same body |
| `POST /auth/password-reset/check`, `/complete` | public; link errors are 410 `invalid_link` / `expired_link` / `revoked_link` / `used_link` |
| `POST /auth/activation/check`, `/complete` | public |
| `GET /consultants` (now with status, recovery label, `delivery_configured`) | Admin |
| `POST /consultants` (invite; a `password` field is refused) | Admin |
| `POST /consultants/{id}/password-reset`, `/invitation`, `/recovery/revoke`, `/sessions/revoke`, `/status` | Admin |
| `GET /consultants/{id}/account-events` | Admin |

**Operator tool:** `tools/reset_production_admin_password.py` now appends an `operator_reset`
credential through `security.operator_set_password`, which also ends pending links, revokes
sessions and writes an audit event. It no longer updates `consultants`, and it never changes
account status.

## Configuration (Render, API service)

| Variable | Needed | Meaning |
|---|---|---|
| `PEAK_WEB_BASE_URL` | yes, for links | the web origin (HTTPS) links point at |
| `PEAK_SMTP_HOST`, `PEAK_SMTP_FROM` | yes, to send | relay host; From address |
| `PEAK_SMTP_PORT` | no (587) | |
| `PEAK_SMTP_SECURITY` | no (`starttls`) | `starttls` or `ssl`; there is no plaintext mode |
| `PEAK_SMTP_USERNAME`, `PEAK_SMTP_PASSWORD` | provider-dependent | |

Without these the feature is deployed but cannot send:
- Admins see a banner saying email delivery is not configured.
- Send Password Reset and Resend invitation return "Email delivery is not configured".
- Invitations create the account as Pending with `delivery_failed`.
- Public requests still get the neutral answer.

## Validation

- `make validate-phase236` (`tests/validate_phase236_consultant_password_recovery.py`, offline,
  temporary SQLite, recording delivery, no email sent): **15 test groups, 112 assertions, 0
  failures.** It covers:
  - change password and its refusals and throttle;
  - neutral requests; redemption; expiry; supersession; Admin cancel;
  - a staged concurrent redemption and a staged concurrent issuance;
  - credential-write rollback;
  - suspended, disabled and pending eligibility, suspension between issuance and redemption, no
    reactivation;
  - activation, purpose isolation and activation `failed`;
  - Admin authorization (403 Consultant, 401 anonymous) and the last Admin;
  - legacy and forged session tokens;
  - durable and in-memory limits; delivery failure and retry; unconfigured SMTP; non-HTTPS origin;
  - no secret in any record or Admin response; insert-only enforcement.
- Mutation probes: removing the redemption eligibility check, ignoring the session generation, or
  removing supersession each makes the suite fail (2, 5 and 3 failing assertions).
- Existing validators updated:
  - Phase 201: invite instead of password create.
  - Admin reset tool: append, not update.
  - Phase 11: table list.
  - Phases 224, 225 and 227 to 232: migration lists.
- `make validate` (all harnesses) PASS.
- Web: `tsc`, `eslint` and `next build` clean.
- Local end-to-end in Chrome (API on temporary SQLite, links captured to a file, loopback only):
  - Forgot password → neutral message → link → new password → "already used" on replay.
  - Invite → Pending → activation → sign-in.
  - Send Password Reset; Revoke Sessions.
  - My Account wrong-password refusal and successful change.
  - Neither server log contained a token.

## Security review

Findings fixed during the phase:
- A unique-key race could surface at an autoflush, not only at commit. Whole write blocks now map
  it to `used_link` / `conflict`.
- Reinstate sent a suspended legacy account to Pending; fixed.
- The Next router restored the token fragment after a server action; it is cleared again after
  each action.
- The link-check response no longer returns the account email.

Accepted residual risks are listed below.

## Limitations

- **Email delivery is not configured in production.** Recovery and invitation emails are
  production-unverified until SMTP is set on Render and tested with a safe test account.
- Invitation-only onboarding means no new consultant can be added until email works.
- MySQL concurrency is guaranteed by unique keys but was demonstrated on SQLite with staged races,
  not live parallel MySQL transactions (as in Phase 234).
- If the commit fails after a message was sent, the emailed link is dead. That is safe; the user
  requests another.
- In-memory limits are per process and reset on restart. The bad-link limit is process-wide, so
  a flood can delay legitimate link use for 15 minutes. A per-email request limit can be used to
  delay one person's reset by up to 15 minutes.
- An Admin who invites an email address they control can activate that account. This is inherent
  to invitations and is visible in the audit trail.
- No forced-reset capability, by design (no identified requirement).

## Factory Reuse Assessment

Reusable, product-neutral components (documented, not extracted):
- `peak/accounts/security.py`: the append-only credential, recovery and session-generation model,
  and the purpose-bound digest tokens.
- `peak/accounts/delivery.py`: a delivery interface plus SMTP, unconfigured and test doubles.
- `web/components/link-password-form.tsx`: fragment token, strip, check, complete.

The Peak-specific parts are the copy, the Admin page and the `consultants` table name. Portability
validation: **not performed.** No second product exercised these components.

## Production record

Pending. See the deployment section once completed.
