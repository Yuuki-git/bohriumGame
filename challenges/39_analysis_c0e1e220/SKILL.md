---
name: design-aware-statistical-analysis
description: Perform bounded descriptive and inferential analysis on supplied scientific data with data-dictionary checks, assumption/design-aware methods, effect sizes, confidence intervals, reproducible code and contract-compliant evidence. Use for statistical analysis of provided datasets; not for inventing records, study design, sample-size plans, clinical decisions, or unsupported causal claims.
---

# Design-aware statistical analysis

## Purpose and boundaries

Analyze only the supplied, authorized dataset and answer the actual research question using methods compatible with the design, variables, dependencies, and sample structure. Preserve enough provenance for a second analyst to reproduce the computation. Report estimates with uncertainty and interpret them as narrowly as the study design allows.

Do not fabricate observations, units, metadata, assignment mechanisms, or completed experiments. Do not call a convenience sample representative without a sampling frame. Do not infer causality from association or an unrandomized comparison. Do not choose a test solely because a field is numeric or p-value desired. This Skill does not replace study design, power/sample-size planning, data cleaning outside the requested scope, publication writing, clinical judgment, or policy advice.

## Runtime contract and data inventory

1. Read `/input/case.json`, `/input/task.md`, and every supplied file, table, database, data dictionary, analysis note, output rubric, and permission statement. Preserve the exact `case_id` and the full actual `output_contract`, including nested keys, types, enums, and artifact requirements. The actual case/task/dataset version is authoritative; do not assume legacy examples or challenge labels describe the supplied data.
2. Work under `/app/work`. After full inventory and contract extraction, save an honest partial output under `/app/output` in the actual contract shape, with explicit unknowns. Update it while checks run. Finalize `/app/output/result.json` only if compatible with the contract. Do not invent substitute fields/schema or fill unknown numeric results with defaults.
3. Record dataset/table path or ID, version/source as supplied, row/column counts actually observed, field names/types, unit/meaning from supplied dictionary, missing-value codes, key/grain, filters, read errors, software/tool and version. Distinguish absent/null/empty/sentinel/structural-not-applicable. Do not modify source files. Use isolated temporary copies for SQLite or other tools that might write.
4. If accessing SQLite, inspect schema/read-only first, keep the database untouched, parameterize queries, limit result volume, and record exact SQL/filters and tool version when used. Never assume a hidden table, field, or “gold” answer.
5. The environment may provide statistical Python/R tools; use only the actual available stack allowed by task/tool instructions. Preserve script, seed, package versions, command, and output. Python invocations in this package's own tests use `PYTHONDONTWRITEBYTECODE=1 python -u -B ...`.

## Workflow

### 1. Clarify target, design, and estimand

Translate the task into a specific question. Identify unit of observation, target population (if supplied), predictors/exposure, outcome, groups/comparator, timepoint, repeated/cluster structure, and intended estimand. Separate descriptive, associational, predictive, and causal aims. If key design facts are absent, state that an inferential method or causal interpretation cannot be justified and ask for clarification where possible.

Before analysis, verify the dataset grain and key; check whether rows are independent, paired, repeated, clustered, or nested using supplied metadata and visible identifiers. Do not infer randomization, blinding, sampling design, or temporal order from the outcome data alone.

### 2. Validate fields and analysis population

Apply the supplied dictionary and units. Check data types, allowed categories, duplicate keys, sentinel codes, missingness, impossible ranges only when the domain bounds are supplied, and relevant denominators. Preserve an explicit analysis-flow ledger: input rows → exclusions/filters → records with missing required fields → final analysis count, with reasons and source row identifiers where permitted.

Do not silently drop duplicates, impute values, convert units, winsorize, or remove outliers. If the case requests these actions, define each rule before applying it, preserve original values, report counts and sensitivity implications, and retain a reversible mapping. Otherwise describe data-quality issues without changing the source. A statistical outlier is not automatically an invalid observation.

### 3. Summarize before testing

Report counts and missingness by relevant group, units, and outcome scale. For approximately symmetric continuous data, consider mean and SD; for skewed/ordinal data, median and IQR; for categorical data, counts/denominators and proportions with an appropriate interval if requested. Show actual denominators and avoid presenting percentages without them. Respect clustering or repeated observations; do not treat measurements as independent rows when the design says otherwise.

Visual summaries may help diagnose distributions or data issues. If making a chart, use the required design system and accessibility/visualization rules; if no plot is required, avoid extra charts. Never allow a plot or test to alter the analysis population silently.

### 4. Select and run methods based on design and assumptions

Choose a method from the research question, outcome scale, number of groups, paired/independent structure, sample sizes, distribution/variance behavior, missingness, and clustering. Before a parametric model/test, inspect the relevant residual/distribution and variance conditions; distinguish diagnostics from proof of assumptions. For small samples, report limited diagnostic power. If assumptions fail or evidence is insufficient, select a design-appropriate robust/nonparametric/exact method or report descriptive estimates without unsupported inference.

When comparing groups, state the method, comparison, alternative/hypothesis if requested, sidedness, alpha only when supplied or explicitly chosen as an analysis convention, multiplicity handling, and missing-data handling. Use one prespecified primary analysis where the task allows; do not try many methods and report only a favorable result. Adjust multiple comparisons only when applicable and state the family and correction. For repeated/clustered data, use a compatible model or keep descriptive. Do not turn a non-significant result into evidence of equivalence or no effect.

### 5. Report estimates, effect sizes, intervals, and meaning

For each requested estimate, provide scale/units, direction, denominator/sample size, effect size matched to design, and confidence interval level/method. Align interval and test/model assumptions; explain if an interval is approximate, bootstrap-based, or not estimable. A p-value is not effect magnitude, probability the null is true, or proof of practical importance. Interpret statistical and practical relevance separately and remain within the supported population, conditions, and design.

If model estimates are requested, report formula/terms, reference categories, link/distribution, standard-error/CI method, convergence/diagnostics, and packages/versions as allowed. Do not present a fitted model as causal absent suitable identification assumptions and design evidence.

### 6. Handle conflicts, failures, and uncertainty

Keep separate: data parse status, computation status, and scientific interpretation status. Report missing tables/columns, query errors, non-convergence, singularity, insufficient cell sizes, undefined intervals, failed diagnostics, and tool/version differences. Do not substitute zero for failure. If data values contradict the dictionary or task, preserve evidence, stop affected analyses, and ask for adjudication rather than guessing.

### 7. Validate and deliver

Use the actual output contract, exactly. Where permitted include inventory and analysis set, method/assumptions, counts/denominators, calculations/results, effect sizes and intervals, data transformations and reason, diagnostics, code/tool versions, uncertainty, change record, and human-review questions. Before finalizing verify row counts and group denominators against source; recompute key summaries independently or with an independent formula; check units/sign/direction and CI consistency; confirm results match the saved code/log; validate output schema; and state which requested analyses were not run and why.

## Minimal use example (synthetic only)

**Input:** A synthetic dataset has 12 independent observations split into two task-specified groups and a continuous outcome in arbitrary units. The task asks for a group comparison. No random assignment or population sampling information is provided.

**Call:** “Inspect the data dictionary and design, report group counts and distributions, choose a method only if assumptions are supportable, report effect size and interval, and limit claims to the supplied comparison.”

**Illustrative result:** “Group A (n=6) and Group B (n=6) differ by an estimated synthetic mean difference of X units with a stated 95% interval from a suitable method after diagnostics. This is a descriptive/associational comparison; the supplied materials do not establish randomization or causation.” No actual values are implied. This is a workflow illustration, not a case result.

## Validation checklist

- Actual source files, dictionary, contract, case ID, and software versions are identified.
- Analysis population, row grain, key, units, denominators, missing-data and duplicate handling are explicit.
- Method matches the outcome/design/dependence and assumptions are checked, qualified, or handled robustly.
- Effect size and confidence interval align with method and scale; p-value is not overinterpreted.
- Multiplicity, failed runs, diagnostics, and model limits are disclosed.
- Input sources remain unchanged; code/logs reproduce key outputs; final schema is exact.

## Failure modes

| Situation | Required handling |
|---|---|
| Dictionary, units, or design metadata missing | Do not guess semantics or design; limit to safe descriptive checks and identify required clarification. |
| Sentinel and true zero may be conflated | Preserve raw values; do not recode until dictionary/owner confirms. |
| Group sizes too small, empty cell, or non-convergence | Report actual counts/error; avoid invalid p-values or invented intervals; use descriptive output or appropriate exact method if justified. |
| Repeated/clustered records | Do not use independent-sample formulas; model dependence or report descriptive results only. |
| Multiple comparisons or analysis choice not prespecified | Report the family and correction; disclose exploratory status and avoid selective significance claims. |
| Database/query failure | Distinguish failure from an empty result; retain SQL/filters and error without fabricating rows. |
| Output/analysis budget is limited | Save valid partial result; prioritize data integrity, design match, primary estimate, uncertainty, and transparent unchecked items. |

## Scope limits

Statistical correctness depends on design, measurement, and assumptions not always visible in the data. A computed p-value does not validate data provenance or causal identification. Human domain/statistical review is required for consequential inference, unverified units, ambiguous design, or high-stakes use.
