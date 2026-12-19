# Workorder-bound cleaning ledger

Working notes only; the actual case `output_contract` controls final outputs. Do not add fields not permitted by the contract.

## Input inventory

| File/table/sheet | Source/version | Rows/columns | Encoding/delimiter | Dictionary/workorder present | Hash/read status | Missing/extra/permission issue |
|---|---|---:|---|---|---|---|
| | | | | | | |

## Per-metric rules

| Metric ID | Meaning | Source unit | Target unit (if ordered) | Conversion formula/rule ID | QC bound and inclusivity | Missing/invalid handling | Evidence locator |
|---|---|---|---|---|---|---|---|
| | | | | | | | |

## Row/cell lineage

| Stable source row ID | Table/page/row | Metric/field | Raw token/value | Parsed/corrected value | Action (retain/flag/correct/authorized exclude/unresolved) | Rule ID + reason | Output locator |
|---|---|---|---|---|---|---|---|
| | | | | | | | |

## Reconciliation

- Source rows and output rows:
- Excluded rows only if explicitly authorized (ID + reason):
- Missing/invalid values left unchanged:
- QC flags by metric/rule:
- Unit/precision checks:
- Source hash before/after:
- Unresolved ambiguities / human review:
- Parse status vs cleaning/validation status using contract enums:
- Change record since partial checkpoint:
