---
name: biology-mechanism-pathway
description: "Create source-grounded, scientifically auditable and editable biological mechanism or pathway diagrams from the actual case materials. Normalize entities, preserve interaction semantics, direction, compartments, topology, evidence and uncertainty; map only real supplied data; produce editable diagram sources and genuine exports/previews when available; validate legends and provenance; and write contract-conforming artifacts and result.json to /app/output."
---

# Biological Mechanism Pathway

## Purpose and boundaries

Use this Skill when the task asks for a biological mechanism, pathway, signaling, interaction, transport, regulatory, or related diagram, including edits to an existing diagram. Treat the figure as a set of scientific claims, not as decoration. The source materials and the live case contract—not this Skill, familiar biology, or a topic label—determine what is shown.

Do not invent or complete unsupported mechanisms, entities, data, citations, software availability, rendering results, human approvals, benchmark scores, or case answers. This Skill does not perform statistical analysis, infer experimental conclusions, design experiments, write manuscript prose, or prioritize visual polish over scientific accuracy. State the boundary if the task asks for these.

## Runtime inputs, tools, and paths

At the start of each run, inspect the actual files; never reuse a previous case's facts or assume files based on a case name.

1. Read `/input/case.json` and the supplied `task.md` (normally `/input/task.md`; locate the actual file if the runtime uses a different supplied path). Parse and retain the exact `case_id` and the complete, live `output_contract`, including required keys, types, enums, nesting, nullability, and additional-property rules.
2. List and inspect the actual files under `/input` and the provided resources. Read the supplied `environment/resources.yaml` at its actual runtime path, if present, to discover installed parsers, renderers, fonts, or other tools. Open source papers/data directly with available tools; do not rely on a pre-extracted answer layer when the task supplies original PDFs. Never claim a dependency is installed unless the runtime inventory or a successful invocation verifies it.
3. Read the actual task instructions and all material relevant to the requested figure. Record material that is absent, unreadable, contradictory, or outside the task's evidence scope. Do not execute scripts supplied as source material merely to inspect them.
4. Use `/app/work` for intermediate files and `/app/output` for final deliverables. Create directories only as needed. Keep working incrementally and save a valid, honest partial result early if a complete export may not be possible.

Use tools actually available in the current runtime. Prefer a source format that can be edited without proprietary software, such as a layered SVG with descriptive group IDs and editable text. Use an installed diagram editor or renderer only when its presence is verified. Do not download software or add dependencies unless the task/runtime explicitly allows it. If a requested format cannot be genuinely rendered, report that limitation; do not rename a source file, make a placeholder, or describe an unrendered file as an export or preview.

## Evidence-first workflow

### 1. Establish the task and evidence set

Extract from `task.md` and the case materials: requested figure(s), scope, required entities/relations, species, cell/tissue context, compartments, supplied data, figure constraints, requested formats, and primary-source requirements. For `figure03`, use the actual primary biological source(s) specified or supplied for it. For charts or quantitative encodings, use the actual supplied data and cite its exact location. Do not substitute a review, general knowledge, or plausible values for a required primary source or dataset.

Create a source register with stable source IDs. For each source, preserve its actual title/identifier when available, version/date when stated, file name, and exact locator (page, figure/table, section, paragraph, row, or data column). Distinguish source facts from interpretation. A useful evidence record contains: `source_id`, locator, short claim or faithful paraphrase, supported entities/edge/data IDs, evidence status, and any limitation. Use brief quotations only as needed; do not manufacture page numbers, identifiers, or citation metadata.

If permitted tools can verify a canonical biological name or identifier, record the database and accession/version actually consulted. Otherwise retain the input name and mark normalization as unverified. Never guess an accession or silently expand an ambiguous abbreviation.

### 2. Build a traceable biological graph before drawing

Create an intermediate entity and relation inventory in `/app/work` before laying out the diagram. Keep stable IDs across the graph, source file, legend, and evidence record.

For each entity capture, as applicable:

- stable diagram ID and the exact source label;
- normalized label, entity class (gene, RNA, protein, protein family, complex, small molecule, cell type, tissue, phenotype, compartment, or other explicitly supported class), and whether gene versus protein is resolved;
- organism/species and biological context only when supported;
- canonical ID/database and synonym mapping only when verified, retaining the original synonym;
- isoform, subunit composition, state, modification, or activity only when the material distinguishes it;
- compartment or membrane placement, the supporting source, and a resolution state (`supported`, `ambiguous`, `conflicting`, or `not stated`).

Do not collapse a gene into its protein product, a family into a specific member, or a complex into its subunits unless the evidence supports that equivalence. Preserve unresolved identity as unresolved; when necessary use the literal source label plus an ambiguity note rather than choosing a familiar entity.

For every relation capture source and target IDs, exact source wording, normalized relation type, direction, sign/polarity if supported, compartment context, evidence record(s), and uncertainty. Keep relation types distinct:

- activation/positive regulation;
- inhibition/negative regulation;
- binding/association/complex formation;
- biochemical modification (specify the modification only if stated, e.g. phosphorylation);
- conversion or production, expression, degradation, recruitment, and transport/translocation where explicitly supported;
- other relation using the source's wording if no safe category fits.

The directed edge must follow the claim's actual agent-to-target semantics, not reading order, layout position, or a presumed canonical pathway. A phosphorylation event is not automatically activation; binding is not automatically activation; correlation/co-occurrence is not causation. Distinguish a physical interaction from regulation. Do not reverse an edge to make the picture flow left-to-right. If direction or relation class cannot be determined, leave it unresolved or represent only the supported association and label the uncertainty; do not invent a directional arrow.

Use evidence labels such as `reported`, `inferred-from-explicit-source`, `uncertain`, `conflicting`, or `not-stated` only with a short rationale and evidence pointer. Do not assign numeric confidence scores unless the source provides them or the case explicitly requests a reproducible scoring method. If sources disagree, retain both source claims and mark the conflict; do not silently adjudicate it.

### 3. Encode compartments and topology faithfully

Place entities in a compartment only when the material supports the placement. Use explicit, labeled compartment regions (for example, extracellular space, plasma membrane, cytosol, nucleus) only when relevant and evidence-backed. Represent transmembrane topology with a membrane boundary and show crossing/transport only when supported. Do not place a receptor, ligand, transporter, or protein on a biologically familiar side based on convention alone. If localization is missing or conflicting, put the entity in an explicitly unassigned area or mark it as unresolved rather than fabricating a location.

Preserve all supported branches, convergences, feedback loops, and event order. Make feedback visually unambiguous and avoid layouts where crossing lines make the direction unclear. Geometry communicates structure but never overrides explicit edge direction. If the diagram becomes too dense, split into clearly cross-referenced panels or report a scope/legibility limitation; do not omit a required relation silently.

### 4. Use real data and define encodings

Only add a quantitative chart or encode values on nodes/edges when the original data are present and readable. Preserve units, conditions, groups, time points, sample labels, missing values, and transformations as supplied. Any transformation, filtering, aggregation, or rescaling must be necessary, reproducible, explicitly recorded, and must not change the scientific claim. Do not synthesize, estimate, impute, or copy values from unrelated sources.

Keep semantic categories (e.g. activation versus inhibition) visually distinguishable from quantitative encodings. For every mapping, maintain an explicit table with the data field and source locator, value or category, visual variable (color, line style/width, node size, or shape), exact rule/range, and legend label. A legend must be generated from that same mapping, not typed independently. If values are absent, do not imply a data-driven encoding; use neutral styling and say that no quantitative data were supplied.

### 5. Lay out, author, and export

Choose a simple, readable topology-first layout: compartment boundaries and membrane topology first, then supported upstream/downstream order, branches, and feedback. Keep entity labels distinct, use consistent connector semantics, and ensure arrowheads are visible. Use a restrained, color-vision-conscious palette; never rely on color alone for relation type or evidence. Include a legend for every non-obvious line, shape, color, size, uncertainty mark, and data mapping used. Do not add visual effects that imply strength or certainty absent from the evidence.

Produce an editable source whose displayed objects correspond to the graph inventory. When authoring SVG, use valid SVG, stable IDs, logical named `<g>` layers for compartments/entities/relations/legend, editable text labels, and explicit marker definitions for arrow types. Keep a mapping from each SVG object ID to its graph ID(s) and evidence record(s), in the SVG metadata or a companion provenance file. Avoid flattening the only editable source to a bitmap. Where a verified installed tool supports it and it benefits the user, also provide its editable native source (for example, draw.io XML); do not make native-source availability a prerequisite if a valid editable SVG can be delivered.

Export actual previews/deliverables from the final editable source. After the source is finalized, explicitly attempt genuine rendering to both PNG and PDF, even when a renderer or a requested format may be unavailable; if the runtime cannot perform an attempt, record that it was blocked and why. Use the available renderer and record its actual identity/version and settings if discoverable. Check the produced files, not just the command's intent: verify they exist and are non-empty, open or inspect the rendering where possible, and confirm labels, symbols, arrowheads, fonts, clipping, page size, and readability. A copied SVG renamed `.png`/`.pdf`, a screenshot of an editor, or an empty placeholder is not a valid export. If either rendering attempt fails or is blocked, retain the editable source and useful evidence artifacts, record the actual error or blocker and the missing format, and report the result truthfully as partial/blocked/failed using the contract's allowed vocabulary; never imply that an unrendered file is a successful export.

### 6. Validate before finalizing

Run an evidence-to-graph check and a graph-to-image check:

- every displayed biological entity and relation has a stable ID and a traceable source or an explicit uncertainty/interpretation label;
- every relation endpoint exists; direction, interaction type, sign, event order, and compartment are consistent with its evidence;
- no unsupported node, arrow, causal claim, localization, species, number, or data transform has entered the diagram;
- all required branches/feedback and task-specified content are covered, or omissions are disclosed;
- each legend item corresponds to an encoding actually used, and each encoding that needs explanation appears in the legend;
- quantitative marks map back to the exact supplied data; absent values are not replaced with invented values;
- editable source IDs map to the graph/provenance records, and exported files are genuine outputs of the source;
- rendered output has no missing glyphs, clipped/overlapping labels, invisible arrows, unreadable legend, or misleading flow.

Maintain a concise change record: initial source version/inputs, meaningful graph/layout revisions, actual manual confirmation or edits if any (otherwise state none reported), export attempts, and validation outcome. Never imply a human reviewed or approved the diagram unless that happened.

## Deliverables and result contract

Write final real artifacts under `/app/output`; keep temporary graph tables and rendering intermediates under `/app/work`. Use clear, case-specific file names without overwriting unrelated files. Suitable artifacts, when supported by the task and contract, include:

- editable diagram source (`.svg`, and optionally a tool-native source);
- actual rendered `.png` and `.pdf` previews/exports;
- entity/relation graph and evidence/source register;
- legend/data-mapping table and provenance/change record.

Read the live `output_contract` from `/input/case.json` on every run. Construct `/app/output/result.json` to satisfy that exact contract; do not use a remembered or copied contract, change its field names, omit required fields, or add forbidden fields. Preserve the original `case_id` exactly. If the contract itself requires an `output_contract` field, populate it as specified; otherwise do not invent that field. Put all required artifacts, status, evidence, and uncertainty into the contract's designated fields. If the contract has no field for detailed provenance, write the detail to companion output artifacts and reference them only where the schema allows. Ensure artifact paths in JSON point to actual files under `/app/output`.

Distinguish missing input/material, unreadable material, scientific ambiguity/conflict, partial completion, and tool/export failure. Use the contract's allowed status vocabulary; never claim success for a partial or failed export. Where a requested answer cannot be established, say so and preserve the uncertainty rather than guessing. Validate `result.json` as JSON and check its required fields/types against the live contract before finishing. Do not report scores or platform evaluation results unless the platform actually supplied them.

## Identifier and Harbor runtime

- **Skill identifier:** `biology-mechanism-pathway`, as declared by this file's frontmatter `name`.
- **Workorder name:** `biological_mechanism_pathway` is only the workorder/invocation name used to run this Skill; it is not a second Skill identifier.
- **Harbor mount:** In Harbor, this Skill is mounted at `/skills/weekly-skill`. Resolve the actual runtime inputs, resources, and available tools from that mounted environment rather than assuming a local project layout.

## Calling and minimal illustrative use

No separate package or personal file is required by this Skill. Invoke the workorder name `biological_mechanism_pathway` against the supplied case, while treating `biology-mechanism-pathway` as the Skill identifier. First discover actual resources and tool availability, then follow the workflow above. Do not assume a particular command-line program or network/database access.

### Non-formal illustrative example (not a formal test case, fixed case answer, or output contract)

- **Abstract input:** A supplied source reports that abstract Entity A is associated with abstract Entity B, but does not establish direction, localization, or a quantitative value. The task requests an editable diagram and PNG/PDF previews.
- **Call:** Run `biological_mechanism_pathway` on the live case; read its actual `/input/case.json`, task instructions, and relevant source material, then build the traceable editable source and make the required genuine render attempts.
- **Illustrative output (shape only):** Record an association between A and B with evidence status `reported` and the source locator retained; set uncertainty to “direction and compartment not stated,” use neutral styling rather than an invented activation arrow or data encoding, and list only files that were actually produced. If PNG or PDF rendering is unavailable or fails, preserve the editable source, record the concrete blocker/error and missing format, and report a truthful partial/blocked result instead of claiming a successful export.
