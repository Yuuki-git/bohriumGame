# Equation audit record template (blank reusable resource)

Use this checklist to organize requested findings. It is not a case answer or pre-filled result. Copy only relevant headings into the runtime format required by the original `output_contract`; do not include the template in a case result as a substitute for evidence.

## Input and contract

- Actual case ID:
- Requested task:
- Original output-contract fields/types/status values:
- Primary paper identity/version (as observed in supplied source):
- Supplied source files inspected:
- Missing, unreadable, or conflicting material:

## Equation record — repeat per requested equation

- Equation ID/number:
- Source anchor (file + page/section + equation/XML source ID):
- Source representation (complete MathML node, exact visual location, or other source):
- Reconstructed full LaTeX/structured expression:
- Structure cross-check (fractions, indices, grouping, operators, units, labels):
- Unresolved glyphs/structure:

### Variables — repeat per symbol

| Exact symbol | Source-supported meaning | Unit | Domain/range | Evidence anchor | Provenance | Uncertainty |
|---|---|---|---|---|---|---|
| | | | | | explicit / inference / notation / unknown | |

### Derivation — repeat per step

| Step | Before | Operation/identity | After | Source dependency | Assumption/approximation/boundary | Status |
|---|---|---|---|---|---|---|
| | | | | | | author-stated / independently derived / blocked |

### Numeric check (only if all required evidence exists)

- Eligibility and required conditions:
- Inputs with individual source anchors and units:
- Unit conversions:
- Substitution and intermediate values:
- Computed result and rounding:
- Dimensional/domain check:
- Independent recomputation method and actual outcome:
- If not computable, exact missing formula/value/condition:

## Status and audit trail

- Material `parse_status` and basis:
- Contract `case_status` and basis:
- Completed findings:
- Partial/blocked work and human handoff:
- Uncertainties or source conflicts:
- Change record (inventory, checks added, remaining work):
- Validation items actually passed/failed/not applicable:
