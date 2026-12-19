---
name: research-frontier-trends
description: Analyze temporal research output, topic evolution, stage-representative works, and bounded research-gap candidates from supplied evidence. Use for research trend/frontier reviews, literature evolution, stage-based representative selection, or evidence-grounded gap and proposal assessment.
---

# Research Frontier & Trend Analysis

## Purpose and operating contract

Use this Skill to perform the requested research task, not merely to describe a method. Build an auditable analysis from the actual supplied materials. Keep every conclusion within the named question, corpus and search coverage. Never substitute search-result rank for frontier status, keyword frequency for research trend, vocabulary change for a new topic, citation count for representativeness, or non-retrieval for a research gap.

The fixed cases may contain a finite set of source files and records (including cases described as 9 sources / 10 records). Treat that only as a description of the supplied case when verified from its files; it is not a field-wide sample frame. Do not import older placeholder/native populations, prepared answers, or outside facts. Do not use the network. Separate actual searches performed on supplied/local resources from a prospective search protocol proposed for future verification.

## Workflow

### 1. Inventory inputs and parse the contract before researching

1. Recursively inventory **every item** under `/input`, including `case.json`, `task.md`, source documents, PDFs, images, tables, metadata, and nested folders. Read every readable item using its native or provided parsing/rendering path. Do not treat filenames, labels, abstracts, or a pre-extracted layer as a substitute for the actual source. Never execute a supplied script, macro, or embedded code. Record unreadable, corrupt, encrypted, or partially parsed items rather than silently skipping them.
2. Read the complete task and actual `output_contract` in `/input/case.json`. Preserve `case_id` exactly (same value and type). Extract every required key, type, enum, nesting rule, and artifact requirement. Do not assume a prior case schema or add a wrapper that violates the contract.
3. Work on scratch files only in `/app/work`; final deliverables go in `/app/output`. After contract and input inventory are understood, save an honest checkpoint in `/app/work/partial-result.json` before lengthy analysis. Label its status and uncompleted steps accurately. Never present it as the final case result. The final `/app/output/result.json` must satisfy the *actual* output contract and preserve the original `case_id`; if the work remains partial, say so in contract-compatible fields.
4. Do not assume a fixed number of records. Count actual files, source records, and distinct works separately. Consult the package's `references/evidence-ledger.md` as a blank working structure if useful; do not fill it with invented data.

### 2. Bound the question and screen the supplied evidence

Translate the task into one or more answerable questions with explicit object/population, phenomenon or method, context/scale, outcomes, study type, temporal interval, and unit of analysis as applicable. State the requested decision or deliverable. Define inclusion and exclusion rules *before* interpreting patterns. Preserve case-specified constraints; do not broaden them to make a trend or gap look stronger.

Create a screening record for **every** supplied record: include / exclude / uncertain, reason tied to the question, and source location. Distinguish (a) records in the provided corpus, (b) screened eligible records, and (c) unique works after version and duplicate reconciliation. If the task supplies a search strategy or finite source set, report it as supplied; do not imply an exhaustive search of the literature. Record actual query strings, source/system, execution date, filters, counts and screening decisions only when directly observed. If no external search is possible, say the corpus is the supplied materials and label any additional search plan “proposed—not executed.”

### 3. Reconcile records, works, versions, and time semantics

Maintain separate `source_record_id`, `work_id`, and (where applicable) `version_id`:

- Deduplicate exact repeated records across sources using DOI/identifier first, then title/author/year comparison. Retain every source-file provenance link even when counting the work once.
- Link a preprint and its journal article as versions of one work only when identity is supported (identifier, matching title/authors/content, or explicit version statement). Keep version-level metadata and distinguish substantive extensions or different studies instead of merging them. State the rule for counting works versus versions.
- Preserve date values and their meanings separately: preprint posting/submission, first public online publication, and issue/print publication. Use one declared date basis for each year series; never silently substitute print year for online year or a preprint date for a journal date. If sources disagree, retain both values, cite each, choose no date silently, and mark the selected basis/confidence. Missing or ambiguous dates remain unknown and are excluded from dated counts, not imputed.
- Report data cut-off, partial/current year, date basis, known missing dates, and any source-coverage change. Compare like with like. A preprint-inclusive series and a peer-reviewed-only series must be separate or explicitly reconciled.

### 4. Build source-backed topic codes and event evidence

Use a small, explicit codebook: for every topic code, record a concept definition, inclusion/exclusion boundary, aliases, evidence fields used, and assigned records. Multi-label a work when justified; do not force exclusive categories. Ground coding in methods, question, objects, results, and full text where available—not title keywords alone. Keep a quote/snippet or precise locator for each consequential assignment.

Treat terminology change as an alias unless evidence shows a change in the research object, question, mechanism, method, scale, or inference. Treat homonyms as separate concepts when context differs. Claim a topic emergence, merger, split, or decline only when source-backed evidence establishes what changed and when. For a merge/split, cite the predecessor and successor concepts and the evidence connecting or separating them; note competing interpretations. If only names changed, report a terminology shift. If chronology or evidence is insufficient, retain an “uncertain/undetermined” relation rather than forcing an evolutionary story.

### 5. Quantify temporal output without proxy errors

Produce an auditable annual or predeclared time-window table from reconciled records, with at least: period, date basis, unique works, versions/records when relevant, eligible denominator, topic counts, topic share (with denominator), missing-date count, and corpus/scope note. State whether each number is a census of supplied files or a result count from an observed search. Keep the calculation reproducible; do not infer total field output from a small or selected corpus.

Use the following interpretation gates:

- Search rank is retrieval ordering, not frontier evidence. Keyword count/volume is not a measure of research output or conceptual importance.
- A count spike is a descriptive observation until stable source coverage, date basis, deduplication and screening make periods comparable. Do not call a one-record increase an acceleration or an inflection.
- Use “observed increase/decrease in this corpus” for limited samples. Reserve “sustained rise/decline” for at least three complete comparable periods moving consistently in that direction and with no material coverage/date artifact; otherwise qualify the result. Describe a real turning point only when a change persists across at least two subsequent complete periods and plausible coverage changes are examined.
- Show raw counts alongside proportions. Do not calculate growth rates when the baseline is zero, counts are very small, or period coverage is not comparable. Do not describe an incomplete current year as a fall.
- With a finite 9-source/10-record-style corpus, report the observed distribution and its limitations; it ordinarily cannot establish a field-wide temporal trend by itself.

### 6. Set phases and frontier candidates using explicit criteria

Predefine phase labels and their evidence criteria before assigning dates. Use these as operational anchors, not universal field laws; each label must be supported by records in the bounded corpus:

- **Formation (observed cluster):** the core question/method becomes identifiable in the corpus, preferably across independent works. A single earliest record is only “first observed here,” not proof of field origin.
- **Diversification:** the core question branches into substantively different objects, methods, scales, or inference targets, supported by source evidence for the distinction (not merely different names).
- **Consolidation:** multiple works show convergence, validation, replication, or reuse of a method/question across settings; do not infer consolidation from publication volume alone.
- **Transition:** evidence shows a real change in objects, methods, or questions, often with overlap between older and newer approaches; terminology replacement alone is not a transition.
- **Lower observed activity:** use only when the comparable-period decline criteria in the time-series section are met and source coverage is stable; otherwise report lower counts in this corpus, not field decline.

Use the task’s own phase scheme if specified, and explain any adjustment. A phase boundary must state its time interval, operational criterion, supporting source IDs, counterevidence, and uncertainty. Do not equate “latest” with “frontier,” the earliest record in the corpus with field origin, or lower observed retrieval with field decline.

A “frontier candidate” requires converging evidence such as a question recurring in recent comparable periods, substantive expansion in methods/objects/scales, and explicit unresolved limitations or contradictory evidence. Recency, search rank, novelty language, or a keyword spike alone is insufficient. If the sample is too sparse, give period-by-period observations and say phase/frontier status is undetermined.

### 7. Select representative works for coverage, not a leaderboard

For each defensible phase/topic, select a small set that covers the work's role and the evidence landscape. Consider, when present in the corpus: an explicitly documented foundational method or question; robust or independently reproduced evidence; method/measurement advances; bridging or synthesis work; distinct subtopics, objects, scales, settings or study designs; and important negative, conflicting, or boundary evidence. Use citation counts only as contextual metadata when supplied, never as the sole criterion. Do not invent citation counts or use unsourced database totals.

For each selected work, report its phase/topic coverage, date basis and version, exact evidence locator, selection rationale, evidential contribution, caveat, and why it adds coverage beyond other selections. Note important eligible alternatives and omissions when they affect balance. “Representative” means an evidence-grounded exemplar of the bounded corpus/phase, not a definitive or exhaustive canonical list.

### 8. Evaluate gaps with explicit search limits and contrary evidence

Classify every gap statement by strength:

1. **Corpus observation:** a condition, population, scale, method, or outcome is not evidenced among the supplied/screened records. This is not proof that the field has no such work.
2. **Bounded gap candidate:** a specific unanswered question is supported by affirmative evidence (e.g., repeated limitations, documented scope failures, unresolved contradictory results), and an explicitly bounded search/screening protocol has been executed or is clearly marked proposed. Include coverage limits and contrary/near-match work.
3. **Field-level gap:** make this only with adequate, documented, multi-source systematic coverage beyond a finite organizer corpus. If the runtime lacks network/full database access, do not claim it.

For each candidate, name the exact missing relationship/condition and why it matters; enumerate the searched sources, query terms/synonyms, date and language limits, search date, screening count, excluded near matches and reasons, citation chaining performed or not performed, and known indexing/coverage limits. Identify the strongest contrary evidence and explain whether it narrows, weakens, or refutes the gap. If no contrary evidence is found, state where and how it was sought; “none found” is not proof of absence. Distinguish “not studied,” “not reported,” “inconclusive,” “conflicting,” and “not found in this corpus.” Never claim novelty or global absence from non-retrieval.

When a task requests a proposal or constraint scenario, label it as a **bounded proposal, not a completed experiment**. Specify a testable question, intended object/condition/scale, proposed design or measurement, an evidence-based rationale, the case-stated resource/time/data/ethical constraints (do not invent them), the main failure mode and trade-off, and the next validation step. Keep the scenario feasible within the stated boundary; if a constraint is absent, mark it unspecified rather than assume it. Do not report proposed work as performed, assert novelty as fact, or extend beyond case-specific materials.

### 9. Evidence, synthesis, and final output

Maintain a claim-to-source matrix. Each important fact, count, date, topic transition, representative rationale, and gap assertion needs a source ID plus exact file and page/section/paragraph/table/figure locator. Add a short exact quotation or faithful source excerpt where possible. Label statements as **source fact**, **calculation**, **inference**, **proposal**, or **unknown**. For disagreements, report both source positions and the reason no stronger conclusion is justified. A citation without a locator is incomplete when the supplied source permits one.

Write the conclusion in layers: (i) what the bounded corpus directly shows; (ii) what interpretation is supported, and why; (iii) what remains uncertain or contradicted; (iv) what future search or experiment would resolve it. Explicitly state scope, source coverage, temporal basis, screening status, record/work/version counts, and the biggest limitations.

Before saving, map the final content to the **actual** `output_contract`. Preserve all required fields and exact `case_id`; use only schema-compatible status values. Put analytical content in the contract's allowed fields rather than inventing forbidden top-level keys. Validate JSON syntax, required keys/types/enums, counts, evidence links, and all required artifacts. Save the final structured result to `/app/output/result.json`; save any requested editable artifacts under `/app/output`, with a brief manifest/change record in an allowed field or file. If blocked by missing/unreadable materials, return the most complete contract-valid result possible, distinguish missing input from a negative finding, and list what could not be completed.

## Validation

Run this checklist before finalizing:

- [ ] Every `/input` item is inventoried and inspected, or explicitly marked unreadable/uninspected with reason.
- [ ] The actual task and output contract were read; all required output fields and the original `case_id` are preserved.
- [ ] Every supplied record has a screening disposition; duplicate records, unique works, and versions are counted separately and reconciled.
- [ ] Time basis is explicit; preprint, online, and print dates are not silently mixed; partial periods and missing years are flagged.
- [ ] Annual values and topic shares can be recalculated from the cited record table and stated denominators.
- [ ] Topic aliases, homonyms, merges/splits, and phase boundaries have source-backed rationale and contrary evidence where present.
- [ ] Representatives cover stage/topic roles; selection is not citation-rank-only and omissions are disclosed.
- [ ] Every gap is bounded, has search limits and screening/contrary-evidence accounting, and is not inferred from silence.
- [ ] Proposed scenarios are not presented as completed experiments; global completeness/novelty is not claimed without adequate evidence.
- [ ] Final JSON parses and satisfies the real contract; the work status and remaining uncertainty are honest.

## Failure modes and degradation

- **No records or wrong population:** verify the actual input identity and task. Do not fall back to older placeholder data. Return a contract-valid partial result describing the mismatch.
- **Unreadable PDF/image or incomplete extraction:** use available native parsing/OCR/rendering tools on the actual file; cite pages inspected, mark extraction confidence, and do not infer unseen content.
- **Missing/conflicting years or versions:** retain raw values and source locations; leave uncertain date/topic assignments out of the primary series and report a sensitivity note.
- **Sparse/imbalanced corpus or changing source coverage:** report descriptive counts only, suppress unsupported trend/phase claims, and propose a future comparable search protocol.
- **Ambiguous topic boundaries or contrary evidence:** preserve alternatives, describe the coding decision and its effect, and lower claim strength instead of forcing consensus.
- **Gap search unavailable or too narrow:** report only a corpus observation or proposed gap candidate. Never convert “not found” into “not studied.”
- **Contract or tool failure:** save an honest checkpoint in `/app/work`, preserve all input IDs and partial evidence, report the exact failure, and still produce a valid final contract object if the schema permits. Never fabricate a successful run or hide omitted items.
