---
name: s04-biological-replicate-plot
description: >-
  Use for S04 biological experiments with raw replicate CSV and an explicit design,
  to aggregate technical repeats by biological sample, apply declared pairing and
  linear/log10 SD/SEM/CI rules, and produce SVG, 600-dpi PNG, English caption and
  runtime evidence. Not for inferring undocumented design/schema, significance
  tests, p values, imputation, or general charting outside this S04 task.
---

# S04 Biological Replicates and Error Bars

Deterministic Python tool for sample counting, declared uncertainty and plot generation. Read this file, `INTERFACE.md`, and `RUNTIME.md` before acting. Do not infer column roles, aggregation rules, groups, units, pairing, invalid-data policies, error type, or transform from values or filenames.

## Harbor runtime contract

1. First inspect `/input/case.json`, `/input/task.md`, the complete `/input` file listing, and every referenced input/resource. Read the complete actual `output_contract`: filenames, JSON keys/types/enums, and status vocabulary. Record `case_id`, task, input/resource paths, and SHA-256 where available. Do not replace unknown contract values with guessed defaults.
2. Read the original `design.json` completely. Translate its explicit statements into `s04/v1` exactly as in `INTERFACE.md`. Preserve its full parsed content and source SHA-256 in the sidecar adapter; add a mapping for every normalized top-level decision. Keep original names/values intact in mappings and explain each interpretation. If any necessary rule is ambiguous, absent, contradictory, or unsupported, report the exact unsupported decision; do not make a statistical choice.
3. Provide a raw CSV whose headers and string-valued group keys exactly match the normalized mapping. Run `PYTHONDONTWRITEBYTECODE=1 python -u -B make_plot.py <raw.csv> <design.json> <output-directory>`. For a non-normalized original design, place `<design.json>.adapter.json` beside the original design. Use a new empty output directory. Never run against or write into the submission package.
4. Read the generated local `result.json`, `numerical_pool.json`, caption and verify each declared output. Map these facts into the *actual* Harbor `output_contract` without deleting/relabeling required fields. Retain original case/task/input/resource/output_contract. Add per-item validation status/evidence, failures and a truthful change ledger. Platform contract mapping is the runtime agent's explicit job: the included script intentionally marks platform schema unknown and does not claim compatibility with an unavailable official schema.
5. If the actual contract requires artifacts beyond this tool's outputs, the runtime agent must create and validate them against that contract. `RUNTIME.md` defines the optional explicit runtime adapter for the actual contract: case id and output_contract are selected from the real case with explicit pointers, every input/resource is inventoried, the final `result.json` is projected from the actual contract and schema-validated. Keep `run_report.json` as local evidence. If this adapter is absent, `result.json` is an explicitly local report and not official-schema compatible; if a runtime adapter is present but invalid, never substitute local JSON as the official `result.json`. Do not state a contract pass unless exact required files and schema were checked. Do not add significance tests or p values.

## Workflow

- Confirm design, CSV, and the actual task contract. Select Python only; use existing Python/matplotlib (and scipy only for Student-t CIs). Do not auto-install dependencies.
- Convert the design only to `s04/v1` using a hash-bound explicit adapter. The normalized design fully declares columns, ordered groups, independent and technical identity columns, pairing blocks, scale, technical reducer, error method, invalid-row policy, measure/unit/title. Unsupported keys fail loudly.
- The script aggregates individual measurements to biological units after the requested transform; applies complete-pair exclusion within each declared block; computes n from included biological units; then computes the declared mean/spread/interval. Linear uses original units. log10 transforms each valid measurement first, aggregates technical repeats and biological summaries in log space, then back-transforms center and endpoints.
- A single in-memory pool powers plotted observations, paired lines, centers, error bars, n labels, caption and `numerical_pool.json`. The pool contains raw and transformed measurement evidence, row indices, biological IDs, group/pair keys, sample summaries, exclusions, n and formula. It is also the audit trail for every number.
- Output is actual `figure.svg`, 600-dpi `figure.png`, `caption.txt`, `numerical_pool.json`, local `run_report.json`, and run-time `result.json`. With an explicit runtime adapter, result.json follows the supplied actual contract and schema; without one it is a clearly labeled local report. The package itself contains no result artifacts.

## Validation

Read `result.json` and test each item against evidence rather than trusting a status string. Check SHA-256 and adapter mapping, unique identities, exact declared groups, measurements/exclusion reasons, n equals the plotted biological-sample count, pair completeness, group summaries against pool formulas, all point/line/error endpoints exist in the plot, and caption definitions/counts agree with pool. For log10 inspect transformed values and back-transforms; values <= 0 are invalid. `n < 2` means sample SD, SEM and CI are undefined; do not draw an error bar. `n = 0` has no center. No pseudocount or imputation is allowed. On failure report `parse_status`, `case_status`, precise failing check and actual evidence. A local completed render is not proof of official schema conformance or visual inspection.

## Failure modes

- Missing/mismatched hash-bound adapter or unsupported field: blocked until the original design can be mapped; keep all original fields, add explicit mappings, rerun.
- Missing dependency: fail with exact dependency; do not install or switch backends.
- Output directory nonempty: use a new empty directory, never overwrite or mix artifacts.
- Invalid measurement: apply only the design's `exclude_row` or `reject` policy; log10 additionally rejects zero/negative values. If a sample has zero valid measurements it cannot enter analysis; if a pair member is unavailable the entire declared block pair is dropped.
- Missing official contract or viewer: mark contract/visual QA unknown or not run; do not fabricate pass, score, or improvement. Deliver valid local outputs when design is supported.
- No usable biological samples, unrepresentable statistic, malformed CSV or ambiguous identity: fail and report exact evidence; do not trim points to improve appearance.
