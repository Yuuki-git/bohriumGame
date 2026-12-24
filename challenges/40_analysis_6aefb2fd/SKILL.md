---
name: auditable-multistep-scientific-analysis
description: Execute reproducible, code-verified multistep scientific data analysis (inventory, schema/SQLite profiling, rule-backed cleaning, statistical modeling, sensitivity checks, chart rendering, single-source report assembly, and strict contract auditing) for bounded analytical tasks. Do not use for unrequested experimental design, unsupported causal claims, silent source mutation, or fabricating missing data/results.
---

# Auditable Multistep Scientific Data Analysis

Run every stage as an inspectable, code-executed transformation backed by deterministic profiling and strict output-contract auditing. Never guess column types, row counts, SQLite schemas, statistical outputs, or chart values from prose labels.

## Runtime & Budget Discipline

- **Sandbox roots**: treat `/input` as strictly **read-only** (never modify input CSV/TSV/JSON/SQLite files); write scripts, intermediate tables, profiles, and canonical metrics under `/app/work`; write final deliverables, rendered charts, reports, and `/app/output/result.json` under `/app/output`.
- **No bytecode pollution**: always run Python with `PYTHONDONTWRITEBYTECODE=1 python3 -B`.
- **Budget guardrails**: operate within 64 model requests, 900 seconds total wall time, and 16,384 tokens per response. Batch inspection commands, write complete deterministic scripts rather than one-liner trial loops, and save an honest early checkpoint (`case_status="partial"` or `"blocked"`) immediately after Step 1.
- **Ground truth & contract fidelity**: actual `/input/case.json`, `/input/task.md`, data dictionaries, workorders, and data files supersede generic domain labels or legacy baselines. Preserve the exact `case_id` and complete `output_contract` (every required key, nested type, enum, and required artifact). Never claim `"completed"` when critical inputs failed to parse, required stages failed, or placeholders remain.
- **SQLite & data integrity**: open SQLite databases read-only (`?mode=ro` + `PRAGMA query_only = ON`). Treat aggregate tables strictly as aggregates—never run raw-observation inferential tests on published summary tables.

## Workflow

Execute only the stages required by `/input/task.md` and `/input/case.json`; mark unrequested stages explicitly as not run rather than fabricating defaults.

### Step 1 — Deterministic Inventory, Schema Profiling & Early Checkpoint

Immediately run the deterministic profiler before writing any analysis code:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/profile_case.py \
  --input-dir /input --work-dir /app/work --init-output /app/output/result.json
```

1. Read `/input/case.json`, `/input/task.md`, any supplied data dictionary/workorder, and `/app/work/case_profile.json`.
2. Reconcile declared inputs vs observed files, SHA-256 hashes, encoding warnings, row/column counts, SQLite tables/PKs/FKs/null rates, missingness, duplicate rows, IQR outlier flags, suspected sentinels (e.g., `-999`), unit hints, and available Python packages (`numpy`, `pandas`, `scipy`, `statsmodels`, `sklearn`, `matplotlib`).
3. If critical inputs are missing, unreadable, or corrupt (`parse_status="failed"`), stop downstream modeling, keep `case_status="blocked"`, document exact errors and blockers in `/app/output/result.json`, and jump directly to Step 6.
4. Otherwise, define a minimal directed stage graph (`S01` -> `S02` -> ... -> `S06`) using `references/stage-ledger.md` as a working aid (never substituting it for the official `output_contract`).

### Step 2 — Authorized Cleaning & Field Alignment (Code-Executed)

Write and execute `/app/work/02_clean.py` (when cleaning or multi-table alignment is required):

1. Follow explicit data-dictionary/workorder rules only: encoding repair, canonical category tokens, unit conversion, type casting, deduplication, or QC-bound handling.
2. Keep missing, sentinel, censored, invalid, and true zero distinct unless the task defines otherwise. Never silently drop duplicates, impute missing values, or winsorize outliers without an explicit rule; if rules are absent or records conflict, preserve raw values, flag rows, and document the limitation.
3. Save cleaned dataset(s) under `/app/work/` (and `/app/output/` if requested) plus a reversible change log (`/app/work/cleaning_log.json`) recording `row_key`, `column`, `raw_value`, `new_value`, `rule_id`, `reason`, and before/after row counts.
4. Stop downstream stages if cleaning validation fails (e.g., unexpected row drop, key collision, or type failure).

### Step 3 — Statistical Analysis, Modeling & Sensitivity Check (Code-Executed)

Write and execute `/app/work/03_analyze.py` consuming ONLY the verified upstream artifact:

1. Define analysis population, exact denominators (`N`), units, estimand, and random seeds.
2. Match statistical/SQL methods to data grain and study design; verify assumptions (normality, variance homogeneity, independence, sample size, multiple-comparison correction) and report diagnostics alongside effect sizes, uncertainty intervals, and exact `p`-values.
3. Distinguish descriptive, associational, and causal statements; do not make causal claims unsupported by study design.
4. Run a targeted sensitivity or robustness check when warranted (e.g., parametric vs non-parametric test, with vs without flagged outliers/duplicates, or cross-checking SQL aggregation in Python) and verify key numbers by a second independent calculation path.
5. Export one canonical machine-readable metrics file (`/app/work/metrics_canonical.json`) containing all computed numbers, formulas/models, denominators, units, commands, seeds, and package versions.

### Step 4 — Visualization & Rendered Visual QA (When Requested)

Write and execute `/app/work/04_plot.py` reading strictly from `/app/work/metrics_canonical.json` and the verified dataset:

1. Select chart types warranted by the data structure and question; avoid dual axes, truncated deceptive baselines, and unrequested series.
2. Include clear axis titles with units, sample-size/denominator annotations, explicit error-bar definitions (SD vs SE vs 95% CI), direct labels or companion table where helpful, and colorblind-safe contrast.
3. Save requested editable/vector deliverables (e.g., `.svg`, `.pdf`, `.html`) AND real rendered `.png`/`.pdf` previews under `/app/output/`. Verify every image is non-empty, valid, and legible (no overlapping text, clipped legends, or numeric mismatch against `metrics_canonical.json`).

### Step 5 — Single-Source Report Back-Fill & Contract Assembly

Write `/app/work/05_assemble.py` to generate any requested Markdown/table report and `/app/output/result.json` programmatically from `/app/work/case_profile.json`, `/app/work/cleaning_log.json`, and `/app/work/metrics_canonical.json`:

1. Guarantee prose, tables, charts, and `result.json` share one canonical numeric source with zero manual transcription drift.
2. Populate exact `case_id` and every `output_contract` key, type, and enum.
3. Include stage provenance (exact profiled file/table/column names, executed scripts, SQL queries, artifact paths), honest `parse_status` vs `case_status`, unrequested/skipped stages, and explicit limitations/uncertainty.

### Step 6 — Strict Deterministic Audit & Repair Loop

Before finishing, always run the strict auditor:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_analysis_result.py \
  --profile /app/work/case_profile.json --result /app/output/result.json --strict
```

1. Inspect `errors` and `warnings` in the JSON audit report.
2. Fix every hard error (contract violation, `case_id` mismatch, placeholder leak, dishonest status, mutated source hash, missing/corrupt artifact, impossible numeric bound/NaN, raw row-count contradiction, missing provenance) by correcting the underlying script and re-running affected downstream stages.
3. Re-run `audit_analysis_result.py --strict` until `"ok": true` and `errors == []`.

## Minimal Synthetic Example

**Synthetic input (illustrative only, not a formal case)**: `/input/case.json` sets `case_id="synth-001"` with `output_contract` requiring `case_id`, `parse_status`, `case_status`, `summary`, and `metrics`; `/input/samples.csv` contains 20 rows with 2 `-999` sentinel entries documented in `/input/dictionary.md` as "flag only, do not impute".

**Call sequence**:
1. Run `profile_case.py --input-dir /input --work-dir /app/work --init-output /app/output/result.json` -> detects `row_count=20`, suspected sentinel `-999 (count=2)`, and writes initial `case_status="partial"` checkpoint.
2. Execute `/app/work/02_clean.py` + `/app/work/03_analyze.py` -> flags the 2 sentinel rows without imputing, computes descriptive statistics on `n=18` valid rows with sensitivity note, writes `/app/work/metrics_canonical.json` and `/app/output/result.json` with `parse_status="ok"`, `case_status="completed"`, provenance (`samples.csv`), and limitations.
3. Run `audit_analysis_result.py --profile /app/work/case_profile.json --result /app/output/result.json --strict` -> returns `"ok": true`, `0 errors`.

## Validation

Confirm every gate passes before finalizing:

- [ ] `profile_case.py` ran cleanly; actual `/input` files, hashes, schemas, and `output_contract` are captured in `/app/work/case_profile.json`.
- [ ] All input files remain unmodified (SHA-256 unchanged); SQLite databases opened read-only.
- [ ] Every cleaning transformation is code-executed, rule-backed, reversible, and logged with row counts.
- [ ] Primary statistics/SQL queries and sensitivity checks are code-executed from verified artifacts and cross-checked independently; aggregate tables were never treated as raw observations.
- [ ] Every requested figure/report exists under `/app/output/`, is non-empty/valid, and matches `/app/work/metrics_canonical.json`.
- [ ] `audit_analysis_result.py --strict` exits `0` with `"ok": true`, `0 errors`, zero placeholder leaks, valid `case_id`/`output_contract`, honest `parse_status` vs `case_status`, anchored provenance, and explicit uncertainty/limitations.

## Failure Modes & 900s Degradation Order

| Failure Mode | Required Deterministic Handling |
|---|---|
| Actual inputs differ from legacy labels/baselines | Trust actual `/input` files from `case_profile.json`; record mismatch and never substitute legacy data. |
| Missing, empty, or corrupt CSV/JSON/SQLite input | Keep `parse_status="failed"` (or `"partial"`), set `case_status="blocked"` if core inputs fail, report exact file/error, stop dependent stages. |
| Missing/contradictory dictionary or cleaning rule | Do not invent imputation, unit conversion, or outlier deletion; preserve raw values, flag affected rows, disclose limitation. |
| Raw-level inference requested on aggregate table | Refuse unsupported raw test; explain grain incompatibility and provide only valid descriptive analysis if permitted. |
| Upstream script or SQL query fails | Preserve last validated checkpoint, log exact command/error/stale downstream stages, fix root cause, and rerun from earliest failed stage. |
| Chart library/rendering fails | Mark figure not produced with exact error, never claim visual QA passed or link a missing/0-byte file, and downgrade `case_status` honestly if chart was required. |

**900s / 64-Request Degradation Ladder**:
1. **<= 150s (~10 reqs)**: `profile_case.py` complete + honest `partial`/`blocked` `/app/output/result.json` checkpoint on disk.
2. **<= 450s (~32 reqs)**: authorized cleaning + primary analysis/SQL + `/app/work/metrics_canonical.json` verified + checkpoint updated.
3. **<= 700s (~48 reqs)**: requested plots rendered/verified + report populated + final `result.json` assembled.
4. **>= 780s (or >= 54 reqs)**: freeze optional exploratory branches, keep verified core metrics/artifacts, explicitly list unfinished stages under `limitations` with honest `case_status="partial"` (never fake `"completed"`), and run `audit_analysis_result.py --strict` before timeout.
