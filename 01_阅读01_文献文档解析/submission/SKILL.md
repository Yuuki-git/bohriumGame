---
name: literature-document-parsing
description: >-
  Deterministic, layout-aware scientific document parsing for single- and
  multi-PDF corpora plus polymorphic Harbor inputs (JATS XML, material.json,
  corpus-manifest.json, DOCX, Markdown/TXT/LaTeX/HTML, inline case text).
  Reconstructs multi-column reading order, strips >=40% running headers/footers,
  extracts ruled/booktabs/cross-page tables, handles scanned/garbled pages via
  OCR/PNG crops, verifies quotes/units, and auto-maps Harbor output_contract
  without placeholder leaks or fake non-PDF pages. Not for full-manuscript
  translation, prose polishing, peer review, or LaTeX compilation.
---

# Literature Document Parsing Skill

Runtime root: `/skills/weekly-skill` | Inputs: `/input/case.json`, `/input/task.md`, source files | Work: `/app/work` | Output: `/app/output`

## Workflow

### Step 1 — Inspect `/input/task.md` and `/input/case.json`

- Extract exact `case_id`, every declared `output_contract` key (flat dict, list, `required_fields`, or JSON Schema `properties`), and all explicitly requested deliverable filenames (`.md`/`.json`/`.csv`/`.html`/`.txt`).
- Identify all source materials (single/multi-PDF, `corpus-manifest.json`, `material.json`, JATS `.xml`/`.nxml`, `.docx`, `.md`/`.txt`/`.tex`/`.html`, or inline text).
- Anchor rule: PDFs use `[p{page_pdf_index}|{block_id}]` + `bbox`; non-PDF sources ALWAYS use `page_pdf_index: null` + `location_type` (`jats_paragraph_id`, `material_paragraph_id`, `docx_paragraph_index`, `line_span`, `inline_case_field`) — never invent `p.1`.

### Step 2 — Run End-to-End Deterministic Extraction

`run_pipeline.py` IMMEDIATELY writes an early safe-floor `partial`/`incomplete` `/app/output/result.json` via `case_bootstrap.py` before running triage, cross-engine sanity check, multi-column layout, ruled/booktabs/cross-page tables, 300-DPI OCR/PNG fallback, polymorphic ingest, `document_structure`, and verification:

```bash
python3 -B /skills/weekly-skill/scripts/run_pipeline.py \
  --case /input/case.json \
  --task /input/task.md \
  --work-dir /app/work \
  --output-dir /app/output
```

- Optional flags: `--pdf /input/file.pdf`, `--pages 1-12` (for `>40`-page PDFs), `--no-ocr`, `--ocr-lang eng+chi_sim`, `--force-backend auto|pymupdf|pdfplumber|poppler|pypdf`, `--contract-values /app/work/contract_patch.json`.

### Step 3 — Inspect Audit & Apply Sparse Contract Patch (If Needed)

- Inspect `/app/output/audit_report.md` and `result.json` (`parse_status`, `case_status`, `verification`, `missing_information`, `document_structure`, `audit_summary.pending_contract_fields`).
- For bespoke reading questions or unresolved required contract fields, consult `/app/output/parsed_document.md`, `/app/output/tables.json`, and `/app/output/previews/*.png`.
- Write **only those sparse custom fields** (with exact evidence anchors and verbatim `{quote, page}` entries) into `/app/work/contract_patch.json` — never hand-rewrite full `result.json` — then patch and re-verify:

```bash
python3 -B /skills/weekly-skill/scripts/verify_and_pack.py \
  --case /input/case.json \
  --output-dir /app/output \
  --patch-existing \
  --contract-values /app/work/contract_patch.json
```

- If you create any editable Office/slide/diagram deliverable (`.docx`/`.xlsx`/`.pptx`/`.svg`), render a real PDF/PNG preview into `/app/output/previews/` and register it in `artifacts`.

### Step 4 — Final Contract & Invariant Check

```bash
python3 -B /skills/weekly-skill/scripts/verify_and_pack.py \
  --case /input/case.json \
  --output-dir /app/output \
  --validate-only
```

## Validation

Every final `/app/output/result.json` records machine-executed pass/warn/fail checks under `verification`; `case_status` is machine-decided (`complete` ONLY when parsing succeeds cleanly with zero `ERROR` findings, zero placeholder leaks, zero unresolved required fields, and zero failed grounding checks):

1. **`required_fields`**: `case_id`, unmodified `output_contract`, `parse_status` (`ok|partial|failed`), `case_status` (`complete|incomplete|blocked|failed`), synchronized `status` (`completed|partial|blocked|failed`), `sources`, `uncertainty`, `missing_information`, `change_records`, and `artifacts` are present.
2. **`contract_coverage`**: All declared/required `output_contract` fields are populated; any unresolved required field keeps `case_status: "incomplete"` and logs an entry in `missing_information`.
3. **`placeholder_leak_free`**: Zero leaked schema placeholders (`"string"`, `"array"`, `"章节结构"`, `"pass|partial|fail"`, `"source_id + quote"`, `["string"]`, `null`) on top-level contract keys.
4. **`page_range_validity`**: Every PDF anchor satisfies `1 <= page_pdf_index <= page_count` + valid `bbox`; every non-PDF anchor keeps `page_pdf_index: null` (`0` fake pages).
5. **`verbatim_quote_grounding`**: Every `{quote, page}` evidence object matches normalized extracted text on the cited page (or document when `page: null`).
6. **`numeric_grounding`**: Numbers and case-sensitive scientific units in custom/patched answers match cited quotes or source text with unit/magnitude fidelity (`50 MPa` != `50 kPa`).
7. **`table_structure_consistency`**: Uniform matrices, coherent cross-page stitches, and zero unflagged missing captioned tables (`Table N`/`表N`).
8. **`missing_info_declared`** (+ `cross_engine_sanity`): Every missing/unreadable/image-only/garbled/missing-table/unresolved item is logged in `missing_information` (`not_present|not_reported|parse_failed|image_only`) and `uncertainty`; secondary backend char ratio `<0.90` logs a `cross_engine_discrepancy` warning (or `single_backend_only` cleanly).

## Failure modes

| Symptom | Cause | Deterministic Action |
| --- | --- | --- |
| Encrypted / corrupted PDF (`triage.readable == false`) | Password lock or corrupt stream | Try empty password once; log SHA-256 + error in `uncertainty` & `missing_information`; emit `parse_status: "failed"`, `case_status: "blocked"`. |
| Scanned / image-only pages (`char_count < 30`) | Raster PDF lacking text layer | Render 300-DPI PNG + Otsu/2-col split + Tesseract TSV; if OCR unavailable/low-conf, keep PNG preview + `image_only`/`ocr_low_confidence` (`incomplete`). |
| Garbled CID / PUA glyphs (`garble_ratio >= 0.04`) | Missing/broken ToUnicode CMap | Flag `garbled_glyph` with block/bbox + crop; never guess missing text (`parse_status: "partial"`, `case_status: "incomplete"`). |
| Raster / image-only table | Embedded bitmap under `Table N` | Emit `extraction_mode: "image_only"`, `matrix: []`, 300-DPI PNG crop; never fabricate cells. |
| Same-width multi-table drop or missing table | Adjacent ruled+booktabs rules or unextractable table | Pre-filter ruled boxes before booktabs grouping, split on captions/prose/3-rule gaps, and flag unmatched `Table N`/`表N` captions as `missing_table_segment`. |
| Non-PDF input (`JATS`, `material.json`, `DOCX`, `MD`) | No physical PDF pagination | Keep `page_pdf_index: null` + `location_type`; never invent `p.1`. |
| Missing / unanswerable required fields | Facts absent from source files | Log in `missing_information` (`not_present`/`not_reported`); keep `case_status: "incomplete"` (or `"blocked"` if input unreadable). |

## Budget & Degradation Guardrails

- **Hard evaluation budget**: `900s` wall time, `64` model requests, `16,384` tokens/response; aim for `3–6` turns using 1-command `run_pipeline.py` + optional sparse `--patch-existing`.
- **Prioritized degradation under time/size pressure**:
  1. Preserve the immediate safe-floor `partial`/`incomplete` `/app/output/result.json` written at bootstrap.
  2. Complete fast vector text/layout/table extraction across all inputs first (`~30–80 ms/page`).
  3. On `>40`-page PDFs or heavy scans, scope OCR with `--pages <range>` or `--no-ocr` (keeping 300-DPI PNG previews) and log page limits in `missing_information`.
  4. Enforce `/app/output/result.json <= 58 KB` via automatic compaction (preserving `case_id`, `output_contract`, `parse_status`, `case_status`, `verification`, `document_structure`); keep full text/tables in `parsed_document.md`, `parsed_document.json`, and `tables.json`.
- **Modular scripts & references**: `scripts/` (`case_bootstrap.py`, `pdf_triage.py`, `layout_extractor.py`, `table_extractor.py`, `ocr_fallback.py`, `polymorphic_ingest.py`, `structure_builder.py`, `verify_and_pack.py`, `run_pipeline.py`), `references/methodology.md`, `references/edge_cases.md`, `references/runtime_dependencies.md`, `schemas/`.
