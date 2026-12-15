---
name: academic-ppt-generation-editing
description: Generate and iteratively edit source-grounded academic presentations from actual research materials while preserving the supplied template, editable objects, evidence mapping, speaker notes, version history, and verified exports. Use for the academic PPT generation/editing challenge; not for paper translation, statistical analysis, or generic decorative slides.
---

# Academic PPT Generation and Editing

## Mission and boundaries

Turn the live research materials into an editable academic presentation or perform the requested controlled edit of an existing presentation. Follow the frozen task's audience, purpose, duration, page limit, language, template, starting deck, and output requirements. The output must be a usable deck with a defensible narrative, not a text dump or a deck-shaped image.

The supplied paper, data, figures, task instructions, template, and starting deck are the only authority for scientific content. Never invent numbers, curves, labels, citations, methods, conclusions, figures, software state, benchmark scores, or completion status. Do not silently strengthen a correlation into causation, turn a schematic into measured data, or replace a missing figure with a plausible one. This Skill organizes and edits presentation material; it does not perform literature review, statistical-method selection, scientific-figure redesign, or manuscript polishing.

## Harbor runtime contract

At the start of every run:

1. Read the actual `/input/case.json`, the supplied task instructions (normally `/input/task.md`), and the complete `/input` inventory. Parse the exact `case_id`, the fixed audience/time/page constraints, required slide/notes/export formats, and the complete live `output_contract` including required field types and status values.
2. Read the actual source paper/data/figures and any supplied template or starting deck. Inspect the source files themselves rather than trusting filenames, summaries, labels, OCR guesses, or a remembered case. Verify available PPTX editors, OOXML parsers, renderers, fonts, and exporters before using them; record actual tool and version evidence.
3. Use `/app/work` for read-only input copies, extracted text, evidence ledgers, slide plans, audits, renders, diffs, and temporary files. Keep final genuine deck/export artifacts and the contract-conforming `result.json` under `/app/output`. Never overwrite supplied inputs.
4. Do not generate a prepared answer for an official fixed case or claim a comparison/score not actually run. If a source, template, font, note writer, renderer, or required export is unavailable, keep the exact contract and report the resulting partial/blocked status honestly.

Treat the actual case/task instructions as the authority for substantive constraints and the live `output_contract` as the authority for output shape, field types, and allowed status values; the contract is not scientific evidence and does not waive task requirements. If `case.json`, task instructions, the contract, or source materials conflict, record the conflicting statements and their origins rather than silently choosing one or guessing organizer intent. Complete independent, non-conflicting work where useful, preserve the contract exactly, and report unmet requirements using only fields and statuses the contract allows. Never invent keys or status values; if the schema cannot faithfully express the conflict, disclose that limitation in the closest existing field without claiming full compliance.

## Evidence and narrative planning

Build a stable evidence ledger before writing slide text. For each proposed claim, record its source file and exact locator (PDF page and printed page when different, section, paragraph, figure/table/panel, equation, or data field), original wording/number/unit, population/condition, qualifier, and evidence type (reported result, author interpretation, background, or presentation inference). Separate source facts from visual/wording choices. Keep each visual's source identity distinct from its slide number: retain the original figure/table/panel or dataset-field ID and exact locator, and preserve the caption/legend, population or condition, time point, units, denominator/sample size, normalization, uncertainty definition, and author qualifiers where applicable. Label a crop, adaptation, or replot as such and record its source and transformation; do not present it as the unmodified source figure or as editable underlying data. If identity or a material qualifier cannot be verified, record the gap and do not imply it is resolved evidence.

Extract a usable story such as `problem or gap → objective → approach → key evidence → conclusion and limitations`; do not simply copy the paper's section order. Plan the deck before editing it. For every slide, record:

- slide number, narrative role, one primary claim, and the intended audience takeaway;
- evidence IDs and exact figure/table/data objects that support the claim;
- actual template layout/placeholder or starting-deck slide to use;
- concise on-slide text, visual treatment, citation/source footer, and speaker-note intent;
- target speaking time, transitions, required terminology/units, and unresolved uncertainty.

Make one clear claim the title or lead sentence. Keep supporting text short enough to speak, retain scientific qualifiers, and move explanation into useful notes rather than shrinking the slide into unreadability. Bind every number, chart label, figure number, and conclusion in notes as well as on-slide text to the ledger. Do not add a claim just because a template has an empty box.

## Preserve real templates and editability

When a template/master and/or starting deck is supplied, inspect actual slide dimensions, masters, layouts, placeholders, theme fonts/colors, footers, page numbers, notes, native charts, images, and external relationships for each supplied source. For an edit task, copy and modify the real starting deck; do not create a generic deck or paste a screenshot of a separately supplied template onto it. If the template/master and starting deck use different masters, layouts, or placeholder types, treat them as distinct sources: identify which relationship belongs to each slide, preserve each source file and the starting deck's own slide-to-master/layout/theme/external relationships for an edit unless the task or contract explicitly requires remapping, and apply the template only through an inspected layout/placeholder mapping. Do not silently replace one source with the other. If no safe mapping exists or the sources conflict, preserve unaffected relationships, record the affected slides and unresolved conflict, and report partial/blocked under the live contract rather than claiming template compliance. Choose layouts by their inspected names and placeholder types rather than assumed indices. Preserve master/layout links, theme hierarchy, non-target shapes, notes, and native editable objects. After slide and speaker-note edits are complete, save and reopen or parse the final PPTX to verify the intended slide content, notes, editable text/shapes/charts, and master/layout relationships survived; render and required exports must come from that same final saved PPTX, not an earlier draft or a rendered image. Treat PDF/PNG as inspection derivatives, not substitutes for the editable source deck.

Prefer native title/body/text/table/chart/shape objects. Keep source-paper figures as image objects when they are supplied as raster/vector figures, but do not flatten complete slides. Do not redraw or alter data merely to make a chart fit. Preserve figure aspect ratio; contain or crop only when justified and never cut axes, legends, units, error bars, labels, or essential context. If a figure source is missing, do not fabricate it; use an explicitly permitted source-approved alternative or report the gap.

Fit content by restructuring and removing nonessential repetition before changing the template's established hierarchy. Do not solve overflow by hiding caveats or reducing text to an unreadable size. Keep terminology, abbreviations, units, series colors, legend order, and figure/table numbering consistent across slides. If the case permits new slides, use an actual supplied layout; otherwise preserve the fixed page count.

Write speaker notes that add interpretation, transitions, evidence context, and likely caveats instead of repeating the slide verbatim. Put notes in the native notes area when supported. If notes can only be delivered as a sidecar, say so explicitly in the result and follow the live contract; never claim notes are in the deck without reading them back.

## Controlled iteration and validation

Keep the supplied starting deck untouched. Before editing, identify the exact resolved source file and record its byte size and SHA-256; verify that any working copy used as the edit base has the same digest. Record the base path and digest for each pass. Use available hashing support rather than adding a package dependency. If identity cannot be verified or a digest changes unexpectedly, resolve the mismatch or report the limitation instead of implying the exact source was edited. Give every edit pass a new version directory in the permitted work area (normally `/app/work`); never overwrite the source or an earlier pass, and publish only contract-requested final artifacts under `/app/output`. For each pass, record the immutable parent version path and digest and start from that exact parent copy; rollback means selecting a previously verified parent/version as the next pass base, not destructively reverse-editing or overwriting history. At completion, rehash that same original supplied-deck path, not an edited working/output copy, and compare it with the initial digest; report a mismatch or unavailable check rather than claiming source preservation.

Maintain a per-pass change log. Before applying edits, map each target to the inspected source deck using its original slide number plus stable slide identity when exposed, and identify each object with enough independent properties to make the match unambiguous (for example object ID/name/placeholder identity together with type, text fingerprint, geometry, or another inspected locator). Record the expected pre-edit text/value/fingerprint or other relevant precondition for every operation that changes existing content, not only replacements. State the operation and its reason, evidence or layout constraint, and reversibility. If the target is absent or ambiguous, or any precondition fails, stop and resolve the target rather than silently choosing a different match or widening scope. Enumerate every intended slide/object deletion and merge in advance, naming the source targets, merge destination, reason, and the intended fate of relevant content, notes, evidence links, media, and relationships. A page omitted from a reordered plan is not by itself authorization to delete it.

For an edit/adaptation task with a supplied starting deck, render a page-ordered baseline from the untouched source before editing. Compare every non-target slide structurally and visually with the final deck, matching slides by source identity rather than final page ordinal when order changes, and using the same renderer, version, and settings for both renders. If an exact match is unavailable, identify the mismatch and mark affected comparisons as qualified or unverified rather than calling them same-renderer checks. Structural checks should cover relevant properties exposed by the available tools (for example, slide order, text, object types/counts, geometry, notes, and master/layout or media relationships); record intended target changes, unexpected non-target changes, and unsupported or excluded objects explicitly. Do not claim complete preservation beyond the properties actually inspected. Keep intermediate baseline files in `/app/work`; include baseline/diff deliverables under `/app/output` only when the live contract permits, and otherwise disclose the limitation in a permitted field. If the source cannot be rendered or a required comparison cannot be made, report that check as unverified rather than implying it passed. During iteration, refresh affected-slide previews, including all slides affected by a shared-theme/layout or order change. Use the complete final saved-deck render for the required whole-deck inspection and non-target comparison, not a stale preview.

Because this challenge requires real rendered PDF/PNG previews for presentation artifacts, always attempt to export the final PPTX to a PDF and to one PNG per slide with a verified renderer. Inspect every slide for page count/order, clipping, overlap, off-canvas or hidden objects, blank pages, readable hierarchy, figure aspect ratio, chart axes/units/legends, citations, notes, fonts, image presence, and template consistency. Compare the final deck and both export sets for slide count, dimensions, content, figure placement, font substitution, and missing images. If a renderer, font, exporter, or export format is unavailable, record the exact failure and return an honest partial/blocked status under the live contract; never fabricate a PDF or PNG. Structural OOXML audits support but do not replace visual inspection or scientific evidence review. Record unverified checks as such.

Before delivery run two directions of checks:

- source→slide: every displayed/mentioned claim, number, figure, table, method, and conclusion has an evidence locator and preserves qualifiers;
- slide→source/contract: every required task element, page/time limit, template rule, note requirement, and export format is satisfied or has an explicit blocker.

Never call a deck “editable,” “rendered,” “font-embedded,” or “passed” without an actual inspection that establishes it. A successful command alone is not visual or scientific proof.

## Deliverables and result.json

To reduce timeout loss, do not postpone contract-conforming `result.json` work until after deck generation and exhaustive export inspection: after reading the live contract and exact `case_id`, create or update the result as soon as a truthful contract-allowed state can be represented, then update it when real artifacts or checks change and once more before exit. Every checkpoint must retain the full contract shape and exact `case_id`, reference only files that actually exist under `/app/output`, and describe unverified items honestly. If no truthful state can yet be represented, keep working records in `/app/work` rather than writing a placeholder. This does not relax any required final artifact or validation.

Write only genuine final artifacts to `/app/output`, using the exact names and paths requested by the live contract. When the challenge brief or case task requires them—as this challenge does—treat the editable `.pptx`, native speaker notes (or a contract-permitted notes sidecar), matching PDF and real PNG previews, slide-level evidence mapping, input/output audits, render/validation logs, and a version/change record as explicit runtime deliverables, not optional metadata. Produce each required artifact from the actual run, and keep drafts, source copies, intermediate images, and temporary audit files in `/app/work` unless the contract explicitly requests them. If a required artifact cannot be represented by the live contract, do not invent an output field, rename a field, or claim compliance; place only contract-permitted artifacts/paths and disclose the incompatibility and missing or blocked deliverable in the closest existing contract-permitted field.

Construct `/app/output/result.json` from the actual `output_contract` on every run. Preserve all required keys, nested structures, types, and allowed statuses, and preserve the exact `case_id`; do not substitute a convenient schema or silently drop fields. Artifact paths must point to files that really exist under `/app/output`. Report missing input, unreadable content, scientific ambiguity, editor limitation, render/export failure, contract incompatibility, and successful checks separately. Do not create empty or renamed placeholders and do not invent scores, timing improvements, software versions, or benchmark results.

## Runtime dependencies, templates, and resources

This Skill package currently carries no helper scripts, fonts, PPTX templates, starting decks, sample case answers, or hard-coded third-party dependency. At runtime, the actual paper, data, figures, template, starting deck, and available editors/parsers/renderers are supplied or exposed by the Harbor environment. Read the complete `/input` inventory and the environment's actual `resources.yaml` or resource manifest when present; do not infer a path, install a package, or claim a version that was not observed.

Before editing, record the real path, version, and relevant capability of each editor, OOXML parser, notes writer, renderer, font, and exporter actually used. If a required tool or font is absent, distinguish that limitation from missing scientific evidence and report a partial or blocked result. When a master/layout template or starting deck is supplied, inspect and modify that real file; do not substitute a package-local template or a generic deck. Preserve the supplied master/layout links and editable objects as required above.

## Harbor budget and partial-result discipline

The Harbor run is limited to **64 model requests**, **900 seconds**, and **16,384 tokens per response including reasoning**. Keep request and elapsed-time use bounded; avoid repeated extraction or rendering calls. If a budget limit, timeout, missing tool, missing font, unreadable source, or export failure prevents completion, save genuine partial artifacts and audit records as early as possible, then return the exact live contract with an honest partial or blocked status. Always preserve every field, nested structure, type, allowed status, and the exact live `case_id` from the runtime `output_contract`; never replace it with the illustrative schema below, a convenient schema, or a prepared answer.

## Complete illustrative example — example only, not an official case

The following **示例/非正式/非官方案例** exists only to make the invocation shape and evidence bookkeeping concrete. It is not one of the organizer's fixed cases, is not a prepared answer, is not an actual output contract, and must not be copied as an official result. The abstract paths and locators are interface examples; a real run must replace them with facts read from the supplied files.

### Example input (not an official `/input/case.json`)

```json
{
  "case_id": "example-not-an-official-case",
  "task": {
    "audience": "示例研究组",
    "duration_minutes": 8,
    "slide_limit": 5,
    "language": "zh-CN",
    "operation": "generate_from_sources",
    "required_exports": ["pptx", "pdf", "png_per_slide"]
  },
  "sources": [
    {
      "id": "E1",
      "kind": "paper",
      "path": "/input/example-paper.pdf",
      "locator": "p. 3, Results, paragraph 2",
      "role": "one source claim; read the exact wording at runtime"
    },
    {
      "id": "E2",
      "kind": "figure",
      "path": "/input/example-paper-fig2.png",
      "locator": "Figure 2A-B and its caption",
      "role": "source figure; preserve labels, units, legend, and caption"
    }
  ],
  "template": {
    "path": "/input/example-template.pptx",
    "required_layout": "the layout name actually found during inspection"
  },
  "contract_note": "This example's output shape is illustrative only. The official run must read the complete live output_contract from the actual case.json."
}
```

### Example call (not an official run)

```text
Run academic-ppt-generation-editing for the example input above. Read the actual paper, Figure 2, template, task, and live contract; plan five evidence-bound slides; create a new deck from the supplied template; put evidence context and caveats in native speaker notes; attempt a PDF and one PNG per slide from the final PPTX; inspect the exports; and report every missing or unverified item. If these example files are not actually available, do not fabricate their contents and return an honest partial result.
```

### Example output (explicitly illustrative; not a formal result)

```json
{
  "case_id": "example-not-an-official-case",
  "status": "partial",
  "artifacts": {
    "editable_pptx": null,
    "pdf": null,
    "png_per_slide": [],
    "reason": "示例未执行；没有生成或声称存在任何实际文件"
  },
  "evidence_mapping": [
    {
      "slide": 1,
      "primary_claim": "示例：仅允许填写从 E1 原文读取的一个主张",
      "evidence_ids": ["E1"],
      "source_locator": "/input/example-paper.pdf, p. 3, Results, paragraph 2",
      "notes_intent": "解释来源语境、限定条件和听众过渡；不可把示例句当作论文事实"
    },
    {
      "slide": 3,
      "primary_claim": "示例：只引用 E2 的 Figure 2A-B，不重绘未知数据",
      "evidence_ids": ["E2"],
      "source_locator": "/input/example-paper-fig2.png, Figure 2A-B and caption",
      "notes_intent": "保留图注、编号、单位和图例；记录任何无法读取之处"
    }
  ],
  "notes": {
    "storage": "示例未写入 deck 或 sidecar",
    "readback": "not_run"
  },
  "change_log": [],
  "uncertainty": [
    "示例未执行 Harbor，未读取实际输入、模板或起始 deck",
    "未核验编辑器、OOXML 解析器、字体或渲染器版本",
    "未生成、检查或导出 PPTX、PDF 或逐页 PNG",
    "此对象不是官方 output_contract，也不是任何固定案例的正式产物"
  ],
  "validation": {
    "source_to_slide": "not_run",
    "slide_to_source_or_contract": "not_run",
    "visual_inspection": "not_run"
  }
}
```

For an official run, use the actual contract and actual artifacts instead of this example. The normal invocation is: read the live paper, task, template, starting deck, and contract; plan one evidence-bound claim per slide; preserve the real deck's masters and editability; add useful notes; attempt and inspect the required PPTX-to-PDF and per-slide-PNG exports; and return exact-contract artifacts with honest provenance and limitations.
