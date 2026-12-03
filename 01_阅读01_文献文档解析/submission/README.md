# Literature Document Parsing Skill (`literature-document-parsing`)

A deterministic, layout-aware scientific document parsing skill engineered for the Harbor / DeepSeek Harness evaluation environment (`/skills/weekly-skill`). It targets the four core evaluation pillars of Challenge 01 (**提得全 / 排得对 / 拆得清 / 核得回**) across complex multi-column PDFs and polymorphic Harbor inputs (multi-PDF corpora, `material.json`, `corpus-manifest.json`, JATS/PubMed XML, DOCX, Markdown/TXT/LaTeX/HTML, and inline `case.json` passages).

## 1. Alignment with Four Core Pillars & Five Rubric Dimensions

| Core Pillar / Rubric Focus | Concrete Base-Agent Failure Mode Countered | Deterministic Mechanism in This Skill |
| --- | --- | --- |
| **提得全**（实际效果 · 完整性） | Raw `pdftotext` mixes running headers/footers into prose, drops footnotes/captions, or misses secondary PDFs / `material.json`. | `>= 40%` page-frequency running header/footer isolation (protecting genuine section titles), footnote separation, optional cross-engine char-count sanity check, multi-PDF corpus loop, and full polymorphic non-PDF ingestion. |
| **排得对**（实际效果 · 正确性） | Two-column / mixed-span pages interleave left and right columns into broken sentences across spans and page breaks. | X-projection gutter detection + alternating spanning/multi-column band decomposition + cross-page paragraph stitching, audited via `reading_order_column_monotonicity`. |
| **拆得清**（创新增益 · 方法改进） | Same-width ruled + booktabs tables collide and drop segments; cross-page continued tables split; subscripts/superscripts and Greek/Symbol fonts corrupt. | Pre-filtered booktabs rule-projection (excluding ruled boxes & splitting on captions/prose/3-rule gaps), cross-page table stitcher, captioned-table completeness check (`missing_table_segment`), Symbol/ligature/sub-sup preservation, and JATS `<sub>`/`<sup>`/`<table-wrap>` parser. |
| **核得回**（实际效果 · 可核验性） | Summaries omit provenance, fabricate raster cells, hallucinate units (`50 kPa` vs `50 MPa`), or invent `p.1` on non-PDF inputs. | Exact `[p{page}|{block_id}]` + `[x0,y0,x1,y1]` PDF anchors; strict `page_pdf_index: null` on non-PDF sources; 8+ check `verification` block (including verbatim quote & unit/magnitude-aware numeric grounding); machine-decided `parse_status`/`case_status` & `missing_information`. |
| **使用增益 & 可靠体验**（预算与契约） | Multi-turn ad-hoc scripts burn DeepSeek's 64-req / 900s / 16k-token budget, leak `output_contract` placeholders, or bloat `result.json`. | Immediate early safe-floor `partial`/`incomplete` `result.json`, 1-command `run_pipeline.py` + sparse `--patch-existing --contract-values`, semantic alias auto-mapping + requested-filename mirroring, compact `<= 58 KB` `result.json`, non-blocking export. |
| **生态贡献**（文档与可复用性） | Opaque monolithic prompts cannot be audited or reused outside one case. | 9 modular standalone Python CLIs, formal JSON Schemas, algorithm/edge-case manuals, explicitly tagged illustrative examples, and automated synthetic test suite. |

> Note: This repository never fabricates benchmark scores, whiteboards, or formal case outputs. All verification results are generated strictly by deterministic checks executed on actual inputs and synthetic test fixtures.

## 2. Package Architecture

```text
submission/                         (installed to /skills/weekly-skill)
├── SKILL.md                        # Lean Task-First DeepSeek playbook (Workflow / Validation / Failure modes / Budget)
├── README.md                       # Rubric-aligned documentation, boundaries & reuse guide
├── GITHUB_URL.txt                  # Public GitHub repository link
├── scripts/
│   ├── _common.py                  # Backends, normalization, garble detection, contract resolver & <=58KB compactor
│   ├── case_bootstrap.py           # Step 1: Polymorphic input discovery, backend probe, early partial/incomplete checkpoint
│   ├── pdf_triage.py               # Step 2: Encryption/corruption check, per-page triage & cross-engine sanity check
│   ├── layout_extractor.py         # Step 3: Multi-column band reading order, >=40% header/footer & footnote split
│   ├── table_extractor.py          # Step 4: Ruled + booktabs tables, multi-table split, cross-page stitching, missing-table check
│   ├── ocr_fallback.py             # Step 5: 300-DPI render, Otsu/2-col preprocess, Tesseract TSV OCR
│   ├── polymorphic_ingest.py       # Polymorphic parser for JATS XML, material.json, DOCX, MD/TXT/TeX/HTML, inline text
│   ├── structure_builder.py        # Step 6: Metadata, section tree, document_structure, equations, captions, refs, JSON+MD
│   ├── verify_and_pack.py          # Step 7: Machine-decided parse_status/case_status, verification checks, grounding, compact pack
│   └── run_pipeline.py             # Single-command end-to-end orchestrator (single/multi-PDF + non-PDF)
├── schemas/                        # parsed_document.schema.json & result_contract.schema.json
├── references/                     # methodology.md, edge_cases.md, runtime_dependencies.md
└── examples/                       # Synthetic illustrative examples (explicitly marked is_illustrative_example: true)
```

## 3. Quick Start / Invocation

### End-to-End Deterministic Parse & Pack

```bash
python3 -B /skills/weekly-skill/scripts/run_pipeline.py \
  --case /input/case.json \
  --task /input/task.md \
  --work-dir /app/work \
  --output-dir /app/output
```

### Sparse Contract Patch (For Custom Q&A / Task-Specific Top-Level Fields)

```bash
python3 -B /skills/weekly-skill/scripts/verify_and_pack.py \
  --case /input/case.json \
  --output-dir /app/output \
  --patch-existing \
  --contract-values /app/work/contract_patch.json
```

### Final Contract Validation

```bash
python3 -B /skills/weekly-skill/scripts/verify_and_pack.py \
  --case /input/case.json \
  --output-dir /app/output \
  --validate-only
```

## 4. Input / Output Contract & Deliverables

- **Inputs**: `/input/case.json`, `/input/task.md`, and any supplied PDFs (single or multiple) or non-PDF scientific materials (`material.json`, `corpus-manifest.json`, JATS `.xml`/`.nxml`, `.docx`, `.md`, `.txt`, `.tex`, `.html`, or inline `case.json` text).
- **Outputs (`/app/output/`)**:
  - `result.json`: Compact (`<= 58 KB`), strictly preserves `case_id` and exact `output_contract`, decouples `parse_status` (`ok|partial|failed`) from machine-decided `case_status` (`complete|incomplete|blocked|failed`) while synchronizing `status`, and includes `document_structure`, `verification` (`required_fields`, `contract_coverage`, `placeholder_leak_free`, `page_range_validity`, `verbatim_quote_grounding`, `numeric_grounding`, `table_structure_consistency`, `missing_info_declared`, `cross_engine_sanity`), `missing_information`, `sources`, `documents`, `uncertainty`, `change_records`, `audit_summary`, and `artifacts`.
  - `parsed_document.json` & `parsed_document.md`: Complete structured representation with exact PDF `[p{page}|{block_id}]` + `bbox` anchors or honest non-PDF `location_type` + `paragraph_id` (`page_pdf_index: null`).
  - `tables.json`: Page-level, cross-page stitched tables (JSON matrix, HTML, GFM Markdown), and `missing_table_segments` diagnostics.
  - `audit_report.json`, `audit_report.md`, `triage_report.json`: Quantitative self-audit, cross-engine sanity check, and per-page triage diagnostics.
  - `previews/*.png`: 300-DPI renders/crops for scanned pages, raster tables, and display equations.
  - Any additional deliverable filenames explicitly requested in `case.json` or `task.md` are mirrored automatically under `/app/output/`.

## 5. Multi-Backend Portability & Honest Boundaries

- **Backends** (Linux Harbor & Windows, `sys.dont_write_bytecode = True`):
  - PDF layout: `pymupdf` -> `pdfplumber` -> Poppler (`pdftohtml`/`pdftotext`) -> `pypdf` (with optional secondary-backend char-count sanity check when `>= 2` text backends are installed).
  - Tables: `pymupdf` (`find_tables()` + pre-filtered booktabs rule-projection) -> `pdfplumber`.
  - OCR & Render: `pymupdf`/`pdftoppm` + `PIL`/`numpy` + `tesseract`/`pytesseract` (degrades honestly to `image_only` PNG previews when OCR is unavailable).
  - Non-PDF: stdlib `xml.etree.ElementTree`, `zipfile`, `json` (+ optional `python-docx`).
- **Known Capability Boundaries**:
  - Complex 2D mathematical expressions (nested matrices, rasterized formula bitmaps) cannot always be reconstructed losslessly from PDF character streams; equations are preserved with Unicode/sub-sup notation plus PNG crops and flagged as `garbled_glyph` when unmapped CID/PUA glyphs appear.
  - Completely borderless tables without vector lines or clear alignment grids are not fabricated; unmatched `Table N`/`表N` captions near raster images are marked `image_only` with 300-DPI crops, and unmatched captions without raster images are flagged as `missing_table_segment` (preventing false `complete` status).
  - Low-DPI scans or missing Tesseract language packs reduce OCR accuracy; word confidence `< 75%` is explicitly surfaced as `ocr_low_confidence`.
