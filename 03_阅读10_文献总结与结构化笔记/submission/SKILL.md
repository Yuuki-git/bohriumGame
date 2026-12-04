---
name: literature-structured-notes
description: >-
  Section-aligned, condition-preserving, anchor-verified scientific literature summarization
  and structured note-taking skill (文献总结与结构化笔记). Transforms papers (PDF, Markdown,
  DOCX, HTML, LaTeX, TXT, JSON) into four linked outputs: (1) Native Section-Aligned Digest
  preserving native headings and transitions (对得上), (2) Standardized Comparable Paper Card
  marking reported vs not_reported vs cannot_determine (留得住), (3) Validity Conditions &
  Boundary Ledger, and (4) Deduplicated Atomic Knowledge Items with verified anchors
  [section_id | page/locator | paragraph_id | verbatim quote] (找得回、用得上). Exports
  Markdown, JSON, JSONL, CSV, and contract-strict result.json with parse_status/case_status,
  document_structure, missing_information, and a 10-check verification ledger. Use for
  summarizing papers, building paper cards, extracting knowledge items, or answering grounded
  questions on papers. Do NOT use for literature search, PDF downloading, BibTeX formatting,
  full-text translation, manuscript polishing, peer-review rebuttal, figure plotting,
  Nanopublication RDF/TriG serialization, or general software debugging.
---

# Literature Summarization & Structured Note-Taking (`literature-structured-notes`)

Build **structure-faithful, condition-preserving, provenance-verified, reusable** research notes — never flattened summaries or fabricated metadata.

> **Hygiene**: Scripts live beside `SKILL.md` (`/skills/weekly-skill/scripts/notes_workflow.py`). Always invoke Python with `PYTHONDONTWRITEBYTECODE=1 python3 -B` (zero `__pycache__`/`.pyc`).

## Core Rules (4 Pillars | 64 requests / 900s / 16384 tokens)

1. **对得上**: Follow native headings, numbering, order, and transitions; never force IMRaD onto non-IMRaD papers.
2. **留得住**: Pair findings with enabling premises and failure regimes; mark `reported`, `not_reported`, or `cannot_determine`.
3. **找得回**: Bind claims to `{doc_id, section_id, page, paragraph_id, [figure_id/table_id/equation_id], evidence_quote}` verified against `paper_index.json`. Integer `page` **only** for PDFs; `page: null` for non-PDFs.
4. **用得上**: Decouple `parse_status` (`ok`|`partial`|`failed`), `case_status` (`completed`|`partial`|`blocked`|`failed`), and `status`. Bootstrap is never `completed`. Never fabricate defaults (`""`/`[]`/`{}`/`False`) or dump raw `output_contract` into `result.json`.

## Workflow

### Step 1 — Read `/input/case.json` (`output_contract`) & `/input/task.md` Verbatim FIRST
Read both files line-by-line before running scripts:
- Capture `case_id`, source files, output language, custom fields, and substantive questions.
- Inspect `output_contract` (flat dict keeping `title`/`description`/`type`; JSON Schema `properties`/`required`; `required_fields`/`optional_fields`; `list[str]`/`list[dict]`): separate literal tokens (preserved verbatim), canonical keys (auto-mapped only when non-empty & type-compatible), and custom required fields for `/app/work/contract_answers.json`.

### Step 2 — Run `prepare` (Bootstrap + Indexing + Scaffold)
```bash
SKILL_DIR="$(dirname "$(readlink -f /skills/weekly-skill/SKILL.md 2>/dev/null || echo /skills/weekly-skill/SKILL.md)")"
PYTHONDONTWRITEBYTECODE=1 python3 -B "$SKILL_DIR/scripts/notes_workflow.py" prepare \
  --input-dir /input --work-dir /app/work --output-dir /app/output
```

Creates early non-completed `/app/output/result.json`, `/app/work/bootstrap_manifest.json` (ignoring aux `rubric.json`/`schema.json`/`metadata.json`/`README.md` & `output_path`/`result_path`), `/app/work/paper_index.json` (`pymupdf -> pdfplumber -> pdftotext -> pypdf` + OCR, 2-col order, non-PDF `page: null`, `document_structure`; never dump full JSON), `/app/work/reading_outline.md`, `/app/work/sections_text/*.txt`, and `/app/work/notes_draft.json` (`cannot_determine` if unreadable).

### Step 3 — Read `reading_outline.md` & `sections_text/*.txt`, Author `notes_draft.json`
1. Read `/app/work/reading_outline.md`; check `Diagnostics & Edge-Case Alerts` (encrypted, scanned, garbled, missing visual refs, `needs_batched_reading`).
2. Read `sections_text/*.txt` (if `needs_batched_reading`, 1 batch ~8–10k chars/turn, saving incrementally).
3. Author views (`references/field_dictionary.md`, `references/anchor_conventions.md`):
   - `paper_card`: `reporting_status`, `verification_mode` (`machine_checkable`|`human_review_required`), `reason_if_unreported`, `anchors`.
   - `section_summaries`: native order; `purpose`, `core_argument_and_methods`, `key_evidence_and_results`, `transition_from_previous`, `transition_to_next`, `conditions_and_caveats`, `anchors`.
   - `condition_boundaries`: `claim_ref`, `finding_statement`, `condition_type`, `enabling_conditions`, `failure_or_exclusion_regime`, `anchors`.
   - `knowledge_items`: atomic items with `conditions_of_validity` & `anchors`; merge acronym/expansion pairs unless polysemous.
   - `task_specific_answers` & `uncertainty_and_conflicts`: grounded answers + extraction-limit disclosures.
4. Copy exact `paragraph_id`, `section_id`, `page` (`null` for non-PDFs), and verbatim source-language `evidence_quote` (8–35 words); attach every paragraph supplying cited numbers.

### Step 4 — Deterministic Verification & Repair Loop
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B "$SKILL_DIR/scripts/notes_workflow.py" verify \
  --index /app/work/paper_index.json --notes /app/work/notes_draft.json \
  --report-json /app/work/verification_report.json --report-md /app/work/verification_report.md --strict
```

Fix every `ERROR` in `/app/work/verification_report.md` and re-run `verify --strict` until `errors_count == 0` (max 3 iterations).

### Step 5 — Supply `--contract-answers` and Run Strict Export
Put custom `output_contract` values in `/app/work/contract_answers.json` BEFORE export — NEVER hand-edit `/app/output/result.json` afterward to bypass validation:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B "$SKILL_DIR/scripts/notes_workflow.py" export \
  --notes /app/work/notes_draft.json --index /app/work/paper_index.json \
  --verification /app/work/verification_report.json --manifest /app/work/bootstrap_manifest.json \
  --contract-answers /app/work/contract_answers.json --output-dir /app/output --strict
```

(Omit `--contract-answers` if unused.) Confirm `/app/output/` has `structured_notes.md`, `structured_notes.json`, `knowledge_items.jsonl`, `paper_card_row.csv`, and `result.json`.

## Validation

`verify_notes.py` and `export_notes.py` write a **10-check `verification` ledger** to `result.json` (`verification.status: "pass" | "fail"`):

1. `required_fields`: required Paper Card, note views, and contract fields filled without fabricated defaults.
2. `output_contract_integrity`: two-tier leak gate across flat dicts, JSON Schemas, `list[str]`, `list[dict]`. Tier-1 sentinels (`None`, blank, `TBD`, `TODO:`, `FIXME:`, `<...>`, `{{...}}`, `["string"]`, `a|b`, `待补充`/`待填写`, recursive `any(...)`) avoid false positives on real prose; Tier-2 checks unchanged `case.json` templates only.
3. `native_section_alignment`: native order, valid section IDs, substantive coverage (heading-only parent sections emit `WARNING`).
4. `page_range_validity`: valid integer pages on PDFs; strict `page: null`/`page_start: null`/`page_end: null` on non-PDFs.
5. `anchor_and_quote_grounding`: exact locators, min quote length (>= 4 compact chars), CJK bigram contiguous-run check.
6. `numeric_grounding`: case-sensitive units (`10 mM` vs `10 mm` fails; equivalent/unitless pass), scientific notation (`1e-4` == `10^-4` == `10⁻⁴` == `10^{-4}`), leading-dot decimals (`p < .05`), range units (`10-20%`), range/model masking (`pp. 12-18`, `ResNet-50`, `ImageNet-1K`), context-aware year skip (audits `2000 cycles`, `2048 tokens`).
7. `knowledge_dedup_and_consistency`: exact duplicate ID/term errors; polysemous `ACRONYM_SYNONYM_SPLIT` and polarity conflicts emit `WARNING`.
8. `unreported_and_missing_info_discipline`: valid `reporting_status` on card/boundary/task answers and `reason_if_unreported` mirrored in `missing_information`.
9. `placeholder_leak_free`: zero Tier-1 sentinels across all 6 auxiliary scaffold fields and `result.json`.
10. `extraction_limit_disclosure`: encrypted, scanned, and garbled limits disclosed in `uncertainty_and_conflicts` and `missing_information`.

**Gate Semantics**: `export` auto-reruns verification if `verification_report.json` is missing or stale. Any error or leak sets `verification.status = "fail"`, `verification.output_contract_integrity.status = "fail"`, resets bool audit aliases to `false`, downgrades `case_status`/`status` to `"partial"`, and exits **`1`** under `--strict` (or **`0`** with `--allow-partial`).

## Failure Modes & 900s Degradation Order

Playbooks: `references/edge_cases.md`, `schemas/*.schema.json`.

| Symptom | Action |
| :--- | :--- |
| Malformed `case.json` | `bootstrap` degrades safely (`parse_status: "failed"`, `case_status: "blocked"`, `missing_information`). |
| Encrypted / scanned PDF | Never bypass/fabricate; keep `cannot_determine` scaffold; export honestly (`failed` or `blocked`/`cannot_determine`). |
| Garbled / visual-only | Mark `cannot_determine` or `human_review_required`; log in `uncertainty_and_conflicts`. |
| Non-PDF input | Keep `is_paginated: false`, `page: null`; cite `[bYYY]`/line locators, never `page: 1`. |
| Source conflict | Record both claims + anchors, `cannot_determine` if unresolved, log in `uncertainty_and_conflicts`. |
| `export --strict` exits `1` | Fill leaked keys in `/app/work/contract_answers.json` and re-run `export --strict`. |

### 3-Tier Degradation (`64 requests / 900s / 16384 tokens`)
1. **Tier 1 (`> 180s`)**: Full views + task answers, `verify --strict`, `--contract-answers`, `export --strict` (`case_status: "completed"`).
2. **Tier 2 (`60s–180s`)**: Paper Card, core Results/Methods/Limitations digests, condition boundaries, task answers; `verify --strict` + `export` (`--allow-partial` if incomplete).
3. **Tier 3 (`< 60s`)**: Run `PYTHONDONTWRITEBYTECODE=1 python3 -B "$SKILL_DIR/scripts/notes_workflow.py" export --notes /app/work/notes_draft.json --index /app/work/paper_index.json --manifest /app/work/bootstrap_manifest.json --output-dir /app/output --allow-partial` for honest `partial` export.
