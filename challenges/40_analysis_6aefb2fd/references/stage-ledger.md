# Multistep Scientific Analysis Stage & Artifact Ledger

Working aid for `/app/work/` orchestration only. Never substitute this template for `/input/case.json`'s official `output_contract`.

## 1. Directed Stage Graph (`S01`–`S06`)

| Stage ID | Script / Command (`python3 -B`) | Upstream Inputs (path + SHA-256) | Exact Rule / Method | Output Artifact | Validation Gate | Status / Error | Downstream Dependents |
|---|---|---|---|---|---|---|---|
| S01 inventory/schema | `profile_case.py --input-dir /input --work-dir /app/work --init-output /app/output/result.json` | `/input/*` | Read-only inventory, schema, SQLite RO, contract parse | `/app/work/case_profile.json`, initial `/app/output/result.json` | `parse_status` recorded; input hashes frozen | | S02–S06 |
| S02 cleaning/alignment | `/app/work/02_clean.py` | `case_profile.json`, raw files/DB | Workorder/dictionary rules only; no silent mutation | `/app/work/cleaned_*`, `/app/work/cleaning_log.json` | Reversible log; before/after N reconciled | | S03–S06 |
| S03 analysis/sensitivity | `/app/work/03_analyze.py` | Verified S02 artifact (or S01 if no cleaning) | Model/test matched to grain; assumptions + sensitivity check | `/app/work/metrics_canonical.json` | Independent recomputation; finite valid bounds | | S04–S06 |
| S04 visualization | `/app/work/04_plot.py` | `metrics_canonical.json`, verified table | Chart matched to question; units + error bars + previews | `/app/output/*.png`, `/app/output/*.svg` / `.pdf` | Non-empty valid magic bytes; visual QA checked | | S05–S06 |
| S05 report/contract assembly | `/app/work/05_assemble.py` | `case_profile.json`, `cleaning_log.json`, `metrics_canonical.json` | Programmatic single-source backfill into report & `result.json` | `/app/output/result.json`, optional `/app/output/report.md` | Exact `case_id`, full `output_contract`, honest status | | S06 |
| S06 strict audit | `audit_analysis_result.py --profile /app/work/case_profile.json --result /app/output/result.json --strict` | `case_profile.json`, `/app/output/result.json`, `/app/output/*` | Contract, placeholders, hashes, artifacts, bounds, provenance | `/app/work/audit_report.json` | Exit `0`, `"ok": true`, `0 errors` | | Final |

## 2. Reversible Cleaning Log Schema (`/app/work/cleaning_log.json`)

| Source File / Table | Row Key / Index | Column | Raw Value | Rule ID / Authority | New Value or Flag | Reason | Reversible? |
|---|---|---|---|---|---|---|---|
| | | | | | | | |

## 3. Single-Source Metric Reconciliation (`/app/work/metrics_canonical.json`)

| Metric ID | Formula / Model / SQL | Upstream Stage | Denominator (`N`) | Unit | Estimate + Uncertainty (SD/SE/CI/p) | Sensitivity Check | Output Locations (JSON / Table / Chart / Report) |
|---|---|---|---:|---|---|---|---|
| | | | | | | | |

## 4. Recovery & Checkpoint State

- **Last validated checkpoint**: path + stage ID + timestamp
- **First failed / stale stage and exact error**:
- **Source SHA-256 unchanged verified?**: yes/no (via `audit_analysis_result.py`)
- **SQLite read-only verified?**: `?mode=ro` + `PRAGMA query_only = ON`
- **Statuses (exact contract enums)**: `parse_status=` / `case_status=`
- **Unrequested / skipped stages**:
- **Limitations, uncertainty & pending human decisions**:
