# Leave cutover CSV contract

This is the input to the cutover validator, not the legacy tracker's raw
format. Before adapting the export, confirm the stable source key and
namespace, business date and time zone, mappings, and reconciliation owner
under ARC-OQ-005. Use a stable, explicit namespace for the source dataset,
not a file name, timestamp, or run ID. Supply the approved local business
date as `YYYY-MM-DD`; the validator never derives it from the server clock.

## Normalized export

Use a UTF-8, comma-delimited file without a byte-order mark. Each required
header must appear exactly once, in any order. No extra columns are accepted
except `note`. Every record must contain one cell per header. Use double
quotes around fields containing commas, line breaks, or quotes; escape a
literal quote by doubling it. Open the stream with `newline=""`.

```csv
source_key,employee_identifier,leave_type,start_date,end_date,status,note
request-042,employee-007,annual,2026-12-14,2026-12-18,awaiting,
```

- **Source key:** Stable and unique within the namespace. Keys and namespaces
  are case-sensitive after trimming and must contain 1–255 printable
  characters. A duplicate key anywhere in the export rejects the batch,
  even if the rows are identical or excluded.
- **Employee and leave type:** Use the exact, trimmed source identifiers as
  mapping keys. Verify each eligible row's identifiers against a single
  existing employee account UUID and a single existing retained (active)
  leave type UUID. The validator rejects absent or ambiguous mappings,
  missing targets, and administrator targets. It never matches by name,
  guesses a type, or creates an account.
- **Status:** Provide an explicit mapping for each trimmed, case-sensitive
  source token to `Pending`, `Approved`, `Declined`, or `Withdrawn`. For
  example, map `awaiting` to `Pending` only if confirmed. Even canonical
  spellings require a mapping. Missing or unrecognized statuses are errors.
- **Dates:** All `Pending` rows are eligible regardless of their relation to
  cutover. `Approved` rows are eligible if their end date is on or after
  cutover, including leave already underway. An invalid `Approved` end date
  is an error because it prevents determining eligibility. An `Approved`
  row that ended earlier, and all `Declined` and `Withdrawn` rows, are
  excluded. Eligible rows require real `YYYY-MM-DD` dates and start on or
  before end. For new excluded keys, no mapping or unused date is checked.
- **Note:** Omit the column by default. Preserve its content in the request
  only after ARC-OQ-006 approval and explicit adapter mapping to `note`
  with `--preserve-notes`. Permitted notes have normalized line endings
  and trimmed outer whitespace; empty notes become null. Otherwise notes
  are ignored. Never copy note text, raw rows, or mapping inputs to audit or
  reports. Restrict row-level reports as described below.

## Validation and lineage

`backend.services.cutover.validate_cutover` takes an async database session,
the normalized CSV stream, and `CutoverOptions`. Status mappings map source
tokens to canonical statuses; employee and type mappings map tokens to
sequences of UUIDs, with exactly one verified entry per eligible token.
The validator returns new candidates, already imported and excluded line
numbers, and structured issues identifying the line, field, and corrective
action. Any issue withholds all candidates; validation writes nothing.

`import_lineage` stores one immutable `(source_namespace, source_key)` per
request and a versioned canonical comparison digest. The digest covers the
namespace and key, trimmed employee/type tokens and their verified mapped
UUIDs, dates, canonical source status, and permitted note. It excludes the
business date, line number, CSV serialization, ignored notes, and current
portal state. An identical rerun is already imported even if the portal
status has changed or the unchanged approval now ends before cutover.
A previously imported key whose source data changes is an error, even if
that row now lands in an excluded status or date range. Reconcile source
changes instead of overwriting or re-keying lineage.

## Restricted operator workflow

Use a restricted Linux operator job with the checkout and backend runtime
dependencies. Apply the repository migrations with the separate migration
login before running cutover. Inject `CUTOVER_DATABASE_URL` for the dedicated
`zepplin_operator` login with verified PostgreSQL TLS and
`CUTOVER_OPERATOR_ID` for the trusted operator audit identity. Never pass
credentials on the CLI or expose them to the API. The utility does not fall
back to the API database URL or to SQLite. Do not use the migration login.
The operator can insert legacy Pending or Approved requests and read the
fields needed for reconciliation, but cannot edit existing requests, see
request notes, or access the portal's decision endpoints through this tool.

Set `CUTOVER_REPORT_DIR` to an approved, encrypted, absolute directory owned
by the job's OS user with permissions `0700`. Use trusted parent directories
on a managed mount. The CLI checks ownership and permissions, not encryption.
Keep the export and mappings on approved encrypted storage too. Restrict
access to authorized operators and sign-off reviewers, use approved secure
sharing for review, and clean up the inputs and reports according to the
approved retention and disposal policy (ARC-OQ-006). Do not send these files
to platform logs, source control, or unrestricted CI artifacts. Configure
database and job logging to exclude SQL parameters, request contents, and
database error details that could contain row values.

Employee and leave-type maps are UTF-8 JSON objects from trimmed source
tokens to a single portal UUID string, e.g.
`{"employee-007":"e6aa2461-52a0-4760-b569-a599389c5104"}`. Optional
`--status-map` takes a JSON object such as `{"awaiting":"Pending"}`;
without it, normalize the CSV to the four canonical status spellings in the
adapter. Duplicate keys and malformed mapping files are rejected.

From the repository root, run the following with approved artifact paths:

```sh
python -m backend.tools.leave_cutover preview \
  --csv "$CSV" --source-namespace "$SOURCE_NAMESPACE" \
  --cutover-date "$CUTOVER_DATE" --employee-map "$EMPLOYEE_MAP" \
  --leave-type-map "$LEAVE_TYPE_MAP"
```

1. Pause changes to the legacy tracker for the final export; keep the portal
   closed and the approved mappings and catalog stable. Run `preview` and
   resolve all diagnostics. Preview changes neither requests nor audit data.
2. Run `import` with the same arguments. It independently validates the
   input. PostgreSQL serializes imports in the same namespace, and unique
   constraints enforce one lineage key per request and one request per key.
   Requests, lineage, and the successful audit event commit together. Any
   validation or database write failure leaves the batch uncommitted and
   attempts a separate failed audit event. If that audit cannot be written,
   the report flags `audit_unavailable`; investigate before proceeding.
3. Run `reconcile` with the same arguments. It reads a consistent snapshot
   of the namespace, verifies that each eligible key links to a legacy
   request with matching ownership, type, and dates, and checks original
   source status through the immutable digest. It flags missing requests,
   mismatches, and committed namespace keys outside the approved export or
   cutoff. By default it also requires current status to match the source.
   Only after launch, use `--post-launch` to report a Pending request's later
   approval, decline, or withdrawal separately from a source mismatch. No
   records are rewritten. Review the restricted report with the designated
   administrator before opening the portal. Retain legacy tracker records
   for reference according to HR policy; do not resume dual entry.

## Reports and counts

Each invocation writes `{run_id}.json` with permissions `0600` to the approved
directory. It contains `run_id`, `outcome`, `eligible`, `excluded`, `invalid`,
`inserted`, `already_imported`, and `rows`. Row details include a source key
when available, mapped IDs, dates and expected status when validated, and a
disposition or reason; reconciliation can also report current portal status.
Standard output contains only the run ID and outcome. A nonzero exit means
the run did not complete cleanly. On `report_failed`, an import may already
have committed: investigate the audit run ID and rerun the identical input
after fixing storage. Never infer commit success from a partial file.

- `eligible`, `excluded`, and `invalid` are mutually exclusive source-row
  dispositions. File-level input diagnostics without a usable row count as
  one invalid entry. A valid row can still be eligible when another row
  prevents the batch from committing.
- `inserted` is a subset of `eligible` and only counts new committed rows in
  `import`. `already_imported` is the disjoint subset of eligible rows with
  preexisting identical lineage, even if reconciliation finds a difference
  in the linked request. Preview never counts a planned insert as committed.
- Reconciliation reports missing and mismatched eligible rows without
  reclassifying the inputs as invalid. An out-of-scope database record is a
  separate diagnostic, not a CSV row count. A matching previously imported
  approval that has since fallen before a newly supplied cutoff is still an
  idempotent rerun in preview/import but is out of scope when reconciling that
  new cutoff.
