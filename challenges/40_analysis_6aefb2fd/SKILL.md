---
name: auditable-multistep-scientific-analysis
description: Orchestrate a supplied scientific-data workflow from schema inspection through cleaning, statistical analysis, visualization and report with stage-specific provenance, validation, and recovery. Use for bounded multistep data analysis; not for unrequested research design, unsupported scientific inference, or silent source mutation.
---

# Auditable multistep scientific data analysis

## Purpose and boundaries

Coordinate only the steps required by the actual question, dataset, and tool environment. Treat every stage as an explicit transformation whose inputs, outputs, rules, validation, and failure state are recorded. A later stage must consume a verified upstream artifact, not an unstated intermediate. Keep scientific interpretation narrower than the measured data and study design permit.

Do not fabricate data, metadata, tool results, units, missing values, or successful operations. Do not do publication-style prose editing, causal claims unsupported by design, sample-size planning, database administration, or unrelated analyses unless expressly asked. Do not overwrite source files. If making charts, follow the environment's design and accessibility requirements and use the plotting backend specified by the task.

## Runtime contract

1. Read `/input/case.json`, `/input/task.md`, and every supplied file/database/data dictionary, task workorder, source note, tool spec, and output schema. Preserve the actual `case_id` and the complete `output_contract` (all nested keys, types, enums, required strings, paths, artifacts). Actual inputs supersede generic labels and old baselines; do not substitute another version.
2. Work under `/app/work`. After full inventory and schema extraction, save an honest partial output under `/app/output` in the actual contract shape. Update incrementally; write final `/app/output/result.json` only if compatible with that contract. Keep original case identifiers and any required evidence artifacts. Never invent a local schema or silently normalize the official one.
3. Record file/table path, source and version, permitted access, row grain/key, observed rows/columns, dictionary mapping, units, missing-value semantics, software/tool version, and errors. Treat inputs as read-only. For SQLite, open read-only where possible and never modify database state. No cross-case reuse.
4. Use only authorized tools/packages and task-approved dependencies. Capture exact commands, SQL/query parameters, random seeds, dependency versions, and stdout/stderr or structured failure details. Never expose credentials or access outside the allowed input/output roots.

## Workflow

### 1. Build a stage plan with dependencies

Translate the request into requested outputs and a directed stage graph, selecting only relevant steps from:

`inventory/schema → parse/field mapping → quality checks → authorized cleaning → analysis → visualization → report/export → independent validation`.

For each stage define: input artifact/version, operation/rule, expected output, validation check, failure response, and dependent stages. Stop downstream work when a required upstream artifact fails validation; do not pass partial or stale artifacts as if complete. Parallelize only independent read-only checks. State unrequested stages as not run rather than filling them with generic defaults.

### 2. Inspect schema and reconcile inputs

Read the data dictionary and case workorder before interpreting columns. Verify table names, record grain, primary keys, units, types, codebooks, missing/sentinel definitions, aggregation status, known injected storage/encoding issues, and whether source data are raw, derived, or already aggregated. Compare the actual files with the specified inventory and report absent, extra, duplicate, unreadable, or version-mismatched inputs.

For aggregate tables, analyze only the reported aggregates and their documented uncertainty; do not infer individual observations, population distributions, sample size, or perform tests requiring raw records unless the data explicitly support them. A published aggregate transcription is not a raw experiment.

### 3. Clean only by explicit workorder and field rules

Preserve original field/value and a reversible mapping for every changed row/cell. Apply only explicit data-dictionary or task-workorder corrections: encoding repair, canonicalized tokens, type conversion, specified unit conversion, or QC-bound handling. For every action record source row/key, original value, corrected value, rule ID, and reason. If a value is outside a documented QC range, follow the explicit retain/flag/exclude rule; do not invent winsorization or imputation. Missing, censored, invalid, not-measured, and true zero remain distinct unless the case expressly defines otherwise.

Do not infer population statistics or impute missing/invalid source values when the task forbids it. Never silently drop duplicates. If two records conflict and no rule resolves them, preserve both and flag for human review. Write cleaned outputs only to a separate authorized directory; keep the original source unchanged.

### 4. Analyze only after cleaning passes its checks

Define the analysis population, denominators, unit, and estimand. For statistical tests, models, or effect estimates, require an identified design and data grain that supports them. If the input is aggregate or lacks sample-level data, restrict to supported descriptive comparisons and show the limitations. Choose summaries/models based on scale, dependence, and task requirements; report assumptions and diagnostics. Distinguish descriptive, associational, and causal conclusions.

Verify every derived value against its source fields and formula. Report counts and units, not just a conclusion. If the case requests cleaning only, do not add inferential tests or scientific interpretation.

### 5. Visualize when asked and when appropriate

Choose chart form based on the data question; preserve values, categories, axis meaning, units, denominators, and uncertainty. Do not introduce a graph type or extra series not warranted by the data. Provide direct labels/table view when needed for accessibility; avoid dual axes and misleading scales. Validate palette and contrast if categorical colors are used. Render the requested chart and inspect the final output at actual size; generated code alone does not constitute visual QA.

### 6. Generate the report from validated outputs

Populate reports only from validated stage artifacts. Every number in prose/table/figure must have one source result and formula; maintain one canonical results object or equivalent to prevent drift. Cite stage IDs and source locators. Include what was corrected, what remained unchanged/flagged, denominators, units, uncertainty, limitations, and failed/not-run stages. If a requested chart/report cannot be rendered, mark it not produced and explain.

### 7. Recover and validate end-to-end

On a stage failure, preserve the last valid artifact, error, and failure context; retry only if safe/idempotent and authorized. A retry must not duplicate writes or alter the source. Resume from the earliest failed or stale dependent stage, revalidate downstream outputs, and log changed artifacts. Distinguish parse, computation, artifact-render, and case-completion status.

Before finalizing:

- reconcile every supplied file/table and record count;
- validate schema, units, primary keys, and dictionary semantics;
- verify every changed cell has an explicit rule and a source-to-output mapping;
- compare source hashes before/after where possible to confirm inputs were not altered;
- recompute key statistics/report numbers independently or by a second path;
- confirm chart values/labels match the validated table and inspect rendered output if requested;
- validate every output-contract key/type/enum and report all unchecked or failed steps.

## Minimal use example (synthetic only)

**Input:** A synthetic data dictionary marks `-999` as “not measured”; the workorder explicitly asks only to count and flag it, not impute. The dataset has a `value` column and an unknown `unit` field.

**Call:** “Inspect schema and workorder, inventory all rows, flag the documented sentinel without replacing it, analyze only the stated summary, and return the actual contract-shaped result.”

**Illustrative result:** “The synthetic sentinel count is reported separately; source values remain unchanged and no imputation occurred. Unit is not supplied, so no cross-unit interpretation is made. Statistical modeling and charts were not requested and were not run.” This is a workflow illustration, not actual case data or expected output.

## Validation checklist

- Actual input version and full output contract are read and preserved.
- Stage dependencies, artifacts, errors, and restart point are explicit.
- Cleaning actions are workorder-backed and reversible; inputs remain unchanged.
- Statistical methods fit the observed grain/design; aggregated data are not treated as raw observations.
- Figures/reports use validated outputs and values reconcile across artifacts.
- Failed, skipped, and not-requested steps are distinct; no fabricated benchmark or tool result appears.

## Failure modes

| Situation | Required handling |
|---|---|
| Actual inputs differ from expected/legacy baseline | Inventory the mismatch and use only actual files; do not remap old data as current. |
| Dictionary/workorder missing or contradictory | Do not guess field meaning; preserve raw values and request clarification or return partial. |
| Parse/schema/SQL error | Record tool, query, and error; preserve last valid artifact and stop dependent stages. |
| Cleaning rule absent | Do not impute, normalize, or remove observations by intuition; flag and seek human decision. |
| Aggregate data but raw-level inference requested | Explain incompatibility and provide only defensible descriptive analysis if permitted. |
| Stage output malformed or unvalidated | Do not consume it downstream; recover from last known valid stage. |
| Runtime budget or tool failure | Save partial output early, report exact finished/unfinished stages, and resume only from a validated checkpoint. |

## Scope limits

A reproducible pipeline does not establish that the research design is valid or that the scientific conclusion is true. Statistical and visualization checks cover only supplied data and inspected outputs. Human domain review remains necessary for ambiguous field semantics, QC exceptions, causal interpretation, and consequential decisions.
