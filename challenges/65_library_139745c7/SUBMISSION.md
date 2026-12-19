# Submission notes — organizer-authorized library repair

This package defines a runtime workflow for the organizer-authorized repair of the
actual nine-document library: real-file inventory and backups, evidence-based
aliases/version notes/metadata, supported index recovery, and the case's semantic
searches/questions with source anchors. It contains no case files, real document
identities, operation traces, search answers, service addresses, or credentials.

## Files

- `SKILL.md` — installable runtime procedure, repair gates, search/anchor rules,
  operation recovery, output contract and failure handling.
- `library_repair_policy.py` — optional pure standard-library checks for hard
  filters, nine-item reconciliation, checksum/read-back classification, idempotency
  keys and conflict-safe restore preconditions. It does no file/service I/O.
- `retrieval-anchor-ledger.csv` — blank query and passage-anchor ledger.
- `source-repair-ledger.csv` — blank per-input-file mapping/backup/metadata/alias/
  version/index reconciliation template.
- `operation-ledger-header.csv` — blank column template for actual operation records.
  Runtime operation events belong as append-only JSON Lines in `operation-ledger.txt`.
- `operation-ledger.txt` — empty starter log; it contains no claimed operations.
- `reconciliation-ledger.csv` — blank expected/observed/difference ledger.
- `tests/test_library_repair_policy.py` — offline synthetic tests only.

No third-party dependencies, file parsers, database client, HTTP client, index
connector, permission API, or service is assumed. Install text files under the
runtime-provided Skill path (typically `/skills/weekly-skill/`). The runtime must
supply actual inputs and `environment/resources.yaml`; the Skill does not manufacture
either.

## Runtime behavior

Read the complete actual `/input/case.json` and `/input/task.md`, resolve the actual
`case_id` and entire `output_contract`, inventory the nine expected source slots
from actual files, and read the resource manifest at its actual supplied location.
Use only manifest-listed/actually exposed tools and organizer-local services. The
workorder authorizes scoped library/index repair, not storage ACL changes or guessed
writes. Before any mutation, preserve permitted source bytes and scoped target
before-images in `/app/work`, hash and verify backups, check actual write capability,
and record an idempotent operation plan. Apply only evidence-backed changes with
actual transactions or documented atomic operations, then read back and reconcile.
`/app/work` holds baselines, backups, logs and checkpoints. `/app/output/result.json`
uses the exact actual contract and case ID; write an early contract-valid partial
when permitted, and never fabricate a schema or result.

No actual nine-document case files or service manifest were present in the local
authoring environment. The package therefore contains no real repair, index, search,
recovery, or benchmark claims. The runtime Skill is responsible for using actual
case data and recording actual traces.

## Local checks

Run offline synthetic tests:

```sh
PYTHONDONTWRITEBYTECODE=1 python -u -B tests/test_library_repair_policy.py
```

Run the repository's shared packaging preflight from the repository root:

```sh
PYTHONDONTWRITEBYTECODE=1 python -u -B _tools/preflight_pkg.py challenges/65_library_139745c7 --no-github
```

A passing unit test or packaging preflight demonstrates only package/policy
properties. It is not evidence of access to a case file, service, index, permission,
repair, successful recovery, or search result. No GitHub URL was provided; no commit
or push was requested.
