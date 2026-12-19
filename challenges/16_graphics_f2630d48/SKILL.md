---
name: scientific-figure-label-repair
description: >-
  Use for image-editing tasks that correct scientific figure labels or lay out
  case-provided Chinese, English, or bilingual labels while preserving the figure.
  Requires the supplied source image, exact replacement text or confirmed
  bilingual mapping, target locations, language version, and font constraints.
  Not for translating or shortening scientific terminology, redesigning figures,
  changing scientific data or relationships, or generating an unrequested language.
---

# Scientific figure label repair and bilingual layout

Make the requested image, not a textual suggestion. Treat the input's exact replacement text, output language, fonts, allowed edit region, and `output_contract` as controlling. The source image is evidence for appearance and object location; OCR is only a locator, never authority for scientific wording. Do not infer translations or silently normalize symbols.

## Runtime contract — read before editing

1. Read `/input/case.json` and `/input/task.md` completely. List and inspect every file under `/input`; identify the original image, any annotations, the supplied old-to-new text or confirmed bilingual table, font constraints, target language(s), and permitted edit scope. Read `/environment/resources.yaml` and inspect the tools/resources actually available in this run before choosing an editor, renderer, OCR, or preview route. Do not assume a tool exists because a previous case had it.
2. Parse `case_id` and the complete `output_contract` from the actual case input. Record the required filenames, file types, JSON keys, value types, allowed status values, and any required audit fields verbatim. Preserve spelling, case, nesting, and types. Do not replace the contract with a template, add guessed defaults, rename fields, or emit extra files unless the contract allows them. `/app/output` is the only final-output directory; use `/app/work` only for temporary working files if needed. Never write result files into the Skill package.
3. If an input, contract field, or required tool is absent or ambiguous, do not guess. Continue only with safely supported work; mark the case `partial` or `blocked` using an allowed contract value and explain `missing_information` (or the contract's equivalent). If an allowed status field does not exist, report the limitation in the closest permitted field. Never claim an artifact or check that was not actually produced.

## Workflow

### 1. Inventory and label/object map

Open the source image using an available image viewing tool. Locate every requested target by the case's object/location description and, if helpful, coordinates or annotations. Create a working map for each target before editing:

| ID | Object/location anchor | Source label as seen | Exact requested replacement | Requested language(s) | Font/layout constraints | Allowed region |
|---|---|---|---|---|---|---|

Keep the source transcription, the user-provided replacement, and the target object association distinct. If an old label cannot be identified unambiguously, stop that edit and ask for clarification if interaction is possible; otherwise record the ambiguity and mark it unverified. Do not use OCR output to fill missing replacement text.

### 2. Freeze scientific content and language

- Copy replacements exactly from the case, including capitalization, punctuation, Greek letters, minus signs, en/em dashes, decimal points, significant digits, units, qualifiers, and Unicode/subscript/superscript characters. Preserve distinctions such as `−` vs `-`, `μ` vs `µ`, `×` vs `x`, and `CO₂` vs `CO2` when the supplied string distinguishes them. Do not correct, translate, abbreviate, paraphrase, reorder, or omit any supplied content. **Do not abbreviate or cut supplied labels, units, qualifiers, or parenthetical conditions to make them fit.**
- For bilingual output, use only the case-confirmed pairings and render only the requested language version. If English-only is requested, keep English even when the surrounding prompt is Chinese; likewise, do not add a second language unless requested. Never decide a scientific translation yourself.
- A visual line break may be introduced only to fit a long label without changing its reading order or wording. Break at a natural phrase boundary; do not split a number from its unit, a symbol from its sub/superscript, or a qualifier from the term it limits. Keep the exact text in the working map for character-level comparison.
- Follow supplied font family, script coverage, weight, and size requirements. If the specified font is unavailable, do not silently claim it was used; use a suitable available fallback only if the case permits and record the substitution. If no compliant option exists, mark the result partial/blocked rather than changing the text.

### 3. Plan the layout and protect the figure

Before calling an editing tool, choose the smallest effective edit region for each label. Preserve the figure's canvas, panel arrangement, plotted data, geometry, colors, legends, arrows, leader lines, markers, scale bars, axes, and logical relationships outside the explicitly permitted text/layout area. Do not regenerate or redesign the whole figure when localized editing is available. Keep each label visually attached to its original object; do not move a label across objects or change an arrow/leader-line endpoint to make room.

For long or bilingual labels, use the case's layout convention first. Then adjust, in this order: line wrapping, spacing/alignment, modest position within the allowed region, and font size within the case's permitted limits. Keep all text legible at the final image's intended viewing size; preserve hierarchy and consistent style. Avoid overlap with data marks, other labels, borders, or key relationships. Do not shrink below an explicit minimum font size, cover key content, or solve crowding by shortening wording. If no valid layout fits the exact text and constraints, report the conflict instead of dropping content.

### 4. Edit with the available image tool

Use an actually available image-editing or generation tool that can take the source image and the specified local change. Prefer direct text/vector-node editing for editable source formats and localized mask/inpaint plus exact text placement for raster images. Keep masks tight to the target lettering/background and away from plotted marks and connectors. When the tool supports preservation/reference controls, use them to retain the unchanged image. Supply the exact replacement text as literal text, explicitly forbid changes outside the approved region, and request only the required language version.

Do not rely on a text-only response, prompt-only proposal, OCR transcription, or an unexecuted tool call as an edited image. Save the actual final image in the exact contract-required path and format under `/app/output`. Keep intermediate renders and crops outside `/app/output` where possible. If no suitable editing tool is available, do not fabricate an image or claim completion; produce the honest partial/blocked result allowed by the contract.

### 5. Verify the actual rendered final image

After editing, render/export the final image to its required format and open that actual output in an available preview/viewer. Inspect the whole figure and zoom/crop every changed label. Compare each one character-by-character against the exact requested string and the language table; separately confirm symbols, numbers, units, qualifiers, capitalization, and requested language(s). Check that wrapping has not lost or duplicated content and that no text is clipped, overlapped, too small, or detached from its object.

Compare the final image with the source, especially outside the authorized regions. Verify that non-target structures, data marks, colors, axes, panel order, arrow/leader-line directions, and logical associations remain unchanged. Use a visual side-by-side or difference tool if available, but do not report a diff check unless it was run. Record each check and its evidence in the contract-required audit output. A tool's success message is not visual verification.

A check can be `pass` only after observing the actual rendered final image. If the output cannot be opened, mark visual/render verification incomplete. If any target is uncertain, clipped, altered outside scope, or text-inexact, revise and inspect again; if the available tool cannot resolve it, report partial/blocked rather than calling it pass.

### 6. Write truthful contract outputs

Always write the real `/app/output/result.json` required by this challenge runtime. Its root JSON object must contain the original `case_id` value exactly as read (same type and spelling) and every mandatory result field required by `output_contract`; preserve required filenames/paths, keys, types, and allowed status values literally. Do not add a wrapper, invent a schema or status vocabulary, or add unexpected files. Write other required artifacts only to their contract-required paths under `/app/output`. If the contract permits status values `completed`, `partial`, or `blocked`, use them according to observed completion; otherwise use only its allowed values and explain the limitation in a permitted field.

The audit must identify each target mapping and report separate evidence for text accuracy, language compliance, layout/readability, and preservation of non-target content to the extent supported by the contract. Distinguish `not checked` from `pass`; never treat missing evidence as success. If `case_id` or a mandatory contract value is absent, do not fabricate it. Emit the most truthful contract-compatible result possible, explicitly noting the blocker; if no valid representation exists, state that the contract could not be fulfilled instead of inserting a made-up value.

## Validation gates

- **Before editing:** case and task read; all input assets listed; exact output contract captured; requested labels mapped to objects; output language, fonts, and allowed edits recorded.
- **Before completion:** actual editing tool called; required final image exists at its contract path; final image rendered and opened if an available preview tool exists; every target checked against its exact replacement; non-target preservation inspected; audit and result JSON match the actual contract; all final files are in `/app/output`.
- **Completion claim:** say “completed” only when every mandatory contract output was produced and all required checks passed on observed artifacts. Otherwise use the contract's partial/blocked equivalent and list exactly what is missing or unverified.

## Failure modes and safe fallback

| Symptom | Safe action |
|---|---|
| No source image, target cannot be located, or replacement/pairing is missing | Do not infer or edit the ambiguous label; record missing information and mark partial/blocked. |
| Editing, font, render, or preview tool is unavailable | Do not claim image generation or visual verification; preserve any truthful contract metadata and state the limitation. |
| Exact text does not fit the allowed area | Try permitted wrapping, alignment, position, then size adjustments; never abbreviate or erase scientific qualifiers. If still impossible, report the conflict. |
| Tool changes non-target content or produces garbled symbols | Reject that render, retry with a smaller edit region or suitable tool; otherwise report partial/blocked. |
| Time or request budget is low | Prioritize contract reading, inventory/map, one actual edit, exact text and language checks, preview when available, and truthful result JSON. Do not fabricate omitted checks or outputs. |

## Output discipline

The submission package contains instructions only. Runtime images, audits, and `result.json` belong under `/app/output`, not beside this Skill. Do not include credentials, tokens, hidden test inputs, or pre-made answers in the package. Do not claim successful rendering, image inspection, or platform scores unless those actions actually occurred in the current run.
