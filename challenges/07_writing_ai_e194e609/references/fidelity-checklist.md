# Fidelity Checklist for Numbered Manuscript Targets

Use one checklist record per assigned `E-ID` (`E01–E08`, or `E01–E09` for public dev cases). This is a reusable audit schema—never copy placeholder text into `/app/output/result.json`.

## Per-Target Required Audit Fields (checked by `audit_rewrite.py`)

| Field | Accepted Purpose / Content |
|---|---|
| `anchor` | Exact source location from `targets_manifest.json` (e.g., `para:14` or `table:0:r2:c1`, plus section heading & comment IDs if attached). |
| `action` | `rewritten` or `retained` (must include explicit `retention_reason` when `retained`, e.g., C01 E01 retention exception). |
| `original_issue` | Specific AI-style / expression defect located by the yellow highlight and attached Word comment. |
| `preserved_facts` | Concrete objects, numbers/units/ranges, baselines/null models, stage order, methods, and named exceptions conserved verbatim in meaning. |
| `citation_check` | Every original numeric/superscript/author-year citation verified as present and still attached to its exact original claim (or explicit `"None in original"`). |
| `claim_strength_check` | Verification of study status (proposed/planned/awaiting-freeze vs completed), constructed example vs observed data, self-report vs observed interaction, causal strength, negation scope, direction, and generalization boundary. |
| `unresolved_items` | Specific source conflicts, missing qualifiers, or human-review items (`[]` only when truly none). |

## Before -> After Verification Matrix

| Dimension | Source Proposition / Constraint (from Word body + comments + tables) | Replacement Text Verification | Status (`pass` / `partial` / `fail`) |
|---|---|---|---|
| Study status & epistemic type | Planned / proposed / awaiting-freeze / constructed example / self-report / observed finding | No status upgrade or collapsed distinction | |
| Data, numbers, units & ranges | Exact values, signs, percentages, p-values, sample sizes, baselines | Conserved (verified by `audit_rewrite.py`) | |
| Direction, negation & exceptions | Trend direction (`higher`/`lower`, `+/-`), null findings (`不显著`/`no significant`), exceptions | Zero inversion or dropped exception | |
| Citations & attribution | Exact ref IDs / author-year pairs and claim attachment | Present on exact original claim; zero added citations | |
| Causal force & scope boundary | Correlation vs causation; sample/context limits | No causal escalation or universalization | |
| De-AI improvement & locality | Highlighted defect fixed; transitions local to numbered paragraph | Directly pasteable; zero meta-commentary; zero unnumbered edits | |

## Cross-Target Completion Gate

- Expected target IDs from `targets_manifest.json`:
- Output target IDs in `/app/output/result.json`:
- Missing / duplicate / out-of-scope IDs: must all be `0`
- `audit_rewrite.py --strict` exit code: must be `0` (`audit_passed: true`)
- C01 E01 (or comment-authorized) verbatim retention used: `yes` / `no`; explicit reason recorded
- Semantic review completed (citation-to-claim alignment and de-AI quality verified): `yes` / `no`
