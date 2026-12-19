# Provenance, attribution, and claim boundaries

## Evidence hierarchy and recordkeeping

Use actual artifacts supplied for the case first. A useful chain is: versioned paper and supplement → paper-named repository at a checked commit → exact data and split → candidate source files and effective parameters → observed runtime/environment → executed command and raw output → metric comparison. Record the path or URL, version/commit/checksum when available, access date, relevant anchor, status, and what the evidence does and does not establish. A citation to a repository landing page does not prove which code was run; a manifest does not prove which dependency version was installed.

Keep distinct source roles:

- `paper_reported`: directly stated in the paper/supplement, with page/section/table/equation and version.
- `repository_reported`: directly stated in a checked repository snapshot, with commit and file/line.
- `case_supplied`: artifact delivered as a candidate or data input, not presumed to be the authors' original artifact.
- `runtime_observed`: captured from the actual execution environment or run.
- `participant_set`: a choice made for this audit, with rationale and an explicit deviation label.
- `missing` / `conflict`: unavailable evidence or incompatible source statements, not an invitation to fill a blank.

For source files, record full commit SHA when available, otherwise state that it is unpinned. Record dirty changes or state that the working tree was not inspected. For data, include exact version/split and checksum where feasible. Do not imply checksum or license verification if not performed. For dependencies, distinguish declared versions/constraints from installed versions. Capture installed versions and interpreter/platform from the run itself; report unavailable hardware/driver/backend facts as unknown.

## Parameter provenance

Each material parameter should have a value (or explicit unknown), type/unit, source role, source anchor, and one of:

| Class | Meaning | Evidence expected |
|---|---|---|
| `paper_explicit` | The paper/supplement explicitly specifies the value. | Exact source location and the paper version. |
| `code_inferred` | The value is inferred from code/defaults, not explicitly given by the paper. | Checked commit and file/line; indicate whether default or active configuration. |
| `participant_set` | The audit chooses a value because materials do not uniquely determine it. | Rationale, date, and whether changing it could change the conclusion. |
| `unavailable` | The value cannot be established from available material. | What was searched and what artifact is missing. |
| `conflict` | Authoritative sources disagree or code and paper differ. | Both source anchors and the actual choice, if a run proceeds. |

A code default is not proof of an intended paper setting. Do not silently resolve conflicts. If a materially important parameter is unavailable, classify the resulting reproduction claim as partial or inconclusive.

## Predeclared tolerance and arithmetic

Freeze tolerances before executing either candidate. Preserve the dated record or its content hash and state who/what selected the tolerance. Cite the target metric definition, units, aggregation, evaluation data/split, and displayed precision. If no tolerance is published, describe the tolerance as participant-set and justify it without reference to the observed candidate outputs. If no defensible value can be chosen, use `not_assessable`, not a post-hoc threshold.

For a scalar reference value `r`, observation `x`, absolute tolerance `a` in the metric's units, and dimensionless relative tolerance `q`, define:

- signed difference: `d = x - r`;
- allowed error: `L = a + q * abs(r)`;
- decision: within tolerance iff `abs(d) <= L` (inclusive boundary).

This combined absolute-plus-relative rule is the exact rule implemented by `scripts/compare_metrics.py`. State the values of `a` and `q` for every metric. It is arithmetic only; it does not establish that the observations are scientifically comparable, the reference was transcribed correctly, or the tolerance was genuinely frozen beforehand. Reject non-finite measurements. When the metric is vector-valued, a curve, or based on repetitions, define the aggregation and comparison externally before using any scalar summary; do not flatten it into an arbitrary scalar.

Do not confuse a paper's rounded table entry with an exact target. Report the displayed precision and any transcription or rounding limitation. Statistical variability needs repeated runs and a defined statistic; one execution cannot establish a variance or a stable effect. Tolerance success means only that the stated scalar comparison met the stated threshold.

## Discrepancy attribution

Maintain one row per difference with: observed mismatch; category; supporting evidence; contrary evidence; confidence (`supported`, `plausible`, `unresolved`); and a discriminating next check. Use a causal label only when evidence supports it. Examples of evidence that could support a category include a parameter value and source-line mismatch, different dataset hashes/splits, a different installed backend, a changed commit, or a reproduced failure under the same command. Mere coexistence is not causation. Keep an unresolved category when available materials cannot distinguish causes.

## Scoped grades and research boundary

Use separate labels for what ran and what research claim is supported:

| Scoped grade | Minimum evidence |
|---|---|
| `within_scope_reproduced` | Both case-supplied candidates actually ran; source/input/parameter/environment/command lineage is traceable; the target is comparable to an anchored reference; a defensible tolerance was frozen before either run; and every reported target metric meets it. State the exact data and scope. |
| `partial` | A meaningful subset ran or was checked, but a required source, data, parameter, environment, second run, or metric link is missing. Name the gap. |
| `inconclusive` | Runs/observations exist, but the reference, comparison protocol, or pre-run tolerance is not sufficiently comparable to decide. |
| `blocked` | Required candidate, data, dependency, permission, or input is absent before a meaningful run can be performed. |
| `failed` | A run was attempted and failed; report the actual command/error and any completed checks separately. |

The narrow grade never implies whole-paper reproduction. Set the research-reproduction boundary explicitly. A test using organizer-provided synthetic data or a synthetic case is only an organizer-synthetic candidate test, not author-code execution, a physical experiment, original-data validation, or full PMLB evaluation. Claim original-code/original-data reproduction only when those exact source and data versions and the claimed protocol were actually established and run. Claim full PMLB coverage only if the full specified benchmark scope was actually performed and evidenced. Otherwise say `not established` and explain why.
