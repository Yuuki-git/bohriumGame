---
name: research-file-intake-version-audit
description: Inventory and organize a supplied research-file batch with read-only SHA-256 evidence, metadata provenance, collision-safe version links, and honest failure/recovery logs. Use for bounded research-file intake and archive handoff; not for executing supplied files, uploading to external storage, or silently mutating originals.
---

# Research file intake, versioning, and archive audit

## Purpose and boundaries

Make a supplied research-file batch findable and handoff-ready while preserving identity, provenance, version uncertainty, and failures. The minimum reliable outcome is a complete read-only inventory, byte-level hashes, metadata/source evidence, a proposed destination manifest, and a reconciliation record. Move/copy/rename only when the actual task requests an operation and its allowed output boundary is clear; never overwrite or alter original inputs.

This package does not upload to a private Zotero/cloud account, infer author/project/instrument metadata from filenames, execute or install supplied files, unpack archives by default, or claim an archive is complete when any item was skipped. Do not open active content such as macros or executable files. Treat downloaded documents/archives as untrusted data and use approved, non-executing parsers only.

## Runtime contract

1. Read `/input/case.json`, `/input/task.md`, and recursively inventory all supplied files and task notes. Preserve exact `case_id` and the full `output_contract`, including nested fields, types, enums, and artifact requirements. Use the actual case workorder over generic examples. Do not assume an original PDF, private Zotero account, publisher revision, or expected metadata exists unless it is actually supplied.
2. Record allowed root paths, permissions, file/record count, file types, readable ranges, timestamps only as supplied by the filesystem, and all missing/unreadable/unsupported items. Never follow symlinks or reparse points as if they were ordinary files; report them and stop traversal through them.
3. Work under `/app/work`; place requested deliverables under `/app/output`. Save an honest partial result as soon as inventory and full contract extraction are complete; update it as evidence and operations are checked. Finalize `/app/output/result.json` only in the actual contract shape, retaining `case_id`. If output contract forbids a suggested field or path, obey the contract.
4. Keep source bytes unchanged. The included `scripts/inventory.py` is read-only: run it on an explicitly supplied allowed root to list regular files, stream SHA-256, identify exact-byte duplicates, and report errors. It does not move, rename, extract, or edit files. Use only Python standard library; example invocation: `PYTHONDONTWRITEBYTECODE=1 python -u -B scripts/inventory.py --root /input/<actual-case-folder>`.

## Workflow

### 1. Inventory before deciding actions

Enumerate every path without following symlinks/junctions. Preserve the source-relative path and original name exactly (including Unicode, spaces, punctuation, and case). For each item, record file type/extension, byte size, hash if readable, available filesystem timestamps (not publication dates), permissions/errors if observable, and evidence source. Distinguish regular file, directory, symlink/reparse point, unsupported object, and unreadable item.

The inventory helper's SHA-256 describes the exact bytes at the time read; it is not a semantic identity or version label. If a file changes during hashing, mark it unstable and re-inventory before relying on the hash. Never use filenames alone to identify or overwrite a record.

### 2. Extract metadata conservatively

For every requested metadata field, keep `value`, source, source locator, extraction method, and status (`provided`, `parsed`, `inferred`, `missing`, `conflicting`, `not_checked`, or the contract's exact enum). Prefer a task-supplied sidecar or document field to a filename heuristic. Keep original value and normalized display value separately. Use `unknown`/missing rather than filling a plausible author, year, project ID, instrument model, or publication title. Distinguish filesystem modified time, file-creation time, experimental date, publication date, and import time.

Do not parse content types using unsafe or undocumented tools. If a supplied parser is used, state its tool/version and inspected page/record range. For encrypted, corrupt, image-only, huge, or unsupported files, preserve inventory information and mark content metadata unassessed. Do not claim full-text review from filenames or basic metadata.

### 3. Separate exact duplicates from possible versions

- **Exact byte duplicate:** same full-file hash and size. Keep all source paths and identify one candidate canonical copy only if the actual task defines a destination. Never delete extras unless explicitly instructed and permitted.
- **Possible version:** different bytes with evidence of the same underlying document (for example, a supplied administrative version note, explicit revision identifier, or content comparison). Record the evidence and relation as `possible_version`/review-needed until established.
- **Name resemblance only:** not enough to merge or declare a version. Preserve separate records.

Modification time can help order a version history but cannot alone prove which revision supersedes another. If there is an explicit version note, preserve its wording and source locator; do not promote a draft to final without evidence. Keep the entire source-to-output lineage.

### 4. Plan a collision-safe destination and operation

Translate the actual task's directory rules into an explicit plan before writing. Include each source path, intended destination, operation (`copy`, `move`, `rename`, `no_change`, `skip`), rationale, and collision handling. Do not invent directory semantics. Preserve the original filename unless a stated rule requires a new name; if renaming, preserve the original name in the manifest.

Default to a staging/output tree separate from `/input`; never write inside the input tree, traverse outside the task-authorized roots, or overwrite a non-empty destination. If a destination exists, compare content hashes and retain both names/records; ask for resolution rather than silently replacing. For a copy, verify source and destination size/hash after copy before declaring success. For a move explicitly requested, verify the destination and confirm the source path is absent afterward; if verification fails, record partial failure and do not delete other copies. Prefer atomic temporary destination then rename within the output filesystem when available.

Do not claim cloud upload, backup, sync, or long-term retention unless the approved connector actually performed it and returned evidence. Do not purge source or duplicate files by default.

### 5. Execute only authorized operations and reconcile

If the case authorizes actual file operations, perform only planned operations inside the authorized output boundary. Record one operation result per source, including status, destination path, before/after size and hash where relevant, timestamp/tool, errors, and recovery action. If a tool or permission fails, continue independent authorized items but keep global status partial. Never translate “not attempted” or “permission denied” into “complete.”

After operations, re-inventory the output and reconcile source-to-destination counts and hashes. Preserve conflicts and skipped paths. A missing source may be expected only after an explicitly authorized move and verified destination; never infer that a file was moved merely because it no longer appears in a later listing.

### 6. Produce and validate handoff artifacts

Follow the exact official contract. Where allowed, include:

- original `case_id`, input paths/root and read/permission scope;
- inventory rows with source path, file type, size/hash, timestamps, metadata provenance and parse state;
- exact duplicate groups and evidence-based possible-version links, with no filename-only merge;
- destination plan and one operation result per source item;
- output tree/manifest and source-to-output hash reconciliation;
- skipped/unreadable/unsupported paths, conflicts, recovery steps, and unknowns;
- parse/case status from actual contract enums, change record, and human handoff.

## Validation

- Every supplied source path is accounted for or has a specific inventory error; the input count and processed count are reconciled.
- No source file is changed; every authorized copy/move has a destination path and post-operation evidence.
- Exact duplicates are hash-and-size based; possible versions have explicit evidence; no record is merged by filename alone.
- Metadata values retain field-level provenance; missing, conflicting, and unparsed fields remain explicit.
- Output paths remain inside the authorized destination, and the final result matches every actual contract key, type, enum, and artifact requirement.

## Minimal use example (synthetic only)

**Input:** A fictional batch contains `run_A.dat` and `backup_A.dat`, two synthetic files with identical bytes, plus `notes.txt` containing the explicit note “draft 2 supersedes draft 1” for two other named files.

**Call:** “Inventory all files read-only. Hash the regular files. Report exact duplicates separately from the note-supported version relation. Do not delete, rename, or infer metadata. Produce the task-contract-shaped manifest.”

**Illustrative result:** “The two `.dat` paths are an exact-byte duplicate group (same synthetic SHA-256); retain both source locations unless the workorder authorizes deduplication. The two note-named files are a candidate version pair supported by the quoted administrative note; the note does not establish content equivalence. No operation was performed.” This illustrates the method only and is not case data or an official output schema.

## Failure modes and recovery

| Situation | Required handling |
|---|---|
| Permission denied, unreadable, or disappearing item | Keep the path and error in inventory; retry only if authorized; report partial coverage. |
| Symlink/junction or special file | Record without following; request an explicit safe handling rule. |
| Hash mismatch or file changes during scan/copy | Mark unstable, stop relying on that digest, and re-inventory or re-copy to a fresh destination. |
| Destination collision | Do not overwrite; preserve both and ask for disambiguation. |
| Metadata absent or contradictory | Preserve source values and field-level conflict; do not guess. |
| Archive requires extraction | Do not run archive contents; inspect only with an approved safe extractor into a new empty staging directory if explicitly requested. Record extracted paths and verify checksums where available. |
| Too much data or runtime limit | Save partial inventory, state exact completed/unreadable ranges, prioritize source preservation and operation reconciliation. |

## Scope limits

A matching hash establishes byte equality, not scientific equivalence or correct revision order. A file's location and modification time do not establish authorship or provenance. A checked directory tree is not proof of external backup, permanent retention, or semantic correctness. Human owners must approve ambiguous version merges, deletion, retention, and access-policy decisions.
