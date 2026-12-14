# Architecture Requirements Document (ARD)

## Document Metadata

- **Product/Application:** Leave Management Portal
- **Document ID:** ARD-LEAVE
- **Version:** TBD (ARC-OQ-001)
- **Status:** Draft
- **Architecture Owner:** TBD (ARC-OQ-001)
- **Contributors:** TBD (ARC-OQ-001)
- **Last Updated:** TBD (ARC-OQ-001)
- **Reference PRD:** `PRD.md`

---

## 1. Architecture Summary

Deploy one managed cloud application: FastAPI serves the React build and the API from the same origin, backed by managed PostgreSQL. PostgreSQL becomes the system of record for active leave requests after cutover. A technical operator imports pending requests and approved leave that has not ended before cutover, then reconciles the import with the designated administrator. Older records stay in the legacy tracker.

Employees sign in to submit, view, and withdraw their own pending requests. The designated administrator checks eligibility and balances against existing records and records approvals or declines in the portal. The portal flags overlapping leave without blocking submission. There is no runtime integration with the tracker, HR, payroll, or a company identity provider.

## 2. Architecture Drivers

- PRD-FR-001 — Capture leave type and full-day dates, plus an optional note, without administrative re-entry.
- PRD-FR-002 — Show employees current request status in the portal without decision email.
- PRD-FR-003 and PRD-FR-004 — Resolve competing withdrawals and decisions without overwriting the outcome that saved first.
- PRD-FR-005 — Flag same-employee overlap with Pending or Approved leave without blocking submission.
- PRD-FR-006 — Carry forward in-scope records against the correct employee without duplicates or resubmission.
- PRD-NFR-001 — Require authentication and enforce employee ownership and administrator permissions on the server.
- CON-001 — Keep eligibility and balance checks manual; no required external business-system integration.
- CON-002 — Standard employee-data protections apply; no fixed deadline, budget cap, or special hosting, privacy, or retention requirement was identified.
- KPI-001 — Compare pre-launch and pilot average active administrator minutes per request using the same measurement method. The architecture removes routine re-entry but does not assume a measured baseline or a percentage improvement.

## 3. Architecture Principles

1. Keep one authoritative record for each active request. After cutover, record new requests and decisions in the portal, not in both systems.
2. Enforce access, input validation, and status transitions on the server; browser controls are for usability, not authorization.
3. Reuse established repository and platform patterns where appropriate.
4. Keep presentation, orchestration, domain, integration, and persistence concerns separated.

## 4. System Context

### 4.1 Actors

- **Employee** — Sets a portal password, submits full-day leave requests, checks personal request status, and withdraws pending requests before resubmitting corrections.
- **Designated administrator** — Reviews all pending requests, checks policy and balances outside the portal, records decisions, and creates, resets, or disables employee accounts.
- **Technical operator** — Runs and reconciles the cutover import with the administrator and operates the cloud deployment. Operator access does not grant portal approval authority.

### 4.2 External Systems

| ID | System | Purpose | Interface | Owner |
|---|---|---|---|---|
| EXT-001 | Legacy leave tracker | One-time source of pending and qualifying approved records; reference for older records after cutover | CSV file via technical operator; no live connection | Business tracker custodian, named owner TBD (ARC-OQ-005) |
| EXT-002 | Existing eligibility and balance records | Authoritative inputs for manual policy and balance checks | Administrator reads records outside the portal; no software interface | HR records custodian, named owner TBD (ARC-OQ-004) |
| EXT-003 | Managed cloud platform | Runs the application and PostgreSQL; provides secret storage, backups, and operational telemetry | Provider infrastructure and operations interfaces; private database connection proposed in ARD-SEC-003 | Technical operator; provider TBD (ARC-OQ-002) |

## 5. Technology Stack

| Layer | Technology | Version/Constraint | Rationale |
|---|---|---|---|
| Frontend | React | Use the repository-supported React stack; exact versions TBD (ARC-OQ-002) | Mandated frontend stack; serve compiled assets from FastAPI. |
| Backend | FastAPI | Use the repository-supported FastAPI stack; exact versions TBD (ARC-OQ-002) | Mandated API stack; serves the React build and same-origin API. |
| Data | Managed PostgreSQL | Provider-supported major version TBD (ARC-OQ-002) | Relational constraints and transactions support ownership, status transitions, and deduplicated imports. |
| Hosting | Managed cloud application platform | One deployable application image and managed PostgreSQL; provider and region TBD (ARC-OQ-002) | Keeps hosting and operations simple for a small business without self-managing database servers. |

## 6. Logical Architecture

### 6.1 Components

#### COMP-001 — React Portal

- **Responsibility:** Present sign-in and password setup, employee application and status views, and administrator review and account management views.
- **Inputs:** User actions and FastAPI responses.
- **Outputs:** Same-origin API requests and user-facing confirmation or validation messages.
- **Dependencies:** COMP-002, COMP-003.
- **Repository Area:** `TBD` (ARC-OQ-002).

#### COMP-002 — FastAPI Leave Service

- **Responsibility:** Serve the React build, validate leave requests, enforce ownership and status rules, expose the administrator queue, and derive overlap flags.
- **Inputs:** Authenticated leave requests and account context from COMP-003.
- **Outputs:** Authorized request views, field errors, persisted state changes, and audit events.
- **Dependencies:** COMP-003, COMP-004.
- **Repository Area:** `TBD` (ARC-OQ-002).

#### COMP-003 — Account and Session Service

- **Responsibility:** Provision employee accounts, issue and redeem password setup links, authenticate sessions, and revoke access on reset or disable. Runs inside FastAPI.
- **Inputs:** Administrator actions, setup tokens, employee-chosen passwords, and session cookies.
- **Outputs:** Account and session state, setup links shown to the administrator for private delivery, caller identity and role, and account audit events.
- **Dependencies:** COMP-004 and the platform secret store.
- **Repository Area:** `TBD` (ARC-OQ-002).

#### COMP-004 — PostgreSQL Persistence

- **Responsibility:** Persist accounts, leave types, leave records, authentication state, audit events, and import lineage. Enforce ownership references, valid row constraints, and source-key uniqueness.
- **Inputs:** Application and import transactions.
- **Outputs:** Committed records, query results, and transaction outcomes.
- **Dependencies:** Managed PostgreSQL from EXT-003.
- **Repository Area:** `TBD` for schema and migrations (ARC-OQ-002).

#### COMP-005 — Cutover Import Utility

- **Responsibility:** Validate, preview, and import an operator-supplied CSV and produce reconciliation results. It is not a public portal endpoint.
- **Inputs:** CSV export, cutover business date, and verified employee and leave-type mappings.
- **Outputs:** Validation results, imported request records, import audit metadata, and a reconciliation report.
- **Dependencies:** EXT-001, COMP-004, and administrator sign-off.
- **Repository Area:** `TBD` (ARC-OQ-002).

### 6.2 Data Flow

1. FastAPI serves React and resolves the signed-in user for protected API calls. The administrator privately shares setup links; employees choose their passwords directly in the portal.
2. React sends the selected leave type, dates, and optional note. FastAPI derives the employee from the session, validates the input, and saves a Pending record and its audit event before returning success.
3. The employee reads their own requests. The administrator reads the Pending queue and sees an advisory flag if another Pending or Approved request for that employee shares an inclusive calendar date. The administrator checks EXT-002 separately.
4. The administrator decides or the employee withdraws a request. A conditional transaction changes status only if the record is still Pending; it commits the audit event with the change. The losing action in a race receives a stale-state response and does not alter the outcome.
5. At cutover, the operator validates, imports, and reconciles the selected records. Imported Pending requests enter the review queue; imported Approved requests appear in employee history and participate in overlap detection.

## 7. Architecture Decisions

### ARD-DEC-001 — Single Same-Origin Deployment

- **Status:** Accepted
- **Related Requirements:** PRD-FR-001, PRD-FR-002, PRD-FR-004, PRD-NFR-001

**Decision**

Deploy React assets and FastAPI together as one application image on a managed platform. Use managed PostgreSQL for persistent state.

**Rationale**

One origin simplifies browser session handling and avoids separate frontend and API deployments for the first release.

**Consequences**

- Release and roll back the frontend and API together. Database schema compatibility must be checked separately.

**Alternatives Considered**

- Separate deployments behind a shared origin or on different origins were not chosen because they add operational or browser configuration complexity.

### ARD-DEC-002 — Administrator-Managed Accounts

- **Status:** Accepted
- **Related Requirements:** PRD-NFR-001

**Decision**

The designated administrator creates, resets, and disables employee accounts. The portal generates expiring, single-use password setup links for the administrator to share privately. Employees set their own passwords. There is no self-registration, email recovery, or SSO dependency.

**Rationale**

This keeps access under business control without requiring an integration or exposing employee passwords to the administrator.

**Consequences**

- The business needs a private delivery channel and an administrator recovery procedure. The latter is open in ARC-OQ-003.

**Alternatives Considered**

- Temporary passwords require handling a reusable credential. Automated recovery email requires a delivery dependency not selected for launch.

### ARD-DEC-003 — Transactional Request Lifecycle and Advisory Overlap

- **Status:** Proposed
- **Related Requirements:** PRD-FR-001, PRD-FR-002, PRD-FR-003, PRD-FR-004, PRD-FR-005, PRD-NFR-001

**Decision**

Use `Pending → Approved`, `Pending → Declined`, and `Pending → Withdrawn` as the supported transitions. Enforce role, ownership where applicable, and current status in the write path. Treat dates as inclusive for overlap detection (PRD ASM-001); derive flags from current records instead of storing a flag that can become stale (assumption). Do not calculate entitlement, edit pending requests in place, or support post-decision changes unless the product decision changes (PRD ASM-002).

**Rationale**

A conditional write prevents a stale page from overwriting a saved outcome. A derived flag reflects current Pending and Approved records, including imports, without becoming a policy gate.

**Consequences**

- A stale attempt must refresh the affected record. Unresolved calendar validation and post-decision procedures are tracked in ARC-OQ-004.

**Alternatives Considered**

- UI-only status checks do not protect against simultaneous writes. Blocking overlapping requests conflicts with PRD-FR-005.

### ARD-DEC-004 — Operator-Led CSV Cutover

- **Status:** Accepted
- **Related Requirements:** PRD-FR-006, PRD-NFR-001

**Decision**

Use a restricted operator-run CSV import and reconcile it with the designated administrator. Include all pending requests and approved requests whose inclusive end date is on or after the cutover business date. Leave older and otherwise out-of-scope records in the legacy tracker.

**Rationale**

A one-time import preserves unresolved requests and current or future approved leave without adding a live integration or permanent import page.

**Consequences**

- Employee and leave-type mappings, a stable source key, and a cutover date are needed. The administrator verifies the reconciliation before switching the active tracker.

**Alternatives Considered**

- An administrator upload screen adds a standing access surface. Manual re-entry adds work and increases transcription risk.

### ARD-DEC-005 — Managed Operations and Release Controls

- **Status:** Accepted
- **Related Requirements:** PRD-NFR-001, PRD-FR-006

**Decision**

Use local development, persistent synthetic-data staging, and production. Define managed application, database, and backup settings in version-controlled infrastructure as code. Keep secret values in the platform secret store. Apply the release checks and evidence requirements in Sections 10, 11, and 14.

**Rationale**

A reproducible staging environment lets the operator rehearse release, recovery, and cutover without exposing employee data.

**Consequences**

- Staging and production require separate database instances, credentials, and configuration. Provider and tooling details are open in ARC-OQ-002.

**Alternatives Considered**

- Console-only configuration is harder to reproduce. Local-only rehearsals do not exercise the managed deployment and recovery paths.

### ARD-DEC-006 — Existing HR Retention Policy

- **Status:** Accepted
- **Related Requirements:** PRD-FR-006, PRD-NFR-001

**Decision**

Apply the existing HR retention policy to leave requests, optional notes, and records left in the old tracker. Confirm the schedule and deletion procedure before launch.

**Rationale**

Moving active records to the portal must not silently change the business's retention obligations.

**Consequences**

- Account, audit, backup, and import-artifact retention also need explicit handling before launch; see ARC-OQ-006.

**Alternatives Considered**

- Separate schedules or ad hoc deletion were not chosen for leave records because the existing HR policy governs both systems.

## 8. API and Integration Architecture

The operation names and versioning below are proposed contracts (assumption); finalize them with the feature specifications under ARC-OQ-002. All browser API calls are same-origin.

### ARD-API-001 — Employee Leave Requests

- **Type:** REST
- **Operation/Topic:** `GET /api/v1/leave-types`; `GET /api/v1/requests`; `POST /api/v1/requests`; `GET /api/v1/requests/{id}`; `POST /api/v1/requests/{id}/withdraw`
- **Provider:** COMP-002
- **Consumers:** COMP-001 employee views
- **Authentication:** Active portal session and employee ownership for request-specific access
- **Versioning:** `/api/v1`

**Request/Input Contract**

Submission contains a leave-type identifier, start and end calendar dates, and an optional note. Use the same start and end date for a single full day. The server derives employee identity and initial status; the caller cannot supply either.

**Response/Output Contract**

Return selectable leave types or the employee's request summaries and details, with request ID, leave type, dates, and current status. Confirm submission or withdrawal only after commit.

**Error Handling**

Return field-level validation errors for invalid input, deny unauthenticated requests, and do not disclose whether another employee's request exists. Return a conflict for a non-Pending withdrawal. Do not automatically retry a submission after an ambiguous response; refresh the request list first. Matching dates are not an idempotency key and must not block submission.

### ARD-API-002 — Administrator Review

- **Type:** REST
- **Operation/Topic:** `GET /api/v1/admin/requests`; `GET /api/v1/admin/requests/{id}`; `POST /api/v1/admin/requests/{id}/decision`
- **Provider:** COMP-002
- **Consumers:** COMP-001 administrator views
- **Authentication:** Active session with designated administrator authorization
- **Versioning:** `/api/v1`

**Request/Input Contract**

Read the Pending queue or a request by ID. The decision action accepts Approved or Declined; eligibility and balances are checked outside the portal.

**Response/Output Contract**

Return the queue or review details with employee, leave type, dates, any note, and overlap indicator, or the committed decision status.

**Error Handling**

Reject unauthorized access, invalid outcomes, and decisions on requests no longer Pending. A repeated or stale decision does not create a second state change or decision audit event. Refresh after a conflict or ambiguous response.

### ARD-API-003 — Account and Session Management

- **Type:** REST
- **Operation/Topic:** `POST /api/v1/auth/sign-in`; `POST /api/v1/auth/sign-out`; `POST /api/v1/auth/password-setup`; `POST /api/v1/admin/accounts`; `POST /api/v1/admin/accounts/{id}/reset`; `POST /api/v1/admin/accounts/{id}/disable`
- **Provider:** COMP-003
- **Consumers:** COMP-001 sign-in, password setup, and administrator account views
- **Authentication:** Administrator session for account changes; credentials for sign-in; expiring single-use token for password setup; session for sign-out
- **Versioning:** `/api/v1`

**Request/Input Contract**

Accept employee identifiers for provisioning, credentials for sign-in, and a setup token and employee-chosen password for setup or reset. Credential policy and initial administrator provisioning are TBD under ARC-OQ-003.

**Response/Output Contract**

Return a session cookie on successful sign-in, account action confirmation, or a new setup link to the authorized administrator for private delivery. Do not return the token through a subsequent account read.

**Error Handling**

Use generic sign-in and token failures, rate-limit attempts, and reject expired, superseded, or already-used tokens. Consume a valid token atomically with password update. Do not automatically retry setup or reset; the operator can confirm account state and the administrator can deliberately issue a replacement link.

### ARD-API-004 — Cutover CSV

- **Type:** File
- **Operation/Topic:** Operator-run validation, import, and reconciliation of the cutover CSV
- **Provider:** EXT-001 supplies the export; COMP-005 provides validation and load results
- **Consumers:** Technical operator and designated administrator
- **Authentication:** Restricted export access and operator import credentials; no browser upload route
- **Versioning:** Document the accepted CSV schema for the cutover run; source columns and source-key format TBD (ARC-OQ-005)

**Request/Input Contract**

Require a stable source key per row, a mapped employee identifier and leave type, start and end dates, and source status. Handle optional source notes only under the agreed mapping and HR data policy. Supply the cutover business date separately.

**Response/Output Contract**

Produce counts of eligible, excluded, invalid, inserted, and already-imported rows, with enough restricted row-level detail to reconcile employee, type, dates, and status. Keep note text and credentials out of reports and logs.

**Error Handling**

Do not commit a batch with unresolved mapping errors, malformed eligible rows, or conflicting source keys. An identical rerun does not duplicate records. Stop and reconcile if the same key carries changed source data; do not overwrite portal decisions or withdrawals on rerun.

## 9. Data Architecture

Classifications below are proposed (assumption); confirm against the existing HR policy in ARC-OQ-006. Store leave dates as calendar dates and keep them distinct from audit timestamps and the cutover business date.

### DATA-001 — Portal Accounts and Authentication State

- **Purpose:** Identify users and manage role, active state, credentials, sessions, and setup tokens.
- **System of Record:** Portal PostgreSQL.
- **Classification:** Restricted.
- **Retention:** Account lifecycle and authentication record lifetimes TBD (ARC-OQ-003, ARC-OQ-006). Revocation must not orphan leave history.
- **Key Relationships:** Account owns requests and may be the actor for audit events. Sessions and setup tokens reference the account.

### DATA-002 — Leave Requests and Notes

- **Purpose:** Store employee, leave type, dates, optional note, and status.
- **System of Record:** Portal PostgreSQL for native and migrated requests after cutover.
- **Classification:** Confidential; optional notes treated as Restricted because employees may include sensitive information (assumption).
- **Retention:** Existing HR policy; exact schedule and deletion procedure TBD before launch (ARC-OQ-006).
- **Key Relationships:** Each request references one employee and one leave type. A migrated request has a unique source key in its source namespace.

### DATA-003 — Leave Type Catalog

- **Purpose:** Provide valid selectable types and consistent mapping during import.
- **System of Record:** Portal PostgreSQL, populated from business-approved configuration (assumption).
- **Classification:** Internal.
- **Retention:** Preserve referenced types for retained requests; catalog retirement procedure TBD (ARC-OQ-004, ARC-OQ-006).
- **Key Relationships:** A leave type can be referenced by multiple requests and legacy type mappings.

### DATA-004 — Audit and Import Lineage

- **Purpose:** Explain who changed account or request state and what was imported, without copying sensitive payloads.
- **System of Record:** Portal PostgreSQL for audit and source lineage; restricted operator storage for reconciliation artifacts (assumption).
- **Classification:** Confidential.
- **Retention:** Access rules, retention schedule, and cleanup of temporary CSVs and reports TBD (ARC-OQ-006).
- **Key Relationships:** Events identify actor or operator, time, action, target or run ID, and outcome. Lineage links legacy source keys to portal requests.

### DATA-005 — Legacy History and Policy Records

- **Purpose:** Retain older leave history and support manual balance and eligibility checks.
- **System of Record:** EXT-001 for non-migrated history; EXT-002 for eligibility and balance information.
- **Classification:** Confidential; sensitive notes handled as Restricted (assumption).
- **Retention:** Existing HR policy and applicable business record procedures, confirmed before launch (ARC-OQ-006).
- **Key Relationships:** Employee mappings connect selected source rows to portal accounts for cutover only. No runtime lookup or synchronization.

### Data Migration

- **Required:** Yes.
- **Approach:** Rehearse with synthetic data in staging. Provision and verify employee mappings first. At cutover, pause updates to the legacy request tracker for the final export (assumption), confirm the business date and time zone, and dry-run validation. Include every Pending row and Approved rows with an end date on or after cutover. Validate unique source keys, eligible statuses, employee and type mappings, and date ordering before committing the batch. Use a source-key uniqueness constraint and preserve lineage for safe reruns. Reconcile counts and record details against the source with the designated administrator. Open the portal as the active tracker only after reconciliation. Keep excluded records in the legacy tracker for reference; do not resume dual entry. Cutover timing, source mapping, and exception handling ownership are in ARC-OQ-005.

## 10. Security Architecture

### ARD-SEC-001 — Server-Side Authentication and Authorization

- **Related Requirements:** PRD-NFR-001, PRD-FR-002, PRD-FR-003, PRD-FR-004

The implementation must:

- Enforce active authentication on protected API requests; restrict employee reads and withdrawals to the session owner's records. Restrict the review queue, decisions, and employee-account management to the designated administrator.
- Verify status in the write path and reject stale operations without changing the saved outcome.

The implementation must not:

- Trust browser-supplied identity, role, or status; expose another employee's request through identifier lookup; or grant decision privileges to the CSV operator.

### ARD-SEC-002 — Password Setup and Session Protection

- **Related Requirements:** PRD-NFR-001

The implementation must:

- Use expiring, single-use setup tokens, store only token digests, and invalidate prior setup tokens when reissuing or disabling an account. Store passwords only as salted adaptive hashes. Exact policy and lifetimes are TBD (ARC-OQ-003).
- Use revocable server-side sessions with `Secure`, `HttpOnly`, and `SameSite` cookies and CSRF protection for state-changing browser requests (proposed controls; assumption). Revoke existing sessions on reset or disable, and prevent new sign-in while disabled.

The implementation must not:

- Log passwords, raw setup tokens, setup URLs, or session credentials; expose setup tokens through normal account lookups; or deliver setup links through automated email at launch.

### ARD-SEC-003 — Data Protection, Auditing, and Supply Chain

- **Related Requirements:** PRD-NFR-001, PRD-FR-006

The implementation must:

- Encrypt traffic and storage, limit database and import privileges, and apply the confirmed HR retention schedule to both systems. Use a private application-to-database connection where supported by the selected platform (assumption; validate in ARC-OQ-002).
- Record submissions, withdrawals, decisions, account changes, and import runs. Tie successful state changes to audit events in the same transaction; capture failed import outcomes without committing invalid rows.
- Scan frontend dependencies, backend dependencies, and the deployment image. Block High and Critical findings and retain a software bill of materials for each release.

The implementation must not:

- Put secret values in version control or deployment images, log note text or credentials, or load production employee data into staging.

### Security Controls

- **Authentication:** Local portal credentials with administrator-issued setup links, revocable sessions, and rate-limited sign-in and token redemption; policy TBD under ARC-OQ-003.
- **Authorization:** Server-side role and ownership checks on every protected read or write; separate operator privileges for imports.
- **Secrets Management:** Platform secret store, separate environment credentials, and least-privilege access. Rotation and bootstrap procedures TBD (ARC-OQ-002, ARC-OQ-003).
- **Encryption:** TLS for browser and database connections; managed encryption at rest for PostgreSQL and backups; protect temporary migration files and reports in approved restricted storage. Validate configuration before launch.
- **Audit Logging:** Restricted, append-oriented access to request, account, and import events; record actor, action, target, timestamp, and outcome. Exclude note text, credentials, and raw CSV payloads.
- **Dependency/CVE Scanning:** Scan both dependency sets and the release image; block High and Critical findings.
- **SBOM:** Required for each release and associated with the exact deployed image.

## 11. Reliability, Performance, and Scalability

### ARD-OPS-001 — API Response Time

- **Target:** At least 95% of API calls for submitting leave, viewing requests, and recording decisions complete within 1 second with 20 concurrent signed-in users.
- **Validation Method:** Run a mixed workload in staging against the deployed application and PostgreSQL with synthetic records and 20 authenticated users. Measure elapsed API response time at the caller, report aggregate and per-operation percentiles and error rates, and compare the aggregate with the target. An error is not evidence of a completed business operation. Workload mix, data volume, and run duration are TBD (ARC-OQ-007).

### ARD-OPS-002 — Database Disaster Recovery

- **Target:** After unrecoverable production database loss, restore service within 1 business day with no more than 24 hours of data loss.
- **Validation Method:** Rehearse recovery to an isolated managed PostgreSQL instance using the intended backup configuration and synthetic data. Time from simulated loss to restored, verified service; compare the latest recovered committed record with the incident time. Verify sign-in, employee request access, administrator review, and integrity of request and audit records after reconnecting. Record timing and recovery point evidence.

### ARD-OPS-003 — Request Transition Integrity

- **Target:** For each tested pair of competing terminal actions on one Pending request, exactly one valid transition commits; the losing action does not alter the outcome or append a successful-transition event.
- **Validation Method:** Exercise concurrent withdrawal versus decision and repeated decisions through FastAPI against PostgreSQL. Verify the final status, conflict response, Pending queue membership, and committed audit records.

## 12. Observability

- **Logging:** Structured application and operator logs with request or import run IDs, operation, outcome, and error category. Correlate investigations without copying request bodies.
- **Metrics:** Platform metrics for availability, API latency and error rate, and backup health. Monitor database capacity and connection use to investigate performance (assumption).
- **Tracing:** Distributed tracing deferred; use request IDs for application-level correlation.
- **Alerting:** Alert on downtime, elevated errors or latency, and backup failures. Validate each alert reaches the technical operator in a staging exercise. Thresholds, routing, and escalation are TBD (ARC-OQ-007).
- **Sensitive Data Restrictions:** Do not log note text, credentials, session cookies, setup URLs or tokens, raw CSV rows, or request bodies. Configure redaction at both platform and application layers.

## 13. Deployment Architecture

- **Environments:** Local development, persistent staging with synthetic data, and production. Isolate staging and production data, credentials, and configuration.
- **Deployment Model:** One versioned image with FastAPI serving API routes and the React build from the same HTTPS origin. Use managed PostgreSQL and platform health checks. Confirm the image and database schema work together before accepting production traffic.
- **Configuration Management:** Version non-secret settings; inject environment-specific settings and secret references at deployment. Keep secret values in the platform secret store.
- **Rollback:** Redeploy the last known-good image if it is compatible with the current schema (assumption). Rehearse rollback and prefer schema changes that remain compatible with the previous image. Otherwise use a reviewed forward repair or the recovery runbook; do not restore a production backup as a routine rollback because it can erase accepted requests. Final rollback triggers and operator responsibilities are TBD (ARC-OQ-007).
- **Infrastructure as Code:** Version managed application, PostgreSQL, and backup configuration. Provider and infrastructure tooling are TBD (ARC-OQ-002). Rehearse provisioning and recovery with separate staging configuration.

## 14. Testing Architecture

Required test levels:

- **Unit tests:** Validate required fields, date ordering, inclusive overlap, permitted transitions, and cutover eligibility.
- **Integration tests:** Verify protected reads and writes, transactional state and audit consistency, token expiry and single use, session revocation, and import validation, deduplication, and reconciliation using PostgreSQL.
- **Contract tests:** Verify React/FastAPI request, response, and error contracts and the documented import format.
- **End-to-end tests:** Exercise employee submission, withdrawal and resubmission, administrator decision, employee status refresh, overlap indicators, and migrated records in both employee and administrator views.
- **Security tests:** Use two employees and an administrator to check cross-account isolation, unsigned access denial, administrator-only actions, credential redaction, and the session protections in Section 10.
- **Performance tests:** Exercise the workload in ARD-OPS-001. Rehearse database recovery and rollback in staging as described in Sections 11 and 13.

Minimum quality expectations:

- **Coverage Threshold:** No overall line-coverage percentage. Require targeted coverage of authorization, request status transitions, and import reconciliation; map test cases to those controls before release.
- **Blocking Security Severity:** High and Critical across frontend and backend dependencies and the deployment image; retain an SBOM with the release evidence.
- **Required Build/Lint Checks:** Successful React build, passing frontend and backend lint, and passing required tests before release.

## 15. Architecture Constraints

- ARC-CON-001 — The implementation must follow the mandated technology stack in Section 5: React for the frontend and FastAPI for the backend.
- ARC-CON-002 — No required HR, payroll, company sign-in, live tracker, or decision email integration. Eligibility and balances remain outside the portal (CON-001).
- ARC-CON-003 — Employees can access only their own requests. Only the designated administrator can access the review queue or record decisions (PRD-NFR-001).
- ARC-CON-004 — Standard employee-data protections apply. Use the existing HR retention policy for requests, notes, and older tracker records; confirm the schedule before launch (CON-002, ARD-DEC-006).
- ARC-CON-005 — Use one same-origin deployment on a managed cloud application platform with managed PostgreSQL, and keep staging synthetic and isolated (ARD-DEC-001, ARD-DEC-005).
- ARC-CON-006 — Do not implement half-day or hourly leave, balance automation, or multi-step approvals in the first release. Overlap is advisory, not a submission veto (PRD-FR-001, PRD-FR-004, PRD-FR-005).

## 16. Risks and Trade-offs

| ID | Risk/Trade-off | Impact | Mitigation |
|---|---|---|---|
| ARC-RISK-001 | One designated administrator handles decisions and employee account resets. | Reviews and account recovery may wait during absence. | Agree on an absence and administrator recovery procedure without granting a concurrent reviewer role by default. |
| ARC-RISK-002 | Source errors or ambiguous employee matches can survive a syntactically valid export. | Incorrect request ownership, status, or overlap detection. | Validate mappings, dry-run on synthetic data, stop on ambiguous rows, and reconcile before opening production. |
| ARC-RISK-003 | Manual eligibility and balance checks remain outside the portal. | Handling time may not improve enough to meet the product outcome. | Measure pre-launch and pilot active handling time consistently and identify remaining manual work without assuming integration is needed. |
| ARC-RISK-004 | A schema change can make an older application image incompatible. | Application rollback can fail or endanger accepted records. | Rehearse rollback, check schema compatibility, and reserve database restore for the documented recovery path. |
| ARC-RISK-005 | Private setup links and free-text notes can expose sensitive information if mishandled. | Unauthorized access or disclosure. | Use one-time expiring links, private delivery and redaction, restricted note access, and the confirmed retention schedule. |

## 17. Open Architecture Questions

Role titles in this table identify proposed decision owners; named assignments remain TBD where noted.

| ID | Question | Owner | Status | Decision/Due Date |
|---|---|---|---|---|
| ARC-OQ-001 | Assign named architecture owner, contributors, and approvers. Record the document version, last-updated date, and approval dates. | Product Owner | Open | TBD |
| ARC-OQ-002 | Select provider and region, supported component versions, repository locations, infrastructure and scanning tools, and finalize API contracts. Confirm private database networking, encryption and backup capabilities, and secret rotation. | Engineering Lead and Technical Operator | Open | TBD |
| ARC-OQ-003 | Define initial administrator provisioning and recovery, private link delivery procedure, password and token/session lifetimes, rate-limit settings, revocation details, and absence procedure. | Security Reviewer and Designated Administrator | Open | TBD |
| ARC-OQ-004 | Confirm catalog values and custodian, calendar validation for past dates, weekends and holidays, and the business procedures for post-decision changes or decline reasons. Confirm eligibility and balance record custodian. | Product Owner and Designated Administrator | Open | TBD |
| ARC-OQ-005 | Identify the tracker custodian and stable source key, confirm CSV columns and mappings, set the cutover business date and time zone, and assign reconciliation sign-off and exception handling. | Technical Operator and Designated Administrator | Open | Before cutover; date TBD |
| ARC-OQ-006 | Confirm data classifications and HR retention schedule, including deletion, legacy tracker access, access to notes, and handling of account data, audit events, backups, and temporary import artifacts. | HR Records Custodian and Security Reviewer | Open | Before launch; date TBD |
| ARC-OQ-007 | Define load-test workload and duration, backup schedule and recovery evidence, the business calendar for the recovery target, alert settings and escalation, and rollback criteria and ownership. | Technical Operator and Engineering Lead | Open | Before production acceptance; date TBD |
| ARC-OQ-008 | Agree on pilot cohort, baseline and pilot sampling windows, and employee onboarding and support ownership. | Product Owner and Designated Administrator | Open | Before pilot; date TBD |

## 18. Feature Mapping

| Feature | Relevant Components | Decision IDs | Interface IDs | Security IDs |
|---|---|---|---|---|
| FEAT-001 | COMP-001, COMP-002, COMP-003, COMP-004 | ARD-DEC-001, ARD-DEC-002, ARD-DEC-003, ARD-DEC-005, ARD-DEC-006 | ARD-API-001, ARD-API-003 | ARD-SEC-001, ARD-SEC-002, ARD-SEC-003 |
| FEAT-002 | COMP-001, COMP-002, COMP-003, COMP-004 | ARD-DEC-001, ARD-DEC-002, ARD-DEC-003, ARD-DEC-005, ARD-DEC-006 | ARD-API-002, ARD-API-003 | ARD-SEC-001, ARD-SEC-002, ARD-SEC-003 |
| FEAT-003 | COMP-002, COMP-004, COMP-005 | ARD-DEC-003, ARD-DEC-004, ARD-DEC-005, ARD-DEC-006 | ARD-API-001, ARD-API-002, ARD-API-004 | ARD-SEC-001, ARD-SEC-003 |

## 19. Approval

| Role | Name | Decision | Date |
|---|---|---|---|
| Solution Architect | TBD (ARC-OQ-001) | Pending | TBD (ARC-OQ-001) |
| Security Reviewer | TBD (ARC-OQ-001) | Pending | TBD (ARC-OQ-001) |
| Engineering Lead | TBD (ARC-OQ-001) | Pending | TBD (ARC-OQ-001) |