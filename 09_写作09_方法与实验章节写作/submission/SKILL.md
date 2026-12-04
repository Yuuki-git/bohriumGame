---
name: methods-experiments-writer
description: >
  Write, revise, or audit source-grounded Methods and Experiments sections
  (方法与实验章节写作) from research code, configs, logs, tables, PDFs, or
  experimental protocols. Use for executable steps, parameter reconciliation,
  separated evaluation regimes, baseline parity, reproducibility, and concrete
  limitations, with editable manuscripts and a verified result contract.
  Do NOT trigger for standalone literature search, citation formatting, generic
  language polishing, LaTeX build troubleshooting, or statistical analysis
  without a Methods or Experiments writing deliverable.
---

# Methods & Experiments Section Writer

## Workflow

### Step 1 — Read the task and prepare the workspace

Read `/input/task.md` and the `output_contract` in `/input/case.json` line by line. Record the case ID, language, source materials, requested paths and formats, contract fields and types, and literal tags. Identify the evidence needed for each custom answer.

```bash
CLI=/skills/weekly-skill/scripts/methods_workflow.py
PYTHONDONTWRITEBYTECODE=1 python3 -B "$CLI" prepare \
  --input-dir /input --work-dir /app/work --output-dir /app/output
```

`prepare` writes `manifest.json`, `extracted_facts.json`, `conflicts_and_gaps.json`, and `methods_experiments_draft.json` to `/app/work`. The early `/app/output/result.json` records `case_status` as `partial` or `blocked`. Inspect the inventory and gaps, then read the cited source lines or blocks. Sample long logs around startup configuration and evaluation.

### Step 2 — Reconcile source evidence

Follow the active run from command line to config and code. The default precedence is execution log > CLI override > config > code default > prose note. Apply it within the same run and parameter scope. Keep baseline, scheduler, main training, and separate wet-lab stages distinct. Use the runtime winner provisionally when material disagrees and retain the alternative values, locators and conflict IDs for author confirmation. Compare values in context, including dimension, unit, and ranges. `10^{−4}` equals `0.0001`. Keep dimensions and case-sensitive symbols intact.

Use real PDF pages, file lines or structured keys for configs and code, JATS paragraph IDs, and HTML/DOCX block IDs. Use `case.json#<key>` for explicit inline body containers. Keep `page: null` for non-PDF evidence. Report unreadable inputs and preserve the verified material.

Use `[AUTHOR_CONFIRM: GAP_ID - targeted question]` or `[AUTHOR_CONFIRM: CONF_ID - targeted question]` where evidence is missing or disagrees. Ask for a specific release, condition or record. Keep corresponding `author_inquiry_items` and cite their IDs from affected prose and rows.

### Step 3 — Draft and patch by section

Complete the six pillars in `schemas/methods_experiments_draft.schema.json` and author the five `prose_sections`. Draft in the requested language. Ground equations and quantities in the sources and assign each table row a scope and locator.

| Draft field | Evidence and content |
| --- | --- |
| `method_steps` | Order steps as S1 through Sn. Include inputs, operation, outputs, a quality or termination check, and source refs. |
| `experimental_setup` | Separate training or preparation, validation or calibration, and testing or evaluation. Give data or sample scopes, procedures, and isolation guarantees. Record grounded hardware, software or reagent versions, random seeds and repeat counts. |
| `parameter_table` | Include value, unit, symbol when given, target scope, source locator, status, and conflict ID when applicable. Keep warmup steps, epochs and ratios in distinct rows. |
| `datasets_or_materials` | Include identity, exact version or lot, source, scale, preprocessing or prep, split or control groups, split method and seed, and the role of each subset. |
| `baselines_and_controls` | Identify baseline versions, cited results and controls. Give split and tuning budget evidence, metric direction, and aggregation across independent runs or samples. |
| `reproducibility_and_limitations` | Record acquisition, versions, execution order, exact supported commands, and expected outputs. Give a failure scenario, the boundary or assumption that causes it, its impact, and a mitigation or practical check. |

Write `methods_overview_and_steps`, `experimental_setup_and_regimes`, `datasets_or_materials_description`, `baselines_metrics_and_protocol`, and `reproducibility_and_limitations_prose`. For an absent regime, explain the evidence or add an author confirmation. Set `budget_parity_status` to `matched_budget`, `cited_reported`, `control_condition`, or `unverified_requires_confirm` from the evidence.

Patch one or two sections per call. Use Markdown for prose and JSON for structured fields. Upsert by row ID and check the remaining scaffold count.

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B "$CLI" patch --work-dir /app/work \
  --section method_steps --patch-file /app/work/steps.json
PYTHONDONTWRITEBYTECODE=1 python3 -B "$CLI" patch --work-dir /app/work \
  --section prose_sections.methods_overview_and_steps --text-file /app/work/methods.md
PYTHONDONTWRITEBYTECODE=1 python3 -B "$CLI" patch --work-dir /app/work \
  --section parameter_table --upsert-id P01 --patch-file /app/work/P01.json
```

## Validation

Run `audit`, reopen cited sources for CRITICAL or ERROR findings, and patch the affected rows or sections. Check each remaining author confirmation against its ID. Review advisory warnings in context.

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B "$CLI" audit --work-dir /app/work
```

| Audit axis | Evidence to check |
| --- | --- |
| Six-pillar completeness | Required sections, rows and assigned reproducibility slots are filled or have author confirmations. |
| Zero fabricated parameters and provenance | Parameter values, units, and seeds ground to the exact named source and location. |
| Prose-to-table numeric alignment | Main numeric claims agree with authoritative table rows. Attribute baseline, warmup and overridden values to their contexts. |
| Method step executability | Steps provide ordered inputs, operations, outputs, checks and evidence. |
| Regime isolation | Tuning and calibration use their assigned data only. Held-out data support evaluation and explanatory negations are read in context. |
| Conflict disclosure | Alternative values and unresolved high-priority gaps remain traceable and are disclosed. |
| Baseline parity and statistical rigor | Comparable budgets and settings are supported. The unit of replication and aggregation method are documented. |
| Concrete failure limitations | Discuss specific failure regimes and actionable boundaries and mitigations. |

Write bespoke answers under exact keys in `/app/work/contract_values.json`, using the required types and evidence. Resolve template text and sentinels in prose, arrays and objects. Unanswered fields are reported during validation.

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B "$CLI" export --strict \
  --input-dir /input --work-dir /app/work --output-dir /app/output
```

Export reads `/app/work/contract_values.json` when present. Use `--contract-values` for a different file. Confirm `result.json` retains `case_id`, the original `output_contract`, and requested top-level answers. The `verification` ledger has the eight audit axes above plus `output_contract_integrity`. A contract leak or hard audit finding sets the ledger to `fail` and records `status` and `case_status` as `partial`. Strict export writes recoverable artifacts and then exits 1.

Read `parse_status` as input processing coverage (`ok`, `partial`, or `failed`) and `case_status` as completion. Check `missing_information`, `manual_review_items`, and the fact traceability ledger. The `document_structure` records per-section words and characters, table row counts, aligned hyperparameters, conflicts, gaps, and indexed source paths. The size target for optional result data is under 60 KB. Preserve the full contract answers and state even when they require more space.

Confirm the requested manuscript paths, parameter provenance tables, checklists, and audit report. Inspect the PDF/PNG previews for Office and LaTeX output, including equations, table boundaries and CJK glyphs.

## Failure Modes & 900s Degradation Order

| Symptom | Action |
| --- | --- |
| An artifact cannot be parsed or a source locator is ambiguous | Check the actual file or binding. Use an available reader and record any remaining gap with its path in `missing_information`. Keep the verified evidence and draft editable. |
| Two active artifacts disagree | Keep both locators. Apply run precedence within scope, tag the provisional choice with its conflict ID, and ask which setting governed the reported results. |
| `export --strict` reports contract leaks | Read `verification.output_contract_integrity.unresolved_placeholders`. Fill the exact keys from evidence, remove nested template values, and repeat strict export. |
| Audit reports a hard source, isolation, or alignment defect | Patch the smallest affected passage or row and rerun audit. Keep unresolved facts flagged and export with the actual verification status. |
| Requested preview or format is unavailable | Check the rendering tools listed in the manifest. Preserve editable text, disclose the affected format or preview, and deliver the partial result. |

1. **Under 180 seconds or 8 requests left.** Freeze stylistic edits. Finish the requested content from indexed material, preserve source locators, and record missing values.
2. **Before reaching 60 seconds.** Fill custom contract answers, run strict export once, and patch the highest-impact hard finding while time permits.
3. **Under 60 seconds or 3 requests left.** Save the editable draft and inventories with an honest result. When issues remain, export and verify the files in `/app/output`.

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B "$CLI" export --strict --allow-partial \
  --input-dir /input --work-dir /app/work --output-dir /app/output
```

Read [parameter reconciliation](references/parameter_reconciliation_rules.md) for difficult conflicts and [edge cases](references/edge_cases.md) for format-specific ingestion. Use the [reproducibility rules](references/reproducibility_standards.md) for procedures and [limitation patterns](references/limitation_antipatterns.json) to diagnose boilerplate.
