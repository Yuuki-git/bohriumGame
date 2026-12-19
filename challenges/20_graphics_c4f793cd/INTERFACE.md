# Normalized adapter interface `s04/v1`

The upstream task specifies design semantics but publishes no field-level design schema. This tool deliberately does not guess one. Runtime agent reads the complete source JSON and authors a sibling `<design.json>.adapter.json` containing the following explicit normalized object. The adapter is bound to the exact source bytes by SHA-256 and retains the full parsed original JSON, all source paths and interpretation notes.

```json
{
  "interface": "s04-adapter/v1",
  "source_sha256": "sha256 of exact design.json bytes",
  "normalized": {
    "interface": "s04/v1",
    "columns": {
      "group": ["condition"],
      "sample": ["biological_id"],
      "technical": ["technical_id"],
      "pair": [],
      "value": "measurement"
    },
    "groups": [
      {"id": "control", "values": ["control"], "label": "Control"},
      {"id": "treated", "values": ["treated"], "label": "Treated"}
    ],
    "pairing": {"enabled": false, "blocks": []},
    "scale": "linear",
    "technical_aggregate": "mean",
    "error": {"type": "SEM"},
    "invalid": {"measurement": "exclude_row", "identity": "reject"},
    "measure": "Response",
    "unit": "a.u.",
    "title": "Response by condition"
  },
  "mappings": [
    {"target": "interface", "sources": ["/design_version"], "interpretation": "..."},
    {"target": "columns", "sources": ["/sample_structure", "/measure_column"], "interpretation": "..."},
    {"target": "groups", "sources": ["/conditions"], "interpretation": "..."},
    {"target": "pairing", "sources": ["/matching"], "interpretation": "..."},
    {"target": "scale", "sources": ["/analysis_scale"], "interpretation": "..."},
    {"target": "technical_aggregate", "sources": ["/technical_rule"], "interpretation": "..."},
    {"target": "error", "sources": ["/error_rule"], "interpretation": "..."},
    {"target": "invalid", "sources": ["/invalid_values"], "interpretation": "..."},
    {"target": "measure", "sources": ["/measure"], "interpretation": "..."},
    {"target": "unit", "sources": ["/unit"], "interpretation": "..."},
    {"target": "title", "sources": ["/title"], "interpretation": "..."}
  ],
  "rationale": "Explicit mapping from source statements; no rules inferred."
}
```

The example shows shape only; quoted names and source paths are illustrative and must not be copied as interpretations of an unseen design. JSON Pointer paths in mappings must resolve against the original design. Every normalized top-level decision except the fixed `interface` needs at least one explicit mapping; mappings include the `interface` decision too. The tool preserves source JSON and its hash in run evidence.

## Field semantics and validation

- `columns.group`, `.sample`, `.technical`, and `.pair` are lists of CSV headers. A list supports composite IDs; all fields are interpreted as exact strings. `columns.value` is one header. Technical identity must uniquely identify each measurement row within a biological sample and condition. Each biological sample is one independent unit within a group. A sample key cannot map to more than one pair key.
- `groups` is the declared plotting order. Each group's `values` is an exact string tuple matching the group-column tuple; ids and tuples must be unique. No undeclared rows are accepted.
- Unpaired designs require empty pair columns and blocks. Paired designs require explicit pair columns and blocks partitioning groups. Each block is a set/list of >=2 conditions. One biological unit at most per pair and condition. Missing member or zero valid observations excludes the entire pair in that block; pair exclusion evidence identifies missing groups and otherwise valid rows. No cross-block matching.
- `scale` is `linear` or `log10`; `technical_aggregate` is `mean` or `median`. For log10, every valid raw measurement is transformed first, then technical aggregate and biological summary are computed on that scale. `mean` produces technical geometric mean and biological geometric mean after inverse transform. Median is median in log space and back-transformed.
- `error` is exactly `{"type":"SD"}`, `{"type":"SEM"}`, `{"type":"none"}`, or explicit `{"type":"CI","method":"t"|"normal","level":number}`. SD is sample SD (n-1). SEM=sample SD/sqrt(n). CI is two-sided mean +/- quantile * SEM with explicit level and distribution; Student-t requires already installed SciPy. Error is computed on analysis scale and each endpoint is inverse-transformed separately for log10. No tests/p-values.
- `invalid.measurement` and `.identity` must be explicitly `exclude_row` or `reject`. Missing/invalid values, nonfinite numbers, and log10 zero/negative values follow these policies. If all measurements of a biological sample are excluded, that sample is unavailable and is removed; if paired, the whole pair is removed. Exclusions are recorded. No imputation or pseudocount.
- n<2: sample SD/SEM/CI undefined; no bar. n=0: no center. `unit` may be empty only for dimensionless measure. Numeric overflow/back-transform failure is reported, not clamped.

## Runtime outputs and local result shape

Run: `PYTHONDONTWRITEBYTECODE=1 python -u -B make_plot.py <raw.csv> <design.json> <empty-output-dir>`.

Outputs: `figure.svg` (editable SVG text), `figure.png` (600 dpi), `caption.txt` (English), `numerical_pool.json` (all numeric provenance), `result.json` (local execution evidence). All plotting elements and caption facts come from the same analyzed pool; the pool reports each raw observation, its transformed value and source CSV row, biological ID, paired ID, inclusion/exclusion, summary, n and formula. Output dir must not contain files; the tool refuses overwrite.

The `result.json` local fields deliberately include `case_id: null` and `output_contract.platform_contract: null` when unavailable. It reports true local parse/case status, outputs, input hashes, adapter evidence, checks, failures/exclusions and change ledger. This is **not** the official Harbor result schema. The runtime agent must preserve `/input/case.json`'s exact case id and output contract structure, map all required keys and status enums, and validate them. A local completed run means only this supported S04 calculation/render succeeded; it does not claim official contract conformance or viewer-based visual QA.
