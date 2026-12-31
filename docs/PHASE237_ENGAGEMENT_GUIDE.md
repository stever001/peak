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

- The web deploys to Vercel from `main`.
- The API change (two read-only routes and the AL55 rendering) needs a manual Render deploy,
  because Auto-Deploy is off.
- Until the API is deployed, the overview hides its guide card and the guide pages cannot load.
- No migration, grant, environment or dependency change.

Production acceptance is **not** claimed. The guide has not yet been exercised against production
data, and phases 217–234 still await first production use.
