---
name: s04-biological-replicate-plot
description: >-
  Aggregate technical replicates to independent biological samples from raw.csv
  and design.json, enforce paired listwise complete-case exclusion, compute
  linear arithmetic or log10 geometric summaries and SD/SEM/CI/IQR error bars,
  and export unclipped vector figure.svg (editable text), 600 dpi figure.png,
  consistent English caption.txt, numerical_pool.json, and result.json. Works
  directly on plain organizer design.json without sidecar adapters as well as
  s04/v1. Not for significance tests, p values, imputation, or pseudocounts.
---

# S04 Biological Sample Counting & Error Bars

Deterministic statistical aggregation and publication-plot engine (`make_plot.py`, `stat_core.py`, `runtime_contract.py`) for S04 biological experiments. Separates independent biological units (`n`) from technical replicate rows, enforces paired listwise completeness, applies linear or `log10` statistical rules, and drives every plotted element and English caption statement from one shared `numerical_pool.json`.

## Scope and scientific invariants

- **Biological vs. technical hierarchy:** Repeated measurements of one subject are technical replicates, not independent samples. Technical replicates are aggregated to one value per biological unit BEFORE computing `n`, group centers, and error bars.
- **Paired listwise completeness:** In paired designs, any pair/subject missing any declared condition (or left with zero valid measurements after excluding invalid/non-positive rows) is excluded in its entirety across all conditions in its pairing block.
- **Linear vs. `log10` rules:**
  - `linear`: aggregate technical replicates on the original scale (`mean` or `median`); compute biological arithmetic mean and error interval (`SD`, `SEM`, two-sided `CI`, `IQR`, or `none`) on the original scale.
  - `log10`: transform every valid strictly positive raw measurement via `log10(x)` first, aggregate technical replicates and compute biological mean/error in `log10` space, then back-transform `10**x` for display (geometric mean `10**mean(z)` and asymmetric multiplicative endpoints on a log10 Y-axis). Values `<= 0` are invalid; no pseudocounts or imputation.
- **Single source of truth & full visibility:** Points, paired lines, centers, error bars, `n=` labels, `caption.txt`, and `numerical_pool.json` all derive from one pool, with every valid element verified unclipped inside padded axis limits.
- **Out of scope:** Do not add hypothesis tests, `p` values, significance stars, imputation, pseudocounts, or unrequested statistical methods.

## Direct execution & schema compatibility

Run the exact three-argument CLI from the package directory (no bytecode, no online installs):

```sh
PYTHONDONTWRITEBYTECODE=1 python -u -B make_plot.py <raw.csv> <design.json> <output_dir>
```

1. **Plain organizer `design.json` (Direct mode — no sidecar adapter required):**
   - Directly ingests plain real organizer `design.json` + `<raw.csv>` WITHOUT requiring `<design.json>.adapter.json` or `<design.json>.runtime.json`.
   - Supported aliases (top-level or nested under `columns`, `stats`, `analysis`, `plot`, `labels`):
     - Group: `group_col` / `group` / `condition_col` / `treatment_col` / `x_col`
     - Biological subject: `subject_col` / `sample_col` / `bio_rep_col` / `biological_replicate_col` / `individual_col` / `donor_col` / `mouse_col`
     - Technical replicate: `tech_rep_col` / `replicate_col` / `technical_col` / `well_col` (falls back to CSV header detection or per-row technical indexing if CSV has no technical ID column)
     - Value: `value_col` / `measurement_col` / `y_col` / `response_col`
     - Pairing: `paired` / `pairing` / `design_type` and `pair_col` / `match_col` (when `paired: true` omits `pair_col`, pairs automatically by `subject_col`)
     - Group order & labels: `groups` / `group_order` / `conditions` + optional `group_labels`
     - Scale & reducer: `scale` / `transform` (`linear`/`raw`/`none` vs. `log`/`log10`/`geometric`); `technical_aggregate` (`mean` default, or `median`)
     - Error bar: `error_bar` / `error_type` / `error` (`sd`, `sem`, `ci95`/`ci90`/`ci99`/`z_ci95`, `iqr`, `none`, or dict)
     - Labels: `measure`/`y_label`, `unit`, `title`, `x_label`
   - Unknown keys are ignored safely and logged in `diagnostics.ignored_keys`.
2. **Strict `s04/v1` & optional adapters (stdlib schema fallback):**
   - Retains full compatibility with `interface: "s04/v1"`, hash-bound `<design.json>.adapter.json` (`INTERFACE.md`), and `<design.json>.runtime.json` (`RUNTIME.md`).
   - `runtime_contract.py` imports `jsonschema` optionally and falls back to a built-in pure-stdlib JSON-Schema subset validator (`type`, `required`, `const`, `enum`, `properties`, `additionalProperties`, `items`, `minimum`/`maximum`, `minLength`/`minItems`, `allOf`/`anyOf`/`oneOf`/`not`, local `#` `$ref`) so validation never crashes without `jsonschema`.
3. **Safe existing / non-empty `<output_dir>`:**
   - Pre-existing unrelated files in `<output_dir>` are preserved untouched; owned outputs (`figure.svg`, `figure.png`, `caption.txt`, `numerical_pool.json`, `run_report.json`, `result.json`) are staged and atomically replaced via `os.replace`. Writing inside the Skill package is rejected.

## Workflow

1. **Inventory inputs & contract.** Inspect `<raw.csv>`, `<design.json>`, and any `case.json` / `task.md` / `output_contract`. Use existing local Python + `matplotlib` + `Pillow` (optional `scipy`; pure-stdlib Student-t quantile fallback included). Never auto-install.
2. **Parse & normalize design.** Use strict `s04/v1` if declared; else hash-bound `.adapter.json` if present; else run `normalize_organizer_design` directly against `design.json` and `<raw.csv>`, preserving source SHA-256 and logging ignored keys / inferred defaults.
3. **Validate rows & aggregate to biological units.** Parse UTF-8 CSV, validate headers/completeness/group membership and unique `(group, sample, technical)` IDs, apply `exclude_row`/`reject` policies, transform valid `> 0` rows by `log10` when `scale == 'log10'`, and aggregate technical replicates (`mean`/`median`) per `(group, sample)`. Record zero-valid-row subjects in `empty_units`.
4. **Enforce paired completeness & compute summaries.** For paired designs, drop any pair missing any declared block condition in its entirety (`dropped_pairs`). Compute biological `n`, group center (`mean(z)` -> arithmetic or `10**mean(z)` geometric mean), and requested interval (`SD`, `SEM`, two-sided `CI`, or linear-interpolated `[Q25, Q75]` `IQR`) for `n >= 2`. Leave error undefined for `n < 2` and center undefined for `n == 0`.
5. **Render unclipped plot & consistent English caption.** Plot all `n` biological sample points, paired lines (if paired), offset summary diamond + error bar, `n=` labels, and log10 Y-axis (if `log10`), verifying zero clipping against padded axis limits. Generate English `caption.txt` directly from the same pool with exact `n`, centers, endpoints, transform/error formulas, exclusions, measure/unit, and no significance tests.
6. **Atomically export & verify.** Stage `figure.svg` (`svg.fonttype='none'`, editable `<text>`, zero `<image>`) and 600-dpi `figure.png`, atomically swap into `<output_dir>`, write `caption.txt`, `numerical_pool.json`, `run_report.json`, and `result.json` (`status: "completed"`, `case_status: "completed"`, `parse_status: "ok"`; `rc=0`).

## Validation

| Gate | Requirement |
|---|---|
| `design_supported` | Source `design.json` SHA-256 recorded; normalized `s04/v1` valid |
| `numerical_pool_and_geometry` | Plotted points `== independent_units`; every point, center, and interval strictly inside `(xlim, ylim)` (`rel_tol=1e-12`); SVG has editable `<text>` and zero `<image>`; PNG is 600 dpi; `caption.txt` and `numerical_pool.json` match the plotted pool |
| `small_n_limits` | Groups with `n < 2` omit undefined SD/SEM/CI/IQR bars honestly |
| `rendered_visual_inspection` | Recorded as `not_run` until visually checked in a viewer |
| `runtime_contract` | If `.runtime.json` is supplied, projected `result.json` passes `jsonschema` or pure-stdlib validation; otherwise local `result.json` reports `status`, `case_status`, `parse_status` |

## Failure modes and degradation order

| Symptom | Cause | Action |
|---|---|---|
| `jsonschema` absent | Minimal container | Uses built-in pure-stdlib JSON-Schema subset validator in `runtime_contract.py` |
| `scipy` absent for Student-t CI | Minimal container | Uses built-in pure-stdlib regularized incomplete beta `t` quantile in `stat_core.py` |
| Missing core columns | Neither `design.json` nor CSV headers identify group/subject/value | Return `rc=1`, `case_status: "blocked"`, write truthful `run_report.json` & `result.json` without partial plots |
| Non-positive values in `log10` | `<= 0` readings in CSV | Exclude (or reject per policy); drop affected paired subjects listwise; never add pseudocounts |
| Zero remaining biological units | All rows invalid or all pairs incomplete | Fail cleanly (`rc=1`, `case_status: "blocked"`); never fabricate summaries |
| Low runtime budget (degradation order) | Limited turns | (1) Guarantee biological `n`, pair completeness, and linear/`log10` pool accuracy; (2) keep clean default layout; (3) never omit `figure.svg`, 600-dpi `figure.png`, `caption.txt`, or `result.json` |

## Files and local verification

- `make_plot.py`: CLI entry point, unclipped renderer, atomic exporter, export verifier.
- `stat_core.py`: Organizer auto-normalizer, `s04/v1` & adapter loader, biological aggregation, paired filter, linear/`log10` SD/SEM/CI/IQR math, English caption builder.
- `runtime_contract.py`: Optional `s04-runtime/v1` projector with `jsonschema` + pure-stdlib JSON-Schema fallback.
- `INTERFACE.md` & `RUNTIME.md`: Strict `s04/v1`, `s04-adapter/v1`, and `s04-runtime/v1` references.
- `tests/test_pipeline.py`: 17 synthetic unit & CLI tests covering `s04/v1`, plain organizer `design.json` (linear unpaired + `log10` paired with incomplete subjects & IQR), stdlib schema validation, and non-empty `<output_dir>`.
- `SUBMISSION.md`: Chinese submission summary.

```sh
PYTHONDONTWRITEBYTECODE=1 python -u -B tests/test_pipeline.py
```
