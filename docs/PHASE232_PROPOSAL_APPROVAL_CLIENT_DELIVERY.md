# Phase 232: Proposal Approval and Client Delivery

Back to [`PHASE_INDEX.md`](PHASE_INDEX.md). Baseline `782f0a0`. Builds on
[`PHASE231_PROPOSAL_FEES_COMMERCIAL_TERMS.md`](PHASE231_PROPOSAL_FEES_COMMERCIAL_TERMS.md) and the
Phase 213 release packages ([`ARTIFACT_LIFECYCLE.md`](ARTIFACT_LIFECYCLE.md) §5–§7).

**Status: CLOSED in production (2026-12-13)**, with first-use approval and release acceptance
deferred (see *Production cutover and closure*). Implementation `f7c4214`, with the pre-cutover
concurrency corrections `6fcef22` and `d862360`. There is no migration and no schema change, so
production stays at head `029` with the verifier pin at 029. Render API live at `ed0c799`
(code-identical to `d862360`).

## Outcome

A commercial proposal can be reviewed, approved and released for delivery to the client, through the
existing Phase 213 artifact lifecycle:

> fixed proposal version → release package (version + stored web and DOCX renditions) → Lead
> Consultant approval → designated Final Approver approval → release.

Release records that the exact package was approved for client delivery. **It is not client
acceptance and authorizes no work.** Nothing is sent: the released files are served only to
signed-in consultants, through the existing controlled rendition routes.

## Persistence: no migration, no new table

Everything reuses the Phase 212/213 tables and their create-only allowlist actions:
`artifact_versions`, `artifact_release_packages`, `artifact_renditions`, `artifact_approvals`,
`artifact_final_approver_designations` and `artifact_releases`. No column, grant, allowlist action
or runtime policy changes. The package hash construction (`peak.release_package.v1`) is unchanged.

## Eligibility

`artifacts.RELEASABLE_ARTIFACT_TYPES` now includes `proposal`. The release guard
(`approvals._require_releasable`) admits a proposal **only through a version that is complete for
delivery** (`proposals.delivery_problems`):

- the content is priced (format `peak.proposal.canonical_json.v2`);
- the scope of services is present;
- the payment terms are present. The payment schedule stays optional.

An unpriced or incomplete version, a proposal without a version, and every other artifact type are
refused on every package path (`artifact_not_releasable`), as in Phase 230.

In addition, for a proposal (`approvals._require_proposal_current`):

| Act | Rechecks |
|---|---|
| Prepare a package | The version is the proposal's **latest**; every roadmap item in its `source_references` is **suitable now**. |
| Lead approval, Final approval (when approving) | The same two checks. A rejection is always allowed. |
| Release | The same two checks. |

Refusal codes are `proposal_version_superseded` and `proposal_requires_reassessment`. Suitability is
the Phase 230 rule (`unsuitable_version_sources`), derived at each act and never stored.

### Concurrency (pre-cutover correction)

Every recheck runs in the same transaction as the approval or release it guards. That transaction
first takes the existing engagement row lock (`SELECT … FOR UPDATE` on `engagements`, the
Phase 213/229/230 convention; SQLite ignores the clause). The writes that can change a proposal's
currency take the same lock as the first statement of their transactions:

| Lock holder | Already locked | Added before cutover |
|---|---|---|
| Package acts | Proposal package preparation, Final Approver designation, final decision | Lead decision, release |
| Proposal writes | Create, save draft, fix version (a newer version) | — |
| Roadmap writes | Item created from a recommendation | Item decision (accept, defer, decline), item revision (supersedes) |
| Recommendation writes | — | A new recommendation revision or withdrawal, which can make a roadmap source no longer current |
| Recommendation eligibility (Phase 226/227) | — | An observation Lead review (decides eligibility; part of the provenance); an observation edit that changes its text (the statement the review approved). Other observation edits are not locked. |

**Eligibility-changing writes reviewed.** A consultant recommendation is current only while the
assessment selects it: its finding must be eligible, and its statement and provenance must be
unchanged. For observation findings, which are the only kind the runtime API can create, these
depend only on the observation text and its Lead reviews, both locked above. The other writes were
checked and left unlocked because they cannot change eligibility:

- creating an observation (unreviewed, so never eligible);
- linking evidence to an observation (not provenance);
- editing an observation's category, question or effort fields (the trace only);
- interview sessions, answers and questions (the trace only).

Engagement row updates (assignment, North Star, internal-test deletion) already conflict with the
lock itself.

So a concurrent change either commits before the act's lock is granted, and the recheck sees it, or
waits until the act commits. The lock is taken whether the decision approves or rejects, so a
rejection is never refused for currency. For the Final Report, the Lead decision and release are now
serialized per engagement like its final decision; its results and records are unchanged. The
harness checks statically that each of these transactions starts with the lock and that the recheck
precedes the insert. No new locking mechanism, table or grant: the runtime role already holds the
UPDATE on `engagements` a locking read needs.

## Renditions (`peak.reports.proposal_document`)

**It renders; it never composes.** `client_blocks(content)` turns the version's **stored** canonical
content into one ordered list of blocks, and both renditions are written from that list. The web
page body and the DOCX therefore carry exactly the same text, which the harness compares; the DOCX
adds only page numbers. The renditions are deterministic and are rendered once when the package is
prepared, then stored and never re-rendered.

Client document order:

1. title and "Proposal for {client} · Prepared by {consultant}";
2. context: engagement objective, North Star and business context;
3. proposed work: each roadmap item's framing as recorded, and its related recommendation text;
4. scope of services, expected outcomes ("not guaranteed results"), deliverables, exclusions,
   assumptions and client dependencies;
5. fees and payment terms:
   - pricing method and amounts, as exact `Decimal` formatting of the stored text (`$6,984.38`);
   - the hourly total labelled "(estimate, not a maximum)";
   - the stored fee statement, word for word;
   - the payment schedule and payment terms;
6. important information.

Left out of the renditions:

- every identifier (proposal, client, engagement, consultant, roadmap item, recommendation revision,
  observation, version, package and hashes);
- the provenance map, origin and template labels, and the internal-draft label;
- approval history.

`CLIENT_STATEMENTS` maps the fixed statements:

- the advisory and not-guaranteed statements are shown as stored;
- the priced statement ("…for internal review") becomes "The fees and payment terms in this proposal
  are stated in US dollars. This proposal is not an agreement, and its delivery does not authorize
  any work.";
- the two statements about Peak's internal records are left out.

The DOCX reuses the Phase 209 WordprocessingML parts unchanged. The Final Report renderers and
presentation module are not modified.

**Client-ready check.** The existing Phase 213 check (`client_presentation_problems`: every content
identifier, package and version ids and hashes, Final Report status markers) runs on proposal
renditions as well. A proposal-specific check adds the exact internal proposal sentences
(`INTERNAL_MARKERS`). A package that fails either cannot be approved or released.

## Approvals and history

These are the unchanged Phase 213 rules:

- **Lead approval.** Given by the engagement's assigned consultant.
- **Final Approver.** Designated by the Lead approver or the assigned consultant. They must be a
  different person on a real-client engagement; on an internal-test engagement the Lead may also
  designate themselves (Phase 215).
- **Hash binding.** Each decision binds the package hash, which covers the version content hash and
  both rendition hashes, and records the rendition reviewed.
- **Release.** Recorded by either approver, binding both approvals.
- **Changes.** A changed proposal needs a new version and a new package, which supersedes the latest
  one; approvals never carry over. Released packages stay released, and their renditions and
  approval records are append-only and never change.

## API and interface

- **New routes.** `GET /proposals/{id}/packages` returns the review: packages with their chains,
  latest version, `can_prepare`, the blockers in plain language, the released package, and
  `client_acceptance: false`. `POST /proposals/{id}/packages` takes `{artifact_version_id}`.
- **Shared routes.** Approvals, designation, release and the web and DOCX renditions use the
  existing `/release-packages/{id}/…` routes, which require a signed-in consultant. There is no
  public URL and no client portal.
- **Proposal workspace.** It gains a *Review and client delivery* panel. The panel explains release,
  lists the blockers, prepares a package for the latest version, and shows the shared package history
  (stored web page, DOCX download, record, next act). The Final Report panel now uses the same
  `PackageHistory` component, with unchanged behaviour. The working draft keeps its
  internal-draft label.

## Boundaries

Not implemented: client signatures, client acceptance, e-mail or other automated delivery, billing,
invoicing, payment collection, phase creation and work authorization. Release writes only
`artifact_releases`; no roadmap, phase, task or engagement row changes. The Final Report flow is
unchanged; the harness re-runs it end to end.

## Validation

`tests/validate_phase232_proposal_approval_client_delivery.py` (`make validate-phase232`, in
`make validate`) covers:

- **Eligibility:** unpriced, missing payment terms, older versions, a foreign or missing version and
  logged-out requests are refused, and nothing is written. The complete latest version is packaged,
  and an identical package is not recreated.
- **Stale sources:** a declined roadmap item refuses the final approval and new packages; rejection
  still works.
- **Renditions:** identical web-body and DOCX text; exact fees and the estimate qualification; scope
  and roadmap framing; no identifiers, hashes, provenance, draft label or approval history;
  deterministic bytes; attachment name; logged-out 401.
- **Approvals:** ordering, Lead identity, wrong hash, different-human rule, designated Final Approver,
  and hash binding on both decisions.
- **Release:** a wrong hash is refused. The release binds both approvals; a released package takes no
  further act; no phase, task, engagement or roadmap change.
- **Changes:** a new version gives a new superseding package with no carried approvals; a package
  whose version is no longer the latest cannot be approved. Released history stays byte-identical,
  stored versions still verify, and the guard still refuses unpriced and incomplete versions.
- **Final Report:** packages, two approvals and release end to end; its modules do not mention
  proposals.
- **Static:** no acceptance, signature, e-mail, payment or public route; no migration; the renderer
  uses no database, model or float; approvals write only the Phase 213 tables; web panel present.

Earlier harnesses updated for the intended change:

- **Phase 230:** the proposal is a releasable type, the package routes are the only proposal delivery
  route, and the draft forms offer no delivery. The forged-package refusal on an unpriced version is
  unchanged.
- **Phase 231:** the guard refuses a proposal without a complete version, and the route check
  excludes package routes.

## Deployment (performed 2026-12-13; record below)

There is no migration, verifier-pin or grant change: a manual Render API deploy and the Vercel web.
The two can be deployed in either order. Against an older API, `GET /proposals/{id}/packages` returns
404 and the proposal page simply shows no delivery panel; the shared release-package acts refuse
proposal packages until the API is deployed. Checks:
`/healthz` 200, the proposal and release-package routes 401 when logged out, schema 029, and
preservation unchanged.

## Deferred governance item: offline packet ingestion during proposal approval

**Operational restriction (deferred; not enforced by Peak).** Do not run the offline packet
processor (evidence references, review records, source ingestion records) for an engagement while
a proposal package of that engagement is being approved or released. Run it before preparing the
package or after the release; if it ran, recheck the proposal (prepare a new package if the review
shows a blocker).

**Why.** Those writes can change the eligibility of an evidence-based finding, and so whether a
roadmap source is still suitable. They do not take the engagement lock that proposal approval and
release hold (see Limitations). Enforcing the restriction, for example by locking the packet
writers or making ingestion check for open proposal packages, is deferred to a later governance
phase.

## Limitations

- As in Phases 229–231, MySQL row-lock serialization is designed but not empirically demonstrated
  (SQLite harness; static lock-placement check only). The package-hash binding and the unique keys
  remain the backstops.
- **Remaining unprotected path.** Evidence references, review records and source ingestion records
  also feed the assessment's evidence-based findings. They are written only by the offline packet
  processor (`peak/orchestration/packet_processor.py`, through `peak/db/evidence_writer.py`,
  `review_writer.py` and `source_ingestion_writer.py`), never by the consultant API, and those
  writers do not take the engagement lock. A consultant recommendation is only ever written against
  an eligible finding, and an evidence-based finding's eligibility can still change through that
  offline path. Such a change, if it commits during an approval or release, is seen by the next act,
  not that one. Running the packet processor against an engagement with a proposal under approval
  is an operator decision outside the workspace.
- Rendition text equivalence is checked through extracted text, not visual layout.
- Delivery to the client is outside Peak: a consultant downloads the released files. There is no
  client portal or sending.
- A released proposal stays released when a roadmap source later becomes unsuitable. The recheck
  guards approval and release, not the historical record.

## Production cutover and closure (2026-12-13)

**Status: complete. Phase 232 is CLOSED in production**, with first-use approval and release
acceptance deferred (below). This was a deployment only: no migration, verifier-pin, grant or
configuration change. No proposal, package, approval, release or other record was created in
production; no synthetic data.

**Preflight (read-only, 2026-12-13T02:22Z, before the deploy).**
- The repository was clean at `d862360`, with HEAD equal to `origin/main`.
- `/healthz` 200 three times. The API was still `ef9fd2b`: `/proposals/{id}/packages` returned 404,
  and the existing proposal, Final Report and release-package routes returned 401 when logged out.
- Head `029`, 41 base tables. Verifier 462/462 and 11/11, 0 at risk, no warnings. Phase 50 PASS.
  Grants were identical to the Phase 231 post-deploy snapshot.
- All 41 tables matched that snapshot (file SHA-256 `2c6dbe31…b0b1`; table-data digest
  `64d8644e…bb`, recomputed).
- Vercel had deployed `d862360` automatically on push (`success`). Against the Phase 231 API the
  proposal page showed no delivery panel (the review route returned 404), as designed.
- The deferred governance item below was recorded in the docs-only commit `ed0c799`, which became
  the deployed commit.

**Release (as read from Render by the operator).**
- Render API `peak-consultant-api`, deploy `dep-dcf0aodg1s2s73907iqg` of
  `ed0c7996a5d67876fc5e8195bbc350a67507a8f7`, replacing `dep-dceps4afngtc73dsq36g` (`ef9fd2b`).
- Started 2026-12-13T02:39:29Z, finished 02:40:16Z, status **Live**. Auto-Deploy off.
- Startup was normal with repeated health checks returning 200. Logs through 03:29:08Z show
  0 errors, 0 warnings and 0 critical events.

**Post-deploy checks (read-only, 2026-12-13T03:30Z).**
- `/healthz` 200 on three consecutive requests.
- Logged out, `GET` and `POST /proposals/{id}/packages` now return 401 (404 before the deploy). The
  other proposal routes, the Final Report and its package route, and every release-package route
  (record, web, DOCX, Lead approval, final approval, release) return 401. An unknown route
  returns 404.
- The Render deployment of `ed0c799` and the Vercel production deployment of `ed0c799` are both
  `success`.
- Head `029`, 41 base tables. Verifier 462/462 and 11/11, 0 at risk, no warnings. Phase 50 PASS.
- Grants are identical to the Phase 231 post-deploy snapshot.
- All 41 tables are identical to that snapshot in count, checksum, creation time, engine and
  collation. The table-data digest is unchanged at `64d8644e…bb`, and the `proposal_drafts` and
  `roadmap_items` structures are unchanged.
- Row counts: `proposal_drafts` 0; `artifacts`, `artifact_versions`, `artifact_release_packages`
  and `artifact_approvals` 2 each; `artifact_releases` 1. These are the existing Final Report
  records, unchanged.

**Operational snapshot.** This is kept outside Git, in the operator's private snapshot directory
(directory 700, file 600), in the Phase 230 format. No preflight snapshot was saved: nothing changed
between the Phase 231 post-deploy capture and this one.

| File | Captured | File SHA-256 | Table-data digest |
|---|---|---|---|
| `prod_snapshot_232_postdeploy.json` (head 029, 41 tables) | 2026-12-13T03:30:29Z | `e2f52c4ab72709f73dceeae0efaa034b85f2badf2295caa82ccbe1df5bfc8e93` | `64d8644ed1ff7c1e0bfe8cc3e0983e5e6fc41b4a5de9de673d14764504e0d3bb` |

**Deferred first-use acceptance.** This is not unfinished implementation. The behaviour is built and
validated offline (`make validate-phase232`). Production has no proposal, so there is nothing to
package or approve yet. When a consultant first delivers a real proposal, confirm that:
- the delivery panel lists the blockers for an incomplete version, and a complete latest version
  can be packaged;
- the stored web page and DOCX show the same content, exact fees, the estimate qualification for
  hourly pricing, and no identifiers, internal labels or approval history;
- the Lead Consultant approves, a different designated Final Approver approves the same package
  hash, and release is recorded;
- a newer version or a source that is no longer suitable refuses approval and release, while a
  rejection stays possible;
- the released files download only for signed-in consultants, and the Final Report flow is
  unaffected.

**Limitations at closure.**
- MySQL row-lock serialization of proposal approval and release against proposal, roadmap,
  recommendation and observation-review writes is designed but not demonstrated empirically. The
  SQLite harness ignores the engagement row lock and checks only where the lock is placed. The
  package-hash binding and the unique keys remain the backstops.
- **Operational restriction (deferred governance item, above).** Do not run offline packet
  ingestion for an engagement while one of its proposal packages is being approved or released.
  Its evidence, review and source writes do not take the engagement lock. Enforcement is deferred.
- Render details are as read by the operator. Render and Vercel environment settings were not
  inspected directly, and no change was made to them.
