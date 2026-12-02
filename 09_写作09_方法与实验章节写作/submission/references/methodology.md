# Source-Grounded Methods & Experiments Authoring Methodology

## 1. Why Template-Filling Fails Scientific Writing

Generic LLM writing prompts treat Methods and Experiments sections as stylistic prose templates. When confronted with scattered research artifacts (`train.py`, `config.yaml`, `run.log`, raw tables, or bench protocols), unguided agents systematically exhibit four failure modes:
1. **Structural omission (`写不全`)**: Collapsing multi-step pipelines into high-level summaries while omitting stopping criteria, validation-vs-test isolation, dataset versions, or baseline tuning budgets.
2. **Numeric hallucination & silent drift (`写不准`)**: Inventing plausible defaults (`seed = 42`, `AdamW with lr = 1e-4`, `80/10/10 split`) to make sentences read smoothly, or writing one value in prose (`lr = 1e-3`) and another in the hyperparameter table (`3e-4`).
3. **Non-executable reproduction instructions (`做不着`)**: Omitting software versions, hardware specs, data preprocessing order, or exact CLI flags needed to reproduce reported results.
4. **Silent conflict suppression & boilerplate limitations (`说不住`)**: Hiding contradictions between `config.yaml` and `train.log`, and padding the Limitations subsection with generic "we will evaluate on more datasets in future work" statements.

---

## 2. Closed-Loop Verification Architecture

`methods-experiments-writer` replaces template generation with a deterministic 5-stage pipeline:

```
Raw Case Artifacts (/input/case.json, task.md, code, configs, logs, PDFs, JATS XML, material.json, protocols)
        │
        ▼  Stage 1: Bootstrap & Early Honest Checkpoint (case_bootstrap.py)
  manifest.json  +  initial partial /app/output/result.json
        │
        ▼  Stage 2: Polymorphic Fact & Conflict Extraction (extract_artifacts.py)
  extracted_facts.json (file:line / #id / page:null ledger)  +  conflicts_and_gaps.json
        │
        ▼  Stage 3: 6-Pillar Scaffold & Incremental Section Patching (init_section_scaffold.py + patch_draft.py)
  methods_experiments_draft.json (prose_sections + 6 structured pillars + inquiry items)
        │
        ▼  Stage 4: 8-Axis HARD/SOFT Deterministic Auditor (audit_methods_experiments.py)
  audit_report.json + audit_report.md ──(if HARD findings > 0: 1-turn targeted patch)──┐
        │ (0 HARD errors; SOFT warnings non-blocking)                                  │
        ◄──────────────────────────────────────────────────────────────────────────────┘
        ▼  Stage 5: Non-Blocking Multi-Format Export & Preview Rendering (export_sections.py)
  /app/output/{methods_and_experiments.[md|tex|docx], *_preview.[pdf|png],
               parameter_provenance_table.[md|csv], reproducibility_checklist.md,
               gap_inquiry_checklist.md, audit_report.md, fact_traceability_ledger.json,
               mirrored requested filenames, compact (< 60 KB) result.json}
```

---

## 3. Eight Deterministic Audit Axes

| Axis | Guarantee |
| --- | --- |
| `SIX_PILLAR_COMPLETENESS` | All 6 pillars (`method_steps`, `experimental_setup`, `parameter_table`, `datasets_or_materials`, `baselines_and_controls`, `reproducibility_and_limitations`) + prose sections are populated. |
| `ZERO_FABRICATED_PARAMETERS_AND_PROVENANCE` | Every parameter, dataset metric, hardware spec, software version, and seed either maps to an extracted source artifact (`fact_id` / valid `source_file:line`) or carries explicit `author_confirmation_required` / `[AUTHOR_CONFIRM: ...]`. |
| `PROSE_TO_TABLE_NUMERIC_ALIGNMENT` | Hyperparameters, split ratios, seed counts, and physical conditions mentioned in `prose_sections` agree with `parameter_table` and `datasets_or_materials` under scientific numeric equivalence. |
| `METHOD_STEP_EXECUTABILITY` | Every step in `method_steps` explicitly specifies `inputs`, `operation`, `outputs`, and `criterion_or_check`, with `source_refs`. |
| `REGIME_ISOLATION_TRAIN_VAL_TEST` | Training/preparation, validation/calibration, and testing/evaluation regimes have distinct scopes, procedures, and an explicit `isolation_guarantee`. |
| `CROSS_ARTIFACT_CONFLICT_DISCLOSURE` | Every unresolved conflict in `conflicts_and_gaps.json` (`requires_author_confirmation: true`) is disclosed in `author_inquiry_items` rather than silently suppressed. |
| `BASELINE_PARITY_AND_STATISTICAL_RIGOR` | Every baseline specifies `version_or_source`, `budget_parity_status`, `evaluation_metrics`, and `statistical_aggregation` (or flags `unverified_requires_confirm` with an inquiry item). |
| `CONCRETE_FAILURE_LIMITATIONS` | Rejects generic future-work boilerplate (via `references/limitation_antipatterns.json`) and enforces concrete failure scenarios, boundary conditions, and mitigations. |
