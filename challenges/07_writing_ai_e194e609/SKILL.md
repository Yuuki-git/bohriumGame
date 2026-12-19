---
name: fidelity-preserving-scientific-rewrite
description: Use when a scientific manuscript contains explicitly numbered, highlighted passages that the author has authorized for fidelity-preserving rewriting, and the task requires replacement-ready prose plus a per-passage fidelity checklist. Not for AI-style detection, whole-manuscript editing, unnumbered passages, fact checking without rewriting, translation-only requests, or adding unsupported scientific claims.
---

# Fidelity-Preserving Scientific Rewrite

## Purpose and boundary

Improve the expression of the passages the author has explicitly marked for editing, while keeping the scientific content and evidential force intact. A strong result is a directly replaceable passage, not a list of editing suggestions. Editing is local: the marked paragraph may be reorganized for clarity, but unnumbered paragraphs and unhighlighted text outside the authorized target remain untouched.

The target is not to remove every cautious phrase or make prose sound uniformly assertive. Preserve necessary qualifications, negative findings, uncertainty, scope restrictions, and accurate repetition that serves a distinct function. Do not diagnose whether text was written by AI; the task is to improve the nominated text in context.

## Harbor runtime contract

1. **Read the actual task and contract first.** Read `/input/case.json`, `/input/task.md`, and inventory and inspect all files under `/input`, including the full Word manuscript and any evidence notes, glossary, editing instructions, and version/source records. Read the provided `environment/resources.yaml` and common task/output documents when present. Do not infer facts from filenames, labels, or this Skill. Record the exact `case_id`, required output fields and nesting, types, permitted status values, target-ID rules, language, and requested format.
2. **Inspect the Word target marks using an available real tool.** Identify each target by its printed ID and actual highlight/number marker, not by a keyword search alone. Inspect the whole target paragraph plus enough adjacent and section context to understand its function. When DOCX extraction tools expose runs, preserve the paragraph text and highlight/ID mapping. If only a rendered view is available, inspect that view. Do not claim a highlight, run boundary, or target was verified unless it was actually inspected. If the marking cannot be read, stop and report the specific ambiguity rather than guessing which passage is authorized.
3. **Lock the editing scope.** For the fixed cases, reconcile the target inventory against exactly E01–E08. There must be one and only one output entry per assigned target. The numbered highlighted passage is editable; adjacent unnumbered material is context, not authorization. You may adjust transitions within the target paragraph only where needed to make its replacement coherent. Do not rewrite a neighboring paragraph, title, caption, or reference entry. In C01, E01 may be retained verbatim when already clear; explain why retaining it satisfies the task rather than making a cosmetic change.
4. **Preserve the caller's output contract.** Preserve the actual `case_id`, every required outer key, nested key, type, and enum exactly as required. The public interface includes `case_id`, `result`, `evidence`, `status`, and `uncertainties`; keep any additional input-defined contract fields too. Do not rename, drop, or silently fill required fields. Do not add unsupported keys if the contract is closed. Provide the replacement text and fidelity checklist at the locations the real contract requests; if two requirements conflict, obey the explicit contract and disclose the conflict. Never put a prepared `result.json` in this Skill package.
5. **Use runtime locations and truthful states.** Keep scratch work under `/app/work`; actual result and editable deliverables belong under `/app/output`. After deterministic intake, save a contract-valid partial result early when the contract allows it, then update it after review. Distinguish source readability (`parse_status`) from task completion (`case_status`) only if the contract permits or calls for those fields; map to its exact enums. Never claim an actual Word render, semantic verification, source check, or comparison that did not occur.
6. **Do not fabricate or overclaim.** Use only the supplied manuscript and supporting materials for factual claims. Do not invent data, citations, methods, observations, participant speech, study status, or missing qualifiers. No outside search is required for this task. When a source conflict or missing fact affects a rewrite, retain a bounded version and flag the exact issue for human review rather than choosing an unsupported resolution.

## Workflow

### 1. Inventory the edit assignment

Create an input manifest under `/app/work`: files actually inspected; paper/manuscript version; task and style constraints; required output fields; and for each target, its E-ID, file/page/paragraph anchor, exact highlighted span, full paragraph, neighboring context read, and authorized edit range. Record missing or unreadable files. Do not copy the official case material into this package.

**Checkpoint:** all assigned E01–E08 IDs are accounted for, with target marks verified in the actual source. If count, ID, or highlight disagrees, mark the run partial/blocked as the contract allows and identify the discrepancy.

### 2. Build a per-target fidelity ledger before rewriting

For each E-ID, extract only source-supported propositions from the target and relevant context:

- the research object, population/sample, setting, study status, and design;
- every result, numeric value, unit, direction, comparison, and exception;
- methods, sequence, baselines/null models, and operational definitions;
- citations and the specific claim each citation supports;
- negation, uncertainty, causal strength, time, and generalization boundaries;
- whether a sentence is an observed finding, interpretation, hypothesis, plan, constructed example, limitation, or future recommendation;
- the nominated style problem (e.g. redundant restatement, generic signposting, mechanical symmetry, unsupported intensification, or awkward framing).

Keep direct facts separate from interpretation. A possible concern in an outline is not a demonstrated study limitation. Do not treat a style pattern as an error without reading its local function. Use `references/fidelity-checklist.md` for the full audit fields.

### 3. Diagnose the minimum needed change

Identify the exact words or structure that obstruct clarity in each target. Decide whether the target genuinely needs rewriting. Remove only the unnecessary wording; retain precise scientific cautions even when they sound tentative. Prefer restructuring, clearer referents, and concise transitions over synonym substitution. If the passage already meets the editing objective, retain it unchanged and document the reason (especially permitted for C01 E01).

### 4. Draft a drop-in replacement

Write a complete replacement for each target that can be pasted in place of the original. Preserve the paragraph's role, terminology, sentence-to-claim relationships, citation placement, and required language. Use English for C03. Do not add a preface, commentary, or alternatives inside the replacement text. Do not present edits to surrounding unnumbered text as part of the deliverable.

Apply the case-specific protected content:

- **C01, feasibility report:** keep concept/proposed status, validation plans, stage order, acceptance conditions, and values still awaiting freeze distinct. Do not turn a proposed system or future verification into completed validation.
- **C02, ecology paper:** preserve each trait's direction, the seed-mass exception, the null-model comparison, and the original strength of the mechanistic interpretation. Do not compress away an exception or turn an interpretation into proof.
- **C03, code-switching paper:** write in English while preserving proposal versus completed-study status, constructed examples versus observed interaction sequences, participant self-report versus observed interaction, citation attribution, and limits on generalization.

These are preservation requirements, not permission to insert case answers. Read the actual inputs and determine the concrete values and wording at runtime.

### 5. Produce the fidelity checklist and source record

For every E-ID, provide (at minimum where the contract permits): the source anchor; whether it was rewritten or retained; the original editing issue; replacement text; propositions and details that must remain true; citation/attribution check; status/claim-strength check; changed-versus-preserved note; evidence anchors; unresolved items; and a pass/partial/fail or contract-compatible equivalent with a short reason. Quote only enough source text for audit. Keep any checklist separate from the paste-ready replacement itself.

Use stable locations another reader can find: source filename and paragraph/target ID, page or section if available, plus the relevant text cue. Do not manufacture line or page numbers. If the DOCX parser does not preserve highlight markup, explain which available representation was used and its limitation.

### 6. Validate before finalizing

Run the checks in `## Validation`. Only after the target count, locality, scientific fidelity, evidence mapping, and contract are checked should the final status be set. Record actual issues in `/app/output`; do not turn unknowns into zero, blank, or success. If a required deliverable cannot be created because an input or tool is unavailable, provide the contract-valid partial result and the precise human handoff point.

## Validation

A run is ready only when all applicable checks pass or their failure is explicit:

1. **Input and scope:** the real case/task and all relevant files were inventoried; exactly the assigned E01–E08 targets were located; every ID appears once; no unnumbered passage was edited.
2. **Direct usability:** each replacement is complete, clearly mapped to its original E-ID, and usable in place without surrounding meta-commentary; retained text has a reason.
3. **Fact fidelity:** study status, objects, methods, data, numbers, units, directions, comparisons, exceptions, and terms match the source and supporting record.
4. **Evidence fidelity:** citations remain attached to the same claim and retain their attribution; no new reference or unsupported source claim was introduced.
5. **Claim boundaries:** negation, uncertainty, causal force, hypothesis/observation distinction, plan/example status, and generalization limits have not been strengthened or weakened improperly.
6. **Edit boundary:** only explicitly numbered highlighted targets were changed; contextual paragraphs were read but not edited. C01 E01 retention, if used, is identified and justified.
7. **Fidelity checklist:** each target's key propositions, evidence, change, status, and uncertainty are represented and correspond to the replacement.
8. **Contract and status:** original required outer/nested fields, types, enums, exact case ID, and deliverable locations are preserved. `parse_status` and `case_status` are distinct when allowed. Every `pass` represents a check actually performed.
9. **Honest execution record:** no claim of rendering, parsing, A/B gain, timing, or platform score without actual evidence. Unresolved items and human review needs are visible.

## Failure modes and budget degradation

| Symptom | Likely cause | Action |
|---|---|---|
| E-ID missing, duplicated, or highlight unreadable | DOCX extraction lost runs, source version mismatch, or incomplete input | Compare the actual file in an available viewer; do not guess from phrase similarity. Report the exact target gap and mark partial/blocked under the contract. |
| A target sentence looks repetitive but encodes a distinct condition | Surface-level compression hides a scope or exception | Keep the condition; rewrite only the redundant framing and re-check the proposition ledger. |
| Outline raises an unverified concern | Hypothesis or reviewer question was mistaken for evidence | Do not state it as a limitation. Keep it as an open question or future work only if the source/task authorizes that treatment. |
| Citation appears near multiple claims | The original scope of support is ambiguous | Preserve citation attachment and inspect the cited sentence/context; do not move it to a new claim. Flag ambiguity rather than broaden attribution. |
| English output becomes more definite than the source | Translation/rewrite changes modality or research status | Recheck negation, hedging, evidence source, and proposal/observation labels; restore the original force. |
| Word/highlight tools are unavailable | Runtime lacks a usable document parser/viewer | Use only tools actually listed and accessible. Do not claim the marks or layout were verified; return supported partial work and request an accessible DOCX/text rendering. |
| Time or request budget is low | Full review may exceed the runtime budget | Preserve the contract, inventory, and honest partial result first; prioritize all target IDs, protected claims, and a source-linked checklist. Never invent missing targets or claim full completion. |

Respect the runtime budget (64 model requests, 900 seconds, 16,384 tokens per response). The platform, not this package, performs the fixed-case comparison and records native execution traces. Do not submit formal case answers or platform results with the Skill.