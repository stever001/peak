# Phase 237: Engagement Guide

Baseline `c0c0300` (post-Phase 236 scope decision). No migration. The number 237 was never used
by the email-security hardening proposal, which was declined on 2026-12-30.

The guide explains and shows the existing workflow. It does not replace or redefine it.

## Outcome

One Peak Engagement Guide, built from a single content source (`peak/workspace/method_guide.py`).
It has three parts:

1. **Guide** (`/guide`, in the main navigation). An educational guide that needs no engagement:
   - the introduction and lifecycle;
   - each stage's purpose, activities, inputs, outputs, completion and next steps, in expandable
     sections;
   - review and approval;
   - the six report-readiness answers;
   - a checklist;
   - practising with a training engagement.
2. **Printable guide** (`/print/guide`).
   - Printed or saved to PDF from the browser, formatted for US Letter.
   - Page numbers ("Page N of M"); no navigation or other screen elements.
   - `?engagement=ID` adds an optional progress snapshot. It is labelled as a point-in-time record
     with the UTC date and time, and shows names and statuses only: no record ids, links or
     sign-in details.
3. **Engagement navigator** (`/engagements/{id}/guide`, in the engagement navigation). It shows:
   - the client, the engagement, and whether it is Internal Test or real client work;
   - the current stage and the status of each stage;
   - what is done, what is outstanding, blocked steps and their reasons;
   - the recommended next step;
   - progress (stages to the Final Report, and follow-on stages);
   - links to the existing screens.

   The engagement overview shows the same next step with a **Continue** button.

## Readiness is six separate answers

For the Final Report the navigator answers six questions separately:

1. **Work completion.** What is unfinished. This is guidance only; Peak has no work minimum.
2. **Assessment readiness.** What the draft holds: evidence-backed findings, observations and
   recommendations.
3. **Report preparation.** Whether a release package can be prepared now.
4. **Approval.** What approval is outstanding, and who must give it.
5. **Authorization to release.** Granted only when both approvals are recorded on the same
   package.
6. **Release.** Whether it has actually been released.

A stage whose state cannot be read shows **Not available**. It is never shown as complete.

## How it stays consistent

- **Derived on every read.** `peak/workspace/engagement_guide.py` computes the guide from the same
  records and read functions the existing pages use:
  - discovery;
  - the assessment and Lead-review eligibility;
  - the Final Report review and package chain;
  - the roadmap, phases and proposals.

  It stores nothing. It has no new table, flag, status or migration, and reading it writes no row
  (the harness checks this).
- **Never a gate.** Progress counts stages of work. Every approval, authorization and release
  check stays in the existing endpoints. The harness confirms that a release before approval is
  still refused while the guide is in use.
- **Restated chain.** The package steps restate the existing rules:
  - Lead approval by the assigned consultant;
  - Final Approver designation;
  - final approval by a different person, except on internal_test (AL52);
  - release by either approver.

  A step that is waiting for someone else shows as **Pending approval**, not as missing work.
- **No invented requirements.** The North Star, interviews, observations and Lead reviews of every
  observation are described as recommended, not as conditions of the report.

## Training (Phase 215 classification reused)

The `internal_test` classification is reused, with no new mode.

- The navigator and guide show a training panel and the label.
- **AL55**: Final Report and proposal files rendered for an internal_test engagement carry
  **INTERNAL TEST — NOT FOR CLIENT USE**. This covers the release-package web and DOCX files and
  the draft DOCX:
  - a banner at the top;
  - the label in the footer;
  - an `internal-test-` file name prefix.
- Real-client renditions are byte-identical to before. The harness compares the labelled file,
  minus its banner and footer label, with the unlabelled renderer.
- The label is not an internal marker, so the client-presentation check still passes and approval
  and release are unchanged.

## API

Both routes are read-only and need a signed-in consultant.

- `GET /method-guide` returns the guide content.
- `GET /engagements/{id}/guide` returns the derived navigator for an engagement the consultant can
  read. If the assessment or review cannot be read, those stages show Not available.

## Accessibility

- Statuses are shown with a symbol and words, never colour alone:
  - ✓ Complete;
  - ◐ In progress;
  - ○ Not started;
  - ✕ Blocked;
  - ⧗ Pending approval;
  - ? Not available.
- Headings are labelled. Expandable sections use native `<details>`.
- Progress uses a native `<progress>` with a text equivalent.
- The print button is hidden in print.

## Validation

`make validate-phase237` runs `tests/validate_phase237_engagement_guide.py` on temporary SQLite
only. It makes 56 checks:

- the content;
- the pure status logic;
- access;
- intake, observations and Lead review;
- the Final Report chain, including approval, release and a later change to the draft;
- training labels and real-client byte identity;
- proposals;
- edges: no Lead, and a retired engagement;
- no writes;
- static checks: every produced link is a real page, the print page sits outside the workspace
  layout, and navigation.

Affected harnesses still pass: 209, 213, 215, 228 and 232. Web lint and build are clean on Node 24.

Both print variants were rendered locally to PDF on US Letter: 9 pages for the guide, 13 with a
snapshot. Page numbers were present; the snapshot carried its point-in-time label and showed no
ids.

## Deployment

- Implementation commit `aca4e65`.
- Vercel production deployed it (`success`).
- The operator deployed it manually to Render on 2026-12-31 as `dep-dcr1163tqb8s7381vhag` (LIVE).
- No migration, grant, environment or dependency change.

## Production acceptance (2026-12-31): CLOSED

### Preflight (read-only)

- Health 200 three times. The new API routes answer 401 without a session. The Vercel guide
  pages redirect to sign-in.
- Phase 50 PASS. Head 032, 49 tables. Verifier 522/522 and 11/11, 0 at risk.
- Grants are identical to `prod_snapshot_236_acceptance.json`.
- Three account rows differed from that baseline: an Administrator's password reset for an
  existing consultant at 05:45 UTC, which is ordinary use and unrelated to this phase. They are
  accepted.

### Training run

The run used the isolated test account **Phase236 Test One**, an ordinary Consultant (not an
Administrator), signed in by the operator, with fictional data only.

1. Read the general guide and opened a stage. Opened the printable guide.
2. Created an internal test client, "Fictional Fasteners Co (Phase 237 training)", and an
   engagement, "Receiving accuracy practice (Phase 237)". Test One became Lead automatically. The
   overview card read "1 of 7 … Next: Set the North Star".
3. Followed each recommended step from the navigator:
   - set the North Star (2 of 7);
   - started an interview, answered two questions, then used Save & exit. Interviews showed
     ◐ In progress with "Complete the unfinished interview with Pat Fictional";
   - resumed and completed the interview (3 of 7);
   - recorded two observations (4 of 7). Lead review showed ◐, 2 unreviewed;
   - as Lead, approved one observation at medium reliability (5 of 7, 1 recommendation) and
     declined the other;
   - prepared release package 1 (6 of 7). Approval read "can be reviewed"; Authorization read
     "✕ Not granted";
   - gave the Lead approval (web reviewed). The guide then read "Lead approval: recorded; Final
     Approver: not designated", and the next step was Designate;
   - designated self as Final Approver (AL52) and gave the final approval (DOCX reviewed).
     Authorization read "✓ Both approvals are recorded"; Release read "✕ Not released";
   - released (7 of 7). Release read "✓ Package 1 is released".
4. **Gates.** The **Release** button appeared only after both approvals. The guide never offered a
   release earlier.
5. **Training labels (AL55).** Checked inside the signed-in browser, with nothing saved to disk:
   - the package web page has the banner and the footer label, and no internal IDs;
   - the package DOCX and the draft DOCX each have the label in the document and in the footer;
   - both DOCX file names start with `internal-test-`.
6. **Dated progress snapshot and standard guide.** The operator saved both to PDF from production
   with the browser's print dialog:
   - both are US Letter (612 × 792 pt): 13 pages with the snapshot, 9 without;
   - footers read "Page N of M";
   - there is no navigation;
   - the snapshot reads "Point-in-time record generated December 31, 2026 at 8:55 AM UTC" and
     carries the training label;
   - the text of both PDFs contains no internal IDs.

### No writes from guide views

A read-only snapshot was taken, then the guide, the printable guide (with and without a snapshot)
and the overview were opened six times as Test One, then a second snapshot was taken. **No table
changed.**

### Rows created, all belonging to the training engagement

The engagement is `internal_test`, with no real client data, not client-accessible and not
capsule-authorized. Every change from the preflight is one of these:

- 1 client and 1 engagement;
- 1 interview with 3 answers;
- 2 observations and 2 Lead reviews;
- 1 artifact, 1 version, 1 package and 2 renditions;
- 2 approvals, 1 designation and 1 release.

No other table changed.

Real-client report files are unaffected. Stored renditions are never re-rendered, and the
harness proves byte identity for new real-client files.

### Post-test checks

Health 200 three times. Phase 50 PASS. Verifier 522/522 and 11/11, 0 at risk. Grants unchanged.

### Snapshots

These are in the operator's private snapshot directory, files 600.

| File | Captured (UTC) | File sha256 | Table-data digest |
|---|---|---|---|
| `prod_snapshot_237_preflight.json` | 2026-12-31T08:25:48Z | `f0306d4d20801798bbfba86c7264a7e5689414e686b1b605cf9d57a9541ec262` | `7ec770cabd113ce044e16224ce0c633eb93f14cb0a5593403bc8a7964ba74320` |
| `prod_snapshot_237_acceptance.json` (**new baseline**) | 2026-12-31T08:51:30Z | `08c5a561a7094e3909fc1ee90e234e3e4e373a0f40fe9abc30766ec7032383d0` | `085364ec54be621f19d4241229d938e8a85a6de0d940d34bb8263bd834267644` |

The training client and engagement are kept as practice records. An Administrator can retire
them (AL53).

### Usability issues found (not gating; for a later change)

1. The Work completion text joins sentences with a stray semicolon, for example
   "No interview yet.;".
2. After both approvals, Approval still reads "Package 1 can be reviewed". It should say that no
   approval is outstanding.
3. After release, the recommended next step falls back to "Add a key contact" under Engagement
   setup, without "(optional)". It should say the path to the report is complete and point to
   the optional follow-on work.
4. The printed progress bar needs the browser's "Background graphics" option. The text
   equivalent above it always prints.

## Post-closure usability corrections (2026-12-31)

These correct issues 1–3 above. This is not a new phase, and Phase 237 stays closed. Issue 4 is
unchanged.

1. **Punctuation.** The work-completion text is now composed once in the calculation by
   `_sentences`: each item ends with one full stop, and items are separated by a space. The web
   page previously joined items with "; ", which produced "No interview yet.;". The open items
   themselves are unchanged.
2. **Approval wording.** The Approval answer now restates the latest package's recorded
   approvals, with a symbol and words:
   - "Package N is awaiting the Lead approval."
   - "The Lead approval is recorded …; the final approval is outstanding."
   - "Both approvals are recorded for package N: the Lead approval by … and the final approval
     by …."
   - "Package N was rejected."

   It reads the existing package chain only. The `ready` flag and all approval rules are
   unchanged.
3. **After release.** A new derived field, `report_complete`, is true when the Final Report stage
   is complete: released, and the draft still matches.
   - The navigator then says "The Final Report workflow is complete", links to the released
     report, and offers optional follow-on work as an "Optional next step", labelled
     "(optional)". It never offers an earlier optional intake step.
   - The overview card and the printed snapshot say the report is released.
   - Required steps, including approvals still waiting on someone, still come first.
   - The seven-stage completion count is unchanged.

**Validation.**
- `make validate-phase237`: 61 checks, adding 5 targeted ones; all pass.
- The Phase 209, 213, 215, 228 and 232 harnesses pass.
- Web lint, typecheck and build are clean.
- Full `make validate` passes.

The web reads each new field with a fallback, so it works before and after the API deploy.

### Production verification of the corrections (2026-12-31)

**Deployment.** Commit `9a66950baeec403275f593ddb83c583580eabc34`.
- Vercel: success.
- Render `peak-consultant-api`: manual deploy `dep-dcra6okipgvc73dqrtmg`, LIVE at
  18:48:50 UTC.
- No migration and no environment change.

**Method.** The check was read-only. It used the ordinary Consultant account Phase236 Test One,
signed in by the operator, on the released training engagement `eng_3558bfdee8abfcaa`. No
engagement was created, and the released report was not changed or re-released.

| Check | Result |
|---|---|
| API health | 200, twice |
| Guide endpoint signed out | 401 |
| Stray punctuation, guide and printed snapshot | None: no ".;" and no doubled full stop. Live, "No open work in interviews, reviews or recommendations." The harness covers the case with open items. |
| Approval stage | "✓ Both approvals are recorded for package 1: the Lead approval by Phase236 Test One and the final approval by Phase236 Test One." No "can be reviewed" anywhere. |
| Completion statement | "✓ The Final Report workflow is complete: the report is released. Everything after this is optional." |
| Released report | "Open the released report" links to `/engagements/eng_3558bfdee8abfcaa/final-report`. That page shows Package 1 as Released, with both approvals and the release recorded. |
| Optional follow-on | "Optional next step · Roadmap: Add a roadmap item (optional)". There is no "Recommended next step", and no earlier intake step is offered. |
| Overview | "7 of 7 stages to the Final Report complete · Final Report released"; Next: "Add a roadmap item (optional)" |
| Printed snapshot | "Current stage: All stages to the Final Report are complete"; "Final Report: Released; the Final Report workflow is complete"; next step marked optional |
| Seven-stage count | 7 of 7; follow-on 0 of 3 |
| Gates | The guide only reads. Tables were identical before and after the guide views. The harness confirms release is still refused before both approvals. |

**Post-checks.**
- Migration head is 032, with 49 tables.
- Phase 50 gate: PASS.
- Governed-schema verifier: 522/522 columns and 11/11 boundaries, 0 at risk.
- The 11 runtime grants are byte-identical before and after.

**Account activity since the acceptance baseline (not from this check).** At 18:17 UTC an
Administrator started a password reset for one consultant account, and at 18:20 that account set
a new password by redeeming the link. This added rows to the account-event, credential,
recovery-request, recovery-outcome and session-revocation tables. It is not the training
engagement's consultant. No engagement, report or real-client table changed.

**Snapshot.**

| File | Captured (UTC) | File sha256 | Table-data digest |
|---|---|---|---|
| `prod_snapshot_237_guide_fixes.json` (**new baseline**) | 2026-12-31T18:53:16Z | `c100f11494f76f23eaa53857ee0ec6e9fa05f5586757e997ccf8ab2a94c6a813` | `3981466051b42fbd93dc67e40aeba390f3ae091df61e0bf7469563c51c105a54` |

All three corrections are verified in production. Phase 237 stays closed.
