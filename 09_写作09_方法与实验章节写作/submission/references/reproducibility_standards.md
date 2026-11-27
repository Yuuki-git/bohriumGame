# Domain-Specific Reproducibility & Completeness Standards

This reference defines the mandatory and recommended factual slots across the four scientific domain profiles recognized by `methods-experiments-writer`:
1. `computational_ml` — Machine learning, deep learning, bioinformatics pipelines, data science, NLP/CV/scientific AI.
2. `wet_lab_experimental` — Chemistry, materials synthesis, biology/biomedicine assays, physical characterization protocols.
3. `simulation_modeling` — Molecular dynamics, DFT/ab initio calculations, finite-element PDE solvers, Monte Carlo simulations.
4. `hybrid` — Combined wet-lab synthesis/measurement and computational modeling or ML analysis.

---

## 1. Six Canonical Pillars (Universal Requirement)

Every Methods & Experiments deliverable must explicitly cover all six pillars without silent omissions:

1. **Ordered Executable Method Steps (`method_steps`)**
   - Multi-step procedures must NEVER be collapsed into a single narrative sentence.
   - Each step requires four explicit components:
     - `inputs`: Data tensors, raw files, precursor reagents, or prior-step outputs with shapes/quantities.
     - `operation`: Exact mathematical transformation, algorithm, command, or physical procedure.
     - `outputs`: Resulting artifact, checkpoint, filtered dataset, or intermediate sample.
     - `criterion_or_check`: Convergence threshold, stopping rule, quality-control gate, or physical endpoint (e.g., validation loss patience = 5 epochs, pH = 7.4 ± 0.05, residual < 1e-6).

2. **Isolated Experimental Setup (`experimental_setup`)**
   - Strictly separate three operational regimes so conditions never bleed across stages:
     - `training_or_preparation_regime`: Model fitting, sample synthesis, or system equilibration.
     - `validation_or_calibration_regime`: Hyperparameter selection, early stopping, or instrument calibration.
     - `testing_or_evaluation_regime`: Held-out final evaluation, blind assay measurement, or production trajectory sampling (`isolation_guarantee` must state how leakage is prevented).
   - Explicitly document compute/instrument hardware, OS/driver environment, software/reagent versions, random seeds, and independent repeat count.

3. **Parameter & Provenance Table (`parameter_table`)**
   - Every key parameter must list: `name`, `symbol`, `value`, `unit` (`dimensionless` or `-` when unitless), `target_scope` (which module/step/baseline it governs), and `source_locator` (`file:line`, `file#key.path`, or `[AUTHOR_CONFIRM: ...]`).
   - Every concrete number mentioned in prose MUST numerically match its corresponding row in `parameter_table` (under scientific equivalence, e.g., `1e-4 == 0.0001 == 10^{-4}`).

4. **Datasets or Materials (`datasets_or_materials`)**
   - For computational work: dataset name, exact version/release/checksum, sample counts, preprocessing/filtering rules, train/val/test split counts or ratios, split method + random seed, and subset roles.
   - For wet-lab work: material/reagent/cell-line/specimen name, supplier + catalog/lot/purity grade, sample size (`n` biological vs technical replicates), pretreatment, group allocation method (randomization/blinding), and group roles.

5. **Controlled Baselines & Comparisons (`baselines_and_controls`)**
   - Every baseline or control group requires: `name`, `version_or_source` (commit/package version, citation, or negative/positive control definition), `budget_parity_status` (`matched_budget`, `cited_reported`, `control_condition`, or `unverified_requires_confirm`), `comparison_protocol`, `evaluation_metrics`, and `statistical_aggregation` (e.g., mean ± SD across 3 seeds, paired Wilcoxon test).

6. **Reproducibility Checklist & Concrete Failure Limitations (`reproducibility_and_limitations`)**
   - Actionable reproduction checklist: code/protocol version, environment setup, data/material acquisition, grounded CLI commands or step sequence, and expected intermediate/final outputs.
   - Concrete failure-scenario limitations: specific input regimes, scale thresholds, distributional shifts, or physical/compute boundary conditions where the method degrades or fails — NEVER generic "future work on more datasets" filler.

---

## 2. Mandatory Reproducibility Slots by Domain Profile

When any mandatory slot below cannot be found in the input files, `extract_artifacts.py` emits a structured gap in `conflicts_and_gaps.json`. The author/agent MUST surface it via `author_inquiry_items` and `[AUTHOR_CONFIRM: ...]` rather than inventing a plausible default.

| Slot Key | `computational_ml` | `wet_lab_experimental` | `simulation_modeling` |
| --- | --- | --- | --- |
| `random_seed` | Mandatory (exact seed(s) for split & training; NEVER invent `42`) | Optional unless randomized group assignment is claimed | Mandatory for stochastic thermostats / Monte Carlo |
| `repeat_runs` | Mandatory (number of independent runs / folds + aggregation) | Mandatory (`n` biological & technical replicates + error bar type) | Mandatory (independent trajectories / sampling blocks) |
| `dataset_or_material_version` | Mandatory (release tag, URL/DOI, or snapshot date) | Mandatory (reagent purity/grade, supplier, lot/catalog) | Mandatory (force-field / pseudopotential / structure ID) |
| `split_or_group_protocol` | Mandatory (train/val/test counts or ratios + leakage guard) | Mandatory (treatment vs vehicle/blank/positive control groups) | Mandatory (equilibration window vs production window) |
| `hardware_or_instrument_model` | Mandatory (GPU/CPU model, count, VRAM) | Mandatory (instrument manufacturer & model for key assays) | Mandatory (CPU/GPU node architecture & precision) |
| `software_or_protocol_version` | Mandatory (Python, deep learning framework, CUDA/key libs) | Mandatory (analysis software version or standard protocol ID) | Mandatory (solver package version & compiler/precision) |
| `baseline_budget_parity` | Mandatory (tuning budget, epochs, data parity vs baselines) | Mandatory (identical incubation/measurement conditions across controls) | Mandatory (matched timestep, cutoff, or convergence tolerance) |
