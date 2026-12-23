---
name: scientific-figure-evidence
description: "Use when an agent must read scientific figure images and accompanying literal source tables, verify required image files and table IDs under organizer scope, extract axes, units, legends, series, data points, error bars, significance marks, scale bars, or photograph/schematic observations, and emit source-anchored claims with explicit uncertainties. Do NOT use for raw-data statistical analysis, general paper summarization, plotting or generating figures, diagnosing medical/biological specimens from images, or reconstructing pixels/data for figures absent from the input package."
---

# Scientific Figure Evidence

Deterministic, script-backed workflow for reading scientific figure images and literal source tables. Every visual observation, table cell, claim anchor, and uncertainty must trace to actual `/input` files—never to remembered papers, stale labels, or caption-reconstructed figures.

## Harbor Runtime Contract

1. **Bytecode off**: run bundled scripts via `PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/...`.
2. **Real inputs first**: run `intake_figure_case.py` first to inventory and verify `/input/case.json`, `/input/task.md`, `organizer-supplied-scope.json` (if present), `material.json`, and every image under `/input`. Never infer `case_id`, domain, or `output_contract` from examples.
3. **Organizer scope & `answered` vs `partial` rule**:
   - Required scope = **every file in `required_actual_image_files`** (path & SHA-256 verified) + **every literal source table in `required_literal_source_table_ids`** (plus any extra tables in `material.json`).
   - Figures cited only in captions/text without supplied pixel files (`unprovided_objects` / `cited_but_unprovided_figures`) are **NOT** hidden tasks: list them as gaps in `uncertainties`, **never** reconstruct pixels/axes/curves/error bars/data, and **NEVER downgrade `status` from `"answered"` to `"partial"` merely because unprovided figures exist**.
   - `status: "answered"`: all required supplied images and literal source tables are analyzed with honest bounds (even with unprovided figures in text or unreported quantities/error definitions).
   - `status: "partial"`: **only** when an actually supplied required image or table could not be fully analyzed (e.g., no visual viewer, one supplied file unreadable, or budget exhausted).
   - `status: "insufficient_evidence"`: supplied inputs are readable but lack evidence to answer the core question.
   - `status: "input_error"`: required supplied assets are missing, corrupted, SHA-256 mismatched, or unparseable.
4. **Literal source fidelity**: preserve numbers, headers, column order, units, and footnotes verbatim. Never convert missing/blank/`NA`/`—`/`-` cells into `0`. Never treat an unstated unit as dimensionless. Never edit table cells or swap columns by physical intuition. Mark pixel readings approximate with uncertainty; text/glyph shapes in images are not measured peak shapes.
5. **Visual honesty & contract**: visually inspect pixels of every supplied image and disclose `visual_inspection_performed: true/false`. Never claim visual inspection on missing, unreadable, or unviewed files. Save scratch work under `/app/work/` and final output to `/app/output/result.json` preserving exact `case_id`, all `output_contract` keys/types/enums, and zero placeholders.

## Workflow

Execute these five steps in strict order.

### Step 1: Deterministic Intake & Literal Table Extraction

Run `intake_figure_case.py` first to verify required images (existence, SHA-256, format, dimensions, mode, DPI, decode status), extract every literal source table from `material.json` (verbatim headers, units, `missing_cells`, footnotes), separate `supplied_figure_context` from `cited_but_unprovided_figures`, and optionally write an honest early partial skeleton:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/intake_figure_case.py \
  --input-dir /input \
  --work-dir /app/work \
  --bootstrap-output /app/output/result.json
```

(Omit `--bootstrap-output` if writing `/app/output/result.json` only at Step 5; it never overwrites a non-bootstrap result.)

Read `/app/work/figure_case_digest.json`, `/input/case.json`, and `/input/task.md`. Check `intake_health`, `required_actual_images`, `extracted_tables`, `supplied_figure_context`, `cited_but_unprovided_figures`, and `output_contract_meta`.

### Step 2: Visually Inspect Every Required Actual Image

Open and visually inspect **every** file in `required_actual_images` at readable scale using the runtime image viewer (OCR/text are aids only).

1. Set `visual_inspection_performed: true` **only** after viewing pixels; if missing, unreadable, or no viewer exists, set `false` and never fabricate visual claims.
2. Identify modality first: photograph, schematic/cross-section, microscopy, curve/scatter plot, spectrum, statistical chart, or multi-panel figure.
   - **Photographs & schematics**: describe visible structures, labels, callouts, and printed scale/dimensions; mark absent quantitative plot objects (axes, ticks, series, error bars, peaks, stars) `not_applicable`.
   - **Quantitative plots & microscopy**: inspect each panel (`a`, `b`, …) independently. Read axes before data (title, exact unit, linear/log/base/unknown scale, direction, range, ticks, broken/truncated baseline, shared/dual axes). Map each series to its legend by visible color/marker/line style; mark ambiguous pairings unresolved.
3. Follow `references/figure-reading-protocol.md` for pixel calibration and uncertainty: never read grid lines, legend exemplars, or arrows as data; separate error-bar geometry from stated semantics (`SD`/`SEM`/`CI`, else `"error-bar type not stated"`); transcribe significance symbols/brackets literally without inventing tests or `n`; convert scale bars only when legible and labeled.

### Step 3: Verify Every Extracted Literal Source Table

Inspect every table in `figure_case_digest.json["extracted_tables"]`, covering 100% of `required_literal_source_table_ids`:

1. Keep verbatim headers, row labels, numeric literals, signs, units, and footnotes.
2. Preserve every `missing_cells` entry (blank, `NA`, `—`, `-`, `ND`, `NR`) as missing/`null`/`"not reported"`—**never `0`**.
3. Check `columns_without_explicit_unit` against captions, footnotes, and `body_mentions`; if absent, record `"unit not stated (not assumed dimensionless)"`.
4. Never reorder columns or alter numbers by physical intuition; record table-vs-text conflicts side by side with exact `paragraph_id` anchors.

### Step 4: Cross-Check Sources & Build `claims` and `uncertainties`

Cross-check visual readings against `supplied_figure_context` and table `body_mentions` without conflating provenance (`visually_observed`, `digitized_estimate`, `directly_reported`, `interpretation`, `gap_or_unknown`).

- Every item in `claims` MUST have non-empty:
  - `kind`: explicit evidence class (`visually_observed`, `digitized_estimate`, `directly_reported`, `interpretation`, etc.);
  - `evidence`: concise verbatim table value, short quote, or visual observation with unit, uncertainty, and condition;
  - `source_id`: exact anchor in `figure_case_digest.json["valid_source_ids"]` (`paragraph_id` or supplied image path);
  - `location`: panel/axis/region/legend cue or table label + row/column/footnote.
- Put in `uncertainties`: every `cited_but_unprovided_figures` gap (explicitly not reconstructed), unreadable regions, unquantified pixel precision, undefined error bars/significance symbols, missing units, `missing_cells`, source conflicts, and any asset failures.

### Step 5: Write `/app/output/result.json` & Pass Strict Audit Gate

Write final `/app/output/result.json` (removing any `bootstrap_only` flag) with exact `case_id`, all `output_contract` fields/types/enums, `visual_inspection_performed`, complete required image/table outputs, anchored `claims`, and `uncertainties`. Then run:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_figure_result.py \
  --digest /app/work/figure_case_digest.json \
  --result /app/output/result.json \
  --strict
```

Fix every error and warning until exit code `0`.

## Validation

1. **Audit gate**: `audit_figure_result.py --strict` exits `0` (`error_count == 0`, `warning_count == 0`).
2. **Contract**: exact `case_id`, all `output_contract` keys/types/enums intact, valid `status`, zero placeholders.
3. **Coverage**: every `required_actual_image_files` entry and every `required_literal_source_table_ids` entry is covered.
4. **Status boundary**: `status == "answered"` once all required supplied images and tables are analyzed, even when `cited_but_unprovided_figures` exist.
5. **Fidelity**: every `claims[]` item has non-empty `kind`, `evidence`, live `source_id`, `location`; literal table values match source; zero missing cells converted to `0`.
6. **Visual honesty**: `visual_inspection_performed` matches reality; no visual/digitized claims for missing, unreadable, or unprovided figures.

## Failure Modes & 900s Degradation Order

| Symptom | Cause | Action |
|---|---|---|
| Required image missing/corrupt/SHA mismatch | Broken input | Set `visual_inspection_performed: false`; parse readable tables; set `partial` or `input_error` with exact error in `uncertainties`. |
| Cited figure absent from image files | `unprovided_objects` | List gap in `uncertainties`; never reconstruct; **do not** downgrade `answered` to `partial`. |
| Supplied image is photo/schematic | Non-plot modality | Report visible structures/labels/scale if printed; mark plot fields `not_applicable`. |
| Unreadable ticks or unclear log/dual axis | Low resolution or crop | List visible ticks only; mark scale `unknown`; never linearly interpolate a log axis. |
| Missing table cell or unlabeled unit | Source omission | Preserve cell as missing/`null` (never `0`); state unit absent (never assume dimensionless). |
| Figure conflicts with table/body text | Rounding or conflict | Keep both values side by side with separate `source_id` anchors. |
| Visual viewer unavailable | Runtime limit | Analyze tables/text only; set `visual_inspection_performed: false` and `status: "partial"`. |

### 900s / 64-Request Degradation Order

- **0–90s**: Run `intake_figure_case.py --bootstrap-output /app/output/result.json` to secure an early contract-valid partial file.
- **90–540s**: Visually inspect all required images (all panels), verify all required literal tables, cross-check captions/prose.
- **540–780s**: Write full `/app/output/result.json` and pass `audit_figure_result.py --strict`.
- **>780s or <8 requests left**: Cut optional prose; preserve verified required image/table outputs, anchored `claims`, honest `uncertainties`, accurate `status`, and pass `audit_figure_result.py` before exit.

## Resources

- `scripts/intake_figure_case.py`: safe intake, SHA-256 & image metadata/decode verifier, literal table extractor, supplied-vs-unprovided figure separator.
- `scripts/audit_figure_result.py`: contract, coverage, `claims` anchor, literal numeric fidelity, missing-cell zero-fill, visual-honesty, and `answered`-vs-`partial` audit gate.
- `references/figure-reading-protocol.md`: axis calibration equations, uncertainty propagation, error-bar/significance/scale-bar rules.
- `examples/minimal-call.md`: synthetic CLI demonstration (not an official case).
