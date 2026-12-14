---
name: academic-ppt-template-adaptation
description: Adapt source-grounded academic material in an existing PowerPoint template or starting deck. Use when real masters, layouts, placeholders, editability, notes, chart fidelity, and rendered slide-by-slide review must be preserved; not for creating an unrelated deck from scratch.
---

# Academic PPT Template Adaptation

## Purpose and boundaries

Adapt the actual supplied academic content to the actual supplied PowerPoint template and, when present, starting deck. Deliver an editable PPTX and only the exports and records required by the live task. Preserve template design and existing content where applicable; do not replace a real template with a generic theme or rasterize whole slides to make them look right.

The frozen case, task, and full `output_contract` govern case-specific content, page/time/audience limits, filenames, fields, and output formats. The technical workflow below supports those requirements; suggested planning records and tool choices are not a second output schema. Never invent science, citations, figures, template properties, software availability, run results, scores, or artifacts.

## Run the task

### 1. Read the live task and sources first

In Harbor, read `/input/case.json` and `/input/task.md` before drafting result content. Record the exact `case_id` and read the complete `output_contract`, retaining every field, nested object, name, and constraint. Inspect all referenced sources, template, starting deck, and resources. Resolve paths from that real input bundle; do not substitute example assets or infer missing task facts.

Use `/app/work` for working copies, inventories, plans, audits, intermediate files, and renders. Write final artifacts and the required result file to `/app/output` only. Never overwrite an input. Maintain a compact read-only inventory with path, type, byte size, and SHA-256 when feasible. Extract claims and data from the supplied sources and record usable anchors (file, page, section, figure/table, or DOI). Check quoted text, values, units, sample sizes, labels, figure/table numbering, and citations against those sources. Mark interpretation and unresolved uncertainty distinctly. If a source is available, do not substitute its abstract, a search snippet, or an OCR guess for the source itself; inspect the original rendered page when extraction is incomplete.

### 2. Inspect the actual template and starting deck

Use the bundled read-only OOXML utility on every supplied template and starting deck before editing. Use real input paths and a writable work path, for example:

```text
python /skills/weekly-skill/pptx_audit.py /input/path/to/template.pptx /input/path/to/starting-deck.pptx --out /app/work/input-audit.json
```

Omit the starting-deck argument if none was supplied. If the installed Skill is elsewhere, call its installed utility. Review the JSON and, using a verified available renderer where possible, inspect the source template/deck visually. Establish from the actual files:

- slide dimensions and orientation; master count and each master's layouts;
- exact layout names and their placeholder types/indices;
- each starting slide's layout, placeholders, text, explicit geometry, theme/font hints, and notes;
- theme colors and Latin/East Asian font hints;
- existing editable text/shapes/charts, images, links, and content that must remain.

The utility is a structural map, not visual or scientific proof. It does not establish rendered legibility, clipping, visual balance, semantic correctness, or all inherited placeholder geometry. Do not claim details that neither the package nor a rendered view verifies. Keep a per-slide mapping in `/app/work` from purpose and source-backed claim to the actual layout/placeholder, planned visual, citation treatment, and any continuity or uncertainty notes.

Treat template-versus-starting-deck compatibility as an explicit decision, not an assumption. When both are supplied, use the starting deck as the conservative editable content base and the supplied template as the design source when the frozen task requires adaptation. Compare slide size/orientation, master and layout identity, placeholder types/indices and geometry, theme/font metadata, and relevant relationships. For verified matches, retain or safely rebind each starting slide to the corresponding inspected template layout without changing source meaning. For incompatible masters, layouts, or placeholders, never copy by numeric index, force an unverified merge, discard native objects, or silently fall back to a generic theme. Map only exact or otherwise verified matches; if no safe mapping exists, preserve the starting-deck relationship only when the live task permits it and report the unmatched template requirement as partial, or stop/block the affected output when template inheritance is required. If no starting deck is supplied and the task permits template-only authoring, use only an inspected layout from the supplied template.

Treat `pptx_audit.py` as a helper audit, not full package/visual/external-link verification. Its clean report is read-only structural evidence and basic ZIP/member/reference evidence; it does not validate the whole OOXML package, resolve or prove that external links are usable, establish font availability or fallback, or prove rendered visuals, editability, or export parity. Full verification still requires separate package-open and relationship checks, an external/broken-link check appropriate to the final package, rendering the final PPTX, inspecting every final page/slide, and comparing final and source package properties. Do not turn a clean helper report into a completion claim.

If the task requires a template or starting deck and it is missing, unreadable, or unusable, do not make a generic substitute or claim template compliance. Complete only work that remains valid without it, if useful, and report the concrete blocker and uncertainty in the exact result contract.

### 3. Plan and edit conservatively

Fit the source-backed story to the live audience, duration, page count, and required sections. Prefer clear claim-led titles, concise evidence, and source-linked visuals. If content does not fit, first edit for concision without changing meaning, reorganize evidence within the allowed page count, or use an appropriate supplied layout. Do not solve overflow by deleting caveats, citations, units, or evidence, or by making text unreadable.

When a starting deck is supplied, copy and edit that deck rather than creating a generic deck and pasting slides into the template. Keep the original untouched. Use a verified available PowerPoint-compatible editor/library and record its actual version and relevant commands. Before relying on a round-trip editor, verify on the working copy that it preserves the required masters, layout links, placeholders, notes, charts, and relationships. Prefer filling the actual placeholders and retaining native editable objects. For new slides, select a layout by its inspected name and placeholder map, not assumed order. Preserve theme hierarchy, typography, colors, footer/page-number conventions, logos, margins, and spacing. Preserve notes and alt text where they exist and are in scope. If the available method cannot safely preserve a required object or relationship, use another verified method or stop that part and disclose the limitation; never silently replace editable content with images.

### 4. Preserve evidence, figures, and whole-deck consistency

Keep each figure at its source aspect ratio and fit by containment in its intended area. Crop only when justified by the source and after confirming that axes, labels, legends, uncertainty marks, and essential context remain visible. Never stretch an image or chart. Preserve source chart values, units, ranges, axis labels, reference lines, series/legend order, and citations; do not recalculate or normalize data without an explicit documented basis. Use supplied source assets and resolve links only from the supplied bundle. Do not redraw or invent an unavailable figure; identify the gap and use an alternative only when the source/task permits it.

Across slides, check consistent terminology, abbreviations, fonts and hierarchy, colors, units, scales where scientifically comparable, legend meanings/order, citation style, and figure/table numbering. Do not imply comparisons across different scales or cohorts. Record figure sources and any transformations (including crop or downscale) in the evidence/change record. Keep slide content, notes, and source references aligned.

### 5. Render and inspect every slide

Use an actually available, verified renderer to export the edited PPTX to a real PDF and per-slide PNG previews for inspection. Deliver the formats and paths required by the live contract. Render from the same final PPTX; record the real renderer/version, command, exit status, and warnings. A successful command alone does not prove that the export is correct. If an export fails, do not create or report a placeholder as a real preview. Try another already-available compatible path only when appropriate; otherwise report the failure honestly.

Inspect every slide in the final render, not a sample. Compare the slide count/order with the task and the PDF/PNG count. Check at presentation size and zoom in as needed for:

- clipping, overlap, off-canvas, blank, duplicated, hidden, or illegible content;
- title/body/caption hierarchy, alignment, margins, footers, page numbers, colors, and deck-wide consistency;
- source fidelity for claims, equations, citations, labels, and figure/table numbers;
- chart axes, marks, labels, ranges, units, legends, source, and readability;
- image presence, crop, aspect ratio, quality, and missing/substituted assets;
- actual font fallback when it can be observed; do not claim embedding or availability without evidence.

After every material repair, rerender the entire deck and repeat the full inspection on the final export. Also re-audit the final PPTX. Verify that it opens as a valid OOXML package and compare slide order/count, dimensions, master/layout links, placeholders, notes, editable objects, media relationships, and unexpected external/broken links with the source deck/template. Structural checks do not replace visual inspection or establish full editability by themselves.

Retain and compare speaker notes in the PPTX when the source has notes or the task requests them. A normal slide-only PDF does not contain notes; report that limitation rather than claiming notes/PDF parity. If visual inspection or a required export cannot be completed, report the work as partial/blocked using the live contract's allowed status/value conventions and state exactly what evidence is missing.

### 6. Record versions, deviations, and evidence

Keep a truthful run record with the exact `case_id`, reference to the complete live output contract, input identifiers/hashes and source anchors, actual template/deck layout map, output paths/hashes, and slide-level evidence mapping when required. Record the actual editor, libraries, renderer, versions, commands, timestamps, and validation outcomes. Add a concise change log per edit pass (slides/objects changed, reason, and source basis). Record any deviation from the task or supplied template and why; separate verified facts from unresolved issues. Do not fabricate scores, comparisons, time savings, font state, successful exports, or quality claims.

## Result and partial completion

Produce the exact result structure required by the live `output_contract`, including the exact `case_id`. Do not reduce, rename, or omit contract fields or invent a universal `result.json` schema. If a requirement cannot be met, retain the field and use the contract's allowed way to describe the blocker/partial outcome; include the observed reason and uncertainty. Do not list nonexistent artifacts, create empty placeholders, or claim completion merely because a file or audit was generated. Keep working files and pre-final artifacts in `/app/work`; place only genuine final artifacts and required result records in `/app/output`. Keep the original supplied starting deck untouched.

### Default challenge delivery obligations

For this challenge, treat the following as default delivery obligations unless the live case or its complete `output_contract` explicitly changes them:

- Write a genuine `/app/output/result.json` (the challenge brief's expected result path). Populate it with the exact contract fields, types, status values, and path rules, plus the exact `case_id`; do not substitute a prose report or a second schema. If the live contract explicitly permits a different path or cannot carry a required artifact, obey that permitted path/structure and report the limitation through its existing allowed field or status rather than adding arbitrary keys.
- Deliver genuine final-source PDF and per-slide PNG previews as default challenge artifacts, using only the formats, artifact fields, and paths permitted by the live contract. Render them from the final PPTX after the last material repair, not an intermediate deck, screenshot, blank placeholder, or fabricated file. Report only paths that exist and were inspected; if a required preview cannot be represented or produced, preserve the contract and report the observed limitation.
- Deliver page-level evidence mapping for every final slide/page, connecting its source-backed claims, figures/tables, citations or locators, and relevant layout/placeholder use. Put the mapping in a contract-permitted field or artifact path. If the permitted structure has no way to carry it, retain the contract fields and report the limitation instead of inventing an `evidence_mapping` key or another universal schema.
- Deliver truthful render, version, and change records: actual editor/library and renderer names and versions, commands, timestamps, exit status and warnings, relevant input/output hashes, and a concise per-pass slide/object change log with reason and source basis. Keep these records in the contract-permitted result/artifacts and distinguish verified facts from unresolved issues.
- Deliver template and font information: the inspected template/starting-deck master, layout, placeholder, theme, and font-hint inventory, plus only verified facts about available, missing, substituted, or fallback fonts. Do not claim font embedding, availability, or template inheritance without evidence. Surface this information through the permitted contract fields/artifacts; if they cannot carry it, report the limitation without adding arbitrary fields.

The live `output_contract` remains authoritative for the exact result shape, artifact names, paths, and status conventions. These obligations do not authorize extra keys, invented output files, or unrequested formats. A successful structural audit is not itself a delivered preview, evidence mapping, render/version/change record, or template/font verification.

For this challenge, observe the package/runtime limits: at most 50 UTF-8 text files, 500 KB per text file, 2 MB total text, and no symlinks. Runtime execution is bounded by 64 model requests, 900 seconds, and 16,384 tokens per response (including reasoning); respect any stricter live runtime limit. Do not create or submit PDF/DOCX/PPTX as Skill-package files; such formats are runtime deliverables only when the live task requests them.

## Illustrative example — schematic, non-formal, not executed

This example is only a sketch. It is not an official/frozen case, a Harbor `case.json` schema, a fixed `output_contract`, a real run, or a prepared answer. All identifiers, values, and paths are placeholders. Nothing here has been executed or rendered, and it does not define a `result.json` shape.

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
    "Copy audience, timing, page, source, and uncertainty rules from the actual frozen task; do not infer them."
  ]
}
```

The actual case/task and referenced files remain authoritative. In particular, an actual run must read and preserve the complete `output_contract` from the real case; this sketch omits it and is not a substitute.

### Example request/call (illustrative only)

A request to this Skill could say: “Using the actual frozen case and its referenced files, adapt the source-grounded content to the supplied template and starting deck. Preserve the real audience, duration, page limit, source rules, uncertainty rules, and complete output contract. Inspect and map the actual layouts before editing, then render and inspect every slide. Report unmet requirements and uncertainty from observed evidence.”

A structural audit could use actual paths as follows; this placeholder command has not been run and does not render slides:

```text
python /skills/weekly-skill/pptx_audit.py /input/templates/template-id-placeholder.pptx /input/starting-decks/starting-deck-id-placeholder.pptx --out /app/work/template-starting-deck-audit.json
```

### Example output status (illustrative, not a run result)

- Execution: not performed.
- Rendering: not performed; no PPTX/PDF/PNG was created by this example.
- Structural audit: not run; placeholder assets were not inspected.
- Source evidence: the locator is a placeholder and has not been verified.
- Uncertainty: actual case, output contract, sources, template, starting deck, renderer, and visual result are unknown. No content, quality, editability, or export-parity claim follows.

This status is explanatory prose, not a required output schema, case, or fixed contract.

## Bundled structural audit utility

`pptx_audit.py` is a read-only, standard-library utility for `.pptx`/`.potx` files. It reports hashes, slide order/size, masters/layouts, placeholders, theme font/color hints, slide text/geometry, chart/image relationships, notes presence, and structural findings. Example invocation only:

```text
python /skills/weekly-skill/pptx_audit.py /input/example-template.pptx /input/example-deck.pptx --out /app/work/example-audit.json
```

It does not render a deck, validate source science, detect visual text overflow, or certify editability/export parity. Use the full workflow above regardless of its findings.
