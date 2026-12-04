---
name: literature-document-parsing
description: >-
  Deterministic, layout-aware scientific document parsing workflow for multi-column
  reading order reconstruction, running header/footer and footnote separation,
  ruled and booktabs table extraction with merged-cell and script fidelity,
  hierarchical section/equation/caption/reference assembly, 300-DPI OCR/crop
  fallback, unpaginated non-PDF extraction (page=null), and contract-strict
  Harbor result.json packaging with three-state decoupling (parse_status,
  case_status, missing_information), document_structure, and a 7-item verification
  ledger. Use for parsing, structuring, verifying, or answering provenance-grounded
  questions from scientific PDFs or literature documents. Do NOT use for literature
  search or downloading, standalone BibTeX/reference management, manuscript
  polishing or translation, figure plotting, Nanopublication/KG authoring, or
  general code debugging.
---

# Literature Document Parsing Skill

Runtime root: `/skills/weekly-skill` | Inputs: `/input/case.json`, `/input/task.md`, case documents | Work: `/app/work` | Output: `/app/output/result.json` and structured artifacts.

> **Hygiene**: Always run Python with `PYTHONDONTWRITEBYTECODE=1 python3 -B` (zero `__pycache__`/`.pyc`). Never write logs or binaries inside `/skills/weekly-skill`.

## Budget & Core Rules (64 requests / 900s / 16384 tokens)

Complete typical cases in **3–6 turns**:
1. **Read Actual Files First**: Inspect `/input/case.json` and `/input/task.md` verbatim before running commands. Never infer facts from filenames.
2. **State Decoupling**: Separate `parse_status` (`ok | partial | failed`) from `case_status` / synced `status` (`completed | partial | blocked | failed`). Bootstrap checkpoints are NEVER `completed`. Record every missing/unverified item in `missing_information: [{field, reason_code, detail}]`.
3. **Contract Fidelity & Zero Leaks**: Preserve `case_id`, verbatim `output_contract`, and literal constant tokens (`contract_id`, `edge_check`, `schema_tag`) without pipeline overwrite. Never leave template placeholders (`TBD`, `TODO`, `string`, `["string"]`, `a|b`, `<...>`, `待填`, `待补充`, unchanged template prompts) in `result.json`; supply real answers via `--contract-values`.
4. **Strict Provenance & Honesty**: Anchor PDF items to `page_pdf_index`, `printed_page_label`, `block_id` (`p3_b12`), and `bbox`. For unpaginated non-PDF inputs (MD/TXT/JATS/JSON), set `page: null` and NEVER fabricate `page: 1`. Use explicit fidelity labels (`reported`, `ocr_low_confidence`, `garbled_glyph`, `image_only`, `encrypted_or_blocked`, `not_present`).
5. **Reuse-Safe Isolation**: Never read stale `parsed_document.json`/`tables.json` or copy old `crops/*.png` when `triage.readable == false`; inherit `prior_changes` and custom fields only when `case_id` matches.

---

## Workflow

### Step 1 — Read `/input/case.json` (`output_contract`) & `/input/task.md` Verbatim FIRST
Before any extraction, read `/input/case.json` and `/input/task.md` line-by-line to capture:
- Exact `case_id`, input document paths, page/section scope, and target language.
- Exact `output_contract` shape (`dict` template, `list` of strings/dicts, or JSON Schema `properties`/`required`/`required_fields`/`fields`): separate **literal constants** (preserved verbatim), **whitelisted canonical keys** (`title`, `authors`, `abstract`, `sections`, `tables`, `figures`, `equations`, `footnotes`, `document_structure`, `parsed_result`, `verification`), and **custom task fields** needing `/app/work/contract_values.json`.
- Any extra deliverables specified by `task.md`.

### Step 2 — Run End-to-End Pipeline (`run_pipeline.py`)
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/run_pipeline.py \
  --case /input/case.json --task /input/task.md \
  --work-dir /app/work --output-dir /app/output
```
Key flags: `--pdf <path>` (select primary when multiple PDFs exist), `--pages 1-12` (large PDFs `> 40` pages), `--no-ocr`, `--ocr-lang eng+chi_sim`, `--force-backend auto|pymupdf|pdfplumber|poppler|pypdf`, `--contract-values <json>`, `--strict`, `--allow-partial`.

### Step 3 — Inspect Audit, Verification & Structured Outputs
Read `/app/output/audit_report.json`, `/app/output/parsed_document.md`, and targeted parts of `/app/output/parsed_document.json` and `/app/output/tables.json`:
- Check `parse_status`, `case_status`, `verification`, `document_structure`, `missing_information`, and `uncertainty`.
- Inspect rendered PNGs in `/app/output/previews/` for any `image_only` or `garbled_glyph` region.

### Step 4 — Ground Custom Contract Answers
If `output_contract` declares custom task fields, write `/app/work/contract_values.json` from verified blocks/tables with verbatim quotes, exact `[p{page}|{block_id}]` anchors (or `page: null` for non-PDF inputs), matching numbers, and consistent table `(table_id, row, column, value)` citations.

### Step 5 — Final Strict Pack & Validate
Re-pack with `--contract-values` and `--strict` (re-running preserves previously filled non-placeholder answers for the same `case_id`), then validate:
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/verify_and_pack.py \
  --case /input/case.json --work-dir /app/work --output-dir /app/output \
  --contract-values /app/work/contract_values.json --strict

PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/verify_and_pack.py \
  --case /input/case.json --output-dir /app/output --validate-only
```

### Standalone Stage CLI (Debugging / Tuning)
Each stage in `/skills/weekly-skill/scripts/` runs standalone via `PYTHONDONTWRITEBYTECODE=1 python3 -B`:
`case_bootstrap.py` -> `pdf_triage.py` (`--force-backend auto|pymupdf|pdfplumber|poppler|pypdf`) -> `layout_extractor.py` -> `table_extractor.py` -> `ocr_fallback.py` -> `structure_builder.py` -> `verify_and_pack.py` (`--contract-values`, `--strict`, `--allow-partial`, `--validate-only`).

---

## Validation

Packing emits a top-level **7-item `verification` ledger** (`status: "pass" | "fail"`, synced bool aliases `passed`, `verified`, `verification_passed`, `audit_passed`), compact `document_structure`, and backward-compatible `parsed_result`:

1. **`output_contract_integrity`**: Two-tier placeholder leak check (`find_contract_placeholder_leaks`) across dict, list-of-str, list-of-dict, and JSON Schema `properties`/`required`/`required_fields`/`fields`. Tier 1 catches `None`, `""`, `TBD`/`TODO`/`FIXME`/`<...>`/`{{...}}`/`string`/`boolean`/`a|b`/`待填`/`待补充`, using recursive `any(...)` on lists/dicts to catch nested leaks (`["real", "TBD"]`). Tier 2 matches template descriptions ONLY against `case.json` `default_val` -> **0 false positives** on real Chinese/English prose. Literal constants stay verbatim.
2. **`required_fields_populated`**: Verifies every required envelope and contract field is present and non-placeholder.
3. **`anchor_validity`**: Verifies 1-based `page_pdf_index` and valid `bbox` on PDFs, or strict `page_pdf_index == null` on non-PDFs.
4. **`glyph_integrity`**: Normalizes Symbol/Wingdings PUA bullets (`\uf0b7`/`\uf0a7`/`\uf0d8`/`\uf0fc` -> `•`) before garble scoring; fails on genuine `garbled_glyph` blocks.
5. **`reading_order_integrity`**: Verifies `interleave_violations == 0`, `leaked_running == 0`, preserved spanning tail lines, and References protected from footnote rules.
6. **`table_extraction_integrity`**: Verifies `ragged_tables == 0`, `image_only_tables == 0`, cell super/subscript fidelity (`10^{5}`, `H_{2}O`), booktabs prose splitting, and lossless cross-page stitching.
7. **`ocr_fallback_honesty`**: Verifies `unresolved_image_pages == 0` and `low_conf_ocr_pages == 0`, with high-confidence OCR promoted to structured blocks/sections.

**Anti-Contradiction & Exit Codes**:
- Any leak sets `verification.output_contract_integrity.status = "fail"`, `verification.status = "fail"`, all bool aliases (`verification_passed`/`verified`/`passed`/`audit_passed`) to `false`, records `missing_information` + `uncertainty`, and downgrades `status`/`case_status` from `completed` to `partial`.
- `--strict` (without `--allow-partial`) exits **`1`** on verification failure or contract leaks; `--allow-partial` (alone or with `--strict`) exits **`0`** when an honest `result.json` is written.

---

## Failure Modes & 900s Degradation Order

| Symptom | Action |
| :--- | :--- |
| Malformed `case.json` or missing input | Catch error cleanly; write `parse_status="failed"`, `case_status="blocked"`, `missing_information`; never crash with `JSONDecodeError`. |
| Encrypted / corrupted PDF | Try empty password once; if unreadable, emit `parse_status="failed"`, `case_status="blocked"`, `encrypted_or_blocked`; never copy stale work files/crops. |
| Scanned / image-only PDF | Render 300-DPI PNG, preprocess (Otsu + 2-col split), run Tesseract TSV; promote high-conf (`>= 75%`) text to blocks; otherwise keep PNG preview and mark `partial`. |
| Garbled CID/PUA font (non-bullet) | Flag `garbled_glyph` with exact page+bbox, crop equations, trigger OCR fallback; never invent text. |
| Raster / image-only table | Emit `extraction_mode="image_only"`, `matrix=[]`, 300-DPI crop PNG, `status="partial"`; never fabricate cells. |
| Multiple PDFs / Non-PDF text input | Log multi-PDF notice in `uncertainty`; extract MD/TXT/JATS/JSON with strict `page: null` (never `page: 1`). |
| `--strict` exits `1` on contract leaks | Read `verification.output_contract_integrity.leaks`, fill real answers in `/app/work/contract_values.json`, re-run `--strict`. |
| Huge PDF (`> 40` pages) | Check `triage_report.json`; parse priority ranges with `--pages` or `--no-ocr`, logging unparsed ranges in `uncertainty`. |

### 3-Tier Degradation Order (64 requests / 900s / 16384 tokens)
1. **Tier 1 (`> 180s` left)**: Full `run_pipeline.py`, inspect audit/previews, write `/app/work/contract_values.json`, finish with `verify_and_pack.py --strict` and `--validate-only`.
2. **Tier 2 (`60s–180s` left)**: Restrict heavy OCR/re-parsing to priority pages (`--pages`/`--no-ocr`), populate primary contract answers, pack with `--strict` (or `--allow-partial` if secondary work remains).
3. **Tier 3 (`< 60s` left)**: Stop extra passes immediately; run `PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/verify_and_pack.py --case /input/case.json --work-dir /app/work --output-dir /app/output --allow-partial` to guarantee an honest, schema-valid `/app/output/result.json` on disk.

References: `references/methodology.md`, `references/edge_cases.md`, `references/runtime_dependencies.md`, `schemas/result_contract.schema.json`.
