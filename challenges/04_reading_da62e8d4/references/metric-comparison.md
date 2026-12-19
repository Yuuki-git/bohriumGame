# Scalar metric comparison helper

`scripts/compare_metrics.py` performs a deterministic arithmetic check on actual values supplied by the caller. It does not run a candidate method; it does not validate source documents, anchors, dates, commits, data lineage, comparability, or whether values were genuinely measured. Use it only after checking those facts independently. Keep the comparison input in the case work area, not in this Skill package.

## Input contract

Pass one UTF-8 JSON document to the script. Required fields:

| Field | Type and rule |
|---|---|
| `case_id` | Non-empty string identifying the actual case or explicitly synthetic self-test. |
| `method_ids` | Array of exactly two distinct, non-empty strings. They identify the two supplied candidates, not methods chosen by this helper. |
| `tolerance_plan` | Object containing `declared_before_run: true`, a non-empty `declared_at`, a non-empty `evidence` (for example a path/hash of the frozen record), and `metrics`. These are caller assertions; the helper cannot authenticate them. |
| `tolerance_plan.metrics` | Object keyed by metric ID. Each value has finite, non-negative `abs_tolerance` and `rel_tolerance`. Absolute tolerance uses the metric's unit; relative tolerance is dimensionless. |
| `reference_metrics` | Object with the same metric IDs. Each value has finite numeric `value`, non-empty `unit`, and non-empty `source_anchor`. |
| `observations` | Object keyed by both method IDs. Each method has a finite numeric value for every metric. Boolean, NaN, infinity, missing metrics, or extra/missing method records are rejected. |

A structurally complete input has this shape (field labels only; it is not a case result or candidate record):

```text
{
  "case_id": "...",
  "method_ids": ["...", "..."],
  "tolerance_plan": {
    "declared_before_run": true,
    "declared_at": "...",
    "evidence": "...",
    "metrics": {
      "<metric_id>": {"abs_tolerance": <number>, "rel_tolerance": <number>}
    }
  },
  "reference_metrics": {
    "<metric_id>": {"value": <number>, "unit": "...", "source_anchor": "..."}
  },
  "observations": {
    "<method_id_1>": {"<metric_id>": <number>},
    "<method_id_2>": {"<metric_id>": <number>}
  }
}
```

Do not copy the schematic ellipses into a runnable file. Do not add a metric or tolerance merely to make the input complete. If the case has no comparable reference or cannot justify an a priori tolerance, do not use this helper to manufacture a pass/fail; report `not_assessable` in the actual case record instead.

## Rule and output

For each method and metric, the helper reports the reference, observation, unit, signed difference (`observation - reference`), absolute difference, allowed error (`abs_tolerance + rel_tolerance * abs(reference)`), and `within_predeclared_tolerance` or `outside_predeclared_tolerance`. The boundary is inclusive. `all_methods_within_tolerance` is true only when every supplied comparison is within its declared threshold. Out-of-tolerance values are a valid comparison result, not a script error. Invalid input is written to stderr and exits non-zero.

The JSON output is a computational audit of the supplied numbers, not an experimental report. It repeats the case/method labels and states that source and pre-registration claims were not independently verified. Retain raw outputs and execution evidence separately. The script uses only Python's standard library and does not write files or generate bytecode when invoked with the required `PYTHONDONTWRITEBYTECODE=1 python -u -B ...` form.
