---
name: academic-ppt-template-adaptation
description: Adapt source-grounded academic material into an existing PowerPoint template and editable starting deck. Use when a task requires inspecting and preserving actual masters, layouts, placeholders, theme, and notes; fitting figures and charts; checking a complete rendered deck; and delivering an editable PPTX with matching exports, evidence mapping, and an audit/version trail.
---

# Academic PPT Template Adaptation

## Mission and hard boundaries

Produce a complete, editable academic presentation by adapting the **actual** supplied template and, when supplied, the **actual** starting deck. Preserve the source deck's masters, layouts, theme, placeholders, typography hierarchy, footer conventions, and native editable content wherever possible. The exported preview must correspond to the delivered PPTX.

This is a source-grounded adaptation workflow, not a slide-answer generator. Never invent or infer missing science, measurements, citations, figures, source files, template properties, software availability, execution results, or scores. Never prepare fixed-case answers, hidden tests, benchmark solutions, or whiteboards before reading the real task and resources. Do not claim a task is complete because a file was created or a script exited successfully.

### Harbor execution contract

When running in Harbor, first read `/input/case.json` and `/input/task.md`, then inspect every referenced source, template, starting deck, and resource. Follow the concrete frozen task exactly, including its audience, duration, page-count constraint, citation/source rules, uncertainty rules, and requested output names. Use `/app/work` for copies, extracted text, audits, drafts, renders, and temporary files. Write final genuine artifacts and `result.json` to `/app/output` only. Do not substitute sample assets or prepare an answer from the challenge description alone.

Read the full `output_contract` from the actual case. Preserve its complete field set, nested structure, names, and constraints; add the exact `case_id`. Populate every required result field with real observations and artifact paths. Do not replace the contract with a summary or a hand-made reduced schema. If the contract shape is ambiguous or conflicts with `task.md`, record the conflict and use the most specific explicit instruction without silently dropping fields. If required inputs are missing, malformed, unreadable, or contradictory, stop the affected work and report the actual blocker and uncertainty in the required result format. Do not invent replacement content.

Respect resource caps stated by the case or runtime. For this challenge, the package/task limits are at most 50 UTF-8 text files, 500 KB per text file, 2 MB total text, and no symlinks. Keep model calls, time, and response size within the case's stated budget. Do not create or submit PDF/DOCX/PPTX as **Skill-package** files; those formats are legitimate runtime deliverables only when the frozen task contract asks for them.

## Required workflow

### 1. Freeze and inventory the real inputs

1. Read the full case JSON and task text before creating result content. Record the exact `case_id`, full `output_contract`, page count, audience, duration, required sections, source and uncertainty rules, and allowed export formats.
2. Resolve paths only from the real case/task/resource bundle. Build a read-only inventory with path, file type, byte size, and SHA-256. Never overwrite an input. Make working copies under `/app/work`.
3. Read the scientific sources from the files themselves. Extract claims and data with source anchors (file, page, figure/table, section, or DOI as present). Cross-check all numbers, units, sample sizes, labels, figure/table numbers, and citation text against those sources. Distinguish source statements from interpretation and mark unresolved uncertainty explicitly.
4. Do not use a filename, abstract-only summary, search snippet, or OCR guess as a substitute for a supplied full source when the source is available. If extraction/OCR is incomplete, inspect the original rendered pages and report what could not be verified.

### 2. Inspect the actual template and starting deck

Run the bundled read-only OOXML audit on the supplied template and starting deck before editing. It uses Python's standard library and reads PPTX/POTX ZIP/XML parts without extracting or changing them:

```text
python /skills/weekly-skill/pptx_audit.py /input/path/to/template.pptx /input/path/to/starting-deck.pptx --out /app/work/input-audit.json
```

Use actual paths from the case, not these illustrative paths. If the skill is installed elsewhere, use the installed skill directory. For each file, inspect the audit JSON and, when available, render the template/deck to view the master, every layout, and every slide. Confirm these details from the package rather than assuming them:

- slide dimensions and orientation;
- master count, master placeholders, each layout's exact name and placeholders;
- each starting slide's linked layout/master, placeholder type/index, visible text, geometry, font/theme hints, and notes presence;
- theme major/minor Latin and East Asian fonts and color scheme;
- native chart parts, image relationships, external links, and off-canvas geometry;
- which slides/content are already present and must be retained.

Treat `pptx_audit.py` as a structural map, not a visual proof: it cannot detect rendered text clipping, visual balance, legibility, hidden font substitutions, or semantic correctness. Explicit shape geometry may omit geometry inherited from a placeholder. Open/render the original files using available software and inspect them visually. Verify actual software/version availability by probing it; never claim an untested application, font, exporter, or library is installed.

If a provided starting deck exists, copy and edit that deck. Do not make a fresh generic presentation and paste its slides into the template. Fill the correct existing layout placeholders, preserving their IDs, layouts, masters, theme relationships, notes, and non-target shapes. If new slides are required, use an actual supplied layout matching the required content. If the editing method cannot preserve a required native object or package relationship, choose another available method or stop and report the limitation; do not silently rasterize or replace the entire deck.

### 3. Design the content-to-layout map before editing

Create a concise slide plan in `/app/work` (not a case answer or invented source) with one row per required slide:

- slide number and purpose;
- source-backed claim(s) and exact source anchors;
- suitable actual layout name and placeholder index/type;
- planned text, visual/data object, chart/figure ID, and citation/footer treatment;
- continuity requirements (terminology, color, units, scales, legends, cross-references);
- any source limitation or uncertainty.

Fit this plan to the fixed page/time/audience constraints. Preserve required material and evidence. Prefer clear claim titles, short supporting evidence, and source-linked visuals. If the content does not fit, first edit for concision without changing meaning, simplify/restructure the evidence, use an appropriate supplied layout, or redistribute content only when the frozen page-count rule allows. Put supporting detail in speaker notes only when appropriate and when notes are preserved by the contract. Do not solve overflow by shrinking text until it is unreadable or by deleting caveats, citations, units, or evidence.

### 4. Edit the existing deck conservatively

- Preserve the source deck as an untouched copy under `/app/work`; save edits to a separate working file and final deliverable path.
- Use PowerPoint/LibreOffice automation or a PPTX library only after confirming it is available and that its round-trip preserves the required features. Record exact tool/library versions and commands actually used.
- Prefer native placeholders and shapes for editable text; keep native charts native when feasible. Keep the actual master/layout links. Do not recreate the supplied design with a default theme, re-theme the deck, or apply a global style that overrides template hierarchy.
- Preserve existing title/body/caption levels, theme colors, footer, page numbers, logos, margins, and spacing. Reuse the closest actual placeholder rather than drawing an unrelated text box over it. Preserve notes and alt text where present and in-scope.
- For any new slide, choose a layout by inspecting the actual layout's name and placeholder map. Do not select layouts by assumed order/index. Fill the title/body/content slots that the layout actually defines.
- Keep body and caption fonts at the template's established readable level. Do not apply blanket font shrinking. As a guardrail, do not reduce body text below 18 pt or figure captions/labels below 14 pt unless the supplied template already uses a smaller, still-readable style and the rendered output confirms legibility; never reduce below the template's own corresponding style. If the fit still fails, restructure or disclose the blocker.
- Retain source data, notes, and editability. If a figure is a raster image, preserve it as a figure object; do not rasterize complete slides. Never convert editable chart/data text into an image merely to avoid layout work.

### 5. Protect figures, charts, and cross-slide consistency

- Maintain a figure's original aspect ratio. Fit it by containment into the intended placeholder; crop only when explicitly justified by the source and confirmed not to cut axes, labels, legends, uncertainty marks, or essential context. Never stretch an image/chart to fill a box.
- Keep chart data, units, axis titles, tick labels, ranges, reference lines, series order, legend labels/order, and source citations faithful to the source. Do not change axis limits or normalize/recompute data without an explicit, documented source basis. Use original chart/data assets when present.
- Preserve embedded/linked image relationships where possible. Detect external/missing links; resolve only from the supplied source bundle. If a figure's source file is unavailable, do not redraw or invent it; report the gap and use only a source-approved alternative.
- Across slides, use consistent terminology, abbreviations, units, color-to-series meaning, legend order, chart scales where scientifically appropriate, citation style, and figure/table numbering. Do not imply equivalence across panels if the source uses different scales or cohorts.
- Capture figure/table source and transformations in the evidence/change log. Describe a crop or downscale honestly; do not alter scientific content.

### 6. Render, inspect every slide, and repair

Export the edited PPTX with a verified installed renderer to a real PDF and per-slide PNG previews under `/app/work` first. Only copy final versions to `/app/output` after checks pass. Use the same final PPTX for all exports. Record exact renderer/version, command, exit status, and any warning; do not assert export parity solely from a successful command.

Inspect **every slide**, not a sample. Use the PDF and all PNGs; if available, compare at presentation size and inspect text/image regions at readable zoom. Check:

- slide count and ordering match the frozen task and PDF/page/PNG count;
- title/body/caption hierarchy and consistent theme/layout, footer, colors, margins, and alignment;
- no clipped, overlapping, off-canvas, blank, duplicated, or unexpectedly hidden content;
- all text, equations, source citations, figure/table numbers, and notes match the source and plan;
- every chart's axes, labels, range, units, legend and marks remain readable and faithful;
- every image has the intended crop and aspect ratio and is neither missing nor visibly degraded;
- fonts are the intended fonts, or an actual detected fallback is recorded; inspect PDF font metadata if available and do not claim embedded/available fonts without evidence;
- speaker notes remain in the PPTX, including slide-by-slide note presence/text comparison with the original where notes existed. A normal slide-only PDF does not contain speaker notes; state that limitation instead of claiming notes/PDF parity.

Fix issues and rerender the entire deck after every material change. Repeat the complete slide-by-slide inspection on the final export. There is no visual pass based solely on automated structural checks. If visual inspection or a required export cannot be completed, mark the result partial/blocked according to the contract and state exactly which evidence is missing.

### 7. Verify PPTX integrity, editability, parity, and provenance

After rendering, audit the final PPTX again and compare it to the starting deck and supplied template. Verify it opens as a valid OOXML package and has the expected slide count/order, actual master/layout relationships, placeholders, notes, editable text/shapes/charts, images, dimensions, and no unexpected broken/external relationships. Review differences intentionally; an audit alone cannot guarantee the package is fully editable or visually correct.

Compare the delivered PPTX to its export: same slide count and order; page size/orientation; every slide's content and figures visually present; no font/image substitution or loss. Keep the PDF and PNG previews generated from the final PPTX, not from an earlier draft. Record whether font embedding was observed, whether notes are preserved, and any format limitations separately.

Maintain a truthful run/audit record with:

- exact case ID and preserved output-contract reference;
- input filenames/identifiers, SHA-256 hashes, and source anchors;
- template/deck master-layout/placeholder mapping and theme/font facts;
- output filenames/hashes and slide-level evidence map;
- actual editor, libraries, renderer, versions, commands, and timestamps;
- a version/change log per edit pass (slides/objects changed, reason, and source evidence);
- validations performed and their actual outcomes, unresolved issues, and uncertainty.

Never fabricate a score, benchmark comparison, time saving, software state, successful export, font availability, evidence citation, or quality claim. Report only measurements and checks that were actually performed.

## Illustrative example — example only, non-formal, non-official, not executed

The material in this section is a schematic illustration only. It is not an official challenge case, a formal case, a real run, or a prepared answer. Every identifier and path below is a placeholder. The input sketch is **not** a Harbor `case.json` schema and does not define a fixed `output_contract` or `result.json` shape; an actual run must read and preserve the complete contract from the real case. Nothing below has been executed or rendered, and no PPTX, PDF, or PNG was produced.

### Example input (schematic only)

```json
{
  "case_id": "case-id-placeholder",
  "audience": "audience-placeholder",
  "duration": "duration-placeholder",
  "page_limit": "page-count-placeholder",
  "template": {
    "id": "template-id-placeholder",
    "path": "/input/templates/template-id-placeholder.pptx"
  },
  "starting_deck": {
    "id": "starting-deck-id-placeholder",
    "path": "/input/starting-decks/starting-deck-id-placeholder.pptx"
  },
  "source": {
    "id": "source-id-placeholder",
    "path": "/input/sources/source-id-placeholder.pdf",
    "locator_example": "source-id-placeholder.pdf; pp. page-range-placeholder; Fig. figure-number-placeholder"
  },
  "task_constraints": [
    "Copy the audience, timing, page, source, and uncertainty rules from the actual frozen task; do not infer them."
  ]
}
```

The template/deck IDs and source locator are abstract examples, not supplied assets or verified evidence. The actual `/input/case.json`, `/input/task.md`, referenced files, and their exact `output_contract` remain authoritative.

### Example call (illustrative only)

A request to this Skill could say: “Using the actual frozen case and its referenced files, adapt the source-grounded content into the supplied template and starting deck. Preserve the real audience, duration, page limit, source rules, uncertainty rules, and full `output_contract`. Inspect and map the actual layouts before editing, then render and inspect every slide. Report any unmet requirement and uncertainty from observed evidence.”

The bundled audit utility could be invoked with actual paths as follows; this placeholder command has **not** been run and performs structural inspection only, not rendering:

```text
python /skills/weekly-skill/pptx_audit.py /input/templates/template-id-placeholder.pptx /input/starting-decks/starting-deck-id-placeholder.pptx --out /app/work/template-starting-deck-audit.json
```

### Illustrative output status (not a run result)

- Execution: not performed.
- Rendering: not performed; no PPTX/PDF/PNG output exists from this example.
- Structural audit: not run; the placeholder template and starting deck were not inspected.
- Source evidence: the example locator is a placeholder and has not been verified.
- Uncertainty: the actual case, `output_contract`, source files, template, starting deck, renderer, and visual result are unknown. No claim about content correctness, quality, editability, or export parity follows.

This status sketch is explanatory prose only, not a required output schema, official case, fixed `output_contract`, or real audit result.

## Output and result.json

Use the case's exact naming and field requirements when they exist. A normal complete run will include genuine artifacts such as:

- the final editable `.pptx`;
- a matching `.pdf` and real rendered `.png` preview for every slide when requested/required;
- a page-level evidence map linking every slide claim/figure to its supplied source location;
- input/output structural audit JSON, validation/run log, and a concise version/change log;
- `result.json` containing the exact `case_id`, all output-contract-required fields, artifact paths, main result, slide-level evidence locations, status, and explicit uncertainty/limitations.

Store temporary files and pre-final artifacts in `/app/work`; place only final artifacts and required result records in `/app/output`. Do not emit fake/empty placeholders for missing artifacts. Do not omit any original contract field. If a contract field cannot be fulfilled, preserve the field and report a truthful blocked/partial value allowed by that contract rather than silently dropping or inventing it. The PPTX remains the editable source of the slides; retain an untouched copy of the original starting deck and the complete audit/change history in `/app/work` or in contract-approved output locations.

## Bundled structural audit utility

`pptx_audit.py` is read-only and has no third-party dependencies. It accepts one or more `.pptx`/`.potx` files and emits JSON with hashes, slide order/size, masters/layouts, placeholders, theme fonts/colors, slide text/geometry, charts/images, notes presence, and structural findings. Example invocation only (paths below are illustrative; it is not a case or answer):

```text
python /skills/weekly-skill/pptx_audit.py /input/example-template.pptx /input/example-deck.pptx --out /app/work/example-audit.json
```

The report does not render a deck, validate source science, detect visual text overflow, or certify parity. Follow the complete workflow above regardless of its findings.
