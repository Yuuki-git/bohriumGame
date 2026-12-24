# Shared Field Dictionary & Audit Semantics

Use this dictionary as the default schema for multi-paper extraction and comparability assessment. Add workorder-specific fields only when needed, define each column once before reading across papers, and apply the exact same operational rule to every document.

## 1. Evidence Record Schema

Each evidence-bearing cell in the common-field comparison matrix should preserve:

- `paper_id`: deterministic corpus ID assigned by `scripts/ingest_papers.py` (`P01..PNN`).
- `source_document_id`: exact supplied identifier from `comparison-workorder.json`, document metadata, or filename (recorded verbatim from `corpus_manifest.json`).
- `field_key`: stable lowercase shared column name across all compared papers.
- `reported_value`: faithful source value/wording, or `null` / explicit missingness token when absent. Never fill `0`, `"0"`, or `""` when `extraction_status` is missing.
- `reported_unit` & `operational_definition`: exact source unit and metric/endpoint definition as stated by the authors.
- `normalized_value`, `normalized_unit`, `normalization_note`: optional separate fields; never overwrite `reported_value` or `reported_unit`. Record the conversion formula or equivalence basis whenever normalizing.
- `paragraph_id`: exact source-native `paragraph_id` when `paragraph_id_source` is `native`, or the deterministic manifest ID (`derived:p0001`, `derived:page01:p0001`, `derived:row0002`) explicitly marked as derived.
- `locator`: page number plus section heading, table/figure/equation label, or line span from `/app/work/extracted/<paper_id>_*.txt`.
- `evidence_note`: concise quotation or faithful factual note allowing rapid human spot-checking.
- `extraction_status`: one of the six field-missingness tokens below.
- `uncertainty_note`: parsing ambiguity, figure/table readability limit, or scope boundary (omit only when none).

If `/input/case.json` defines a strict `output_contract` with different field names or `additionalProperties: false`, map these semantics cleanly into the contract's allowed fields without injecting prohibited keys.

## 2. Common Fields

| Field key | Shared operational definition / extraction rule |
|---|---|
| `document_identity` | Title, authors, year, DOI/identifier, and version strictly as verifiable from the supplied source. Flag duplicates or preprint/published versions flagged in `duplicate_candidates`; never count versions of one study as independent papers. |
| `research_question` | Research objective stated in the paper; keep the paper's actual scope rather than rewriting it into the workorder wording. |
| `task` | Concrete prediction, measurement, or experimental task and endpoint. Broad topical overlap does not imply task equivalence. |
| `material_or_population` | Material, catalyst, adsorbent, organism, cohort, or specimen including subtype, doping/loading, or strain where reported. Never merge distinct materials into one generic label for pooling. |
| `pollutant_or_target` | Target pollutant, dye, chemical species, class label, or analyte (plus initial concentration/identity when stated). Different dyes or pollutants remain strictly separate unless equivalence is established. |
| `data_or_sample` | Dataset name and version, sample size (`n`/`N`), inclusion criteria, train/val/test split, or replicate/dependence structure. Separate reported counts from derived counts. |
| `method` | Model, assay, synthesis protocol, or analytical procedure, capturing version and outcome-critical parameters. |
| `comparator_or_baseline` | Exact control, baseline, or reference method and its settings. Relative improvements without a stated baseline cannot support superiority claims. |
| `conditions` | Outcome-relevant experimental or computational conditions: pH, temperature, duration, dosage, irradiation power, preprocessing, hardware, or environment. |
| `metric` | Metric label plus formula/definition, scale, favorable direction (higher/lower is better), averaging rule (macro/micro), threshold, and evaluation split. Identical names do not establish equivalence. |
| `result` | Specific endpoint's reported value, uncertainty (`SD`, `SE`, `95% CI`, `IQR`), sample/dataset, comparator, conditions, and metric. Use separate records for distinct experiments, timepoints, or subgroups. |
| `budget` | Resource constraint or expenditure (compute GPU-hours/FLOPs, wall-clock runtime, monetary cost, catalyst dosage, token/data budget, or workorder-defined budget) with unit and measurement basis. |
| `authors_conclusion` | Authors' stated interpretation, strictly separated from measured observations and cross-paper synthesis. |
| `limitations` | Limitations acknowledged by authors, separated from extraction or cross-paper comparison limits noted by the Agent. |

## 3. Controlled Status Vocabularies

### Field missingness (`extraction_status`)

- `reported`: directly reported at the cited `paragraph_id` and `locator`.
- `not_reported`: checked relevant sections do not report this field (state checked sections when helpful).
- `not_extractable`: likely present in a figure, scanned page, or broken table, but not reliably recoverable from the supplied artifact.
- `not_applicable`: genuinely does not apply to this study design or experiment (include brief reason).
- `ambiguous`: multiple plausible interpretations or underspecified definition in source text.
- `conflicting`: two locations inside the same paper (e.g., abstract vs table) disagree; cite both locators.

### Pairwise comparability (`comparability_ledger`)

Assess every candidate pair across the six mandatory v2 dimensions—`task`, `metric`, `units`, `material`, `pollutant`, and `budget`—plus `dataset_or_sample`, `version_or_split`, `method_or_baseline`, `conditions`, and `time_horizon` as relevant:

- `comparable`: aligned operational definitions and context, or a documented valid normalization.
- `partially_comparable`: partial overlap requiring subgrouping or explicit qualification; state both matches and mismatches.
- `non_comparable`: substantively different tasks, targets/dyes/pollutants, materials, datasets, metrics, or incompatible unit dimensions; never pool quantitatively.
- `unreported`: at least one paper omits information needed to establish comparability.
- `uncertain`: supplied evidence cannot resolve whether the definitions align.

**Unit-dimension guard (enforced by `scripts/audit_synthesis.py`):** Direct numeric deltas, ratios, or pooled values across distinct physical unit dimensions (for example, percentage `%` vs mass concentration `mg/L`, adsorption mass capacity `mg/g` vs kinetic rate constant `min^-1`, mass concentration `mg/L` vs molar concentration `mM`, or monetary cost `USD` vs compute `GPU-hours`) fail strict audit unless an explicit valid conversion/normalization note is recorded or the pair is retained as `non_comparable`.

### Cross-paper claim relations (`synthesis`)

- `consistent`: aligned outcomes across comparable studies support the same direction/conclusion.
- `partly_consistent`: agreement holds only within an explicit subgroup or condition range.
- `conflicting`: opposing findings across sufficiently aligned comparisons; must include anchored citations for both sides and an evidence-backed attribution category (`task/outcome`, `material/pollutant`, `dataset/split`, `method/baseline`, `conditions`, `metric/unit`, `budget`, `reporting_location`, or `unresolved`).
- `not_comparable`: differences in target, metric, unit, material, pollutant, or protocol prevent direct claim comparison.
- `insufficient_evidence`: missing, unextractable, or overly sparse evidence prevents a directional relation judgment.

### Runtime statuses (`parse_status` vs `case_status`)

- `parse_status` (`ok` | `partial` | `failed`): reflects physical readability of `/input` corpus documents reported in `corpus_manifest.json`.
- `case_status` (`completed` | `partial` | `blocked` | `failed`): reflects whether the multi-paper comparison task could be completed honestly. Multi-paper completion requires at least two readable relevant documents and zero unresolved hard audit errors.
