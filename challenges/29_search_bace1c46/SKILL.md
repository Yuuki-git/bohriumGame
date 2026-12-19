---
name: evidence-anchored-study-quality-review
description: Review the methodological and reporting quality of supplied research using design-appropriate criteria, exact evidence anchors, explicit uncertainty, and restrained conclusions. Use for source-based study-quality assessment; not for raw-data reanalysis, statistical recalculation, citation verification, misconduct decisions, or clinical/policy advice.
---

# Evidence-anchored study-quality review

## Purpose and boundaries

Assess only the research-design, reporting, and bias questions requested by the actual case. Every judgment must connect an applicable criterion to evidence in the supplied source and identify uncertainty. The output is an auditable review aid, not a universal quality score, peer-review verdict, or replacement for a domain expert.

Do not assume one checklist fits every design. Do not infer study quality from journal prestige, citation count, title, abstract tone, or a generic “robust” label. Do not recalculate statistics, reanalyse raw data, adjudicate misconduct, make clinical/policy recommendations, or browse by default. A reference entry alone does not establish a cited source's content.

## Runtime contract: actual task and contract govern

1. Read `/input/case.json`, `/input/task.md`, and recursively inventory and inspect every supplied paper, table, figure, appendix, rubric, scale, and evidence file. Record actual file names, versions/identifiers, types, readable ranges, and whether text was parsed, rendered, or OCR-derived. Do not claim to inspect inaccessible figures/pages.
2. Extract the exact `case_id` and complete `output_contract`, including every nested key, type, required literal, enum, and artifact requirement. Preserve it exactly. If the guide, metadata, or topic label conflicts with the current task or actual materials, do not invent data to reconcile it: follow the current case/task/contract and note the conflict in an allowed field.
3. Work under `/app/work`. After inventory and contract extraction, save an honest partial result under `/app/output` in the exact official shape, retaining `case_id` and unknowns. Update it while checking evidence. Write `/app/output/result.json` as the final result when that path fits the actual contract; meet any other artifact requirements the contract actually specifies.
4. Keep an evidence ledger and verification ledger in working files when permitted. The official result schema always takes precedence over templates in this package. Do not put prepared case answers, expected ratings, or fabricated real-paper examples in the submission.

## Workflow

### 1. Establish the question and study design

Restate the quality question and requested review facets. Identify the target paper/record, intended use, design, population, intervention/exposure, comparator, outcome, timepoint, and analysis only when supplied evidence supports them. Use methods/results—not title or discipline label—to classify the design. If the design or target is unclear, record the ambiguity and request human review before applying design-specific criteria.

Separate task requirements from study assertions and from any instrument instructions. A scope mismatch in guide text is not evidence about the study. Do not broaden the review beyond the requested facets.

### 2. Choose criteria without inventing a scale

- If the case supplies a checklist, risk-of-bias instrument, or rating rubric, read its complete instructions and version. Apply only domains that fit the identified design, preserve its exact response options and decision rules, and cite the instrument source/version as supplied.
- If no instrument is supplied, use a clearly labelled **descriptive review matrix**, not a validated checklist or numerical rating. Select only relevant domains from the task (for example, design-to-question fit, sampling/selection, measurement, confounding, missingness, analysis/reporting, outcome completeness, or limitations). Define why each domain applies and what source evidence would support a judgment.
- If an overall grade is requested but the scale, cutoffs, or aggregation rule are absent, do not invent weights or thresholds. Explain the missing rule and provide domain-level observations only where the contract permits.
- Never combine domains into a total unless the supplied instrument explicitly defines the aggregation and all required inputs are available.

### 3. Extract exact evidence and assess each applicable domain

For every domain, record: criterion; applicability; source location; brief exact quote or table cell; judgment using the supplied instrument's vocabulary (or a clearly labelled local descriptive state); reasoning; interpretation impact; and missing evidence. Keep these distinct:

- **concern supported**: supplied evidence explicitly demonstrates the criterion's risk or limitation;
- **possible concern**: a plausible risk is indicated, but the supplied record is not decisive;
- **not reported / insufficient evidence**: the material inspected does not establish whether the practice occurred;
- **no concern observed in inspected text**: no issue was found within the stated inspected scope; this does not prove absence;
- **not applicable**: the domain does not fit this design/question, with a short reason.

Use the actual instrument's enum if one exists. A missing report is not proof that a method was not used, and “not reported” is not equivalent to “high risk” unless the instrument explicitly requires that rule. Do not describe absence in the inspected source as absence from the full paper if pages/files were not accessible.

Anchor hierarchy: page plus section/paragraph; table/figure and cell; or source-provided line/record locator. Do not invent page numbers. Mark OCR-derived anchors; for consequential findings, verify the quote against a rendered page when available. If the source is only an abstract, constrain judgments to abstract-level reporting and mark full-method domains unassessed or pending.

### 4. Check inference and cross-section alignment

Where relevant to the task, compare like with like: stated question ↔ methods/results; abstract ↔ body; population/measure/timepoint ↔ reported outcome; table/figure labels ↔ prose; results ↔ conclusion. Preserve qualifiers, denominators, units, direction, subgroup, and timeframe. Raise an inconsistency only when the same target and scope demonstrably differ; otherwise describe ambiguity or a possible scope change.

Trace the minimal chain `source evidence → criterion/judgment → consequence`. Separate factual description from appraisal. Do not infer causation from association, completeness from an abstract, or statistical validity from a reported p-value alone. Statistical reporting concerns may be noted only when directly visible and in scope; never recompute or silently repair values.

### 5. Prioritize and hand off

Prioritize issues by consequence to the specific interpretation requested, not by tone or finding count. Explain what claim, result, or reproducibility decision could change. Distinguish source-grounded concerns from suggestions and unresolved checks. Give a concrete verification step or revision action. Include a human-review question when design classification, attribution, domain judgment, OCR, or an inaccessible source is material.

### 6. Produce and validate the contract-shaped output

Follow the complete actual `output_contract`; do not add template keys that it disallows. Where the contract permits, include source inventory, task scope, design classification and basis, applicable instrument/version, domain-level findings with exact anchors, not-assessed and not-applicable reasons, severity/confidence vocabulary from the contract, impact, actionable next step, parse/case status, change record, and human-review handoff.

Before finalizing, verify every quote and locator against the read source; every domain is applicable, pending, not assessed, or otherwise represented using exact contract vocabulary; every rating follows the supplied scale; all overall ratings are traceable to the instrument's rule; and no uninspected page/figure/table or unavailable citation is claimed as checked. Distinguish parse completeness from review completion and disclose remaining limitations.

## Validation

- Original `case_id` and the complete official contract are retained; no unapproved field or enum is added.
- Every supplied source and unreadable range is accounted for; parse completeness is separate from review completeness.
- Every finding has an exact source quote and locator; every instrument-based rating follows its actual rule and version.
- No unsupported checklist, score, statistical recalculation, source-search claim, or full-document inspection is implied.
- Every unchecked domain and human-review dependency is named; “not reported” and “no concern observed” are not presented as proof of absence.

## Minimal use example (synthetic illustration only)

**Input:** A synthetic methods excerpt says, “Participants were assigned to two groups.” It provides no further sentence about sequence generation or concealment. The task requests an appraisal of allocation methods.

**Call:** “Apply the case-supplied design-appropriate instrument, if present. Quote the methods text and assess only what the excerpt supports; do not infer that allocation was random or non-random.”

**Illustrative result:** “Allocation sequence generation: not reported in the inspected excerpt; evidence is insufficient to judge this domain. Locator: synthetic methods excerpt, sentence 1. Human check: inspect the complete methods/source or ask the authors. This is not a real study result or a validated rating.” In a real run, use only supplied source text and the official output contract.

## Failure modes and degradation

| Situation | Required handling |
|---|---|
| Study design unclear | Do not select a design-specific tool by guess; state the ambiguity and request domain review. |
| No suitable instrument or no scoring rules | Use domain-level descriptive observations only; do not invent a scale or aggregate score. |
| Full text, figure, table, or citation source unavailable | Name the exact missing material and affected checks; do not mark them as passed. |
| OCR, truncation, or parsing issue | Record affected pages/ranges and quote uncertainty; use pending/partial status as the contract allows. |
| Incomplete reporting | Mark “not reported/insufficient evidence,” not a definite method failure, unless the provided instrument explicitly defines otherwise. |
| Conflicting scopes or measures | Compare qualifiers and target; report ambiguity for human review instead of a contradiction. |
| Limited time or output budget | Save the honest partial result; prioritize design fit, decision-relevant domains, exact anchors, and unchecked-source disclosure. |

## Scope limits

This Skill does not replace peer review, verify external citations unless their sources are supplied and in scope, analyze raw data, recalculate statistics, rate research ethics, or deliver clinical/policy decisions. A clean pass covers only the inspected materials and criteria. Official case scores and baseline comparisons come only from platform evaluation.
