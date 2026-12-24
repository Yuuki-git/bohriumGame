---
name: design-aware-statistical-analysis
description: Perform bounded, deterministic descriptive and inferential statistical analysis on supplied scientific datasets (CSV/TSV/JSON/SQLite) with read-only intake profiling, assumption/design checks, code-computed test statistics, effect sizes, confidence intervals, multiplicity adjustments, and strict output-contract auditing. Use for statistical analysis and result interpretation of provided datasets; not for inventing records, study design, sample-size/power planning, manuscript writing, clinical decisions, or unsupported causal claims.
---

# Design-Aware Statistical Analysis

Analyze only the supplied, authorized dataset and answer the actual research question using methods compatible with the study design, variable scales, dependence structure, and sample size. Never compute statistics by hand in prose, treat missing/sentinel values as `0`, infer causation from association, or claim `"no effect/equivalence"` from a non-significant `p > alpha`.

## Runtime & Budget Discipline

- **Sandbox roots**: treat `/input` as strictly **read-only** (never modify source files; open SQLite with `?mode=ro` and `PRAGMA query_only = ON`); place scripts and working files in `/app/work`; write final deliverables and `/app/output/result.json` under `/app/output`.
- **Zero bytecode**: always run Python with `PYTHONDONTWRITEBYTECODE=1 python3 -B`.
- **Budget discipline**: operate within 64 requests, 900 seconds, and 16,384 tokens per response. Run deterministic intake first, persist an honest early checkpoint (`case_status="partial"` or `"blocked"`, never `"completed"` prematurely), execute calculations in reproducible scripts, and run strict auditing before finalizing.
- **Ground truth & contract fidelity**: actual `/input/case.json`, `/input/task.md`, data dictionaries, and data files supersede generic labels or legacy baselines. Preserve the exact `case_id` and complete actual `output_contract` (every required key, nested type, enum, and artifact). Keep `parse_status`, computation status, and `case_status` distinct.

## Workflow

### Step 1 — Deterministic Intake, Assumption Profiling & Early Checkpoint

Immediately run the deterministic profiler before choosing any statistical test:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/inspect_stats_case.py \
  --input-dir /input --work-dir /app/work --init-output /app/output/result.json
```

1. Read `/input/case.json`, `/input/task.md`, any supplied data dictionary/notes, and `/app/work/stats_intake.json`.
2. Inspect exact observed row/column counts, SQLite schemas, data types, unit hints, missingness rates, exact duplicate rows, suspected sentinel codes (e.g., `-999`), zero-variance columns, skewness/excess kurtosis/IQR outliers, low categorical cell counts (`< 5`), and repeated identifiers (`paired` / `repeated` / `clustered` structure).
3. If critical inputs are missing or corrupt (`parse_status="failed"`), stop downstream inferential testing, keep `case_status="blocked"`, document exact blockers, and jump to Step 5.
4. Clarify unit of observation, analysis population, primary estimand, and design (descriptive vs associational vs causal); never infer randomization or blinding from outcome data alone. Use `references/analysis-ledger.md` as a working aid in `/app/work` (never replacing `output_contract`).

### Step 2 — Validate Analysis Population & Preserve Raw Data

1. Apply only explicit rules from the task/data dictionary. Keep missing, sentinel, censored, invalid, and true zero strictly distinct—never silently drop duplicates, impute missing values, convert units without confirmation, or delete statistical outliers.
2. Record an explicit analysis-flow ledger: observed rows -> exclusions/filters -> missing required fields -> exact final denominators (`n` per group).
3. If sensitivity checks (e.g., with vs without flagged outliers or duplicates) are warranted, report both raw and sensitivity results side-by-side without mutating `/input`.

### Step 3 — Descriptive Summaries & Design-Matched Statistical Computation

1. Report exact denominators, units, and distribution-matched summaries before testing: mean & SD (symmetric continuous), median & IQR (skewed/ordinal), counts/denominators & proportions (categorical).
2. Select methods strictly matching outcome scale, group count, dependence (`do not treat measurements as independent` when paired/clustered/repeated), sample size, distribution/variance behavior, and cell counts:
   - Two independent continuous groups: Welch's `t`-test + Mann-Whitney `U` sensitivity check, Cohen's `d` / Hedges' `g` / Cliff's delta, mean difference + 95% CI.
   - Association between continuous/ordinal variables: Pearson `r` (with Fisher-`z` 95% CI & `R²`) + Spearman `rho`.
   - 2×2 / contingency tables: Pearson chi-square when all expected counts `>= 5`; exact Fisher test when any expected count `< 5`; odds ratio (with 95% CI) and Cramér's `V`.
   - Multiple comparisons: prespecify the test family and apply Bonferroni, Holm-Bonferroni, or Benjamini-Hochberg FDR adjustment (`p_adj >= p_raw`).
   - Multi-group / regression / clustered models: write a reproducible script in `/app/work` using installed `scipy`/`statsmodels`/`pandas` (or stdlib), log model formula, reference levels, diagnostics, seeds, and package versions.
3. For standard two-group, correlation, 2×2 contingency, and p-value adjustment calculations, run the built-in deterministic helper directly:
   ```bash
   PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/stat_checks.py \
     --test two-group --csv /input/data.csv --value-col outcome --group-col group
   PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/stat_checks.py \
     --test adjust --pvals 0.012,0.045,0.18
   ```

### Step 4 — Guarded Interpretation & Contract Assembly

1. Pair every inferential test with effect size matched to design, direction, units, exact sample size/denominators, confidence interval level/method, and exact `p`-value (and adjusted `p`-value if applicable).
2. Enforce interpretation boundaries:
   - A `p`-value is not effect magnitude, probability the null is true, or proof of practical importance.
   - **Do not turn a non-significant result into evidence of equivalence** or "proof of no effect" unless an explicit equivalence/non-inferiority test (e.g., TOST) was prespecified and run.
   - Separate statistical significance from practical relevance and keep causal claims strictly bounded by actual study design.
3. Assemble `/app/output/result.json` programmatically from verified script outputs with exact `case_id`, all `output_contract` keys/types/enums, explicit source provenance, honest `parse_status` vs `case_status`, and limitations/uncertainty.

### Step 5 — Strict Deterministic Audit

Before finalizing, always run the strict auditor and fix every hard error until `"ok": true`:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_stats_result.py \
  --intake /app/work/stats_intake.json --result /app/output/result.json --strict
```

## Minimal Synthetic Example

**Synthetic input (illustrative only):** `/input/case.json` (`case_id="SYN-STAT-001"`), `/input/trial.csv` with 12 synthetic observations across `group` (`A`/`B`) and `score_units` (no randomization metadata supplied).
**Execution:** Run `inspect_stats_case.py` -> confirm `n=6` per group, zero missing/duplicates, write early `partial` checkpoint -> run `stat_checks.py --test two-group` -> report Welch `t`, `df`, exact `p`, Mann-Whitney `U`, Hedges' `g`, mean difference + 95% CI, explicitly framed as an associational group comparison without causal claim -> pass `audit_stats_result.py --strict` with `"ok": true`.

## Validation

- [ ] `inspect_stats_case.py` ran cleanly; actual `/input` files, SHA-256 hashes, SQLite schemas, missingness, sentinels, and `output_contract` are captured in `/app/work/stats_intake.json`.
- [ ] All source files remain unmodified; SQLite opened read-only; analysis-flow denominators reconcile with profiled row counts.
- [ ] Methods match outcome scale, design, and dependence; assumptions and small-sample/low-cell limits are documented.
- [ ] Every reported test pairs exact `p`-value with effect size matched to design, confidence interval, units, and denominators; multiplicity adjustments satisfy `p_adj >= p_raw`.
- [ ] `audit_stats_result.py --strict` exits `0` with `"ok": true`, `0` errors, zero placeholder leaks, valid `case_id`/`output_contract`, no math-bound or null-equivalence violations, and honest `parse_status` vs `case_status`.

## Failure Modes & 900s Degradation Order

| Failure Mode | Required Deterministic Handling |
|---|---|
| Missing/corrupt CSV, JSON, or SQLite file | Record exact file/error, set `parse_status="failed"` or `"partial"` (`case_status="blocked"` if core inputs fail), never fabricate rows or claim `"completed"`. |
| Missing dictionary, units, or design metadata | Limit to safe descriptive summaries, flag ambiguous units/design as blockers or limitations, avoid unsupported causal/inferential claims. |
| Sentinel codes (`-999`, `NA`) vs true zero | Preserve raw values; flag in intake and sensitivity checks without silently recoding to `0`. |
| Zero variance, small `n`, or expected cell `< 5` | Report exact counts/error; avoid invalid asymptotic `p`-values; use Fisher's exact test or descriptive reporting only. |
| Repeated/clustered IDs detected | Do not apply independent-sample tests blindly; use paired/clustered models or keep descriptive and disclose dependence. |
| Budget running low (`< 180s` or `< 8` reqs) | **Tier 1**: keep intake + primary code-computed descriptive & inferential stats with effect size/CI; **Tier 2**: freeze optional secondary/exploratory tests and list unfinished items in `limitations` with honest `case_status="partial"`; **Tier 3**: run `audit_stats_result.py --strict` to confirm valid contract before exit. |

## Scope Limits

Statistical correctness depends on design, measurement, and assumptions not always visible in the data. A computed `p`-value does not validate data provenance or causal identification; human statistical/domain review remains required for consequential decisions.
