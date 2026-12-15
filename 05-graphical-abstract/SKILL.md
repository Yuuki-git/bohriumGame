---
name: graphical-abstract
description: Create a source-grounded, one-page graphical abstract from the actual case materials, preserving the question-to-conclusion story, scientific entities, data encodings, editable source, evidence mapping, and verified exports. Use for the graphical_abstract challenge; not for manuscript writing, statistical analysis, or decorative illustration.
---

# Graphical Abstract

## Mission and boundaries

Create one coherent, readable graphical abstract from the live case materials. The page should communicate, in the requested reading order, the research question or motivation, the method or intervention, the core result(s), and the conclusion or implication. Treat every visible label, arrow, grouping, number, and visual encoding as a scientific claim. This Skill does not write the paper, select statistical methods, design an experiment, or invent an attractive substitute when evidence is missing.

Use only the supplied paper, data, figures, task instructions, and other materials that the live case authorizes. Do not infer a gene, mechanism, measurement, causal direction, effect size, condition, citation, software capability, benchmark score, or output status from a filename, topic label, general knowledge, or a plausible story. Preserve the distinction between an observed result, an author interpretation, a proposed mechanism, and a layout choice. If an essential fact is ambiguous or absent, show the uncertainty or leave it out and report the limitation.

## Package resources

This is an instructions-only Skill: no scripts, templates, or external dependencies are bundled or prescribed. Runtime editors, PDF/data parsers, fonts, renderers, and exporters must be verified in the actual supplied environment before use; do not invent their availability, versions, or installation commands. The `/input`, `/app/work`, `/app/output`, and `environment/resources.yaml` references below are runtime interfaces, not missing package resources.

Submission limits are 50 UTF-8 text files, at most 500 KB per file and 2 MB total, without symlinks. These limits apply to the Skill package, not genuine runtime graphic outputs. The run budget is 64 requests, 900 seconds, and 16,384 tokens per response including reasoning. Reserve enough budget to attempt both preview formats and write the final contract; stop low-value refinement before exhausting it.

## Harbor runtime contract

At the beginning of each run:

1. Read the actual `/input/case.json` and task instructions (normally `/input/task.md`; locate the supplied file if the runtime uses another path). Parse and retain the exact `case_id`, workorder, requested page/size/aspect ratio, audience, language, output formats, and the complete `output_contract` including field names, types, required values, nesting, and status vocabulary.
2. Inventory the actual `/input` files and referenced resources. Read the original paper/PDF, source data, figure legends, templates, and starting assets themselves. Inspect `environment/resources.yaml` only at its actual supplied path. Verify available editors, parsers, fonts, renderers, and exporters before relying on them; never claim a tool or version is installed without evidence.
3. Use `/app/work` for copied inputs, extraction, evidence ledgers, drafts, renders, audits, and temporary files. Use `/app/output` only for genuine final artifacts and the contract-conforming `result.json`. Never modify supplied inputs.
4. Never prepare an official fixed-case answer in advance. Do not use sample values or placeholder art as if they were case results. If a required input or output capability is missing, preserve the exact contract and return an honest partial/blocked status allowed by that contract.

## Evidence-first content model

Before drawing, create a compact evidence ledger in `/app/work` with stable IDs. For each proposed claim, record:

- the claim in faithful wording, its role (`question`, `method`, `result`, `conclusion`, or `context`), and its source locator (file, PDF page, section, figure/table/panel, paragraph, or data row/column);
- every scientific entity, its exact source label, supported type/identity, context, and any unresolved synonym or species ambiguity;
- each relationship, arrow direction, interaction/process type, condition, and evidence strength; never turn correlation into causation or sequence into mechanism;
- every displayed value, unit, category, sample/condition, transformation, and visual variable; record the source field and exact mapping;
- explicit task constraints and design choices separately, so a layout decision is not mistaken for source evidence.

Build a claim-to-panel map before authoring. Every panel and prominent label must point to one or more ledger IDs. Every numerical or categorical encoding must point to an actual source value and a deterministic mapping rule.

For quantitative charts, match the supplied source-data rows and columns to the correct panel, series, and conditions. Never estimate values from plotted pixels. If underlying data are absent, disclose the gap and use only explicitly reported values; do not reconstruct a series or claim a required source-data check passed. If the source provides no quantitative values, do not imply a quantitative color scale, size scale, or effect magnitude.

For `figure03`, identify the primary biological source from the live workorder and supplied originals; the identifier alone does not mean Figure 3 of a paper. For each biological entity and relationship, cite the supporting original passage or panel with its legend, plus underlying data where relevant. Evidence for both endpoints alone does not establish a link. Treat secondary redraws or summaries as context only; flag missing primary evidence and omit unsupported claims.

Keep source evidence, author interpretation, and presentation inference visibly distinct. If sources conflict, preserve and label the conflict; do not silently adjudicate it, and qualify or omit any conclusion that depends on the unresolved conflict. Preserve source conditions and qualifiers beside the claims they constrain (for example, tested sample, treatment, time point, model, or direction); do not let a broad panel heading imply a result beyond those conditions. For causal or spatial diagrams, use only relations supported by the source and distinguish co-occurrence, sequence, association, observed localization, and proposed mechanism. Geometry (relative position, size, orientation, overlap, enclosure, distance, and flow) is also a claim: use source-supported placement, or label an explanatory placement as schematic/not to scale. Such a label clarifies only the depicted geometry; it cannot justify an unsupported entity, relationship, direction, or causal implication. Trace each conclusion to its supporting result, keeping author interpretation and broader implications qualified rather than presenting them as observed outcomes.

## One-page narrative and visual grammar

Plan the page against the frozen canvas and audience before drawing. Use a clear reading path such as `question → approach → result → conclusion`, or the order explicitly required by the case. Layout may vary with the content and canvas. When multiple layouts meet the same evidence, reading-order, and legibility constraints, retain the current layout if suitable; for a new choice, use the case/task or claim-ledger order as a stable tie-break. This supports repeatability without prescribing one layout for every case.

Rank source-supported claims by relevance to the workorder and directness of evidence; select one primary result as the focal claim, place its immediate evidence in the dominant panel, and subordinate or omit secondary results. Keep methods and conditions legible beside the claims they constrain. Visual prominence signals narrative priority only, not effect magnitude or evidential certainty. Give each panel one job and one concise claim.

- Use real entities and preserve their hierarchy, spatial relationships, direction, and conditions. Do not add a familiar pathway step or object merely to make the composition look complete.
- Choose visual channels deliberately. A color, length, area, opacity, line style, or icon may encode only what the ledger defines. Use redundant non-color cues for important distinctions and include a legend for every non-obvious encoding.
- Keep labels, units, scale bars, figure identifiers, sample conditions, and limitations that the task requires. Do not remove a qualifier to make a title stronger.
- Establish a stable typography hierarchy and sufficient whitespace. Prefer fewer supported elements over an overcrowded page. If the required content cannot fit at a readable size, split only when the contract permits it; otherwise disclose the legibility limitation.
- Do not paste a paragraph or a full paper page into the abstract. Do not present a generated icon or decorative background as evidence.

## Editable authoring

Select the best editable format supported by the actual environment and contract. Prefer a layered SVG, editable slide/page source, or the supplied native source. Preserve any supplied source rather than rebuilding it from a screenshot. Use stable IDs/names for panels, entities, arrows, labels, legends, and data marks, and keep a companion map from object ID to evidence ID. Keep text as text and arrows/shapes as separate editable objects; do not flatten the only source into a PNG. If an image from the paper is reused, keep it as an image object and record its exact source, crop, scale, and any permitted adjustment.

For SVG, use valid dimensions and viewBox, semantic groups, editable text, explicit marker definitions, and a logical layer order. For an editable deck/page, preserve the real template/master and use native placeholders or shapes when the case supplies them. Use only actual software and libraries available at runtime; record versions and commands actually run. A source file is not an export merely because its extension was changed.

## Render and validation

Inventory output formats against the live task, contract, and challenge requirements. A missing contract field is not an explicit exclusion and does not waive a challenge-required deliverable. This challenge requires an editable SVG and genuine PDF/PNG previews; preserve any supplied native editable source as well.

Treat a format explicitly excluded by the live task or contract as not applicable only when that exclusion does not conflict with a separate challenge requirement; explain it in the existing validation record without downgrading the outcome for that exclusion alone. If a live exclusion conflicts with a challenge-required format, report the conflict and affected artifact; do not silently mark it not applicable, override either instruction, or report full compliance while the required artifact is absent. Use only the contract's allowed status vocabulary.

Render required exports from the final saved source with a verified available renderer. If a required format cannot be rendered, record the observed failure and missing artifact, retain genuine partial outputs, and report a truthful partial/blocked outcome. Never substitute a filename, source code, or a claimed render for a real preview, and never add or change contract fields to force success. Inspect the complete rendered page at the target size and, where possible, at readable zoom. Check:

- page size, aspect ratio, slide/page count, and required output filenames;
- the intended question-to-conclusion reading order and one main claim per panel. Inspect a destination-appropriate reduced whole-page view of the final preview as well: the core result(s) should remain the visual focus, and the reading path should be apparent without zooming into individual panels. Record which preview and viewing size/scale were actually inspected; SVG font attributes or background area alone cannot prove this. If the hierarchy fails, rebalance panels or remove non-required detail before shrinking labels, retaining required findings, conditions, units, and legend cues;
- entity names, arrows, relationships, conditions, values, units, legend labels, scale bars, and citations against the evidence ledger;
- no clipping, unintended overlaps, hidden/colliding arrows, missing glyphs, illegible text, excessive density, accidental blank areas, or misleading alignment; for every spatial feature (relative position, size, orientation, overlap, enclosure, distance, or flow), verify source support or label it schematic/not to scale;
- data-to-visual mappings follow the recorded rules, units, transformations, and scale domains; legend keys/scales match the encodings within their stated scope and are actually used. Repeated marks or redundant cues may share a legend key, and a continuous scale need not list every numeric value;
- the editable source parses/opens, semantic objects remain separate, and exported PDF/PNG/SVG are genuine renderings of that source;
- fonts, resolution, color mode, and transparency only when the environment can actually verify them.

After any material repair, rerender and repeat the whole-page inspection. Record checks as `passed`, `failed`, or `not_checked` with the observed evidence and reason. Do not claim that a renderer, font, editability, or export passed merely because a command returned zero. Confirm that each preview was rendered from the final saved source, not a stale intermediate; record the source/export filenames and the actual render attempt or failure so provenance is traceable.

## Delivery and result.json

Write genuine final artifacts to `/app/output`, normally including the editable source, required PDF/SVG/PNG exports or previews, an evidence/claim-to-object map, a data/legend mapping, and a concise change and validation record. Keep intermediate ledgers and renders in `/app/work` unless the contract requires them as final artifacts.

Construct `/app/output/result.json` from the live case contract on every run. Preserve every required `output_contract` field exactly, preserve the actual `case_id`, and use only the contract's allowed status and artifact-path structure. Do not replace the contract with an invented summary schema or omit a required nested field. Ensure every referenced path exists and is readable. Distinguish missing source material, scientific ambiguity, unsupported export, render failure, and successful checks. A partial result must remain truthful and must not contain fake placeholder files, fabricated evidence, or guessed benchmark scores.

## Minimal example (illustrative, not an official case)

**Example input:** A hypothetical `/input/case.json` supplies a `case_id`, a `graphical_abstract` workorder, and its own complete `output_contract`; the accompanying task requests a one-page abstract from a supplied paper, figure legend, source data, and editable starting figure. Their scientific content and exact contract values must be read at runtime, not filled in by this example.

**Example call:** “Run `graphical-abstract` on the supplied case. Read the live case contract and original materials, build an evidence-backed one-page question–method–result–conclusion graphic with an editable source, create only genuine requested exports plus the challenge-required PDF and PNG previews, inspect the final render, and report provenance and uncertainty in the exact result contract.”

**Example output (schematic only; not produced or rendered):** An editable layered source, its genuinely rendered PDF and PNG previews if rendering succeeds, an element-to-source and data/legend map, a version/change and validation record, and `result.json` retaining the input `case_id` and every original contract field. In a real run, report absent inputs, missing previews, or failed checks using only the actual contract's allowed status and uncertainty fields. This example defines neither a replacement JSON schema nor scientific results; no example files, successful checks, or renderings are claimed here.
