---
name: porous-materials-bilingual-terminology
description: "Build, audit, and maintain evidence-linked Chinese-English terminology tables for porous-material gas adsorption and pore-structure characterization from user-provided offline materials. Trigger for term harvesting, bilingual concept alignment, source-backed glossary review, and controlled terminology updates. Not for literature search, article retrieval, unsupported translation, or fields outside the declared evidence scope."
trigger:
  - Build or review a Chinese-English scientific terminology table from supplied sources.
  - Audit an existing term bank or apply documented change requests.
  - Preserve source evidence, uncertainty, versions, and reviewer status for scientific terms.
not-for:
  - Searching the web, downloading papers, or citing any material not supplied with the task.
  - Guessing term pairs, definitions, boundaries, source IDs, quotations, locators, dates, hashes, or execution results.
  - General translation, manuscript polishing, or terminology outside porous-material gas adsorption and pore-structure characterization without a separately frozen and verified task.
---

# Bilingual Terminology Library Skill

## Scope and non-claim

This Skill is narrowly scoped to scientific terminology for gas adsorption in porous materials and pore-structure characterization. It can audit supplied tables (C01), build from supplied source contexts (C02), and apply requested changes to an existing table (C03). It does not perform literature discovery. A term is formal only when the supplied evidence supports the bilingual concept match and the definition/boundary. Topic labels and requested concepts are not answers. Do not fill a quantity target with guesses.

The checked-in `cases/C01`–`cases/C03` directories are **blocked outputs**, not completed scientific results. The pinned official dataset was downloaded, and the three official case `input.json` files plus common task/output/scoring resources are preserved under `official_materials/dataset-v1/` and copied byte-identically to the matching `cases/C0X/input.json`. The dataset's public manifest does not include the case-referenced old glossary, brief, sources, source cards, evidence, provenance, or change-request materials; exact missing assets are recorded in each `cases/C0X/material-status.json`. Keep term/source/evidence arrays empty until the required case materials are supplied. Do not present this partial download as a validated or accumulated glossary.

## Workflow

### Contract-first entry protocol

1. Read the actual runtime `case.json`, task instructions, and every file made available under the case input root. If a resource manifest is supplied, read it too. Do not search outside those supplied paths. In this local package, `cases/C0X/input.json` is the byte-identical downloaded official case configuration; `cases/C0X/material-status.json` inventories which referenced materials are actually present or missing. The package's `local-input-inventory-pre-download.json` is retained only as a superseded authoring snapshot.
2. Locate the runtime's exact `output_contract`. Preserve its complete JSON value unchanged in the final machine-readable result (including exact names, keys, types, enum spellings, and literal tokens). Do not reconstruct a missing contract from memory. If it is absent, record `missing` and stop at a clearly marked partial/blocked result. The package-local `output_contract` in each input is this package's declared contract; it is not a claim that a platform runtime contract was supplied.
3. Inventory each expected and available file before interpreting it. Record relative path, whether present, actual read status, file version/edition where supplied, and SHA-256 of the exact bytes when available. Never claim a hash or version for a file not inspected. Preserve the original input bytes and do not overwrite source material.
4. Keep **missing** (not supplied), **unread** (present but not read), **access_failed** (an attempted read failed; record the attempt and failure), and **concept_mismatch** (material was read and demonstrates a genuine concept mismatch) distinct. Missing is not access failure; a keyword hit is not a concept match.
5. If required materials are absent, write a blocked/partial record and identify exactly what must be supplied. Do not substitute network sources, prior knowledge, fabricated case data, or guessed file paths. No internet access is allowed for these public offline cases.

## Case-specific work

- **C01 — audit existing terms:** Preserve the source table as the original version. For each row, trace its evidence, check expression and concept alignment, document merge/reject/retain decisions, and move unsupported or disputed items to pending. The guide describes a seven-row organizer-written sample, but that sample is not present in this workspace; do not recreate it.
- **C02 — build from source context:** Start from supplied source contexts and the six declared concept themes, not from a bilingual answer list. Extract candidates only from actually read text, establish the source's own term use and scope, then decide whether bilingual expressions denote the same concept. Record the read range and achieved coverage. Offline source processing is not online literature search.
- **C03 — maintain a version:** Retain stable IDs and the original table; apply each supplied request as a separate, traceable change. Record before/after values, evidence, merge destination, unresolved outcome, and reason. Treat alternate entrances to one paper as one underlying source. If full text is unavailable, record the actual access state and limit the claim; never invent a quotation.

## Evidence and source rules

- One `sources.json` row represents one underlying scholarly work/version, not each representation of that work. A source card and its structured entry in `sources.json` are two views of one source and must never be counted twice. Link alternate identifiers/entrances using `same_work_as` or an explicit duplicate note; retain distinct works only when the supplied metadata supports that distinction.
- A formal term needs at least one `evidence.json` record tied to a `source_id`, with an authentic short original quotation, exact locator (page/section/table/figure/line or equivalent supplied anchor), actual `read_scope`, and the supported claim. Quote only the minimum text needed. Do not distribute article full text or infer unprovided copyright permission.
- Use a real literature identifier (such as DOI or another identifier present in the supplied source) only as supplied or directly verifiable within the provided materials. If absent, do not manufacture one; do not promote an unidentifiable item to a fully evidenced term. Input source material may document an identifier without authorizing full-text redistribution.
- Keep `collected` as the organizer's inclusion/provenance state and `review_status` as a separate evaluation state. `collected` does not mean academically verified. Use `verified` only after human concept review against evidence; structure validation alone cannot set it.
- Never treat spelling variants as synonyms automatically. Merge only with explicit concept-level justification and a recorded redirect from retired ID to surviving stable ID. Preserve IDs through revisions; never reuse an ID for a different concept.

## Output contract and record fields

For each case, keep all seven files under its `output/` directory: `terms.json`, `pending.json`, `sources.json`, `evidence.json`, `changes.json`, `run-log.json`, and `summary.md`, as listed in the preserved official `official_materials/dataset-v1/resources/common/output-requirements.md`. The downloaded case inputs do not contain a JSON `output_contract`; if the actual platform runtime supplies one, preserve its complete value unchanged and satisfy it in addition to these reference-package files.

Each formal term record must contain:

- `term_id`: durable, unique ID; never derive it from a position that can change.
- `zh`, `en`: supported Chinese and English expressions.
- `subfield`, `definition`, `boundary`, `aliases`.
- `source_refs`, `evidence_refs`: resolvable IDs; a record without evidence is not formal.
- `inclusion_status` (for example, `collected`) and `review_status` (for example, `not_reviewed`, `in_review`, `verified`, or `rejected`) as separate fields.
- `provenance`: original/current version and change linkage where applicable.

Each pending item must have a stable `pending_id`, any supplied candidate text (which may be null), a precise `reason`, `missing_evidence` or unresolved question, source/evidence references if any, and status. Pending items are not formal terms. Keep case-level missing-input blockers separate from pending terminology concepts.

Each source record should preserve the supplied literature identifier, title/authors/year only when present, source type, local input path, edition/version when supplied, exact SHA-256 when computed, `read_status`, actual `read_scope`, locator coverage, license/redistribution note if supplied, and duplicate-work linkage. Each evidence record needs `evidence_id`, `source_id`, `locator`, `original_quote`, `read_scope`, supported claim, and linked term/pending IDs. Do not fabricate missing values: use `null` only where the schema permits and explain why; otherwise mark the record pending/blocked.

`changes.json` must preserve original and revised values, target stable ID, request ID, rationale, evidence refs, merge destination if relevant, and whether the change was applied, deferred, or rejected. `run-log.json` must distinguish a case run from package validation and record actual inputs, tools/model only if actually used, start/end or duration only if measured, statuses, limitations, and errors. Never synthesize a run record. `summary.md` must state scope, exact material read, outputs, unresolved points, and whether the case was completed, partial, blocked, or failed.

## Validation gates

1. **Inventory gate:** every referenced file has a truthful availability/read status; all source representations are deduplicated by underlying work.
2. **Evidence gate:** every formal term resolves to at least one source and evidence record; the quote and locator were actually read. Otherwise move the item to pending or leave the case blocked.
3. **Concept gate:** a human checks bilingual equivalence, definition, and boundary. Automated checks may validate fields and references, flag possible duplicates, compare versions, and verify hashes; they must not decide scientific equivalence, correctness, or review status.
4. **Change gate:** C03 changes have a before/after trace and preserve the original version and stable IDs. A no-op or unfulfilled request is recorded, not silently dropped.
5. **Contract gate:** validate all required file names, JSON parseability, field types, enumerations, source/evidence links, and SHA-256 manifest. A passing structural check is not an academic review.
6. **Package gate:** UTF-8 text only; no more than 50 files, 500 KB per file, 2 MB total, and no symlinks. Do not include PDFs, office documents, images, full papers, logs as separate files, or credentials. Do not add `GITHUB_URL.txt` without an actually authorized and verified public remote.

## Local validation and reuse

The package checker is deliberately structural; it does not extract or judge terminology. Run from the package directory:

```sh
PYTHONDONTWRITEBYTECODE=1 python -u -B tools/check_package.py --self-test
PYTHONDONTWRITEBYTECODE=1 python -u -B tools/check_package.py --check
```

Use only supplied materials for a new frozen task. Copy this package contract, declare the field and subfield boundaries, inventory authorized inputs before the run, and create separate C01/C02/C03 public task/input definitions. Freeze `input.json` and hash it before execution. If a public case bundle is missing, leave the term/evidence arrays empty, mark the run blocked, and request the missing authorized materials; do not represent the template as an accumulated glossary.
