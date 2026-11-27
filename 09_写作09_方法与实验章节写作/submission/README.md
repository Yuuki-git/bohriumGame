# Methods & Experiments Section Writer (`methods-experiments-writer`)

A source-grounded, deterministically verified Harbor Skill for **Writing Scientific Methods and Experiments Sections (方法与实验章节写作)**.

Rather than filling generic prose templates or inventing plausible hyperparameter defaults (`seed = 42`, `lr = 1e-4`), this skill extracts verifiable facts directly from research artifacts, detects cross-file contradictions and missing reproducibility fields, enforces an **8-axis deterministic verification gate**, and exports publication-ready manuscripts (`.md`, `.tex`, `.docx` + rendered `.pdf`/`.png` previews), parameter provenance tables, reproducibility checklists, author gap inquiries, and contract-preserving `result.json`.

---

## 1. Repository Structure

```text
.
├── SKILL.md                                     # Operational 5-stage DeepSeek Harness playbook
├── README.md                                    # User, developer, and reuse documentation
├── scripts/
│   ├── common.py                                # Dynamic paths, UTF-8 atomic I/O, scientific numeric equivalence
│   ├── case_bootstrap.py                        # Stage 1: File inventory, domain/lang detection, early partial result.json
│   ├── extract_artifacts.py                     # Stage 2: AST/config/log/env/protocol extractor + conflict & gap engine
│   ├── init_section_scaffold.py                 # Stage 3: 6-pillar draft JSON initializer
│   ├── audit_methods_experiments.py             # Stage 4: 8-axis deterministic --strict gate
│   ├── export_sections.py                       # Stage 5: MD/LaTeX/DOCX + PDF/PNG previews + tables + result.json
│   └── methods_workflow.py                      # Unified CLI (prepare | extract | scaffold | audit | export)
├── schemas/
│   ├── methods_experiments_draft.schema.json    # Canonical 6-pillar draft JSON Schema
│   ├── audit_report.schema.json                 # 8-axis audit report JSON Schema
│   └── result_contract.schema.json              # Harbor result.json contract JSON Schema
├── references/
│   ├── reproducibility_standards.md             # ML, wet-lab, simulation & hybrid mandatory slots
│   ├── parameter_reconciliation_rules.md        # Runtime authority tiers & scientific equivalence rules
│   ├── limitation_antipatterns.json             # Bilingual boilerplate limitation filter & boundary markers
│   ├── edge_cases.md                            # Corrupted inputs, missing configs, wet-lab & CJK handling
│   └── methodology.md                           # Closed-loop verification design
└── examples/                                    # Illustrative toy inputs & outputs (explicitly marked non-formal)
```

---

## 2. Dependencies & Runtime Compatibility

- **Python**: Python `>= 3.11` (uses standard library `ast`, `tomllib`, `configparser`, `csv`, `json`, `re`, `pathlib`).
- **Optional Python libraries** (auto-probed at runtime with graceful fallbacks):
  - `PyYAML` (`yaml`): Structured `.yaml`/`.yml` parsing (falls back to line key-value parser if absent).
  - `PyMuPDF` (`pymupdf`) / `pypdf`: PDF text extraction and multi-page HTML-to-PDF/PNG preview rendering.
  - `python-docx` (`docx`): Native editable `.docx` generation with three-line academic tables (`三线表`) and East-Asian font support.
- **External typesetting tools** (optional, auto-detected): `xelatex`, `pdflatex`, `soffice` / `libreoffice`.
- **Cross-platform guarantee**: Runs cleanly on Linux and Windows with `sys.dont_write_bytecode = True` and zero hardcoded absolute paths.

---

## 3. Quick Start & Complete Invocation Flow

### Step 1: Bootstrap, Extract Facts & Build Scaffold (`prepare`)
```bash
python3 -B scripts/methods_workflow.py prepare \
  --input-dir /input \
  --work-dir /app/work \
  --output-dir /app/output
```
Produces:
- `/app/work/manifest.json`
- `/app/work/extracted_facts.json`
- `/app/work/conflicts_and_gaps.json`
- `/app/work/methods_experiments_draft.json`
- `/app/output/result.json` (`status: "partial"` early checkpoint)

### Step 2: Author `/app/work/methods_experiments_draft.json`
Populate the 6 canonical pillars (`method_steps`, `experimental_setup`, `parameter_table`, `datasets_or_materials`, `baselines_and_controls`, `reproducibility_and_limitations`) and `prose_sections` using grounded `fact_id` and `file:line` locators, retaining `author_inquiry_items` for unresolved conflicts and missing slots.

### Step 3: Run Strict 8-Axis Verification (`audit --strict`)
```bash
python3 -B scripts/methods_workflow.py audit \
  --work-dir /app/work \
  --strict
```
Exits `0` only when all 8 verification axes report zero `ERROR` findings:
1. `SIX_PILLAR_COMPLETENESS`
2. `ZERO_FABRICATED_PARAMETERS_AND_PROVENANCE`
3. `PROSE_TO_TABLE_NUMERIC_ALIGNMENT`
4. `METHOD_STEP_EXECUTABILITY`
5. `REGIME_ISOLATION_TRAIN_VAL_TEST`
6. `CROSS_ARTIFACT_CONFLICT_DISCLOSURE`
7. `BASELINE_PARITY_AND_STATISTICAL_RIGOR`
8. `CONCRETE_FAILURE_LIMITATIONS`

### Step 4: Export Final Deliverables & Previews (`export`)
```bash
python3 -B scripts/methods_workflow.py export \
  --input-dir /input \
  --work-dir /app/work \
  --output-dir /app/output
```
Optional flag `--formats md,tex,docx` exports multiple formats simultaneously, automatically generating real `.pdf` and `.png` visual previews whenever `.tex` or `.docx` is produced.

---

## 4. Scope, Limitations & Failure Handling

- **Applicable scenarios**: Machine learning / computational repositories, wet-lab chemistry / materials / biology protocols, numerical simulation configurations, and hybrid experimental-computational studies in English, Chinese, or bilingual format.
- **Boundary conditions**:
  - Dynamic values computed purely at runtime via complex expressions without logged output cannot be statically resolved by AST; they are flagged for author confirmation unless recorded in `.log`/`.csv` files.
  - Scanned image-only PDFs without embedded text require external OCR prior to text extraction; unreadable or empty PDF pages are explicitly surfaced in `gap_inquiry_checklist.md`.
- **Self-check procedure**: Verify `audit_report.json` shows `"passed": true` and `"error_count": 0`, confirm `gap_inquiry_checklist.md` lists every unresolved `[AUTHOR_CONFIRM: ...]` item, and inspect `*_preview_page1.png` when `.docx` or `.tex` outputs are generated.
