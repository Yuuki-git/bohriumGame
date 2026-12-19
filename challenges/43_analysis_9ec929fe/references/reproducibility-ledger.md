# Runtime reproducibility ledger

Use one copy per real case/run, stored in `/app/work` during execution. This is an evidence checklist, **not** an alternate output schema and not a substitute for the actual `/app/output/result.json` contract. Fill only from observed runtime evidence; write `not available`, `not checked`, or a blocker rather than guessing. Keep secrets out of logs.

## Identity and inputs

- Exact `case_id`:
- Case/task source version (as stated in actual inputs):
- Full output-contract location/version or hash, if available:
- Task checklist and ambiguity/decision notes:
- Runtime resource declaration read (path/version) or unavailable:

| Relative path under `/input` | Kind/format | Bytes | Read/schema status | SHA-256 | Source/version/variant from evidence | Notes / access limits |
|---|---|---:|---|---|---|---|
| | | | | | | |

- Required fields mapped to source field, semantics, unit, grain, and missing-value rule:
- SQLite database(s), table/column inventory, read-only mode, exact SQL and bound parameters:
- Initial row counts, null/sentinel observations, duplicate/key checks:
- Inputs not used and reason:

## Environment and run trace

- OS/runtime and Python executable/version:
- Relevant preinstalled dependency names and exact observed versions:
- Missing/unavailable dependencies and handling:
- Random seed (actual value and source, or `not applicable` with reason):
- Working directory:
- Exact command line:
- Start/end time and timeout:
- Exit/return code:
- stdout path and stderr path under `/app/work`:
- Code/script path and SHA-256:
- Each observed code/config change and reason:
- Network/install activity: must be `none` for this Skill run:

## Methods, checks, and artifacts

- Authorized transformations only (rule, source, before/after count):
- Requested metric/query/figure and exact method/denominator/unit/rounding:
- Independent verification method and observed comparison:
- Actual artifact path(s), size, format, reopen/parse check:
- Visual artifact inspected? `yes` / `no`; if yes, artifact path, size/context, and issues found:
- Output contract check: exact case ID, every required field/type/enum, paths, status:
- Source input/database unchanged check:

## Honest status and handoff

- Input/data audit:
- Analysis/calculation:
- Code execution:
- Artifact creation:
- Artifact validation:
- Visual inspection:
- Overall status mapped to actual contract:
- Uncertainty, failed/skipped checks, missing material, or human-review needs:
- Remaining work (if partial):
- `/app/output/result.json` updated at:

## Version note for this challenge

The guide appendix describes organizer-authorized replacements for the repeated three-row placeholders: attributed UCI Concrete (1,030), Iris (150, explicit `bezdek` source variant), Wine (178), and actual SQLite databases. These counts/labels are consistency clues only. On every run, verify the actual supplied snapshot/source/version, dictionary, schema, hashes, and counts; do not assume filenames or values or use legacy placeholder data. The original task/rubric and old baselines are not relabelled as this repaired version. Do not claim Lin approved these cases. This ledger stores no official results or expected answers.
