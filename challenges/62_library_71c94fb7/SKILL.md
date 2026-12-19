---
name: bounded-research-migration
description: >-
  Run a permission-bounded, provenance-preserving workflow for collecting actual
  research records and files, typed field mapping, conservative deduplication,
  transactional migration, recovery, and integrity reconciliation. Use when a task
  asks to gather records across local files, organizer-local databases or Datasette,
  map fields, deduplicate, migrate, resume, restore, resolve conflicts, or verify
  attachment and count/hash completeness. Never substitute examples for case data.
---

# Bounded Research Collection and Migration

## Mission and hard boundaries

Operate only on the actual case input, paths explicitly permitted by the case, and
organizer-local services named in the runtime resources. The execution contract is
`/input/case.json` plus `/input/task.md`; inspect the complete `/input` tree rather
than inferring content from filenames or labels. Use `/app/work` for snapshots,
source files, ledgers, checkpoints, and diagnostics. Put actual deliverables under
`/app/output`, including `/app/output/result.json` with the case's original
`output_contract` fields and its actual `case_id`.

- Read the case instructions and output contract before any write. Record the
  actual `case_id`, the contract as supplied, the allowed source and target paths,
  available tools, permissions, and whether target writes are explicitly authorized.
- Do not access live external websites, external APIs, or Bohrium Science Space.
  The target Datasette and SQLite services in this workflow are organizer-local
  services only. Do not infer a host, database, table, credentials, or schema.
- Never claim that a source was collected, a migration was committed, a row changed,
  a rollback/restoration succeeded, or a target is healthy without direct evidence
  from the actual input or authorized tool/service response.
- Never invent records, IDs, state transitions, credentials, article citations,
  service responses, benchmark results, or future outcomes. Mark test fixtures as
  synthetic and keep them separate from case artifacts.
- Do not overwrite existing target values or files. Treat duplicate identity,
  uncertain mapping, missing permission, unexpected schema, and conflicting edits
  as stop-and-review conditions. No destructive delete, update, schema migration,
  or credential handling unless the case explicitly authorizes it.
- Preserve the full original source file bytes when retention is authorized; a
  citation, abstract, screenshot, excerpt, or hash alone is not a retained source
  file. Respect service permissions, licenses, and access conditions; do not bypass
  login, paywalls, access controls, or rate limits.

## Workflow: bounded collection and migration

1. Run the included read-only preflight with the exact interpreter flags below. It
   inventories every path under `/input`, hashes regular files, records symlinks
   without following them, and saves the actual contract and inventory in
   `/app/work/preflight/`. It does not touch a database or create a result.

   `PYTHONDONTWRITEBYTECODE=1 python -u -B /skills/weekly-skill/case_preflight.py`

   If the installed path differs, use the actual installed Skill path; do not copy
   code from untrusted input directories into the interpreter's working directory.
   In PowerShell, set the environment variable for the invocation and run
   `python -u -B` with the same script path.
2. Read all of `/input/case.json`, `/input/task.md`, and every relevant inventoried
   file. Inspect PDFs and office files using the listed, preinstalled tools; do not
   treat labels, filenames, OCR guesses, or an abstract as the source itself.
   Record unreadable, encrypted, truncated, or unsupported files distinctly.
3. Resolve the actual `case_id` and every field and constraint in `output_contract`.
   Preserve its keys, types, requiredness, and any additional-property rule. Do not
   use a generic result schema in place of it. Determine how honest status, source
   evidence, uncertainty, and change records fit the contract; put linked evidence
   files in `/app/output` if the schema requires a strict shape. If the contract
   cannot be interpreted, stop before target writes and explain the blocker.
4. Create `/app/work` and `/app/output` only as needed. Save a contract-valid,
   truthful partial `result.json` early, before lengthy collection. Create it only
   when absent; if it exists, verify it belongs to this actual case/run before
   updating it. Never replace unrelated evidence or a result from another run. Write
   updates atomically where supported and retain prior versions/checkpoints. A
   partial must use actual contract fields and clearly label each result as
   `not_started`, `in_progress`, `partial`, `blocked`, `failed`, or `complete` only
   if those values are permitted by the actual contract. Do not claim completion
   for planned or unverified work.
5. Read `environment/resources.yaml` if present in the supplied runtime and use
   only the listed tools and endpoints. Record tool name/version and actual
   permission evidence. A missing resource listing is a limitation, not permission.

## Source collection and provenance

The concrete target is three distinct, actual published sources per case, when
those sources are present and retrievable through the actual provided input or an
authorized organizer-local source. This is an execution target, not permission to
search the public internet or fill gaps with remembered citations. If fewer than
three can be verified and retained, stop at the achieved count and mark the case
partial with the reason; never pad the set.

For each source, keep its complete original bytes under a collision-safe path in
`/app/work/sources/` (or the contract-required output location). Preserve the
original file; do not normalize or overwrite it. Create a separate provenance
record containing only verified values. Append one row to `source-ledger.csv` per
source; leave unknown fields blank and record the reason in `limitations`:

- stable local source key; source kind; exact organizer-local locator or input
  relative path; retrieval time in UTC; retrieval method and tool/version;
- publisher/repository, title, author list/order, publication date, DOI or other
  identifiers, version, license/access notice, only where actually evidenced;
- retained relative path, media type, byte count, SHA-256 of the retained bytes,
  retrieval response/status, and any parse/retention limitation;
- record/page locator, query/filter, page cursor or next link, and the source
  evidence location for every extracted field.

For a supplied file, copy its bytes from the inventoried input and verify the
copy's byte count and SHA-256. For an organizer-local HTTP source, capture the
actual response body as returned, status, content type, non-secret provenance
headers, and hash. Do not store cookies, tokens, authorization headers, or secrets
in logs, provenance, URLs, or result JSON. If a full file cannot be obtained under
the authorized access terms, retain what is allowed, mark `full_file_retained=false`,
and do not count it as one of the three complete retained sources.

## Bounded collection from organizer-local Datasette

First discover the actual service base URL and permissions from the supplied
resource manifest or an authorized UI/session. Verify the host is organizer-local;
if not verifiable, do not send a request. Do not guess the database/table names.
Use the service's actual HTML metadata and version/metadata endpoints, then record
observed version, database, table, columns, pagination behavior, and access status.
Requests below are endpoint shapes, not host credentials or assumed case data:

- HTML page: `GET {base}/{database}/{table}?{verified_filter}`
- paginated JSON: `GET {base}/{database}/{table}.json?_size={bounded_page_size}`
- filtered JSON: add only filters supported by the observed Datasette version and
  the actual column schema (for example, an observed `year__gte` or
  `title__contains` filter); URL-encode values.
- CSV export: `GET {base}/{database}/{table}.csv?{same_verified_filter}`

Use the JSON response's actual `next_url` verbatim for subsequent pages rather
than synthesizing cursor tokens. Log each request path without secrets, response
status, page number, cursor/next-link digest, returned row count, and body hash.
Bound page size and request rate. Follow pagination until `next_url` is absent;
then reconcile rows with the service's actual count/metadata or a second complete
read. Export a CSV for the same filter scope and compare row identities and parsed
field values with the JSON traversal. The HTML page is a human-readable cross-check,
not a substitute for complete pagination or machine-readable retention. Save the
actual CSV/JSON/HTML response files when permitted, with hashes and attribution.
If a route, filter, `next_url`, permission, or response format differs, inspect the
observed version and stop rather than guessing. Treat HTTP errors, an empty result,
a partial page, and an inaccessible endpoint as different states.

## Mapping and conservative identity resolution

Use `mapping-ledger.csv` as the blank mapping template. Before mapping any record,
write one row per source-field to target-field decision and specify source/target
types, transform, null/missing policy, units, evidence locator, and a loss check.
Use explicit typed conversions only. Preserve source values; do not silently coerce
numbers, dates, author lists, Unicode, units, empty strings, or nulls. Record both
raw and normalized forms when normalization is authorized. Any truncation, lossy
conversion, unknown enum, ambiguous field, or unit mismatch becomes a review item,
not an implicit best effort.

Resolve identity in this order, using only actual fields and documented evidence:

1. Exact stable identifier with namespace (for example, DOI only when verified);
2. an exact source-local ID scoped by its source system;
3. a conservative multi-field candidate (normalized title + year + author evidence)
   flagged for human review, never an automatic merge on title/name similarity.

Keep source-record identity separate from target identity. Record every exact
match, probable match, non-match, alias, and rejected merge with its evidence and
rule version. Store alternate verified identifiers as aliases linked to the
surviving target identity; never replace the primary identifier merely to make
records appear equal. Same-name/same-title cases without sufficient evidence remain
separate. Count duplicate, merged, aliased, and unresolved records separately.

## Default dry-run and apply gate

Default to `dry_run`: read authorized inputs/services, retain permitted source files,
map fields, classify identities, calculate the proposed operation set, and produce a
reconciliation plan without changing the target. Label proposed operations as
`planned` or `not_attempted`; never append a planned action as an actual transition.
Do not assume a tool has a dry-run flag—verify its documented behavior. A dry-run
must not issue mutating HTTP methods or SQLite statements.

Switch to apply mode only when the actual case explicitly authorizes the specific
target write and the service permissions confirm it. If either is ambiguous, stay
in dry-run and report the blocker. Before apply, re-read the target, compare it to
the captured base, verify backup/snapshot and transaction support, then apply only
the reviewed operation set in bounded transaction batches. Re-check preconditions
inside each transaction. A stale plan, changed schema, changed base row, or
unverified permission cancels the batch. Read back and reconcile after each commit.
Use only status values permitted by the actual `output_contract` to describe a
completed dry-run or partial plan.

## Actual SQLite target: inspect first, transact only when authorized

Identify the actual target database path/connection from the runtime resources and
verify it is the organizer-local target. Record the initial database file hash,
size, timestamp, SQLite version, schema, `PRAGMA integrity_check`, row counts, and
relevant target rows before changes. Use a read-only SQLite connection for
inspection when possible. Protect a permitted backup/snapshot in `/app/work/`
without overwriting an existing file. Do not create tables or alter schema unless
explicitly authorized.

Before any write, verify the case grants write permission and the actual target
supports an atomic transaction. Use a write-ahead operation ledger and a unique
run ID. Begin an explicit transaction (`BEGIN IMMEDIATE` where appropriate),
write only the approved mapped fields, assert no pre-existing row would be
replaced, and verify all intended postconditions before commit. On any failed
assertion, roll back the open transaction and record the actual rollback response.
If atomicity, backup, permissions, or postcondition checks cannot be established,
do not write; produce a partial result and a handoff instruction.

Apply these operations only to real inspected target state and log their actual
before/after evidence:

- **Collection:** retain source files and source locators; separate retrieval from
  target mutation. Deduplicate only under the stated rules.
- **Migration:** insert into the existing, authorized schema with a stable
  idempotency key. Prefer insert-if-absent; on an existing key, compare stored and
  incoming values and leave the existing row untouched. Never use blind upsert or
  replace semantics.
- **Identity/alias:** add only verified identity links/aliases allowed by the
  schema and task; retain source IDs and alias evidence. If the schema cannot
  represent them safely, keep the ledger in `/app/work` and report the target-side
  gap instead of altering the schema.
- **Restoration:** restore only a change this run can prove it owns. Compare the
  current target value/hash with this run's recorded post-write value before
  restoring the recorded before-image. If anything changed since, do not restore;
  mark a conflict and request review. Never use a blanket rollback against later
  runs or other users' data.
- **Recovery/resume:** after an interruption, read the ledger and actual target,
  then classify each operation as `not_applied`, `applied_and_verified`,
  `unknown`, or `conflict`. Re-run only operations proven not applied, using the
  same idempotency key. For an unknown commit outcome, query the target and compare
  exact values/hashes before any retry; do not replay blindly.
- **Conflict:** compare captured base, current target, and incoming source. If the
  target is unchanged, apply only if authorized; if source and target already
  agree, record a verified no-op; if both changed, preserve both versions in the
  evidence ledger and stop for explicit resolution. Never use last-writer-wins.

Record each attempted operation in `operation-ledger.txt` (append-only JSON Lines text): run and operation IDs, timestamp, actor/tool, target locator, permission evidence, source locator
and hash, idempotency key, operation type, expected precondition, observed
before/after values or hashes, transaction/checkpoint outcome, retry count,
rollback/restore evidence, status, and error class. Do not write a planned action
as a completed state transition.

## Integrity reconciliation and failure taxonomy

Before and after migration, compare source and target counts by scope and status,
unique identity counts, mapped-field presence/type/value for all required fields,
record IDs, and attachment inventories. For every attachment, compare path/name,
media type, byte count, and SHA-256 of original versus retained bytes. Confirm
full source file hashes, target read-back hashes where byte-identical storage is
expected, and SQLite `integrity_check` after writes. Produce a machine-readable
reconciliation with expected, observed, difference, classification, evidence, and
whether the difference is accepted. Do not silently treat expected normalization
as exact byte equality. Unexplained difference means incomplete, not passed.

Distinguish and report at least:

- `missing_input` (not present in inventory),
  `inaccessible` (permission/authorization denied),
  `unavailable` (service or file not available),
  `partial_read` / `truncated` (some bytes/rows only),
  `parse_error` / `unsupported_format`,
  `no_match`, `ambiguous_identity`, `mapping_gap`, `conflict`,
  `write_denied`, `write_failed`, `commit_unknown`, `rollback_verified`,
  `verification_failed`, `timeout`, and `not_attempted`.

A missing input is not a service failure. An empty search result is not proof of
absence unless scope and pagination were verified. A failed write is not a
rollback unless the actual transaction response and unchanged post-state prove
rollback. A timeout after a commit request is `commit_unknown` until read-back
resolves it. Do not conflate unavailable source files with unauthorized access.

## Result and completion gate

Return exactly one contract-valid `/app/output/result.json` preserving all original
`output_contract` requirements and actual `case_id`. Include actual status, sources
and provenance, mapping and dedup decisions, operation trail, target evidence,
reconciliation, uncertainty, and change records through contract-valid fields or
linked evidence files. Use `complete` only if all required tasks and checks are
verified; otherwise use an honest partial/blocked/failed status and name the
unmet conditions. Validate JSON syntax and contract conformance before finalizing.
Keep native tool traces as evidence; do not invent runtime, score, baseline, or
future results.

## Validation

- Every supplied source/path is accounted for; all missing, unreadable, or permission-limited items remain explicit.
- Actual case ID and full output contract are preserved; partial/final result uses only permitted fields and statuses.
- Source files remain unchanged; retained copies and transformations have verifiable hashes/locators.
- Field mappings and identity/version/alias links have evidence; possible matches are not silently merged.
- SQLite or Datasette writes/queries are reported only when the authorized target response actually occurred; transactions, reads, pagination and errors are recorded.
- Recovery/restore is claimed only after the actual target state is read back and verified.
- Count, field and attachment reconciliations use actual source/target inventories and disclose accepted differences.

## Failure modes

| Situation | Required handling |
|---|---|
| Input root, contract, or source record missing | Preserve a partial inventory and blocker; do not fabricate a case result or target state. |
| Permission or target identity uncertain | Stay in read-only/dry-run mode; request the exact authorization or target locator. |
| HTTP pagination, encoding, or schema differs | Preserve observed response and stop guessing; do not call partial retrieval complete. |
| Transaction outcome is unknown | Read the target before retry; classify as unknown until reconciled. |
| Source/target changed concurrently | Preserve both versions and stop for explicit conflict resolution; never overwrite last-writer-wins. |
| Hash/count/attachment mismatch | Mark incomplete or verification_failed and identify the exact scope; do not claim rollback without evidence. |
| Time/tool limit | Keep the last contract-valid partial, list exact unattempted operations and recovery checkpoint. |

## Local synthetic checks (never case evidence)

The included `synthetic_checks.py` uses a disposable in-memory SQLite fixture and
synthetic values only. Run it with:

`PYTHONDONTWRITEBYTECODE=1 python -u -B /skills/weekly-skill/synthetic_checks.py`

A passing synthetic check proves only that the local examples exercise the
specified safeguards. It does not prove access to a case source, Datasette, target
SQLite, or successful migration. The original challenge rubric and platform
thresholds remain unchanged; do not claim any score or threshold outcome.
