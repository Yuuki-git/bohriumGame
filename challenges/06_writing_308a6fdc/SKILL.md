---
name: research-materials-paper-writer
description: Use when an Agent must draft or revise an editable academic manuscript section or paper from supplied research materials, experimental records, tables/figures, references, and explicit section or journal requirements while preserving traceable facts, numerical/statistical fidelity, citations, completeness, and change history. Not for inventing or independently validating scientific findings, writing from a topic with no source material, literature search presented as completed without actually accessing sources, standalone translation/proofreading unrelated to supplied research evidence, or claiming DOCX/PDF/figure rendering or visual QA that was not actually performed.
---

# Research-materials paper writer

Produce a manuscript that authors can actually edit, not an outline or generic writing advice. Treat the supplied research materials and original publications actually accessible in this run as the evidence boundary. A citation-shaped string, filename, field label, model memory, or plausible scientific convention is not evidence. Preserve the distinction between an observed result, an interpretation, an author-supplied claim, and an unverified proposal.

## Harbor runtime contract

Run in the official case environment. Read the real `/input/case.json`, `/input/task.md`, and every reachable item under `/input`; also inspect the actual `environment/resources.yaml` entry point and each resource it declares, resolving relative paths from that file's directory. Read the original files with available format-specific tools; never infer their contents from names or labels and never execute or import input files. Respect the execution budget (64 model requests, 900 seconds, 16384 tokens per response). Do not fetch, inspect, or write outside allowed runtime paths. Use `/app/work` for inventory and intermediate audits and `/app/output` for final deliverables, including `/app/output/result.json`.

Before drafting, extract the real `case_id` and full `output_contract`, preserving its complete JSON value, nested structure, literals, paths, types and enums. Inventory actual inputs and declared resources; parse `task.md` for genre, audience, language, sections, length, citation/style and file/declaration requirements. Retain the original contract in `result.json`, answer every required field at its exact path/type, and include `case_id` unchanged. Mirror common answers at root only when compatible, noting their locations in `contract_answers`. Never guess ambiguous fields or fill unknown placeholders; preserve the contract and flag them for confirmation.

Run `scripts/paper_case.py` early when available:

```sh
PYTHONDONTWRITEBYTECODE=1 python -u -B /app/submission/scripts/paper_case.py --input-root /input --case /input/case.json --task /input/task.md --work /app/work --output /app/output
```

It makes a read-only byte inventory (without following symlinks) and writes an intake-only `partial` `/app/output/result.json` plus `/app/work/input_inventory.json`. Exit 0 means only that intake/inventory succeeded; it does **not** mean the writing case is complete. If actual runtime paths differ, pass the discovered paths explicitly. Do not leave the provisional skeleton as the final result. If script execution is unavailable, create the same honest inventory and partial skeleton manually.

## Workflow

1. **Read and lock the contract.** Read the case, task, all input files, and declared environment resources. Extract every exact output field, required artifact, type/enum and formatting condition. Keep an input manifest with stable file paths and hashes where available. Do not treat hash or successful byte reading as semantic parsing. Create a `partial` result skeleton early, preserving `case_id` and original `output_contract` without defaults. Note the exact case identifiers and requested deliverables; never include a prepared case answer in the Skill package.
   - **Checkpoint:** all discovered input paths and every contract/task requirement are represented in the work plan; missing files or unresolvable fields are listed.
   - **Invariant:** a blank, null, zero, empty list, or placeholder in the input remains blank/unresolved unless the source explicitly supplies that value.

2. **Parse and register evidence.** Read original documents, records, sheets, tables, captions and images with tools actually available. Anchor claims precisely (file plus page/section/paragraph, sheet/cell or row/column, figure/panel, record/timepoint, or source line); retain short exact quotes where feasible. Record source role/version, parse method and limitations. Keep conflicting sources separate and mark OCR/visual uncertainty.
   - For each manuscript fact, keep a claim ID, planned claim/location, class (`measurement`, `method`, `literature`, `interpretation`, `author-supplied`, `declaration`), source anchor/quote or cells, edit/transformation, and state (`supported`, `conflict`, `missing`, `unverified`, `needs_confirm`).
   - Register source numbers before drafting with literal value, unit, group/timepoint, sample size, error/statistic, test/significance/multiplicity, anchor and intended use. Preserve precision, signs, ranges, inequalities and labels. Calculate/convert only when required, fully supported and independently checked.
   - **Checkpoint:** each proposed fact is anchored or marked unsupported/for confirmation; conflicts remain visible. Do not claim to have read or verified an external source unless actually accessed.

3. **Map references to claims.** Read metadata only from supplied records or publications actually accessed. Preserve author order/spelling, year, title, journal, volume/issue/pages/article number and DOI as given; distinguish source-reported from externally verified. Link each literature claim to a reference and inspected supporting passage. A bibliography entry alone proves neither metadata accuracy nor claim support. Track these states separately; do not guess, repair from memory, claim an unperformed lookup or add decorative citations. Remove or qualify unsupported background and list confirmation needs.
   - **Checkpoint:** every in-text citation resolves; each reference is used or retained by instruction; claim links identify what evidence was inspected.

4. **Write the requested manuscript, not just the audit.** Draft all sections the task and contract require using the requested audience, language, genre and style. Follow the source-supported argument chain: context/gap (only when evidenced), objective, methods actually documented, results with exact observed values, bounded interpretation, and requested conclusion. Keep section hierarchy, numbering, citation style, table/figure numbering and author-editable structure. Prefer Markdown or plain text when that meets the contract. Preserve tables/captions in editable form and link them to source evidence. Use explicit marked placeholders such as `[作者确认：原材料未提供伦理审批编号]` only for information actually absent; never write a plausible value, boilerplate declaration or invented author/institution.
   - Results are descriptive unless the design and evidence support stronger inference. Do not turn correlation/trend into causation, significance into effect magnitude, non-significance into equivalence, or missing results into null findings. Preserve the reported `n`, per-group denominator, units, error bars, test, exact p-value/threshold and adjustment; if they disagree across sources, flag the conflict and avoid choosing one.
   - Include the requested title/abstract/keywords/introduction/methods/results/discussion/conclusion/references, figure/table captions, and declarations only as requested. For any unprovided declaration, mark it missing/for author confirmation instead of asserting “not applicable,” “none,” or “available.”
   - **Checkpoint:** a reviewer can edit the actual draft, not merely a plan; all required sections and outputs have an explicit present/missing status.

5. **Reconcile manuscript against sources and record changes.** Review every factual sentence, every number/unit/statistical statement, every citation, every table and caption, and every cross-reference against the claim/number/reference ledgers. Compare repeated results between abstract, body, tables and figures. Run available deterministic checks for exact text, identifiers, duplicate/missing references, required section headings and numerical literals; use code for exactness and judgment for scientific meaning. Keep a change log with item/section, before→after (or insertion/deletion), reason, evidence IDs, and whether the edit changes meaning. Preserve disputed source values rather than making the manuscript look consistent by altering evidence.
   - **Checkpoint:** no unsupported factual or numerical statement is left unmarked; every citation and cross-reference resolves; source conflicts and unresolved author decisions are visible.

6. **Save a truthful, contract-compliant result.** Write the editable manuscript and requested support files under `/app/output`; keep work-only inventories and intermediate extracts under `/app/work`. Update `result.json` with `case_id`, the untouched `output_contract`, exact contract fields/paths and root mirrors where compatible, artifact paths, `parse_status`, `case_status`, `evidence_map`, `reference_map`, `change_log`, `human_confirmation_items`, `missing_information`, and `verification_ledger`. Preserve any additional contract fields instead of dropping them. Record source anchors and uncertainty compactly but sufficiently for independent review.
   - When the requested file is DOCX/Office/slide/diagram or otherwise depends on layout, use only a tool that is actually installed/declared and create the requested editable output. If a rendered PDF/PNG preview is required, actually render and inspect it (including relevant pages/panels); log the tool and inspection scope. If the renderer, required format tool, or visual inspection is unavailable, provide the closest contract-permitted editable text, mark the missing deliverable and `partial`/`blocked`, and do not claim rendering, visual QA, font embedding or layout success.
   - **Checkpoint:** reopen the final text/JSON and verify it is readable, the exact contract is retained, all required fields/artifacts are accounted for, and statuses match evidence.

## Required result structure

This is a minimum bookkeeping structure, not a replacement for the case's contract. Add/retain all case-required fields and keys. Do not fill an unknown contract placeholder with an invented default.

```json
{
  "case_id": "copy exact value from case.json",
  "output_contract": "copy the complete original JSON value without reshaping",
  "parse_status": "partial",
  "case_status": "partial",
  "deliverables": {},
  "contract_answers": {},
  "evidence_map": [],
  "reference_map": [],
  "change_log": [],
  "human_confirmation_items": [],
  "missing_information": [],
  "verification_ledger": []
}
```

The example is structural only. Use the actual case ID and original contract value; place answers at the exact required key/path/type. The intake script's `partial` state is provisional and must be updated. If the contract itself requires a field named `output_contract`, preserve the source contract separately, explain placement in `contract_answers`, and flag any irresolvable ambiguity.

Ledger minimums: evidence entries need claim ID/location/class, source path/anchor, quote or cell value, state and transformation; reference entries need citation ID, linked claims, reference anchor, metadata/support state and accessed-in-run status; changes need location, before/after, reason, evidence IDs and meaning-change flag; human questions need reason, affected item, sources checked and decision needed. Verification entries need check, `pass`/`fail`/`not_run`, scope, evidence and limitation; mark `pass` only after performing the check.

## Validation

1. **Input coverage:** actual case/task, every input file and declared resource inventoried; unreadable/unparsed items listed. Byte reading is not format parsing.
2. **Contract:** exact ID and full original contract retained; each requirement is answered at the exact path/type or explicitly missing/blocked; no guessed defaults or changed literals.
3. **Deliverables:** requested sections, tables, figures/captions, references and declarations have present/missing status; an editable manuscript exists.
4. **Evidence:** factual claims have valid anchors or are removed, qualified or flagged; conflicts and interpretations are explicit.
5. **Numbers:** prose, tables and captions preserve sourced values, units, `n`, denominators, tests, errors and significance; any calculation states inputs/method.
6. **Citations:** each citation resolves and supports its claim; metadata/support states are separate; no guessed fields or unperformed lookup.
7. **Consistency and changes:** repeated results, headings, numbering and cross-references agree; edits have reasons and evidence; conflicts remain visible.
8. **Rendering:** required Office/figure rendering and visual inspection are logged; otherwise mark `not_run` and make no visual-success claim.
9. **Output/status:** deliverables are in `/app/output`, work files in `/app/work`; final JSON is valid, contract-preserving and status-consistent.

`parse_status` is `ok` only if all relevant inputs were parsed, `partial` if some are unreadable/unsupported/ambiguous, and `failed` if the essential case/task cannot be read. `case_status` is `completed` only when all contracted outputs/checks pass without a blocking evidence gap; use `partial` for useful but incomplete work, `blocked` when essential evidence/tool access prevents faithful completion, and `failed` if no meaningful output is possible. Non-blocking `needs_confirm` items may remain when explicit; unsupported factual claims cannot. These statuses are independent.

## Failure modes

| Symptom | Cause | Action |
|---|---|---|
| `case.json` or `task.md` missing, malformed or outside `/input` | Essential case contract cannot be safely read | Do not guess IDs or schema. Record actual error, preserve any readable inventory, set parse/case states according to essentiality (`failed`/`blocked` where appropriate). |
| Some files do not decode as text or no parser is installed | Format not actually inspected | Use only available declared tooling on the original file; if unavailable, list exact path and what could not be read, set `partial` or `blocked`; do not infer from filename. |
| Two sources disagree on `n`, value, unit, method or caption | Different versions, denominators or reporting | Retain both source anchors, avoid selecting a value, mark conflict and affected text, ask the author; do not average or harmonize silently. |
| Citation metadata exists but source text is absent | Bibliography alone cannot establish claim support | Keep metadata as source-reported, mark support not assessed, do not claim verified; narrow/remove the claim or leave an author-confirmation item. |
| DOI or bibliographic field is incomplete | Source did not report it or external check unavailable | Preserve what is reported; mark the exact field incomplete/unverified; never complete it from memory. |
| Figure/table seems to imply a number not in source data/caption | Image resolution, OCR, panel ambiguity or unreported statistic | Use actual visual inspection if available, record panel/region and uncertainty; do not estimate exact values from a plot unless explicitly requested and method is disclosed. |
| Contract field/type is ambiguous or cannot be represented | Contract conflict or nested schema ambiguity | Preserve contract, list competing readings and exact paths, populate only unambiguous fields; mark the affected field blocked and ask for confirmation. |
| DOCX/PDF export or rendering tool unavailable | Required file or visual QA cannot be completed | Deliver permitted editable text if possible, list missing format/preview, set appropriate partial/blocked state; never state that a file was rendered or visually checked. |
| Time/token budget is nearly exhausted | Full polish/secondary checks at risk | Degrade in order: (1) save valid partial `result.json` and a faithful core editable manuscript; (2) finish source/number/citation cross-check and expose unresolved items; (3) refine prose and optional formatting. Do not omit the core product, lie about verification, or spend time on unsupported background expansion. |

## Examples (synthetic method illustration only)

This does not represent a real case, research result, reference, or expected answer. In an official runtime, use the actual files:

```sh
PYTHONDONTWRITEBYTECODE=1 python -u -B /app/submission/scripts/paper_case.py
```

For a synthetic demonstration only, a caller may pass temporary test paths using the script options. The initial printed `partial` state denotes intake only, not a completed manuscript. The final case run must replace it with a requested editable draft, source/citation ledgers, changes, unresolved human-confirmation items, and truthful validation results.

## Resources and limits

`scripts/paper_case.py` requires Python 3.9+ and uses only the standard library. It inventories inputs and writes a partial skeleton; it does not parse PDFs/Office, write manuscript prose, validate citation support or determine final status. No package installation is required. Use only actual parsers/renderers listed in the runtime resource manifest and record their real use. Do not include formal tests, fixed answers, a whiteboard or benchmark outputs in this package.
