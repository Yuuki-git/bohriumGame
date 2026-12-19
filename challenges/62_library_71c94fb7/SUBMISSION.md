# Submission notes — bounded research collection and migration

This directory contains the reusable Skill, a read-only runtime input preflight, blank ledgers, and explicitly synthetic safeguards. It contains no case-specific answers, source rows, credentials, service URLs, target snapshots, or claimed migration results.

## Files

- `SKILL.md` — installable Skill instructions and completion gates.
- `case_preflight.py` — standard-library preflight for full `/input` inventory, SHA-256, symlink-not-following traversal, and exact preservation of actual `case_id` / `output_contract` in `/app/work/preflight/`. It does not write to a target or create `result.json`.
- `synthetic_checks.py` — offline checks against an in-memory SQLite fixture and synthetic values; not case evidence.
- `mapping-ledger.csv` — header-only mapping template.
- `source-ledger.csv` — header-only source attribution and retained-file manifest.
- `operation-ledger.txt` — empty append-only JSON Lines operation log (kept as `.txt` for text-only package compatibility); append only events actually attempted.

Install the text files at the evaluator-provided Skill path (the contract says `/skills/weekly-skill/`). Do not include local environment files or copy case inputs into the Skill package. Runtime results and editable artifacts go to `/app/output`; scratch records, retained source files, and run ledgers go to `/app/work` unless the output contract requires a linked artifact.

## Run and verify

Run the read-only preflight first, then inspect all inventoried inputs and the actual contract before writing a truthful partial result:

```sh
PYTHONDONTWRITEBYTECODE=1 python -u -B /skills/weekly-skill/case_preflight.py
```

Run the synthetic checks separately:

```sh
PYTHONDONTWRITEBYTECODE=1 python -u -B /skills/weekly-skill/synthetic_checks.py
```

In PowerShell, set `PYTHONDONTWRITEBYTECODE=1` for the process and invoke `python -u -B` with the corresponding installed script path. The case preflight saves its inventory and contract in `/app/work/preflight/`; it does not certify a case outcome. A synthetic pass is only a safeguard check and does not demonstrate that any actual source or service was accessed.

## Runtime-only concrete appendix: three actual published sources per case

No case materials or organizer services were available while authoring this submission, so no source is named or represented as retrieved here. At runtime, for each actual case, inspect `/input` and the service resource manifest. Select three distinct published sources only from actual supplied materials or explicitly permitted organizer-local sources. Do not use internet search or live external services. For each candidate, verify publisher/repository attribution and publication identity against the retained source itself or an authorized local record. Retain the complete original source file bytes, not merely a citation or excerpt. Record the actual title, authors, publication date, identifier, version, license/access conditions, origin locator, retrieval method/time, path, byte count, and SHA-256 only when each value is evidenced. Retain supplements as separate complete files when present and permitted.

The three-source checklist is intentionally blank until actual execution:

| Slot | Actual source identity / publisher | Authorized local locator | Complete retained file path | Bytes / SHA-256 | Attribution evidence | Status |
|---|---|---|---|---|---|---|
| S1 |  |  |  |  |  | not yet inspected |
| S2 |  |  |  |  |  | not yet inspected |
| S3 |  |  |  |  |  | not yet inspected |

A slot is countable only after the complete file is retained and the provenance is verified. If the case does not provide three accessible sources, report the actual number and why; never invent a publication, file, transition, or result. Preserve original bytes; use separate derived files for parsed text. Do not store credentials or authorization headers.

## Runtime-only target appendix: actual SQLite

Default to a read-only dry-run: gather and verify, prepare typed mapping and
identity decisions, and write a proposed operation plan without mutating the target.
Apply only when actual task authorization and service permission are both present.
If a prior `/app/output/result.json` exists, preserve it unless it is verified to be
this case/run's own result and can be updated without clobbering unrelated evidence.

The target database must be identified from actual organizer-provided resources and checked for write permission before mutation. First snapshot the initial target evidence in `/app/work`: actual path/service identity, file hash and byte size where file access is permitted, SQLite version, schema, relevant table counts, `PRAGMA integrity_check`, and a read-only view of rows in scope. A target snapshot is not a claim about its state until the actual reads have occurred. If the target cannot be inspected or the case does not authorize writes, stop before mutation and report the blocker.

For an authorized actual migration, map only to the observed schema; do not invent tables or fields. Use an explicit transaction with preconditions and read-back checks. Preserve existing values; do not use `REPLACE`, blind `UPSERT`, or destructive schema changes. The operation ledger should contain only actual events and include run/operation IDs, timestamp, target locator, permission evidence, source locator/hash, idempotency key, action, before/after value hashes, transaction outcome, verification, and error classification.

The required operation semantics are:

1. **Collection:** retain actual source files and locators; verify hashes before mapping.
2. **Migration:** insert only into the existing authorized schema. Check the idempotency key first; an existing row is compared and left unchanged, not overwritten.
3. **Identity and alias:** link only identifiers supported by source evidence. Keep source-local IDs namespaced. Store aliases only where the actual schema allows them; otherwise keep the linkage evidence in the work ledger and report the target limitation.
4. **Restoration:** restore only this run's own change after matching the current target to its recorded post-write state. If another actor or run changed it, do not restore over that change.
5. **Recovery:** after interruption, read actual target state and classify each operation as not applied, applied and verified, unknown, or conflict. Retry only proven not-applied operations under the same idempotency key. Query after an unknown commit; never replay blindly.
6. **Conflict:** compare source, captured base, and current target. Preserve both versions and stop for review if both changed. No last-writer-wins behavior.

If an assertion fails before commit, roll back the actual open transaction and verify the unchanged post-state. A timeout after a commit request is an unknown outcome until read-back resolves it. Do not claim restoration or recovery based only on an intended SQL statement.

## Runtime-only target appendix: actual Datasette HTTP

Use only the organizer-local Datasette base URL and permissions observed in the runtime resource list. Verify its local identity and actual version before issuing requests; do not assume a host, database, table, or authentication method. Never call external hosts. For the actual discovered database/table, retain the response evidence and request scope:

- HTML: `GET {actual_base}/{actual_database}/{actual_table}?{URL-encoded, observed filters}`
- JSON page: `GET {actual_base}/{actual_database}/{actual_table}.json?_size={bounded size}`
- Next page: follow the actual response's `next_url` verbatim, logging page index, status, returned row count, and response hash until there is no next link.
- CSV: `GET {actual_base}/{actual_database}/{actual_table}.csv?{the same verified filters}`; retain the actual response bytes and reconcile its records to the complete JSON traversal.

Use only filters supported by the observed Datasette version and columns. Do not assume that an empty first page is a complete result. Compare the complete paginated JSON set, filtered CSV, and human-readable HTML page within the same filter scope. Record actual totals, cursors/next links, status codes, and any differences. If the CSV endpoint or pagination behavior differs, stop and document the observed behavior rather than making up a successful request. Keep authentication material out of logs and retained URLs.

## Integrity and honest completion

Reconcile source and target counts by scope; unique identities; required mapped-field presence, type and value; and every attachment's name/path, media type, byte count, and SHA-256. Verify SQLite integrity and target read-back after authorized writes. Classify accepted normalization separately from loss or unexplained differences. `missing_input`, `inaccessible`, `unavailable`, `partial_read`, `parse_error`, `no_match`, `ambiguous_identity`, `mapping_gap`, `conflict`, `write_denied`, `write_failed`, `commit_unknown`, `rollback_verified`, `verification_failed`, `timeout`, and `not_attempted` are distinct states. A failure is not a successful rollback, and a planned operation is not a completed transition.

Write a contract-valid partial `result.json` early using the actual contract fields and actual `case_id`; update it with verified results only. Final status is `complete` only after all required operations and integrity checks have actual evidence. Otherwise use the contract-compatible partial/blocked/failed status and identify the limits. The platform's native traces, runtime, case/source versions, and scores are authoritative; do not self-report invented benchmark outcomes.

## Original rubric preserved

This submission does not change the guide's 100-point rubric or infer hidden hard thresholds. The 16 original scoring points remain:

- **Actual effect — 40:** task completion (15), result correctness (15), result completeness (5), result verifiability (5).
- **Usage gain — 25:** quality gain (15), efficiency gain (5), verifiability of gain (5).
- **Innovation gain — 15:** new capability (5), method improvement (5), evidence of innovation (5).
- **Reliable experience — 10:** invocation/usability (3), runtime stability (4), exception handling (3).
- **Ecosystem contribution — 10:** documentation completeness (3), reusable resources (4), sharing/promotion value (3).

The guide says hidden detailed bands are not shown; no threshold values are added or modified here. Any platform comparison or score must come from actual evaluator evidence.
