---
name: numerical-method-reproduction-audit
description: Use when a research-reading task provides exactly two candidate numerical methods and asks to run them, trace paper/code/data/environment/parameter provenance, compare measured metrics against a predeclared tolerance, and explain discrepancies. Not for general paper summaries, inventing candidate methods or results, physical experiments, or claiming a full PMLB or author-code reproduction from an organizer-provided synthetic test.
---

# Numerical Method Reproduction Audit

## Purpose and scope

Run and audit the **two methods actually supplied in the current case**. Keep a traceable chain from original paper and code to actual inputs, environment, parameter choices, commands, measured outputs, tolerance decisions, and discrepancy attribution. The organizer's synthetic experiment is only an organizer-provided test of the supplied candidates. It is not the authors' code, a physical experiment, or a full PMLB reproduction. Never broaden the claim beyond the evidence. Do not invent a method, source, commit, dataset, parameter, metric, tolerance, measurement, or run.

## Harbor runtime contract and first action

1. Read `/input/case.json`, `/input/task.md`, and enumerate and read **all supplied files under `/input`** before choosing an action. Use actual file contents, not labels or assumed domain context. Record case ID, requested outputs, and the full `output_contract` (field names, types, enums, nesting, and required files) verbatim in working notes. Do not treat examples or organizer whiteboards as answers.
2. Preserve every original `output_contract` field in `/app/output/result.json`, including its original structure and exact literal values. Add `case_id` and useful audit fields only without deleting, renaming, changing types, or silently filling contract fields. If a contract field cannot be supported, report that limitation in the allowed contract shape; never invent a value to make the JSON look complete.
3. Inventory all input artifacts and separate the two candidate methods from reference evidence. If the current case does not actually supply two identifiable candidates, or does not provide enough material to run them, report `blocked`/`partial` with the exact missing item. Do not select replacement algorithms.
4. Work in `/app/work`; put actual case deliverables, logs, and final `result.json` under `/app/output`. Do not put this package's illustrative or synthetic test data in the formal result. Save an honest partial record early, then update it after verified work.

## Workflow

### 1. Build an evidence and source inventory

Read paper, supplement, candidate source, and input data directly when available. For every claim, record a local path plus page/section/table/equation/line or other precise anchor; distinguish a source claim from an observation. Resolve a paper identity from its title/DOI/version where possible. Inventory:

- Paper and supplementary materials: version/date, stable identifier, exact passage supporting each target metric and parameter.
- Candidate code: source URL/path, repository and commit/tag actually checked out, dirty/uncommitted state, relevant file and line, license if discoverable, and whether this is author code or merely a supplied candidate. Never label a candidate as author code without evidence.
- Data: exact file/dataset version, origin/URL or local path, checksum when feasible, split/preprocessing, access/license status, and whether it is absent. Missing original data or inaccessible repositories remain explicitly missing; do not substitute synthetic data as if original.
- Dependencies and runtime: package/tool names and exact installed versions, interpreter, OS, CPU/GPU and driver where available, numerical backend (for example BLAS), relevant environment settings, and how each value was observed. Record unavailable facts as unknown, not guessed.

Use `references/provenance-and-attribution.md` and copy `templates/replication-ledger.yaml` into the case work area. Every inventory row must have a status (`verified`, `inferred`, `missing`, `not_applicable`, or `conflict`) and evidence. Do not infer a commit from a branch name or infer a dependency version from a manifest if actual installation state was not checked.

### 2. Separate parameter provenance

For every comparison-relevant parameter, record value, unit/type, source anchor, and one provenance class:

- `paper_explicit`: stated directly in the paper or supplement, with exact location.
- `code_inferred`: obtained from a specific checked-out commit and source line/default. This is not equivalent to a paper instruction.
- `participant_set`: chosen for this run because the source did not uniquely specify it; explain rationale and mark it as a deviation.
- `unavailable` / `conflict`: evidence is missing or authoritative sources disagree. Preserve the conflict and its alternatives.

Do not silently promote a code default to the paper's setting. Do not fill an unspecified parameter with a conventional value without labelling it `participant_set`. If the value can materially change the comparison and is unresolved, block a reproduction claim.

### 3. Freeze comparison rules before running either method

Before execution, define the comparison target and per-metric tolerance in a dated, immutable or hashable record. Cite the paper's metric definition and report precision. The paper may not prescribe a tolerance: if so, any defensible tolerance is `participant_set`, with a rationale based on the metric scale, reporting precision, and expected numerical variability. Do not claim that such a tolerance came from the paper. Do not choose or widen tolerances after seeing outputs.

For each metric specify: reference value and source anchor; unit and direction; aggregation/statistic and evaluation split; absolute and relative tolerance; how missing repetitions or non-finite values are treated. Use the explicit comparison rule in `references/provenance-and-attribution.md`. If a defensible pre-run threshold cannot be set, report the observed difference descriptively and set the tolerance decision to `not_assessable`; do not call it a pass. Distinguish rounding/precision of the paper's table from statistical variability. Compare like with like only.

### 4. Inspect, set up, and run the two supplied candidates

Inspect source and execution instructions before running. Run only the exact case-provided candidates, separately, using the same recorded inputs, split, evaluation metric, and controlled environment wherever their interfaces permit. State unavoidable differences. Do not modify candidate code silently; if a change is necessary, preserve and describe the diff and treat it as an implementation change. Do not install unpinned or unrelated dependencies merely to make a run appear successful. Respect runtime/network limits and available tool permissions.

For each run record exact command and working directory; source commit/hash and dirty state; input hashes; complete effective parameters; seed and deterministic settings; start/end time; exit code; stdout/stderr or log paths; actual dependency/runtime snapshot; and raw metric output. Capture actual values from execution or a supplied original source. A source-code read is not an execution. A successful command is not proof of scientific equivalence. If a run fails, preserve the real error and stop or diagnose without fabricating a metric.

When actual output values and a pre-run comparison record are available, the standard-library helper can verify scalar tolerance arithmetic:

```text
PYTHONDONTWRITEBYTECODE=1 python -u -B scripts/compare_metrics.py <comparison-input.json>
```

The helper checks structure and arithmetic only. It does not verify that a source anchor, tolerance timestamp, command, commit, or measurement is true. See `references/metric-comparison.md` for its input contract. Keep case-specific input/output files under `/app/work` or `/app/output`, not in the installed Skill package.

### 5. Compare and attribute differences

For each candidate and each comparable metric report reference, measured value, signed and absolute difference, declared tolerance, decision, and evidence. Keep raw values/units and state any rounding. Attribute each discrepancy only to evidence-backed categories:

- source or version mismatch (paper/supplement/code/data/commit);
- parameter mismatch, including paper-vs-code conflict;
- environment or numerical backend difference;
- data/split/preprocessing mismatch;
- implementation or evaluation-protocol difference;
- stochastic variation / insufficient repetitions;
- metric-definition, aggregation, or rounding mismatch;
- execution failure, missing artifact, or undocumented detail;
- unresolved (when evidence cannot distinguish causes).

For every attribution include supporting and contrary evidence, confidence (`supported`, `plausible`, or `unresolved`), and what observation would discriminate it. Do not infer causation merely because two facts differ. Do not turn a tolerance miss into a method defect without supporting evidence.

### 6. Grade only the achieved scope

Use `references/provenance-and-attribution.md` to assign both a scoped run grade and a separate research-reproduction boundary. The strongest scoped grade requires successful runs of both supplied candidates, traceable source/input/parameters/environment, comparable metrics, and all reported comparisons within thresholds frozen before either run. If any required link is absent, downgrade and name it. A candidate comparison on organizer-synthetic data must always say so. It must never be described as author-code execution, a physical experiment, original-data validation, full PMLB coverage, or full-paper reproduction unless independently established by the actual evidence.

## Validation and output

Return one honest structured result for the actual case under `/app/output/result.json`. First preserve the complete original `output_contract` exactly; add, when compatible with it, case/input identity, `parse_status`, `case_status`, source inventory, environment, parameter provenance, two candidate run records, predeclared tolerance plan, metric comparisons, attribution ledger, scoped grade, research-reproduction boundary, uncertainties, and change record. Use `parse_status` = `ok`, `partial`, or `failed`; use `case_status` = `completed`, `partial`, `blocked`, or `failed`, based on deterministic evidence and completion of the case contract. Never claim `completed` from a plausible narrative alone.

The report must preserve source anchors (file plus page/section/table/equation/line where possible), actual commands and versions, missing material, and a verification ledger with each check marked pass/fail/not-assessable and its evidence. Clearly distinguish paper-reported values, code-derived values, participant choices, and measured outputs. Avoid claiming platform score, baseline comparison, or efficiency gain unless the platform actually ran and recorded it.

Self-check before finalizing:

1. The original output contract is present without changed fields or fabricated defaults.
2. Exactly the two case-supplied candidates are named; each claimed run has execution evidence.
3. Sources, commits, data, dependencies, environment, and parameters are traceable or explicitly missing.
4. Tolerances were recorded before runs, have a source/rationale, and were not adjusted afterward.
5. All reported comparisons are reproducible from stored raw values and the stated rule; unresolved differences stay unresolved.
6. The scope statement rules out unsupported author-code, physical, original-data, or full-PMLB claims.

## Failure modes and degradation

| Symptom | Cause to check | Action |
|---|---|---|
| Paper/repository unavailable | network restriction, dead URL, access request | record exact identifier/URL and failed access; do not replace it silently; continue only with clearly bounded evidence |
| Candidate source missing or unpinned | incomplete case materials or moving branch | do not claim source reproducibility; capture supplied artifact hash if available and mark repository/commit missing |
| Dependency cannot be installed | unsupported runtime, conflict, restricted network | record actual versions and error; do not silently upgrade/downgrade; report `partial` or `blocked` |
| Required data/split is absent | paper data restricted or omitted | mark data missing; do not substitute organizer-synthetic data for the original dataset |
| No comparable reference metric | metric absent, different split/statistic, ambiguous unit | report observations only; comparison is `not_assessable` |
| No justified pre-run tolerance | paper omits tolerance and no defensible rationale can be documented | do not invent a universal threshold or call pass/fail; report the difference and limitation |
| Run produces non-finite value or fails | numerical instability, invalid input, execution issue | preserve raw error/value; mark metric/run invalid and attribute only with evidence |
| Time or request budget is low | partial source or run audit | prioritize input/output contract, provenance, pre-run tolerance, both supplied runs if feasible, and honest status; leave unsupported fields explicitly unknown |

## Resources and synthetic checks

- `references/provenance-and-attribution.md`: source hierarchy, provenance classes, grade boundaries, and discrepancy rules.
- `references/metric-comparison.md`: comparator contract and numerical rule.
- `templates/replication-ledger.yaml`: blank reusable ledger; it contains no case answers.
- `scripts/compare_metrics.py`: dependency-free comparison arithmetic, not a method runner or provenance verifier.
- `tests/test_compare_metrics.py`: synthetic unit tests only. Run with `PYTHONDONTWRITEBYTECODE=1 python -u -B tests/test_compare_metrics.py`. No official case inputs or expected answers are included.
- `examples/minimal-call.md`: schematic invocation and output description, not a formal case result.
