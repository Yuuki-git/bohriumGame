---
name: relation-diagram-corrector
description: "Use for editing an existing scientific relationship diagram when the runtime case explicitly supplies the node and edge inventory, correct endpoints and arrow semantics, permitted edits, and target layout. Guides evidence-led arrow correction, layout reflow, and artifact verification. Not for inferring or proposing scientific mechanisms, inventing missing relations, or redesigning figures without an explicit case contract."
---

# Relation Diagram Corrector

Use this Skill only for the current runtime case. The case input is the authority for scientific content; this Skill supplies a preservation-first editing and verification workflow, not a source of case facts. Never include a fabricated test case, prepared answer, or pre-generated result in the submission package.

## Harbor runtime contract

1. Read the mounted `case.json`, `task.md`, every file under `/input`, and the runtime `environment/resources.yaml` before editing. Follow the paths exposed by the runtime; do not assume a tool, model, library, or output format that is not declared there. The case supplies the source diagram, node/relationship inventory, intended edge endpoints, arrow direction and semantics, target layout, and edit authorization.
2. Read `output_contract` literally. Record required output names/paths, JSON keys and types, allowed status values, image formats, and any required explanation fields before producing outputs. Preserve required literal values exactly. Do not invent a schema, status, default, filename, or missing value. Include the explicit `case_id` in `/app/output/result.json`. Add no unrequested JSON keys unless the contract permits them.
3. Keep a working audit ledger in `/app/work` (or another runtime work area explicitly provided). Do not put test-case data, answers, generated images, logs, or `result.json` in this Skill package. Write the actual final artwork, concise change note, and contract-conforming `result.json` to `/app/output`.
4. Treat absent, unreadable, contradictory, or incomplete inputs as a real blocker. Do not use visual guesswork to resolve a conflict in the supplied scientific specification. Use an explicit `partial`/`blocked`/error representation only when that exact status and field are allowed by the contract. If the contract itself is missing or unusable, do not fabricate a substitute schema; provide only what can be represented honestly and state that contract compliance could not be established.

## Workflow

1. **Inventory before editing.** Parse the supplied list into a ledger with one row per node and edge. For each node record its exact ID and label. For each edge record its exact edge ID, source node ID, target node ID, direction, and supplied semantic meaning. Keep labels, symbols, capitalization, units, subscripts, and punctuation verbatim. Count nodes, labels, and edges. Record the specified canvas orientation/aspect ratio, target layout, and allowed changes. Compare the source image with this ledger and mark each explicitly identified defect; do not diagnose new scientific errors.
2. **Resolve only explicit corrections.** Use the supplied correct endpoints and arrow directions as ground truth, not the line's current visual direction or proximity. Build a correction map keyed by edge ID. If an ID is missing, an endpoint is not present in the node list, two authoritative inputs disagree, or the source image cannot be mapped confidently to the inventory, stop editing the affected relation and report the exact ambiguity. Never infer a mechanism or relation.
3. **Plan the layout without loss.** Meet the requested orientation and canvas constraints. Move nodes and labels, route edges with clear bends/lanes, or use explicitly permitted visual grouping to relieve crowding. Preserve every node, label, edge, meaning, and requested visual convention. Do not remove, merge, rename, hide, crop, or shrink content illegibly to make room. Keep arrowheads at the specified target endpoints, away from labels and node interiors. Minimize crossings; where a crossing cannot be avoided, route it so the intended connectivity remains unambiguous. Change styling only when authorized or necessary for legibility without changing meaning.
4. **Edit with declared resources only.** Select an image-editing or figure-generation tool only if `resources.yaml` exposes it and its input/output mode fits the case. Pass the original diagram as reference when supported, plus the exact correction map, preservation constraints, target layout, and allowed-edit boundary. Ask for geometry/layout changes only; explicitly prohibit extra or missing nodes, labels, relations, and scientific claims. If the available tool cannot preserve exact text or relationship topology, do not treat an unverified redraw as a successful edit. Save intermediate files outside the submission package.
5. **Render and inspect the actual output.** Use a declared renderer/viewer or the available visual inspection capability to open the generated final file—not merely the prompt, tool response, or an intermediate. Confirm that it is a real, readable image in the requested layout. Check that no node, label, arrowhead, or edge is clipped, obscured, or illegible; check that routes do not imply a different endpoint or direction. If no suitable render/view capability is available, mark visual verification incomplete and do not claim the image is clean or ready to use.
6. **Reconcile against the ledger.** Verify every listed node and exact label appears once; every listed edge ID is represented once by a visible relation between its specified endpoints, with its specified direction/arrowhead and meaning; and no unlisted item was added. Confirm the original counts are preserved, requested layout is met, and only authorized content/geometry changed. Re-open the final saved artifact after any correction and repeat these checks. Record each check as `pass`, `fail`, or `not verified` with concise evidence in the change note or in contract-approved fields. `parse_status` and `case_status` are useful internal distinctions, but emit them as JSON fields only if the output contract requires or permits them.
7. **Deliver honestly.** Save the actual final diagram in a format and path allowed by the contract, a concise modification note identifying the corrected edge IDs and layout changes, and `/app/output/result.json` containing the explicit `case_id` and all mandatory contract fields with their exact types and allowed values. Do not state that an image was generated, rendered, inspected, unobstructed, or complete unless that action actually occurred. If a requested artifact could not be generated, do not create a blank or placeholder image to simulate completion.

### Synthetic notation example (illustrative only)

This is a notation example, not case data or an answer: if an input ledger explicitly says `e1: node-A → node-B`, an edit may reroute `e1` around a label or move either node, but must retain the same edge ID, endpoints, arrow direction, and meaning. Never copy these placeholder IDs into a runtime result.

## Validation

Before declaring completion, check all of the following against the runtime inputs and the saved final output:

- **Input parse:** all required files were read; the runtime resources manifest and output contract were inspected; every supplied node and edge has a ledger row.
- **Topology:** exact node/label/edge counts are unchanged; each edge's ID, source, target, direction, and supplied meaning match the case; no edge is missing, duplicated, reversed, or connected to a neighboring node by mistake.
- **Content:** exact labels and symbols are preserved; no unlisted scientific content was introduced; all case-authorized edits were respected.
- **Layout:** requested orientation and format constraints are met; the whole diagram fits; labels and arrowheads are legible; no content is clipped or obscured; crossings do not create ambiguous connectivity.
- **Artifact and contract:** the actual final image and change note exist in `/app/output`; the image was opened/rendered and inspected if claiming visual quality; `result.json` parses as JSON, contains the explicit `case_id`, and satisfies every required field/type/value in the actual `output_contract`.

A failed or unverified check prevents a `completed` claim. Report remaining uncertainty instead of substituting assumptions. Keep validation statuses in the output only as allowed by the case contract.

## Failure modes and degradation

| Symptom | Likely cause | Required action |
|---|---|---|
| Node/edge inventory or correct endpoint is absent or contradictory | Incomplete or conflicting case data | Do not resolve by guessing. Preserve unaffected content, identify the missing/conflicting IDs, and return the contract-approved partial/blocked state. |
| Source image is too small, cropped, or visually ambiguous | Input quality prevents reliable mapping | Use explicit labels and IDs from the supplied inventory; if correspondence remains uncertain, do not redraw the affected relation and report the limitation. |
| `resources.yaml` has no suitable image-editing or rendering tool | Runtime capability is unavailable | Do not claim an edit or visual inspection. Return an honest partial/blocked result using only contract-defined fields. |
| Generated image changes text, omits content, or misroutes an arrow | Image tool did not preserve topology/text | Compare against the ledger, retry a focused correction if time/resources permit, then render and inspect again. If any mismatch remains, report it; never hide it by deleting content. |
| Result file is absent, unreadable, or violates `output_contract` | Save/serialization or contract mismatch | Re-read the contract, repair only according to its literal schema, parse the saved JSON, and re-check every required field. |
| Fewer than 180 seconds remain | Time budget is nearly exhausted | Prioritize exact topology and preservation, the required target orientation, one real render/inspection, and a truthful contract-valid result. Defer cosmetic polishing; if verification cannot finish, report partial rather than completed. |

Never use an unavailable tool, fabricate a result, claim an unperformed check, or trade away a node, label, or relation to make the page fit.
