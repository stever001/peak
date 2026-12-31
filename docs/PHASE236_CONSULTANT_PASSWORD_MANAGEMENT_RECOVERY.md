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

**In production (since 2026-12-30)**, all six variables are set on Render. The values are not
recorded here. Mail goes through Gmail SMTP on port 587 with STARTTLS, as
`admin@peakinventorysolutions.com`, a Google Workspace account. `PEAK_SMTP_SECURITY` is left at its
default of `starttls`.

## Validation

- `make validate-phase236` (`tests/validate_phase236_consultant_password_recovery.py`, offline,
  temporary SQLite, recording delivery, no email sent): **15 test groups, 113 assertions, 0
  failures** (112 at implementation, plus the verifier-pin check). It covers:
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
- `make validate-phase236-mysql` (`tests/validate_phase236_mysql_recovery_concurrency.py`; opt-in
  like Phase 214, not part of `make validate`): **1 suite, 2 scenarios, 20 assertions, 0 failures**.
  - It runs on a disposable loopback MySQL 8.2 server: real migrations to 032, and the production
    runtime grants.
  - Two connections race. A third connection observes InnoDB showing transaction 2 waiting on
    transaction 1's uncommitted unique key:
    - (A) two redemptions of one link wait on `uq_consultant_recovery_outcomes_request`. The loser
      gets `used_link`, and exactly one outcome, credential and revocation exist.
    - (B) two simultaneous requests wait on `uq_consultant_recovery_requests_seq`. The loser gets
      `conflict` before delivering, so exactly one link is pending and one message sent.
  - It passed three consecutive runs.
  - The InnoDB observation resolves both sides by transaction ID, and polls no faster than every
    0.25 s. MySQL reports the waiter's own thread as the "blocking thread" for an implicit INSERT
    lock, and refreshes `innodb_trx` only when it has gone unread for 0.1 s.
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

- Email delivery was verified (2026-12-30) to Workspace mailboxes and to an outside domain, where
  DKIM and SPF pass. No DMARC record is published, and the DKIM key is 1024-bit. Both are kept
  as they are by decision; see "Post-closure security scope decision".
- MySQL concurrency was demonstrated on a disposable loopback MySQL 8.2 server
  (`make validate-phase236-mysql`), not on the production database.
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

## Production record (2026-12-29)

*This section records the 2026-12-29 deployment before SMTP was configured. The 2026-12-30
acceptance below supersedes its status.* At deployment, the schema, routes and session controls
were verified read-only. No message was sent, and no account or record was created.

**Preflight (read-only, 2026-12-29T20:38Z).**
- The repository was clean at `d57ae59`. `/healthz` returned 200 three times. The API was still
  `dd351d9`: the recovery request route returned 404.
- Head `031`, 43 base tables. All tables and the runtime grants were identical to the Phase 235
  baseline (table-data digest `fd1b1cf8…3b26`).
- Verifier from a temporary worktree at `98e2428`: 496/496 and 11/11, 0 at risk. Phase 50 PASS.

**Migration (2026-12-29T20:39:45Z).**
- `031 → 032_consultant_credential_recovery` applied by the migration credential under the
  production guard.
- Head `032`, 49 base tables, the six new tables empty.
- Every pre-existing table is unchanged apart from `alembic_version`. The `consultants` structure
  and rows are unchanged (row digest `6da21463…a17d`).
- Grants are unchanged. The runtime has no UPDATE or DELETE on the new tables.
- Verifier pin `79257c0` at 032: 49 tables, 522/522 governed columns, 11/11, 0 at risk.

**Release.**
- Vercel production deploy of `79257c0`: `success`.
- Render API `dep-dcq25ebrjlhs73es1a40` of `79257c0`, deployed by the operator after the
  migration: **Live** (as reported by the operator). Auto-Deploy off.

**Post-deploy checks (read-only, 2026-12-29T21:16Z).** These used only probes that write nothing.
- `/healthz` 200 three times.
- `POST /auth/password-reset/request` with a malformed email: 202 with the neutral body.
- The `check` and `complete` routes for both resets and activations, with a well-formed unknown
  token: 410 `invalid_link`. A 200-character token: 422.
- Logged out, every account route returns 401:
  - `POST /auth/password`
  - `GET` and `POST /consultants`
  - `/consultants/{id}/password-reset`, `/sessions/revoke`, `/recovery/revoke`, `/invitation`,
    `/status` and `/account-events`
  - `/auth/me`
- An unknown route returns 404.
- Web: `/login`, `/forgot-password`, `/reset-password` and `/activate` return 200; `/account` and
  `/consultants` return 307 to sign-in.
- Phase 50 PASS. Verifier 522/522 and 11/11, 0 at risk.
- Grants are identical to the preflight snapshot. All 49 tables are identical to the
  post-migration capture (digest `0130f946…afe5`). The new tables have 0 rows.

**Operational snapshots.** These are outside Git, in the operator's private snapshot directory
(files 600). They use the Phase 230 format, with a `consultants` structure and row digest in
place of the proposal and roadmap sections.

| File | Captured | File SHA-256 | Table-data digest |
|---|---|---|---|
| `prod_snapshot_236_preflight.json` (head 031, 43 tables) | 2026-12-29T20:38:43Z | `3ba272bd8db3d1fa024272b5c216f3f67f9115f1b630ae2f1e4d4f537c3a541e` | `fd1b1cf8de01b8a50ee6494d618ee5235cad798fd20e7b4fcc7ee383b2d33b26` |
| `prod_snapshot_236_postdeploy.json` (head 032, 49 tables; the baseline until the 2026-12-30 acceptance) | 2026-12-29T21:16:50Z | `bbf027ecb4c6b2d2a006894ad9acb9a98f8840d0c09d119191a75e738d7c007b` | `0130f946de1c66b89427f86146f46bb970a79cb469a4408748df811ebb1cafe5` |

## Production acceptance and closure (2026-12-30)

**Status: CLOSED in production. Email recovery and activation are operational.**

All six acceptance tests passed against the live system:
- Render API `dep-dcqb8s0473hc73agu230` (`1c409ef`), with the SMTP variables set;
- Vercel `https://peak-web-five.vercel.app`;
- the production database at head 032.

The operator set the SMTP variables on Render and redeployed. No code changed: the transport was
already STARTTLS with certificate and hostname verification, authenticating only after the
upgrade. SMTP credentials were never read, printed or used outside the deployed service.

**Method.**
- Isolated test consultants:
  - `admin+peak236t1@`, `admin+peak236t2@` and `admin+peak236t3@peakinventorysolutions.com`, all
    delivered to the Workspace mailbox;
  - one outside-domain address under the operator's personal Gmail with a `+peak236ext` tag.
- No real consultant's account, credentials or status was touched.
- The operator typed all test passwords. They were never sent to or seen by the implementer.
- Admin actions used the operator's own Admin session.
- Every step was confirmed in the database with read-only queries. Tokens and passwords are not
  recorded here.

**Preflight (read-only, 2026-12-30T07:41Z).**
- The repository was clean at `1c409ef`; health 200.
- Head 032, 49 tables. Verifier 522/522 and 11/11, 0 at risk. Phase 50 PASS.
- Tables and grants were identical to `prod_snapshot_236_postdeploy.json` (digest `0130f946…afe5`).
- The Admin page showed no "delivery not configured" notice.

| Test | Result | Production evidence |
|---|---|---|
| A. Email delivery | **PASS** | Received headers: Render egress → `smtp.gmail.com` **with ESMTPSA**, which means authenticated and encrypted (**TLS 1.3**, `TLS_AES_256_GCM_SHA384`). From `admin@peakinventorysolutions.com`. Delivered to the Workspace inbox. To an outside domain (Gmail): **Inbox**, `dkim=pass` (`d=peakinventorysolutions.com`, `s=google`), `spf=pass`. **No DMARC record is published**, so DMARC was not evaluated. 9 messages were sent, one per issued link (5 invitations, one of them to the outside domain, and 4 resets). All 9 arrived: each was opened in a mailbox or redeemed. Every link used `https://peak-web-five.vercel.app/{activate,reset-password}#token=…`. |
| B. Password recovery | **PASS** | The public request returned the neutral 202. Exactly one email arrived; the unknown address got none and recorded only `recovery_request_unmatched` with no email stored. The link opened and the new password was set. The prior session was signed out. The old password was refused and the new one worked. Replaying the link showed "already used" (`used_link`). Database: one `password_reset` credential, outcome `completed/redeemed`, one `password_reset` session revocation, status still `active`. |
| C. Invitation and activation | **PASS** | Admin invite → Pending, then the email with the activation URL. Activation succeeded and normal sign-in followed. Replaying the link showed "already used". Status history: `pending_activation`/`invited`, then `active`/`activation_completed`. A second account activated the same way. |
| D. Password change | **PASS** | A wrong current password was refused twice (`password_change_refused`). The change succeeded: a `password_change` credential and a `password_changed` session revocation. The old password was refused and the new one worked. |
| E. Admin actions | **PASS** | Send Password Reset was emailed. Cancel pending link gave `revoked/admin_revoked`. Resend invitation replaced the earlier link (`superseded`), and cancelling the new one revoked it. Revoke Sessions signed out the live session. Suspend revoked the pending reset (`account_ineligible`) and revoked sessions; sign-in with the correct password was refused ("incorrect email or password", which does not disclose suspension). A public reset request while suspended returned the neutral 202, recorded `recovery_request_refused/suspended` and sent nothing. While suspended, the page offers no reset action. Reinstate made the account active and the correct password worked. **The link revoked by suspension stayed revoked after reinstatement.** A fourth Admin reset within the hour was refused ("Three links were already sent in the last hour") and nothing was sent. A Consultant opening `/consultants` was redirected. |
| F. Security boundaries | **PASS** | A reset token on the activation route, and an activation token on the reset route: both `invalid_link`. Revoked and used tokens: `revoked_link` / `used_link`. An unused link 60 minutes after issue: `expired_link`, recorded as `expired/expired`. The public answer was identical (body and 202) for an existing and an unknown email; response times were 0.24 s and 0.18 s, and the work runs after the response. No raw token (all 7 received), `token=` fragment or URL is stored in any of the seven account tables. Concurrent redemption and issuance were demonstrated on disposable MySQL, not production (see Validation). |

**Post-test verification (read-only, 2026-12-31T00:10Z).**
- Health 200 three times. Phase 50 PASS. Verifier 522/522 and 11/11, 0 at risk.
- Grants are identical. Same 49 tables; structure, engine and collation unchanged.
- **Every new row is accounted for:**
  - `consultants` +4: the four test accounts;
  - status changes 8, credentials 4, requests 9, outcomes 9, revocations 4;
  - events 49: 48 for the test accounts, plus the 1 unmatched event with no consultant;
  - every event actor is a test account, the Admin or none.
- **The two real consultants are byte-identical to the baseline.** No other table changed.
- All nine issued links are closed: 3 completed, 1 expired, 1 superseded, 3 Admin-cancelled,
  1 account-ineligible. **No usable link remains.**
- Test accounts remain:
  - Test One and Test Two are active.
  - Test Three and the outside-domain account are pending, with no link.
  - As the acceptance instructions required, they were not deleted (no destructive cleanup), so
    the audit trail stays complete. Suspending them later is an operator decision.

**Snapshots.** These are in the operator's private snapshot directory, files 600.

| File | Captured | File SHA-256 | Table-data digest |
|---|---|---|---|
| `prod_snapshot_236_acceptance_preflight.json` | 2026-12-30T07:41:20Z | `4dad178fd5a52c6ac92e27da9c0533e459a6b5da34f200fd721d0cc7b81c6a94` | `0130f946de1c66b89427f86146f46bb970a79cb469a4408748df811ebb1cafe5` |
| `prod_snapshot_236_acceptance.json` (**new baseline**) | 2026-12-31T00:10:02Z | `b9baff2bab6f1148d9dfd624abb9e3189aeb542773fec9db568f51ba1bb4e4eb` | `d59a4299198123ef4acd4392b2dcb857c2c7d038daf59400060c9103ea0b5765` |

**Not verified, and remaining items (none blocks closure).**
- **DMARC is not published, and the DKIM key is 1024-bit** (Google recommends 2048-bit). Both
  are accepted as they are; see "Post-closure security scope decision" below.
- **Render and Vercel logs were not inspected** (no log access). The design keeps tokens out of
  them: links carry the token after `#`, which browsers never send, and the code never logs
  messages or credentials.
- Concurrency was proven on disposable MySQL, not on the production database.
- Every test sign-in, password entry and "Show original" view was done by the operator in the
  browser and reported. The database records corroborate each one.

## Post-closure security scope decision (2026-12-30)

The operator decided the following after closure. It is an operational decision recorded here and
not a new phase. Nothing in code, DNS, credentials, infrastructure or account state changed.

1. **Phase 236 stays closed.** Password management, recovery, activation and Google Workspace
   email delivery are validated in production (see the acceptance record above).
2. **The 1024-bit DKIM key is kept.** The domain registrar's DNS interface cannot hold a 2048-bit
   DKIM record. Peak will not move DNS providers or build workarounds for this alone.
3. **DMARC is deferred.** Peak's small-scale, consultant-facing email use does not justify the
   work for now. Reconsider it only if there are delivery problems, a spoofing incident, or a
   material operational requirement.
4. **No Phase 237 email-security hardening project.** The proposed project is not started.
5. **The Phase 236 safeguards stay in force:** password hashing, expiring single-use recovery
   links, session revocation, account-status enforcement and the audit trail.
6. **Proportionate engineering.** Future work prefers simplicity, reuse and targeted mitigation of
   real risks over speculative enterprise-scale security infrastructure. This principle is
   recorded in [`OPERATING_MODEL.md`](OPERATING_MODEL.md) (guiding principle 7).
