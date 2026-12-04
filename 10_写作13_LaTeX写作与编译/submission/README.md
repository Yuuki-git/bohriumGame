# LaTeX Writing and Compilation Harbor Skill (`latex-writing-compilation` V2)

A deterministic, self-contained Harbor Skill for academic **LaTeX Writing, Multi-File Debugging, Linux CJK Font Discovery & Fallback, Safe Pre-Flight Auto-Fixing, Template Migration, Convergent Compilation, PyMuPDF Visual/Geometric QA, and Reproducible Delivery** (`ARMI:2611.000029v5` — Challenge 10: *写作13｜LaTeX 写作与编译*).

---

## 1. Design Philosophy: Crushing the Four Core Pain Points

| Core Challenge | V2 Engineering Solution in `latex-writing-compilation` |
| --- | --- |
| **1. 编译得通** (Convergent Build, Linux CJK Safety & Multi-Error Diagnosis) | `inspect_project.py` builds the full `\input`/`\include`/`\subfile` DAG, parses `\graphicspath{{...}}`, probes `.cls`/`.sty`/`.bst` via batched `kpsewhich`, probes Linux CJK fonts (`fc-list :lang=zh` + bundled TeX Live Fandol OTFs), and auto-selects `pdflatex`/`xelatex`/`lualatex` and `bibtex`/`biber`. `autofix_latex.py` deterministically repairs mechanical bugs (`\label`-before-`\caption`, `cleveref`-before-`hyperref`, option clashes, unescaped `%`, nested `align`-in-`equation`, unavailable Windows/macOS CJK fonts). `diagnose_latex.py` parses the full TeX `.log` file stack, silent `Missing character` tofu logs, all 3 `Overfull \hbox` forms, and BibTeX/Biber `.blg` (distinguishing BibTeX warning exit-1 from fatal errors). |
| **2. 改得对** (Semantic Fidelity, Visual QA & Anti-Destructive Guard) | `compile_latex.py` runs **PyMuPDF geometric visual QA** on every compiled page (detecting physical page-edge clipping, severe right-margin spillover, blank/sparse pages, and `\ufffd` missing-glyph tofu). `audit_latex.py` enforces 8 deterministic axes including canonical-number fact conservation across `.tex`, `.md`, `.json`, `.csv`, `.docx`, and `.pdf` source materials without false-positive template-migration blockers. |
| **3. 交得可用** (Clean Modular Source + PDF + PNG Previews + Contract Export) | Compiles inside an isolated `build_stage/` mirror with recursive `TEXINPUTS`/`BIBINPUTS`/`BSTINPUTS`, keeping `/app/work/project/` and `/app/output/latex_src/` 100% free of `.aux`/`.fls` clutter. `export_latex.py` supports `--contract-values`, semantic `output_contract` auto-mapping, and requested filename mirroring alongside 150-DPI PNG previews. |
| **4. 复现得了** (One-Command Reproducibility) | Emits `build_manifest.json`, `BUILD_REPRODUCIBILITY.md`, `Makefile`, `build.sh` (with portable `TEXINPUTS`/`BIBINPUTS`/`BSTINPUTS`), `autofix_report.json`, and unified-diff `latex_change_log.md`. |

---

## 2. Directory Structure

```text
submission/
├── SKILL.md                                 # 7-step DeepSeek Harness agent playbook (V2)
├── README.md                                # Architecture, CLI reference, limits & reuse guide
├── scripts/
│   ├── common.py                            # Safe UTF-8 I/O, CJK font discovery, TEXINPUTS env, DOCX/PDF extractors, contract mapper
│   ├── case_bootstrap.py                    # Stage 1: snapshot /input, smart staging, font probe, requested output scanner
│   ├── inspect_project.py                   # Stage 2: DAG, \graphicspath, CJK font checks, fuzzy citekeys, mode-aware invariants
│   ├── autofix_latex.py                     # Stage 2b: deterministic safe pre-flight fixer (F01-F06) with unified-diff logging
│   ├── diagnose_latex.py                    # Full TeX file-stack .log/.blg/.fls + Missing character + PDF QA diagnostics
│   ├── compile_latex.py                     # Isolated-stage convergent multi-pass build (bibtex/biber/makeindex) + PyMuPDF visual QA
│   ├── audit_latex.py                       # 8-axis deterministic --strict auditor & anti-destructive fact guard
│   ├── export_latex.py                      # Clean deliverable packager, filename mirror & contract-first result.json writer
│   └── latex_workflow.py                    # Unified CLI (prepare | inspect | autofix | compile | diagnose | audit | export)
├── references/
│   ├── error_catalog_and_fixes.md           # E01-E14 root-cause catalog & canonical LaTeX fixes
│   ├── package_load_order_rules.md          # Package load-order constraints, option clash resolution & Linux CJK fontset rules
│   ├── math_and_table_standards.md          # AMS math rules, float caption/label order, booktabs & wide-table remedies
│   ├── template_migration_guide.md          # Custom .cls migration checklist & fact conservation rules
│   └── methodology.md                       # Formal convergence, file-stack parsing, visual QA & 8-axis verification methodology
├── schemas/
│   ├── project_inspection.schema.json
│   ├── build_manifest.schema.json
│   ├── audit_report.schema.json
│   └── result_contract.schema.json
└── examples/                                # Pure UTF-8 illustrative interface examples (marked non-formal)
    ├── example_case.json
    ├── example_task.md
    ├── example_main.tex
    ├── example_refs.bib
    ├── example_build_manifest.json
    └── example_result.json
```

---

## 3. Environment Dependencies

- **Python**: Python `>= 3.10` (`pymupdf` recommended for geometric visual QA and PNG preview rendering; `pypdf` + `pdftoppm` fallback; `.docx` extraction uses Python stdlib only).
- **TeX Distribution**: TeX Live (`pdflatex`, `xelatex`, `lualatex`, `bibtex`, `biber`, `makeindex`, `kpsewhich`) and `fc-list` / `pdftoppm`.
- **Graceful Degradation**: Without TeX binaries (or with `--simulate-no-compiler`), all scripts execute static AST hazard analysis and emit honest `compiler_unavailable` / `blocked` status without crashing or fabricating outputs.

---

## 4. Unified CLI Usage

```bash
# 1. Stage /input -> /app/work, probe TeX & CJK fonts, write early checkpoint, inspect DAG (add --baseline-compile only if needed)
python3 -B scripts/latex_workflow.py prepare --input-dir /input --work-dir /app/work --output-dir /app/output

# 2. Apply deterministic safe mechanical & Linux CJK font fixes (with unified-diff log)
python3 -B scripts/latex_workflow.py autofix --work-dir /app/work --input-dir /input

# 3. Re-inspect DAG, \graphicspath, fonts, and static hazards at any point
python3 -B scripts/latex_workflow.py inspect --work-dir /app/work

# 4. Run convergent multi-pass compilation + PyMuPDF geometric layout QA + 150-DPI PNG previews
python3 -B scripts/latex_workflow.py compile --work-dir /app/work --engine auto --bib-tool auto

# 5. Inspect full primary vs cascade root-cause diagnostics across subfiles
python3 -B scripts/latex_workflow.py diagnose --work-dir /app/work

# 6. Run the 8-axis deterministic audit (add --strict for non-zero CI exit on failures)
python3 -B scripts/latex_workflow.py audit --work-dir /app/work --strict

# 7. Export clean latex_src/, PDF, PNG previews, reproducibility files, and contract-complete result.json
python3 -B scripts/latex_workflow.py export --work-dir /app/work --output-dir /app/output --input-dir /input --contract-values /app/work/contract_values.json --strict
```

---

## 5. Scope, Limitations & Failure Disposition

- **Security**: `compile_latex.py` always passes `-no-shell-escape`.
- **Missing Proprietary `.cls` / `.sty`**: Reported as `E01_MISSING_CLASS_OR_STY` and exported with `--allow-partial` (`status: "blocked"`) without downgrading `\documentclass`.
- **Cross-Platform Font Transparency**: Whenever an unavailable Windows/macOS CJK font (`SimSun`, `SimHei`, `fontset=windows`) is substituted with a verified Linux TeX Live font (`FandolSong`, `Noto Serif CJK SC`, `fontset=fandol`), the exact substitution is recorded in `autofix_report.json`, `latex_change_log.md`, `BUILD_REPRODUCIBILITY.md`, and `result.json["uncertainties"]`.
