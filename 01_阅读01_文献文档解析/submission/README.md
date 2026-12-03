# Literature Document Parsing Skill (`literature-document-parsing`)

A deterministic, layout-aware scientific PDF parsing skill designed for the Harbor / DeepSeek Harness evaluation environment (`/skills/weekly-skill`). It directly addresses the four core scientific document parsing criteria: **提得全** (complete extraction without header/footer pollution), **排得对** (accurate multi-column & cross-page reading order), **拆得清** (clean sections, complex tables, and formula notation), and **核得回** (exact page + block + bounding-box provenance with zero hallucination).

## 1. Architecture

```
submission/                         (installed to /skills/weekly-skill)
├── SKILL.md                        # DeepSeek Harness operational playbook (YAML frontmatter)
├── README.md                       # Documentation, architecture, usage, limits & self-audit
├── GITHUB_URL.txt                  # Public GitHub repository link template
├── scripts/
│   ├── _common.py                  # Shared backend discovery, normalization, garble & contract utils
│   ├── case_bootstrap.py           # Step 1: Discover /input, probe backends, early partial result.json
│   ├── pdf_triage.py               # Step 2: Encryption/corruption check & per-page classification
│   ├── layout_extractor.py         # Step 3: Multi-column band reading order, header/footer/footnote split
│   ├── table_extractor.py          # Step 4: Ruled + booktabs tables, merges, cross-page stitching, raster crops
│   ├── structure_builder.py        # Step 5: Metadata, section tree, equations, captions, refs, JSON+MD
│   ├── ocr_fallback.py             # Step 6: 300-DPI render, Otsu/2-col preprocess, Tesseract TSV OCR
│   ├── verify_and_pack.py          # Step 7: Self-audit & Harbor result.json contract preservation
│   └── run_pipeline.py             # Unified single-command orchestrator (Steps 1–7)
├── schemas/
│   ├── parsed_document.schema.json # JSON Schema for parsed_document.json
│   └── result_contract.schema.json # JSON Schema for Harbor /app/output/result.json
├── references/
│   ├── methodology.md              # Algorithms for gutter detection, booktabs tables, scripts & OCR
│   ├── edge_cases.md               # Handling encrypted, scanned, garbled, raster-table & huge PDFs
│   └── runtime_dependencies.md     # Multi-backend fallback hierarchy & resources.yaml notes
└── examples/
    ├── README_example.md           # Step-by-step usage walkthrough
    ├── example_case.json           # Illustrative Harbor case.json
    ├── example_task.md             # Illustrative task.md
    ├── example_result.json         # Illustrative result.json (marked illustrative only)
    └── example_parsed.md           # Illustrative parsed_document.md (marked illustrative only)
```

## 2. Quick Start / Invocation

### Standard Harbor Runtime

```bash
python3 /skills/weekly-skill/scripts/run_pipeline.py \
  --case /input/case.json \
  --task /input/task.md \
  --work-dir /app/work \
  --output-dir /app/output
```

### Contract Verification After Custom Task Enrichment

```bash
python3 /skills/weekly-skill/scripts/verify_and_pack.py \
  --case /input/case.json \
  --output-dir /app/output \
  --validate-only
```

## 3. Input / Output Contract

- **Inputs**: `/input/case.json`, `/input/task.md`, and the actual PDF files supplied by the case.
- **Work Directory**: `/app/work` (`triage/`, `layout/`, `tables/`, `structure/`, `ocr/`, `crops/`, `audit/`).
- **Output Directory**: `/app/output` containing:
  - `result.json`: Strictly preserves `case_id` and EVERY original field of `output_contract`, plus honest `status` (`completed` | `partial` | `blocked` | `failed`), `status_reason`, `summary`, `parsed_result`, `sources`, `uncertainty`, `change_records`, `audit_summary`, and `artifacts`.
  - `parsed_document.json` & `parsed_document.md`: Complete structured representation with `[p{page}|{block_id}]` anchors and exact `[x0, y0, x1, y1]` bounding boxes.
  - `tables.json`: Page-level and cross-page stitched tables in JSON matrix, HTML (`rowspan`/`colspan`), and GFM Markdown.
  - `audit_report.json` & `triage_report.json`: Quantitative self-audit and per-page diagnostics.
  - `previews/*.png`: High-DPI renders/crops for scanned pages, raster tables, and display equations when applicable.

## 4. Multi-Backend Portability

All scripts run cleanly on both Linux (Harbor container) and Windows without hardcoded paths or `.pyc` bytecode generation (`sys.dont_write_bytecode = True`):
- **PDF Layout**: `pymupdf` -> `pdfplumber` -> Poppler (`pdftohtml -xml` / `pdftotext -bbox-layout`) -> `pypdf`.
- **Tables**: `pymupdf` (`find_tables()` with stroke-column pruning + custom booktabs rule-projection detector) -> `pdfplumber`.
- **Render & OCR**: `pymupdf` / `pdftoppm` + `PIL`/`numpy` preprocessing + `tesseract` CLI (TSV confidence) / `pytesseract`, degrading honestly to `image_only` PNG previews when OCR is unavailable.

## 5. Known Scope & Limitations

- Complex 2D mathematical layouts (nested matrices, multi-line integral limits, rasterized formula bitmaps) cannot always be reconstructed losslessly from PDF character streams alone; display equations are preserved with exact Unicode/super-subscript notation plus 250-DPI PNG crops and flagged as `garbled_glyph` whenever unmapped PUA/CID glyphs are detected.
- Borderless tables that lack both vertical and horizontal ruling lines may not be detected by rule-based heuristics; unmatched `Table N` captions adjacent to raster images are explicitly flagged as `image_only` rather than fabricating cells.
- Extremely degraded low-DPI scans or missing Tesseract language packs reduce OCR accuracy; word-level TSV confidence scores below 75% are surfaced explicitly under `uncertainty` as `ocr_low_confidence`.

## 6. Self-Verification & Reuse

Every pipeline run automatically executes 7 deterministic audit checks (`anchor_validity`, `reading_order_column_monotonicity`, `running_header_footer_separation`, `glyph_encoding_fidelity`, `ocr_and_scanned_page_handling`, `table_integrity`, `structural_coverage`). Each script in `scripts/` can also be reused standalone as a CLI tool in downstream scientific reading, RAG indexing, translation, or evidence-verification workflows.
