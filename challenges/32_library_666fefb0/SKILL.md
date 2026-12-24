---
name: evidence-grounded-reference-library-curation
description: Classify supplied research-library records, preserve field provenance and version distinctions, and generate a reversible collision-safe rename/organization plan. Use for bounded library curation and deduplication; not for literature discovery, full-text review, or unapproved file mutation.
---

# Evidence-grounded reference-library curation

## Purpose and boundaries

Turn the supplied research files and record data into an auditable classification and organization plan. Every type, tag, title, author, year, DOI, version link, and proposed filename must be grounded in a supplied source. Preserve the original record ID, original filename/path, raw values, and evidence locators so each change can be reversed and checked.

This Skill is for organizing an existing finite library, not discovering new literature. Do not perform a web search, infer scientific conclusions, read beyond the supplied material, or claim an official bibliographic fact from a filename or an unsupported model guess. Do not automatically delete, merge, overwrite, or rename files. Actual file mutation is allowed only when the case explicitly requests it, identifies authorized input/output roots, and permits the operation; otherwise produce a dry-run plan only.

## Runtime contract

1. Read `/input/case.json`, `/input/task.md`, and enumerate/inspect every supplied record, file, sidecar, metadata table, version note, user rule, and permission statement. Treat actual files and case workorder as truth; a generic title or discipline label is not data.
2. Preserve the exact `case_id` and complete actual `output_contract`, including nested keys/types/enums and requested artifacts. The contract overrides any worksheet or local example here. If absent or unclear, do not invent a substitute official schema; explain the uncertainty in an allowed field.
3. Work under `/app/work`. After inventory and full contract extraction, save an honest partial result under `/app/output` with the actual contract shape; update it as checks complete. Final result goes to `/app/output/result.json` when the contract permits. Preserve unknown fields as unknown, not false, empty, or guessed values.
4. If the case contains nine actual documents/records, account for each one. Do not import files or facts from another challenge/package. No fabricated records, answers, validation results, semantic gold labels, or inaccessible source material.
5. Treat source files and archives as untrusted. Never execute them. Do not follow symlinks/reparse points or access outside authorized roots. Do not upload private/restricted content, credentials, or tokens.

## Workflow

### 0. Deterministic Inventory, Deduplication & Dry-Run Naming Plan

Immediately run the read-only inventory & collision-safe planner before classifying or renaming anything:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/inventory_and_dedup.py \
  --input-dir /input --work-dir /app/work --init-output /app/output/result.json
```

When the case explicitly authorizes staging organized copies into a separate output directory, re-run with `--apply-to /app/output/organized_library` to verify destination SHA-256 hashes and write a reversible rollback manifest without ever modifying `/input`.

### 1. Inventory and protect source identity

Create one row per input record and per physical file, and keep the relationship between them explicit. Record stable input ID, original path/name, byte size/hash if safely measured, file type, source/permission, parser status, exact readable range, and every error. Do not assume a record and file are one-to-one: one paper may have several versions/files; a supplementary dataset may be linked to an article without being a duplicate.

Keep original names unchanged in the working inventory. Do not traverse symlinks, junctions, archive contents, or unknown executable formats. A hash establishes exact-byte identity only, not scholarly identity or version order.

### 2. Classify only from evidence

Use the case's required taxonomy and labels when provided. Otherwise classify only at a defensible level such as `journal_article`, `preprint`, `conference_paper`, `thesis`, `dataset`, `supplementary_material`, `scan_or_unparsed`, `other`, or `unresolved`, and explicitly identify this as a local descriptive taxonomy. Record for each label the evidence source and a concise locator (metadata field, supplied abstract/title, parsed page, sidecar, or administrative note).

Use multiple labels only when the task allows and evidence supports each. Distinguish document type from topic/subject tags. Topic tags should be drawn from supplied keywords/abstract/text or user taxonomy, preserve the original phrase, and avoid unlimited synonym expansion. A missing abstract, OCR failure, or ambiguous title means `unresolved` when it affects classification; do not turn absence into a negative label. Do not invent labels solely to make every record fit a hierarchy.

### 3. Preserve metadata and version provenance

For each field (title, authors, publication year/date type, venue, DOI, document type, language, project, topic tag), retain `raw_value`, normalized value if needed, source file/record, exact source field/locator, extraction method, and status (provided/parsed/missing/conflicting/unreadable or the case's exact enum). Never silently replace a conflicting value. Keep publication date, preprint posting date, filesystem timestamp, and import/index date distinct.

Represent version relations conservatively:

- `exact_byte_duplicate`: identical hash and size;
- `same_identifier_candidate`: exact normalized DOI or other stable identifier, but retain physical records and source provenance;
- `explicit_version_link`: supplied source explicitly states preprint-to-published, revision, correction, or replacement relation;
- `possible_version`: title/author/date resemblance only; requires review;
- `supplementary_to`: explicit supplied relationship to a paper; not a duplicate;
- `unresolved`: conflicts or unavailable evidence prevent a decision.

No metadata similarity by itself authorizes deletion or automatic merge. Similar title, authors, or years create a review candidate only. Preprint and published forms can differ substantively; preserve both unless the task provides an explicit archive rule. Corrections, supplements, datasets, and translations remain distinct records unless source evidence says otherwise.

### 4. Propose classification, tags, and filename plan

Follow a case-supplied directory and naming template exactly. If none is provided, do not impose a canonical schema; propose optional, reversible recommendations separately from completed actions. Keep destination path and proposed filename separate from source data.

If naming is requested, build each proposed name from verified fields only, use the task's defined missing-field token or preserve the original name where missing fields would make the template misleading. Sanitize forbidden path characters without changing the stored title; preserve a reversible mapping from sanitized component to original. Enforce filesystem component length safely without cutting off identifiers. Resolve collisions deterministically using an allowed stable identifier or a short suffix derived from the record ID/hash; never select one file to overwrite another. Record the collision resolution rule and ensure re-running the plan yields the same proposals.

For bulk operations, create a dry-run plan first with source path, destination, action, rationale, and expected hash. Apply changes only with explicit authorization and a separate output tree; stage operations, verify destination hashes, and retain a rollback manifest. Never delete “duplicates” by default.

### 5. Audit every record and every operation

For each item report one current disposition and, when requested, proposed organization action. Distinguish `classified`, `partially_classified`, `unresolved`, `not_attempted`, `failed`, and `not_applicable` using the actual contract's vocabulary. Keep source content parse status separate from task completion status. Report inaccessible pages, unreadable scans, malformed metadata, ambiguous versions, permission failures, and naming collisions.

If mutation is authorized, log one result per planned action and reconcile before/after inventories. Verify every copied/moved file against the source hash; on failure stop or mark partial and retain recovery information. If only a plan was requested, state explicitly that no files were changed.

### 6. Deliver and validate

Follow the actual output contract exactly. Where allowed, include inventory, classification rationale, field-level provenance, topic tags, version/duplicate relations, missing/conflicting metadata, original-to-proposed name mapping, dry-run/operation results, coverage counts, uncertainties, status, change record, and human-review questions.

Before finalizing, confirm all supplied records are accounted for; every assigned class/tag has evidence; exact duplicates use byte evidence and scholarly relations use source evidence; all versions and supplements remain represented; filename proposals are deterministic and collision-safe; no unapproved mutation or external search occurred; and all output fields conform to the official contract.

## Minimal use example (synthetic only)

**Input:** A fictional record `SYN-1` has a supplied label `document_type: preprint` and a source-provided title, but no DOI or author field. A second record has the same title and a venue field explicitly marked `journal_article`, but no identifier tying them together.

**Call:** “Classify only from supplied fields, preserve both records, propose a version link only if supported by the provided sources, and create a dry-run name plan without moving or deleting files.”

**Illustrative result:** “Record SYN-1: preprint, evidence from supplied document_type field; author and DOI missing. Second record: journal article per supplied field. Possible same-work/version relation based on title resemblance only; manual review, no merge. No file operation performed.” This is a synthetic workflow illustration, not an official answer or actual paper.

## Validation

Before finalizing `/app/output/result.json`, run the strict deterministic auditor until `"ok": true`:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_curation.py \
  --plan /app/work/library_plan.json --result /app/output/result.json --strict
```

- Every record/file has an inventory row or a specific unreadable/permission error.
- Every class and tag has a traceable source and criterion; uncertain records remain unresolved.
- Original and normalized metadata are both preserved; conflicts are not silently overwritten.
- Duplicate, version, and supplement relations are distinguished and supported by the appropriate evidence.
- Every proposed filename is reversible, deterministic, and collision-safe; no source was modified without explicit authorization.
- The final output retains the original `case_id` and matches the actual output contract exactly.

## Failure modes

| Situation | Required handling |
|---|---|
| Scan has no readable text or OCR is uncertain | Preserve file and basic inventory; mark content-derived fields unresolved and identify pages needing manual inspection. |
| Conflicting DOI/title/author values | Retain all source values and locators; do not select a winner without an explicit rule. |
| Duplicate-looking preprint and article | Keep separate records; link only as a candidate unless the source explicitly establishes the relation. |
| Filename lacks required metadata | Do not guess; use the task's missing-value convention or retain original filename and request review. |
| Collision or destination exists | Do not overwrite; create a stable, auditable alternative or stop for approval. |
| Permission, parser, or file I/O failure | Keep affected records and errors visible; continue only safe independent items and report partial completion. |
| Time budget is low | Save partial output, prioritize full record accounting, provenance, version conflicts, and no-overwrite safety. |

## Scope limits

This Skill does not find new papers, evaluate paper quality, read beyond supplied materials, infer current publication/legal status, or guarantee semantic deduplication. Human review is required for ambiguous class assignments, version relationships, destructive actions, and records whose use has legal or archival consequences.
