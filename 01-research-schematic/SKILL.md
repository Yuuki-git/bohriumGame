---
name: research-schematic
description: Build or edit source-grounded scientific relationship schematics and mechanism diagrams with editable vector sources, verified exports, and traceable evidence. Use for the editable_relationship_schematic workorder or similar scientific figures; not for statistical analysis, literature reviews, posters, covers, or decorative illustration.
---

# Research schematic workflow

Create a scientifically faithful, editable schematic from the actual case materials. This skill supports the `editable_relationship_schematic` workorder: extract entities, relations, source data, and visual constraints; build or revise a diagram; export and inspect the real deliverables; and preserve evidence and change provenance. It does not authorize preparing benchmark answers in advance, inventing case facts, or claiming unperformed checks.

## Harbor runtime contract — mandatory

1. Inspect the live runtime, not assumptions: read `/input/case.json`, locate and read the actual `task.md` (normally `/input/task.md`; inspect `/input` if its path differs), and inspect available source files/resources. Read original PDFs or other primary materials themselves; filenames, labels, and case descriptions are not evidence of their contents. For evidence in PDF figures, tables, or image-only pages, inspect the relevant page images and captions as well as extracted text; identify unread portions if that inspection is unavailable rather than treating incomplete text extraction as absent evidence. Do not substitute cached examples, hidden-test knowledge, or prefilled answers.
2. Parse `case_id`, `workorder`, the complete `output_contract`, required artifact types, and all task-specific constraints from the actual inputs. Do not infer missing fields. If a required input or artifact capability is unavailable, record that limitation and its effect honestly.
3. Use `/app/work` for temporary/intermediate work and `/app/output` for final artifacts. Deliver actual files, including `result.json`. Preserve every field required by the supplied `output_contract` with its expected structure, and include the actual `case_id`; do not replace the contract with a convenient subset. Put real result values in the contract-defined fields. If a field cannot be satisfied, report its truthful status/reason in the allowed structure rather than fabricate success. Do not put case answers or fixed-case outputs into this reusable Skill.
4. Inspect output files after creation. Do not claim a render, source comparison, font check, checksum, or software capability unless it was actually performed with an available tool. Never report invented scientific facts, software state, benchmark scores, or platform records. The evaluator supplies comparison materials; do not create or imply a benchmark result without actually running the specified comparison.
5. The Skill is installed at `/skills/weekly-skill`; resolve any bundled resources relative to that directory, not an author-machine path. The submission package is limited to 50 UTF-8 text files, each at most 500 KB and at most 2 MB total, with no symbolic links. Generated binary deliverables belong in `/app/output`, not in the reusable Skill package.
6. Stay within the organizer's runtime budget: 64 model requests, 900 seconds, and at most 16384 tokens per response including reasoning. Bound discovery and export retries; retry only after a concrete corrective change, leaving time for both PDF/PNG render attempts, inspection, and a truthful `result.json`.

## Evidence-first figure plan

Before drawing, build a compact evidence ledger from the actual materials:

- **Entities:** exact source terminology, identity/type, stable diagram ID, source locator (file plus page/section/figure/table/row or equivalent), and any ambiguity.
- **Relations:** source-supported subject, predicate, object, direction, relation class (e.g. containment, parallel, upstream/downstream, causal, temporal, association), exact evidence/locator, and certainty. Preserve qualifiers, negation, conditions, and direction in both the evidence record and the visible diagram; an edge label, panel heading, or legend must retain any condition that changes a claim's scope. Do not turn association or sequence into causation, imply direction without evidence, or add an unsupported edge. Leave unresolved relations out or visibly mark them as unresolved only when the task calls for it.
- **Data and legends:** transcribe only supplied values, units, categories, and labels with their original locations. For `figure03`, use the primary biological source materials. For charts, use the real source data, not values inferred from a plot or invented for visual balance. Check each plotted category/value/series against the source and its legend/color mapping. This task does not include statistical analysis or choosing statistical methods.
- **Visual constraints:** record requested figure purpose, audience, panel/canvas/aspect ratio, reading order, required labels, language, color/legend rules, and export specifications. Distinguish explicit constraints from design choices.

Resolve contradictions by preserving both source claims and flagging the conflict with precise locators; do not silently choose one. If evidence is incomplete, continue only with supported content and state what is missing. Keep a source-to-element map (for example, node/edge ID → source locator and evidence) in the output contract's appropriate field or as an actual companion file when allowed.

## Editable construction and editing

Preserve/edit an existing source when provided and keep it synchronized with the SVG deliverable. For this workorder, SVG is the required editable vector deliverable, not an optional alternative; use it as the final diagram source for PDF/PNG exports. If SVG cannot be produced, report that artifact as partial/blocked using the live contract's allowed structure rather than silently substituting another format. Keep text as text, assign stable IDs to meaningful nodes, edges, labels, panels, and legend entries, and group layers by semantic role. Maintain a clear reading order; route connectors behind nodes; make arrowheads and line styles express only evidence-supported relation types. Use layout, shape, labels, and line patterns as well as color so meaning is not color-only. Keep the legend exactly aligned with the elements and data it explains. Do not flatten the only editable source into a raster image.

Inspect installed/available renderers and editors before choosing commands or promising formats. Use them only when genuinely present and permitted. From the final editable diagram source, explicitly attempt genuine PDF and PNG preview renders; do not count a stale/pre-existing export, a renamed file, or a render from an intermediate source as an attempt. If the diagram changes after either render, regenerate both previews from the final source and inspect those versions. Record each format's actual outcome. If a format cannot be rendered or an attempt fails, report it as partial/blocked (or the closest truthful status allowed by the output contract), explain why, and never claim success. Produce the required editable source plus actual exports/previews. A PNG is a raster preview, not an editable source. Preserve originals; record source version, meaningful edits, and export settings in the result or an allowed companion change record.

## Validation and delivery

Before finalizing, perform the checks supported by the runtime and record results, not intentions:

- **Evidence audit:** every visible scientific entity, relation, direction, number, unit, and legend mapping is traceable; no unsupported claim has slipped into titles, arrows, labels, or visual metaphors.
- **Editability/source audit:** the editable file opens or parses with an available tool; semantic layers and text remain editable; edits relative to the supplied source are described. If no original source exists, identify the generated source as new rather than implying a source edit.
- **Render audit:** render the actual target exports; inspect the PNG/PDF preview for clipping, overlap, illegible text, missing glyphs, broken connectors, missing legend elements, and inconsistent colors. Verify requested dimensions/resolution, fonts, and color mode only where an available tool can establish them; state unverified items.
- **Integrity audit:** compare source and export content visually or programmatically where possible, and retain actual source/data locators, edit/version details, export formats and dimensions, and validation status in the contract-defined result. If a check cannot run, name it and why.

Write `result.json` and all actual deliverables beneath `/app/output`, respecting the exact contract. Before finishing, reopen the written JSON and check that it parses, satisfies every required field and nesting/type rule in the case's complete `output_contract`, and contains the actual `case_id`. Confirm that each artifact reported as produced exists at its declared output path; keep failed attempts distinguishable from delivered files. Temporary files stay in `/app/work`; do not deliver drafts as final or claim nonexistent artifacts. If a rendering/editor/source-inspection capability is missing, provide the supported actual source and evidence, mark unavailable exports/checks as failed or incomplete using the contract's schema, and explain the limitation; never fake binary artifacts, previews, software state, or success.

## Minimal format-only example

This is a template illustration, not a scientific claim or benchmark answer. Replace bracketed placeholders only with evidence from the current case.

**Input:** source `S1`, locator `[actual file and page/section]`, excerpt `[caller-provided text naming X, relation R, and Y]`.

**Call:** apply this Skill to the live case's `editable_relationship_schematic` workorder; use `S1` as evidence only if its contents support each element; build the editable source and actual required exports, then validate them.

**Expected record shape (illustrative, not a substitute for the runtime contract):** `case_id: [actual id]`; `entities: [{id: X, evidence: S1 locator}, {id: Y, evidence: S1 locator}]`; `relations: [{from: X, predicate: R, to: Y, evidence: S1 locator, certainty: [supported status]}]`; `artifacts: [actual editable-source path, actual export/preview paths]`; `checks: [performed checks and results, unavailable checks and reasons]`. Use the exact fields and structure required by the case's `output_contract`, not these illustrative keys.
