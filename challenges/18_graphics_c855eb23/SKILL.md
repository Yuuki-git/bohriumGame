---
name: battery-cycle-contract-plot
description: >-
  Generate accurate, editable battery charge-discharge and cycling-performance
  figures (figure.svg, optional figure.png) and result.json from battery cycler
  CSV records and a requirements JSON using plot_cycles.py. Supports flexible
  organizer requirements.json aliases, Chinese/English CSV column and header
  unit variants, Decimal arithmetic for specific capacity, capacity retention,
  and Coulombic efficiency, and honest missing-data/missing-cycle handling
  without requiring jsonschema. Not for fabricating missing measurements,
  altering configured formulas, or unsupported proprietary binary formats.
---

# S02｜电池充放电与循环性能作图

## Scope and boundaries

This Skill guides generation of publication-quality, data-traceable battery
charge-discharge profiles and cycling-performance figures via the standard
three-argument CLI:

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/plot_cycles.py <data.csv> <req.json> <out_dir>
```

Runtime requirements: Python 3.10+ and `matplotlib` only. `jsonschema` is
**not** required (`_contract.py` uses `jsonschema` if present and falls back
automatically to a pure-stdlib JSON-Schema validator). Output directory
`<out_dir>` may be new, empty, or already populated with unrelated files; target
artifacts (`figure.svg`, `result.json`, and optional `figure.png`) are written
atomically via temp-file + `os.replace`.

What this Skill covers:
- Flexible real organizer `requirements.json` files (tolerant of unknown
  metadata keys, logged transparently in `ignored_keys`) AND explicit
  `schema_version: "battery-cycles/1"` adapters.
- Chinese and English battery cycler CSV column names, step tokens, and
  embedded header units (`mAh`, `Ah`, `uAh`/`µAh`, `C`, `mAh/g`, `mAh g-1`,
  `Ah/kg`, `V`, `mV`, `mA`, `A`).
- Exact 50-digit `Decimal` computation of specific capacity (`mAh/g`), capacity
  retention against the configured baseline cycle, and Coulombic efficiency
  under the configured numerator/denominator and ratio/percent definition.
- Honest missing-data handling: never interpolates, smooths, integrates
  current, or substitutes another retention baseline; breaks curves across
  missing cycles and missing endpoints and records every gap in `issues`.

What this Skill explicitly does **not** do:
- Fabricate, interpolate, or extrapolate missing cycles, missing half-cycles,
  or missing measurements.
- Silently change the configured retention baseline cycle, capacity type, or
  Coulombic efficiency formula (`discharge/charge` vs `charge/discharge`).
- Claim compatibility with undocumented binary cycler formats.

## Workflow

### Step 1: Inspect inputs, units, and formulas (read-only)

1. Read `<req.json>`, inspect the header and sample rows of `<data.csv>`, and
   read `/input/case.json` + `task.md` (if present) for `case_id` and
   `output_contract`. Keep all source files read-only.
2. Verify the six core scientific specifications from `<req.json>` and CSV:
   - **Active mass & unit**: aliases `active_mass`, `active_mass_mg`,
     `mass_mg`, `mass_g`, `active_material_mass`, `mass_unit`, or
     `{"value": ..., "unit": ...}` (`g`, `mg`, `ug`/`µg`).
   - **Target cycles (voltage profiles)**: aliases `target_cycles`, `cycles`,
     `selected_cycles`, `plot_cycles`, `charge_discharge_cycles`.
   - **Retention baseline cycle**: aliases `retention_base_cycle`,
     `retention_baseline`, `baseline_cycle`, `reference_cycle`.
   - **Capacity type**: aliases `capacity_type` (`discharge`, `charge`,
     `specific_discharge`, `specific_charge`, `both`, or Chinese equivalents).
   - **Coulombic efficiency definition**: aliases `ce_definition`,
     `coulombic_efficiency_definition` (`discharge/charge` vs
     `charge/discharge`, `%` vs `fraction`). Values > 100% are never clipped.
   - **Figure width**: aliases `figure_width_mm`, `width_mm`, `width_cm`,
     `width_in`, `fig_width`.
3. Verify CSV column mapping and unit algebra:
   - Supported Chinese/English columns: `Cycle`/`Cycle_Index`/`循环`/`圈数`,
     `Step`/`Step_Type`/`State`/`Mode`/`工步`/`状态`, `Voltage`/`V`/`Potential`/
     `电压`, `Current`/`I`/`电流`, `Capacity`/`Cap`/`Charge_Capacity`/
     `Discharge_Capacity`/`Specific_Capacity`/`容量`/`比容量`/`充电容量`/
     `放电容量`, `Time`/`Test_Time`/`时间`.
   - Confirm whether recorded capacity is absolute (`mAh`, `Ah`, `uAh`, `C`,
     divided by active mass in `g` to obtain `mAh/g`) or already mass-specific
     (`mAh/g`, `mAh g-1`, `Ah/kg`, **never** divided by mass a second time).
   - Confirm capacity counter semantics: per-step reset (`phase_counter`),
     cumulative run counter (`run_counter`), explicit increments
     (`incremental`), or CC+CV multi-segment reset (`segment_merge: "sum"`).

### Step 2: Run `plot_cycles.py`

Run directly with the three positional arguments (zero bytecode):

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/plot_cycles.py <data.csv> <req.json> <out_dir>
```

What `plot_cycles.py` performs deterministically:
1. Detects config mode:
   - **Flexible `requirements.json` mode** (default for organizer JSONs):
     normalizes aliases, collects unknown keys into `ignored_keys`, detects CSV
     encoding/delimiter/columns/units/step tokens/signs/counter resets, and
     validates all scientific invariants.
   - **Structured `battery-cycles/1` mode**: uses explicit column/step/contract
     bindings (`references/CONFIG.md` and `references/CONTRACT.md`) and
     validates `result.json` against the inline JSON Schema (via `jsonschema`
     if installed, or pure-stdlib fallback).
2. Computes exact `Decimal` (50-digit precision) per-segment curves and
   per-cycle capacity, retention, and CE ledgers with strict row conservation
   (`included_rows + excluded_rows == row_count`).
3. Renders editable vector `figure.svg` (and optional `figure.png` when
   `png_preview: true` is set) at the exact configured physical width:
   - Separate panels for voltage–specific capacity (`curves`), cycle capacity
     (`capacity`), capacity retention (`retention`), and Coulombic efficiency
     (`efficiency`) — no misleading dual-Y distortion.
   - Line breaks (`NaN`) inserted across missing integer cycles and missing
     voltage/capacity endpoints — never interpolating across gaps.
   - Measures legend, axis labels, and title extents with Agg renderer to
     prevent clipping or legend-data overlap, and embeds the full row/metric
     ledger in SVG `<metadata>`.
4. Verifies input SHA-256 hashes remained unchanged, atomically publishes
   `<out_dir>/figure.svg` and `<out_dir>/result.json`, and exits `rc=0`.

### Step 3: Verify calculations, figure, and runtime contract

1. Read `<out_dir>/result.json`:
   - Confirm `status == "completed"`, check `case_status` (`"completed"` or
     `"partial"` if missing data/cycles exist), `parse_status`, `ignored_keys`,
     `missing_cycles`, and `issues`.
   - Spot-check 2–3 cycles from `metrics` against raw CSV numbers:
     - `specific_capacity (mAh/g) = capacity_mAh / mass_g`
     - `retention (%) = cap_cycle / cap_baseline * 100`
     - `CE (%) = cap_numerator / cap_denominator * 100`
   - Confirm `case_id` and `output_contract` fields match `/input/case.json`
     when present; if the platform requires extra schema keys, adapt
     `result.json` atomically without altering calculated values.
2. Inspect `<out_dir>/figure.svg` (and optional PNG preview if generated):
   - Confirm physical width matches `<req.json>`, editable text is preserved,
     units match headers/config, legends do not obscure curves, and missing
     cycles appear as honest gaps.

### Step 4: Adapting non-standard cases

If a CSV uses unusual non-standard step tokens, decimal commas, formation
stages, technical replicates, or a custom inline `output_contract` schema:
- Write an explicit `battery-cycles/1` adapter JSON in scratch (see
  [references/CONFIG.md](references/CONFIG.md) and
  [references/CONTRACT.md](references/CONTRACT.md)) and pass it as `<req.json>`
  to `plot_cycles.py`.
- Keep all source files untouched; never invent data or drop replicates.

## Validation

Run the synthetic test suite (works locally WITHOUT `jsonschema` installed):

```sh
PYTHONDONTWRITEBYTECODE=1 python -u -B tests/test_cycles.py
```

Runtime completion checklist:
- [ ] Charge, discharge, and rest/ignore steps correctly separated.
- [ ] Active mass and capacity/voltage header units converted accurately (no
      double mass division for specific capacity).
- [ ] Retention baseline cycle, capacity type, and CE numerator/denominator
      strictly match `<req.json>`.
- [ ] Missing cycles / missing half-cycles produce `null` metrics and broken
      lines (zero fabrication/interpolation).
- [ ] `figure.svg` matches configured physical width, passes label/legend
      bounds, and embeds editable text + source ledger metadata.
- [ ] `result.json` written atomically with truthful status and preserved
      `ignored_keys`/`missing_cycles`; source CSV/JSON hashes unchanged.

## Failure modes / 降级

| Condition | Action |
|---|---|
| `jsonschema` not installed | Automatically uses pure-stdlib JSON-Schema validator in `_contract.py`; zero external schema package needed. |
| Unknown/extra keys in `requirements.json` | Accepted cleanly and recorded in `ignored_keys`; never crashes on organizer metadata fields. |
| `<out_dir>` already exists or is non-empty | Allowed safely via atomic temp + `os.replace` for `figure.svg` and `result.json`; unrelated files remain untouched. |
| Missing cycle(s), missing target cycle, missing half-cycle, or zero baseline/denominator | Record explicit `issues` / `missing_cycles`, set undefined metrics to `null`, break plotted lines with `NaN`, and never substitute another baseline or interpolate. |
| Unrecognized step tokens or ambiguous multi-column layout | Do not guess; inspect unique CSV step tokens and supply an explicit `battery-cycles/1` adapter JSON in scratch. |
| Requested font missing CJK glyphs or text exceeds canvas width | In flexible mode, auto-selects installed CJK font when needed; genuinely unfittable titles/widths still block honestly rather than clipping silently. |
| Tight runtime budget (<180 s) | Run `plot_cycles.py` directly first, verify numeric spot-checks and `result.json` contract compliance, then inspect rendered figure. |
