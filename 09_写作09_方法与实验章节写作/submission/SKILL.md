---
name: methods-experiments-writer
description: >
  Source-grounded academic authoring, restructuring, auditing, and provenance verification
  for scientific Methods and Experiments sections (方法与实验章节写作). Extracts ground-truth
  parameters, commands, seeds, dataset splits, hardware/software versions, and wet-lab
  reagent/assay conditions directly from code (.py/.sh/.R), configs (.yaml/.json/.toml/.ini/.env),
  logs/tables (.log/.csv/.tsv/.jsonl), environment specs, and protocols/PDFs; detects
  cross-artifact conflicts and missing reproducibility slots; enforces 8-axis deterministic
  auditing (prose-to-table numeric sync, zero fabricated numbers, train/val/test isolation,
  baseline budget parity, concrete failure limitations); and exports publication-ready
  Markdown/LaTeX/DOCX manuscripts with PDF/PNG previews, parameter provenance tables,
  reproducibility checklists, author gap inquiries, and Harbor result.json.
---

# Methods & Experiments Section Writer (`methods-experiments-writer`)

## When to Use This Skill
Activate this skill whenever a task asks to **write, reconstruct, polish, audit, structure, or verify a scientific Methods and/or Experiments section** (or wet-lab Experimental Procedures / Materials & Methods) from research artifacts such as source scripts, configuration files, training/evaluation logs, result tables, lab protocols, PDFs, or rough notes.

## Core Non-Negotiable Principles
1. **Zero Fabrication (`绝不编造`)**: NEVER invent plausible defaults (`seed = 42`, `lr = 1e-4`, `80/10/10 split`, `NVIDIA A100`, `PyTorch 2.x`, reagent purity, or `n = 3`) if absent from input files. Missing facts MUST use `[AUTHOR_CONFIRM: <concise question>]` and `status: "author_confirmation_required"`.
2. **Conflict Transparency (`冲突显式披露`)**: When artifacts disagree (e.g., `config.yaml` says `lr: 0.0001` while `run_train.log` records `lr=3e-4`), apply runtime precedence (`execution_log > cli_script > config_file > code_default > prose_note`) AND disclose the conflict in `author_inquiry_items` + `gap_inquiry_checklist.md`.
3. **Prose-to-Table Numeric Sync (`文表严格对齐`)**: Every parameter value, split count/ratio, repeat count, temperature, or duration written in prose MUST match `parameter_table` and `datasets_or_materials` (scientific equivalence `1e-4 == 0.0001 == 10^{-4}` is supported).
4. **Six-Pillar Completeness (`六要素齐全`)**: Cover (1) Ordered Executable Method Steps (`inputs`, `operation`, `outputs`, `criterion_or_check`), (2) Isolated Train/Val/Test (or Prep/Calibration/Assay) Regimes + Compute/Environment, (3) Parameter & Provenance Table, (4) Datasets/Materials & Splits, (5) Baselines/Controls & Budget Parity + Statistical Aggregation, and (6) Reproducibility Checklist & Concrete Failure-Scenario Limitations.

---

## Execution Budget & Checkpoint Discipline (DeepSeek Harness: 64 Reqs / 900s / 16384 Tok)
- **Resolve skill directory dynamically**: If installed at `/skills/weekly-skill`, set `SKILL_DIR=/skills/weekly-skill` (otherwise locate `methods_workflow.py` relative to this `SKILL.md`).
- **Turn-1 Checkpoint**: Always run `prepare` in Turn 1! It scans `/input`, writes `/app/work/manifest.json`, extracts `/app/work/extracted_facts.json` + `/app/work/conflicts_and_gaps.json`, builds `/app/work/methods_experiments_draft.json`, AND saves an immediate honest `status: "partial"` `/app/output/result.json` so you never time out empty-handed.
- **Keep tool turns lean**: Do not dump multi-megabyte logs into context; read `extracted_facts.json`, `conflicts_and_gaps.json`, and targeted file slices referenced by `file:line` locators.
- **Target <= 8–12 total turns**: `prepare` (1 turn) -> inspect extracted JSONs & raw edge sections (1–2 turns) -> author `methods_experiments_draft.json` (1–2 turns) -> `audit --strict` & repair if needed (1–2 turns) -> `export` & verify `/app/output` (1–2 turns).

---

## 5-Stage Operational Playbook

### Stage 1: Turn-1 Bootstrap, Extraction & Scaffold (`prepare`)
Run the unified workflow command immediately:
```bash
python3 -B /skills/weekly-skill/scripts/methods_workflow.py prepare \
  --input-dir /input \
  --work-dir /app/work \
  --output-dir /app/output
```
*(If testing locally outside `/skills/weekly-skill`, replace `/skills/weekly-skill` with the directory containing this `SKILL.md`.)*

`prepare` executes three deterministic steps in one shot:
1. `case_bootstrap.py`: Reads `/input/case.json` and `task.md`, inventories every input artifact, detects `domain_profile` (`computational_ml` | `wet_lab_experimental` | `simulation_modeling` | `hybrid`), target `language` (`en` | `zh` | `bilingual`), and requested output formats (`.md` | `.tex` | `.docx`), and writes an initial `partial` `/app/output/result.json` preserving `case_id` and `output_contract`.
2. `extract_artifacts.py`: Parses Python AST (`argparse`, constants, seeds, optimizers, dataloaders), shell/CLI scripts, YAML/JSON/TOML/INI/.env configs, logs/CSV/TSV/JSONL tables, `requirements.txt`/`environment.yml`/`Dockerfile`, and protocol notes/PDFs/DOCX into `/app/work/extracted_facts.json` and `/app/work/conflicts_and_gaps.json`.
3. `init_section_scaffold.py`: Pre-populates `/app/work/methods_experiments_draft.json` with extracted parameters, provenance locators, conflict alerts, and gap inquiry items.

### Stage 2: Inspect Ground-Truth Evidence & Task Constraints
Read `/app/work/manifest.json`, `/app/work/conflicts_and_gaps.json`, and `/app/work/extracted_facts.json` (plus `/input/task.md` and key sections of raw scripts/protocols for algorithmic equations and domain logic):
- Check **target language, audience, venue style, and deliverable format** specified in `task.md` and `case.json` (`output_contract`).
- Review every item in `conflicts_and_gaps.json`:
  - **Conflicts**: Note which value won runtime precedence (e.g., `run_train.log` over `config.yaml`) and ensure `requires_author_confirmation` conflicts stay linked in `author_inquiry_items`.
  - **Missing slots**: Keep missing seeds, dataset versions, baseline tuning budgets, or instrument models marked for author confirmation (`[AUTHOR_CONFIRM: ...]`).

### Stage 3: Author `methods_experiments_draft.json`
Complete `/app/work/methods_experiments_draft.json` conforming to `schemas/methods_experiments_draft.schema.json`:
1. **`method_steps`**: Break the method into ordered, executable steps (`S1`, `S2`, ...). Every step MUST specify non-empty `inputs`, `operation` (include equations/algorithms where grounded), `outputs`, `criterion_or_check`, and `source_refs` (`file:line` or `fact_id`).
2. **`experimental_setup`**:
   - Keep `training_or_preparation_regime`, `validation_or_calibration_regime`, and `testing_or_evaluation_regime` strictly distinct, with an explicit `isolation_guarantee` (e.g., held-out test split evaluated only once after validation checkpoint selection, or blind triplicate assay after calibration curve fitting).
   - Populate `compute_or_instrument_environment`, `software_or_reagent_versions`, and `random_seeds_and_repeats` strictly from extracted facts (or mark `author_confirmation_required`).
3. **`parameter_table`**: Include all active model/training/synthesis/assay parameters with `name`, `symbol`, `value`, `unit`, `target_scope`, `source_locator` (`file:line` or `file#key`), `conflict_id` (if conflicted), and `status`.
4. **`datasets_or_materials`**: Specify `name`, `version_or_lot`, `scale_or_quantity`, `preprocessing_or_preparation`, `splits_or_groups`, `split_method_and_seed`, `subset_roles`, and `source_refs`.
5. **`baselines_and_controls`**: Specify `name`, `version_or_source`, `budget_parity_status` (`matched_budget` | `cited_reported` | `control_condition` | `unverified_requires_confirm`), `comparison_protocol`, `evaluation_metrics`, and `statistical_aggregation`.
6. **`reproducibility_and_limitations`**:
   - Fill `reproducibility_checklist` with exact environment setup, data prep, grounded CLI commands (or bench sequence), execution order, and expected artifacts.
   - Write `concrete_limitations` identifying **specific failure scenarios**, **quantitative/structural boundary conditions or assumptions**, and **impact/mitigation** (NEVER write generic "in future work we will test on more datasets" boilerplate; see `references/limitation_antipatterns.json`).
7. **`prose_sections`**: Write cohesive, publication-grade academic prose across all 5 subsections (`methods_overview_and_steps`, `experimental_setup_and_regimes`, `datasets_or_materials_description`, `baselines_metrics_and_protocol`, `reproducibility_and_limitations_prose`) in the target language (`en`, `zh`, or `bilingual`). Ensure **every number in prose matches `parameter_table` and `datasets_or_materials`** and embed inline `[AUTHOR_CONFIRM: ...]` markers wherever source artifacts have unresolved conflicts or gaps.
8. **`author_inquiry_items` & `change_log`**: Retain 100% of unresolved `conflict_id` and `gap_id` entries in `author_inquiry_items`, and log structural/reconciliation edits in `change_log`.

### Stage 4: Run the 8-Axis Deterministic Audit Gate (`audit --strict`)
Validate the authored draft before exporting:
```bash
python3 -B /skills/weekly-skill/scripts/methods_workflow.py audit \
  --work-dir /app/work \
  --strict
```
`audit_methods_experiments.py` checks all 8 verification axes:
1. `SIX_PILLAR_COMPLETENESS`
2. `ZERO_FABRICATED_PARAMETERS_AND_PROVENANCE`
3. `PROSE_TO_TABLE_NUMERIC_ALIGNMENT`
4. `METHOD_STEP_EXECUTABILITY`
5. `REGIME_ISOLATION_TRAIN_VAL_TEST`
6. `CROSS_ARTIFACT_CONFLICT_DISCLOSURE`
7. `BASELINE_PARITY_AND_STATISTICAL_RIGOR`
8. `CONCRETE_FAILURE_LIMITATIONS`

If exit code is `1`, inspect `/app/work/audit_report.json`, apply surgical fixes to `/app/work/methods_experiments_draft.json`, and re-run `audit --strict` until `passed: true` (`error_count == 0`).

### Stage 5: Export Deliverables, Visual Previews & Final `result.json` (`export`)
Once `audit --strict` passes, generate all final deliverables into `/app/output`:
```bash
python3 -B /skills/weekly-skill/scripts/methods_workflow.py export \
  --input-dir /input \
  --work-dir /app/work \
  --output-dir /app/output
```
*(Optional `--formats md,tex,docx` overrides auto-detected formats if needed.)*

Verify `/app/output` contains:
- Primary editable manuscript (`methods_and_experiments.md`, `.tex`, and/or `.docx` — plus any custom filename requested in `case.json` `output_contract`).
- Real rendered PDF & PNG previews (`*_preview.pdf`, `*_preview_page1.png`) whenever `.docx` or `.tex` is generated.
- `parameter_provenance_table.md` and `parameter_provenance_table.csv`
- `reproducibility_checklist.md`
- `gap_inquiry_checklist.md`
- `fact_traceability_ledger.json`
- `result.json` retaining `case_id` and 100% of original `output_contract` fields, honest `status`, `deliverables`, `sources_and_provenance`, `uncertainties_and_gaps`, `conflicts`, `change_records`, and `audit_summary`.

---

## Edge-Case Quick Reference
Consult `references/edge_cases.md`, `references/reproducibility_standards.md`, and `references/parameter_reconciliation_rules.md` when encountering:
- **Wet-lab / synthesis / clinical protocols without code**: Set `domain_profile: "wet_lab_experimental"`, map regimes to preparation / calibration / assay measurement, and verify reagent purity/lots, instrument models, and biological vs technical replicates (`n`).
- **Corrupted or unreadable inputs**: Never abort; keep the unreadable file logged in `author_inquiry_items` (`corrupted_or_unreadable_input`) and set honest status in `result.json`.
- **Custom `output_contract` keys in `/input/case.json`**: `export_sections.py` automatically preserves all original `output_contract` fields and mirrors required custom output filenames if specified.
