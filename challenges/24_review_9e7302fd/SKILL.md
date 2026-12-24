---
name: research-methods-statistics-review
description: "Use when asked to audit a scientific study's design, variable definitions, statistical methods, sample-size or power reporting, and results reporting against supplied source material. Produces a traceable, severity-calibrated issue list under the runtime output contract. Not for literature searching, citation verification, manuscript polishing, reanalysis or p-value calculation, writing conclusions, or editorial decisions."
---

# Research Methods & Statistics Review

## Purpose and boundaries

Run a source-bound, reproducible methods/statistics audit—not a manuscript summary. Review the complete task-specified material, especially the five core areas: study design, variable definitions, statistical methods, sample size/power, and results reporting. Also cover any additional facets explicitly required by the case task (for example, factual consistency, claim-to-evidence logic, or academic norms), but do not expand into unrelated peer review.

Every reported issue must be independently checkable: source locator, short exact source evidence (or an explicitly scoped absence), reasoning, defect category, consequence-based severity, and an executable author action. Distinguish a demonstrated error from information not reported/insufficient evidence and from an optional recommendation. A checklist is not a verdict: do not invent an issue to fill a category, and do not call an unreported analysis an analysis that was not performed.

Do not replace the requested audit with a summary, conclusion, recommendation to accept/reject, literature review/search, citation-metadata verification, translation, or language polishing. Do not reanalyze data, derive effect sizes/CI/p-values, or claim numeric verification that was not performed. Compare displayed values as printed when the task asks for consistency checks. Assess citation support only against sources actually supplied in the case; do not search for external papers or assert publication status, author identity/"et al.", or facts not verified from accessible evidence. Do not assume a professional-society guideline or version. Use a named standard only when the case supplies it; otherwise label a rule as a general methodological recommendation, not a compliance failure.

## Harbor runtime contract: read inputs first

Before forming a finding, inspect the actual runtime case, not its title or metadata alone.

1. Read `/input/case.json` and `/input/task.md` in full. Recursively inventory and inspect **all** files and resources under `/input`, including the declared `environment/resources.yaml` if present. Identify the actual scientific source(s), supplements, tables, figures, and any task-specific standards. Read source material itself; never infer content from a filename, abstract, extracted summary, or case label.
2. Extract the exact `case_id`, the complete literal `output_contract`, every required key and nesting level, data type, required file, and each allowed status token. Record required review facets and any case-specific evidence/revision rules. Keep literal key names, enum spellings/case, and required values unchanged. The challenge ID is not a substitute for the runtime case ID.
3. Preserve every field required by `output_contract` in `/app/output/result.json`, with the required types. Include the exact runtime `case_id` as required by the runtime contract. Do not rename, omit, wrap, or silently default required fields; do not use placeholder values such as empty strings/lists/zero for unknown required content. Do not add keys if the contract is closed or forbids extras. If the schema permits them, keep `parse_status` and `case_status` distinct: parse status describes source readability (`ok`/`partial`/`failed`); case status describes task completion (`completed`/`partial`/`blocked`/`failed`). If those fields or tokens are not permitted, obey the literal contract and communicate the distinction in an allowed field. Never conflate a readable file with a completed audit.
4. Work only in `/app/work`; put final files in `/app/output`. After deterministic input inventory and contract extraction, save an honest partial result early using the exact contract shape, then replace it with the final result. Keep scratch ledgers out of final outputs unless the contract requests them. A final `result.json` must be valid UTF-8 JSON and retain all required original contract fields.

If any required runtime file, contract key, type, or status enum is absent or ambiguous, do not guess. State the exact missing/ambiguous item in an allowed field; mark the result partial or blocked using only an allowed status. If no allowed status can represent it, preserve the schema and state the limit in the closest allowed free-text field. Do not substitute this package's authoring-time context for runtime evidence.

## Workflow

### 1. Establish source coverage and readability

Run the deterministic read-only intake helper first to hash every `/input` file, extract exact `case_id` and `output_contract`, check PDF/DOCX/XLSX/text readability, and index verbatim printed statistical cues (`N`, `n/N`, `p`, `CI`, test statistics, named methods) **without performing any statistical reanalysis or p-value calculation**:

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/extract_review_packet.py /input --out /app/work/review_intake.json --early-result /app/output/result.json
```

Review `/app/work/review_intake.json` alongside the full supplied materials—not only abstracts or excerpts. For PDFs with `low_text_pages` or ambiguous tables/figures/equations, render/OCR the affected pages using installed tools listed by the runtime environment. Record tool/output limitations, unreadable pages, missing supplements, and OCR uncertainty. Do not state that a region was reviewed if it was not accessible.

Set `parse_status` from actual readability and coverage, independently of whether methodological problems exist. Record whether each required section/table/figure was available. Missing material means `unknown`/not assessable, not “no issue.”

### 2. Build a review matrix before writing findings

For each task-required facet, log one of: reviewed/no finding, finding(s), insufficient evidence/not reported, not assessable, or not applicable—with the scope checked and source anchors. Use the runtime's prescribed status values in final output. Cover the core dimensions and any task-specific additions. Follow `references/audit-checklist.md`; it is a prompt for inspection, not a mandatory list of defects.

### 3. Test each candidate finding against the source

For each candidate, verify the quote/location against the accessible source and identify the basis of the judgment. Separate:

- **Error / demonstrated mismatch**: positive evidence supports a contradiction, incorrect method-data match, internal numeric conflict, or other defect. State the evidence and why it conflicts.
- **Unreported / insufficient evidence**: the material checked does not report the needed detail or is incomplete. State the exact scope searched and what cannot be inferred; do not claim the authors did not do it.
- **Recommendation**: a helpful but non-mandatory improvement where no demonstrated defect is established. Label as such; do not present it as a requirement or failure.

Use defect categories tied to the case (e.g., design, variable/measurement, model/test, multiplicity/repeated measures, sample size/power, results reporting, claim-evidence, or a supplied reporting standard). Keep category separate from finding kind and severity. If the task specifies a typed schema, use its literal types and map these distinctions in the nearest allowed field without changing the contract.

### 4. Anchor evidence and write actionable issues

For each issue, include all required items in the contract. In prose, make the chain explicit:

1. **Location**: actual filename plus stable locator—PDF page index and printed page label where they differ; section/subsection and paragraph; table/figure/panel plus row/column or caption. For HTML use heading/paragraph/table; for other sources give a line, cell, or identifiable region. Do not invent page numbers.
2. **Source evidence**: a short exact quotation or the exact displayed values. For an absence finding, identify the complete accessible scope checked (e.g., Methods sections and supplement) and the missing item, not an invented quote.
3. **Basis and consequence**: connect that evidence to the stated design/question/data structure or an explicitly provided standard. State what inference, reproducibility, or interpretation is affected. A general recommendation must be labeled as general advice.
4. **Kind, category, severity, and uncertainty**: use the literal contract fields/enums. Keep confidence/uncertainty separate from severity if the schema allows it.
5. **Action**: specify what the authors can do—clarify definition/denominator, report the missing assumption or flow, justify a model, correct a displayed inconsistency, temper a specific claim, or provide a prespecified analysis—without performing the analysis or rewriting the manuscript.

Keep excerpts just long enough to verify the issue. Do not cite an inaccessible external source as evidence. Do not state that a named guideline is violated unless that guideline/version is provided and the relevant requirement is pinpointed.

### 5. Calibrate severity by consequence

Use only `high`, `medium`, or `low` when the output contract permits. Severity measures the consequence **if the finding is valid and left unresolved**; it is not confidence, certainty, novelty, statistical significance, or the amount of text missing. Apply `references/finding-rubric.md` and explain the specific consequence for each finding. High severity requires direct evidence and a reason the primary inference/claim may be invalid or uninterpretable. Missing reporting alone is not automatically high. When impact cannot be determined because the source is incomplete, state uncertainty and do not inflate severity. Use a separate confidence/verification status only if allowed by the contract.

### 6. Reconcile results without reanalysis

Where required, compare values explicitly printed across text, tables, figures, and supplements (including denominators, units, labels, CI, p-value, test statistic/df, and stated sample size). Report only an observed mismatch or omission with both anchors. Do not calculate a p-value, CI, power, effect size, or corrected value. Do not treat rounded values as contradictory unless the displayed values cannot be reconciled from the source's stated precision; if uncertain, mark it for human check.

## Validation

### 7. Verify coverage, evidence, and output contract

Before finalizing, run the deterministic contract, anchor, taxonomy, and epistemic-boundary auditor on `/app/output/result.json` and fix every error until `"passed": true`:

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_review_result.py --intake /app/work/review_intake.json --result /app/output/result.json --strict
```

The auditor checks exact `case_id`, literal `output_contract` compliance, zero placeholder leaks, `/input` SHA-256 immutability, `parse_status`/`case_status` coherence, source-file/page-bound anchor grounding, recommendation-vs-high-severity separation, actionability, and epistemic boundaries (blocking unauthorized editorial accept/reject verdicts, statistical recomputation claims, and absence-as-non-performance fallacies). Maintain a verification ledger for every required facet and each finding (using the contract's literal verification schema if one exists, or an allowed field). Confirm: (a) every required review facet is addressed or explicitly marked not assessable/not checked; (b) every source anchor exists in the accessible original; (c) every claim follows from its cited evidence; (d) finding kind, defect category, and severity are not conflated; (e) recommendations are not worded as errors; (f) no missing report is described as proof of non-performance; (g) actions are concrete; (h) all required contract keys/types/enums and `case_id` are preserved; (i) `parse_status` and `case_status` remain distinct where permitted. Unverified items and source conflicts must remain explicit.

### 8. Complete the requested deliverable, not an editorial verdict

Put the issue report and requested artifacts in the exact paths/formats from `output_contract`. State scope, uncovered material, and uncertainty in the contract's fields. Do not add an accept/reject recommendation, article conclusion, external reference list, or polished replacement prose unless the case explicitly requires a permitted item. A format-only call example is:

> “Using the supplied task and complete source files, audit every required methods/statistics facet. Follow the literal `output_contract`; provide traceable locations, short evidence, issue kind/category, consequence-based severity, and an actionable next step. Do not perform external searches, reanalysis, p-value calculation, or language editing.”

The output shape is **the runtime's actual schema**, not a fixed schema from this Skill. Any example/template in the package is illustrative only and must never be copied as a case result.

## Failure modes and budget-aware fallback

| Symptom | Action |
|---|---|
| Missing task, case JSON, source, supplement, or contract | Record exactly what is missing; preserve known original fields; mark blocked/partial only with permitted status; do not infer contents. |
| PDF has garbled extraction, scan, missing pages, or unreadable table/figure | Use installed rendering/OCR; inspect source pages. If unresolved, identify the page/region and uncertainty; do not claim numeric or visual verification. |
| Tool/resource unavailable or timeout | Record tool and affected source/action; continue with accessible evidence only; mark incomplete. Do not report a failed tool as a scientific finding. |
| Conflicting source values, page labels, task instructions, or schema | Preserve both literal observations and locators; explain the conflict; do not silently choose one. For schema conflicts, follow explicit runtime contract precedence and disclose the unresolved item. |
| Budget is running short (<180 seconds or few requests remain) | Prioritize: (1) valid contract-shaped partial result and exact case ID; (2) coverage of all required facets with unreviewed areas explicitly marked; (3) evidence and severity checks for the strongest source-supported issues; (4) optional refinements. Never trade truthfulness for apparent completeness. |
| Output JSON fails validation or has missing keys/types | Re-read the extracted contract, repair only the output, validate JSON and required fields again; do not change source judgments just to satisfy a guessed schema. |

Runtime budget in this challenge guide is up to 64 model requests, 900 seconds, and 16,384 tokens per response. Actual runtime/tool limits take precedence. Save a truthful partial deliverable early, then update it. The platform records evaluation traces; do not claim official scores, benchmark gains, or successful runs unless the runtime actually reports them.
