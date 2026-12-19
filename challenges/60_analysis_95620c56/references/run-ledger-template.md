# Analysis run ledger (blank runtime working aid)

Do not fill this template with guessed values. Complete it from inspected runtime evidence under `/app/work`. It is not the official result schema; the actual case's full `output_contract` controls `/app/output/result.json`. Keep an append-only execution/change history. Write `not supplied`, `not observed`, `not run`, or `not available` as appropriate rather than leaving ambiguity or converting it to zero.

## 1. Case and contract

- `case_id` (exact original value):
- `task.md` location and task evidence (quote/heading/line):
- `case.json` location:
- `output_contract` location/representation and complete field/type/required/enum/artifact inventory:
- Contract conflict or ambiguity:
- Partial-result state/allowed enum and truthful unknown representation:
- Contract validation method/tool actually available:

## 2. Task route and scope

- Primary route (choose one): cleaning / statistics / code execution / SQLite / visualization / other:
- Why this is the primary route (actual task evidence):
- Secondary dependencies necessary for primary output:
- Requested deliverable(s):
- Explicitly out of scope:

## 3. Runtime input inventory and provenance

| Exact path / table / artifact ID | Format and observed identity/version | Size / observed rows and columns or schema | Source attribution as supplied | Read mode and inspection status | Dictionary/permission locator | Error or limitation |
|---|---|---|---|---|---|---|
| | | | | | | |

- `/input` recursive inventory completed? If not, why:
- Case-referenced artifact inventory completed? If not, why:
- Available runtime/tools actually observed (version/source):
- Hash/checksum (algorithm + actual value, or reason not produced):
- Source files modified? (must be no unless specifically required and authorized):

## 4. Data dictionary and observed schema

| Source + field/table column | Documented meaning/type/unit/allowed values/missing codes | Dictionary evidence locator | Observed type/values/validation | Semantic uncertainty |
|---|---|---|---|---|
| | | | | |

- Key and row grain, only if supported:
- Distinction among null, empty, zero, sentinels, and not-applicable values:
- Dictionary gaps or conflicts:

## 5. Analysis population and quality checks (when relevant)

| Stage | Actual count | Inclusion/filter rule | Missing/invalid/duplicate treatment | Evidence or code reference |
|---|---:|---|---|---|
| Source records observed | | | | |
| Excluded/filtered | | | | |
| Final population/denominator | | | | |

- Units and denominators:
- Checks performed and findings:
- Checks not performed and why:

## 6. Transformation ledger

| Step ID/status (planned/applied/rejected) | Source + fields | Exact rule/parameters and rationale | Affected records/count | Raw values/mapping retained | Code/output path | Check/result |
|---|---|---|---:|---|---|---|
| | | | | | | |

## 7. Computation / query / code / figure ledger

| Step ID | Question/output | Exact method, formula, SQL or chart specification | Inputs/filters/parameters/units | Command or code path | Tool/version/seed observed | Output path + actual count | Validation/status |
|---|---|---|---|---|---|---|---|
| | | | | | | | |

- SQLite: actual database path; read-only mode; observed schema; exact parameterized SQL; parameters; successful row count or exact failure:
- Code: inspected before execution; exact command; exit code; stdout/stderr paths; side effects checked:
- Statistics: design/dependence evidence; estimand; assumptions/diagnostics; estimates/uncertainty; scope limit:
- Visualization: chart encodings/scales/filters; source rows; render actually completed; artifact path:

## 8. Failures, uncertainty, and human review

| Event ID/time if observed | Stage | Exact error or missing evidence | Affected output | Retry/action/status | Remaining uncertainty / next check |
|---|---|---|---|---|---|
| | | | | | |

- Data-quality uncertainty:
- Computational/tool uncertainty:
- Scientific/interpretive uncertainty:
- Human confirmation required:

## 9. Result and contract audit

| Original contract field/path | Required type/enum/artifact as specified | Result path/value status | Source evidence or output artifact | Validation result |
|---|---|---|---|---|
| | | | | |

- `case_id` exact-match check:
- Earliest truthful partial saved at `/app/output/result.json` (actual time/condition):
- Final `/app/output/result.json` parse/schema check and method:
- Required files present at exact contract paths:
- Unrun requested steps and reasons:
- Numbers reconciled to source and code/logs:

## 10. Append-only run/change history

| Sequence/time if observed | Input state | Action/command/query | Output or file changed | Status (including error) | Reason for next action |
|---|---|---|---|---|---|
| | | | | | |

### Change record

- Partial version/state:
- Change made and evidence prompting it:
- Current final/partial state:
