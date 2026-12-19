# Multistep analysis run graph and artifact ledger

Working aid only. Follow the actual output contract and store only permitted fields/artifacts.

## Stage plan

| Stage ID | Inputs (path/version/hash) | Operation / exact rule | Tool/version/command/SQL | Output artifact | Validation/check | Status/error | Downstream dependents |
|---|---|---|---|---|---|---|---|
| S01 inventory/schema | | | | | | | |
| S02 parse/field map | | | | | | | |
| S03 quality/cleaning | | | | | | | |
| S04 analysis | | | | | | | |
| S05 visualization | | | | | | | |
| S06 report/export | | | | | | | |

## Cleaning and provenance

| Source key/row + field | Raw value | Dictionary/workorder rule ID | Transformed value or flag | Reason | Output locator | Reversible? |
|---|---|---|---|---|---|---|
| | | | | | | |

## Results and report reconciliation

| Result ID | Formula/model | Input stage IDs | N / denominator | Unit | Value + uncertainty | Report/table/chart locations | Independent check |
|---|---|---|---:|---|---|---|---|
| | | | | | | | |

## Recovery and completion

- Last validated checkpoint:
- First failed/stale stage and exact error:
- Safe/idempotent retry authorized? Evidence:
- Re-run downstream stages and validations:
- Source unchanged check:
- Parse/computation/artifact/case statuses (use actual contract enums):
- Change record from partial result:
- Human decisions pending:
