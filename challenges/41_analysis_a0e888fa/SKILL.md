---
name: workorder-bound-data-cleaning-audit
description: Clean supplied published aggregate-table transcriptions only under a field dictionary, per-metric unit/QC rules, and explicit workorder using deterministic storage/encoding fault scanning, reversible lineage logging, and strict non-imputation auditing. Use for bounded storage/encoding cleanup; not for raw-experiment analysis, statistical imputation, or population inference.
---

# Workorder-Bound Data Cleaning & QC Audit

Apply ONLY the cleaning actions explicitly requested by the case workorder and supported by the supplied data dictionary and `per-metric unit/QC rules`. Preserve raw inputs byte-for-byte along with every changed cell's raw token, rule ID, and rationale.

The concrete case family uses transcriptions of **published aggregate tables** with injected storage/encoding faults. These are **not raw experiments**: **Do not infer population distributions**, sample-level statistics, or causal conclusions from aggregate transcriptions, and **Do not impute missing or invalid source values**. **There is no guaranteed `quality-gold.md`**—validate strictly from the live workorder, dictionary, per-metric rules, and source notes.

## Runtime & Budget Discipline

- **Sandbox roots**: treat `/input` as strictly **read-only** (never mutate source tables); place scripts, scans, and logs under `/app/work`; write final deliverables and `/app/output/result.json` under `/app/output`.
- **Zero bytecode**: always run Python with `PYTHONDONTWRITEBYTECODE=1 python3 -B`.
- **Budget discipline**: within 64 requests / 900 seconds / 16,384 tokens, run deterministic fault scanning in Step 1, save an honest early checkpoint (`partial`/`blocked`, never `"completed"` prematurely), execute reversible script-based cleaning, and run strict auditing before finalizing.
- **Contract fidelity**: preserve the actual `case_id` and entire `output_contract` (all nested fields, types, enums, and required output table/log artifacts). Keep `parse_status`, cleaning completion, and `case_status` distinct.

## Workflow

### Step 1 — Deterministic Encoding/Storage Fault Scan & Early Checkpoint

Immediately scan `/input` before editing any cell:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/scan_table_faults.py \
  --input-dir /input --work-dir /app/work --init-output /app/output/result.json
```

1. Read `/input/case.json`, `/input/task.md`, data dictionary, explicit workorder, per-metric unit/QC rules, and `/app/work/cleaning_scan.json`.
2. Inspect exact encoding diagnostics (`UTF-8 BOM`, non-UTF-8 fallback, mojibake), cell-level storage faults (Unicode minus `−`/`–`, comma decimal `1 234,5`, NBSP/thin-space, fullwidth digits, `U+00B5` micro sign, embedded units, leading/trailing whitespace), exact vs near-duplicate rows, and missing/censored/sentinel counts.
3. If critical inputs are missing or unreadable (`parse_status="failed"`), stop cleaning, keep `case_status="blocked"`, report exact errors, and jump to Step 5.

### Step 2 — Compile Per-Metric Workorder Rules

Using `references/cleaning-ledger.md` as a working aid in `/app/work` (never replacing `output_contract`), build one `field-specific rule` per affected metric: expected type, source unit, authorized target unit/formula (if any), inclusive/exclusive QC bounds, missing/invalid handling, and rule source. Never borrow QC bounds across metrics; if a rule is missing or contradictory, keep the raw token untouched and mark unresolved.

### Step 3 — Execute Reversible Script-Based Cleaning & Lineage Log

Write and execute `/app/work/apply_cleaning.py` strictly applying authorized rules:
1. Distinguish **parse/storage fault** (repaired per explicit rule), **QC flag** (flagged/retained/excluded strictly per workorder), **missing/invalid** (preserved unfilled, distinct from `0`), and **unresolved**.
2. Retain each row's stable source row ID, exact `raw token`, corrected value, `rule_id`, normalization/formula, and reason in a reversible change log. Never silently delete rows, cap/winsorize, smooth, or impute missing cells.
3. Write cleaned table(s) and change logs only to contract-authorized paths under `/app/output/`.

### Step 4 — Assemble Contract-Compliant Output

Assemble `/app/output/result.json` programmatically from `/app/work/cleaning_scan.json` and cleaning logs so every reported row count, missing count, fault count, and QC flag reconciles 1-to-1 with the actual cleaned file.

### Step 5 — Strict Deterministic Audit

Run the strict auditor (passing `--cleaned-csv` and `--source-table` when a cleaned CSV is produced) until `"ok": true`:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_cleaning.py \
  --scan /app/work/cleaning_scan.json --result /app/output/result.json \
  [--cleaned-csv /app/output/cleaned.csv --source-table <raw.csv>] --strict
```

## Minimal Synthetic Example

**Synthetic input (illustrative only):** `/input/table.csv` contains token `−1 234,5` for metric `SYN-M1` plus one `NA` cell; the explicit workorder authorizes Unicode-minus & comma-decimal repair and forbids imputation.
**Execution:** `scan_table_faults.py` flags `unicode_minus_or_dash` and `comma_decimal_or_locale_space` -> script repairs `−1 234,5` -> `-1234.5` while leaving `NA` unfilled and logging `raw_token` + `rule_id` -> `audit_cleaning.py --cleaned-csv ... --strict` confirms row lineage, zero imputation, unchanged source SHA-256, and `"ok": true`.

## Validation

- [ ] `scan_table_faults.py` ran cleanly; all `/input` files, SHA-256 hashes, encoding warnings, and cell faults are recorded in `/app/work/cleaning_scan.json`.
- [ ] Every modification follows an explicit workorder + `field-specific rule` with preserved `raw token` and stable source row ID.
- [ ] Zero missing/invalid cells were silently imputed or recoded to `0`; aggregate tables were never treated as raw experimental data.
- [ ] `audit_cleaning.py --strict` exits `0` with `"ok": true`, `0` errors, unchanged input hashes, exact `case_id`/`output_contract`, zero placeholder leaks, and honest `parse_status` vs `case_status`.

## Failure Modes & 900s Degradation Order

| Situation | Required Deterministic Handling |
|---|---|
| Missing dictionary or explicit workorder | Inventory and scan faults only; do not apply guessed semantic edits. |
| Ambiguous encoding, decimal, or unit token | Preserve raw string, mark unresolved, and log human-review question. |
| Missing/invalid source cell (`NA`, `<LOD`, `-`) | Preserve distinct from numeric `0`; never impute. |
| Conflicting or missing QC rule | Halt cleaning for that metric and document the conflict explicitly. |
| No `quality-gold.md` file present | Do not treat absence as an error; validate solely from workorder, dictionary, and visible evidence. |
| Budget running low (`< 180s` or `< 8` reqs) | **Tier 1**: keep complete fault scan + authorized storage/encoding repairs + lineage log; **Tier 2**: leave remaining unchecked metrics untouched and list them under `limitations` with honest `case_status="partial"`; **Tier 3**: run `audit_cleaning.py --strict` before exit. |

## Scope Limits

This Skill performs bounded aggregate-table transcription cleanup, not raw-experiment statistical inference, imputation, or publication fact correction. Human review remains required for ambiguous transcriptions and consequential QC exceptions.
