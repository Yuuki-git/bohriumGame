---
name: evidence-aligned-scientific-visualization
description: Create reproducible scientific visualizations from supplied data with chart form matched to the question, encodings and annotations tied to source values, and validated export and visual QA. Use for plotting supplied scientific data; not for inventing analysis, reinterpreting results, or post hoc image retouching.
---

# Evidence-aligned scientific data visualization

## Purpose and boundaries

Deliver an actual chart and its reproducible source when the task requests visualization. Every mark, axis, label, legend, annotation, error bar, and color scale must correspond to validated source data and an explicitly stated statistical definition. A visually polished chart that changes the denominator, sampling unit, scale, or meaning is incorrect.

Do not invent observations, statistics, units, group labels, uncertainty, significance, or source-data links. Do not perform unrequested statistical modeling, experimental design, or figure “beautification” that changes the claim. Do not retouch source images or fabricate missing data. Produce only chart forms justified by the task, data structure, and actual analysis goal.

## Runtime contract and input audit

1. Read `/input/case.json`, `/input/task.md`, all supplied data tables, schema/dictionary, SQLite databases, field/unit rules, analysis notes, target export requirements, and complete actual `output_contract`. Preserve exact `case_id`, every nested field/type/enum, and requested artifacts. Actual inputs supersede generic labels and legacy baselines; never assume a dataset version from memory.
2. Work under `/app/work`. After input inventory and contract extraction, save an honest partial result to `/app/output` in the actual contract shape; update as the chart is produced and checked. Final JSON goes to `/app/output/result.json` only as the contract permits. Save the actual chart and editable plotting source in contract-authorized locations; do not alter original inputs.
3. Record source file/table/version/hash when allowed, row count and grain, column names, field meaning, unit, missing-value semantics, group/time variables, filters, transformations, and access limits. For SQLite, use read-only connection, parameterized queries, exact SQL, and no database mutation.
4. Keep descriptive data status, statistical analysis status, rendering status, and case status distinct. Unknown values remain unknown. Never claim an artifact rendered or visually inspected if only code was written.
5. Use the plotting backend and export formats the actual task and authorized environment require. If the figure is a manuscript figure and the environment mandates a selected Python/R backend, follow that saved/explicit backend exclusively; do not silently mix renderers. Document software and font availability.

## Workflow

### 1. Confirm the data question and analysis provenance

First run the read-only deterministic data and contract profiler on `/input` to compute source SHA-256 hashes, extract exact `case_id` and `output_contract`, profile CSV/TSV/XLSX/JSON/SQLite tables (row counts, missing/sentinel counts, duplicate rows, zero/negative values relevant to log scales, pre-aggregated vs raw grain), detect task export/DPI/backend hints, and write an honest early partial checkpoint:

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/profile_plot_data.py /input --out /app/work/plot_data_profile.json --early-result /app/output/result.json
```

Restate the figure's intended comparison, trend, distribution, relationship, or composition. Identify the data grain (sample, subject, replicate, timepoint, specimen), population/scope, variables, units, exclusions, grouping, and uncertainty source. Establish whether observations are independent, paired, repeated, or aggregated using supplied metadata; do not infer study design from column names alone.

Check for required data-quality work before plotting: missing/sentinel values, duplicated keys, invalid units, unexpected categories, nonnumeric parse errors, and query/filter results. Apply only explicit cleaning/analysis instructions; preserve original fields and report row counts before/after any authorized filtering. If raw row-level data are unavailable and only aggregates exist, plot those aggregates and state what cannot be reconstructed; never invent sample-level points.

### 2. Choose chart form from the question and data grain

Select the simplest chart that answers the actual question. Examples:

- distribution: histogram/density/ECDF for continuous data, with sample count and bin/bandwidth choices stated when relevant;
- group comparison: dot/interval, box, or violin-plus-observations only when the data support it; show the actual sample points when appropriate and avoid hiding group size;
- time trend: line or points with correctly ordered time and an explicit aggregation/window; do not connect independent categories as continuous time;
- relationship: scatter/density/hexbin according to overplotting and scale, with a fit only if requested/justified;
- composition: use a stacked bar only for additive parts of a whole with common denominator; avoid pie/donut for hard comparisons;
- multivariate/multiple groups: facet or small multiples rather than dual axes, crowded legends, or arbitrary multi-encoding.

Do not change chart type just for novelty. If the task requests a specific form, use it only if compatible with the data and disclose the limitation if not.

### 3. Map visual encodings faithfully

For every axis/mark/color/size/shape/line style, state the mapped field and units. Use position/length before area or angle when comparing magnitude. Keep scale transformations explicit: linear vs log, baseline, limits, breaks, and any truncation. A log axis requires positive values and must be labeled; do not silently replace zeros or negatives. Do not use a dual y-axis. Keep fixed category-to-color mapping across panels, filters, and reruns; do not encode rank by repainting categories.

Use categorical color for identity, sequential color for magnitude, and a neutral midpoint for diverging scales. Avoid rainbow scales. Status colors are not repurposed as arbitrary category colors. Validate palettes computationally where applicable, against the actual surface and expected modes; include visible label/texture/shape redundancy where color could be ambiguous. Text labels and axes use readable text tokens, not series-colored lettering. If too many categories exist, aggregate only under an explicit rule, facet, or report that the plot is unsuitable.

### 4. Add labels, uncertainty, and statistics without ambiguity

Axis labels include variable and unit where applicable. Legend names match source categories; ordering is deliberate and stable. Explain symbols, line styles, color scales, and facet dimensions. Show sample size/denominator when it affects interpretation.

If error bars are requested or present in source data, label what they mean (SD, SE, CI, range, or supplied metric) and how computed. Do not silently substitute one for another. Significance marks must map to the requested test and multiplicity handling; report exact p-value or threshold rules only when supplied/calculated and reproducible. A p-value does not encode effect size or prove practical importance. Do not add error bars, confidence intervals, or significance annotations that have not been computed or provided.

Add concise panel titles/IDs and a caption/legend that states data source/version, n/denominators, summary method, interval/error-bar definition, tests if applicable, filters, and limitations. Do not let the caption claim more than the plotted values or design supports.

### 5. Apply readable, accessible geometry

Use a consistent typography, line-width, marker-size, panel spacing, and recessive grid. Ensure markers/lines remain distinguishable at the target physical display size and avoid overlapping labels. For multiple series, retain a legend and use direct labels selectively where they improve identification. Never label every point with a number if that obscures the plot. Make tables or accessible text descriptions available where the contract requests or the visual alone is insufficient.

For manuscript-targeted charts, adhere to the target physical size/column width, minimum font and line-width requirements, vector or requested raster format, and transparency/background specification. Use fonts with required glyph coverage; check missing-glyph warnings and embedded/available fonts. Validate pixel dimensions and DPI for raster output. The target journal/report rules, not generic defaults, determine exact export settings.

### 6. Render, inspect, and export

Render the actual final chart, then inspect each panel and the full figure at intended size. Check clipping, axes/units, tick order, legend matching, facet labels, value ranges, error-bar definition, annotation correctness, contrast, overplotting, margins, font glyphs, file size, resolution, and image/vector content. If visual inspection is unavailable, state that explicitly and do not claim visual QA.

Export both editable source and required figure artifact(s). Reopen/parse the exported file with an independent reader where possible; compare the data used by the rendered figure with the validated results artifact. Preserve source input hash and chart-generation parameters. A successful function call is not proof that the exported file is valid or readable.

### 7. Validate data-to-mark traceability

Create a mapping from each plotted series/group/summary to source field, filters, aggregation, and any computed value. Verify plotted values against a small independent calculation or direct table check, without inventing expected values. If there are multiple panels, validate panel IDs and intended order. Ensure numbers in title, caption, legend, text, and exported report match the final validated dataset.

Before finalizing, run the deterministic artifact, source-immutability, plotting-hygiene, and contract auditor (reopening exported PNG/SVG/PDF files to verify headers, pixel dimensions, DPI, SVG XML primitives/text glyphs, zero dual-axis/rainbow warnings, unchanged `/input` SHA-256, and exact `output_contract` compliance without placeholder leaks):

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_chart_artifact.py --profile /app/work/plot_data_profile.json --result /app/output/result.json --chart /app/output/<figure_file> --code /app/output/<plot_script> --strict
```

Check all output-contract keys/types/enums and paths, confirm source files remain unmodified, and distinguish data parse, cleaning, statistical calculation, rendering, export validation, visual inspection, and overall task status. Report omitted or unresolved checks and human-review needs.

## Minimal use example (synthetic only)

**Input:** A synthetic table supplies one numeric value per independent sample for groups `SYN-A` and `SYN-B`, with a `value_unit` field and no confidence intervals. The task asks for a descriptive group comparison plot.

**Call:** “Inspect the supplied dictionary, use sample-level values without adding a model or interval, choose an interpretable group comparison form, label the unit and sample counts, render/export the chart, and validate plotted values against the source.”

**Illustrative result:** “A synthetic dot/interval-free comparison is generated from the supplied sample values, grouped by the original labels; unit and group n are shown. No statistical significance or uncertainty interval is claimed because none was requested or computed.” This demonstrates workflow only and is not real data or a required case answer.

## Validation checklist

- Actual dataset version, dictionary, question, case ID, contract, and export requirements are confirmed.
- Plot type matches the question and actual data grain; filters and denominators are reported.
- Every axis, mark, label, color, error bar, statistic, and annotation has a source field or reproducible calculation.
- Scale and palette are appropriate and explicit; no dual axes or misleading category/series remapping.
- Exported artifact is reopened/checked, and visual QA is described only if actually performed.
- Captions and report values reconcile with the final validated table and source data.
- Status, unreadable data, missing fields, skipped analyses, rendering/visual limitations, and output schema are honest.

## Failure modes

| Situation | Required handling |
|---|---|
| Missing dictionary or unit | Do not invent label/scale; mark unresolved and request metadata. |
| Empty group, small n, or missing observations | Show actual counts and limitations; do not create values or infer unavailable uncertainty. |
| Too many categories or overplotting | Facet, use a transparent aggregation rule, or report chart unsuitable; do not hide categories silently. |
| Skew, heteroscedasticity, paired/repeated data | Do not apply a default mean/error/test blindly; consult design and use only justified summary/analysis. |
| Font missing or unsupported glyph | Record warnings, use an authorized available font with coverage, rerender and inspect; otherwise disclose failed export. |
| Export failure or malformed file | Keep the last validated data/table, report render status separately, retry only safely, and do not claim a figure artifact exists. |
| Visual inspection unavailable | State not visually inspected; do not report final-size/collision/legibility QA as passed. |
| Time budget insufficient | Save a valid partial output and code; list panels, export checks, or visual checks not completed. |

## Scope limits

A chart communicates the supplied data; it does not validate data provenance, experimental design, or scientific causality. A visually clear figure can still be scientifically wrong if the units, denominators, sampling structure, or uncertainty are wrong. Domain/statistical review remains required where metadata or design is incomplete.
