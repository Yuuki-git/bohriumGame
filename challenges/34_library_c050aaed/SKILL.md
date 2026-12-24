---
name: source-linked-reading-annotation-curator
description: Preserve research annotations as versioned, searchable notes linked to the exact source file, SHA-256 version, page, bounding box, verbatim quote, annotation type, raw color, and extraction method using deterministic indexing and strict provenance auditing. Use for annotation curation and retrieval over supplied files; not for literature search, full-paper interpretation, manuscript writing, or unsupported scientific conclusions.
---

# Source-Linked Reading-Annotation Curation

Convert supplied highlights, underlines, margin notes, web clippings, sidecar exports, or handwritten marks into searchable, version-preserving note records without losing source identity, page/coordinate anchor, raw color, or extraction provenance. Keep verbatim quotations strictly separate from user commentary, agent paraphrases, or inferred links.

## Runtime & Budget Discipline

- **Sandbox roots**: treat `/input` as strictly **read-only** (never modify original PDFs/exports or follow symlinks outside authorized roots); place working indexes and drafts in `/app/work`; write final deliverables and `/app/output/result.json` under `/app/output`.
- **Zero bytecode**: always run Python with `PYTHONDONTWRITEBYTECODE=1 python3 -B`.
- **Budget discipline**: operate within 64 requests, 900 seconds, and 16,384 tokens per response. Run deterministic indexing in Step 1, save an honest early checkpoint (`partial`/`blocked`, never `"completed"` prematurely), and run strict provenance auditing before finalizing.
- **Ground truth & contract fidelity**: actual `/input/case.json`, `/input/task.md`, administrative version notes, and supplied files govern over generic labels. Preserve exact `case_id` and the entire actual `output_contract` (every nested field, type, enum, and artifact). Keep `parse_status` distinct from `case_status`.

## Workflow

### Step 1 — Deterministic Inventory, Version Hashing & Annotation Indexing

Immediately run the read-only indexer before curating or answering retrieval queries:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/index_annotations.py \
  --input-dir /input --work-dir /app/work --init-output /app/output/result.json
```

1. Read `/input/case.json`, `/input/task.md`, administrative source/version notes, and `/app/work/annotation_index.json`.
2. Reconcile source documents, exact SHA-256 content hashes, duplicate-copy clusters (`duplicate_file_clusters`), duplicate-annotation clusters, and read errors (encrypted/corrupt PDFs, missing files).
3. Establish source/version identity before merging anything: preserve explicit administrative version notes verbatim and cite their locator. File modification time alone never establishes publication version. **Do not relocate the highlight** across editions or merge annotations across preprint/published versions merely because titles match.

### Step 2 — Preserve Raw Annotation Attributes & Separation of Facets

For every annotation record, retain without distortion:
- stable `annotation_id`, `source_doc_id`, exact file SHA-256/version, `page number` (in source indexing convention), and `bounding box` / rectangle / quad points if available;
- raw annotation text and quoted source text separately (never overwrite verbatim quotes with paraphrase);
- `annotation_type` (`highlight`, `underline`, `strikeout`, `comment`, `sticky_note`, `handwriting`, `web_clipping`, or `unknown`);
- `color (raw value` plus any supplied label only; **Store raw color only** when no color legend is provided—never invent importance or sentiment meanings);
- `extraction_method` (`native PDF annotation` layer, sidecar/JSON/CSV export, OCR, visual transcription) and explicit `OCR-derived` uncertainty flag (never present uncertain OCR as verified verbatim text).

### Step 3 — Conservative Structuring, Linking & Deterministic Retrieval

1. Build structured note records linking back to exact `annotation_id`s using `references/annotation-ledger.md` as a working aid in `/app/work` (never replacing the official `output_contract`).
2. Normalize tags only via supplied controlled vocabulary or an explicit local synonym map while preserving original raw tags. Do not link notes into a dense graph from shared keywords alone; state an explicit basis or label as a retrieval suggestion.
3. For retrieval queries requested by `/input/task.md`, run deterministic local search over `/app/work/annotation_index.json`:
   ```bash
   PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/index_annotations.py \
     --index /app/work/annotation_index.json --query "<terms>" [--tag "<tag>"] [--doc "<doc_id>"]
   ```
   Report exact matching `annotation_id`s, verbatim snippets, source locators, and honest `no_hit` / recall limits—never fabricate hits.

### Step 4 — Contract Assembly & Strict Provenance Audit

1. Assemble `/app/output/result.json` programmatically with exact `case_id`, full `output_contract`, source/version inventory, raw-vs-structured annotations, retrieval results, unreadable/uncertain ranges, and honest `parse_status` vs `case_status`.
2. Run the strict auditor and resolve every hard error until `"ok": true`:
   ```bash
   PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_annotations.py \
     --index /app/work/annotation_index.json --result /app/output/result.json --strict
   ```

## Minimal Synthetic Example

**Synthetic input (illustrative only):** `/input/case.json` (`case_id="SYN-ANN-001"`), `/input/export.json` containing one yellow highlight (`#ffff00`, no color legend) on page 4, bbox `[10, 20, 80, 35]`, quote `"synthetic statement"`.
**Execution:** Run `index_annotations.py` -> indexes `SYN-A1` with SHA-256 and `color_meaning="not_supplied"` -> query via `--index ... --query "synthetic"` -> assemble `result.json` preserving verbatim quote and raw `#ffff00` without guessing color meaning -> pass `audit_annotations.py --strict` with `"ok": true`.

## Validation

- [ ] `index_annotations.py` ran cleanly; all supplied documents, versions, SHA-256 hashes, duplicate clusters, and skipped/corrupt files are captured in `/app/work/annotation_index.json`.
- [ ] Raw annotations, verbatim quotes, paraphrases, and interpretations remain separate linked records.
- [ ] Page numbers, bounding boxes, annotation types, raw colors, and `OCR-derived` flags are preserved without inventing color meanings or snapping unresolved anchors.
- [ ] Every retrieval hit resolves to a real `annotation_id` and exact source locator; misses are reported honestly.
- [ ] `audit_annotations.py --strict` exits `0` with `"ok": true`, `0` errors, zero placeholder leaks, zero quote distortion, unchanged source SHA-256 hashes, and honest `parse_status` vs `case_status`.

## Failure modes & 900s Degradation Order

| Situation | Required Deterministic Handling |
|---|---|
| Encrypted/corrupt file or missing permission | Inventory file and exact error; never bypass restrictions; set `parse_status="partial"`/`"failed"` and mark affected annotations unavailable. |
| Scan without text layer or low-confidence OCR | Retain page/region and `OCR-derived` uncertainty; request visual/human review before treating text as verbatim quote. |
| PDF coordinate/page indexing mismatch | Preserve extractor's convention and tool provenance; do not silently convert page indices. |
| Annotation aligns only loosely with adjacent text | Leave anchor unresolved; do not snap to nearest paragraph. |
| Same document has multiple versions | Keep annotations attached to their exact SHA-256 version; mark candidate alignment separately. |
| Color meaning absent | Store raw color only; do not infer importance, sentiment, or category. |
| Budget running low (`< 180s` or `< 8` reqs) | **Tier 1**: keep complete inventory + indexed annotations + requested exact queries; **Tier 2**: freeze optional cross-note relation expansion and list unprocessed items with honest `case_status="partial"`; **Tier 3**: run `audit_annotations.py --strict` before exit. |

## Scope Limits

A precise anchor does not verify scientific truth; OCR and visual transcriptions require human review for consequential use. This Skill does not discover new literature, judge study quality, or guarantee exhaustive semantic recall.
