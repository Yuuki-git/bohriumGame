---
name: biology-mechanism-pathway
description: "Create or revise source-grounded, editable biological mechanism and pathway diagrams. Use for entity normalization, interaction semantics, compartment-aware topology, traceable evidence and data encodings, and verified SVG/PNG/PDF delivery under the live case contract; not for statistical analysis, experiment design or manuscript writing."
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

Prioritize the requested figures and edits: after reading the relevant supplied evidence, build a compact graph/provenance record and a first editable source, then improve and render it. Records may share one file; they are not a substitute for the figure. Optional accession lookup, exhaustive literature review, extra native formats, or separate reports must not consume the work needed for source editing, requested exports, and `result.json`. Keep missing attributes local: an unverified accession, assay detail, or compartment does not by itself invalidate an otherwise supported entity or relation. An early partial result is a checkpoint, not completion: finish all independently supportable requested figures, edits, and required exports before finalizing, and disclose each specific gap or unmet requirement.

Use tools actually available in the current runtime. Prefer a source format that can be edited without proprietary software, such as a layered SVG with descriptive group IDs and editable text. Use an installed diagram editor or renderer only when its presence is verified. Do not download software or add dependencies unless the task/runtime explicitly allows it. If a requested format cannot be genuinely rendered, report that limitation; do not rename a source file, make a placeholder, or describe an unrendered file as an export or preview.

## Evidence-first workflow

### 1. Establish the task and evidence set

Extract from `task.md` and the case materials: requested figure(s), scope, required entities/relations, species, cell/tissue context, compartments, supplied data, figure constraints, requested formats, and primary-source requirements. For `figure03`, use the actual primary biological source(s) specified or supplied for it. For charts or quantitative encodings, use the actual supplied data and cite its exact location. Do not substitute a review, general knowledge, or plausible values for a required primary source or dataset.

Create a source register with stable source IDs. For each source, preserve its actual title/identifier when available, version/date when stated, file name, and exact locator (page, figure/table, section, paragraph, row, or data column). Distinguish source facts from interpretation. A useful evidence record contains: `source_id`, locator, short claim or faithful paraphrase, supported entities/edge/data IDs, evidence status, and any limitation. Use brief quotations only as needed; do not manufacture page numbers, identifiers, or citation metadata.

If permitted tools can verify a canonical biological name or identifier, record the database and accession/version actually consulted. Otherwise retain the input name and mark normalization as unverified. Never guess an accession or silently expand an ambiguous abbreviation.

### 2. Build a traceable biological graph before drawing

Create an intermediate entity and relation inventory in `/app/work` before laying out the diagram. Keep stable IDs across the graph, source file, legend, and evidence record. Use a compact coverage ledger or equivalent notes—there is no prescribed schema—to track requested and source-supported entities, relations/events, compartment placements, branches, feedback loops, legend/data mappings, edits, and required exports. Link each item to its source locator and graph/SVG object when applicable, and retain unresolved, conflicting, inapplicable, or blocked items with a reason rather than silently dropping them to simplify layout or save time.

For each entity capture, as applicable:

- stable diagram ID and the exact source label;
- normalized label, entity class (gene, RNA, protein, protein family, complex, small molecule, cell type, tissue, phenotype, compartment, or other explicitly supported class), and whether gene versus protein is resolved;
- organism/species and biological context only when supported;
- canonical ID/database and synonym mapping only when verified, retaining the original synonym;
- isoform, subunit composition, state, modification, or activity only when the material distinguishes it;
- compartment or membrane placement, the supporting source, and a resolution state (`supported`, `ambiguous`, `conflicting`, or `not stated`).

Do not collapse a gene into its protein product, a family into a specific member, or a complex into its subunits unless the evidence supports that equivalence. Preserve unresolved identity as unresolved; when necessary use the literal source label plus an ambiguity note rather than choosing a familiar entity.

Resolve synonyms within entity class, species and context, not by case-folded label alone. Naming databases establish identity, not a mechanism, localization or evidence strength. Separate biological identity from diagram instances: states or compartment-specific copies may share a verified identity but need distinct instance IDs; an edge must target the supported instance. Never merge conflicting species, isoforms or states. Preserve source spelling and record any display-name change; use gene/protein typography only when identity and organism-specific convention are resolved.

For every relation capture source and target IDs, exact source wording, normalized relation type, direction, sign/polarity if supported, compartment context, evidence record(s), and uncertainty. Keep relation types distinct:

- activation/positive regulation;
- inhibition/negative regulation;
- binding/association/complex formation;
- biochemical modification (specify the modification only if stated, e.g. phosphorylation);
- conversion or production, expression, degradation, recruitment, and transport/translocation where explicitly supported;
- other relation using the source's wording if no safe category fits.

The directed edge must follow the claim's actual agent-to-target semantics, not reading order, layout position, or a presumed canonical pathway. A phosphorylation event is not automatically activation; binding is not automatically activation; correlation/co-occurrence is not causation. Distinguish a physical interaction from regulation. Do not reverse an edge to make the picture flow left-to-right. If direction or relation class cannot be determined, leave it unresolved or represent only the supported association and label the uncertainty; do not invent a directional arrow.

Keep relation-specific roles when a binary edge would misstate the claim. A catalyst controls a reaction rather than becoming its product; a modification connects substrate states with an explicit modifier role when known; binding or complex assembly is not an ordered cascade. A transporter mediates cargo movement but is not the cargo. Use an event node or labeled connector when needed. Do not flatten joint requirements into independent sufficient causes, or a multi-step/indirect effect into direct molecular contact. Preserve negation and context: inhibiting an inhibitor does not prove a new direct activating edge, and “not detected” or “no effect under condition X” does not mean inhibition. Two-way arrows require supported reversibility or both directions; an undirected association does not.

Keep evidence status separate from biological sign, directness, and uncertainty about identity, direction, localization or magnitude. Labels such as `reported`, `inferred-from-explicit-source`, `uncertain`, `conflicting`, or `not-stated` need a rationale and source pointer; `reported` means stated in the source, not independently validated or causal. Record assay and condition when available without inventing an evidence hierarchy. Use `inferred-from-explicit-source` only for a task-permitted, explained inference; a guessed arrow does not become acceptable by making it dashed. Mark unknown attributes as unknown without inventing evidence for them. Do not assign numeric confidence scores unless the source provides them or the case explicitly requests a reproducible scoring method. If sources disagree within the same context, retain both claims and mark the conflict; show condition-specific claims separately rather than falsely treating different contexts as a contradiction.

### 3. Encode compartments and topology faithfully

Place entities in a compartment only when the material supports the placement. Use explicit, labeled compartment regions (for example, extracellular space, plasma membrane, cytosol, nucleus) only when relevant and evidence-backed. Distinguish the membrane as a boundary from the membrane as a molecular entity. Represent transmembrane topology with sidedness and show crossing/transport only when supported; distinguish movement across a boundary from signaling to an entity on the other side. Do not place a receptor, ligand, transporter, or protein on a biologically familiar side based on convention alone. If localization is missing or conflicting, put the entity in an explicitly unassigned area or mark it as unresolved rather than fabricating a location. Never use compartment placement to imply a molecular contact, co-localization evidence, transport event, or causal order that the source does not establish.

Preserve all supported branches, convergences, feedback loops, and event order. Make feedback visually unambiguous and avoid layouts where crossing lines make the direction unclear. Geometry communicates structure but never overrides explicit edge direction. Use explicit junctions or edge routing so a crossing is not mistaken for an interaction. If the diagram becomes too dense, split into clearly cross-referenced panels or report a scope/legibility limitation; do not omit a required relation silently.

### 4. Use real data and define encodings

Only add a quantitative chart or encode values on nodes/edges when the original data are present and readable. Preserve units, conditions, groups, time points, sample labels, missing values, and transformations as supplied. Any transformation, filtering, aggregation, or rescaling must be necessary, reproducible, explicitly recorded, and must not change the scientific claim. Do not synthesize, estimate, impute, or copy values from unrelated sources.

Keep semantic categories (e.g. activation versus inhibition) visually distinguishable from quantitative encodings. Before encoding, resolve each measurement to the correct entity or relation instance, condition, group, time point and unit; record unmatched or ambiguous joins and do not distribute a measurement to every entity sharing a synonym. For every mapping, maintain an explicit table with the data field and source locator, mapped graph ID(s), value or category, visual variable (color, line style/width, node size, or shape), exact rule/range including missing/out-of-range handling, and legend label. A legend must be generated from that same mapping, not typed independently. Check mapping-to-mark and mark-to-mapping in both directions so no plotted mark lacks a data record and no legend item describes an unused encoding. If values are absent, do not imply a data-driven encoding; use neutral styling and say that no quantitative data were supplied.

### 5. Lay out, author, and export

Choose a simple, readable topology-first layout: compartment boundaries and membrane topology first, then supported upstream/downstream order, branches, and feedback. Treat biological structure and geometry as separate decisions: the graph/evidence record determines entity membership, compartment, relation semantics, direction, sign, branch/feedback membership, and event order; layout may choose coordinates, spacing, routing, and label placement only. Geometry must never create, reverse, merge, split, or reclassify a biological relation. Prefer deterministic placement/routing from the same graph when practical, and after any manual geometry change rerun the graph-to-image checks against the unchanged biological IDs. Keep entity labels distinct, use consistent connector semantics, and ensure arrowheads are visible. Use a restrained, color-vision-conscious palette; never rely on color alone for relation type or evidence. Include a legend for every non-obvious line, shape, color, size, uncertainty mark, and data mapping used. Do not add visual effects that imply strength or certainty absent from the evidence.

For an edit request, inspect the supplied editable source as well as the paper/data, retain the original, and apply the requested changes to a working copy. Preserve unaffected objects, IDs, layers, labels, and layout rather than replacing the entire figure with a newly drawn summary. Record each meaningful addition, removal, or correction with its source and reason; check that required unchanged content survived. If only a raster source is supplied or a format cannot be edited, identify any reconstruction or source-format limitation explicitly rather than calling it a source-preserving edit.

Produce an editable source whose displayed objects correspond to the graph inventory. When authoring SVG, use valid SVG, stable IDs, logical named `<g>` layers for compartments/entities/relations/legend, editable text labels, and explicit marker definitions for arrow types. Keep a mapping from each SVG object ID to its graph ID(s) and evidence record(s), in the SVG metadata or a companion provenance file. Avoid flattening the only editable source to a bitmap. When practical with tools already in use, verify editability by changing a label or relation as an independent object and re-exporting from that edited source; reuse a requested edit, or use a disposable copy without changing the final scientific content. Retain concise evidence in the existing change record: which object changed, the edited source/export used, and the observed outcome. Do not add tools or a separate workflow solely for this check. If unavailable, mark it unverified; missing optional evidence or metadata is not a completion blocker unless the live task or contract explicitly requires it. Where a verified installed tool supports it and it benefits the user, also provide its editable native source (for example, draw.io XML); do not make native-source availability a prerequisite if a valid editable SVG can be delivered.

Export actual previews/deliverables from the final editable source. After the source is finalized, explicitly attempt genuine rendering to both PNG and PDF, even when a renderer or a requested format may be unavailable; if the runtime cannot perform an attempt, record that it was blocked and why. Use the available renderer and record its actual identity/version and settings if discoverable. Check the produced files, not just the command's intent: verify they exist and can be decoded, check PNG pixel dimensions and PDF page count/bounds, and inspect both renderings for nonblank content and agreement with the final source in labels, symbols, arrowheads, fonts, clipping, and readability. Check actual dimensions and any stated resolution against the requested size constraints; valid signatures and nonzero byte counts alone do not prove usable exports. Mark any check that could not be performed as unverified, not passed. A copied SVG renamed `.png`/`.pdf`, a screenshot of an editor, or an empty placeholder is not a valid export. If the source changes after rendering, rerender both formats from that final version before claiming validation. If a rendering attempt fails or is blocked, retain the editable source and useful evidence artifacts and record the actual error or blocker and the missing format. Determine overall completion from the task and live contract: a missing required format means incomplete delivery, but failure of an optional extra format alone does not. Use the contract's allowed status vocabulary; never imply that an unrendered file is a successful export.

### 6. Validate before finalizing

Run an evidence-to-graph check and a graph-to-image check:

- every displayed biological entity and relation has a stable ID and a traceable source; any ambiguity or task-permitted interpretation is explicitly labeled, not used as a substitute for evidence;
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

Read the live `output_contract` from `/input/case.json` on every run. Construct `/app/output/result.json` to satisfy that exact contract; do not use a remembered contract, change its field names, omit required fields, or add fields forbidden by the contract. Preserve the original `case_id` and the complete `output_contract` value verbatim in `result.json` under those exact field names as Harbor case metadata, alongside the contract-conforming result fields; do not rewrite or reconstruct either value. Put generated result values in the locations specified by the live contract. If the live contract explicitly conflicts with Harbor's required metadata fields, do not silently mutate the schema or drop the metadata: report the conflict in a contract-allowed status/detail field and return the most truthful result possible without claiming full conformance. Put all required artifacts, status, evidence, and uncertainty into the contract's designated fields. If the contract has no field for detailed provenance, write the detail to companion output artifacts and reference them only where the schema allows. Ensure artifact paths in JSON point to actual files under `/app/output`.

Distinguish missing input/material, unreadable material, scientific ambiguity/conflict, partial completion, and tool/export failure. Use the contract's allowed status vocabulary and assess completion against the task requirements, not the presence of uncertainty alone. A source-supported diagram with explicitly unresolved attributes can be complete when that fulfills the task; an unmet required claim or artifact means incomplete delivery. Never claim that a partial or failed export succeeded. Where a requested answer cannot be established, say so and preserve the uncertainty rather than guessing. Validate JSON syntax, the live contract's required fields/types/enums/nesting and permitted extras, equality of `case_id` and `output_contract` to the parsed input values, and existence of every claimed artifact before finishing. Do not report scores or platform evaluation results unless the platform actually supplied them.

## Identifier and Harbor runtime

- **Skill identifier:** `biology-mechanism-pathway`, as declared by this file's frontmatter `name`.
- **Workorder name:** `biological_mechanism_pathway` is only the workorder/invocation name used to run this Skill; it is not a second Skill identifier.
- **Harbor mount and runtime versioning:** In Harbor, this self-contained Skill is mounted at `/skills/weekly-skill`; no separate application install or pinned renderer/tool version is assumed. Resolve actual inputs, resources, and tool/version availability from that mounted environment rather than assuming a local project layout or claiming an unverified version.
- **Challenge execution budget:** The evaluator allows up to 64 model requests and 900 seconds; each response is capped at 16,384 tokens, including reasoning. The fixed three cases and three repetitions per condition are evaluator orchestration, not a request for an individual case run to launch its own 3×3 matrix. Work within the runtime's available allowance; if it prevents completion, preserve verified work and report unmet required artifacts as incomplete under the live contract.
- **Package envelope:** Keep the Skill package within 50 UTF-8 text resources, 500 KB per resource, and 2 MB total; do not include symlinks. Preserve the repository's existing root `GITHUB_URL.txt` unchanged when packaging. These are packaging constraints, not permission to publish or submit.

## Calling and minimal illustrative use

No separate package or personal file is required by this Skill. Invoke the workorder name `biological_mechanism_pathway` against the supplied case, while treating `biology-mechanism-pathway` as the Skill identifier. First discover actual resources and tool availability, then follow the workflow above. Do not assume a particular command-line program or network/database access.

### Non-formal illustrative example (not a formal test case, fixed case answer, or output contract)

- **Abstract input:** Supplied note `EX-S1`, sentence 1, says “Entity A is associated with Entity B.” It does not establish direction, localization, or a quantitative value. The task requests an editable diagram and PNG/PDF previews.
- **Call:** Run `biological_mechanism_pathway` on the live case; read its actual `/input/case.json`, task instructions, and relevant source material, then build the traceable editable source and make the required genuine render attempts.
- **Illustrative output (shape only):** Record an association between A and B with evidence status `reported` and the source locator retained; set uncertainty to “direction and compartment not stated,” use neutral styling rather than an invented activation arrow or data encoding, and list only files that were actually produced. If PNG or PDF rendering is unavailable or fails, preserve the editable source, record the concrete blocker/error and missing format, and report a truthful partial/blocked result instead of claiming a successful export.

This JSON is only the example's graph fragment, not `result.json`, a live output contract, or proof of rendering:

```json
{
  "example_only": true,
  "sources": [{"id": "EX-S1", "locator": "sentence 1"}],
  "entities": [
    {"id": "A", "source_label": "Entity A", "compartment": null},
    {"id": "B", "source_label": "Entity B", "compartment": null}
  ],
  "relations": [{
    "id": "R1", "source": "A", "target": "B", "type": "association",
    "directed": false, "evidence_status": "reported",
    "source_id": "EX-S1", "locator": "sentence 1"
  }],
  "uncertainty": ["Direction, compartments, and quantitative values not stated."],
  "quantitative_mapping": []
}
```
