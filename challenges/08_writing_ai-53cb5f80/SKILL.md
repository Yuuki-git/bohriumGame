---
name: contextual-edit-problem-triage
description: Use when a scientific-writing review must assess each supplied script-flagged candidate in a complete Word manuscript against the author's edit scope, locked text, and research context, producing one binary edit-problem judgment with traceable evidence and a handling direction. Not for rewriting or polishing prose, AI-authorship/style detection, literature or fact search, general manuscript editing, or inventing candidates beyond the supplied list.
---

# Contextual Edit-Problem Triage

## Purpose and hard boundaries

Determine whether each item in the supplied candidate list is a genuine editing problem in its actual research context. A script hit describes a surface feature; it is not proof of an error. Return exactly one `应修改` or `应保留` judgment for every supplied candidate, with its observed feature, contextual function, source-grounded reason, and a direction that does not rewrite the source.

This is diagnosis and handling guidance only. Never produce replacement prose, edit the manuscript, alter a locked span, or comment on unlisted text as a new candidate. Do not add, split, merge, renumber, or silently drop candidates. Preserve normal definitions, operational terms, method order, evidence qualifications, negative findings, uncertainty, scope limits, and conclusion boundaries even when their wording matches a heuristic pattern. Do not infer AI authorship or treat regularity, parallelism, transitions, lists, comparisons, or emphasis as inherently defective.

## Harbor runtime contract — first action

1. Before judging, read `/input/case.json`, `/input/task.md`, and inventory and inspect **all** files under `/input` recursively. Read the actual output requirements and `output_contract` wherever supplied, the complete Word document, candidate list/labels/anchors, author instructions, editable range, locked text, and research-design/terminology notes. Use available Word/DOCX extraction or rendering tools; do not claim visual highlighting or layout was checked unless it was actually inspected. Record the exact `case_id`, source version, candidate inventory, required result shape, field names/types/enums, output path, and permitted status values.
2. Preserve the actual contract exactly. The runtime result must have the required outer fields `case_id`, `result`, `evidence`, `status`, and `uncertainties`, **and** satisfy every field, nesting rule, type, enum, and delivery requirement in the complete runtime `output_contract`. Keep any additional required contract fields. Do not add an `output_contract` property unless that contract explicitly requires it; do not replace its schema with this Skill's preferred shape. Write the actual machine-readable result to `/app/output/result.json` if that is the specified path. Never place a prepared case result in this package.
3. Do not silently fill unknown contract values with blank strings, empty lists, zeroes, or assumed defaults. If task instructions and contract conflict, satisfy explicit machine schema where possible and disclose the conflict and affected fields in `uncertainties` and `status`.

## Workflow — scope and decision procedure

### 1. Establish the authoritative candidate set

First run the pure-stdlib OOXML Word (`.docx`) and candidate-list inspector to hash all `/input` files, extract exact `case_id` and `output_contract`, parse every Word paragraph, table, `<w:highlight>`/`<w:shd>` highlight span, native Word comment (`word/comments.xml` + `commentRangeStart`/`End`), tracked change, and lock-span cue, and anchor supplied candidate IDs with surrounding context windows:

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/inspect_docx_candidates.py /input --out /app/work/triage_intake.json
```

Create a working inventory (under `/app/work` when available) containing each input candidate ID exactly as written, its candidate text/anchor, corresponding manuscript location, source-file/version, editable-range membership, lock status, and any source mismatch. Reconcile the list against the complete Word manuscript and author scope. The candidate list is the sole universe of verdicts; the Word manuscript and surrounding context are evidence, not permission to add candidates.

For the fixed benchmark cases, use the case supplied at runtime and check expected coverage as a sanity check: C01 has 8 candidates, C02 has 8, and C03 has 12. The actual IDs and anchors in the input are authoritative; do not manufacture ID patterns or substitute a remembered list. P01 is public synthetic research material for development only, not a fixed-case answer key. Do not include P01 or fixed-case decisions in this package.

If a candidate is outside the author's authorized edit range or lies in explicitly locked text, do not edit or recommend weakening it. Record the scope/lock evidence; use `应保留` as the handling verdict where a verdict is required, while explaining that this is an authorization boundary if the scientific function cannot be assessed. If a candidate cannot be located, has conflicting IDs, or its text is unreadable, do not guess. Preserve the full assigned ID inventory, report the precise discrepancy, set the contract-compatible incomplete status, and identify the candidate in `uncertainties`. If the contract still requires a binary value for every candidate, use `应保留` only as a no-change hold pending review, and explicitly distinguish that safe hold from a completed semantic judgment.

**Checkpoint:** the output candidate IDs must equal the input IDs as a multiset: no missing, duplicate, additional, or altered ID. No source edit is authorized by this Skill.

### 2. Read the context required by function

Inspect the full target sentence/paragraph and enough surrounding sections to identify what the expression does. Read the method, results, discussion, limitations, definitions, and author-provided design notes as needed. Separate (a) the observable form, (b) the passage's contextual function, (c) the evidence supporting the decision, and (d) the handling direction. First record the surface feature without labeling it defective. Then ask whether it impairs clarity, precision, evidence alignment, or author-authorized style goals in this context. Apply the binary label only after that reasoning.

Use case context as a reading priority, not as a hidden answer key:

- **C01, medical review (8 candidates):** check populations, clinical setting, intervention/exposure, outcomes, study type and evidence strength. Protect clinical applicability, subgroup/setting limits, causal qualifications, and uncertainty. Distinguish harmless transitions or degree ordering from language that actually obscures or overstates those boundaries.
- **C02, ecology paper (8 candidates):** cross-check Methods, Results, Discussion and limitations. Distinguish separate measurements that corroborate one another from redundant restatement; preserve result direction, exceptions, uncertainty, and explicit limitations. Because the study is observational, do not let a managerial inference become a causal prescription unsupported by its design; also do not mistake a bounded management implication for an editing problem merely because it is cautious or conditional.
- **C03, sociology project (12 candidates):** read the whole proposal and its research question, not only adjacent sentences. Check proposition scope, ethics and participant protections, theoretical definitions, method sequence, planned versus completed work, evidence sources, and limits on inference/value claims. Preserve theoretical framing, ethical safeguards, and method order when those are doing substantive work rather than padding.
- **P01:** if supplied, treat it only as public synthetic development material. It may be used for a clearly labeled local practice run, but no fixed-case answer, private label, or result is to be copied into this package.

### 3. Decide with a minimal-change counterfactual

For each candidate ask:

1. What exact feature is observable in the original wording (e.g. a comparison, signpost, list, emphasis, repeated phrase, or qualification)? Describe it neutrally, not as an AI diagnosis.
2. What work does it perform here: definition, method/order, evidence comparison, transition, limitation, scope condition, inference, ethical boundary, emphasis, or no distinct function?
3. What exact nearby or distant source evidence supports that function and the decision? Does the wording create a real, locally identifiable problem relative to the author's stated scope, or is the apparent pattern necessary/accurate in this context?
4. If judged `应修改`, identify only the minimal surface feature to review and state what meaning, qualifier, method relation, or boundary must remain. Give no proposed replacement, rewritten clause, or alternative wording. If judged `应保留`, state what function/information must remain intact and that no change is recommended.

Choose `应修改` only when a specific, source-grounded editing problem is demonstrated and a local direction can be given without weakening a protected function. Choose `应保留` when the candidate is accurate, functional, required by the author's lock/scope, or not shown to be a genuine problem. Never decide from a regex hit, a style stereotype, or a desire to make prose sound uniform.

### 4. Build a traceable evidence chain

Every candidate entry must connect: **candidate ID → observed feature → contextual function → source anchor(s) → reason for binary judgment → handling direction**. Cite the actual filename and stable location (section/heading, page or paragraph only if the source/tool exposes it, and candidate ID or a short text cue). Include a short verbatim excerpt from the manuscript where useful; quote only the minimum needed. Keep manuscript evidence distinct from instructions, the candidate list, and the reasoning. Never invent page numbers, section names, quotations, highlights, measurements, citations, or design facts. If DOCX extraction loses highlight/run boundaries, state which representation was inspected and what could not be verified.

The per-candidate output must include, under the exact runtime contract's field names and nesting, at least these semantics: original candidate ID; observed expression feature; exactly one binary verdict (`应修改` or `应保留`); contextual function; traceable manuscript evidence; and handling direction. The outer `evidence` field must also meet its contract and point back to the original source. Do not use the evidence field to smuggle in a rewrite or an unlisted issue.

### 5. Status, uncertainty, and early saving

Keep source readability separate from task completion if (and only if) the actual contract has fields for both. Use only its permitted status vocabulary. A successful status requires all assigned inputs inspected, all candidates reconciled once, all required evidence/fields present, scope respected, and contract validation passed. Use a contract-compatible partial/blocked/unable/failed state when a necessary file, candidate anchor, scope instruction, or output requirement is missing or conflicting. Explain the exact missing item, location, effect, and next human action in `uncertainties`; do not claim complete semantic review when evidence is unavailable.

After contract and input inventory, write an honest partial result to the required output path early if the contract permits it; update it after the full review. Do not write outside `/app/output` for deliverables or `/app/work` for scratch files. Never include a private/fixed answer, a fabricated P01 result, model score, platform result, or unsupported A/B claim.

## Validation

Before finalizing, verify all of the following against the actual files and contract:

1. **Contract:** exact `case_id`; outer required keys; all runtime `output_contract` keys, nested shape, types, enums, file/path rules and any exact literals. No guessed default or missing required field.
2. **Candidate set:** output IDs match the input candidate IDs exactly once; fixed-case count sanity check is met where applicable; no candidate is created from adjacent unlisted text; no source content is edited.
3. **Binary decision:** every assigned candidate has exactly `应修改` or `应保留`, with no third label or mixed verdict. Record inability or safe hold separately in status/uncertainties where the contract permits.
4. **Reasoning completeness:** each item names an observed feature, contextual function, source-supported reason, and actionable but non-rewriting direction; a pattern match alone never supports the verdict.
5. **Evidence traceability:** anchors and quoted snippets are actually present in the supplied source; source evidence is distinct from prompt/rubric language; no location or claim is fabricated.
6. **Boundary protection:** only supplied candidates were assessed; edits/replacements are absent; locks and editable range were honored; definitions, method sequence, negative findings, qualifications, evidence limits, and conclusion scope are not proposed for deletion or weakening without source-grounded justification.
7. **Case context:** C01 clinical scope/evidence boundaries; C02 results/limitations/measurement corroboration and observational inference; C03 proposition/ethics/theory/method/evidence boundaries were considered when relevant.
8. **Truthful status:** all uncertainty and tool limitations are disclosed; no claim of completed parsing, highlight inspection, runtime validation, M02, fixed-case performance, platform evaluation, A/B score, or gain unless actually performed.

Run the deterministic structural, immutability, placeholder, and anti-rewrite validator before finalizing (it checks structure/coverage/immutability/non-rewriting only and never infers verdicts from words, phrases, regex hits, or feature categories):

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_output.py /app/output/result.json --expected-case <CASE_ID> --expected-ids <ID1> <ID2> ... --intake /app/work/triage_intake.json
```

Such structural checks do not replace semantic review or validation against the full runtime `output_contract`.

## Failure modes and degradation

| Symptom | Response |
|---|---|
| Word file or run/highlight data is unavailable | Use only an actually accessible text/rendering representation; state its limits. If the candidate cannot be anchored, do not infer the text from the list alone. Mark the run incomplete and request a readable source. |
| Candidate ID/list and manuscript disagree | Preserve the supplied inventory, record each mismatch exactly, do not remap or invent an ID, and mark the affected case incomplete. |
| Candidate occurs in locked or unauthorized text | Recommend no change; document the author's restriction. Do not let a stylistic preference override the lock. |
| A repeated or formulaic-looking expression has substantive function | Protect definitions, comparison logic, ordering, qualification, limitations, or boundary. Do not remove a necessary distinction as cosmetic repetition. |
| A conclusion sounds broad but the study is observational or limited | Compare it to design and evidence; identify the exact inference boundary, not a generic caution. Avoid both causal overclaim and blanket rejection of a supported conditional implication. |
| Context is missing or conflicting | Do not choose the convenient interpretation. Use the contract-compatible incomplete state and state which source/decision is blocked. |
| Time/token/tool budget is low | Preserve exact input IDs and contract first; save an honest partial artifact; prioritize anchor reconciliation and protected boundaries. Never call partial review complete or drop candidates silently. |
| Structural validator passes but reasoning may be wrong | Treat the pass as schema/coverage only; manually verify each source-to-function-to-decision chain. The validator never makes semantic judgments. |

## Invocation and reuse

Load this Skill for a task that supplies a complete scientific Word manuscript, a fixed candidate list/labels or anchors, author edit/lock instructions, and research context. At runtime follow the contract-first steps above; use the case's real IDs and source files rather than package examples. Do not invoke it for text rewriting, AI detection, external literature search, or open-ended manuscript editing. The Skill itself has no external dependencies; optional local validation uses Python standard library only and checks structure, not meaning.
