---
name: methods-experiments-writer
description: >
  Source-grounded authoring, incremental section patching, 8-axis deterministic auditing, and
  contract-preserving export for scientific Methods and Experiments sections (方法与实验章节写作).
  Ingests code (.py/.sh/.R), configs (.yaml/.json/.toml/.ini/.env), logs/tables (.log/.csv/.tsv/.jsonl),
  PDFs, JATS XML (.xml/.nxml), material.json, corpus-manifest.json, HTML/DOCX/LaTeX/Markdown protocols,
  and inline case.json payloads without fabricating parameters or fake page numbers; reconciles
  cross-artifact conflicts; verifies 4 core pillars (写得全/写得准/做得着/说得住); and exports
  editable .md/.tex/.docx manuscripts with PDF/PNG previews, parameter provenance tables,
  reproducibility checklists, audit_report.md, and compact contract-valid result.json.
---

# Methods & Experiments Section Writer (`methods-experiments-writer`)

## Core Non-Negotiable Rules
1. **Task-First Priority (Turn 1)**: Read `/input/task.md` and `/input/case.json` FIRST. Record every explicit question, requested deliverable filename/format (`.md`/`.tex`/`.docx`), target language (`en`/`zh`/`bilingual`), and every key in `output_contract`.
2. **Zero Fabrication (`绝不编造`)**: NEVER invent unprovided defaults (`seed=42`, `lr=1e-4`, `80/10/10`, GPU model, reagent purity/lot, `n=3`) or fake `p.1` page citations on non-PDF sources (`page: null` + real `location_type`). Mark missing facts `[AUTHOR_CONFIRM: <specific question>]`.
3. **Conflict Transparency (`冲突披露`)**: When files disagree (e.g., `config.yaml` vs `run.log`), apply runtime precedence (`execution_log > cli_script > config_file > code_default > prose_note`) AND keep every unresolved conflict in `author_inquiry_items` + `parameter_table`.
4. **Prose-to-Table Sync & Concrete Boundaries**: Match all numbers in prose and tables (scientific equivalence `1e-4 == 0.0001 == 10^{-4}` supported). Reject generic "future work on more datasets" limitations; state concrete failure scenarios, thresholds/assumptions, and mitigations.
5. **Anti-Truncation Discipline (64 Reqs / 900s / 16,384 Tok)**: NEVER rewrite the full `methods_experiments_draft.json` in one turn. Use bounded `patch` calls per section/subsection; target **6–10 turns total**.

---

## Lean V3 Workflow (`prepare` -> `patch` -> `audit` -> `export`)

Set `CLI=/skills/weekly-skill/scripts/methods_workflow.py` (or local path relative to this `SKILL.md`).

### Step 1: Turn-1 Read Task & Run `prepare`
After reading `/input/task.md` and `/input/case.json`, run:
```bash
python3 -B $CLI prepare --input-dir /input --work-dir /app/work --output-dir /app/output
```
This inventories all inputs (PDFs, JATS `.xml`/`.nxml`, `material.json`, `corpus-manifest.json`, code AST, configs, logs, CSV/TSV, DOCX/HTML/TeX/MD, inline `case.json`), writes `/app/work/{manifest,extracted_facts,conflicts_and_gaps,methods_experiments_draft}.json`, and saves an immediate honest `partial` `/app/output/result.json`.

Inspect `/app/work/conflicts_and_gaps.json` and `/app/work/extracted_facts.json` (plus targeted raw code/protocol slices via `file:line` or `#id` locators — do not dump huge raw logs).

### Step 2: Author Incrementally via `patch` (Avoid Monolithic Rewrites)
Update `/app/work/methods_experiments_draft.json` in small, bounded chunks (1–2 subsections per call) covering all **6 canonical pillars** (`schemas/methods_experiments_draft.schema.json`):
- **`method_steps`**: Ordered executable steps (`S1..Sn`) with `inputs`, `operation` (include grounded equations), `outputs`, `criterion_or_check`, `source_refs`.
- **`experimental_setup`**: Strictly isolated `training_or_preparation_regime`, `validation_or_calibration_regime`, `testing_or_evaluation_regime` (each with `isolation_guarantee`), plus grounded compute/instruments, software/reagents, and `random_seeds_and_repeats`.
- **`parameter_table`**: Every active parameter with `value`, `unit`, `target_scope`, `source_locator`, `conflict_id`, `status`.
- **`datasets_or_materials`**: Name, version/lot, scale, preprocessing/prep, splits/groups, split method/seed, subset roles.
- **`baselines_and_controls`**: Version/source, `budget_parity_status` (`matched_budget` | `cited_reported` | `control_condition` | `unverified_requires_confirm`), comparison protocol, metrics, statistical aggregation.
- **`reproducibility_and_limitations`**: Actionable `reproducibility_checklist` + concrete failure-scenario `concrete_limitations`.
- **`prose_sections`**: Cohesive academic prose for all 5 subsections (`methods_overview_and_steps`, `experimental_setup_and_regimes`, `datasets_or_materials_description`, `baselines_metrics_and_protocol`, `reproducibility_and_limitations_prose`) with inline `[AUTHOR_CONFIRM: ...]` tags where needed.
- **`author_inquiry_items`**: Retain 100% of unresolved high/critical `conflict_id` and `gap_id` entries.

Use `patch` (aliases: `patch-section`, `patch-draft`) with `--patch-file`, `--text-file`, `--json`, or `--upsert-id`:
```bash
# Patch a structured pillar from a small JSON file
python3 -B $CLI patch --work-dir /app/work --section method_steps --patch-file /app/work/steps.json
# Patch one prose subsection directly from Markdown (no JSON escaping)
python3 -B $CLI patch --work-dir /app/work --section prose_sections.methods_overview_and_steps --text-file /app/work/sec1.md
# Upsert a single parameter or baseline row by ID
python3 -B $CLI patch --work-dir /app/work --section parameter_table --upsert-id P01 --json '{"notes":"Confirmed vs CONF_001 [AUTHOR_CONFIRM: CONF_001]"}'
```

### Step 3: Run Prioritized `audit` & Non-Blocking `export`
Run the 8-axis deterministic auditor (`写得全 / 写得准 / 做得着 / 说得住`):
```bash
python3 -B $CLI audit --work-dir /app/work
```
- **HARD findings (`CRITICAL` / `ERROR`)**: Fabricated values/seeds, invalid locators, prose-table numeric mismatch, train/test conflation, undisclosed conflicts/critical gaps, boilerplate limitations, or leftover placeholders -> fix in **1 targeted `patch` turn** and re-run `audit`.
- **SOFT findings (`WARNING`)**: Optional advisories — do NOT waste turns chasing zero warnings.

If `/input/case.json` defines bespoke `output_contract` questions/keys not auto-mapped from the 6 pillars, save them to `/app/work/contract_values.json` and pass `--contract-values`:
```bash
python3 -B $CLI export \
  --input-dir /input --work-dir /app/work --output-dir /app/output \
  --contract-values /app/work/contract_values.json
```
*(Omit `--contract-values` if not needed; `--formats md,tex,docx` overrides auto-detected formats.)*

`export` is **always non-blocking** and guarantees `/app/output/` contains:
- Primary editable manuscript (`methods_and_experiments.{md,tex,docx}` + automatic mirrors of any filenames requested in `case.json`/`task.md`);
- Real rendered `.pdf` & `.png` visual previews (`*_preview.pdf`, `*_preview_page1.png`) whenever `.docx` or `.tex` is generated (inspect previews for layout defects);
- `parameter_provenance_table.{md,csv}`, `reproducibility_checklist.md`, `gap_inquiry_checklist.md`, `audit_report.md`, `fact_traceability_ledger.json`;
- Compact (`< 60 KB`) `result.json` preserving `case_id`, 100% of `output_contract` keys (zero `null`, zero leaked placeholder descriptors), honest `status`, `uncertainty`, and `manual_review_items`.

---

## Reference Guides (Read Only When Needed)
- `references/edge_cases.md`: Wet-lab protocols, corrupted files, non-PDF locators, CJK formatting.
- `references/parameter_reconciliation_rules.md`: Runtime authority hierarchy & scientific equivalence.
- `references/reproducibility_standards.md` & `references/limitation_antipatterns.json`: Mandatory slots & boilerplate filter.
