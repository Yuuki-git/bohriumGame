# Shared field dictionary

Use this dictionary as the default schema. Add task-specific fields only when the workorder needs them, define them before extraction, and apply the same rule to every document. This is a schema, not a claim that any particular paper reports these fields.

## Evidence record

Each field-level value is an evidence record with:

- `field_key`: stable lowercase identifier shared across the paper set.
- `reported_value`: faithful source value/wording, or one explicit missingness label.
- `reported_unit` and `operational_definition`: exactly as reported when applicable.
- `normalized_value`, `normalized_unit`, `normalization_note`: optional; keep source values untouched and explain conversion/equivalence.
- `source_document_id`: exact supplied identifier.
- `paragraph_id`: exact source-native ID when available; otherwise a deterministic local ID explicitly marked derived.
- `locator`: page and section, table/figure/equation, caption, or other available precise location.
- `evidence_note`: short quotation or faithful locator note that lets a reviewer confirm the value.
- `extraction_status`: one of the missingness labels below, or `reported`.
- `uncertainty_note`: parsing ambiguity or interpretation boundary; omit only if none.

Never treat the record shape as permission to infer a value. If the output contract has a different schema, map the information into the contract without violating its required types or enums.

## Common fields

| Field key | Shared meaning / extraction rule |
|---|---|
| `document_identity` | Title, author list, year, DOI or repository identifier, and version, only as verifiable from the supplied source. Flag version differences; do not treat versions of one study as independent studies. |
| `research_question` | Question/objective stated by the paper; preserve its scope rather than paraphrasing into the workorder's wording. |
| `task` | The concrete research task or prediction/measurement target compared in the workorder. Record target, endpoint, and context; similar topical areas are not identical tasks. |
| `material_or_population` | Material, organism, population, specimen, or study unit, with subtype/grade/strain where reported. Do not collapse distinct materials or populations into a generic label for pooling. |
| `pollutant_or_target` | Pollutant, dye, chemical, class, target label, or other task-specific target, including identity/version/concentration when reported. Different dyes/targets remain distinct unless a justified equivalence is established. |
| `data_or_sample` | Dataset/source, version, sample size, recruitment/source, inclusion criteria, train/validation/test split, and independence/dependence structure as applicable. Keep reported and derived counts separate. |
| `method` | Model, intervention, assay, analytical method, or experimental protocol; capture version and distinguishing settings relevant to outcome. |
| `comparator_or_baseline` | Exact control, baseline, comparator, reference method, and settings. A result without its comparator may not support a relative-effect claim. |
| `conditions` | Outcome-relevant experimental or computational context: pH, temperature, duration, dose, instrument, preprocessing, hardware, environment, or other variables actually reported. |
| `metric` | Metric name plus definition/formula, scale, direction (higher/lower is favorable), aggregation/averaging, threshold, and assessment split. Identical names alone do not establish equivalence. |
| `result` | A specific endpoint's reported value, uncertainty/interval, sample or dataset, comparator, conditions and metric. Use separate records for distinct outcomes, timepoints, subgroups, or experiments. |
| `budget` | What was expended or constrained—compute, wall-clock time, monetary cost, data, experimental resources, or other workorder-defined budget—plus units and measurement basis. If meaning or value is absent, mark it rather than guessing. |
| `authors_conclusion` | Authors' explicit interpretation, clearly distinguished from measured result and this Skill's synthesis. |
| `limitations` | Limitations explicitly reported by authors, plus separately labelled extraction or comparison limitations. Do not attribute reviewer/agent critique to authors. |

## Missingness and comparison statuses

### Field missingness

- `reported`: source directly reports a value at the cited location.
- `not_reported`: reviewed relevant locations do not report the field; note which source sections were checked when useful.
- `not_extractable`: field may be present, but the supplied rendering/parse is insufficient to recover it reliably.
- `not_applicable`: field genuinely does not apply to this paper/experiment, with a brief reason.
- `ambiguous`: source has multiple plausible readings or an unclear definition.
- `conflicting`: locations or versions within the same source disagree; cite both.

Do not collapse these to a blank or zero. If the run's output contract has different allowed tokens, use those exact tokens and preserve the distinction in an allowed explanation field.

### Pairwise comparability

For each potentially comparable paper pair, assess each required dimension separately using:

- `comparable`: same operational meaning and sufficiently aligned context, or a documented valid normalization.
- `partially_comparable`: overlap exists but subgrouping/qualification is necessary; specify what matches and what does not.
- `non_comparable`: substantively different definitions, targets, conditions, or populations prevent direct comparison.
- `unreported`: one or both papers lack information needed for the decision.
- `uncertain`: available evidence does not resolve whether they align.

Required v2 dimensions are `task`, `metric`, `units`, `material`, `pollutant`, and `budget`. Add `dataset_or_sample`, `version_or_split`, `method_or_baseline`, `conditions`, `time_horizon`, and outcome direction as needed. Record each paper's value and evidence anchor alongside each decision; do not assign one overall label without dimension-level reasons.

A pair is eligible for quantitative synthesis only if all central dimensions pass for the intended claim and the required compatible effect data are available. A partially comparable pair may support an explicitly limited subgroup/narrative comparison. Noncomparable, unreported, and uncertain cells remain visible and are excluded from an unsupported pooled estimate.

## Claim relation labels

Use `consistent` only when aligned outcomes support the same direction/interpretation. Use `partly_consistent` when only a defined subset or condition agrees. Use `conflicting` only for opposing evidence on sufficiently aligned claims; otherwise use `not_comparable`. Use `insufficient_evidence` when missing, ambiguous, unextractable, or too sparse evidence prevents a relation judgment. Explain the denominator and cite evidence for both support and disagreement.
