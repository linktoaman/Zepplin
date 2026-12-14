# Release evidence and rehearsal

This is the acceptance checklist for the release operator, not a record of
completed checks. Collect evidence independently of functional Gherkin. For each
gate record the commit, image digest, schema revision, environment, UTC time,
operator, outcome, and a link to restricted, sanitized evidence. A skipped or
unrun gate is not a pass. Do not put production records, credentials, or backups
in staging, including in logs, load fixtures, or recovery exercises.

## Release checklist

- [ ] Record the named approvers and resolve the applicable decisions below.
  Review environment isolation, TLS, encryption, privileges, backups, and secret
  handling against the [infrastructure requirements](../infra/README.md).
- [ ] Build React (`npm --prefix frontend ci` and
  `npm --prefix frontend run build`). Run frontend lint (`npx eslint .` from
  `frontend/`) and backend lint (`ruff check .` from `backend/`). Retain results.
- [ ] Run targeted account/session checks below and the relevant frontend tests.
  Map evidence to authorization, request transition, and import reconciliation
  controls as the features become available. No global line-coverage gate.
- [ ] Scan both frontend and backend resolved dependencies and the final image.
  Block promotion on High or Critical findings or missing scan results. Attach
  the image-specific SBOM and scan results to the exact immutable image digest;
  rescan if dependencies or the image change.
- [ ] Deploy that digest in synthetic staging. Verify the image against the
  migrated schema, same-origin HTTPS routing and `/api/health`, and collect
  operator alert, load, restore, and rollback rehearsal evidence below.
- [ ] Confirm retention and deletion before launch. Record approved periods,
  owners and procedures for requests, notes, tracker records, accounts, expired
  credentials, audits, backups and temporary import artifacts. Include how to
  verify deletion, how retained backup copies age out, and how to reapply
  deletions after restore. Keep raw employee data out of evidence.

## Targeted account and session checks

From `backend/`, with requirements installed, run
`pytest -rs tests/test_accounts.py tests/test_sessions.py`. SQLite exercises the
local API behavior; it is not evidence of PostgreSQL concurrency. For release
evidence, run the same command with `ZEPPLIN_TEST_POSTGRES_URL` injected from a
secret store for a **fresh, empty, disposable** `zepplin_test_*` PostgreSQL
database on an isolated non-production test instance. Pre-create the
`zepplin_service` and `zepplin_operator` group roles described in the
[project README](../README.md#postgresql-migrations-and-audit-access). Use a
temporary database owner login for migrations, synthetic seeding, rollback
fault injection, and audit inspection in this disposable database only. The
test populates the database; tear it down after evidence is captured. Never
reuse the persistent staging or production URL. Without the test URL, the
same expiry, concurrent redemption and rollback checks run on isolated
SQLite, and the PostgreSQL release gate remains open. Record the database
engine with the results. Separately verify the deployed service login's
restricted grants in synthetic staging.

Retain named outcomes for expiry, supersession, concurrent one-time redemption,
winning-password persistence, rollback when audit writes fail, and the expected
audit actors and outcomes. Also retain outcomes for unsigned and employee
mutation denial, reset/disable/sign-out revocation, disabled sign-in, credential
redaction, same-origin and session-bound CSRF validation, and secure cookie
issuance and removal. Test data and lifetimes are not production policy.

## Review API release gate

Use `backend/tests/test_admin_requests.py` for the review contract and
`backend/tests/test_request_transition_races.py` for withdrawal versus admin
decision, competing admin outcomes, and simultaneous duplicate approvals. For
race evidence, inject the temporary owner URL as
`ZEPPLIN_TEST_REVIEW_POSTGRES_URL`, using a separate,
fresh, empty `zepplin_test_*` database and the group roles described above.
The owner must be able to assume `zepplin_service` for the competing writes.
Do not reuse databases for other suites, staging, or production. From
`backend/`, run all three cases in one invocation:

```sh
pytest -rP tests/test_request_transition_races.py
```

Require a successful exit and retain only the three `REVIEW_RACE_EVIDENCE`
JSON records in the restricted release evidence. Expect one record each for
`withdraw-vs-approve`, `decline-vs-approve`, and `approve-vs-approve`, with
the winning status, losing HTTP status `409`, and committed transition audit
count `1`. The cases are not collected without the review PostgreSQL URL.
Missing records, failed cases, or a SQLite-only run leave this gate open.

## Operator observability

At the app, ingress, database tooling, and operator layers, use structured
request/run IDs, operation, outcome, and fixed error categories. Do not capture
credentials, cookies, CSRF values, setup links, notes, request/response bodies,
query strings, raw CSV rows, or browser replays. Audit access is separate from
general logs. Confirm redaction with synthetic traffic and inspect the stored
telemetry, not just the HTTP responses.

Trigger or simulate alarms in staging for health failure, elevated API latency
and errors, database capacity (including connections and storage), and backup
failure or staleness. For each alarm record the signal, timestamp, configured
route, and the technical operator's receipt and acknowledgement. Verify
escalation as agreed in ARC-OQ-007; a dashboard screenshot alone does not prove
delivery.

## FEAT-000 mixed staging workload

When submit, view and decision are implemented, use 20 concurrent authenticated
users with a valid role mix and synthetic records on persistent staging. Measure
elapsed time at the caller from sending each API request to completion. Count
every attempt in the denominator: the aggregate number of correct, successful
submit/view/review/decision calls completing in at most one second divided by
all attempts must be **at least 95%**. Mix employee submit/list/detail with
administrator queue (`GET /api/v1/admin/requests`), review detail
(`GET /api/v1/admin/requests/{id}`), and approval and decline decisions
(`POST /api/v1/admin/requests/{id}/decision`). Use real authorized sessions
and a supply of distinct Pending requests so both decision outcomes can be
checked. Include failures, timeouts, and wrong business outcomes as failures,
not fast successes. Record attempt counts, error counts, error rates
(errors / attempts), timeout counts, and successful latency p50/p95/p99 both
overall and for each operation, with queue, detail review, approval, and
decline reported separately. Retain scenario revision, data volume,
role/operation mix, duration, warm-up policy and caller location. Agree workload
and error handling details under ARC-OQ-007 before running; do not count
placeholder routes or sign off without recorded staging results.

## Restore and rollback rehearsals

1. Create timestamped synthetic checkpoints and an encrypted managed PostgreSQL
   backup. Start the recovery timer at the simulated incident. Restore to an
   isolated managed PostgreSQL instance with separate credentials and no route
   to production. Point a temporary instance of the release image at it.
2. Compare the newest recovered checkpoint with the simulated incident time.
   Require **no more than 24 hours of data loss** and **verified service within
   one business day**. Record backup ID, restored checkpoint, incident and
   verification timestamps, elapsed times, and approved business calendar.
   Verify health, sign-in and account/audit integrity. Once request and review
   exist, verify employee request submission and retrieval, admin review and
   decision, and restored request/status/audit consistency. Defer only checks
   that require missing features, and do not sign off the full release without
   them. Dispose of the rehearsal environment per the approved policy.
3. Rehearse redeploying the last known-good image by digest against the current
   schema. Check compatibility before switching traffic, then verify health,
   sign-in and available reads/writes and audit consistency. If incompatible,
   use a reviewed forward repair and verify it on staging. Never use database
   restore for routine image rollback; it can erase accepted requests. Record
   the schema revision, digests, decision, smoke outcomes and elapsed time.

## Decisions still open

| Decision | Owner to confirm | Required before release |
| --- | --- | --- |
| ARC-OQ-001 | Product Owner | Named approvers and owners, document version and approval dates. |
| ARC-OQ-002 | Engineering Lead and Technical Operator | Provider/region, component versions, repository, API contracts, IaC and scanning tools, private database path, encryption, backup capabilities, and secret rotation. |
| ARC-OQ-003 | Security Reviewer and Designated Administrator | Initial administrator provisioning, absence and recovery, private link delivery, password policy, token/session lifetimes, revocation, and rate limits. |
| ARC-OQ-006 | HR Records Custodian and Security Reviewer | Data classification, note and legacy tracker access, retention, and deletion, including backups and audit records. |
| ARC-OQ-007 | Technical Operator and Engineering Lead | Load mix/volume/duration, backup schedule and recovery evidence/business calendar, alert thresholds/routing/escalation, and rollback triggers and ownership. |

See the [architecture record](ard.md) for decision status and the remaining
feature and cutover decisions.
