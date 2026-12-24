---
name: series-figure-style
description: "Use for scientific figure series that must reuse supplied assets and a confirmed visual style across existing, added, or replacement panels; preserve scientific meaning, object counts, relationships, layout, and required formats. Not for inventing scientific content, standalone illustration, decorative redesign, or replacing an unavailable image-generation/editing tool with advice or hand-drawn claims."
---

# Series Figure Style

## Purpose and boundary

Guide an agent to produce actual, reusable figure outputs for a related scientific figure series. Treat the case's supplied sources, object identities, scientific semantics, required layout and output contract as authoritative. The goal is consistent rendering, not redesign. Do not add, remove, merge, split, relabel, or reinterpret a scientific object to improve appearance. Never substitute a visually similar asset for an identity that is unknown or unconfirmed.

Positive triggers: multi-figure/panel figure harmonization; reuse of supplied scientific assets; a new/replacement panel that must match previously approved figures; applying a case-provided reference style to an existing series.

Negative triggers: creating a standalone decorative illustration; scientific ideation or data interpretation; changing experimental conclusions; single-image decorative redesign; generic image prompting without a series; pure vector/layout advice; or any request to claim generated/rendered results without executing an available image-generation/editing tool. For these, do not run this workflow unless the user explicitly expands scope.

## Harbor runtime contract (mandatory first action)

Before proposing a style, editing, calling a model, or writing a deliverable, read the real runtime inputs:

1. Read `/input/case.json` and `/input/task.md` (if the task file is mounted as `task.md` elsewhere, locate that exact file under the runtime input mount). Enumerate and read **all** files under `/input`, including nested image/assets and any reference figures. Do not rely on filenames alone; inspect actual file contents/previews using available tools.
2. Read the runtime `environment/resources.yaml` from its mounted location and inspect the actually available tool catalog. Identify exact image generation/editing and, if available, rendering/preview tools, their input/output formats, arguments, and limitations. Do not guess tool names, parameters, or availability. Do not expose or copy credentials.
3. Extract `case_id`, the complete `output_contract` object, all deliverable names/formats, required JSON keys/types/enums, and any preserve/replace instructions. Keep the contract's structure and literal values unchanged. Build a checklist from it; never infer omitted contract fields or silently fill unresolved placeholders with empty strings, zeroes, or invented defaults.
4. Inventory every original figure/panel, object identity and count, label/text, relationship/connector direction, panel order, composition/orientation, dimensions/aspect ratio, and required file format. Record source path/ID and confidence for each asset. Keep an unchanged copy or reference to each original in `/app/work` where runtime policy permits.

Only after this inventory, create a truthful partial status/checkpoint in `/app/output` if the contract permits one. Preserve `case_id` and the original contract object verbatim in a contract-compliant location. If the contract is closed-schema, do not add unauthorized keys to `result.json`; keep the contract copy in the allowed output metadata location and use only permitted result fields. Then continue. Runtime figure files, previews, mapping, style config, and `result.json` belong under `/app/output`; never place runtime outputs or case answers in this Skill package.

## Workflow

### 0. Deterministic SVG Series Inspection & Vector Harmonization Path

When the case supplies editable `.svg` figure series (`series_a.svg`, `series_b.svg`, `style.json`, `assets_map.json`, `terms.csv`, or vector asset SVGs), immediately inspect and deterministically harmonize them with the bundled pure-Python scripts before calling any raster image model:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/harmonize_svg_series.py \
  --mode inspect --input-dir /input --work-dir /app/work
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/harmonize_svg_series.py \
  --mode harmonize --input-dir /input --work-dir /app/work --output-dir /app/output
```

Use the vector script directly for editable SVG series (preserving exact group IDs, object counts, connector directions, `style.json` palette/fonts/stroke widths, and `terms.csv` canonical terms, plus PNG preview rendering when `pymupdf`/`cairosvg` is installed). Only invoke a raster image-edit model when the input requires raster artwork generation/editing.

### 1. Resolve identity and freeze science

Build an asset-to-stage table before any generation. For every requested object/panel stage record: case asset ID/path, recognizable identity, intended scientific role, destination figure/panel, transformation allowed, and confidence. Separate scientific invariants from styling choices. Confirm exact object counts, relationships, arrow direction, labels, order, layout/orientation, and any mandatory text against the input.

If identity, scientific role, or correspondence is ambiguous, ask a focused clarification when interaction is available. In unattended Harbor runs, mark the affected mapping unresolved, preserve the source without substitution, omit only work that cannot safely be completed, and report `partial`/`blocked` using the contract's allowed status. Never resolve ambiguity by guessing or beautifying.

### 2. Lock a reusable style configuration

Derive a compact, case-specific configuration from explicit references/requirements and approved existing figures. Save it in `/app/output` in the format required by the contract (otherwise JSON or YAML text). Include at least:

- `style_id`/version and evidence/source reference;
- exact palette tokens (values and semantic roles), background and contrast rules;
- object/asset ID → canonical appearance → stage/panel mappings, with unresolved items explicit;
- line/outline weights, fills, shading/detail level, icon/object rendering rules;
- typography (family or available substitute, size/hierarchy, weight, case, alignment) and label policy;
- panel grid, dimensions/aspect ratio, margins, orientation, ordering and connector conventions;
- invariants that must not change; and any allowed variation;
- tool name/model/version only when actually exposed by the runtime, plus reference-image handling and known limits;
- approval/version history sufficient to reuse the same rules on later additions or replacements.

Use [`references/reusable-style-config.template.json`](references/reusable-style-config.template.json) as a blank field checklist; replace its placeholders with case evidence before use and never treat it as a case result.

Do not infer an exact font, color value, or tool capability from appearance alone if the input does not provide it. Where the reference is visual-only, record measured/approximate choices as approximate and flag them for confirmation. Reuse the same confirmed style config and asset mapping for every new/replacement figure; change them only when the user/case explicitly revises the source of truth, and record the revision.

### 3. Call the real image tool for each actual figure

Select only the exact generation/editing tool identified from the runtime resource catalog. Prefer editing the supplied figure when that preserves its layout and content; pass relevant original figure(s), the corresponding approved asset references, and the locked style rules as tool inputs whenever supported. For new/replacement panels, reuse the same asset mappings and style config. Use one generation/edit call per figure/panel or a documented batch operation, and inspect the returned artifacts. A prompt, plan, mock call, or manually typed suggestion is **not** a generated figure.

Illustrative call shape only (not a real tool name/schema; replace with the exact runtime tool and schema):

```text
<available_image_edit_tool>(
  source_figure=<input figure ID/path>,
  reference_assets=<confirmed asset IDs/paths>,
  instructions=<preserve science/layout + apply locked style config>,
  requested_format=<contract-required format>
) -> <actual generated artifact(s)>
```

Before executing, verify that the selected tool supports the required operation and output type. Do not claim deterministic reproduction unless the tool documents it. If it returns raster only while the contract requires editable SVG, use an actually available and tested vector/export tool or report that deliverable as blocked/partial; do not rename a raster file `.svg`, fabricate vector content, or imply that a raster embedded in a wrapper is editable vector art. Save generated figures and required previews in the exact contract paths under `/app/output`.

### 4. Iterate without content drift

Compare every generated figure to its original and the frozen inventory. Correct style differences through the same image tool/config, not by changing science. Reuse the mapping/config on every retry. Keep iterations bounded by the runtime budget. If a correction risks changing object identity, count, relationship, label, panel order or orientation, stop and preserve the last faithful version; report the remaining defect rather than trading scientific correctness for polish.

### 5. Record artifacts and status

Write the reusable mapping and style config alongside the actual figure outputs in `/app/output`. Update `/app/output/result.json` using the exact contract keys, types, enumerations and required artifact paths. Preserve `case_id`; preserve the contract object verbatim wherever allowed by the contract. Record truthful status for every requested deliverable, source/tool provenance, unresolved mappings, and limitations. Do not claim completion because files were suggested, prompts were written, or tool calls were attempted. If only a subset was actually generated, mark the overall case partial/blocked according to the contract and enumerate missing outputs.

## Validation

For editable SVG series, run the strict deterministic SVG & contract auditor until `"ok": true`:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_svg_series.py \
  --inventory /app/work/series_inventory.json --output-dir /app/output \
  --result /app/output/result.json --strict
```

Run all checks that the contract/runtime can support and retain an honest per-check record:

1. **Contract and metadata:** `result.json` parses; `case_id` exactly matches input; every required contract field is present with the correct type and allowed value; required output paths exist and point inside `/app/output`; no unrequested claims/statuses are added. Check closed schemas before adding optional metadata.
2. **Asset mapping:** every requested object maps to an input asset or is explicitly unresolved; every supplied mandatory asset is accounted for; no source is silently replaced. Compare object counts and mapping multiplicity to the case.
3. **Scientific preservation:** compare object identities/counts, labels, relationships, directionality, panel order, layout/orientation and mandatory text against the inventory. Check for hallucinated or missing objects. Any mismatch blocks `completed` status.
4. **Series consistency:** compare palette, font hierarchy, line weights, rendering/detail, spacing and panel conventions across all outputs against the same saved style config. Explain any deliberate exception in the config and result metadata.
5. **Artifact integrity:** verify actual generated files exist, are nonempty and use the requested format; inspect SVG/XML structure and references if applicable. Ensure preview files correspond to the final version. Do not convert a check you did not run into `pass`.
6. **Visual QA:** use the available render/preview tool to render final vector files if present, then visually inspect every final figure/preview for clipping, overlap, legibility, missing objects and style drift. Record the actual tool and artifact reviewed. If there is no path to render/inspect the final artifacts, report visual QA as `not_run`, never claim “render passed”, “no overlap”, or visual equivalence, and do not mark the case completed.

Use contract-approved status values. If available, keep parse/material status (`ok`/`partial`/`failed`) distinct from case completion (`completed`/`partial`/`blocked`/`failed`); do not invent these fields if the contract is strict or uses other enums. `completed` requires actual generation of all mandatory figures and required files, resolved mandatory mappings, contract-compliant metadata, no known science-preservation failure, and visual QA completed on final artifacts. Missing tool, unresolved required identity, failed generation, or inability to render/inspect the final figures means `partial`/`blocked` (or the contract's exact non-complete equivalent), never completed. If the contract has no truthful non-complete status for this situation, preserve the schema and document the status conflict without inventing an enum.

## Failure modes

| Symptom | Cause | Action |
|---|---|---|
| Input or `output_contract` missing/unreadable | Incomplete case mount or bad path | Inspect the full input mount once; record the missing path; do not assume a schema; write only a contract-permitted blocked/partial status. |
| Asset identity/correspondence unclear or sources conflict | Insufficient provenance or inconsistent references | Ask a narrow clarification; if unattended, leave the mapping unresolved and do not substitute an object. |
| No actual image generation/editing tool appears in resources | Runtime lacks the required capability | Stop image-production claims; retain only safe inventory/config work allowed by the case; report partial/blocked and name the unavailable capability. Advice is not a substitute. |
| Tool rejects reference assets or requested format | Tool limitation or unsupported input/output type | Try only supported documented inputs/exports; never relabel or fabricate; report the unsupported requirement and partial status. |
| Output changes counts, relationships, labels or layout | Generation drift | Re-edit from the original with stronger invariants; compare again; if unresolved, preserve the last scientifically faithful artifact and report the failure. |
| SVG/preview is malformed, missing, or differs | Export/render failure | Retry a supported export/render once within budget; keep failed status until an actual final file is checked. |
| Tool timeout/rate limit or budget nearly exhausted | Runtime resource limit | Save current actual artifacts and truthful partial result; prioritize missing mandatory figure outputs, then mapping/config, then optional polish; never overstate unfinished QA. |
| Runtime visual inspection unavailable | No renderer/preview capability | Do not mark visual checks passed; report `not_run` and overall partial/blocked (or the contract's exact non-complete equivalent); never claim completed. |

## Reuse on a later addition or replacement

Read the new case and its contract from the beginning. Reuse the previously approved mapping/style config only after confirming the asset IDs, source provenance and style version match. Do not copy generated image files or old case results into this package. Apply the locked config through the currently available image tool, update only the relevant mapping/version entries, and rerun all applicable validation checks.
