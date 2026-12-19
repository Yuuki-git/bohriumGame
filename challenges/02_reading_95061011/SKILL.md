---
name: evidence-aligned-paper-comparison
description: >-
  Use when an Agent must compare or synthesize two or more supplied research papers
  about a shared question, align methods and conditions, explain agreement or
  disagreement, or produce a source-auditable evidence matrix. Not for replacing
  a requested single-paper reading, making claims from titles/abstracts alone,
  searching for papers when none are supplied, or pooling unlike datasets,
  materials, pollutants, dyes, metrics, or experimental budgets.
---

# Evidence-Aligned Paper Comparison

## Harbor runtime contract

This is an executable comparison workflow, not a set of prepared answers. Work only from the actual run inputs; do not assume any paper's content from a filename, domain label, or this package's examples.

1. **Read the complete input contract before analysis.** Read `/input/case.json`, `/input/task.md`, `/input/comparison-workorder.json`, every supplied file under `/input` (including nested corpus files), and `/input/environment/resources.yaml` if present. Inventory the files and identify the actual corpus, requested paper set, question, required fields, output format, allowed status values, and any exclusions. Read originals rather than relying on pre-extracted summaries when originals are present. Never replace missing input with internet knowledge or remembered facts.
2. **Honor the output contract literally.** Copy the exact `case_id` from the input. Preserve every required `output_contract` key, nesting, type, and enumerated value; do not rename, omit, or silently fill a required field. Do not add keys where the contract forbids extras. Use the contract's missing/unknown representation; if none is defined, state the limitation in an allowed explanatory field and ask for a human decision rather than inventing a value. Create `/app/output/result.json` with the contract-compliant case result and any required editable comparison artifact(s). Do not put a prebuilt `result.json` or formal case answer in this Skill package.
3. **Work and write only in the runtime locations.** Use `/app/work` for temporary extraction/analysis and `/app/output` for final results. Save an honest partial result early when work is long-running, then update it. Never claim a PDF, table, figure, calculation, or tool was inspected unless it actually was. The actual supplied papers and workorder are the authority; a contradictory topic label is not evidence.
4. **Keep two statuses distinct.** Track material readability (`parse_status`: `ok`, `partial`, or `failed`) separately from task completion (`case_status`: `completed`, `partial`, `blocked`, or `failed`). Map these into the exact contract's allowed fields/enums. If the contract is strict, do not inject unsupported keys; explain any status that cannot be represented in a permitted field in the accompanying report.
5. **Respect execution limits.** The run is budgeted at 64 model requests, 900 seconds, and 16,384 tokens per response. Prioritize input inventory, a complete source-linked matrix, comparability gates, and a bounded synthesis. Do not invent benchmark results, tool availability, or author-provided evidence.

## Trigger and scope

Use this Skill for a task that compares at least two supplied papers against one research question or workorder. The required core is a shared-field matrix with provenance, a comparability assessment, and a synthesis whose claims are bounded by the evidence. A single-paper summary alone is not completion. The concrete interface requires reading `/input/comparison-workorder.json` and the whole supplied corpus, and recording exact `source_document_id` and `paragraph_id` for each evidence-bearing matrix value.

If the user asks for a single-paper read, translation, literature search, or a different output as well, perform only the requested compatible parts and keep the multi-paper comparison separate. Do not silently expand scope. Do not search externally unless the workorder explicitly requires it and permitted tools are available; label external material separately from the supplied corpus.

## Core invariants

- **One definition per column.** Define each shared field and its extraction rule before comparing papers; do not make similarly named but substantively different fields appear equivalent.
- **One paper per value.** Each reported value stays attached to its own exact source document, paragraph and locator. Never transfer a value across papers or turn an inference into a reported fact.
- **Raw and normalized values coexist.** Preserve source wording/value and unit, then put any normalization in a separate field with conversion rule and calculation. Never overwrite the source value.
- **Missing is a result.** Distinguish `not_reported`, `not_extractable`, `not_applicable`, `ambiguous`, and `conflicting`; do not use zero, blank, or an assumed common condition as a substitute.
- **Comparability precedes synthesis.** Test task, metric, units, material, pollutant, and budget, plus dataset/sample, protocol, method, comparator and conditions where relevant. Retain noncomparable and unreported cases. Do not pool unlike datasets or dyes.
- **Conclusions are conditional.** State what agrees, differs, or remains unknown only for the compared evidence and subgroup; do not infer causality from cross-paper differences or count papers as votes.

## Workflow

### 1. Inventory and define the question

Create an input manifest with each supplied document's exact `source_document_id`, filename/path, document type, version/duplicate relationship if directly verifiable, and parse status. Use identifiers exactly as supplied. If an input lacks a `paragraph_id`, assign a deterministic local ID by source order (for example, `derived:p0001`) and explicitly mark it as derived rather than source-native; retain page/section/table/figure locators. If even stable paragraph segmentation is unavailable, leave the anchor unresolved and mark the value not extractable instead of fabricating an ID.

Translate the workorder into a short comparison contract: research question, target outcome(s), included/excluded documents, unit of comparison, requested fields, requested synthesis, and output constraints. Resolve ambiguous terms using the workorder and papers; list unresolved ambiguity. Verify the papers address the same question before asserting a common comparison set. Split the set into relevant, partially relevant, and unrelated; do not force unrelated papers into a matrix of comparable findings.

### 2. Define the shared schema before extraction

Load `references/field-dictionary.md` and use its common definitions. Add a task-specific field only when necessary, define it once for all papers, and record any definition change. Extract document identity, question/task, material or population, data/sample, method, controls/baseline, conditions, outcomes/metrics, findings, limitations, and budget when relevant or required by the workorder. Preserve the original granularity: an experiment-specific result is not a paper-wide result.

For each field/value, record at minimum: `field_key`, reported value or explicit missing status, unit/operational definition where applicable, normalized value and normalization note (if any), `source_document_id`, `paragraph_id`, precise locator (page plus section/table/figure when available), short source excerpt or faithful evidence note, and extraction uncertainty. Prefer result tables, methods, and relevant main-text passages over abstracts for detailed values; if the requested source is an abstract, identify it as such. A short excerpt should be sufficient to find the claim, not a substitute for the source.

### 3. Extract independently, with evidence

Read every paper independently before cross-paper reconciliation. Do not fill a paper's cell from another paper's citation, a review, a search snippet, or a shared field expectation. Capture literal reported conditions and result values before normalizing them. Distinguish what authors measured, what authors concluded, and what this Skill infers.

For each quantitative result, capture endpoint, value, unit, direction/meaning, sample or dataset, comparator/baseline, split/protocol, and conditions that define the result. Record the paper's metric definition or formula when available; identical metric labels do not prove identical definitions. For statements from charts/images, use a supplied readable source or permitted extraction tool; do not estimate a value visually unless the task explicitly permits it, and then label it as an estimate with method and locator. If PDF/OCR/table parsing is uncertain, preserve the readable text and mark affected cells `not_extractable` or `ambiguous`.

### 4. Decide comparability before quantitative synthesis

Build a pairwise (or explicitly partitioned subgroup) comparability ledger for every paper pair that could support a shared claim. For each mandatory dimension in the workorder—**task, metric, units, material, pollutant, and budget**—assign `comparable`, `partially_comparable`, `non_comparable`, `unreported`, or `uncertain`, with the actual paper-specific values, anchors, and reason. Also test data/dataset and version, population/sample, protocol and split, experimental conditions, method/baseline, time horizon, and outcome direction when relevant. State what “budget” means for this task (for example, compute, time, cost, or experimental resources); if the workorder does not define it, record the ambiguity rather than guessing.

A dimension is comparable only when the operational definitions and context align, or an explicit valid conversion is recorded. Unit conversion alone does not make endpoints equivalent. A partial match permits a clearly labelled subgroup or narrative comparison, not an unqualified pooled estimate. If any central dimension is noncomparable, unreported, or uncertain, do not pool those values; explain which missing match blocks synthesis and retain the paper in the descriptive matrix. In particular, never pool unlike datasets, materials, pollutants, or dyes merely because a metric name or direction matches.

Quantitative pooling is allowed only when the task explicitly calls for it, relevant comparability gates pass, compatible effect estimates and uncertainty data are available, and the method is justified. Do not calculate a meta-analytic estimate from headline values alone when variance, sample sizes, or dependence structure needed by the method are missing. Otherwise provide a stratified or narrative synthesis and state that no pooled estimate was justified.

### 5. Compare findings and explain disagreement

Compare like-with-like outcomes only, with comparator, metric direction, unit, and context stated. Classify each relationship as `consistent`, `partly_consistent`, `conflicting`, `not_comparable`, or `insufficient_evidence` (map to contract enums if necessary). Keep effect direction distinct from effect magnitude and statistical significance; do not interpret “not significant” as “no effect.”

For disagreement, use an evidence-backed explanation category: task/outcome definition, sample/material/pollutant, dataset/version/split, method/baseline, conditions, metric/unit, budget, reporting location, or unresolved. Cite the supporting paper-specific anchors for both sides. A proposed mechanism or cause not directly tested in the papers must be labelled as a hypothesis, not a finding. If the same paper's prose, table, abstract, or version conflicts, retain both locations and mark the discrepancy; do not choose one silently.

### 6. Integrate without overclaiming

Write a concise synthesis answering the workorder's question. Organize it as: (a) findings supported within the comparable subset, (b) conditional differences and the documented dimensions associated with them, (c) evidence gaps/noncomparables, and (d) a bounded conclusion. Attach source IDs and paragraph-level anchors to every material claim. Report the denominator and which papers contribute to each subgroup; do not let a paper that lacks a reported result count as support or opposition.

Separate direct observations, author interpretations, and cross-paper synthesis. Treat study design/measurement limitations as limits on inference, not as proof that a result is false. Never generalize beyond the supplied corpus, target materials, conditions, metric, or population. Do not claim novelty, consensus, superiority, causal explanation, or certainty unless the included evidence directly supports that wording.

### 7. Produce the result and audit it

Return the contract-compliant `result.json` plus the requested comparison artifact. If the workorder leaves format open, a Markdown report is suitable; include a compact common-field matrix, the comparability ledger, synthesis, limitations, and a source/verification ledger. Each evidence-bearing matrix row must include exact `source_document_id` and `paragraph_id`. Use explicit missing-status tokens in cells and keep all documents visible, including noncomparable ones. Do not fabricate a sample result for the package's minimal example or insert any formal test-case answer.

Before finishing, run the checks in **Validation**. Include source identifiers, run status, uncertainty, and relevant change/normalization notes in the fields allowed by the contract. If a required artifact cannot be produced, mark the case partial/blocked as allowed and name the exact failure and human handoff point.

## Minimal call and output shape

At runtime the platform supplies the real files and invokes the Skill. The call and content-free output outline are in `references/minimal-example.md`; they are illustrative only, not a research result or formal test answer. The real result must follow the current case's exact contract.

## Validation

A result is ready only when all applicable checks pass or failures are disclosed:

1. **Input coverage:** every supplied corpus item is accounted for as included, partially relevant, excluded with reason, duplicate/version, or unreadable; the requested question and fields are represented.
2. **Contract integrity:** exact input `case_id`; every required output field, type and enum; no invented defaults or prohibited extra keys; files are written only to allowed runtime paths.
3. **Cell provenance:** every reported value has a matching source ID, paragraph ID, locator, and evidence note; verify the source ID belongs to the cited document and the anchor supports that cell. Derived IDs are labelled. Missing values have explicit, distinct statuses.
4. **Alignment:** original values and units are preserved; all transformations have a stated conversion and reproducible arithmetic; metrics, baselines, datasets, materials, pollutants, and budgets are not silently equated.
5. **Comparability gate:** task, metric, units, material, pollutant, and budget have explicit pairwise assessments; all noncomparable/unreported conditions remain visible; no incompatible pooling occurred.
6. **Claim audit:** each synthesis claim links to its supporting and, where present, contrary evidence; agreement/conflict classification matches the compared conditions; speculative explanations are labelled; conclusion scope does not exceed the evidence.
7. **Status and uncertainty:** parse failures, unreadable figures/tables, missing fields, contradictions, and unperformed checks are disclosed; `parse_status` and `case_status` are not conflated.

Maintain an explicit verification ledger (`check`, `pass`/`fail`/`not_applicable`, evidence or reason). Do not mark a check `pass` merely because the corresponding prose exists.

## Failure modes and degradation

| Symptom | Likely cause | Action |
|---|---|---|
| Workorder or corpus file missing | Incomplete case mount or wrong input path | Re-inventory `/input`; do not infer missing contents. Produce only a contract-valid partial result and identify the missing path. |
| PDF text is empty, garbled, or layout-dependent | Extraction/OCR failure or scanned pages | Use only tools listed as available in the actual resources file; inspect the affected original pages if supported. Mark affected fields `not_extractable`, keep readable evidence, and request human OCR/review. |
| Figure/table value cannot be verified | Low-resolution image, missing caption, or ambiguous axes | Do not estimate or backfill from another source. Record the figure/table locator, mark the value uncertain/unextractable, and state what visual evidence is needed. |
| Paper is off-topic or a different version | Broad title match, scope mismatch, or duplicate preprint/published version | Keep it in the manifest; exclude it from the relevant synthesis with a reason or compare versions explicitly. Never count duplicate versions as independent studies. |
| Metric labels look identical but definitions differ | Different endpoint, averaging, threshold, scale, or direction | Record both definitions and mark partial/non-comparability; separate the subgroup or avoid quantitative synthesis. |
| Results appear to conflict but cause is unclear | Hidden context or insufficient reporting | Preserve both anchored results, classify as unresolved, list missing comparison dimensions, and do not force a causal explanation. |
| Time or request budget is nearly exhausted | Excessive narrative or low-priority detail | Degrade in this order: (1) retain contract-compliant result and document manifest; (2) complete mandatory fields, exact anchors and six-dimension comparability ledger; (3) provide concise bounded synthesis, explicit gaps and verification ledger. Never remove provenance or invent a completed check. |

## Reusable resources

- `references/field-dictionary.md` defines the shared field semantics, missingness labels, comparability statuses, and evidence record.
- `references/minimal-example.md` shows the invocation and a deliberately content-free output shape; it is not an answer to any platform case.
