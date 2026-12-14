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
  with `preserve_notes=True`. Permitted notes have normalized line endings
  and trimmed outer whitespace; empty notes become null. Otherwise notes
  are ignored. Never copy note text, raw rows, or mapping inputs to audit or
  reports. Limit reports to approved counts and line/field diagnostics.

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

The import writer must insert the legacy request and call `record_lineage`
in the same transaction, with the successful audit event. Treat a concurrent
uniqueness failure as grounds to roll back and revalidate, not to accept a
second request. The validator does not commit, audit, or expose a CLI.
