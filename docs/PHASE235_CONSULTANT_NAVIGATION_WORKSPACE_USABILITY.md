# Phase 235: Consultant Navigation and Workspace Usability

Back to [`PHASE_INDEX.md`](PHASE_INDEX.md). Baseline `cc7eb8d` (Phase 234 closed in production).

**Status: CLOSED in production (2026-12-17).** Frontend only: no API change, no migration, no grant
change, no new dependency. The verifier pin stays at 031. Commits: `bc2ced6` (implementation),
`2b341cd` (unfinished-answer protection), `ad038cd` (draft isolation). All three were deployed
automatically to Vercel. No Render deploy: the API stays at `dd351d9`. See
[Production record](#production-record).

## Outcome

Peak is now a nonlinear consultant workspace. Every engagement page carries one persistent
engagement navigation bar. Consultants move between engagement activities in any order. Interviews
can be left unfinished, several can be open at once, and any of them can be resumed. Navigation never
depends on whether an activity is complete. Lifecycle, review, approval, release and authorization
rules are unchanged.

## Engagement navigation

- **Where.** A sticky horizontal bar at the top of the content area. It sits below the phone top bar
  (`top-16`) and at the top on tablet and desktop. The global sidebar and phone tab bar are kept.
  The global "Engagements" item is now also selected on `/interviews`, `/phases` and `/observations`.
- **What it shows.** The client and engagement, each linked. The sections are Overview, Contacts,
  Interviews, Observations, Assessment, Roadmap, Proposals, Work plans and Reports. Badges show
  unfinished interviews (in progress) and unfinished phases (not completed). A Quick actions menu
  holds Add key contact, Start new interview, Record observation and Add supplemental question. The
  tab row scrolls sideways on narrow screens and keeps the selected tab in view.
- **Coverage.** `engagements/[id]/layout.tsx` covers every `/engagements/{id}/…` page, where the path
  selects the section. Small layouts for `/interviews/[id]`, `/observations/[id]` and `/phases/[id]`
  (setup, work plan, tasks, record) resolve the engagement and name the section. Supplemental
  question (`/questions/new?engagement=`) and engagement-scoped client edit
  (`/clients/{id}/edit?engagement=`) render it in the page.
- **New section pages** reuse existing components:
  - `contacts`: main contact, key contacts and an inline add form.
  - `interviews`: unfinished first, then completed.
  - `observations`: record form, low-hanging fruit and all observations.
  - `work-plans`: the existing `WorkPlanSection`.
- **Overview** keeps the engagement details and North Star. It adds **Continue where you left off**,
  listing unfinished interviews and phases. Discovery and work plans moved to their sections.
- **Redundant links removed.** The "← engagement" back links and the overview's Assessment, Final
  report and Proposals buttons are gone, as are cross-buttons between Assessment and Reports. In-section
  back links stay (proposal → proposals, task → phase, phase → work plans). Old `#discovery` and
  `#work-plans` anchors were repointed.

## Contacts

Key contacts are the client's existing `key_personnel`, the list the interview start form already
offers. **Add key contact** (`addKeyContact`) reads the client and appends the person. It saves through
the existing `PATCH /clients/{id}` with only `key_personnel`, so server validation (names, email, the
25-person limit) applies unchanged.

From **Start interview**, "Add a key contact first" opens Contacts with a `return_to`. Saving returns
to Start interview, where the new person can be chosen. **Edit contacts** opens the full client form
with the engagement navigation and returns to the engagement's Contacts. Return paths accept only
`/engagements/…`.

## Nonlinear interviews

- **Save & exit**, a new `intent=exit` on the existing `saveAnswer`, saves the current answer only if
  it changed. It then goes to the engagement's Interviews, and the interview stays unfinished.
- **Unsaved-answer protection.** The answer is controlled state, so a refused save keeps what was
  entered. While the answer differs from the saved one, four things ask first ("This answer has not
  been saved. Leave without saving it?"):
  - any link (navigation, question list, Review all);
  - any other form (e.g. Complete interview);
  - browser Back or Forward inside the app;
  - tab close or reload (`beforeunload`).

  Save, Save & next, Back and Save & exit save first, so they do not ask. Nothing goes into browser
  storage. Whitespace-only differences do not count as unsaved.
- **Browser Back and Forward (evaluation correction).** These use the Navigation API's cancelable
  `navigate` event. Only `traverse` moves are intercepted; the app's own navigations are left alone.
  - The handler runs before Next's `popstate` handler. A cancelled move never reaches the router, and
    no history entry is added. There is no dummy-entry trap.
  - Next reloads the page on history entries it did not create, so the pushState trap is unsuitable
    here and was not used.
  - Browsers allow cancelling only with recent user interaction, which prevents back-button trapping.
    Where that does not hold, or the Navigation API is absent, the move happens. The unsaved answer
    is then kept as a temporary draft (below).
- **Temporary drafts** (`web/lib/interview-drafts.ts`):
  - **Where they live.** In this browser tab's JavaScript memory only: never localStorage,
    sessionStorage, cookies or IndexedDB, and never sent anywhere. On the server, reads are empty and
    nothing is written.
  - **Scope.** Each draft belongs to the signed-in consultant, the interview and the question. If a
    different consultant uses the tab, every draft is dropped before anything is read.
  - **Cleared** when the consultant signs out (either Sign out button) and whenever the sign-in page
    is shown, for example after an expired session.
  - **Never silently over a newer answer.** Each draft records the saved answer it was written over.
    - If the saved answer is unchanged on return, the draft is restored, marked "Unsaved answer
      restored from earlier in this visit", with Discard.
    - If an answer was saved since, the saved answer is shown. A notice offers "Use my unsaved
      answer" or "Keep the saved answer", and the draft is kept until the consultant chooses.
  - **Lifetime.** A draft lasts until it is saved, discarded, signed out, or the tab is reloaded or
    closed. **A draft kept after leaving an interview is lost if the tab is then closed or
    reloaded.** The close/reload warning applies only while the interview page itself is open.
    Drafts are never shared between tabs or devices.
- **While a save is pending.** The answer controls are read-only (`fieldset disabled`) and every save
  button is disabled. The guard stays active with "This answer is still being saved. Leave before the
  save finishes?".
- **If the save fails.** The refusal is shown, the answer stays on screen and editable, it is still
  marked unsaved, and leaving still asks.
- **Status.** Interviews show **Unfinished** or **Completed**. Completion is still only the explicit
  "Complete interview" act. Resume opens the first unanswered question. Review all shows saved
  answers.
- `apiGet` is now memoized per request with React `cache`, so the navigation and the page read the
  same API path once.

## Governance preserved

The phase uses no new endpoint, table, migration, grant or allowlist action. Assessment, the Peak
Method, proposal calculations and issued artifacts are untouched. Every write goes through an
existing endpoint and its existing checks. The navigation reads only (engagement, discovery,
phases) and gates nothing.

## Factory potential (documented only; nothing extracted)

Candidate Factory capability: **Contextual Workspace Navigation and Work Continuity**.

| Generic pattern | Where it lives now | Peak-specific (stays outside) |
|---|---|---|
| Persistent contextual navigation with active context | `components/context-nav.tsx` (`ContextNav`): no Peak routes, terms or rules | `components/engagement-nav.tsx`: section list, routes, labels |
| Configurable sections, path or explicit selection | `ContextNavSection` (`href`, `match`, `exact`) plus the `active` prop | Section keys `EngagementSection` |
| Unfinished counts | `unfinished` on a section | What counts as unfinished: in-progress sessions, non-completed phases |
| Context quick actions | `actions` prop: a menu of links | The four Peak actions and their target forms |
| Concurrent unfinished work, suspend and resume | Server-persisted state plus resume at the first open step | Interview sessions, `saveAnswer` intents |
| Unsaved-input protection | `useUnsavedGuard` in `answer-step-form.tsx` (generic logic, local to Peak for now) | The answer form |
| Navigation independent of completion | Bar renders for every page regardless of status | Governance rules remain in the API |

**Recommendations for later registration (not authorized here):**

1. Move `useUnsavedGuard` into its own module.
2. Register `ContextNav` and the guard as one capability, with the section and action contract above.
3. Check portability in a second vertical before extracting a template.

No Factory repository change, template or runtime dependency was made.

## Validation

- Web type-check, lint and production build pass.
- A local run used a temporary SQLite database in the session scratchpad, with synthetic data on
  loopback only.
  - Every engagement route, including the nested ones, rendered the navigation for the right
    engagement with the right section selected.
  - A key contact was added from Start interview, the form returned, and the contact was offered.
  - Interview A was answered, blocked from leaving and from Complete while unsaved, and saved with
    Save & exit.
  - Interview B was started while A was unfinished and left from the navigation without a prompt.
  - A was resumed from the overview at its first unanswered question with its saved answer intact.
  - Client edit returned to Contacts.
  - Desktop sticky behaviour was checked, and a 390 px phone viewport was emulated in an iframe.
  - Not exercised in the browser: the native `beforeunload` dialog (checked in code only).
- Four older validators checked strings on the engagement overview that moved to the new section
  pages or the navigation (Phase 218, 219, 221, 230). They now point at the new locations with the
  same intent.

### Correction validation (after evaluation)

A local run used temporary SQLite, synthetic data and loopback only. The test API held answer saves
for 3 s; that hold is test-harness only. The browser was Chrome 158.

- **Back cancelled.** A browser Back with an unsaved answer was cancelled after the confirm. The
  page, URL and answer were unchanged.
- **Back not cancellable.** A second Back with no further interaction could not be cancelled, which
  is the browser's anti-trapping rule. Returning restored the answer with the "restored" notice.
- **Pending save.** The controls and save buttons were disabled with "Saving…". A link click during
  the save asked "still being saved" and stayed. The save then completed.
- **Refused save.** The interview was closed server-side, so the save was refused with "This
  interview is completed and read-only." The answer was kept and editable, still marked unsaved, and
  leaving asked first.
- **Tab-level protection.** Address-bar navigation with an unsaved answer was blocked by the
  browser's "Leave site?" dialog.
- **Successful saves.** Save, Save & next and Save & exit worked unchanged and asked nothing. A saved
  question shows no stale draft.

### Draft isolation validation (second evaluation correction)

This used the same local setup (temporary SQLite, synthetic data, loopback), with two consultants.

- **Newer answer saved.** Lee left Q1 with a draft. A different Q1 answer was then saved through the
  API. On return, the newer saved answer was shown with the choice notice, and the draft was not
  applied. "Use my unsaved answer" applied it (marked unsaved, guarded), and Discard returned to the
  saved answer.
- **Sign-out clears drafts.** Lee left Q3 with a draft, and it was restored on return. Lee left
  again, keeping the draft, and signed out. Kim then signed in **in the same tab and JavaScript
  context**, confirmed by a marker that survived. On the same question Kim saw an empty answer and
  no notice.
- **Saving unchanged.** Save, Save & next and Save & exit worked as before and asked nothing. Leaving
  with an unsaved answer still asked.

## Limitations

- **Back may still leave in some cases.** Where the browser does not let the page cancel a Back
  (Navigation API absent, or no user interaction since the last cancelled attempt), the move happens.
  The answer is kept as a temporary draft and offered on return in the same tab.
- **Temporary drafts are temporary.** A draft kept after leaving an interview is lost, without a
  warning, if the tab is then closed or reloaded from another page. Signing out also discards it, by
  design. Drafts are per tab and per device.
- **Deferred: concurrent contact editing.** Adding a key contact reads the client's list and writes
  it back, so two contacts added at the same moment may lose one. The full client form already
  behaved this way. A safe fix needs an API change (an append endpoint or a version check), which
  is out of this phase's scope.
- **Some forms still reset after a refused save.** Other uncontrolled forms behave as before: React
  resets them after a refused save. Only the interview answer was made controlled.

## Production record

This is a frontend-only release. The only deployments were the automatic Vercel production
deployments of the pushed commits. No migration, Render deploy, verifier-pin change or grant change
was needed, and none was made. No production record was created, changed or removed by this phase
or its checks.

**Deployments.**
- The Vercel production deployments of `bc2ced6`, `2b341cd` and `ad038cd` all reported `success`.
  The last of these finished 2026-12-17T09:02:17Z.
- Render API `dd351d9` (`dep-dcf2mb3l550s73fopt2g`) was independently confirmed live by the
  evaluator. Every commit carried `[skip render]`, and Auto-Deploy is off.

**Read-only checks (2026-12-17).**
- `/healthz` returned 200 on three consecutive requests, and the web `/login` page returned 200.
- Logged-out API routes returned 401, as recorded for Phase 234.
- Head `031`, 43 base tables. Verifier 496/496 and 11/11, 0 at risk. Phase 50 PASS.
- Grants are identical to the Phase 234 post-deploy snapshot, comparing with the grantee shown as a
  placeholder, as that snapshot stores it.
- The `proposal_drafts` and `roadmap_items` structures, and every table's engine, collation and
  creation time, are identical to that snapshot.
- Authenticated smoke check: read-only page loads through an existing consultant session. All nine
  sections and one interview page returned 200, with the bar, the correct selected section and
  engagement-scoped tabs.

**Production baseline difference (accepted as ordinary application use).** The database is **not**
identical to the Phase 234 post-deploy snapshot (2026-12-13T05:24:19Z). Ten tables grew:

| Table | Rows then → now | Rows with `created_at` after the snapshot |
|---|---|---|
| `consultants` | 1 → 2 | 1, at 2026-12-13 23:11:02 |
| `clients` | 4 → 5 | 1, at 2026-12-14 03:14:03 |
| `engagements` | 5 → 6 | 1, at 2026-12-14 03:17:01 |
| `discovery_sessions` | 1 → 2 | 1, at 2026-12-14 03:17:49 |
| `discovery_answers` | 8 → 46 | 38, from 2026-12-14 03:20:11 to 03:34:40 |
| `discovery_observations` | 4 → 5 | 1, at 2026-12-14 03:35:56 |
| `artifacts` | 2 → 3 | 1, at 2026-12-14 03:36:12 |
| `artifact_versions` | 2 → 3 | 1, at 2026-12-14 03:36:12 |
| `artifact_release_packages` | 2 → 3 | 1, at 2026-12-14 03:36:12 |
| `artifact_renditions` | 4 → 6 | 2, at 2026-12-14 03:36:12 |

What the evidence supports:
- In every one of those tables, the rows dated after the snapshot account exactly for the growth.
- The other 33 tables match the snapshot's counts and checksums.
- The latest value in any of the 93 date-time columns is 2026-12-14 03:36:12. That is before the
  Phase 235 work began, and before any Phase 235 deployment.
- The records came from ordinary use of the application, and they are kept unchanged.

What the evidence does not prove:
- Whole-table checksums and application timestamps cannot conclusively prove that no other write
  happened in between, or that the earlier rows in those ten tables are untouched. Timestamps are
  written by the application.

**New operational baseline.** This read-only snapshot is kept outside Git, in the operator's private
snapshot directory (file 600). It uses the Phase 230 format, with the grantee as a placeholder. It becomes
the comparison baseline for the next phase.

| File | Captured | File SHA-256 | Table-data digest |
|---|---|---|---|
| `prod_snapshot_235_postdeploy.json` (head 031, 43 tables, repo `ad038cd`) | 2026-12-17T09:05:07Z | `dfe925346dab339b03265b5db03555a22e1b4b22ca5eaf7527ca5829ac0a8ce3` | `fd1b1cf8de01b8a50ee6494d618ee5235cad798fd20e7b4fcc7ee383b2d33b26` |

The table-data digest is the SHA-256 of the sorted per-table counts and checksums, the same
definition as earlier snapshots. Recomputed by that definition, the Phase 234 post-deploy digest is
still `64218bfe…32cc`.

**Carried forward.**
- Concurrent contact editing stays deferred; see Limitations.
- The Factory nomination stays in place: Contextual Workspace Navigation and Work Continuity.
