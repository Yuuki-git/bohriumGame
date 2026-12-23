---
name: s04-biological-replicate-plot
description: >-
  Static-executable publication-figure engine for S04 biological replicate
  counting and error bars (`python -X utf8 make_plot.py <raw.csv> <design.json>
  <out_dir>`). Aggregates technical replicates per biological unit, filters to
  declared `groups`, enforces paired complete-case exclusion, computes linear
  or log10 geometric SD/SEM/CI95 intervals, solves zero-overlap Arial 6-8 pt
  SVG layout (`width_cm +/- 0.05 cm`, height `<= 8.0 cm`, `svg.fonttype='none'`,
  required `pts`/`mean`/`err`/`pair` gids), and exports 600 dpi `figure.png`
  plus exact English `caption.txt`.
---

# S04 Biological Sample Counting & Error Bars

Deterministic statistical aggregation and publication-figure renderer for Bohrium S04 (`challenge-c4f793cd`). Harbor invokes the single package-root entry point directly without an LLM:

```sh
python -X utf8 make_plot.py <raw.csv> <design.json> <out_dir>
```

Keep only one `make_plot.py` at package root (never place a duplicate copy under `scripts/`).

## Official input & output contract

### Input `design.json`

```json
{
  "columns": {
    "group": "treatment",
    "unit": "mouse",
    "technical": "well",
    "value": "IL6_pg_mL"
  },
  "groups": ["Vehicle", "LPS", "LPS + Dex"],
  "paired": false,
  "error_bar": "SEM",
  "scale": "linear",
  "y_label": "Serum IL-6 (pg/mL)",
  "unit_name": "mice",
  "width_cm": 8.3
}
```

- `columns.technical` may be `null` when no technical replicates exist; never infer or fabricate technical replication when `technical` is `null`.
- `groups` defines the exact ordered set of target groups; any CSV row whose stripped group is outside `groups` is dropped cleanly.
- `error_bar` supports `SD` (`ddof=1`), `SEM` (`SD / sqrt(n)`), and `CI95` (two-sided 95% Student-t interval with `df = n - 1`, using `scipy.stats.t.ppf` when available or exact pure-stdlib incomplete-beta bisection).
- `scale` supports `linear` (arithmetic aggregation & error) and `log` (also accepts `log10`: transform positive raw values with `log10` first, aggregate technical replicates and compute biological mean/error in `log10` space, back-transform `10**x` as geometric mean and asymmetric error endpoints on a logarithmic y-axis; values `<= 0` are excluded without pseudocounts).
- `raw.csv` ingestion uses pure stdlib `csv.reader` with `utf-8-sig` (UTF-8 BOM safe), maps each required column to its first stripped header index (immune to duplicate headers, extra columns such as `plate`, blank lines, or ragged trailing cells), strips whitespace on headers/groups/unit IDs/values, excludes standard missing tokens (`""`, `NA`, `N/A`, `NaN`, `null`, `None`, `-`, `.`, `ND`, `BLQ`, `inf`), and parses scientific notation.
- Unpaired biological `unit` IDs are keyed by `(group, unit)` so identical IDs in different groups remain independent. Paired designs aggregate technical replicates per `(group, unit)` first and retain only biological units having valid finite values in every declared target group.

### Verified outputs in `<out_dir>`

- `figure.svg` (primary scoring target):
  - `plt.rcParams['svg.fonttype'] = 'none'` (native editable `<text>`, zero `<image>`).
  - Sans-serif `Arial` priority (`['Arial', 'Liberation Sans', 'DejaVu Sans']`), ASCII minus (`axes.unicode_minus = False`), plain numeric y-axis ticks (no `4.9px` mathtext superscripts or detached offset multipliers), all text strictly `6–8 pt`.
  - Exact physical dimensions saved without `bbox_inches='tight'`: width `width_cm +/- 0.05 cm`, height `<= 8.0 cm`.
  - Per-group `n = <integer>` annotation centered above each group column.
  - Unique required `gid` prefixes: `pts_*` (biological unit scatter), `mean_*` (horizontal group mean bar), `err_bar_*` & `err_cap_*` (explicitly set on every `ax.errorbar` bar collection and capline component), and `pair_*` (connecting line per complete paired biological unit when `paired=true`).
  - Multi-tier deterministic bounding-box layout solver (Agg + conservative font-agnostic SVG metrics) guarantees zero pairwise text overlap and zero out-of-bounds clipping even for 6+ long group names in `width_cm = 8.3 cm`.
- `figure.png`: exact `600 dpi` raster export from the same figure canvas.
- `caption.txt`: English caption stating the unique selected error-bar type (never naming unselected error-bar types), biological `unit_name` and per-group `n`, `technical` if and only if `columns.technical` is non-null, `geometric` if and only if `scale == "log"`, and pairing/exclusion details.
- Pre-existing unrelated files in `<out_dir>` are preserved; owned artifacts are written atomically via `os.replace`.

## Workflow

1. **Read & normalize inputs.** Parse `design.json` (official schema primary; `s04/v1` and sibling `.adapter.json`/`.runtime.json` retained for backward compatibility) and map `raw.csv` headers cleanly via stdlib `csv.reader` with `utf-8-sig`.
2. **Filter & aggregate biological units.** Drop rows whose stripped group is not in `groups`; strip IDs/values; exclude missing/nonfinite values (and `<= 0` on `log`); transform by `log10` when `scale == "log"`; average technical replicates per `(group, unit)`.
3. **Apply pairing completeness & summarize.** When `paired == true`, exclude any biological unit missing any declared target group from all groups. Compute exact `n`, center (`mean` or geometric `10**mean`), and `SD`/`SEM`/`CI95` bounds for `n >= 2` (omitting undefined bars for `n < 2`).
4. **Render & solve zero-overlap layout.** Plot `pair_*`, `pts_*`, `mean_*`, `err_bar_*`/`err_cap_*`, plain numeric y-ticks, and `n = <int>` labels. Run the multi-tier layout solver (Tier 1 horizontal single-line -> Tier 2 clean word-wrap -> Tier 3 strict-AABB rotation including `90°` vertical -> Tier 4 hard-wrap -> Tier 5 OBB rotation, plus automatic y-tick thinning and y-label fitting) within `width_cm` and height `<= 7.8 cm`.
5. **Export atomically & self-verify.** Save `figure.svg` and 600-dpi `figure.png` without `bbox_inches='tight'`, write `caption.txt` and `numerical_pool.json`, then run `verify_exports` directly on the written XML, PNG, and caption.

## Validation

| Gate | Requirement |
|---|---|
| `design_supported` | Official `design.json` parsed with source SHA-256; `columns.unit`, `columns.technical` (including `null`), `groups`, `paired`, `error_bar`, `scale`, `y_label`, `unit_name`, `width_cm` resolved cleanly |
| `numerical_pool_and_geometry` | Plotted points `== independent_units`; all points, centers, and error intervals strictly inside padded axis limits (`rel_tol=1e-12`); SVG width `width_cm +/- 0.05 cm`, height `<= 8.0 cm`, native `<text>`, `Arial`, all font sizes in `[6, 8] pt`, `>= 2` plain numeric y-ticks, all required `gid` prefixes (`pts`/`mean`/`err`/`pair`), per-group `n = <int>`, 600 dpi PNG |
| `text_layout_audit` | Dual Agg + conservative font-agnostic bounding-box audit reports zero pairwise text overlaps and zero out-of-bounds clipping |
| `small_n_limits` | Groups with `n < 2` omit undefined error bars honestly without crashing |
| `caption_contract` | English `caption.txt` states exactly one error-bar type, exact `unit_name`, `technical` iff `columns.technical` is non-null, and `geometric` iff `scale == "log"` |

## Failure modes and degradation order

| Symptom | Cause | Action |
|---|---|---|
| Duplicate CSV headers or extra columns | Messy export (`plate, ..., plate, ,`) | Pure stdlib `csv.reader` indexes first matching header column (1D scalar access); never triggers pandas 2D `Grouper` error |
| Narrow `width_cm` with many long group names | Horizontal x-labels collide | Layout solver automatically escalates from single-line to word-wrap or strict-AABB `90°` rotation and expands `height_cm` up to `7.8 cm` (`<= 8.0 cm`) |
| `scipy` or `jsonschema` absent | Minimal Harbor container | Built-in pure-stdlib Student-t incomplete-beta quantile (`stat_core.py`) and stdlib JSON-Schema subset validator (`runtime_contract.py`) |
| Non-positive rows under `log` scale | `<= 0` readings in CSV | Exclude rows without pseudocounts; drop affected paired biological units listwise |
| Zero remaining biological units | All rows invalid or all pairs incomplete | Exit `rc=1` without leaving partial plots |
| Tight runtime budget (degradation order) | Constrained container | (1) Guarantee biological `n`, pair exclusion, and linear/`log` statistics; (2) enforce SVG dimensions, `gid`s, font rules, and zero-overlap text layout; (3) always deliver verified `figure.svg`, 600-dpi `figure.png`, and `caption.txt` |

## Files and local verification

- `make_plot.py`: Single package-root CLI entry point, publication renderer, deterministic zero-overlap layout solver, atomic exporter, and SVG/PNG/caption verifier.
- `stat_core.py`: UTF-8 BOM & duplicate-header-safe CSV reader, official `design.json` + `s04/v1` normalizer, biological aggregation, paired complete-case filter, linear/`log10` SD/SEM/CI95 engine, and strict English caption generator.
- `runtime_contract.py`: Optional `s04-runtime/v1` support with pure-stdlib JSON-Schema fallback.
- `INTERFACE.md`, `RUNTIME.md`, `SUBMISSION.md`: Contract reference and submission summary.
- `tests/test_pipeline.py`: 10 comprehensive end-to-end tests including a full independent SVG-XML reverse-engineering Harbor verifier covering all official scenarios, horizontal word-wrapping, and narrow-width 6-group overlap stress cases.

```sh
PYTHONDONTWRITEBYTECODE=1 python -u -B tests/test_pipeline.py
```
