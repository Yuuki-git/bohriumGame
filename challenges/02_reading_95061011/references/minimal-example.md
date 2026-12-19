# Minimal invocation example (schematic)

This example documents the interface only. It contains no paper names, literature facts, test-case answers, benchmark scores, or fabricated findings.

## Input and call

The platform provides the actual `/input/case.json`, `/input/task.md`, `/input/comparison-workorder.json`, and corpus files. Invoke the Skill with:

> Use Evidence-Aligned Paper Comparison on this case. Read the complete workorder and all supplied documents, build a common-field matrix with exact source_document_id and paragraph_id, test comparability of task, metric, units, material, pollutant and budget before quantitative synthesis, retain unreported/noncomparable conditions, and obey the actual output contract.

## Output outline

The following is an outline, not a JSON instance and not a case result. Replace each bracketed instruction only with evidence from the current run; follow the actual contract even if its schema differs.

- `case_id`: exact identifier from the input.
- Contract-required result fields: all required keys, exact types and allowed enum values.
- `input_manifest`: every corpus item and its relevance/readability disposition.
- `comparison_matrix`: shared field records, each with exact source document and paragraph IDs, raw value, any separate normalized value, locator and explicit missingness state.
- `comparability_ledger`: pair and dimension decisions for task, metric, units, material, pollutant and budget, plus other task-relevant dimensions.
- `synthesis`: bounded answer with claim-level anchors, separate agreement/disagreement, noncomparables and missing evidence.
- `verification`: pass/fail/not-applicable checks with evidence or reason.
- `uncertainty_and_limits`: parsing issues, unresolved conflicts, unsupported comparisons and human follow-up.
- `status`: actual parse and task completion status, represented using the contract's permitted fields and enum values.

Do not submit this outline as a completed result. The runtime result must contain actual readings from the supplied case or an honest partial/blocked status.
