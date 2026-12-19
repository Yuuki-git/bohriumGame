---
name: scientific-figure-evidence
description: Use when an agent must read scientific figure images or accompanying tables, extract axes, units, series, points, uncertainty, significance, scale bars, and connect claims to figure-caption-body evidence. Focus on evidence-grounded figure/table interpretation, not for raw-data statistical analysis, general paper summarization, plotting, image generation, or diagnosing specimens from images.
---

# Scientific Figure Evidence

## Harbor runtime contract

This is an evidence-first figure and table reading skill. Run it on the real case files; never substitute a remembered paper, a guessed dataset, a prepared answer, or an image reconstructed from a caption.

1. **Read the real contract first.** Read `/input/case.json`, `/input/task.md`, and inventory every file recursively under `/input`. Record the exact `case_id`, task questions, `output_contract` keys, types, required filenames, and allowed status values. Do not assume labels identify the content. If `environment/resources.yaml` is available, inspect it for declared tools and resolve bundled paths relative to that file; verify a tool/file is actually accessible before relying on it.
2. **Respect the required scope.** Use the actual original image supplied for the case and inspect every panel in it; inspect and extract all original tables actually supplied in the case materials. Inventory cited figures whose pixels are absent, state the missing image as a gap, and do not construct or infer its pixels. The organizer's input revision says that these absent images are not hidden tasks.
3. **Keep the contract intact.** Preserve every original `output_contract` field with its required type, literal tokens, and enum. Include the actual `case_id`. Do not silently fill an unprovided placeholder with an empty string, zero, empty list, or invented summary. Add evidence, uncertainty, and status only in fields permitted by the contract; if extra keys are disallowed, do not break the schema. Save the genuine runtime result to `/app/output/result.json`; never put a prepared `result.json` in this Skill package.
4. **Be honest about perception.** Inspect the actual image visually using the available image viewer or a rendered page preview. OCR and extracted PDF text are aids, not substitutes for visual inspection. State whether visual inspection/rendering actually occurred. Never claim a render, visual check, calculation, tool call, or measurement that did not happen.

## Workflow

1. **Map inputs and task.** Make a file inventory with file type, actual content, and relevance. Identify the source paper/document, target image, every supplied table, captions, figure/table references in body text, page numbering, and any supplementary materials. Distinguish printed page numbers from PDF page indices. Resolve the requested answer before extracting unrelated details.
2. **Inspect the image and all tables.** Review the complete original image at readable scale, not just a thumbnail or OCR result. Segment and label every panel (a, b, …) as printed. Record what is visible and what is clipped, obscured, low-resolution, or ambiguous. Read every supplied table cell, header, unit, footnote, and merged/continued heading; preserve missing cells as missing, not estimated values.
3. **Read axes before data.** For each panel, record plot type; x/y axis titles and exact units; linear/log/log base/other/unknown scale; direction; range and tick labels/positions; zero or truncated baseline; and whether axes are shared or dual. Map each series to its legend entry using color, marker, line style, and caption/body evidence. If a second axis or series mapping cannot be established, mark it unresolved rather than choosing the convenient interpretation.
4. **Extract only supportable elements.** Capture task-relevant visible ticks, curve/point/bar values, peaks, error-bar extents, significance marks, scale bars, and annotations. Separate values printed in text from values estimated by digitizing pixels. If deriving values from image coordinates, use the calibration method and uncertainty rules in `references/figure-reading-protocol.md`; do not report more precision than the image supports. Do not turn grid lines, panel labels, legend samples, or annotation arrows into data.
5. **Cross-check without conflating sources.** Compare image observations against the exact caption, relevant body passage, and table cells. Attach a location to each key value and claim (file plus printed page/PDF page, figure/table and panel, and a local cue such as tick, legend item, cell, or quoted phrase). Keep disagreements side by side with provenance; do not silently average, overwrite, or resolve them. A caption/body statement is not a visually observed value.
6. **Answer in the requested form.** First satisfy the task and its exact output contract. Where the contract permits, report structured figure/panel, axis, series, values, uncertainty, evidence, missing information, and status fields as described in the reference. Distinguish direct observation, digitized estimate, interpretation, and unknown. Cite evidence next to claims, not only in a bibliography at the end.
7. **Validate and save.** Check axis units/scales, every series-to-legend mapping, all requested elements, all supplied tables, evidence anchors, arithmetic/unit conversions, and contract types/enums. Maintain a per-item `verification` ledger (`pass`/`fail` with a reason) where the output contract allows it. Save an honest partial result early when the task is lengthy, then update it after checks. Write only runtime results/artifacts under `/app/output` and scratch work under `/app/work`.

## Evidence and uncertainty rules

- Use explicit evidence classes: **directly reported** (printed in source text/table/caption), **visually observed** (visible in the image), **digitized estimate** (derived from calibrated pixels), **interpretation** (reasoned from evidence), and **unknown/not reported**. Do not label a visually estimated curve point as an exact source measurement.
- Give every numerical value its unit, source location, readout class, and appropriate precision. Keep original units. Convert units only with a stated, verified conversion factor, while retaining the source value and unit. Never infer an unstated unit, statistical test, replicate count, sample size, normalization, or error-bar meaning.
- Error-bar geometry is observable; SD, SEM, confidence interval, range, or another statistic is a semantic claim. Assign that meaning only when explicitly supported by the caption, methods, legend, or task source. Otherwise report “error-bar type not stated.”
- For significance, transcribe the literal symbol and its bracket/connection. Report the comparison, threshold, test, correction, and n only when the supplied source explicitly identifies them. A star alone does not identify the test or effect size.
- For a scale bar, transcribe its displayed length and unit and identify the panel. Convert a specimen length only if the bar is legible and the measurement path is well-defined; include the ratio and uncertainty. Do not infer physical dimensions from an unlabeled bar.
- Do not infer causality, mechanism, biological identity, or statistical significance from appearance alone. Separate what the image shows from what the authors say and from your interpretation.

## Validation

Use separate states where the contract permits them:

- `parse_status`: `ok` when all required inputs can be read; `partial` when some source content is unreadable or missing; `failed` when essential inputs cannot be parsed.
- `case_status`: `completed` only when all requested work is supported and checked; `partial` when useful work is done but a required part remains unresolved; `blocked` when a missing input/tool prevents the required task; `failed` when execution produced no meaningful usable result.

These states are not interchangeable. Follow any stricter enum in the case contract and place status in its designated field; do not add forbidden keys. Before finalizing, verify:

- the supplied target image was actually inspected and every panel was considered;
- all supplied original tables were inventoried and the requested table cells/footnotes captured;
- axis type, tick scale, direction, units, dual-axis mapping, and legend mapping are evidence-based;
- each extracted value has a location, unit, precision, and readout class;
- error bars, significance marks, scale bars, and absent image pixels have explicit boundaries;
- figure, caption, body, and table statements are not misattributed or silently reconciled;
- every output-contract field/type/enum and `case_id` is preserved, with no unsupported defaults;
- status, missing information, and any `fail` checks explain what needs human follow-up.

## Failure modes

| Symptom | Likely cause | Action |
|---|---|---|
| Figure is missing or page is clipped | Input package lacks pixels or the crop hides axes/panels | Record the exact missing file/region and consequence; do not reconstruct it from caption or prose. Complete other supported work and mark partial/blocked. |
| Axis ticks or units are unreadable | Low resolution, OCR error, crop, or ambiguous typography | Reinspect at higher available scale and compare source text. If still ambiguous, give alternatives only when visible and mark the value unknown; do not guess. |
| Axis could be log, broken, or dual | Tick spacing/labels or axis assignment insufficient | List observed ticks and labels; classify as unknown until source evidence resolves it. Never linearly interpolate a log axis. |
| Curves overlap or legend is absent | Visual identity cannot be uniquely mapped | Report visible geometry and the unresolved mapping; do not assign a series name by color memory or narrative convenience. |
| Error bars/stars appear without definition | Caption/methods omit semantics | Record the mark as observed and its location; leave statistic, test, threshold, or comparison unknown. |
| Table extraction conflicts with a figure/text | Different precision, conditions, or source inconsistency | Preserve each value with its own source anchor and explain the conflict; do not silently choose one. |
| Visual/PDF/OCR tool is unavailable | Runtime does not expose the expected capability | Use only accessible source text and explicitly state that pixels were not visually inspected; do not claim image-derived extraction. Mark affected work partial/blocked. |
| Time or request budget is nearly exhausted | Remaining work exceeds budget | Preserve the contract-valid partial result, prioritize the task's required image and all supplied tables, then evidence/status/uncertainty checks. Do not invent a complete answer. |

For calibration equations, uncertainty propagation, field guidance, and a placeholder-only invocation example, read `references/figure-reading-protocol.md` and `examples/minimal-call.md` as needed.