---
name: battery-cycle-plot
description: >-
  Generate Nature-compliant two-panel battery charge-discharge and cycling
  performance figures (figure.svg and figure.png preview) from multi-instrument
  battery cycler CSV files (Neware, Land, Arbin, Biologic, Chinese/English
  headers) and a requirements JSON using plot_cycles.py. Handles embedded header
  units, single or dual capacity columns, CC+CV stitching, step-type or
  current-sign phase classification, rest exclusion, missing/partial cycles,
  and mandatory SVG element gid naming (chg-<n>, dchg-<n>, cyclabel-<n>,
  retention, ce).
---

# S02｜电池充放电与循环性能作图

## Scope and boundaries

This Skill produces publication-ready, editable vector figures (`figure.svg`,
plus optional `figure.png` preview) for battery galvanostatic charge–discharge
profiles and cycling performance (capacity retention and Coulombic efficiency)
through the standalone three-argument CLI at package root:

```sh
python -X utf8 plot_cycles.py <数据.csv> <要求.json> <输出目录>
```

Runtime dependencies are strictly limited to Python stdlib plus `matplotlib`,
`numpy`, `pandas`, and `scipy` (zero `jsonschema` or network dependency). The
output directory may be new, empty, or already populated; outputs are written
atomically via temp files + `os.replace` without altering source files or
unrelated existing files.

What this Skill covers:
- Multi-instrument CSV exports (Neware / Land / Arbin / Biologic / Chinese and
  English headers) with UTF-8/UTF-8-BOM encoding, arbitrary column order, and
  extra columns (e.g., `Temperature`, `dV/dt`, `Energy`).
- Embedded header unit conversion: voltage (`V`, `mV`), current (`A`, `mA`,
  `uA`), and capacity (`mAh`, `Ah`, `mA.h`, `A.h`, `uAh`, or already specific
  `mAh/g` / `mAh g⁻¹`) combined with `active_mass` (`mg` or `g`).
- Single capacity column (per-step reset, with automatic CC+CV stitching into
  one continuous curve starting from 0 specific capacity) AND dual capacity
  columns (`Charge_Capacity` / `Discharge_Capacity`, per-cycle cumulative).
- Optional `Step Type` column (Chinese/English tokens such as `CC_Chg`,
  `CV_Chg`, `CC_DChg`, `Rest`, `Charge`, `Discharge`, `恒流充电`, `恒压充电`,
  `恒流放电`, `静置`) OR automatic fallback to signed current (`I > 0` charge,
  `I < 0` discharge, `|I| ≈ 0` rest) when `Step Type` is absent.
- Charge-first and discharge-first half-cells, missing intermediate cycles,
  partial cycles (e.g., discharge-only cycle 1 or charge-only last cycle), and
  absent requested cycles.
- Nature typography & exact SVG contract (`svg.fonttype = 'none'`, Arial 5–7 pt
  excluding superscripts, exact physical width `width_cm`, linear axes,
  `path.simplify = False`, and required `gid` tags).

What this Skill explicitly does **not** do:
- Fabricate, interpolate, or extrapolate missing cycles or missing half-cycles.
- Alter configured `retention_base_cycle`, `retention_of`, or
  `coulombic_efficiency` (`discharge/charge` vs `charge/discharge`).
- Parse undocumented proprietary binary cycler formats.

## Workflow

### Step 1: Verify `<要求.json>` contract

Confirm the request JSON fields:

```json
{
  "active_mass": 3.27,
  "active_mass_unit": "mg",
  "cycles": [1, 2, 5, 10, 50, 100],
  "retention_base_cycle": 1,
  "retention_of": "discharge",
  "coulombic_efficiency": "discharge/charge",
  "width_cm": 8.3
}
```

- Convert `active_mass` to grams (`mg -> active_mass / 1000`, `g -> active_mass`).
- Specific capacity (`mAh g⁻¹`) = `capacity_mAh / mass_g` (with `Ah * 1000 -> mAh`,
  `uAh / 1000 -> mAh`; already mass-specific columns are never divided twice).
- Voltage in `mV` is divided by `1000` to Volts (`V`).

### Step 2: Parse CSV, classify steps, and stitch CC+CV (`_parser.py`)

1. Detect `cycle`, `voltage`, optional `current`, optional `step_type` (validated
   against actual charge/discharge/rest tokens so numeric `mode` columns never
   masquerade as step types), optional `step_id`, and single vs dual capacity
   columns.
2. Classify each row into charge, discharge, or rest:
   - If a valid `Step Type` column exists, classify strictly from its tokens
     (even when cycler discharge current is logged as positive).
   - Otherwise, classify from current sign (`I > eps` charge, `I < -eps`
     discharge, `|I| <= eps` rest, with `eps = max(1e-12, 1e-5 * max|I|)`).
   - Strictly exclude all rest/OCV rows from curves and capacity calculations.
3. For each `(cycle, phase)` half-cycle:
   - Split sub-steps on `Step ID` changes, `Step Type` changes (`CC_Chg -> CV_Chg`),
     row-index gaps, or sharp capacity resets (`q[i] < 0.5 * q[i-1]`).
   - Stitch consecutive sub-steps into ONE continuous curve starting from 0
     specific capacity: if a sub-step resets near 0 (`seg_q[0] < 0.5 * cum_q`),
     offset it by `+cum_q`; if it already continues cumulatively (dual-column
     cyclers), keep values without double-counting.
4. Compute cycle metrics honestly:
   - `retention(c) = 100 * Q(c) / Q(retention_base_cycle)` using `retention_of`
     (`"discharge"` or `"charge"`); omit any cycle lacking a valid half-cycle
     of that type.
   - `ce(c)`: computed ONLY for cycles possessing BOTH valid positive charge and
     discharge capacities, using `100 * Q_dchg / Q_chg` (`"discharge/charge"`)
     or `100 * Q_chg / Q_dchg` (`"charge/discharge"`). Never clip values > 100%.

### Step 3: Render Nature-ready SVG (`_layout.py` via `plot_cycles.py`)

Run the entry script directly (with bytecode disabled):

```sh
PYTHONDONTWRITEBYTECODE=1 python -X utf8 -u -B plot_cycles.py <数据.csv> <要求.json> <输出目录>
```

Layout and SVG contract enforced automatically:
- **Physical width**: exact `width_cm` (`figsize=(width_cm/2.54, height_cm/2.54)`
  saved with `bbox_inches=None`). Single-column widths (`< 12 cm`, e.g. `8.3 cm`)
  use a clean 2×1 stacked layout; double-column widths (`>= 12 cm`, e.g.
  `17.1 cm`) use a 1×2 side-by-side layout.
- **Typography**: `svg.fonttype = 'none'`, Arial sans-serif, all text 5.5–7.0 pt
  (superscript `−1` in `mAh g⁻¹` at 4.55 pt), plain linear numeric ticks.
- **Mandatory `gid` naming**:
  - `chg-<n>`, `dchg-<n>`: one `Line2D` per present half-cycle for each cycle `n`
    in `cycles` that exists in the CSV (absent cycles are skipped completely).
  - `cyclabel-<n>`: set on the corresponding legend text artist placed cleanly
    outside above Panel `a` (guaranteed zero curve overlap and zero text overlap),
    paired with high-contrast distinct cycle colors.
  - `retention` (left Y-axis, `%`) and `ce` (right Y-axis, `%`) in Panel `b`,
    with `NaN` breaks across missing integer cycles, `path.simplify = False` so
    every valid point is preserved in both `<path>` and `<use>`, and padded
    data-driven limits so every point lies strictly inside the plot bounds.
- **Adaptive Agg verification**: iteratively adjusts margins so zero text clips
  outside canvas edges and zero labels collide between panels.

## Validation

Run the full automated 7-archetype test suite and Harbor-replica SVG verifier:

```sh
PYTHONDONTWRITEBYTECODE=1 python -u -B tests/test_cycles.py
```

Spot-check checklist on generated `<输出目录>/figure.svg`:
- [ ] Root `<svg width="...pt">` equals `width_cm` within `±0.05 cm`.
- [ ] All `<text>`/`<tspan>` nodes use Arial, 5–7 pt (excluding superscripts),
      and editable text (`svg.fonttype = 'none'`).
- [ ] Every present requested cycle has exact `chg-<n>` / `dchg-<n>` /
      `cyclabel-<n>`, and absent cycles emit zero curves and zero labels.
- [ ] `retention` and `ce` contain exact points only for valid cycles, with zero
      points clipped outside axes bounds.
- [ ] Visual inspection of `figure.png` confirms zero overlapping text, clear
      color separation, and crisp superscripts.

## Failure modes / 降级

| Condition | Handling |
|---|---|
| Missing `Step Type` column or numeric `mode` column | Automatically falls back to signed `Current` (`I > eps` charge, `I < -eps` discharge, `|I| <= eps` rest). |
| Discharge current logged as positive (e.g., Neware) | Uses validated `Step Type` tokens when present, ignoring current sign. |
| Single capacity column resets between `CC_Chg` and `CV_Chg` | Detects step/reset boundary and stitches `CV_Chg` continuously onto `CC_Chg` end capacity; dual-column cumulative `CV_Chg` is never double-counted. |
| Missing cycles or partial half-cycles (e.g., discharge-only cycle 1) | Skips missing half-cycle curves, omits undefined retention/CE points, and inserts `NaN` line breaks across cycle gaps. |
| `cycles` requests cycles not present in CSV | Skips absent cycles cleanly with zero curve and zero `cyclabel-<n>` residue. |
| Low initial CE (< 50%) or overcharge CE (> 100%) | Dynamically expands Y-axis limits with padding so every point stays strictly inside the visible plot box. |
| Minimal Linux host without Arial TTF installed | Uses `['Arial', 'Liberation Sans', 'DejaVu Sans']` fallback metrics and guarantees Arial-first CSS `font-family` on every `<text>`/`<tspan>`. |
| Non-empty existing `<输出目录>` | Preserves unrelated files and atomically replaces only `figure.svg` and `figure.png`. |
| Missing required column or invalid baseline cycle | Exits non-zero with a clear diagnostic message on `stderr` rather than fabricating data. |
