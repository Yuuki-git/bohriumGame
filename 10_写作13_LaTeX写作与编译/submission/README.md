# LaTeX Writing and Compilation Harbor Skill (`latex-writing-compilation`)

A deterministic, self-contained Harbor Skill for academic **LaTeX Writing, Multi-File Debugging, Template Migration, Convergent Compilation, and Reproducible Delivery** (`ARMI:2611.000029v5` — Challenge 10: *写作13｜LaTeX 写作与编译*).

---

## 1. Design Philosophy: Crushing the Four Core Pain Points

| Core Challenge | Engineering Solution in `latex-writing-compilation` |
| --- | --- |
| **1. 编译得通** (Convergent Build & Multi-Error Diagnosis) | `inspect_project.py` builds the full `\input`/`\include`/`\subfile` DAG, probes `.cls`/`.sty`/`.bst` via batched `kpsewhich`, and auto-selects `pdflatex` vs `xelatex` vs `lualatex` and `bibtex` vs `biber`. `diagnose_latex.py` parses the **entire** TeX `.log` file stack (`(./sections/sub.tex ... )` with inner-paren protection + `file:line: error`) and `.blg`, classifying all issues into `E01`–`E14` and separating primary root causes from TeX cascade noise. |
| **2. 改得对** (Semantic Fidelity & Anti-Destructive Guard) | `audit_latex.py` enforces 8 deterministic axes: zero `??`/`[?]` in `.log` AND extracted PDF text, `hyperref`-before-`cleveref`, zero option clashes, no nested `align`-in-`equation`, `\caption` **before** `\label` in floats, tabular column-span parity (including `\multicolumn`), target `\documentclass` & mandatory `.cls` macro checks, and an **Anti-Destructive Fact Conservation Guard** anchored to immutable `original_snapshot/`. |
| **3. 交得可用** (Clean Modular Source + PDF + PNG Previews) | `compile_latex.py` compiles inside an isolated `build_stage/` mirror so `/app/work/project/` and exported `/app/output/latex_src/` remain 100% clean UTF-8 source trees with zero `.aux`/`.fls` clutter, while rendering real `previews/page_01.png`... images via `pymupdf` (with `pdftoppm` fallback). |
| **4. 复现得了** (One-Command Reproducibility) | Automatically generates `build_manifest.json` (engine/bib versions, loaded package versions, pass timings, SHA-256 checksums), `BUILD_REPRODUCIBILITY.md`, `Makefile`, `build.sh`, and unified-diff `latex_change_log.md`. |

---

## 2. Directory Structure

```text
submission/
├── SKILL.md                                 # 6-stage DeepSeek Harness agent playbook
├── README.md                                # Architecture, CLI reference, limits & reuse guide
├── scripts/
│   ├── common.py                            # Safe UTF-8 I/O, comment-aware scanner, toolchain/font probe, contract helper
│   ├── case_bootstrap.py                    # Stage 1: snapshot /input, stage project/, write early partial result.json
│   ├── inspect_project.py                   # Stage 2: DAG builder, engine/bib selector, static AST hazard scanner, invariants
│   ├── diagnose_latex.py                    # Full TeX file-stack .log/.blg/.fls parser & primary-vs-cascade classifier
│   ├── compile_latex.py                     # Isolated-stage multi-pass compiler, PDF text inspector & PNG preview renderer
│   ├── audit_latex.py                       # 8-axis deterministic --strict auditor & anti-destructive fact guard
│   ├── export_latex.py                      # Clean deliverable packager & output_contract-preserving result.json writer
│   └── latex_workflow.py                    # Unified CLI entrypoint (prepare | inspect | compile | diagnose | audit | export)
├── references/
│   ├── error_catalog_and_fixes.md           # E01-E14 root-cause catalog & canonical LaTeX fixes
│   ├── package_load_order_rules.md          # Package load-order constraints, option clash resolution & CJK engines
│   ├── math_and_table_standards.md          # AMS math rules, float caption/label order, booktabs & wide-table remedies
│   ├── template_migration_guide.md          # Custom .cls migration checklist & fact conservation rules
│   └── methodology.md                       # Formal convergence, file-stack parsing & 8-axis verification methodology
├── schemas/
│   ├── project_inspection.schema.json       # JSON Schema for project_inspection.json
│   ├── build_manifest.schema.json           # JSON Schema for build_manifest.json
│   ├── audit_report.schema.json             # JSON Schema for audit_report.json
│   └── result_contract.schema.json          # JSON Schema for Harbor /app/output/result.json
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

- **Python**: Python `>= 3.10` (standard library only required for core parsing/compilation; `pymupdf` or `pypdf` recommended for compiled PDF text & PNG rendering).
- **TeX Distribution**: TeX Live (`pdflatex`, `xelatex`, `lualatex`, `bibtex`, `biber`, `kpsewhich`) and `fc-list` / `pdftoppm`.
- **Graceful Degradation**: If invoked in an environment without TeX binaries (or with `--simulate-no-compiler`), all scripts execute static AST hazard analysis and emit honest `compiler_unavailable` / `blocked` status without crashing or fabricating outputs.

---

## 4. Unified CLI Usage

```bash
# 1. Stage /input -> /app/work, write early checkpoint, inspect DAG, and run baseline compile
python3 scripts/latex_workflow.py prepare --input-dir /input --work-dir /app/work --output-dir /app/output --baseline-compile

# 2. Re-inspect DAG and static hazards at any point
python3 scripts/latex_workflow.py inspect --work-dir /app/work

# 3. Run convergent multi-pass compilation + PDF text scan + PNG page rendering
python3 scripts/latex_workflow.py compile --work-dir /app/work --engine auto --bib-tool auto

# 4. Inspect full primary vs cascade root-cause diagnostics across subfiles
python3 scripts/latex_workflow.py diagnose --work-dir /app/work

# 5. Run the 8-axis strict audit gate
python3 scripts/latex_workflow.py audit --work-dir /app/work --strict

# 6. Export clean latex_src/, compiled PDF, PNG previews, Makefile/build.sh, and result.json
python3 scripts/latex_workflow.py export --work-dir /app/work --output-dir /app/output --input-dir /input --strict
```

---

## 5. Scope, Limitations & Failure Disposition

- **Security**: `compile_latex.py` always passes `-no-shell-escape` to prevent arbitrary shell execution from untrusted `.tex` macros. Packages requiring `-shell-escape` (e.g., `minted` external `pygmentize`) should use `listings` or pre-generated `.tex` snippets.
- **Missing Proprietary `.cls` / `.sty`**: Reported as `E01_MISSING_CLASS_OR_STY` and exported with `status: "blocked"` rather than silently substituting `article.cls`.
- **Self-Check Checklist before Submission**:
  1. `audit --strict` reports `overall_passed=True (8/8 axes)`.
  2. `output/latex_src/` contains zero `.aux`/`.log`/`.fls` files.
  3. `output/previews/page_01.png`... exist and visually show intact equations, tables, and references.
  4. `output/result.json` preserves `case_id` and all `output_contract` keys.
