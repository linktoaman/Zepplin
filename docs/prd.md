# Product Requirements Document (PRD)

## Document Metadata

- **Product/Application:** Leave Management Portal
- **Document ID:** PRD-LEAVE
- **Version:** TBD
- **Status:** Draft
- **Owner:** TBD
- **Contributors:** TBD
- **Last Updated:** TBD

---

## 1. Executive Summary

Build a leave management portal where employees of a small business can apply for leave and check the outcome. One designated owner or HR administrator reviews and decides requests in the portal, while checking eligibility and balances against existing records. The portal replaces the current tracker so the administrator does not have to re-enter request details there.

## 2. Problem Statement

The current process is trackable but takes too much administrative time. The main sources of avoidable work are chasing missing information and re-entering requests into the current tracker. Staff experience identifies these problems, but the business has not yet measured the time spent per request.

## 3. Product Vision

Employees submit complete requests and check their status in one place. The administrator reviews the information employees entered, records decisions against the original requests, and keeps control of leave-policy decisions without needing a separate request tracker.

## 4. Goals and Success Measures

### 4.1 Goals

- Reduce average administrator time per leave request by preventing incomplete submissions and eliminating routine re-entry into the tracker.
- Let employees apply for leave, correct pending requests, and check decisions without relying on the administrator for those steps.

### 4.2 Success Measures

| ID | Measure | Baseline | Target | Measurement Method |
|---|---|---:|---:|---|
| KPI-001 | Average active administrator minutes per request | Not yet measured; collect before launch | Pilot average below the pre-launch average | Sample requests before launch and during the pilot. Log active handling time using the same start and end points in both samples, including missing-detail follow-up, re-entry where applicable, manual checks, and decision recording. Compare average minutes per request. |

## 5. Scope

### 5.1 In Scope

- Employee submission for a single full day or a continuous range of full days, with required leave type and dates and an optional note.
- Employee access to their own request status and withdrawal of pending requests before submitting a corrected request.
- Review, approval, and decline by one designated administrator, with an advisory flag for overlapping requests by the same employee.
- Replacement of the current tracker, with migration of pending requests and future approved leave.

### 5.2 Out of Scope

- Half-day and hourly requests, in-place edits to pending requests, and multi-step or manager approval routing.
- Portal-managed balances, automated eligibility checks, accrual, and carryover.
- Decision emails and required external integrations, including payroll or HR systems.
- Migration of older records, which stay in the existing tracker for reference.

## 6. Personas and Users

### PERSONA-001 — Employee

- **Description:** An employee applying for leave at the business.
- **Primary Need:** Submit a full-day request, correct it before review if needed, and see the decision.
- **Key Pain Point:** An incomplete request can lead to follow-up before processing.

### PERSONA-002 — Designated Administrator

- **Description:** The single designated owner or HR administrator who reviews all requests.
- **Primary Need:** Review complete requests and record decisions without copying the details into the current tracker.
- **Key Pain Point:** Chasing missing information and re-entering details takes administrative time.

## 7. Assumptions and Dependencies

### Assumptions

- ASM-001 — A request's start and end dates are inclusive for overlap detection (assumption). This does not determine which days count against leave entitlement; see OQ-002.
- ASM-002 — Request changes are permitted only for the role and status described in this document. Post-decision changes and withdrawals are not assumed to be supported (assumption); see OQ-003.

### Dependencies

- DEP-001 — The administrator needs continued access to the existing records used to check leave eligibility and balances.
- DEP-002 — Migration needs access to the current tracker and a way to match each migrated request to the correct employee account.
- DEP-003 — The business needs to supply the leave types shown on the request form and confirm how to run the pre-launch and pilot measurement samples.

## 8. Functional Requirements

### PRD-FR-001 — Submit a Leave Request

- **Priority:** Must
- **Feature:** FEAT-001
- **Persona:** PERSONA-001

**Requirement**

The system shall let an employee submit a single full day or a continuous range of full days by supplying a leave type and dates, with an optional note.

**Business Rationale**

Capturing complete requests at submission reduces follow-up and gives the administrator a record they can review without re-entry.

**Acceptance Criteria**

1. Submitting a valid single-day or multi-day request without a note creates a Pending request linked to the employee and shows it in the employee's request list.
2. If a note is supplied, it is saved with the request and is visible to the administrator during review.
3. A missing leave type, missing date, or end date earlier than the start date prevents submission, identifies the field to correct, and creates no request.

---

### PRD-FR-002 — View Request Status

- **Priority:** Must
- **Feature:** FEAT-001
- **Persona:** PERSONA-001

**Requirement**

The system shall show employees the current status of their own requests in the portal.

**Acceptance Criteria**

1. An employee can distinguish Pending, Approved, Declined, and Withdrawn requests in their request list.
2. After the administrator records a decision, reopening the request shows the saved outcome without relying on an email.

### PRD-FR-003 — Withdraw a Pending Request

- **Priority:** Must
- **Feature:** FEAT-001
- **Persona:** PERSONA-001

**Requirement**

The system shall let employees withdraw their own pending requests and submit corrected details as a new request rather than editing the original.

**Acceptance Criteria**

1. Withdrawing a Pending request changes its status to Withdrawn and removes it from the administrator's pending queue.
2. A corrected submission creates a separate Pending request without changing the original request's details.
3. If the administrator has already decided the request when the employee attempts withdrawal, the portal rejects the withdrawal and does not change the recorded outcome.

### PRD-FR-004 — Review and Decide Requests

- **Priority:** Must
- **Feature:** FEAT-002
- **Persona:** PERSONA-002

**Requirement**

The system shall let the designated administrator review pending requests and record an approval or decline after checking eligibility and balances manually.

**Acceptance Criteria**

1. The administrator can open a Pending request and see the employee, leave type, dates, and any note without copying the request into the old tracker.
2. Saving an approval or decline on a Pending request removes it from the pending queue and shows the corresponding outcome to the employee.
3. A decision does not calculate or update a leave balance. If the employee has already withdrawn the request, a decision attempt is rejected and the status remains Withdrawn.

### PRD-FR-005 — Flag Overlapping Leave

- **Priority:** Must
- **Feature:** FEAT-002
- **Persona:** PERSONA-002

**Requirement**

The system shall flag overlapping Pending or Approved requests for the same employee to the administrator without blocking submission.

**Acceptance Criteria**

1. If a new request shares a date with an existing Pending or Approved request for the same employee, the new request is accepted and its review view shows an overlap flag.
2. A date match with only a Declined or Withdrawn request, or with a request for another employee, does not trigger the flag.

### PRD-FR-006 — Carry Forward Active Leave Records

- **Priority:** Must
- **Feature:** FEAT-003
- **Persona:** PERSONA-002

**Requirement**

The system shall support bringing pending requests and future approved leave from the old tracker into the portal for cutover.

**Acceptance Criteria**

1. The requests selected for migration appear against the correct employee with matching leave type, dates, and Pending or Approved status, without creating duplicates.
2. A migrated Pending request can be decided in the portal without employee resubmission. Migrated Approved leave is visible to the employee and is considered by the overlap check.
3. Older records outside the migration scope remain in the old tracker and are not loaded into the portal.

## 9. Non-Functional Requirements

### PRD-NFR-001 — Protect Employee Request Data

- **Category:** Security
- **Priority:** Must

**Requirement**

The system shall require authenticated access and enforce request ownership and role permissions for every request read or update: employees can access only their own requests, and only the designated administrator can access the review queue or record decisions.

**Acceptance Criteria**

1. Tests using two employee accounts confirm that neither can read or change the other's request, including through a direct URL or request identifier.
2. Tests confirm that unsigned-in users cannot access leave data and that an employee account cannot open the administrator queue or record a decision.

## 10. User Journeys

### JOURNEY-001 — Apply and Check the Decision

1. The employee selects a leave type, enters a single full day or continuous date range, and optionally adds a note.
2. The portal saves the complete request as Pending.
3. After the administrator records a decision, the employee sees Approved or Declined in the portal.

**Related Requirements:** PRD-FR-001, PRD-FR-002, PRD-FR-004, PRD-NFR-001

### JOURNEY-002 — Correct a Pending Request

1. The employee opens their Pending request and withdraws it.
2. The employee submits a new application with the corrected details.
3. Only the new request remains in the administrator's pending queue.

**Related Requirements:** PRD-FR-001, PRD-FR-003, PRD-NFR-001

### JOURNEY-003 — Review a Request

1. The designated administrator opens the pending queue and reviews the request, including any overlap flag.
2. The administrator checks eligibility and balances against existing records.
3. The administrator approves or declines the request in the portal without copying the details into the old tracker.

**Related Requirements:** PRD-FR-004, PRD-FR-005, PRD-NFR-001

## 11. Feature Breakdown

### FEAT-001 — Employee Leave Requests

- **Summary:** Apply for leave, see status, and withdraw pending requests.
- **Priority:** Must
- **Related Requirements:** PRD-FR-001, PRD-FR-002, PRD-FR-003, PRD-NFR-001
- **Expected Spec File:** `specs/FEAT-001-employee-leave-requests.spec.md`

### FEAT-002 — Administrator Review

- **Summary:** Review pending requests and overlap flags, then record decisions after manual checks.
- **Priority:** Must
- **Related Requirements:** PRD-FR-004, PRD-FR-005, PRD-NFR-001
- **Expected Spec File:** `specs/FEAT-002-administrator-review.spec.md`

### FEAT-003 — Tracker Cutover

- **Summary:** Carry pending and future approved leave into the portal while retaining older records in the old tracker.
- **Priority:** Must
- **Related Requirements:** PRD-FR-006, PRD-NFR-001
- **Expected Spec File:** `specs/FEAT-003-tracker-cutover.spec.md`

## 12. Constraints

- CON-001 — No external integration is required for the first release; the administrator checks eligibility and balances separately.
- CON-002 — No fixed deadline, budget cap, or special hosting, privacy, or retention requirements were identified. Standard employee-data protections apply; operational details are tracked in OQ-004 and OQ-007.

## 13. Risks

| ID | Risk | Impact | Likelihood | Mitigation |
|---|---|---|---|---|
| RISK-001 | Manual eligibility and balance checks may limit the time savings even if follow-up and re-entry decline. | Smaller improvement in administrator time | Unmeasured | Log handling time by activity in both samples so the team can see where time was saved and where work remains. |
| RISK-002 | Missing, duplicated, or misassigned migrated records may lead to incorrect decisions or missed overlap flags. | Incorrect request status or review information | Unmeasured | Reconcile migrated requests against the tracker before switching to the portal. |
| RISK-003 | With one designated reviewer, requests may wait when that person is unavailable. | Delayed decisions | Unmeasured | Agree on how to handle reviewer absence before rollout; see OQ-008. |

## 14. Open Questions

| ID | Question | Owner | Status | Decision/Due Date |
|---|---|---|---|---|
| OQ-001 | Which leave types should appear at launch, and who maintains the list? | TBD | Open | TBD |
| OQ-002 | Are past dates, weekends, or holidays valid in requests, or should any of these be blocked before review? | TBD | Open | TBD |
| OQ-003 | How should the business handle changes or cancellations after a decision, and should employees see a reason when declined? | TBD | Open | TBD |
| OQ-004 | How will portal accounts be provisioned, recovered, and revoked without a required sign-in integration? | TBD | Open | TBD |
| OQ-005 | What migration method and cutover date define future approved leave, and should approvals already underway at cutover be included? | TBD | Open | TBD |
| OQ-006 | Which employees and sampling windows will be used for the pilot, and what sample is sufficient for comparing average handling time? | TBD | Open | TBD |
| OQ-007 | What standard retention, deletion, and access rules apply to request notes and records kept in the old tracker? | TBD | Open | TBD |
| OQ-008 | What is the review procedure when the designated administrator is unavailable? | TBD | Open | TBD |
| OQ-009 | Who owns employee onboarding and support during the pilot and after cutover? | TBD | Open | TBD |

## 15. Release and Rollout Considerations

- **Target Release:** First release; no fixed date.
- **Rollout Approach:** Measure the current process before launch, then compare the results with pilot handling time. The pilot cohort and sampling windows are open under OQ-006.
- **Migration Considerations:** Move pending requests and future approved leave; retain older records in the existing tracker. Reconcile the migrated records before making the portal the active tracker. Confirm the migration method and cutover rules in OQ-005.
- **Training/Support Considerations:** Recommended rollout step (assumption): provide brief employee instructions for applying, withdrawing, and checking status, plus a review checklist for the administrator. Support ownership is open under OQ-009.

## 16. Definition of Product Success

The product is successful when:

- Average active administrator minutes per request in the pilot are lower than the pre-launch baseline, measured consistently.
- Employees submit complete requests and check decisions in the portal, and the administrator no longer re-enters new requests into the old tracker.
- All Must-priority requirements are accepted.
- Required quality, security, and compliance outcomes are evidenced.

## 17. Approval

| Role | Name | Decision | Date |
|---|---|---|---|
| Product Owner | TBD | Pending | TBD |
| Business Sponsor | TBD | Pending | TBD |