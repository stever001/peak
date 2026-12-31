"""The Peak Engagement Guide's content: one approved description of the Peak Method (Phase 237).

**The single source of the guide's wording.** The on-screen guide, the printable guide and the
engagement navigator all read :data:`METHOD_GUIDE` (``GET /method-guide``); the navigator adds only
live status computed from records (:mod:`peak.workspace.engagement_guide`). Nothing here is a rule:
the rules live where they always have, and this text describes them. If a rule changes, this text
must change with it; ``tests/validate_phase237_engagement_guide.py`` pins the statements that
restate a rule.

Consultant-facing language only: no record, table, route or phase identifiers.
"""

from __future__ import annotations

from peak.reports.release_presentation import TRAINING_LABEL  # noqa: F401  (re-exported)

GUIDE_VERSION = "2026-12-30"

#: The stages in working order. ``group`` separates the path to the Final Report from follow-on work.
METHOD_STAGES = [
    {
        "key": "setup", "name": "Engagement setup", "group": "assessment",
        "purpose": "Every engagement belongs to one client and has a Lead Consultant, who is "
                   "accountable for its reviews and gives the first approval of its report and "
                   "proposals.",
        "activities": ["Add the client, or choose an existing one.",
                       "Create the engagement with a clear name and objective.",
                       "Confirm who the Lead Consultant is.",
                       "Record the client's key contacts."],
        "inputs": ["The client's name and address", "The engagement objective",
                   "Names and roles of the people you will work with"],
        "outputs": ["A client record", "An engagement with a Lead Consultant",
                    "A list of key contacts"],
        "completion": "Complete when the engagement has a Lead Consultant. The objective and key "
                      "contacts are recommended but optional. Only an Administrator can assign or "
                      "change the Lead, except that a consultant who creates a training "
                      "engagement becomes its Lead automatically.",
        "next_steps": "Set the North Star, then start interviewing.",
    },
    {
        "key": "north_star", "name": "North Star", "group": "assessment",
        "purpose": "The North Star states the outcome the client most wants. It keeps the work "
                   "focused and opens the Final Report.",
        "activities": ["Agree the North Star with the client's sponsor.",
                       "Record it, with any context, on the engagement overview."],
        "inputs": ["The sponsor's view of success", "The engagement objective"],
        "outputs": ["A recorded North Star"],
        "completion": "Complete when a North Star is recorded. It is not required for a report; "
                      "without one the report says it was not recorded.",
        "next_steps": "Interview the client's people.",
    },
    {
        "key": "interviews", "name": "Interviews", "group": "assessment",
        "purpose": "Interviews gather how the business really works, using the Peak Method "
                   "questions and any questions you add for this engagement.",
        "activities": ["Start an interview with a key contact or another interviewee.",
                       "Work through the questions; skip any that do not apply.",
                       "Use Save & exit to stop and resume later.",
                       "Complete the interview when you have finished."],
        "inputs": ["Interviewees and their roles", "The Peak Method question set",
                   "Any supplemental questions for this client"],
        "outputs": ["Recorded answers for each interviewee"],
        "completion": "An interview is complete when you mark it complete. Unfinished interviews "
                      "stay listed under Continue where you left off. Interviews are part of the "
                      "method but are not a condition of the report.",
        "next_steps": "Record observations from what you heard.",
    },
    {
        "key": "observations", "name": "Observations", "group": "assessment",
        "purpose": "Observations capture what you saw or heard, in your own words. They are "
                   "consultant working material, not evidence.",
        "activities": ["Record each observation separately and plainly.",
                       "Say what it is based on: what you observed, were told, or read.",
                       "Flag quick wins as low-hanging fruit, with effort and value."],
        "inputs": ["Interview answers", "Site visits and walkthroughs", "Documents you reviewed"],
        "outputs": ["A set of recorded observations"],
        "completion": "There is no fixed number. The report shows every observation recorded so "
                      "far under consultant working material.",
        "next_steps": "Ask the Lead Consultant to review the observations that should support a "
                      "recommendation.",
    },
    {
        "key": "lead_review", "name": "Lead review", "group": "assessment",
        "purpose": "An observation can support a recommendation only when the Lead Consultant has "
                   "reviewed it exactly as worded and approved it at a stated reliability.",
        "activities": ["The Lead opens an observation and reads it as written.",
                       "The Lead approves it for internal reliance, with a reliability of low, "
                       "medium or high, or declines it."],
        "inputs": ["Recorded observations"],
        "outputs": ["Approved or declined observations"],
        "completion": "Each observation the Lead approves becomes eligible to support a "
                      "recommendation. Editing an observation afterwards takes it out of use "
                      "until the Lead reviews it again. Reviewing every observation is not "
                      "required.",
        "next_steps": "Open the Assessment to see the recommendations the approved observations "
                      "support.",
    },
    {
        "key": "recommendations", "name": "Assessment and recommendations", "group": "assessment",
        "purpose": "The assessment brings together findings, discovery material and "
                   "recommendations. Each eligible finding has exactly one recommendation.",
        "activities": ["Read the assessment.",
                       "Optionally rewrite a recommendation in your own words."],
        "inputs": ["Lead-approved observations", "Reviewed evidence, where it exists"],
        "outputs": ["Findings and their recommendations"],
        "completion": "A recommendation appears automatically for each eligible finding. A "
                      "rewritten recommendation stops being used if the finding behind it "
                      "changes, until someone writes it again.",
        "next_steps": "Prepare the Final Report for review.",
    },
    {
        "key": "final_report", "name": "Final Report", "group": "assessment",
        "purpose": "The Final Report presents the assessment to the client. It is released only "
                   "after two approvals of the exact files the client will receive.",
        "activities": ["Read the live draft.",
                       "Prepare a release package: this fixes the content and creates the web "
                       "page and Word document.",
                       "The Lead Consultant reviews the files and approves or rejects them.",
                       "The Lead designates a Final Approver, who approves or rejects.",
                       "Either approver releases the package."],
        "inputs": ["The assessment, as recorded"],
        "outputs": ["An approved and released report package"],
        "completion": "Complete when a package is released and the live draft still matches it. "
                      "If the draft changes after release, a new package needs its own "
                      "approvals.",
        "next_steps": "Plan follow-on work on the roadmap.",
    },
    {
        "key": "roadmap", "name": "Roadmap", "group": "follow_on",
        "purpose": "The roadmap lists the follow-on work Peak could do, each item tied to what the "
                   "engagement found.",
        "activities": ["Add roadmap items, or propose them from a recommendation.",
                       "Accept, defer or decline each item.",
                       "Create a phase for an accepted item."],
        "inputs": ["Recommendations and observations"],
        "outputs": ["Decided roadmap items"],
        "completion": "Complete when no item is waiting for a decision and every accepted item has "
                      "a phase. Not a condition of the Final Report.",
        "next_steps": "Plan the work and price it in a proposal.",
    },
    {
        "key": "work_plans", "name": "Work plans", "group": "follow_on",
        "purpose": "A phase is planned work. It starts only after the client's authorization is "
                   "recorded.",
        "activities": ["Set up the phase and its tasks, from a Peak Method template if one fits.",
                       "The Lead records the client's authorization.",
                       "Complete each task with records and evidence, or mark it not applicable.",
                       "Complete the phase."],
        "inputs": ["An accepted roadmap item", "The client's authorization"],
        "outputs": ["Completed tasks, work records and evidence"],
        "completion": "A phase is complete when its tasks are resolved and it is marked complete. "
                      "Only the Lead or an Administrator records an authorization.",
        "next_steps": "Report what the work found through new observations.",
    },
    {
        "key": "proposals", "name": "Proposals", "group": "follow_on",
        "purpose": "A proposal prices selected roadmap work for the client.",
        "activities": ["Draft the proposal from roadmap items, with scope, fees and payment "
                       "terms.",
                       "Fix a version, prepare its package, and take it through the same two "
                       "approvals and release as the report.",
                       "When the client accepts, record the acceptance.",
                       "Authorize the accepted work as a phase."],
        "inputs": ["Accepted roadmap items", "Fees and payment terms"],
        "outputs": ["A released proposal", "A recorded client acceptance"],
        "completion": "A proposal is delivered when released. Release is not acceptance, and "
                      "acceptance does not by itself authorize work.",
        "next_steps": "Carry out the authorized work as a phase.",
    },
]

METHOD_GUIDE = {
    "title": "Peak Engagement Guide",
    "version": GUIDE_VERSION,
    "introduction": [
        "The Peak Method takes an engagement from the first conversation with a client to a "
        "released report and, where the client wants it, follow-on work.",
        "This guide explains each stage: why it exists, what you do, what you need, what it "
        "produces and when it is complete. Open it from an engagement to see that engagement's "
        "progress and the next thing to do.",
        "Peak engagement work is advisory and improvement-oriented. It is never an audit, a "
        "compliance test or a certification.",
    ],
    "lifecycle": [
        "Set up the client and engagement.",
        "Set the North Star and interview the client's people.",
        "Record observations; the Lead reviews them.",
        "Read the assessment and its recommendations.",
        "Prepare, approve and release the Final Report.",
        "Plan follow-on work on the roadmap, in work plans and in proposals.",
    ],
    "stages": METHOD_STAGES,
    "review_and_approval": [
        "Reports and proposals are approved as release packages: the exact web page and Word "
        "document the client will receive. Approvers review those files, not the live draft.",
        "The Lead Consultant approves first. The Lead then designates a Final Approver, who "
        "approves second. On a client engagement the two approvals must come from different "
        "people. On a training engagement one person may give both, but neither may be skipped.",
        "Either approver then releases the package. A rejected package cannot be approved; "
        "change the content and prepare a new one.",
        "Approvals never carry over. Any change to the content produces a new package that needs "
        "its own approvals.",
    ],
    "report_readiness": [
        {"name": "Work completion",
         "text": "How much of the method's work is done: interviews, observations and reviews. "
                 "It guides you; it is not a release condition."},
        {"name": "Assessment readiness",
         "text": "What the report will hold: its findings and their recommendations. A report "
                 "can be prepared with none, but it then says so."},
        {"name": "Report preparation",
         "text": "Any active engagement can prepare a release package at any time."},
        {"name": "Approval",
         "text": "A package can be approved only while its files are unchanged and fit for the "
                 "client, and only by the right people in order."},
        {"name": "Authorization to release",
         "text": "Granted only when both the Lead approval and the Final Approver's approval are "
                 "recorded for the same package."},
        {"name": "Release",
         "text": "The package is released when an approver records the release. Only a released "
                 "package may go to the client."},
    ],
    "checklist": [
        "The engagement has a Lead Consultant.",
        "The North Star is recorded.",
        "Interviews are complete, or deliberately left open.",
        "Observations are recorded plainly and individually.",
        "The Lead has reviewed the observations that should support recommendations.",
        "You have read the assessment and its recommendations.",
        "A release package of the current draft is prepared.",
        "The Lead approval and the final approval are recorded for that package.",
        "The package is released before anything goes to the client.",
    ],
    "training": {
        "purpose": "Training engagements let you practise the whole method without touching real "
                   "client work. They use exactly the same screens and rules, and they are kept "
                   "apart from client work.",
        "setup": ["Go to Engagements and choose Add internal test engagement.",
                  "Choose Create internal test client and give it an obviously fictional name.",
                  "Name the engagement, give it an objective and confirm it is for training. "
                  "You become its Lead Consultant."],
        "intake": ["Set a fictional North Star.",
                   "Add one or two fictional key contacts.",
                   "Start an interview and answer a few questions as the interviewee might."],
        "resuming": ["Use Save & exit at any point in an interview.",
                     "Unfinished interviews and phases appear under Continue where you left off "
                     "on the engagement overview, and as counts in the engagement navigation."],
        "toward_reports": ["Record observations and review them as the Lead.",
                           "Read the assessment, then prepare the release package.",
                           "Give the Lead approval, designate yourself as Final Approver, give "
                           "the final approval and release."],
        "rules": [f"Every report and proposal from a training engagement is marked "
                  f"“{TRAINING_LABEL}”.",
                  "Use only fictional people, companies and synthetic files. Uploaded files are "
                  "kept.",
                  "Never send a training file to a client.",
                  "Start another training engagement whenever you want to practise again. An "
                  "Administrator can retire old ones."],
    },
}


def stage(key: str) -> dict:
    """One stage's approved description."""
    return next(s for s in METHOD_STAGES if s["key"] == key)
