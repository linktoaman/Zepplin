# Leave tracker cutover and pilot handoff

This runbook does not authorize a production switch. Record approvals in the
restricted launch record. Use the [CSV contract and CLI setup](cutover-csv.md)
for file normalization, command options, privileges, and report semantics, and
the [release runbook](release-runbook.md) for deployment readiness.

## Before freezing the tracker

| Role | Accountable action |
| --- | --- |
| Technical operator | Rehearse and run the CLI with the dedicated operator credentials; record run IDs, counts, and exceptions; stop on any unresolved discrepancy. |
| Legacy tracker custodian | Confirm the authoritative source, freeze updates, certify the final export and exclusions, and maintain authorized historical access. |
| Designated administrator | Verify employee, leave type, and status mappings with the custodian; review row-level reconciliation; sign the switch decision. |
| HR records custodian and security reviewer | Confirm classification, note handling, authorized access, retention, and disposal before any real export is made. |
| Product owner and designated administrator | Agree on the pilot and timing sample; name onboarding and support owners and their escalation contacts. |

- Record the named owners and exception contacts, the exact freeze and switch
  windows with business time zone, and the approved local cutover date
  (`YYYY-MM-DD`). Agree on the raw export columns, stable source key and
  namespace, and verified one-to-one target resolution for each source token
  (ARC-OQ-005). Do not guess from names or re-key a conflicting record.
- Confirm scope with the custodian: carry forward all Pending requests and
  Approved requests whose end date is on or after the cutover date, including
  leave already underway. Keep earlier Approved requests and all Declined and
  Withdrawn requests in the legacy tracker for reference (ARD-DEC-004).
- Confirm the real-export controls under ARC-OQ-006. Default to omitting notes;
  preserve them only with explicit HR approval and the documented CLI option.
  Keep the raw export, normalized copy, mapping files, and row reports on
  approved encrypted restricted storage. Use the private `0700` report
  directory and verify reports are `0600`; don't attach sensitive artifacts
  to tickets, send them to shared logs, or check them into source control.
- Rehearse on staging PostgreSQL with synthetic accounts, types, and records
  only. Exercise the operator role, preview/import/reconcile, an Approved row
  ending on the cutover date, and an older exclusion. Confirm that an invalid
  batch and changed data for an existing key do not write requests, that an
  identical rerun preserves portal decisions and withdrawals, and that a
  simulated mismatch produces a hold. Use synthetic employee and administrator
  sessions to check the queue, source marker, and Approved overlaps. Keep real
  export files, notes, mappings, and report rows out of staging.

## Freeze, import, and reconcile

1. The custodian pauses legacy updates and records the freeze time and time
   zone. Keep portal submissions and decisions closed to users while checking
   the cutover. Communicate the pause and support contact; do not record the
   same work in both systems.
2. Obtain the restricted final export from the custodian. Record its version
   or checksum and source-row total. Adapt it to the normalized CSV, verify
   mappings against provisioned employee accounts and active leave types,
   and record the normalized CSV and mapping versions or checksums. Verify the
   operator environment points to the intended PostgreSQL database.
3. From the repository root, run `python -m backend.tools.leave_cutover
   preview` with the approved `--csv`, `--source-namespace`, `--cutover-date`,
   `--employee-map`, `--leave-type-map`, and optional approved options from the
   CSV contract. Compare eligible and excluded counts against an independent
   count from the final export. Resolve every diagnostic with the custodian
   and administrator, record approved corrections, and rerun preview on the
   corrected inputs. Do not proceed with invalid rows or disputed scope.
4. Run `import` with the same approved arguments. Record the run ID, outcome,
   eligible/excluded/invalid counts and inserted/already-imported counts.
   Verify the successful audit event against the import run ID and make sure
   inserted plus already imported equals eligible. On a report failure the
   transaction may already have committed: check the run ID and audit before
   retrying the identical inputs, following the CSV contract.
5. Run `reconcile` with those same arguments and **without** `--post-launch`.
   The administrator and custodian cross-check all eligible source keys against
   the restricted row report: owner, type, start and end dates, expected and
   current status, and disposition. Confirm source totals, that exclusions
   stayed out of the portal, that all eligible keys matched, and that no
   missing, mismatched, or out-of-scope rows remain. Save the report run IDs,
   verified counts, and reviewer names in the restricted launch record. Retain
   links to the restricted evidence, not plain-text request details in the
   announcement or tracking ticket.
6. Verify the deployed portal is reachable over HTTPS and that the designated
   administrator can open migrated Pending requests from **Pending queue**.
   With authorized read-only checks, confirm an employee can see their own
   carried-forward request and its **Source** marker, and that an applicable
   migrated Approved request appears in the overlap list. Do not make trial
   decisions or withdrawals on real requests to check the release. Record
   unavailable sample cases and link the equivalent staging evidence.

## Hold or switch

- **Hold** on a mismatch, unexpected count, failed check, missing evidence,
  or unresolved exception. Keep the portal closed and the legacy update pause
  in place. Have the operator, custodian, and administrator investigate using
  the source and audit evidence. Do not edit lineage, bypass strict
  reconciliation, or import under a new key to hide a conflict. Resolve the
  discrepancy and rerun the affected checks before authorizing any resumption
  or switch. If the switch is deferred after resolution, obtain explicit
  approval to resume **only** the legacy tracker and require a new freeze,
  final export, and reconciliation for the rescheduled cutover.
- **Switch** only after the operator signs off the technical checks, the
  custodian confirms the export and reconciled scope, and the designated
  administrator records formal approval. In the restricted launch record,
  capture names, approval timestamps with time zone, reconciliation evidence,
  launch decision, and effective switch time. Open the portal at that time and
  announce it as the sole active tracker. Keep the legacy tracker read-only
  for authorized historical reference; never resume dual entry. Keep the
  existing HR policy and official leave balances available through their
  current channels; the portal does not calculate balances or eligibility.
- Apply the confirmed HR retention and disposal schedule to exports, mapping
  files, reports, and temporary copies. Record who verified deletion and when
  it occurred, and keep authorized historical records and required audit
  evidence for their approved retention periods.

## Pilot measurement and user handoff

- **Agree before sampling:** The product owner and administrator record the
  cohort, baseline and pilot windows, sample size and selection method,
  timekeeper, and named onboarding/support owners and escalation route. Close
  PRD OQ-006/OQ-009 and ARC-OQ-008 before the applicable baseline and pilot
  windows. Keep both samples comparable and note differences in request mix
  or incomplete cases rather than treating missing measurements as zero.
- **Measure the baseline before launch** in the old process and repeat during
  the agreed pilot in the active portal process. Use the same endpoints: the
  first active administrator work on a received request through recording its
  final decision. Add active minutes across work sessions, including chasing
  missing details, re-entry where applicable, manual policy/balance and
  overlap checks, and recording the decision. Pause the timer while waiting
  or doing unrelated work. Keep a restricted manual tally with minimal data;
  no product telemetry dashboard is needed.
- **Compare** total active minutes divided by the count of sampled completed
  requests in each window. Record both counts and averages, any comparability
  limits, and the result. Success means the pilot average is below the
  baseline average; no preset percentage reduction applies.
- **Employees:** Sign in and choose **My requests** → **Apply for leave**.
  Choose a type and full-day start/end dates, add a note if needed, and
  submit. Open the request from **My requests** to check current status. To
  cancel a Pending request, open it, choose **Withdraw request**, and confirm;
  contact the named support owner for other corrections or access help. Do
  not re-enter carried-forward requests.
- **Administrator:** Check **Pending queue**, open the request, and verify
  employee, type, dates, source, and any necessary note. Review overlap
  summaries and check official balances and policy outside the portal;
  follow up on missing information. Approve or decline only while Pending,
  confirm the action, and verify the resulting status. If it has changed,
  refresh and review the current state instead of repeating the decision.
