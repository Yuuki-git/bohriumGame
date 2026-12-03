---
name: intro-related-work-writer
description: >
  Source-grounded academic writing, restructuring, citation verification, and traceability
  auditing for paper Introduction and Related Work sections (引言与相关工作写作). Trigger whenever
  the user or evaluation task asks to draft, revise, reorganize, polish, add citations to, or
  verify an Introduction, Related Work, literature positioning, research gap derivation, or
  contribution statement ("写引言", "整理相关工作", "文献分组综述", "推导研究空白", "核对论文贡献",
  "补齐引言引用", "Introduction and Related Work", "taxonomic related work", "contribution-to-evidence check")
  across English, Chinese, or bilingual manuscripts in Markdown, LaTeX (.tex), Word (.docx), or plain text.
---

# Introduction & Related Work Writer (`intro-related-work-writer`)

Deliver publication-ready **Introduction** and **Related Work** sections while preserving 100% source traceability across four non-negotiable pillars:

1. **立得住 (Grounded Background)**: Anchor the opening directly in domain mechanics, operational constraints, and concrete unresolved bottlenecks — deterministically blocking empty boilerplate openers (*"In recent years, X has attracted widespread attention"* / *"近年来，随着…受到广泛关注"*).
2. **分得清 (Taxonomy-Driven Comparison)**: Organize prior works into `>= 2` methodological or problem-formulation routes compared across `>= 3` explicit dimensions (`problem_setting`, `method_route`, `data_and_eval_regime`, `applicable_conditions`, `verified_limitation`) — deterministically blocking chronological or single-paper `Author A did X. Author B did Y.` laundry lists.
3. **说得实 (Literature-Derived Gap & Epistemic Honesty)**: Derive every research gap from documented limitations/conflicts in cited catalog works (`derived_from_work_ids`) paired with our mechanism (`addressed_by_our_mechanism`), or explicitly label unsupported claims as `author_judgment` / working hypothesis.
4. **对得上 (1-to-1 Contribution & Citation Alignment)**: Map every contribution claim to real methods, sections, figures, tables, equations, and exact quantitative metrics in `own_work_facts.json`, with 100% verified bibliography grounding and bidirectional citation sync.

---

## Runtime Paths & Execution Budget Discipline

- **Installed Skill Root**: Locate scripts relative to this `SKILL.md` directory (typically `/skills/weekly-skill` in Harbor evaluation; set `SKILL_DIR="$(dirname /skills/weekly-skill/SKILL.md)"` or equivalent).
- **Harbor Paths**: Read raw inputs from `/input` (`/input/case.json`, `/input/task.md`, manuscript notes/PDFs/tables, `.bib`/`.ris`/`.enw`/CNKI/JSON references); store intermediate ledgers in `/app/work`; write final deliverables and `result.json` to `/app/output`.
- **Budget Discipline (64 Model Requests / 900s / 16384 Tokens per Response)**:
  - Complete the entire pipeline in **6–10 model turns**.
  - `prepare` checkpoints an honest `status: "partial"` `/app/output/result.json` on **Turn 1** so deliverables never vanish on timeout.
  - Keep responses concise; write structured content directly to `/app/work/argument_blueprint.json` rather than echoing full drafts twice in chat.

---

## 6-Stage Execution Playbook

### Stage 1 (Turn 1): One-Shot Bootstrap, Ingestion & Partial Checkpoint
Run the unified preparation command first:

```bash
python3 /skills/weekly-skill/scripts/intro_workflow.py prepare \
  --input-dir /input \
  --work-dir /app/work \
  --output-dir /app/output
```

This single command:
1. Classifies `/input` files (and extracts inline `own_materials`/`references` embedded directly inside `case.json` with `case.json#<key>` provenance) into `own_manuscript_materials` vs `literature_sources`, detects `language` (`en`/`zh`/`bilingual`), `task_mode` (`draft_both` | `intro_only` | `related_work_only` | `revise_and_verify`), `section_layout` (`separate_sections` | `integrated_intro`), `output_format` (`md`/`tex`/`docx`/`txt`), and `citation_style` (`ieee`, `gbt7714_numeric`, `gbt7714_author_year`, `apa7`, `nature`, `latex_cite`).
2. Writes an immediate honest checkpoint to `/app/output/result.json` preserving `case_id` and all `output_contract` fields.
3. Extracts `/app/work/own_work_facts.json` (sections, `method_components` `MC1..`, `artifacts` `Table 1`/`Fig. 1`/`Eq. (2)`, exact `verified_metrics` including derived table deltas, and `missing_evidence_flags`) and `/app/work/literature_catalog.json` (deduplicated prior works with `work_id`, `authors`, `year`, `is_recent`, `abstract_or_notes`, `reported_numbers`, and `evidence_level`).
4. Pre-seeds `/app/work/argument_blueprint.json` with clustered route slots and `reference_cheatsheet`.

### Stage 2 (Turn 2): Inspect Extracted Ground Truth (Never Guess from Filenames)
Read `/input/task.md`, `/input/case.json` (if present), `/app/work/own_work_facts.json`, and `/app/work/literature_catalog.json`.
- If any input PDF or draft requires deeper context beyond snippets, inspect the relevant section directly.
- Check `own_work_facts.missing_evidence_flags` and `literature_catalog.total_works` / `metadata_only_count` so edge-case disclosures are planned upfront (see `references/edge_cases.md`).

### Stage 3 (Turns 3–4): Author `/app/work/argument_blueprint.json`
Populate every field of `/app/work/argument_blueprint.json` (conforming to `schemas/argument_blueprint.schema.json`), removing all `[TODO_SYNTHESIZE]` placeholders:

1. **`background_framing` & Opening Paragraph (`P_INTRO_1`)**:
   - Open directly with the concrete scientific/engineering task, operational constraint, and technical bottleneck (`concrete_technical_bottleneck` >= 20 chars).
   - **NEVER** start with clichés (*"In recent years, ... has attracted widespread attention"*, *"With the rapid development of..."*, *"近年来，随着…的快速发展"*).
   - Do not state sweeping percentages in background prose unless backed by `[cite:work_id]` or `own_work_facts.json`.
2. **`related_work_groups` & `related_work_subsections`**:
   - Group catalog works into `>= 2` thematic/methodological routes (when catalog has `>= 3` works) along `>= 3` `comparison_dimensions`.
   - Populate `problem_setting`, `method_route`, `data_and_eval_regime`, `applicable_conditions`, and `verified_limitation` for every grouped work strictly from `literature_catalog.json`.
   - Write comparative paragraphs using `[cite:work_id]` (e.g., `[cite:lin2021staticgcn, romero2023adaptivegraph]`) and explicit contrastive/limitation connectors (*"whereas"*, *"while"*, *"however"*, *"at the cost of"*, *"相比之下"*, *"然而"*, *"共同局限在于"*).
   - **NEVER** write sequential single-paper abstract dumps (`Author A proposed X. Author B developed Y. Author C used Z.`) or year-by-year chronological lists (`In 2020... In 2021... In 2022...`).
   - End with `related_work_closing_synthesis` explicitly positioning our mechanism against the prior routes' trade-offs.
3. **`research_gaps`**:
   - Use `derivation_type` in `{"literature_limitation", "inter_study_conflict", "uncovered_regime", "author_judgment"}`.
   - Link non-judgment gaps to `>= 1` valid `derived_from_work_ids` (`>= 2` for `inter_study_conflict`) that have non-empty `verified_limitation` in `related_work_groups`, and pair with `addressed_by_our_mechanism` + `internal_mechanism_anchors`.
   - If literature evidence is absent, set `derivation_type: "author_judgment"`, add a disclosure in `epistemic_disclosures`, and include an explicit qualifier in prose (*"in our assessment"*, *"working hypothesis"*, *"本文判断"*).
4. **`contributions` & `P_INTRO_4`**:
   - Anchor every contribution item via `internal_artifact_anchors` to real IDs/labels in `own_work_facts.json` (`MC1`, `Section 3.1`, `Fig. 1`, `Table 1`, `Eq. (2)`). Never invent nonexistent tables/figures!
   - Use **ONLY** exact numbers from `own_work_facts.verified_metrics` when stating our accuracy, MAE, F1, speedup, or improvement delta.
   - Include `scope_and_boundary` on every contribution and avoid absolutist hype (*"solves all challenges"*, *"universally optimal"*, *"彻底解决所有问题"*).
5. **Symbolic Citations (`[cite:work_id]`)**:
   - Always cite prior works in `section_prose` using `[cite:work_id]` or `[cite:id1, id2]` where `work_id` is in `literature_catalog.json`. Never invent external citekeys!
   - Verify narrative author names and years (`Surname et al. (YYYY) [cite:work_id]`) match `literature_catalog.json` exactly, and only attribute quantitative numbers to prior works if present in `literature_catalog.reported_numbers`.

### Stage 4 (Turn 5): Run the 8-Axis Deterministic Audit
Validate the authored blueprint and prose before exporting:

```bash
python3 /skills/weekly-skill/scripts/intro_workflow.py audit \
  --work-dir /app/work
```

`audit_intro_related.py` deterministically checks all 8 axes:
1. `STRUCTURAL_COMPLETENESS`
2. `ANTI_CLICHE_BACKGROUND`
3. `TAXONOMY_VS_LAUNDRY_LIST`
4. `CITATION_GROUNDING_AND_FIDELITY`
5. `GAP_DERIVATION_VALIDITY`
6. `CONTRIBUTION_EVIDENCE_ALIGNMENT`
7. `CITATION_COVERAGE_AND_SYNC`
8. `EMPTY_OR_SPARSE_MATERIAL_HONESTY`

### Stage 5 (Turn 6, if needed): Surgical Blueprint Repair
If `audit` reports `overall_status == "FAIL"` (`total_errors > 0`), read `issues` in `/app/work/audit_report.json` (each contains `code`, `location`, `message`, and `fix_hint`), surgically patch `/app/work/argument_blueprint.json`, append the fix to `change_log`, and re-run `audit` until `overall_status == "PASS"` (`0` errors).
- **Anti-loop rule**: Run at most 2 targeted repair passes; if an error reflects genuinely absent source evidence rather than a blueprint defect, disclose it honestly and proceed to `export` (non-blocking by default; emits honest `status: "partial"` with `unresolved_audit_errors`) instead of looping.

### Stage 6 (Final Turn): Compile Citations, Render Previews & Export Package
Export the verified manuscript, matrices, traceability ledgers, and Harbor `result.json` (non-blocking by default: always writes deliverables and honest `result.json` <= 58 KB without leaking `output_contract` placeholders):

```bash
python3 /skills/weekly-skill/scripts/intro_workflow.py export \
  --work-dir /app/work \
  --output-dir /app/output
```

*(Optional flags: `--formats docx,tex` for additional editable formats; `--contract-values /app/work/contract_values.json` to supply explicit custom `output_contract` values beyond auto-populated semantic fields.)*

Verify `/app/output/` contains:
- Primary editable manuscript (`introduction_and_related_work.md` / `.tex` + `references.bib` / `.docx` / `.txt`, plus custom `target_filename` if specified in `case.json`).
- Real rendered `introduction_and_related_work_preview.pdf` and `preview_page_1.png` whenever `.docx` or `.tex` is produced.
- `related_work_comparison_matrix.md` & `related_work_comparison_matrix.csv`.
- `gap_and_contribution_traceability.md`, `citation_mapping_ledger.json`, and `author_confirmation_checklist.md`.
- `/app/output/result.json` with `case_id`, preserved `output_contract` fields, `sources`, `fact_and_source_mapping`, `uncertainty`, `change_records`, and `artifacts`.

---

## Edge-Case Quick Reference (Full details in `references/edge_cases.md`)

- **Empty Bibliography (`total_works == 0`)**: Never fabricate references. Use `[CITATION_NEEDED: <topic>]` in prose, set `derivation_type: "author_judgment"` with `epistemic_disclosures` + prose qualifier (`in our assessment` / `本文判断`).
- **Metadata-Only Citations (`evidence_level == "metadata_only"`)**: Characterize scope strictly from title/venue without inventing unseen numbers or internal mechanisms.
- **No Own Experiment Numbers (`no_verified_experimental_metrics`)**: Never invent metrics; insert `[AUTHOR_CONFIRM: pending empirical metric]` and disclose `missing_own_evidence`.
- **Unknown Venue Citation Style**: Keep `citation_style_explicit: false` and retain the `style_assumption` disclosure in `epistemic_disclosures`.

---

## Bundled References, Schemas & Illustrative Examples

- `references/taxonomy_and_grouping_guide.md`: Multi-dimensional Related Work grouping and 3-move comparative paragraph structure.
- `references/gap_and_contribution_rules.md`: Anti-cliché opener rules, 4 gap derivation types, and 1-to-1 contribution verification rules.
- `references/anti_cliche_patterns.json`: EN/ZH regex patterns for cliché openers and absolutist hype claims.
- `references/edge_cases.md`: Protocols for empty libraries, missing full texts, missing experiments, bilingual output, and previews.
- `references/methodology.md`: Write-verify separation architecture and DeepSeek Harness budget optimization.
- `schemas/*.schema.json`: JSON Schemas for `argument_blueprint.json`, `audit_report.json`, and `result.json`.
- `examples/*`: Minimal illustrative input/output bundle explicitly stamped `[ILLUSTRATIVE EXAMPLE ONLY — NOT A FORMAL CASE OUTPUT]`.
