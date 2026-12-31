"""Engagement Guide navigator: where one engagement stands, and what comes next (Phase 237).

**A read-only explanation layer, not a workflow engine.** :func:`compute_guide` is a pure function of
the dicts the existing read paths already return:

- the engagement (``service.get_engagement``);
- discovery (``discovery.get_discovery``);
- the internal assessment (as a dict);
- the Final Report review (``approvals.get_final_report_review``);
- the roadmap and phases (``engagement_phases``);
- the newest proposal's review (``approvals.get_proposal_review``).

Nothing is stored, cached or written. There is no completion flag, so the guide cannot disagree with
the records behind it. It never decides eligibility, approval or release: it restates what those
rules already derived (package ``state``, ``client_problems``, ``hash_verified``, recommendation
eligibility, ``can_prepare`` and its blockers) and points to the existing screen. The API still
enforces every rule, so a step shown here can still be refused.

**Only real requirements are called required.** Peak has few:

- a Lead Consultant must be assigned for Lead reviews and the Lead approval;
- an observation supports a recommendation only once the Lead has approved it as worded;
- a package can be approved only while its stored files match their hashes and are client-facing;
- release needs the Lead approval, a designated Final Approver's approval (a different person,
  except on an internal test engagement, AL52) and a release by an approver.

Everything else is the method's normal work and is labelled as such, never as a release condition.
The Final Report has no content minimum.

Statuses: ``not_started``, ``in_progress``, ``complete``, ``blocked``, and ``unavailable`` when a
source could not be read (the guide then says so rather than guessing). ``waiting_on_approval``
marks a stage whose next step is someone's approval rather than missing work. Stage names and
explanations come from :mod:`peak.workspace.method_guide`, the single source of the guide's wording.
"""

from __future__ import annotations

from typing import Callable, List, Optional

from .method_guide import METHOD_GUIDE, TRAINING_LABEL, stage as method_stage

NOT_STARTED = "not_started"
IN_PROGRESS = "in_progress"
COMPLETE = "complete"
BLOCKED = "blocked"
UNAVAILABLE = "unavailable"
STATUSES = (NOT_STARTED, IN_PROGRESS, COMPLETE, BLOCKED, UNAVAILABLE)

PROGRESS_NOTE = ("Progress counts stages of work. It does not approve, authorize or release "
                 "anything; only the recorded approvals and release do.")


def _plural(n: int, noun: str, plural: Optional[str] = None) -> str:
    return f"{n} {noun if n == 1 else (plural or noun + 's')}"


def _action(label: str, href: Optional[str], optional: bool = False,
            waiting: bool = False) -> dict:
    """The next step: a label in plain words and the existing screen where it is done.

    ``waiting`` marks a step someone else must take (an approval); ``href`` then opens the screen
    where its state is shown. ``href`` is ``None`` only when no screen can do it for this viewer.
    """
    return {"label": label, "href": href, "optional": optional, "waiting": waiting}


def _stage(key: str, status: str, *, requirements: List[str], done: List[str],
           missing: List[str], next_action: Optional[dict], link: str,
           waiting_on_approval: bool = False, extra: Optional[dict] = None) -> dict:
    assert status in STATUSES
    m = method_stage(key)
    return {"key": key, "name": m["name"], "group": m["group"], "status": status,
            "waiting_on_approval": waiting_on_approval, "requirements": requirements,
            "done": done, "missing": missing, "next": next_action, "link": link,
            "explanation": m["purpose"], **(extra or {})}


def _unavailable(key: str, link: str) -> dict:
    return _stage(key, UNAVAILABLE, requirements=[], done=[], next_action=None, link=link,
                  missing=["This stage's records could not be read just now, so its status is "
                           "not shown. Open the section to check it."])


def _person(p: Optional[dict]) -> str:
    return (p or {}).get("name") or "a consultant"


def _sentences(items: List[str]) -> str:
    """Join messages as sentences: each ends with one full stop, separated by a space."""
    return " ".join(i.strip().rstrip(".;") + "." for i in items if i and i.strip())


def _approval_summary(pkg: Optional[dict], steps: Optional[dict]) -> dict:
    """Restate the recorded approvals of the latest package in words. Reads the chain only."""
    if pkg is None:
        return {"status": "none", "summary": "No package to approve yet."}
    n = pkg["package_number"]
    state = pkg["state"]
    lead_d, final_d = pkg.get("lead_decision") or {}, pkg.get("final_decision") or {}
    if steps and steps["status"] == BLOCKED:
        return {"status": "blocked", "summary": f"Package {n} cannot be approved now."}
    if state in ("final_approved", "released"):
        return {"status": "recorded",
                "summary": f"Both approvals are recorded for package {n}: the Lead approval by "
                           f"{_person(lead_d.get('by'))} and the final approval by "
                           f"{_person(final_d.get('by'))}."}
    if state == "lead_approved":
        return {"status": "pending",
                "summary": f"The Lead approval is recorded for package {n}, by "
                           f"{_person(lead_d.get('by'))}. The final approval is outstanding."}
    if state == "prepared":
        return {"status": "pending", "summary": f"Package {n} is awaiting the Lead approval."}
    if state == "rejected":
        return {"status": "rejected", "summary": f"Package {n} was rejected."}
    return {"status": "pending", "summary": f"Package {n} cannot be approved now."}


# --------------------------------------------------------------------------- package chain


def package_steps(pkg: dict, *, lead: Optional[dict], viewer_id: Optional[str],
                  internal_test: bool, href: str, what: str) -> dict:
    """What one release package's existing chain shows next. Reads only the derived chain.

    Returns ``{status, done, missing, next, waiting, approval_ready, authorized, released}``. It
    restates the package's derived ``state``; it never decides whether an act is allowed.
    """
    done = [f"Package {pkg['package_number']} prepared by {_person(pkg.get('created_by'))}"]
    missing: List[str] = []
    state = pkg["state"]
    lead_id = (lead or {}).get("id")
    out = {"status": IN_PROGRESS, "waiting": False, "approval_ready": False, "authorized": False,
           "released": state == "released", "next": None}
    if not pkg.get("hash_verified", True):
        missing.append(f"The stored {what} package no longer matches its recorded hashes, so it "
                       "cannot be approved or released.")
        out.update(status=BLOCKED, next=_action(f"Prepare a new {what} package", href))
        return {**out, "done": done, "missing": missing}
    if pkg.get("client_problems") and state in ("prepared", "lead_approved", "final_approved"):
        missing.append("The package's files are not fit for the client: "
                       + "; ".join(pkg["client_problems"]))
        out.update(status=BLOCKED,
                   next=_action(f"Correct the {what}, then prepare a new package", href))
        return {**out, "done": done, "missing": missing}
    lead_d, final_d = pkg.get("lead_decision"), pkg.get("final_decision")
    designee = (pkg.get("current_designation") or {}).get("consultant")
    if lead_d:
        done.append(f"Lead approval: {lead_d['decision']} by {_person(lead_d.get('by'))}")
    if designee:
        done.append(f"Final Approver designated: {_person(designee)}")
    if final_d:
        done.append(f"Final approval: {final_d['decision']} by {_person(final_d.get('by'))}")
    if pkg.get("release"):
        done.append(f"Released by {_person(pkg['release'].get('by'))}")

    if state == "released":
        out.update(status=COMPLETE, approval_ready=True, authorized=True)
    elif state == "rejected":
        missing.append(f"Package {pkg['package_number']} was rejected. Change the {what}, then "
                       "prepare a new package; it needs its own approvals.")
        out["next"] = _action(f"Prepare a new {what} package", href)
    elif state == "prepared":
        out["approval_ready"] = True
        if not lead_id:
            missing.append("No Lead Consultant is assigned, so the Lead approval cannot be given. "
                           "An Administrator assigns the Lead.")
            out.update(status=BLOCKED,
                       next=_action("Ask an Administrator to assign a Lead Consultant", None))
        elif viewer_id == lead_id:
            missing.append("The Lead approval: yours, as Lead Consultant.")
            out["next"] = _action(f"Review the {what} files and give the Lead approval", href)
        else:
            missing.append(f"The Lead approval, by the Lead Consultant, {_person(lead)}.")
            out.update(waiting=True, next=_action(
                f"Waiting for {_person(lead)} to give the Lead approval", href, waiting=True))
    elif state == "lead_approved":
        out["approval_ready"] = True
        approver_id = ((lead_d or {}).get("by") or {}).get("id")
        if not designee:
            rule = ("On a training engagement the Lead may designate themselves."
                    if internal_test else
                    "The Final Approver must be someone other than the Lead approver.")
            missing.append(f"A Final Approver must be designated. {rule}")
            if viewer_id in (approver_id, lead_id):
                out["next"] = _action("Designate the Final Approver", href)
            else:
                out.update(waiting=True, next=_action(
                    "Waiting for the Lead Consultant to designate a Final Approver", href,
                    waiting=True))
        elif designee.get("id") == viewer_id:
            missing.append("The final approval: yours, as the designated Final Approver.")
            out["next"] = _action(f"Review the {what} files and give the final approval", href)
        else:
            missing.append(f"The final approval, by {_person(designee)}.")
            out.update(waiting=True, next=_action(
                f"Waiting for {_person(designee)} to give the final approval", href, waiting=True))
    elif state == "final_approved":
        out.update(approval_ready=True, authorized=True)
        approvers = {((lead_d or {}).get("by") or {}).get("id"),
                     ((final_d or {}).get("by") or {}).get("id")}
        missing.append("The release, recorded by either approver.")
        if viewer_id in approvers:
            out["next"] = _action(f"Release the {what}", href)
        else:
            out.update(waiting=True, next=_action(
                "Waiting for one of the approvers to release it", href, waiting=True))
    return {**out, "done": done, "missing": missing}


# --------------------------------------------------------------------------- stages


def _setup(eng: dict, discovery: dict, base: str, viewer: dict) -> dict:
    lead = eng.get("assigned_consultant")
    contacts = len(discovery.get("key_personnel") or [])
    done = [f"Engagement created for {(eng.get('client') or {}).get('name') or 'the client'}"]
    missing: List[str] = []
    if lead:
        done.append(f"Lead Consultant: {_person(lead)}")
    else:
        missing.append("No Lead Consultant is assigned. Lead reviews and the Lead approval need "
                       "one.")
    if eng.get("objective"):
        done.append("Objective recorded")
    if contacts:
        done.append(f"{_plural(contacts, 'key contact')} recorded")
    if not lead:
        nxt = (_action("Assign a Lead Consultant", f"{base}/edit") if viewer.get("role") == "admin"
               else _action("Ask an Administrator to assign a Lead Consultant", None))
        status = BLOCKED
    else:
        nxt = None if contacts else _action("Add a key contact", f"{base}/contacts#add-contact",
                                            optional=True)
        status = COMPLETE
    return _stage("setup", status, done=done, missing=missing, next_action=nxt,
                  link=f"{base}/contacts", requirements=[
                      "Required: a Lead Consultant, for Lead reviews and the Lead approval.",
                      "Optional: the objective and key contacts."])


def _north_star(discovery: dict, base: str) -> dict:
    has = bool((discovery.get("north_star") or "").strip())
    return _stage("north_star", COMPLETE if has else NOT_STARTED,
                  done=["North Star recorded"] if has else [],
                  missing=[] if has else ["No North Star yet; the report will say it was not "
                                          "recorded."],
                  next_action=None if has else _action("Set the North Star", f"{base}#north-star"),
                  link=f"{base}#north-star",
                  requirements=["Recommended. Not a condition of the report."])


def _interviews(discovery: dict, base: str) -> dict:
    sessions = discovery.get("sessions") or []
    open_ = [s for s in sessions if s.get("status") == "in_progress"]
    closed = [s for s in sessions if s.get("status") == "completed"]
    done = [f"{_plural(len(closed), 'interview')} completed"] if closed else []
    if open_:
        s = open_[0]
        status, missing = IN_PROGRESS, [f"{_plural(len(open_), 'interview')} unfinished"]
        who = s.get("interviewee_name") or "the interviewee"
        nxt = _action(f"Complete the unfinished interview with {who}", f"/interviews/{s['id']}")
    elif closed:
        status, missing, nxt = COMPLETE, [], None
    else:
        status, missing = NOT_STARTED, ["No interview yet."]
        nxt = _action("Start an interview", f"{base}/interviews/new")
    return _stage("interviews", status, done=done, missing=missing, next_action=nxt,
                  link=f"{base}/interviews",
                  requirements=["Part of the method, not a condition of the report. Unfinished "
                                "interviews can be resumed at any time."])


def _observations(discovery: dict, base: str) -> dict:
    obs = discovery.get("observations") or []
    lhf = sum(1 for o in obs if o.get("low_hanging_fruit"))
    done = [f"{_plural(len(obs), 'observation')} recorded"
            + (f", {lhf} flagged as low-hanging fruit" if lhf else "")] if obs else []
    return _stage("observations", COMPLETE if obs else NOT_STARTED, done=done,
                  missing=[] if obs else ["No observation yet."],
                  next_action=None if obs else _action("Record an observation",
                                                       f"{base}/observations#record-observation"),
                  link=f"{base}/observations",
                  requirements=["Part of the method, not a condition of the report. There is no "
                                "fixed number."])


def _lead_review(assessment: dict, eng: dict, base: str, viewer: dict) -> dict:
    eligibility = ((assessment.get("discovery") or {}).get("recommendation_eligibility")) or []
    lead = eng.get("assigned_consultant")
    approved = [e for e in eligibility if e.get("recommendation_eligible")]
    current = [e for e in eligibility
               if e.get("lead_review") and e["lead_review"].get("statement_matches")]
    declined = [e for e in current if e["lead_review"].get("decision") != "approve_internal"]
    awaiting = [e for e in eligibility if e not in current and e.get("observation_id")]
    changed = [e for e in awaiting if e.get("lead_review")]
    reqs = ["Only the Lead Consultant can review, against the observation exactly as worded.",
            "Only an approved observation supports a recommendation. Reviewing every observation "
            "is not required."]
    done = []
    if approved:
        done.append(f"{_plural(len(approved), 'observation')} approved by the Lead")
    if declined:
        done.append(f"{_plural(len(declined), 'observation')} declined by the Lead")
    missing: List[str] = []
    if awaiting:
        missing.append(f"{_plural(len(awaiting), 'observation')} not yet reviewed"
                       + (f" ({len(changed)} changed since review)" if changed else ""))
    link = f"{base}/observations"
    if not eligibility:
        return _stage("lead_review", NOT_STARTED, done=[], next_action=None, link=link,
                      missing=["Record an observation first."], requirements=reqs)
    if awaiting and not lead:
        return _stage("lead_review", BLOCKED, done=done, requirements=reqs, link=link,
                      missing=missing + ["No Lead Consultant is assigned, so no review can be "
                                         "given."],
                      next_action=_action("Ask an Administrator to assign a Lead Consultant",
                                          None))
    if not awaiting:
        return _stage("lead_review", COMPLETE, done=done, missing=[], next_action=None,
                      link=link, requirements=reqs)
    target = f"/observations/{awaiting[0]['observation_id']}/edit"
    is_lead = viewer.get("id") == lead.get("id")
    nxt = (_action("Review an observation as Lead", target) if is_lead else
           _action(f"Waiting for the Lead Consultant, {_person(lead)}, to review", target,
                   waiting=True))
    return _stage("lead_review", IN_PROGRESS, done=done, missing=missing, next_action=nxt,
                  link=link, requirements=reqs, waiting_on_approval=not is_lead)


def _eligible_count(assessment: dict) -> int:
    eligibility = ((assessment.get("discovery") or {}).get("recommendation_eligibility")) or []
    return (sum(1 for f in assessment.get("findings") or [] if f.get("recommendation_eligible"))
            + sum(1 for e in eligibility if e.get("recommendation_eligible")))


def _recommendations(assessment: dict, base: str) -> dict:
    eligible = _eligible_count(assessment)
    recs = assessment.get("recommendations") or []
    authored = sum(1 for r in recs if r.get("authored_revision_id"))
    unavailable = assessment.get("unavailable_authored_recommendations") or []
    reqs = ["Each eligible finding gets one recommendation automatically.",
            "Optional: rewrite a recommendation in your own words."]
    done = [f"{_plural(len(recs), 'recommendation')} in the assessment"
            + (f" ({authored} in a consultant's own words)" if authored else "")] if recs else []
    link = f"{base}/assessment"
    if unavailable:
        return _stage("recommendations", IN_PROGRESS, done=done, link=link, requirements=reqs,
                      missing=[f"{_plural(len(unavailable), 'rewritten recommendation')} no "
                               "longer apply because the finding changed; the standard wording "
                               "is used until one is written again."],
                      next_action=_action("Rewrite a recommendation", link, optional=True))
    if not eligible:
        return _stage("recommendations", NOT_STARTED, done=done, link=link, requirements=reqs,
                      missing=["No finding is eligible yet. A Lead-approved observation makes "
                               "one eligible."], next_action=None)
    return _stage("recommendations", COMPLETE, done=done, missing=[], next_action=None,
                  link=link, requirements=reqs)


def _final_report(eng: dict, discovery: dict, review: dict, assessment: dict, base: str,
                  viewer: dict, stages: List[dict]) -> dict:
    href = f"{base}/final-report"
    internal_test = eng.get("engagement_classification") == "internal_test"
    generation_ok = bool(discovery.get("discovery_enabled"))
    packages = review.get("packages") or []
    latest = packages[0] if packages else None
    matches = bool(review.get("draft_matches_latest"))
    recs = len(assessment.get("recommendations") or [])
    evidence_findings = len(assessment.get("findings") or [])
    observation_findings = len((assessment.get("discovery") or {}).get("findings") or [])

    # 1. Work completion: guidance only; Peak sets no minimum of work before a report.
    work = {"open_items": [m for s in stages for m in s["missing"]
                           if s["key"] in ("interviews", "lead_review", "recommendations")
                           and s["status"] != COMPLETE],
            "note": "Guidance only: Peak does not require a minimum of work before a report."}
    work["summary"] = (_sentences(work["open_items"])
                       or "No open work in interviews, reviews or recommendations.")
    # 2. Evidence and assessment readiness: what the report would hold now.
    assessment_ready = {
        "evidence_findings": evidence_findings, "observations": observation_findings,
        "eligible_findings": _eligible_count(assessment), "recommendations": recs,
        "summary": f"The draft holds {_plural(evidence_findings, 'evidence-backed finding')}, "
                   f"{_plural(observation_findings, 'observation')} as working material and "
                   f"{_plural(recs, 'recommendation')}."}
    # 3. Report-generation eligibility: preparing a release package.
    generation = {"eligible": generation_ok,
                  "reason": None if generation_ok else
                  ("This engagement was deleted; it accepts no new work."
                   if eng.get("source_status") == "deleted" else
                   "Only consultant-workspace engagements have reports.")}
    lead = eng.get("assigned_consultant")
    steps = (package_steps(latest, lead=lead, viewer_id=viewer.get("id"),
                           internal_test=internal_test, href=href, what="report")
             if latest else None)
    # 4. Approval requirements, 5. authorization to release, 6. actual release.
    approval = {"ready": bool(steps and steps["approval_ready"]),
                "package_number": latest["package_number"] if latest else None,
                "draft_matches_package": matches, **_approval_summary(latest, steps)}
    authorization = {
        "granted": bool(steps and steps["authorized"]),
        "lead_approved": bool(latest and (latest.get("lead_decision") or {}).get("decision")
                              == "approved"),
        "final_approver": ((latest or {}).get("current_designation") or {}).get("consultant"),
        "final_approved": bool(latest and (latest.get("final_decision") or {}).get("decision")
                               == "approved")}
    released = next((p for p in packages if p["state"] == "released"), None)
    release = {"released": released is not None,
               "package_number": released["package_number"] if released else None,
               "current_matches_release": bool(released) and released is latest and matches}

    reqs = ["Any active engagement can prepare a release package; the report has no content "
            "minimum.",
            "The package's files must still match what was prepared and be fit for the client.",
            "Release needs the Lead approval, a designated Final Approver's approval and a release "
            "by an approver."
            + (" On a training engagement one person may give both approvals."
               if internal_test else " The two approvals must come from different people.")]
    done = list(steps["done"]) if steps else []
    missing = list(steps["missing"]) if steps else []
    waiting = bool(steps and steps["waiting"])
    if not generation_ok:
        status, nxt = BLOCKED, None
        missing.insert(0, generation["reason"])
    elif latest is None:
        status = NOT_STARTED
        missing.append("No release package has been prepared.")
        nxt = _action("Prepare the release package", href)
    else:
        status, nxt = steps["status"], steps["next"]
        if not matches:
            missing.append(f"The live draft has changed since package {latest['package_number']} "
                           "was prepared. To approve and release the current content, prepare a "
                           "new package; it needs its own approvals.")
            if latest["state"] in ("released", "rejected"):
                status, waiting = IN_PROGRESS, False
                nxt = _action("Prepare a new release package", href)
    return _stage("final_report", status, done=done, missing=missing, next_action=nxt,
                  link=href, requirements=reqs, waiting_on_approval=waiting,
                  extra={"readiness": {"work": work, "assessment": assessment_ready,
                                       "generation": generation, "approval": approval,
                                       "authorization": authorization, "release": release}})


def _roadmap(roadmap: dict, base: str) -> dict:
    items = roadmap.get("items") or []
    proposed = [i for i in items if i.get("status") == "proposed"]
    to_plan = [i for i in items if i.get("can_create_phase")]
    accepted = [i for i in items if i.get("status") == "accepted"]
    done = [_plural(len(items), "roadmap item")
            + (f", {len(accepted)} accepted" if accepted else "")] if items else []
    missing: List[str] = []
    nxt = None
    if proposed:
        missing.append(f"{_plural(len(proposed), 'item')} awaiting a decision")
        nxt = _action("Decide on a proposed roadmap item", f"{base}/roadmap")
    if to_plan:
        missing.append(f"{_plural(len(to_plan), 'accepted item')} without a phase")
        nxt = nxt or _action("Create a phase for an accepted item", f"{base}/roadmap")
    status = NOT_STARTED if not items else (IN_PROGRESS if missing else COMPLETE)
    if not items:
        nxt = _action("Add a roadmap item", f"{base}/roadmap", optional=True)
    return _stage("roadmap", status, done=done, missing=missing, next_action=nxt,
                  link=f"{base}/roadmap",
                  requirements=["Follow-on work; not a condition of the Final Report."])


def _work_plans(phases: list, eng: dict, base: str, viewer: dict) -> dict:
    planned = [p for p in phases if p.get("status") == "planned"]
    active = [p for p in phases if p.get("status") == "authorized"]
    closed = [p for p in phases if p.get("status") == "completed"]
    lead = eng.get("assigned_consultant") or {}
    may_authorize = viewer.get("role") == "admin" or viewer.get("id") == lead.get("id")
    done = [f"{_plural(len(closed), 'phase')} completed"] if closed else []
    missing: List[str] = []
    nxt, waiting = None, False
    if active:
        missing.append(f"{_plural(len(active), 'phase')} in progress")
        nxt = _action(f"Continue the phase “{active[0].get('title')}”",
                      f"/phases/{active[0]['id']}")
    if planned:
        missing.append(f"{_plural(len(planned), 'phase')} awaiting the client's authorization, "
                       "recorded by the Lead or an Administrator")
        if not nxt:
            target = f"/phases/{planned[0]['id']}/setup"
            if may_authorize:
                nxt = _action("Set up a planned phase and record its authorization", target)
            else:
                waiting = True
                nxt = _action("Waiting for the Lead to record the phase's authorization", target,
                              waiting=True)
    status = NOT_STARTED if not phases else (IN_PROGRESS if missing else COMPLETE)
    return _stage("work_plans", status, done=done, missing=missing, next_action=nxt,
                  link=f"{base}/work-plans", waiting_on_approval=waiting,
                  requirements=["Follow-on work; not a condition of the Final Report.",
                                "Only the Lead or an Administrator records a phase's "
                                "authorization."])


def _proposals(proposals: list, reviews: dict, eng: dict, base: str, viewer: dict) -> dict:
    reqs = ["Follow-on work; not a condition of the Final Report.",
            "Delivery needs a fixed version with scope, fees and payment terms, then the same "
            "approvals as the report.",
            "The client's acceptance and any authorization of work are recorded after release, by "
            "the Lead or an approver."]
    link = f"{base}/proposals"
    if not proposals:
        return _stage("proposals", NOT_STARTED, done=[], missing=[], link=link,
                      next_action=_action("Draft a proposal", link, optional=True),
                      requirements=reqs)
    internal_test = eng.get("engagement_classification") == "internal_test"
    p = proposals[0]  # newest first
    r = reviews.get(p["id"])
    if r is None:
        return _unavailable("proposals", link)
    href = f"{base}/proposals/{p['id']}"
    done = [f"{_plural(len(proposals), 'proposal')}; the newest is “{p.get('title')}”"]
    missing: List[str] = []
    waiting, status, nxt = False, IN_PROGRESS, None
    pkgs = r.get("packages") or []
    if r.get("latest_version") is None:
        missing.append("No fixed version yet.")
        nxt = _action("Finish the draft and fix a version", href)
    elif not pkgs or not r.get("latest_package_matches_latest_version"):
        if r.get("can_prepare"):
            missing.append("The latest version has no release package.")
            nxt = _action("Prepare the proposal package", href)
        else:
            missing += r.get("prepare_blockers") or []
            status, nxt = BLOCKED, _action("Revise the proposal", href)
    else:
        steps = package_steps(pkgs[0], lead=eng.get("assigned_consultant"),
                              viewer_id=viewer.get("id"), internal_test=internal_test,
                              href=href, what="proposal")
        done += steps["done"]
        missing += steps["missing"]
        status, nxt, waiting = steps["status"], steps["next"], steps["waiting"]
    if r.get("released_package_id"):
        if r.get("client_acceptance"):
            done.append("Client acceptance recorded")
        else:
            missing.append("The client's acceptance is not recorded (record it when the client "
                           "accepts).")
            nxt = nxt or _action("Record the client's acceptance", href, optional=True)
        if r.get("authorized_work"):
            done.append("Work authorized from the accepted proposal")
    return _stage("proposals", status, done=done, missing=missing, next_action=nxt, link=link,
                  waiting_on_approval=waiting, requirements=reqs)


# --------------------------------------------------------------------------- the guide


def _safe(key: str, link: str, fn: Callable[[], dict], *sources) -> dict:
    """A stage, or ``unavailable`` when one of its sources could not be read."""
    if any(s is None for s in sources):
        return _unavailable(key, link)
    return fn()


def compute_guide(*, engagement: dict, discovery: Optional[dict], assessment: Optional[dict],
                  report_review: Optional[dict], roadmap: Optional[dict], phases: Optional[list],
                  proposals: Optional[list], proposal_reviews: Optional[dict],
                  viewer: dict) -> dict:
    """The guide for one engagement and one signed-in consultant. Pure; reads its arguments only.

    A source passed as ``None`` could not be read; the stages that depend on it are
    ``unavailable`` rather than guessed.
    """
    base = f"/engagements/{engagement['id']}"
    d, a = discovery, assessment
    stages = [
        _safe("setup", f"{base}/contacts", lambda: _setup(engagement, d, base, viewer), d),
        _safe("north_star", f"{base}#north-star", lambda: _north_star(d, base), d),
        _safe("interviews", f"{base}/interviews", lambda: _interviews(d, base), d),
        _safe("observations", f"{base}/observations", lambda: _observations(d, base), d),
        _safe("lead_review", f"{base}/observations",
              lambda: _lead_review(a, engagement, base, viewer), a),
        _safe("recommendations", f"{base}/assessment", lambda: _recommendations(a, base), a),
    ]
    stages.append(_safe("final_report", f"{base}/final-report",
                        lambda: _final_report(engagement, d, report_review, a, base, viewer,
                                              stages), d, a, report_review))
    stages += [
        _safe("roadmap", f"{base}/roadmap", lambda: _roadmap(roadmap, base), roadmap),
        _safe("work_plans", f"{base}/work-plans",
              lambda: _work_plans(phases, engagement, base, viewer), phases),
        _safe("proposals", f"{base}/proposals",
              lambda: _proposals(proposals, proposal_reviews or {}, engagement, base, viewer),
              proposals),
    ]
    deleted = engagement.get("source_status") == "deleted"

    def first(pred):
        return next((s for s in stages if s["next"] and pred(s["next"])), None)

    final = next(s for s in stages if s["key"] == "final_report")
    report_complete = final["status"] == COMPLETE  # released, and the draft still matches
    nxt = None
    if not deleted:
        pick = (first(lambda n: not n["optional"] and not n["waiting"] and n["href"])
                or first(lambda n: not n["optional"]))
        if pick is None:
            # Only optional steps remain. Once the report is released, offer optional follow-on
            # work, never an earlier optional intake step.
            pick = next((s for s in stages if s["group"] == "follow_on" and s["next"]), None)
            if pick is None and not report_complete:
                pick = first(lambda n: True)
        if pick:
            nxt = {**pick["next"], "stage": pick["key"], "stage_name": pick["name"]}
    current = next((s for s in stages if s["group"] == "assessment"
                    and s["status"] != COMPLETE), None)
    training = engagement.get("engagement_classification") == "internal_test"

    def progress(group):
        in_group = [s for s in stages if s["group"] == group]
        return {"complete": sum(1 for s in in_group if s["status"] == COMPLETE),
                "total": len(in_group)}

    return {
        "engagement": {"id": engagement["id"], "name": engagement.get("engagement_label"),
                       "client": (engagement.get("client") or {}).get("name"),
                       "training": training, "deleted": deleted},
        "training": training,
        "training_label": TRAINING_LABEL if training else None,
        "accepts_work": not deleted,
        "lead": engagement.get("assigned_consultant"),
        "viewer_is_lead": bool(engagement.get("assigned_consultant"))
        and engagement["assigned_consultant"].get("id") == viewer.get("id"),
        "current_stage": ({"key": current["key"], "name": current["name"]} if current else None),
        "next_step": nxt,
        "report_complete": report_complete,
        "progress": {"assessment": progress("assessment"), "follow_on": progress("follow_on"),
                     "note": PROGRESS_NOTE},
        "counts": {s: sum(1 for st in stages if st["status"] == s) for s in STATUSES},
        "stages": stages,
        "guide_version": METHOD_GUIDE["version"],
    }


def _read(fn, *args):
    """One existing read; ``None`` when it fails, so the guide shows ``unavailable``."""
    try:
        return fn(*args)
    except Exception:  # noqa: BLE001 - a failed read must never be shown as a status
        return None


def build_guide(session_factory, engagement: dict, assessment: Optional[dict],
                report_review: Optional[dict], viewer: dict) -> dict:
    """Gather the existing reads for :func:`compute_guide`. Reads only; writes nothing."""
    from . import approvals, discovery, engagement_phases, proposals

    eid = engagement["id"]
    found = _read(proposals.list_proposals, session_factory, eid)
    plist = None if found is None else (found.get("proposals") if isinstance(found, dict)
                                        else found) or []
    reviews = {}
    for p in (plist or [])[:1]:
        review = _read(approvals.get_proposal_review, session_factory, p["id"])
        if review is not None:
            reviews[p["id"]] = review
    return compute_guide(
        engagement=engagement,
        discovery=_read(discovery.get_discovery, session_factory, eid),
        assessment=assessment, report_review=report_review,
        roadmap=_read(engagement_phases.get_roadmap, session_factory, eid),
        phases=_read(engagement_phases.list_phases, session_factory, eid),
        proposals=plist, proposal_reviews=reviews, viewer=viewer)
