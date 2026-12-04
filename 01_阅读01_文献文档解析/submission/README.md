# Literature Document Parsing Skill (`literature-document-parsing`)

A deterministic, layout-aware scientific document parsing skill designed for the Harbor / DeepSeek Harness evaluation environment (`/skills/weekly-skill`). It directly addresses the four core scientific document parsing criteria: **提得全** (complete extraction without header/footer pollution), **排得对** (accurate multi-column & cross-page reading order), **拆得清** (clean sections, complex tables, and formula notation), and **核得回** (exact page + block + bounding-box provenance with zero hallucination and decoupled Topic #108 verification).

## 1. Architecture

```
submission/                         (installed to /skills/weekly-skill)
├── SKILL.md                        # Topic #108 DeepSeek Harness playbook (YAML frontmatter + Workflow/Validation/Failure Modes)
├── README.md                       # Documentation, architecture, usage, limits & self-audit
├── GITHUB_URL.txt                  # Public GitHub repository link (reading-01-v5 branch)
├── scripts/
│   ├── _common.py                  # Backend discovery, PUA/ligature normalization, non-PDF extraction, two-tier contract & leak utilities
│   ├── case_bootstrap.py           # Step 1: Discover /input, probe backends, early non-completed result.json checkpoint
│   ├── pdf_triage.py               # Step 2: Encryption/corruption check & per-page classification (pymupdf/pdfplumber/poppler/pypdf)
│   ├── layout_extractor.py         # Step 3: Multi-column band reading order, spanning tail-line, header/footer & footnote separation
│   ├── table_extractor.py          # Step 4: Ruled + booktabs tables (script fidelity, prose split), cross-page lossless stitching, raster crops
│   ├── structure_builder.py        # Step 5: Metadata, section tree, equations, captions, refs, OCR block promotion, JSON+MD
│   ├── ocr_fallback.py             # Step 6: 300-DPI render, Otsu/2-col preprocess, Tesseract TSV OCR
│   ├── verify_and_pack.py          # Step 7: 7-item verification ledger, two-tier leak gate, --strict/--allow-partial, Harbor packing
│   └── run_pipeline.py             # Unified single-command orchestrator (Steps 1–7 + lightweight non-PDF fallback)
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
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/run_pipeline.py \
  --case /input/case.json \
  --task /input/task.md \
  --work-dir /app/work \
  --output-dir /app/output
```

### Strict Packing with Custom Contract Answers & Validation

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/verify_and_pack.py \
  --case /input/case.json \
  --work-dir /app/work \
  --output-dir /app/output \
  --contract-values /app/work/contract_values.json \
  --strict

PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/verify_and_pack.py \
  --case /input/case.json \
  --output-dir /app/output \
  --validate-only
```

Use `--allow-partial` (alone or alongside `--strict`) when intentionally delivering an honest `partial`/`blocked` output under runtime constraints or missing OCR engines.

## 3. Input / Output Contract

- **Inputs**: `/input/case.json`, `/input/task.md`, and case PDF (or lightweight non-PDF `.md`/`.txt`/JATS `.xml`/`.json` inputs with strict `page: null`).
- **Work Directory**: `/app/work` (`triage/`, `layout/`, `tables/`, `structure/`, `ocr/`, `crops/`, `audit/`).
- **Output Directory**: `/app/output` containing:
  - `result.json`: Strictly preserves `case_id`, verbatim `output_contract`, and literal constant contract tokens across dict, list, and JSON Schema contracts, plus three-state decoupling (`parse_status`, `case_status`, synced `status`, `missing_information`), top-level 7-item `verification` ledger, compact `document_structure`, backward-compatible `parsed_result`, `sources`, `uncertainty`, `change_records`, `audit_summary`, and `artifacts`.
  - `parsed_document.json` & `parsed_document.md`: Complete structured representation with `[p{page}|{block_id}]` anchors and exact `[x0, y0, x1, y1]` bounding boxes (`[np|{block_id}]` and `page: null` for unpaginated non-PDFs).
  - `tables.json`: Page-level and cross-page stitched tables in JSON matrix, HTML (`rowspan`/`colspan`), and GFM Markdown with `10^{5}`/`H_{2}O` script fidelity.
  - `audit_report.json` & `triage_report.json`: Quantitative self-audit, verification ledger, and per-page diagnostics.
  - `previews/*.png`: High-DPI renders/crops for scanned pages, raster tables, and display equations when applicable.

## 4. Multi-Backend Portability

All scripts run cleanly on both Linux (Harbor container) and Windows without hardcoded paths or `.pyc` bytecode generation (`sys.dont_write_bytecode = True` + `PYTHONDONTWRITEBYTECODE=1 python3 -B`):
- **PDF Triage & Layout**: `pymupdf` (`fitz` fallback) -> `pdfplumber` -> Poppler (`pdftohtml -xml` / `pdftotext -bbox-layout` / `pdfinfo`) -> `pypdf`.
- **Tables**: `pymupdf` (`find_tables()` with span-clipped script formatting, stroke-column pruning & prose-aware booktabs detector) -> automatic exception fallback to `pdfplumber`.
- **Render & OCR**: `pymupdf` / `pdftoppm` + `PIL`/`numpy` preprocessing + `tesseract` CLI (TSV confidence) / `pytesseract`, promoting high-confidence (`>= 75%`) OCR pages into structured blocks/sections and degrading honestly to `image_only` PNG previews when OCR is unavailable.

## 5. Known Scope & Limitations

- Complex 2D mathematical layouts (nested matrices, multi-line integral limits, rasterized formula bitmaps) cannot always be reconstructed losslessly from PDF character streams alone; display equations are preserved with exact Unicode/super-subscript notation plus 250-DPI PNG crops and flagged as `garbled_glyph` whenever unmapped PUA/CID glyphs are detected.
- Borderless tables that lack both vertical and horizontal ruling lines may not be detected by rule-based heuristics; unmatched `Table N` captions adjacent to raster images are explicitly flagged as `image_only` rather than fabricating cells.
- Extremely degraded low-DPI scans or missing Tesseract language packs reduce OCR accuracy; word-level TSV confidence scores below 75% are surfaced explicitly under `uncertainty` and `missing_information` as `ocr_low_confidence`.

## 6. Self-Verification & Reuse

Every pipeline run writes a 7-item top-level `verification` ledger (`output_contract_integrity`, `required_fields_populated`, `anchor_validity`, `glyph_integrity`, `reading_order_integrity`, `table_extraction_integrity`, `ocr_fallback_honesty`). Two-tier placeholder leak detection blocks unfilled/template leaks (`TBD`, `["real", "TBD"]`, unchanged template prompts) with zero false positives on real academic prose. Each script in `scripts/` can be reused standalone as a CLI tool.
