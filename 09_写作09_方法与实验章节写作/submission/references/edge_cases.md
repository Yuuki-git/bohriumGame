# Edge Cases & Exception Handling Playbook

`methods-experiments-writer` is engineered to handle heterogeneous, incomplete, conflicting, or partially corrupted scientific inputs gracefully without crashing or inventing missing facts.

---

## 1. Wet-Lab / Materials / Clinical Protocols (Zero Code or Config Files)

- **Detection**: `case_bootstrap.py` classifies cases lacking `.py`/`.sh` training scripts and containing reagent/assay/synthesis markers (`mM`, `mol/L`, `°C`, `℃`, `rpm`, `centrifuge`, `incubation`, `煅烧`, `离心`, `孵育`, `试剂`, `对照组`) as `wet_lab_experimental`.
- **Adaptation**:
  - `extract_artifacts.py` activates regex extractors for concentrations, temperatures, durations, pH, centrifugation speeds, sample replicates (`n = ...`), reagent grades/lots, and instrument names across `.md`, `.txt`, `.docx`, `.pdf`, and `.csv` protocols.
  - `experimental_setup` maps `training_or_preparation_regime` -> sample synthesis/preparation, `validation_or_calibration_regime` -> instrument calibration / pilot titration / quality control, and `testing_or_evaluation_regime` -> characterization / blind assay measurement.
  - Missing instrument manufacturer/model, reagent lot/purity, or biological vs technical replicate distinction triggers targeted wet-lab `author_inquiry_items` rather than ML seed prompts.

---

## 2. Missing Configuration Files or Incomplete Logs

- **Scenario**: Only a draft note or partial code script exists; no `config.yaml`, `requirements.txt`, or training log is supplied.
- **Handling**:
  - Extract every verifiable fact present in the supplied script/notes.
  - Populate missing mandatory slots (`random_seed`, `dataset_version`, `hardware`, `software_versions`, `baseline_budget_parity`) with explicit `[AUTHOR_CONFIRM: <specific question>]` markers and `status: "author_confirmation_required"`.
  - Set `result.json` status to `"completed_with_author_confirmations"` (when all deliverables are generated and verified with explicit author inquiry tags) — NEVER invent `seed=42`, `PyTorch 2.0`, `NVIDIA V100`, or `80/10/10` splits.

---

## 3. Conflicting Artifacts (`config.yaml` vs `train.py` vs `run.log` vs `README.md`)

- **Scenario**: `train.py` defines `--batch-size` default `32` and `--lr` `1e-4`; `config.yaml` specifies `batch_size: 64` and `lr: 0.0001`; `run_train.log` prints `batch_size=64, lr=3e-4`.
- **Handling**:
  - `1e-4` and `0.0001` are reconciled as scientifically identical (`0.0001`).
  - `batch_size`: `64` (`config.yaml` + `run_train.log`) overrides `train.py` CLI default `32`; recorded in `conflicts_and_gaps.json` with runtime precedence explanation.
  - `lr`: `run_train.log` (`3e-4`) contradicts `config.yaml` (`0.0001`) without an explicit CLI script explaining the override. Flagged as a **high-severity conflict** (`requires_author_confirmation: true`). Both values and their exact locators are disclosed in `parameter_table` notes and `gap_inquiry_checklist.md`.

---

## 4. Corrupted, Binary, or Unreadable Input Files

- **Scenario**: Truncated PDF, malformed YAML/JSON, non-UTF-8 encoding (`GB18030`/`Latin-1`), or permission-restricted file.
- **Handling**:
  - `common.read_text_resilient()` tries UTF-8 (with BOM) first, then `gb18030` and `latin-1`, recording encoding fallback metadata.
  - Malformed YAML/JSON files fall back to line-oriented key-value regex extraction while logging a `corrupted_or_unreadable_input` warning in `conflicts_and_gaps.json` and `author_inquiry_items`.
  - Unreadable PDFs fall back from `pymupdf` to `pypdf`, and if encrypted/damaged, record an explicit unreadable-artifact gap in `result.json` without aborting the workflow.

---

## 5. Bilingual / Chinese Manuscripts & Deliverable Formats (`.md`, `.tex`, `.docx`)

- **Language matching**: Follow `case.json` (`language` / `output_contract`) or `task.md` instructions (`zh`, `en`, or `bilingual`). Preserve standard English identifiers for code paths, CLI flags, package names, and model acronyms inside Chinese prose, and format Chinese parameter/dataset tables cleanly in three-line academic style (`三线表`).
- **Office / LaTeX visual previews**: Whenever `.docx` or `.tex` output is requested, `export_sections.py` automatically compiles/renders real `.pdf` and `.png` preview files (`*_preview.pdf`, `*_preview_page1.png`) alongside the editable document and registers them under `deliverables[].preview_paths` in `result.json`.

---

## 6. Polymorphic Non-PDF Sources (JATS XML, `material.json`, `corpus-manifest.json`, HTML, Inline `case.json`)

- **Zero Page Fabrication**: Only real PDF pages emit integer `page` values (`location_type: "pdf_page"`). JATS `.xml`/`.nxml` files preserve `paragraph_id`, `<sub>`/`<sup>`/`<inline-formula>`, `<table-wrap>`, and `<fig>` captions with `page: null` and `location_type: "jats_paragraph_id"` / `"jats_table"` / `"jats_figure_caption"`. Similarly, `material.json`, `corpus-manifest.json`, `.html`, `.docx`, `.tex`, `.md`, and inline `case.json` payloads emit `page: null` and honest `location_type` — NEVER inventing `p.1`.
- **Non-Blocking Export & Contract Fidelity**: Even if partial materials leave hard audit errors or missing parameters, `export` always writes valid deliverables, `audit_report.md`, and a compact `< 60 KB` `result.json` with zero leaked schema type placeholders (`"string"`, `"array"`) or `null` values, using semantic auto-mapping plus optional `--contract-values <json_file>`.
