---
name: literature-document-parsing
description: >-
  Deterministic, layout-aware scientific PDF parsing workflow for multi-column
  reading order reconstruction, running header/footer & footnote separation,
  complex and cross-page table extraction (ruled + booktabs + merged cells),
  hierarchical section/equation/caption/reference assembly, superscript/subscript
  and Greek/math symbol preservation, targeted OCR/crop fallback for scanned or
  garbled pages, and provenance-anchored Harbor result.json packaging. Use
  whenever a task requires parsing, extracting, structuring, translating,
  auditing, or answering evidence-grounded questions from scientific PDFs.
---

# Literature Document Parsing Skill

Runtime install root: `/skills/weekly-skill`  
Runtime input root: `/input/case.json`, `/input/task.md`, and case PDF files  
Working directory: `/app/work`  
Final deliverables directory: `/app/output` (must include `/app/output/result.json`)

## 1. Core Principles (Non-Negotiable)

1. **Read actual files first**: Inspect `/input/case.json`, `/input/task.md`, and the actual PDF files. Never infer scientific facts or document structure from filenames or topic labels.
2. **Preserve the Harbor `output_contract` and `case_id`**: Every `/app/output/result.json` MUST preserve `case_id` and EVERY original field inside `output_contract` verbatim, alongside honest `status`, `sources`, `uncertainty`, `change_records`, `audit_summary`, and `artifacts`.
3. **Save honest partial deliverables early**: Bootstrap immediately writes a valid `status: "partial"` checkpoint to `/app/output/result.json`, then upgrades it after full extraction and verification. Never risk an empty `/app/output/result.json` if a huge PDF approaches timeout.
4. **Zero hallucination / strict provenance**: Every extracted block, section, table, equation, caption, footnote, and reference carries deterministic anchors (`page_pdf_index`, `block_id` like `p3_b12`, and `bbox: [x0, y0, x1, y1]`). Explicitly classify every element using:
   - `reported` — directly extracted from the PDF text/vector layer or high-confidence OCR (>= 75%)
   - `ocr_low_confidence` — extracted via OCR with mean confidence < 75% (PNG render attached)
   - `garbled_glyph` — contains unmapped PUA/CID/`\ufffd` glyphs (flagged, never guessed)
   - `image_only` — scanned page or raster table/equation without usable OCR text (300-DPI PNG crop rendered)
   - `encrypted_or_blocked` — password-locked, corrupted, or unreadable file
   - `not_present` — genuine absence of an element in the source document
5. **Never fabricate missing software state, benchmark scores, or unseen cells**.

## 2. Budget Management (DeepSeek Harness: 64 reqs / 900s / 16384 tokens)

- **Turn 1**: Read `/input/case.json` and `/input/task.md` AND run the full deterministic pipeline (`run_pipeline.py`) in a single command. This accomplishes bootstrap, triage, multi-column layout extraction, table reconstruction, OCR fallback, structural assembly, and self-audit in **1–2 tool calls** (< 15 seconds for typical papers).
- **Turns 2–4**: Read `/app/output/audit_report.json` and `/app/output/parsed_document.md` (or targeted sections/tables from `/app/output/parsed_document.json` & `/app/output/tables.json`).
- **Turns 5+**: If `/input/task.md` requires custom task-specific fields, question answering, translation, schema mapping, or extra editable artifacts (e.g., `.csv`, `.xlsx`, `.md`, `.html`), build them directly from the verified structured parse, attach exact `[p{page}|{block_id}]` anchors, update `/app/output/result.json`, and run `verify_and_pack.py --validate-only`.
- **Large PDFs (> 40 pages)**: First inspect `triage_report.json` and run `--pages` on priority ranges (e.g., front matter, target sections, tables) if full-document OCR would exceed time limits, explicitly documenting any unparsed page ranges in `uncertainty`.

## 3. Standard Execution Workflow

### Step A — Single-Command End-to-End Pipeline (Default)

Run from any directory (all scripts resolve their own paths via `Path(__file__).resolve().parent.parent` and disable `.pyc` generation):

```bash
python3 /skills/weekly-skill/scripts/run_pipeline.py \
  --case /input/case.json \
  --task /input/task.md \
  --work-dir /app/work \
  --output-dir /app/output
```

Optional flags:
- `--pdf /input/paper.pdf` — override automatic PDF discovery when multiple PDFs exist (run once per PDF into separate subdirectories under `/app/work/<stem>` if a case supplies multiple PDFs).
- `--pages 1-12` — restrict parsing to a 1-based page specification for huge PDFs.
- `--no-ocr` — render high-DPI PNGs for scanned/garbled pages without invoking Tesseract.
- `--ocr-lang eng+chi_sim` — force specific Tesseract language pack (default `auto` detects installed packs).
- `--force-backend auto|pymupdf|pdfplumber|poppler|pypdf` — override automatic backend fallback order.

### Step B — Modular Stage-by-Stage Execution (When Debugging or Tuning)

Each stage is an independent CLI tool under `/skills/weekly-skill/scripts/`:

1. **Bootstrap & early checkpoint**:
   `python3 /skills/weekly-skill/scripts/case_bootstrap.py --case /input/case.json --task /input/task.md --work-dir /app/work --output-dir /app/output`
2. **PDF Triage**:
   `python3 /skills/weekly-skill/scripts/pdf_triage.py --pdf <pdf> --out /app/work/triage/triage_report.json`
3. **Layout-Aware Multi-Column Extraction**:
   `python3 /skills/weekly-skill/scripts/layout_extractor.py --pdf <pdf> --out /app/work/layout/layout_blocks.json`
4. **Complex & Cross-Page Table Extraction**:
   `python3 /skills/weekly-skill/scripts/table_extractor.py --pdf <pdf> --layout /app/work/layout/layout_blocks.json --out /app/work/tables/tables.json --crops-dir /app/work/crops`
5. **Targeted OCR & High-DPI Render Fallback**:
   `python3 /skills/weekly-skill/scripts/ocr_fallback.py --pdf <pdf> --triage /app/work/triage/triage_report.json --out /app/work/ocr/ocr_results.json --crops-dir /app/work/crops`
6. **Document Structure Assembly (JSON + Markdown)**:
   `python3 /skills/weekly-skill/scripts/structure_builder.py --triage /app/work/triage/triage_report.json --layout /app/work/layout/layout_blocks.json --tables /app/work/tables/tables.json --ocr /app/work/ocr/ocr_results.json --out-json /app/work/structure/parsed_document.json --out-md /app/work/structure/parsed_document.md --crops-dir /app/work/crops`
7. **Self-Audit & Harbor Output Packing**:
   `python3 /skills/weekly-skill/scripts/verify_and_pack.py --case /input/case.json --work-dir /app/work --output-dir /app/output`

### Step C — Task-Specific Refinement & Contract Verification

After running Step A:
1. Inspect `/app/output/audit_report.json`:
   - Check `overall_status`, `checks`, `metrics`, and `uncertainties`.
   - If `image_only` tables/pages or `garbled_glyph` equations exist, inspect the rendered PNG paths listed under `/app/output/previews/` or `uncertainty[].artifact_path`.
2. Re-read `/input/task.md` and `/input/case.json` (`output_contract`):
   - Map all task-requested answers, fields, structured tables, section trees, or translations into `/app/output/result.json` (and any additional output files requested by `task.md`).
   - Cite exact anchors (`page_pdf_index`, `printed_page_label`, `block_id`, `table_id`, `equation_id`, `bbox`) for every claim and extracted item.
   - If you generate any editable Office/slide/diagram deliverable (`.docx`, `.xlsx`, `.pptx`, `.svg`), also render a real PDF/PNG preview into `/app/output/previews/` and register it in `artifacts`.
   - Append a concise entry to `change_records` explaining your post-pipeline task mapping or manual corrections.
3. Run final contract validation before finishing:

```bash
python3 /skills/weekly-skill/scripts/verify_and_pack.py \
  --case /input/case.json \
  --output-dir /app/output \
  --validate-only
```

## 4. Exception Handling Matrix

| Failure / Edge Case | Detection Signal | Required Handling | Result Status |
| --- | --- | --- | --- |
| Encrypted / password-locked PDF | `triage.needs_password == true` | Attempt empty password once; never brute-force; record `encrypted_or_blocked` in `uncertainty` | `blocked` |
| Corrupted / non-PDF / missing file | `triage.readable == false` | Record exact parser error and SHA-256/path in `sources` and `uncertainty` | `blocked` |
| Scanned / image-only PDF | `char_count < 30` & `image_coverage >= 0.30` | Render 300-DPI PNG, preprocess (Otsu + 2-col split), run Tesseract TSV if available; if unavailable or empty, save PNG preview and mark `image_only` | `completed` (if OCR conf >= 75%) else `partial` |
| Garbled CID / PUA / mojibake font | `garble_ratio >= 0.04` or `(cid:N)` >= 3 | Flag `garbled_glyph` with exact block/page/bbox, render PNG crop, trigger OCR fallback if available; never invent readable text | `partial` |
| Image-only / raster table | `Table N` caption paired with large raster image & no vector grid | Set `extraction_mode: "image_only"`, `requires_visual_or_ocr_verification: true`, save 300-DPI crop; never fabricate cells | `partial` |
| Multi-column interleaved floats | Full-width title/abstract/wide table spanning gutter | Decompose into alternating spanning bands & multi-column bands via X-projection; verify `interleave_violations == 0` | `completed` |
| Printed vs PDF page mismatch | `/PageLabels` or footer numeral differs from 1-based PDF index | Record BOTH `page_pdf_index` (1-based) and `printed_page_label` on every anchor | `completed` |
| Huge PDF (> 40 pages) | `triage.summary.large_document_mode == true` | Parse vector text across all pages first; restrict heavy 300-DPI OCR to flagged/task-relevant pages via `--pages` to protect 900s budget | `completed` or `partial` |

## 5. Additional Reference Documentation

- Algorithms & thresholds: `/skills/weekly-skill/references/methodology.md`
- Detailed edge-case recipes: `/skills/weekly-skill/references/edge_cases.md`
- Backend fallback hierarchy & `environment/resources.yaml`: `/skills/weekly-skill/references/runtime_dependencies.md`
- Formal output schemas: `/skills/weekly-skill/schemas/parsed_document.schema.json` and `/skills/weekly-skill/schemas/result_contract.schema.json`
- Illustrative walkthrough: `/skills/weekly-skill/examples/README_example.md`
