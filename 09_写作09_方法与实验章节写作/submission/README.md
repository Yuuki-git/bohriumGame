# Methods & Experiments Section Writer (`methods-experiments-writer`)

A source-grounded, deterministically verified Harbor Skill for **Challenge 09: Writing the Methods and Experiments Sections (写作09｜方法与实验章节写作)**.

Rather than filling generic prose templates or inventing plausible hyperparameter defaults (`seed = 42`, `lr = 1e-4`), `methods-experiments-writer` extracts verifiable evidence from polymorphic scientific artifacts, reconciles cross-file contradictions under runtime precedence, supports incremental section-level patching (preventing 16,384-token truncation), runs an **8-axis HARD/SOFT deterministic auditor**, and performs **non-blocking multi-format export** (`.md`, `.tex`, `.docx` + rendered `.pdf`/`.png` previews, parameter provenance tables, reproducibility checklists, `audit_report.md`, and compact `< 60 KB` contract-valid `result.json`).

---

## 1. Alignment to Challenge 09 Four Core Pillars & Base-Agent Failure Modes

| Core Pillar (`REQUIREMENTS.md`) | Base-Agent Failure Modes Countered | Deterministic Mechanisms in This Skill |
| --- | --- | --- |
| **写得全 (Completeness)** | Collapses multi-step workflows into brief summaries; drops validation/test splits, dataset versions, baseline tuning budgets, or `output_contract` fields (or leaks `"string"`/`"array"`/`null` placeholders). | 6-pillar schema + `SIX_PILLAR_COMPLETENESS` & `BASELINE_PARITY_AND_STATISTICAL_RIGOR` checks + `preserve_output_contract` (flat dicts, `required*` lists, JSON Schema, `--contract-values`, requested filename mirroring). |
| **写得准 (Accuracy & Provenance)** | Invents plausible defaults (`seed=42`, `NVIDIA A100`, `80/10/10`) for prose fluency; drifts between prose (`lr=1e-3`) and tables (`3e-4`); fabricates `p.1` on XML/JSON inputs. | AST/config/log/JATS/PDF extractors with `page: null` + honest `location_type` on non-PDF sources; `ZERO_FABRICATED_PARAMETERS_AND_PROVENANCE` & `PROSE_TO_TABLE_NUMERIC_ALIGNMENT` with scientific equivalence (`1e-4 == 0.0001 == 10^{-4}`). |
| **做得着 (Executability & Reproducibility)** | Omits step inputs/outputs/stopping criteria, mixes training and test evaluation procedures, or drops pinned library versions and CLI flags. | `METHOD_STEP_EXECUTABILITY` (required `inputs`/`operation`/`outputs`/`criterion_or_check`/`source_refs`), `REGIME_ISOLATION_TRAIN_VAL_TEST` (leakage detector), and `reproducibility_checklist.md`. |
| **说得住 (Conflict Transparency & Concrete Boundaries)** | Silently picks one number when `config.yaml` and `run.log` conflict; writes empty boilerplate limitations ("test on more datasets in future work"). | Runtime authority precedence (`execution_log > cli_script > config_file > code_default > prose_note`), `CROSS_ARTIFACT_CONFLICT_DISCLOSURE`, `CONCRETE_FAILURE_LIMITATIONS` (`limitation_antipatterns.json`), and `gap_inquiry_checklist.md`. |

---

## 2. Five Rubric Dimensions Coverage & Honest Boundaries

| Rubric Dimension | Concrete Capabilities Delivered | Honest Capability Boundaries |
| --- | --- | --- |
| **实际效果 (40分)** | End-to-end 6-pillar manuscripts (`.md`/`.tex`/`.docx`), real PDF/PNG visual previews, prose-table numeric sync, traceable `fact_traceability_ledger.json`, zero-null / zero-placeholder `result.json` (`< 60 KB`). | Values computed purely dynamically at runtime without being logged cannot be statically inferred by AST; they are explicitly marked `[AUTHOR_CONFIRM: ...]` rather than guessed. |
| **使用增益 (25分)** | Incremental per-section `patch` CLI (`--section`, `--patch-file`, `--text-file`, `--upsert-id`) eliminates monolithic JSON rewrites under DeepSeek's 16,384-token per-turn budget; prioritized HARD/SOFT `audit_report.md` supports 1-turn targeted repair. | Comparative quality/efficiency gains over a base agent are measured solely by the official evaluation harness on fixed cases; no benchmark scores or formal case outputs are fabricated here. |
| **创新增益 (15分)** | Polymorphic input ingestion (Python AST, shell CLI, YAML/JSON/TOML/INI/.env, CSV/TSV/JSONL, multi-PDF, JATS `.xml`/`.nxml`, `material.json`, `corpus-manifest.json`, DOCX/HTML/TeX/MD, inline `case.json`) coupled with scientific unit/notation equivalence and runtime-precedence conflict detection. | Heuristic regex extractors for narrative protocols complement, rather than replace, author verification of complex mathematical derivations or bespoke instrument calibration curves. |
| **可靠体验 (10分)** | Turn-1 `prepare` writes an early `partial` checkpoint; `audit` separates HARD (`CRITICAL`/`ERROR`) defects from non-blocking SOFT (`WARNING`) advisories; `export` is strictly **non-blocking** and always delivers files + honest `status`, `uncertainty`, and `manual_review_items`. Corrupted configs or unreadable files are logged without crashing. | Image-only scanned PDFs without embedded text require external OCR before text extraction; empty or damaged PDFs are surfaced cleanly in `gap_inquiry_checklist.md`. |
| **生态贡献 (10分)** | Self-contained, cross-platform UTF-8 text bundle with JSON Schemas, reconciliation rules, bilingual limitation antipatterns, reusable CLI scripts, and clearly labeled illustrative examples (`examples/`). | Examples in `examples/` are synthetic toy demonstrations only (`[ILLUSTRATIVE EXAMPLE ONLY — NOT A FORMAL CASE OUTPUT]`). |

---

## 3. Repository Structure

```text
.
├── SKILL.md                                     # Lean V3 DeepSeek Harness playbook (<= 125 lines, <= 10 KB)
├── README.md                                    # Rubric-aligned documentation & capability boundaries
├── scripts/
│   ├── common.py                                # Scientific equivalence, output_contract preservation, filename mirroring
│   ├── case_bootstrap.py                        # Polymorphic inventory, domain/lang/format detection, partial checkpoint
│   ├── extract_artifacts.py                     # Multi-PDF, JATS XML, material.json, AST/config/log/inline extractor
│   ├── init_section_scaffold.py                 # 6-pillar draft JSON scaffold initializer
│   ├── patch_draft.py                           # Incremental per-section / per-field / --upsert-id patch CLI
│   ├── audit_methods_experiments.py             # 8-axis HARD/SOFT deterministic auditor + audit_report.md renderer
│   ├── export_sections.py                       # Non-blocking MD/LaTeX/DOCX + PDF/PNG previews + compact result.json
│   └── methods_workflow.py                      # Unified CLI (prepare | patch | audit | export | extract | scaffold)
├── schemas/
│   ├── methods_experiments_draft.schema.json    # Canonical 6-pillar draft JSON Schema
│   ├── audit_report.schema.json                 # 8-axis HARD/SOFT audit report JSON Schema
│   └── result_contract.schema.json              # Harbor result.json contract JSON Schema
├── references/
│   ├── reproducibility_standards.md             # ML, wet-lab, simulation & hybrid mandatory slots
│   ├── parameter_reconciliation_rules.md        # Runtime authority tiers & scientific equivalence rules
│   ├── limitation_antipatterns.json             # Bilingual boilerplate limitation filter & boundary markers
│   ├── edge_cases.md                            # Corrupted inputs, non-PDF locators, wet-lab & CJK handling
│   └── methodology.md                           # Closed-loop verification architecture
└── examples/                                    # Illustrative toy inputs & outputs (explicitly marked non-formal)
```

---

## 4. Dependencies & Runtime Compatibility

- **Python**: Python `>= 3.11` (stdlib `ast`, `tomllib`, `configparser`, `csv`, `html.parser`, `xml.etree.ElementTree`, `json`, `re`, `pathlib`).
- **Optional Python libraries** (auto-probed at runtime with graceful fallbacks):
  - `PyYAML` (`yaml`): Structured `.yaml`/`.yml` parsing (line key-value fallback if absent).
  - `PyMuPDF` (`pymupdf`) / `pypdf`: Multi-PDF extraction (preserving true integer page numbers) and HTML-to-PDF/PNG visual preview rendering.
  - `python-docx` (`docx`): Native editable `.docx` generation with academic three-line tables (`三线表`) and East-Asian font support.
- **Optional external renderers** (auto-detected): `xelatex`, `pdflatex`, `soffice` / `libreoffice`.
- **Cross-platform guarantee**: Runs cleanly on Linux and Windows with `sys.dont_write_bytecode = True`, atomic UTF-8 writes, and zero hardcoded paths.

---

## 5. Quick Start & Operational Invocation Flow

### Step 1: Bootstrap, Polymorphic Extraction & Scaffold (`prepare`)
```bash
python3 -B scripts/methods_workflow.py prepare \
  --input-dir /input --work-dir /app/work --output-dir /app/output
```
Produces `/app/work/{manifest,extracted_facts,conflicts_and_gaps,methods_experiments_draft}.json` and saves an immediate honest `partial` `/app/output/result.json`.

### Step 2: Incremental Per-Section Authoring (`patch`)
Update one subsection or item at a time instead of rewriting the full draft JSON:
```bash
python3 -B scripts/methods_workflow.py patch \
  --work-dir /app/work --section method_steps --patch-file /app/work/steps.json
python3 -B scripts/methods_workflow.py patch \
  --work-dir /app/work --section prose_sections.methods_overview_and_steps --text-file /app/work/sec1.md
python3 -B scripts/methods_workflow.py patch \
  --work-dir /app/work --section parameter_table --upsert-id P01 --json '{"notes":"Synced with CONF_001"}'
```

### Step 3: Prioritized HARD/SOFT Verification (`audit`)
```bash
python3 -B scripts/methods_workflow.py audit --work-dir /app/work
```
Writes `/app/work/audit_report.json` and `/app/work/audit_report.md`, separating HARD (`CRITICAL`/`ERROR`) defects from non-blocking SOFT (`WARNING`) advisories across all 4 pillars (`写得全`, `写得准`, `做得着`, `说得住`).

### Step 4: Non-Blocking Export & Visual Previews (`export`)
```bash
python3 -B scripts/methods_workflow.py export \
  --input-dir /input --work-dir /app/work --output-dir /app/output \
  --contract-values /app/work/contract_values.json
```
Always writes real deliverables (`.md`/`.tex`/`.docx`, real `.pdf`/`.png` previews, `parameter_provenance_table.{md,csv}`, `reproducibility_checklist.md`, `gap_inquiry_checklist.md`, `audit_report.md`, `fact_traceability_ledger.json`, mirrored filenames from `case.json`/`task.md`, and compact `< 60 KB` `result.json`).

---

## 6. Self-Verification Checklist
1. Confirm `/app/output/audit_report.md` shows `0` HARD (`CRITICAL`/`ERROR`) findings (or inspect remaining honest items under `manual_review_items` if input materials had irreconcilable gaps).
2. Confirm `/app/output/result.json` is `< 60 KB`, preserves `case_id` and every `output_contract` key with zero leaked schema placeholders or `null` values, and reports an honest `status`.
3. Confirm `/app/output/gap_inquiry_checklist.md` lists every unresolved `[AUTHOR_CONFIRM: ...]` item, and visually inspect `*_preview_page1.png` whenever `.docx` or `.tex` is generated.
