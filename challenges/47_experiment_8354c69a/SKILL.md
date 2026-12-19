---
name: evidence-grounded-experimental-result-interpretation
description: Interpret supplied experimental measurements and logs as source-linked trends, anomalies, evidence-ranked cause candidates, and actionable checks while preserving units, batches, controls, thresholds, and uncertainty. Use for bounded result interpretation; not for inventing wet-lab data, causal conclusions without design, or replacing expert review.
---

# Evidence-grounded experimental result interpretation

## Purpose and boundaries

Turn supplied measurements, curves, spectra, sample sheets, and equipment logs into a reproducible interpretation: (1) trend/interval; (2) anomaly records tied to exact row/sample/channel/batch/time; (3) ranked cause candidates with evidence for and against; (4) runnable verification actions; and (5) conditional next-experiment suggestions. Every judgment must be bounded by the actual assay, controls, units, batches, and supplied threshold source.

Do not invent raw measurements, replicates, error bars, thresholds, missing controls, sample identities, or a cause. Do not treat a visual outlier as an invalid experiment. Correlation, coincidence, or a single abnormal trace does not establish mechanism or causation. This Skill does not replace experimental design, formal statistical review, safety/ethics approval, or domain expert interpretation.

## Runtime contract

1. Read `/input/case.json`, `/input/task.md`, and every supplied measurement table, curve/graph, source workbook, MATLAB/script file, sample/batch map, device log, protocol, threshold definition, reference note, rubric, and output contract. Inspect actual sources; preserve exact `case_id` and full `output_contract` (all nested fields/types/enums/artifact requirements). Actual input version overrides a generic title or older placeholder.
2. The concrete organizer inputs may include 197 raw bending traces plus original sample workbook/MATLAB; a new 5-split/2-estimator Iris computational experiment; and an alternative Cefixime primary workbook with 12 sheets plus its paper. These actual datasets are distinct and have different uncertainty limits. Use only the ones present in the current case; do not cross-use files, invent wet measurements, causes, replicates, or old expected labels. Preserve source units, method/threshold ambiguities.
3. Work under `/app/work`. After full inventory and contract extraction, save an honest partial result under `/app/output` in the actual schema; update as checked. Final `/app/output/result.json` only if compatible with the exact contract. Do not add undocumented schema fields or fictional validation states.
4. Keep originals read-only; capture hashes when permitted. Use authorized parsers/tools only and record version, command, page/range, code and extraction mode. Do not alter, upload, or expose restricted originals.

## Workflow

### 1. Inventory the experimental context

Identify row/measurement grain, sample ID, batch/plate/channel/timepoint, unit, replicates, controls, device, protocol version, conditions, and missing/saturation flags only when supplied. Build a source map from each measurement to its original file/sheet/row/cell, curve trace/axis, instrument log entry, and sample/batch record. If a trace cannot be mapped to sample or condition, keep it unresolved rather than assign it by row order or proximity.

Distinguish biological vs technical replicates only when the source defines them. Do not inflate n by treating timepoints, channels, repeated scans, or worksheet cells as independent samples. Keep case-specific experiment modalities separate; a computational benchmark's folds/estimators are not wet-lab replicates, and a workbook's 12 sheets are not 12 experiments unless the source says so.

### 2. Validate measurement and analysis definitions

Read the unit, metric meaning, instrument range, preprocessing, baseline, control, and acceptance threshold. Keep original units and any converted field with formula/source. If the threshold is absent or conflicting, do not invent a numeric cutoff; describe the observed deviation and mark anomaly status unresolved/qualitative per contract.

Before trend/anomaly calculation, record exclusions, missingness, duplicates, saturated/out-of-range reads, and baseline. Preserve raw data. Use only task-authorized transformations. If a curve fit or trend statistic is requested, state model/formula, interval, fitting window, residual/check diagnostics, and version/seed. A trend statement must specify comparison window, baseline/control, magnitude/direction, and units.

### 3. Detect and localize anomalies conservatively

Use task/supplied thresholds first. If a statistical rule is explicitly requested, define the reference population, window, robust/statistical criterion, and multiple-testing handling; label the result as a candidate flag, not a causal explanation. Avoid thresholds learned from a mixture of batches if they mask batch shifts. Do not label an observation “bad” solely because it is extreme.

For each flagged item, report exact sample/row/measurement ID, batch/channel/timepoint, observed value/unit, comparison baseline, threshold source and value if present, deviation magnitude, and parse/measurement status. If row-to-sample mapping is uncertain, state so. For “no anomaly found,” name which metrics/ranges were checked and the criteria; it is not proof of validity.

### 4. Rank possible causes using supporting and excluding evidence

Create a candidate list from supplied evidence only: sample preparation, batch/material differences, instrument setting/calibration, saturation/limit, environmental/temperature/time drift, software/encoding, data-entry/transcription, or normal biological/technical variability where relevant. For every candidate, record:

- supporting evidence and exact source locator;
- evidence against or missing diagnostic signal;
- what expected signature would discriminate it;
- confidence/priority using contract vocabulary or clearly bounded local qualitative labels;
- next verification step and whether it is non-destructive, requires remeasurement, or expert approval.

Do not collapse multiple candidates into one cause without evidence. Do not say “caused by” when data support only “consistent with.” Keep alternative and null explanations visible, especially normal variability and measurement/process error.

### 5. Give executable verification and next-experiment steps

Write checks another person can actually perform: exact source file/row/column or log field to inspect; device status/calibration entry; sample/batch reconciliation; control and replicate comparison; or a bounded repeat test. Specify input, expected discriminating observation, and decision rule only when supplied/justified. If thresholds, equipment, or sample availability are missing, mark the step conditional and identify the owner/approval needed.

Suggestions for follow-up work must be labelled **proposed**, not performed. Link each proposal to a particular uncertainty/cause candidate and avoid inventing cost/time/sample sizes. Any new test must remain within supplied safety/ethics approvals and protocol; do not direct work beyond authorization.

### 6. Report in five bounded sections

Where permitted by the contract, deliver:

1. **Trend:** metric, time/range, baseline/control, units, direction, magnitude, and method.
2. **Anomalies:** per-record flags, exact locations, thresholds/rationale, and unresolved mapping.
3. **Cause candidates:** ranked list with evidence supporting and challenging each, not a single unverified cause.
4. **Verification:** concrete data/log/control checks with expected discriminating observations.
5. **Next experiments:** clearly proposed conditional changes, with evidence gap, boundaries, and required approvals.

Keep parse status, analysis completion, anomaly adjudication, and case status separate using actual output enums. Include source/version, code, formula, tool, and change records in the slots the contract allows.

### 7. Validate

Confirm every trend value can be recomputed from cited inputs; units and row/sample mapping are intact; threshold source and analysis window are explicit; all flagged records are enumerated; no unsupported cause or population inference is asserted; controls, replicates, batches, and modalities are not conflated; each cause has contrary/missing evidence considered; proposed steps are not described as performed; output schema is exact; and all uninspected sheets/rows/pages/files are disclosed.

## Minimal use example (synthetic only)

**Input:** A synthetic instrument table has sample `SYN-04`, batch `SYN-B`, time `T2`, value `8.1 unit-X`; the task-supplied upper QC limit is `7.5 unit-X`. A device log shows an unrelated maintenance warning but no calibration result.

**Call:** “Locate the row, compare only with the supplied threshold, state the deviation, rank plausible causes with both evidence and missing evidence, and give a check to discriminate them.”

**Illustrative result:** “SYN-04/SYN-B/T2 is 0.6 unit-X above the supplied 7.5 limit; this is a threshold flag, not proof the sample is invalid. A maintenance warning is a cause candidate, but the log does not establish calibration failure. Verify calibration status and compare same-batch control/replicates before assigning cause. No new measurement is claimed.” Synthetic demonstration only; not an actual case result.

## Validation checklist

- All actual inputs and source versions are inventoried; sample/row/batch links are verified or explicitly uncertain.
- Units, controls, thresholds, time windows, and preprocessing are source-based.
- Trends and anomaly flags are reproducible and tied to exact raw-source locators.
- Cause ranking includes support, counterevidence/missing evidence, and discriminating checks.
- Wet vs computational experiment, replicates vs folds, and workbook sheets vs experiments are not conflated.
- Follow-up work is marked proposed; no fabricated measurements, causes, approvals, or validation.
- Full output contract and original case ID are preserved.

## Failure modes

| Situation | Required handling |
|---|---|
| Sample/batch mapping missing or ambiguous | Preserve record IDs and mark attribution unresolved; do not map by proximity. |
| Units or threshold unclear | Keep raw value and unit ambiguity; do not apply an invented cutoff. |
| Saturation or device range limit | Mark as censored/limited if source supports it; do not treat the displayed bound as the true value. |
| Replicates/control absent | State which comparisons cannot be made; do not claim an anomaly or cause unsupported by baseline. |
| Cause evidence conflicts | Present competing explanations and identify a discriminating check; do not force consensus. |
| Curve/image OCR or extraction uncertain | Cite extraction source/page/trace; verify visually when available; flag uncertainty. |
| Tool or file fails | Preserve last valid artifact, log exact failure, stop dependent analysis and return contract-valid partial output. |
| Time budget limited | Prioritize source inventory, trend, exact anomaly locations, cause uncertainty, and next verification; list unfinished checks. |

## Scope limits

Anomaly detection identifies review candidates; it does not validate instruments, samples, or scientific truth. Cause attribution requires design and confirmatory checks not always in the input. Human experimental, statistical, and safety review is required for consequential decisions.
