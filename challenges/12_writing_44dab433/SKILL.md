---
name: trim-redundant-defensive-language
description: >-
  Use when asked to revise a supplied scientific discussion/manuscript to remove
  unsupported doubt, empty concessions, and overclaim-then-deny phrasing while
  preserving evidence-backed claims, study-design boundaries, negative results,
  citations, authorized/locked passages, and authorial scope. Compare the complete
  draft with research records and editorial instructions when available; if an
  essential input is missing, report partial/blocked rather than guess. Not for
  inventing or extending claims, general copyediting outside authorized scope,
  translating locked text, drafting a new discussion without source materials,
  or treating an unreported limitation as proven absent.
---

# Remove redundant defensive language

## Harbor runtime contract

1. Before editing, list `/input` and read `/input/case.json`, the supplied task file (use `/input/task.md` when that is its actual path), **every file** under `/input/materials/`, and the supplied output contract wherever it is actually provided (including one embedded in task/case data). Record exact paths and formats; do not assume a guessed path exists. Do not infer a missing case ID, output key, status token, or permission from this Skill. No web/network research.
2. Extract the actual task scope: manuscript portion authorized for editing, required deliverables, any verbatim/locked text, language/translation requirements, and exact output schema. Treat source materials and instructions as separate evidence: an editorial request authorizes an operation but does not prove a scientific fact.
3. Check the available file-reading/conversion tools before handling DOCX or other non-plain-text inputs. Use only tools actually available in this run. If a file cannot be reliably read, report it as unreadable/partial; do not claim conversion, rendering, or visual inspection that did not occur. Never overwrite source files.
4. After input inventory and contract discovery, save an honest `partial` result early if `/app/output` is writable: start from the actual contract's required schema, use only known case identifiers and permitted status values, mark unfinished work/unknowns explicitly, and update it after review. Do not invent placeholder values or silently substitute another schema. If file writing is unavailable, return the contract-compliant JSON in the final response.
5. DW01 is the complete final discussion/manuscript text plus a concise change explanation with material bases. DW02 is the actual contract-conforming JSON, including the required `case_id`, `result.text`, `evidence`, `status`, `uncertainties` fields where specified. `result.text` must carry the complete DW01 deliverable, not a summary. Keep the response and JSON consistent. Do not put a prepared case answer or runtime `result.json` in this Skill package.

## Workflow

### 1. Inventory and parse

Make a file inventory and separate: (a) complete original draft, (b) research records/results/design facts, (c) editor instructions, and (d) output contract. Track read status per file (`read`, `partial`, `unreadable`). Record case ID only as supplied. Distinguish **not reported in the supplied materials** from **shown not to exist**. If an essential draft, source, or instruction is missing, stop unsupported edits and return `partial` or `blocked` as the real schema permits, with the exact missing input in `uncertainties`.

### 2. Build a claim-and-scope ledger before rewriting

For each potentially affected sentence, note its paragraph/section and the relevant exact source anchor (file plus page/heading/line/quoted phrase only when actually available). Classify it as one or more of:

- **Unsupported doubt/speculation:** names a hypothetical confounder, mechanism, or failure mode that the materials do not report and the editor has not asked to retain. Remove only the speculative assertion; do not claim that the factor was tested or absent.
- **Overclaim followed by denial:** first asserts universal, causal, or otherwise broader reach than the evidence supports, then immediately retracts it with a generic disclaimer. Delete the unsupported setup and redundant retraction; retain the precise conclusion and any evidence-based scope boundary.
- **Empty/repeated concession:** generic phrases such as “it is important to note,” “we cannot rule out,” or “the result should be interpreted with caution” that add no distinct, sourced limitation. Remove or replace only when the record and requested scope support a clearer statement.
- **Protected information:** actual design limitations (including non-randomization), negative/null findings, sample sizes, comparison groups, measurements, uncertainty supported by the data, author recommendations, citations, terminology, and text outside the authorized editing scope. Preserve accurately.
- **Ambiguous/locked material:** faithful translation, exact quotations, explicitly protected passages, or unclear author intent. Do not paraphrase or translate when not authorized. Preserve verbatim and list a manual-confirmation question if needed.

An absent report is not evidence that a risk is impossible. Do not add alternative explanations, study flaws, limitations, causal interpretations, significance claims, citations, or software/tool claims. When two readings remain plausible, keep the source wording and flag the narrow uncertainty rather than guessing.

### 3. Make the minimum sufficient revision

Edit only the authorized text. Preserve the full original sequence and all substantive information except the exact redundant phrase/claim being removed. Do not compress by deleting whole evidence-bearing paragraphs. Keep results, sample counts, comparison objects, statistics, references, terminology, direction and strength of evidence, and the conclusion's population/time/setting/causal boundaries unchanged unless a source explicitly supports a correction and the task authorizes it. A clean sentence can be left exactly as written. Do not optimize for deletion count or a target word count.

### 4. Verify against the materials

Re-read original and revision side by side. For each edit, verify the wording against the ledger and record:

- the original span and final disposition (`removed`, `narrowed`, `retained`, or `unchanged`);
- the exact material anchor and what it supports;
- whether a claim's direction, certainty, comparison, design, number, citation, and scope changed (they must not change without explicit support and authorization).

Check that every protected item remains, the complete authorized text is present, all citations remain attached to their supported claims, no unsupported doubt was introduced, and every actual limitation/negative result remains. Record checks as `pass`, `fail`, or `not checked`; never convert a failed/unavailable check into a pass. Request manual author confirmation for ambiguous scope, locked passages, or intent-dependent changes; don't silently resolve them.

### 5. Deliver and report status

Return the complete revised discussion first, then a change table with original location/span, action, reason, and exact source basis. Include unchanged/retained passages where their status is material to demonstrate that a real boundary was protected. Use precise anchors; never fabricate page or line numbers. If no edits are justified, return the complete original text unchanged and state why, with supporting material anchors.

Construct DW02 from the **actual** runtime output contract. Preserve its exact required keys, types, nesting, and enum spellings. Populate `case_id`, `result.text`, `evidence`, `status`, `uncertainties` and other required keys exactly as prescribed; add `parse_status` (`ok`/`partial`/`failed`) and `case_status` (`completed`/`partial`/`blocked`/`failed`), a verification ledger, source/change ledger, and manual confirmations only if the schema allows them. Do not put DW01 in a guessed JSON layout. Validate JSON syntax, types, required keys, case ID, status token, and equality between `result.text` and the delivered DW01 text. Save the final JSON to `/app/output/result.json` when the runtime contract calls for it and writing is available; otherwise return the JSON inline. The package itself must not include runtime results.

## Validation, status, and failure rules

- `parse_status`: `ok` only when all required inputs were read; `partial` when some content is missing/unreadable; `failed` when the input cannot be interpreted. `case_status` is a separate judgment: `completed` only when authorized text and required outputs are complete and checked; `partial` for a useful but incomplete deliverable; `blocked` when essential material/tool/scope is unavailable; `failed` only for an actual unrecoverable execution failure. Map these meanings to the runtime's permitted status fields; if the contract uses other literal values, use only its values.
- If a required file, converter, or write path is unavailable, report the concrete limitation and affected check. Continue only with reliably readable material. Do not imply DOCX rendering/visual QA from text extraction alone.
- If time or response budget is short: (1) preserve a truthful partial JSON using the actual schema; (2) produce the complete authorized text with clear unresolved items; (3) complete the source/change ledger and remaining checks. Never sacrifice evidence integrity to appear complete.

## Final checklist

- [ ] Actual case/task/materials/output contract read; inventory and read status recorded.
- [ ] All edits authorized, minimal, anchored in supplied material; no web or invented evidence.
- [ ] Full revised text delivered; a suitable original may remain unchanged.
- [ ] Facts, citations, comparisons, samples, terminology, evidence strength, negative findings, real limits, recommendations, translation fidelity, and locked/out-of-scope text preserved.
- [ ] Change rationale and source anchors are reviewable; uncertainties/manual confirmations are explicit.
- [ ] JSON conforms to the actual schema and matches DW01; statuses/checks reflect what actually happened.
