# Configuration modes: Flexible `requirements.json` and Explicit `battery-cycles/1`

`plot_cycles.py <data.csv> <req.json> <out_dir>` supports two configuration modes:

1. **Flexible organizer `requirements.json` mode (default when `schema_version` is absent)**:
   - Accepts common aliases without rejecting extra organizer metadata keys (unconsumed keys are recorded in `ignored_keys`):
     - Active mass & unit: `active_mass`, `active_mass_mg`, `mass_mg`, `mass_g`, `active_mass_g`, `active_material_mass`, `mass_unit`, or `{"value": ..., "unit": ...}` (`g`, `mg`, `ug`/`µg`).
     - Target cycles: `target_cycles`, `cycles`, `selected_cycles`, `plot_cycles`, `charge_discharge_cycles`.
     - Retention baseline cycle: `retention_base_cycle`, `retention_baseline`, `baseline_cycle`, `reference_cycle`.
     - Capacity type: `capacity_type` (`discharge`, `charge`, `specific_discharge`, `specific_charge`, `both`, or Chinese equivalents).
     - Coulombic efficiency definition: `ce_definition`, `coulombic_efficiency_definition` (`discharge/charge` vs `charge/discharge`, `%` vs `fraction`).
     - Figure width: `figure_width_mm`, `width_mm`, `width_cm`, `width_in`, `fig_width`.
   - Auto-matches Chinese & English cycler CSV headers (`Cycle`/`Cycle_Index`/`循环`/`圈数`, `Step`/`Step_Type`/`State`/`Mode`/`工步`/`状态`, `Voltage`/`V`/`Potential`/`电压`, `Current`/`I`/`电流`, `Capacity`/`Cap`/`Charge_Capacity`/`Discharge_Capacity`/`Specific_Capacity`/`容量`/`比容量`/`充电容量`/`放电容量`, `Time`/`Test_Time`/`时间`) and converts embedded header units (`mAh`, `Ah`, `uAh`/`µAh`, `C`, `mAh/g`, `mAh g-1`, `Ah/kg`, `V`, `mV`).
   - Detects integer cycle gaps and missing half-cycles honestly (`missing_cycles`, `issues`, `null` metrics, `NaN` line breaks).

2. **Explicit adapter mode (`schema_version: "battery-cycles/1"`)**:
   - Used when strict explicit column/step/stage/contract bindings are required. Extra keys are recorded in `ignored_keys` rather than crashing; duplicate JSON keys, non-finite values, ambiguous units, and unavailable resources remain blocked.

## Top-level keys (all required)

| Key | Meaning |
|---|---|
| `schema_version` | Exactly `battery-cycles/1`. |
| `csv` | `encoding` (`utf-8` / `utf-8-sig`), one-character `delimiter`, decimal mark (`.` / `,`, different from delimiter), exact string `missing` tokens, explicit Boolean `trim`. No thousands separator inference. |
| `columns` | Exact CSV header strings for integer `cycle` ID, `step`, and `voltage: {column, unit: V|mV}`. Optional `series`, `stage`, `segment`, `complete`, and `sequence` column names must be explicit strings or `null`. Exactly one capacity layout: `capacity: {column, unit}` or `charge_capacity` and `discharge_capacity`, each with exact column and unit. |
| `identity` | `kind`: `single_cell`, `independent_cells`, or `technical_replicates`; explicit `single_series` string only for a single cell; `no_hidden_replicates: true` is a required author attestation. Repeats stay separate series. |
| `steps` | Exact, disjoint CSV token lists under `charge`, `discharge`, and `ignore`; both scientific phases need at least one token. Every encountered token must map. |
| `stages` | `null` only when no stage column exists; otherwise exact disjoint `include` and `exclude` token lists. Unknown stage blocks. Excluded stage rows break contiguous segments. |
| `completion` | `declared_complete` with no marker column, or `column` with explicit, disjoint `complete_values` / `incomplete_values`. A marker is interpreted exactly as mapped; it does not itself establish all scientific validity. |
| `capacity` | `layout`: `shared` or `separate`; `recording`: `phase_counter`, `incremental`, or `run_counter`; explicit signs (+1/−1) per phase; exact `phase_metric`, `curve_origin`, and multi-segment policy (`sum`, `last`, `max`, `reject_multiple`). See arithmetic rules below. |
| `mass` | Positive `value` and explicit active-material unit `g`, `mg`, `ug`, or `µg`. Total electrode/coating/slurry mass is not substituted. |
| `cycles` | Explicit included integer raw IDs; integer counter mode `raw`, `offset`, or `ordinal` and ordering (`numeric` / listed `configured`); targets plus `target_space` (`raw` / `display`); phase-validity (`both_phases` / `available_phases`) and incomplete-phase policy (`omit_metrics` / `use_recorded`). At most six target cycles. No implicit cycle discovery or re-numbering. |
| `retention` | Selected phase, `baseline_raw` included integer raw ID, ratio factor/unit (`100` / `%`, or `1` / `fraction`). A baseline of zero/missing produces null. |
| `efficiency` | Explicit numerator phase, denominator phase, factor and unit using the same ratio choices. No clipped values. |
| `plot` | Explicit `width_mm` 70–300, nonempty panel list (`curves`, `capacity`, `retention`, `efficiency`), explicit capacity phases, capacity output unit, curve specific-capacity unit, voltage unit, 1–12 display significant digits, title and font family. No panel is inferred from an absent parameter. |
| `runtime` | `input_root`, exact local file paths `case`, `task`, `design`; `resources_pointer` into case; and exact `resource_bindings`. All listed input files must be UTF-8 text. Each resource binds to `paths`, a nonempty reviewer `review`, and `available: true`; a `kind: tool` declaration may explicitly bind no local paths. Unreadable/binary data resources block unless a case-specific reader is implemented. |
| `contract` | JSON Pointers into the real case: `source_pointer` is the full output-contract object; `schema_pointer` references an inline valid object JSON Schema; `figure_pointer` and `result_pointer` point to exact strings `figure.svg` and `result.json`. `fields` explicitly maps every result key to a `report` JSON Pointer (optionally with an exact enum `values` map) or to a `source_pointer` in the actual contract. External `$ref`, non-object schemas, guessed states, unbound required fields and invalid results block. |
| `adaptation` | Exact per-design-key coverage and per-scientific-section evidence record, as described above. This is a separately generated runtime adapter, not a replacement of the original design. |

## Capacity unit algebra

Supported recorded units: absolute `mAh`, `Ah`, `C`; mass-specific `mAh/g`, `Ah/kg`, `Ah/g`, `mAh/mg`, `C/g`. All values are normalized to `mAh/g` using `1 Ah = 1000 mAh`, `1 C = 1/3.6 mAh`, `1 Ah/kg = 1 mAh/g`, `1 C/g = 1/3.6 mAh/g`, and declared active mass in grams. Existing specific capacities are not divided by mass a second time. Output absolute capacity reverses the same transform. Capacity labels retain requested units; internal arithmetic uses Decimal precision 50.

- `phase_counter`: a phase instance's counter is non-decreasing. `last` uses the final record, `max` the maximum observed record; `last_minus_first` is only supported with `curve_origin: subtract_first`. `recorded` treats the raw counter as already phase-relative. These are distinct configured scientific assumptions.
- `incremental`: capacity field means explicit increments. Only `phase_metric: sum` / `curve_origin: recorded`; one missing increment makes subsequent cumulative values and the final total unknown. Never integrate current or interpolate missing increments.
- `run_counter`: only a shared, non-decreasing, absolute run counter is supported. It uses the preceding CSV record for an explicitly configured `previous_record` baseline, independent of phase. First-record/no-observation baseline is unknown, not zero. Both phase signs must match.
- Multiple segments for the same series/raw-cycle/phase are never joined blindly. With an explicit `segment` identity, `segment_merge` decides how a metric is combined; the voltage curves remain separate. Missing/duplicated/non-contiguous instance identities block.

## Source and display preservation

CSV observations are read as strings and converted to Decimal, preserving raw numeric tokens, source row, and original units in the audit ledger. Decimal display precision only formats axes; it never changes ledger values. SVG metadata includes the observed row/segment/metric ledger. Result reports retain raw/display counter maps, exact formulas, row decisions, mass, adapted design evidence, and source inventory/hashes where the real schema has corresponding bound fields. If it has no audit fields, the same ledger remains embedded in the SVG metadata. There is no result.json delivered with the reusable Skill package.

## Complete synthetic specimen and limits

A complete machine-readable specimen is built inside `tests/test_cycles.py` by `Fixture.cfg`. It includes every required nested key, explicit unused counter parameters (`offset: 0` unless offset mode, `ordinal_start: 1` unless ordinal mode), and a synthetic contract solely for testing. Its case, design, resource reviews and source pointers are fixtures, not a platform example and not admissible evidence for a new case. Do not copy its scientific values or its schema into real output. Source evidence must be replaced with actual case/design interpretation.

The bundled parser supports at most three series sharing the explicitly declared active mass and at most six target cycles. Different active masses per cell, area-specific quantities, signed bidirectional/net counters, time integration, per-cycle mass changes, private binary files or custom plot-style directives require a case-specific implementation. The input file order is the acquisition order; no sorting is performed. A sequence column, when supplied, must increase strictly within series. Unknown settings are rejected rather than ignored. Fixed bounds are not evidence of scientific validity; stage and completion identities still require original task/design proof.

Legends are measured and placed above the data region; titles, all visible glyph bounds, legend/title clearance and exact SVG physical width are validated. Cycle markers identify requested cycles while series colors remain fixed. Dense or very long labels that cannot fit the requested width are honestly blocked, not cropped or abbreviated. The optional PNG in the challenge statement is not emitted by this CLI: synthetic preview QA uses the same matplotlib Figure in temporary scratch, and the final output set remains only SVG + contract JSON.
