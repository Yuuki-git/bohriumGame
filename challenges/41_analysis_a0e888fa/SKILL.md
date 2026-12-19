---
name: workorder-bound-data-cleaning-audit
description: Clean supplied aggregate-table transcriptions only under a field dictionary, per-metric unit/QC rules, and explicit workorder, preserving raw values, row lineage, and validation. Use for bounded storage/encoding cleanup; not for raw-experiment analysis, statistical imputation, or population inference.
---

# Workorder-bound data cleaning and QC audit

## Purpose and hard boundary

Apply only the cleaning actions explicitly requested by the case workorder and supported by the supplied data dictionary and per-metric unit/QC rules. Preserve raw inputs and every changed cell, count, flag, rule ID, and reason so a reviewer can reproduce the cleaned table.

The concrete case family may use transcriptions of **published aggregate tables** with deliberately injected storage/encoding faults. These are not raw experiments. Do not infer population distributions, sample-level statistics, sample size, uncertainty, or causal conclusions from aggregate transcriptions. Do not impute missing or invalid source values. Do not infer a defect merely because a cell looks unusual. There is no guaranteed `quality-gold.md`; do not assume or fabricate hidden truth labels. The actual table, dictionary, workorder, per-metric rules, source notes, and output contract are authoritative.

## Runtime contract

1. Read `/input/case.json`, `/input/task.md`, and inventory every supplied table, transcription, dictionary, source citation, unit/QC rule, workorder, and output schema. Preserve the actual `case_id` and entire `output_contract` (nested fields, types, enums, paths, required artifacts). Current inputs supersede older placeholders and baselines.
2. Work under `/app/work`. After inventory and schema extraction, save an honest partial result under `/app/output` using the exact actual contract. Update incrementally; finalize `/app/output/result.json` only if permitted by the contract. No invented local schema, expected answer, “quality-gold” file, or external baseline.
3. Preserve source files byte-for-byte. Write transformed outputs only to a separate contract-authorized output location. Record source path/version/hash, table/sheet/row/column, parser/encoding, actual unit and rule source, and any permission or parse limits.
4. Do not access the internet or unrelated datasets unless the current task explicitly authorizes them. Do not reuse older placeholder tables or change a task label to fit their contents. Do not expose credentials or access outside authorized roots.

## Workflow

### 1. Reconcile the workorder and table structure

Before editing values, capture the requested deliverable, allowed operations, file types, table/sheet names, row/column counts, key fields, row grain, aggregation status, column meanings, encodings, delimiter, decimal mark, and exact source version. Read the data dictionary and explicit workorder in full. Record missing, extra, duplicated, unreadable, or mismatched inputs.

If the table is an aggregate transcription, preserve the publication/source locator for each metric and its aggregation level. Do not invent individual observations behind reported means, medians, counts, error bars, or rounded values. Preserve literal source values and representation, including signs, decimal precision, and censoring notation.

### 2. Build field and metric rules

Create one rule record per affected field/metric with: source field, expected meaning/type, source unit, destination unit if explicitly specified, permitted conversion formula, QC lower/upper bound and inclusive/exclusive semantics, handling for missing/invalid values, source of rule, and expected validation. Never borrow bounds across metrics or assume units are compatible from similar names.

If a unit, QC rule, or conversion direction is absent or contradictory, do not clean that field by guess. Keep the original value, mark unresolved, and ask for clarification. Do not infer or impute missing values. Do not treat “not measured,” “below detection,” “invalid parse,” and numeric zero as equivalent.

### 3. Detect and correct only authorized storage/encoding faults

Inspect for the specific error classes named in the task: encoding corruption, decimal/thousands separators, Unicode minus or micro symbols, whitespace, locale-specific numeric text, or other explicitly documented storage transformations. Keep the exact raw token and a proposed parse alongside the corrected value. A conversion is acceptable only if the parsed result is unambiguous and follows the workorder/dictionary; preserve numeric precision and original units unless explicit conversion is requested.

Apply the stated QC rule per metric exactly. Distinguish:

- **parse/storage fault**: source representation is corrupted relative to a documented intended representation and an explicit repair rule exists;
- **QC flag**: a parsed value falls outside an explicitly supplied rule; flag/retain/exclude only as the workorder directs;
- **missing/invalid**: no defensible numeric value is available; preserve it and do not impute;
- **unresolved**: evidence or rule is insufficient to decide.

Do not silently delete, cap, winsorize, smooth, interpolate, or replace out-of-range values. An extreme aggregate value is not, by itself, a storage fault. If a requested cleaning instruction conflicts with the source/dictionary/rule, stop that metric and mark the conflict.

### 4. Preserve row lineage and change log

Assign each source row a stable ID from an existing key or a documented row/sheet position plus source hash. For every output row, preserve its source ID and raw values. A field-level change record should contain: source locator, raw token, corrected/flagged value, rule ID, formula/normalization, reason, and action status. Do not collapse duplicate-looking rows unless the workorder supplies a key and explicit deduplication rule.

Never mutate the original. Record output file/table/hash and row counts. If a task authorizes exclusion, write excluded rows and reasons to a separate audit artifact so the source-to-output mapping remains complete.

### 5. Validate against dictionary, rules, and source publication

Run checks before and after changes:

- every table, row, and metric is accounted for;
- raw and cleaned values reconcile one-to-one by stable source ID;
- each corrected value follows its exact field-specific rule and unit;
- no missing/invalid value was filled;
- QC flags and any exclusions match the workorder exactly;
- aggregates are not reinterpreted as raw sample data;
- row/column counts and precision are preserved unless an authorized operation changes them;
- independent recalculation of each permitted conversion agrees within the stated rounding rule;
- source input files remain unchanged;
- all output artifacts and result fields match the official contract.

If source table text conflicts with transcription, retain both locators and record the exact discrepancy; do not silently “fix” toward a guessed intended answer. Human adjudication may be required.

### 6. Report only what is supported

Use the actual contract. Where permitted report input inventory, dictionary and workorder version, field-rule matrix, exact cleaned output, per-cell/per-row change log, per-metric QC counts/flags, missing/invalid values left untouched, source reconciliation, parser/encoding, validation results, limitations, change record, and human questions. Distinguish parsing success from cleaning completion and validation status. Do not generate population-level statistical claims unless a separately authorized analysis and suitable raw data exist.

## Minimal use example (synthetic only)

**Input:** A fictional published aggregate table contains the text token `−1 234,5` for metric `SYN-M1`. The supplied dictionary says the source uses a Unicode minus and comma decimal; a case workorder gives an explicit conversion rule and says keep out-of-QC observations flagged, not excluded.

**Call:** “Preserve the raw token and row ID, apply only the documented parse/conversion, compare against the metric-specific QC bounds, retain the value and flag if outside range, and do not infer sample-level data.”

**Illustrative result:** “Raw `−1 234,5` retained; parsed value and unit recorded only if the explicit locale rule unambiguously defines it. QC outcome follows the supplied bound and is flagged/retained per workorder. No imputation or statistical inference performed.” This is a synthetic format illustration, not an actual case record or expected cleaning decision.

## Validation checklist

- Actual case ID, full contract, source version, workorder, dictionary, and per-metric rules were read.
- Each row/metric remains traceable to original source and raw value.
- Every transformation is explicitly authorized, reversible, and field-specific.
- Missing/invalid values remain unfilled; QC outliers are handled only by workorder.
- Aggregate tables are not treated as raw experimental observations.
- Source files remain unchanged; output counts, units, precision, rules, and schema reconcile.

## Failure modes

| Situation | Required handling |
|---|---|
| No dictionary or explicit workorder | Inventory only; do not make semantic corrections or infer expected values. |
| Ambiguous encoding/decimal/unit token | Preserve raw string and mark unresolved; request confirmation rather than guessing. |
| Missing/invalid source value | Keep missing/invalid status; do not impute. |
| QC rule missing or conflicting | Stop cleaning that metric; record conflict and human-review question. |
| Aggregate value looks extreme | Flag only if a metric-specific QC rule requires it; do not treat it as a raw observation or infer a fault from extremeness alone. |
| Row count or raw lineage breaks | Stop downstream handling, preserve original, and rebuild from the last validated artifact. |
| No quality-gold file present | Do not assume one or report missing-gold failure; validate from actual workorder, dictionary, per-metric rules, and visible source evidence only. |
| Time/tool budget limited | Save a contract-valid partial result, list unprocessed metrics/rows and exact blockers, and never represent them as passed. |

## Scope limits

This Skill performs bounded table-transcription cleanup, not raw-data statistical analysis, population inference, imputation, experimental interpretation, or publication fact correction. QC rules do not prove biological/physical validity. Human review is required for ambiguous source transcription, units, metric semantics, and consequential QC exceptions.
