---
name: reproducible-research-code-run
description: Generate, run, debug, and validate task-specific scientific analysis code from supplied inputs and contract; record provenance and handle errors honestly.
---

# Reproducible research-code run

## Purpose and boundaries

Turn the actual case/task, supplied data dictionary, and requested output contract into a small, auditable analysis run. The target is not merely code that exits successfully: it is a traceable path from inputs and rules to validated output artifacts and a truthful status report.

Do not infer a dataset or schema from a case label, cached knowledge, an older challenge version, a familiar filename, or an expected answer. Do not fabricate or silently repair values, units, dependencies, SQL results, logs, versions, seeds, visual inspection, or successful execution. Do not make network requests or install packages. Do not edit source inputs or mutate supplied databases. This Skill does not design experiments or replace domain/statistical review.

## Runtime contract and invocation

When activated for a case:

1. Inspect `/input/case.json`, `/input/task.md`, **every item under `/input`**, and all supplied dictionaries, data files, database files, notes, and artifact requirements. Inventory paths, file types/sizes, and SHA-256 where readable; record unreadable or unhashable items instead of skipping them silently. Read the actual `case_id`, task, field semantics, constraints, and complete `output_contract` from the supplied case. Inspect available environment/tool declarations such as `environment/resources.yaml` if present. The actual files and contract are authoritative.
2. Preserve the original `case_id` exactly and every field, nesting level, type, and allowed value in the actual `output_contract`. Do not replace it with a generic schema or drop fields. Do not invent a contract when it is absent or unreadable; report the blocker. Use only contract-authorized artifact paths and required runtime paths.
3. Work under `/app/work`; do not alter `/input`. Store code, temporary extracts, audit notes, and run logs under `/app/work`. Final actual artifacts belong under `/app/output`. Create `/app/output/result.json` with the exact case ID and all original output-contract fields. After the contract has been read, save an honest partial result early—before expensive analysis—and update it as evidence improves. A partial must use the real schema and state its limits. Never label a partial as final success.
4. Use the supplied runtime as-is. Do not access external networks, fetch data, or install dependencies. If a required package is unavailable, first check whether an authorized preinstalled alternative satisfies the task; otherwise record the exact missing dependency and stop or deliver a truthful partial. Do not claim a version that was not observed.

The directory `/app/output` is for deliverables, not scratch files. Keep intermediates and command logs in `/app/work`; include or copy an artifact to `/app/output` only when the task/contract calls for it. Never write a prepared answer or a benchmark/whiteboard result into the package or output.

## Workflow

### 1. Inventory, identity, and contract

- List each `/input` item recursively, including files that appear unrelated. For each, record relative path, kind, byte size, read status, and SHA-256 when possible. Record the source/version stated by the actual material; a filename or row count alone is not proof of identity.
- Read dictionaries before analysis. Map each required field to its exact source name, meaning, unit, allowed values, missing-value semantics, and row grain. Inspect actual headers/schema and representative records needed to establish parseability; distinguish absent fields from fields present with null values. Keep raw inputs read-only.
- For SQLite, inspect tables and columns from the supplied database, then use a read-only connection and parameterized `SELECT` queries. Record the exact SQL and parameters (redacting secrets), row counts, and relevant schema. Never run `INSERT`, `UPDATE`, `DELETE`, DDL, or an unparameterized query built from untrusted text.
- Convert the task and output contract into a short checklist: required transformations, metrics/queries/figures, artifact formats, units, rounding, exclusions, and required evidence. Resolve conflicts in favor of explicit case/task instructions and report ambiguities; do not silently choose a convenient interpretation.

### 2. Establish a reproducible environment

Before execution, record the observed OS/runtime, Python executable and version, working directory, relevant environment/resource declarations, and exact versions of dependencies actually imported. Note unavailable packages and whether they blocked a step. Record the requested random seed; if a stochastic step requires a seed and none is specified, choose a fixed seed only if allowed, document the choice and rationale, and pass it explicitly. Otherwise record `not applicable`—never imply determinism without evidence.

Do not change global configuration or install packages. Keep the generated script and all temporary files in `/app/work`. Review generated code before execution for paths, input writes, database mutation, network access, shell side effects, unbounded memory/time, and transformations not justified by the task. Run a single-purpose script, not an opaque one-liner. The canonical command form is:

`PYTHONDONTWRITEBYTECODE=1 python -u -B /app/work/<script>.py <task-required-arguments>`

Record the exact command, cwd, start/end time, return code, stdout and stderr (separately, under `/app/work`), timeout, and any retry. Do not place credentials in logs. Redact secrets while retaining enough non-sensitive command detail to reproduce the run. If the runtime uses another interpreter or command wrapper, record the actual command exactly and explain why; do not claim the canonical command was used when it was not.

### 3. Generate analysis code from explicit rules

Write a compact, task-specific script only after the input and contract audit. Keep transformations visible and deterministic where possible. Before calculating, check required columns, parse/type assumptions, units, row grain, nulls/sentinels, duplicate keys, category/domain constraints, and input row counts. Treat a value as missing only when the dictionary/task defines it as missing; never turn missing values into zero by default. Do not drop duplicates, impute, convert units, filter outliers, round intermediate values, or change the denominator unless an explicit rule authorizes it. Preserve before/after counts and report each applied rule.

For statistics, make the requested estimand, denominator, grouping, exclusion, formula, and rounding explicit. Use the supplied study design to determine whether observations are paired, repeated, independent, or aggregated. Do not default to a significance test or uncertainty estimate without the requested method and its necessary design assumptions. If a necessary assumption or definition is unavailable, stop that analysis or state the limitation rather than guessing.

For plots, tie every mark, axis, unit, legend, annotation, and summary to a source field or reproducible calculation. Save the plotting source and the actual requested artifact. Distinguish “code ran,” “file exists,” “file reopened/parsed,” and “visually inspected.” Reopen the exported file with an appropriate reader where available. Inspect the actual rendered artifact at a useful size for ranges, units, labels, clipping, legend mapping, and consistency with the validated values. If visual inspection cannot be performed, say so; never claim a chart was checked based on source code alone.

For SQL, record schema, exact query, bound parameters, and result row count. Check filters/joins against the task and dictionary and independently verify key counts or a small result sample without changing the database. An empty result is a result to explain, not permission to broaden a filter silently.

### 4. Execute, debug, and recover safely

Run the reviewed script with an explicit timeout appropriate to the task. On a failure, preserve the first failure and its logs. Classify the observed cause before changing code: missing path/input, parse/encoding error, absent column, invalid type/value, dependency mismatch, permission, timeout/memory, zero-row query, SQL error, overflow/NaN, or output/export failure. Make one minimal, evidence-based change at a time and record it. Rerun the narrowest relevant check, then rerun the full pipeline if the changed code affects final outputs. Do not repeatedly try unrelated code, suppress an exception, loosen a query, remove a validation, or hand-edit a computed answer to make a run appear successful.

| Observed condition | Safe response |
|---|---|
| Missing or unreadable input/dictionary/contract | Record path and error, do not substitute a remembered or downloaded source; deliver only a schema-valid partial if the real contract is available. |
| Missing field, unexpected type, invalid encoding, or ambiguous sentinel | Compare with the actual dictionary; report mismatch and stop dependent calculations unless an explicit, auditable conversion resolves it. |
| Missing dependency | Check only installed/authorized alternatives; no network or install. Mark blocked if none is valid. |
| Permission, timeout, memory, or numeric overflow | Preserve logs and state; make a bounded retry only after a specific safe cause is identified. Do not reduce coverage silently. |
| Empty/implausible query or duplicate explosion | Verify schema, bound filters, join keys, row grain, and counts. Do not broaden conditions or deduplicate without authorization. |
| Script exits nonzero | Treat execution as failed even if some files exist; validate any partial artifacts separately and label them partial. |
| Script exits zero but output missing/malformed | Treat the deliverable as failed/incomplete; reopen and validate the actual file and contract. |
| Visual render or inspection unavailable | Report data/code status separately; do not claim an image exists or visual QA passed. |

### 5. Verify results independently

A zero process return code is only evidence that the process exited normally. Verify each layer separately:

1. **Input and transformation:** reconcile source hashes, schemas, row counts, missingness, duplicates, filters, and before/after counts with the actual files and stated rules.
2. **Calculation/query:** independently recompute key totals or selected results with a second transparent calculation/query, or reconcile to an authorized reference if one is explicitly supplied at runtime. Do not invent a “gold standard.” Compare values before rounding; report tolerance and unit if a numeric comparison is appropriate.
3. **Artifacts:** confirm every required output path exists, is non-empty, has the requested format, can be reopened/parsed, and corresponds to the run just recorded. Validate table dimensions/columns, JSON syntax/types, and figure dimensions/data mapping where applicable. Inspect actual visuals only when an actual rendered artifact can be viewed.
4. **Contract:** parse final `/app/output/result.json`; verify exact `case_id`, all original required keys and nested types/enums, paths, and status semantics. Check that all numerical claims reconcile with artifacts and logs. Do not add arbitrary fields that violate a closed contract; place extra evidence only where the contract permits.
5. **Source safety:** verify original inputs/database files were not changed. Record any verification that could not be done and why.

Keep the following states distinct: input/data audit, analysis/calculation, code execution, artifact creation, artifact validation, visual inspection, and overall case status. Map honest states into the actual contract's permitted values. If the schema has only one status field, use its allowed partial/failed state when appropriate and explain the narrower stage statuses in the contract-authorized narrative/evidence field. Never report “correct” merely because the code ran, nor “visually verified” without examining the actual artifact.

## Current dataset-version notice

The guide’s runtime appendix states that the old repeated three-row placeholders were superseded by organizer-authorized, attributed snapshots for UCI Concrete (1,030 records), Iris (150; explicitly the `bezdek` source variant), and Wine (178), plus actual SQLite databases. This is a version/provenance notice, **not** a substitute for inspecting the files delivered in a run. Verify actual source, variant, schema, record counts, hashes, and database contents against the live case/task; if they disagree, report the discrepancy and follow the actual contract rather than assuming a legacy or appendix dataset. Do not relabel original paper cases or old baselines as this version. Make no claim that Lin approved the repaired cases. No case values, expected answers, or official test outputs are embedded here.

## Minimal use example (synthetic only)

**Synthetic input:** A made-up, two-column CSV with `sample_id` and `signal` and a synthetic dictionary defining `signal` in arbitrary units. A synthetic task asks for a mean over non-missing rows; the synthetic output contract requests the value and provenance.

**Call:** “Inspect the actual files and full contract; confirm the dictionary’s null and unit rules; generate and run a small script; record command, versions, seed status and logs; independently recompute the mean; validate the result JSON and any requested artifacts.”

**Illustrative result:** “The requested calculation is complete only if the real script exits successfully and the independently recomputed value agrees under the stated precision. Otherwise return the contract-compliant partial/failure status and report the observed blocker.” This is workflow illustration only: it contains no observations or answer value and is not an official case.

## Validation checklist

- [ ] Every `/input` item was inventoried; actual task, dictionary, source version, `case_id`, and full contract were read.
- [ ] Input hashes, schema/grain, units, missing-value rules, filters, and transformations are recorded or their access limits disclosed.
- [ ] Runtime, dependency versions, seed (or not-applicable reason), exact command, cwd, return code, logs, and code changes are recorded from observation.
- [ ] Source inputs are unchanged; SQLite work was read-only and parameterized.
- [ ] Successful execution is not confused with correctness; independent checks and actual artifact validation were performed or marked not done.
- [ ] Visual inspection is claimed only for an actual rendered artifact that was inspected.
- [ ] `/app/output/result.json` preserves exact `case_id` and all original contract fields/types; partial/failure and uncertainty are honest.
- [ ] No official case answers, whiteboards, benchmark scores, or unobserved success claims were added.

## Failure modes and limitations

This Skill improves the discipline of code generation, environment recording, debugging, result verification, and evidence handoff. It cannot recover missing source data, define an ambiguous scientific estimand, validate an unknown experiment design, guarantee a dependency-free execution, or establish biological/scientific correctness beyond supplied metadata and independent checks. Escalate unresolved provenance, schema, design, or contract conflicts for human review. If time is short, save a valid, honest partial early and list remaining work explicitly.
