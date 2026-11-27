---
name: latex-writing-compilation
description: >-
  Deterministic LaTeX academic writing, multi-file project debugging, template
  migration, math/table/citation verification, convergent multi-pass TeX Live
  compilation (pdflatex/xelatex/lualatex + bibtex/biber), full TeX file-stack
  .log/.blg root-cause diagnosis, PDF/PNG preview rendering, anti-destructive
  fact conservation, and reproducible build packaging. Activate whenever a task
  involves .tex/.bib/.cls/.sty authoring, repairing broken LaTeX builds,
  migrating manuscripts or notes into journal/conference/thesis templates,
  resolving cross-references/citations, formatting equations or booktabs tables,
  or delivering verified LaTeX source + compiled PDF + reproducibility recipes.
---

# LaTeX Writing and Compilation Playbook (`latex-writing-compilation`)

You have access to a deterministic LaTeX verification and build suite located relative to this `SKILL.md` directory (`SKILL_DIR`, installed at `/skills/weekly-skill` in Harbor evaluation environments).

**Core Mandate (Four Pillars)**:
1. **编译得通 (Convergent Compilation & Deep Multi-Error Root-Cause Diagnosis)**: Parse the entire `.log` + `.blg` file stack across `\input`/`\include` subfiles—never stop at the first error. Run deterministic multi-pass builds (`engine -> bibtex/biber -> engine -> engine`) until `.aux` hashes stabilize.
2. **改得对 (Fidelity, Mandatory Template Fields & Anti-Destructive Fact Conservation)**: Zero `??` / `[?]` in `.log` or compiled PDF text, valid math/table alignment, `\caption` **before** `\label` inside floats, preserved `\documentclass`, and **zero destructive shortcuts** (never comment out `\input` subfiles, delete equations/tables/citations, or mutate experimental numbers).
3. **交得可用 (Clean Editable Source + Compiled PDF + Rendered PNG Previews)**: Deliver clean UTF-8 modular `.tex`/`.bib`/`.cls`/`.sty` sources free of `.aux`/`.fls` clutter, alongside the compiled `.pdf` and rendered `previews/page_01.png`... images.
4. **复现得了 (Complete Build Reproducibility Recipe)**: Deliver `build_manifest.json`, `BUILD_REPRODUCIBILITY.md`, `Makefile`, `build.sh`, `latex_change_log.md`, `audit_report.json`, and contract-preserving `/app/output/result.json`.

---

## Budget & Execution Discipline (DeepSeek Harness)

- **Hard Runtime Budget**: **64 model requests / 900 seconds / 16384 tokens per response (including reasoning)**.
- **Never edit `/input` directly**: `/input` is read-only ground truth. Do all edits inside `/app/work/project/` and export final artifacts to `/app/output/`.
- **Checkpoint early**: Turn 1 MUST run `prepare` to stage `/input` into `/app/work/project/` + immutable `/app/work/original_snapshot/` and write an immediate honest `status: "partial"` `/app/output/result.json`.
- **Batch edits per file**: Fix all diagnosed root causes across subfiles in 1–2 cohesive passes rather than recompiling after every single-line edit. Keep responses concise so reasoning + tool calls stay well below 16384 tokens.

---

## 6-Stage Operational Workflow

Resolve `SKILL_DIR` dynamically (typically `/skills/weekly-skill` in Harbor, or the directory containing this `SKILL.md`):

### Stage 1 — Turn-1 Bootstrap & Baseline Inspection (`prepare`)

Run immediately on Turn 1:

```bash
python3 /skills/weekly-skill/scripts/latex_workflow.py prepare \
  --input-dir /input \
  --work-dir /app/work \
  --output-dir /app/output \
  --baseline-compile
```

Then read:
- `/input/task.md` and `/input/case.json` (understand exact user instructions, target template, audience, and `output_contract` fields).
- `/app/work/manifest.json` (detected `task_mode`: `fix_broken_latex` | `migrate_to_template` | `author_from_materials` | `hybrid`, plus probed TeX engines and `fc-list` system fonts).
- `/app/work/project_inspection.json` and `/app/work/diagnostics.json` (complete DAG, recommended engine `pdflatex`/`xelatex`/`lualatex`, bib tool `bibtex`/`biber`/`none`, and all primary vs cascade errors).

### Stage 2 —Read Source Files & Reference Rules

Read the actual files in `/app/work/project/` (and `/app/work/materials/` if migrating/authoring). Consult targeted skill references as needed:
- `references/error_catalog_and_fixes.md` — 14 error codes (`E01`–`E14`) and exact remedies.
- `references/package_load_order_rules.md` — `hyperref` before `cleveref`, `PassOptionsToPackage` for option clashes, CJK engine rules.
- `references/math_and_table_standards.md` — `aligned`/`split` inside `equation`, `\caption` BEFORE `\label`, `booktabs` + `\multicolumn` column parity, avoiding extreme `\resizebox`.
- `references/template_migration_guide.md` — Migrating drafts/notes into custom `.cls`/`.sty` templates without dropping mandatory frontmatter or mutating scientific numbers.

### Stage 3 — Modular Authoring, Migration, or Surgical Repair (`/app/work/project/`)

Apply clean UTF-8 edits inside `/app/work/project/`:

1. **Broken Project Repair (`fix_broken_latex`)**:
   - Fix **every primary root-cause error** reported in `/app/work/diagnostics.json` across `main.tex`, `sections/*.tex`, `.sty`, and `.bib`.
   - **Preamble & Packages**: Place `\PassOptionsToPackage{...}{pkg}` before custom `.sty`/`.cls` loads when resolving `Option clash`; load `amsmath,amssymb` -> `graphicx,booktabs` -> `hyperref` -> `cleveref` (never `cleveref` before `hyperref`!). Define missing macros (`\newcommand{\Rset}{\mathbb{R}}`, etc.) cleanly in preamble or project `.sty`.
   - **Math**: Never nest `align`/`gather` inside `equation` (replace inner `align` with `aligned` or `split`, or use standalone `align`). Balance `{...}` and `\left...\right`. Use upright units/operators (`\mathrm{d}`, `\exp`, `\max`, `\,\mathrm{ms}`).
   - **Tables & Floats**: Escape literal `%`, `_`, `&`, `#` (`92.4\%`, `\_`, `\&`, `\#`). Match cell `&` separators (plus `\multicolumn{N}` spans) to declared tabular columns. Always place `\caption{...}` **before** `\label{tab:...}` / `\label{fig:...}`!
   - **Citations & Bibliography**: Reconcile citekey typos between `\cite{...}` and `.bib` entries, fix missing commas/braces in `.bib`, and ensure `\bibliographystyle` + `\bibliography` (or `biblatex` + `\addbibresource` + `\printbibliography`) are complete.
2. **Template Migration / Structured Authoring (`migrate_to_template` / `author_from_materials` / `hybrid`)**:
   - Preserve the target custom `\documentclass{...}` and populate **every mandatory template macro** (`\title`, `\author`, `\affiliation`, `\keywords`, `abstract`, `\maketitle`, etc.).
   - Transfer **100% of scientific numbers, equations, tables, section claims, and citations** from `/app/work/original_snapshot/` without inventing ungrounded statistics or dropping inconvenient rows/equations.

> **STRICT ANTI-DESTRUCTIVE RULE**: NEVER comment out `\input{...}`, delete equations/tables/citations, downgrade a provided custom `.cls` to `article`, or alter experimental numbers to force a green build. `audit --strict` compares `/app/work/project/` directly against `/app/work/baseline_invariants.json` and will reject destructive edits!

### Stage 4 — Convergent Multi-Pass Compilation & Visual/Log Diagnosis (`compile` + `diagnose`)

```bash
python3 /skills/weekly-skill/scripts/latex_workflow.py compile \
  --work-dir /app/work \
  --input-dir /input
```

If `compile` reports remaining issues, run:

```bash
python3 /skills/weekly-skill/scripts/latex_workflow.py diagnose --work-dir /app/work
```

Inspect `/app/work/previews/page_01.png`... (visual check for table clipping, margin overflow, CJK glyph boxes, or broken numbering) and `/app/work/compiled_pdf_text.txt`. Iterate edits -> `compile` until `status=compiled` and `converged=True`.

### Stage 5 — 8-Axis Deterministic Strict Gate (`audit --strict`)

```bash
python3 /skills/weekly-skill/scripts/latex_workflow.py audit \
  --work-dir /app/work \
  --input-dir /input \
  --strict
```

All 8 axes must pass before final completion:
1. `COMPILATION_AND_CONVERGENCE`
2. `ZERO_UNRESOLVED_REFS_AND_CITES`
3. `PACKAGE_ORDER_AND_TEMPLATE_COMPLIANCE`
4. `MATH_AND_ENVIRONMENT_INTEGRITY`
5. `TABLE_AND_LAYOUT_QUALITY`
6. `ANTI_DESTRUCTIVE_FIX_AND_FACT_CONSERVATION`
7. `CLEAN_SOURCE_AND_PREVIEW_DELIVERABLES`
8. `REPRODUCIBILITY_RECIPE_COMPLETENESS`

### Stage 6 — Final Packaging & Contract-Compliant Export (`export`)

```bash
python3 /skills/weekly-skill/scripts/latex_workflow.py export \
  --work-dir /app/work \
  --output-dir /app/output \
  --input-dir /input \
  --strict
```

Verify `/app/output/` contains:
- `latex_src/` (clean modular UTF-8 `.tex`, `.bib`, `.cls`, `.sty` — zero `.aux`/`.log` clutter)
- `<jobname>.pdf` (compiled PDF) + `previews/page_01.png`... (rendered PNG previews)
- `build_manifest.json`, `BUILD_REPRODUCIBILITY.md`, `Makefile`, `build.sh`, `latex_change_log.md`, `audit_report.json`, `build_logs/`
- `result.json` (preserving `case_id` and every field from `/input/case.json` `output_contract`, plus honest `status`, `sources`, `change_records`, `uncertainties`, and `manual_review_items`).

---

## Exception & Degraded-Environment Handling

- **Missing Custom `.cls` / `.sty` (`E01_MISSING_CLASS_OR_STY`)**: Check `kpsewhich` and `/input` subdirectories first. If a proprietary `.cls` was genuinely omitted from `/input`, **do NOT silently overwrite `\documentclass` with `article`**. Fix all static syntax/math/table/bib issues in `latex_src/`, run `export` (without `--strict`), and report `status: "blocked"` with exact missing filename in `uncertainties` and `manual_review_items`.
- **Missing System Fonts (`E04_ENGINE_OR_FONT_MISMATCH`)**: Inspect `manifest.json["toolchain"]["fonts"]["cjk_candidates"]` / `serif_candidates` discovered via `fc-list`. Substitute an installed font (e.g., `FandolSong` / `Noto Serif CJK SC` / `SimSun`) ONLY when the requested font is absent on the host, and document the substitution explicitly in `latex_change_log.md` and `result.json["uncertainties"]`.
- **CJK Engine Mismatch**: Documents using `ctex`, `ctexart`, `xeCJK`, `fontspec`, or raw UTF-8 Chinese require `xelatex` (auto-selected by `inspect_project.py`).
- **Missing Compiler Binary**: If `compiler_available` is `false`, `compile_latex.py` and `export_latex.py` degrade gracefully to static AST verification and emit honest `status: "blocked"` without fabricating PDFs or exit codes.
