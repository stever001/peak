# Phase 235: Consultant Navigation and Workspace Usability

Back to [`PHASE_INDEX.md`](PHASE_INDEX.md). Baseline `cc7eb8d` (Phase 234 closed in production).

**Status: IMPLEMENTED (local), awaiting independent evaluation.** Frontend only: no API change, no
migration, no grant change, no new dependency. The verifier pin stays at 031.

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
    is then kept in this tab's JavaScript memory only (a module-level map, never localStorage,
    sessionStorage, cookies or IndexedDB). Returning to the question restores it, marked "Unsaved
    answer restored from earlier in this visit", with Discard. A reload or tab close clears it, and
    both of those ask first.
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

## Limitations

- **Back may still leave in some cases.** Where the browser does not let the page cancel a Back
  (Navigation API absent, or no user interaction since the last cancelled attempt), the move happens.
  The unsaved answer is not lost: it is restored on return in the same tab. It is lost only if the
  tab is then closed or reloaded, and both of those ask first. Engines that support the Navigation
  API can cancel; other browsers rely on the restore.
- **Deferred: concurrent contact editing.** Adding a key contact reads the client's list and writes
  it back, so two contacts added at the same moment may lose one. The full client form already
  behaved this way. A safe fix needs an API change (an append endpoint or a version check), which
  is out of this phase's scope.
- **Some forms still reset after a refused save.** Other uncontrolled forms behave as before: React
  resets them after a refused save. Only the interview answer was made controlled.
