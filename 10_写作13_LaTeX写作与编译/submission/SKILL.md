---
name: latex-writing-compilation
description: >-
  Deterministic LaTeX academic writing, multi-file project debugging, template
  migration, safe mechanical pre-flight autofix, Linux CJK font auto-discovery
  and fallback, math/table/citation verification, convergent multi-pass TeX Live
  compilation (pdflatex/xelatex/lualatex + bibtex/biber/makeindex), full TeX
  file-stack .log/.blg root-cause diagnosis, PyMuPDF geometric PDF layout QA
  and PNG preview rendering, anti-destructive fact conservation, and
  contract-preserving reproducible build packaging. Activate whenever a task
  involves .tex/.bib/.cls/.sty authoring, repairing broken LaTeX builds,
  migrating Markdown/JSON/DOCX/notes into journal/conference/thesis templates,
  resolving cross-references/citations, formatting equations or booktabs tables,
  fixing Linux CJK font/engine errors, or delivering verified LaTeX source +
  compiled PDF + reproducibility recipes.
---

# LaTeX Writing and Compilation Playbook (`latex-writing-compilation` V2)

You have a deterministic LaTeX verification, autofix, compilation, visual QA, and export suite located at `SKILL_DIR` (`/skills/weekly-skill` in Harbor evaluation environments).

**Core Mandate (Four Pillars)**:
1. **编译得通 (Convergent Build & Full File-Stack Diagnosis)**: Parse the entire `.log` + `.blg` file stack across nested `\input`/`\include` subfiles (`TEXINPUTS`/`BIBINPUTS`/`BSTINPUTS` + `\graphicspath` aware), catch silent missing-glyph tofu, and run convergent multi-pass builds (`engine -> bibtex/biber/makeindex -> engine -> engine`) until auxiliary state stabilizes.
2. **改得对 (Fidelity, Mandatory Template Fields & Anti-Destructive Fact Conservation)**: Zero `??`/`[?]` in `.log` or compiled PDF text, clean math/table alignment, `\caption` **before** `\label` inside floats, preserved target `\documentclass`, zero margin clipping/tofu, and **zero destructive shortcuts** (never comment out `\input` subfiles, delete equations/tables/citations, or mutate experimental numbers).
3. **交得可用 (Clean Editable Source + Compiled PDF + Rendered PNG Previews)**: Deliver clean UTF-8 modular `.tex`/`.bib`/`.cls`/`.sty` sources in `latex_src/` with zero `.aux`/`.fls` clutter, mirrored root/requested `.tex`/`.bib`/`.pdf` deliverables, and 150-DPI `previews/page_01.png`... images.
4. **复现得了 (Complete Build Reproducibility & Output Contract)**: Deliver `build_manifest.json`, `BUILD_REPRODUCIBILITY.md`, `Makefile`, `build.sh`, `latex_change_log.md`, `autofix_report.json`, `audit_report.json`, and fully populated `/app/output/result.json` preserving `case_id` and every `/input/case.json` `output_contract` key.

---

## Budget & Execution Discipline (DeepSeek Harness: 6–10 Turns Target)

- **Hard Budget**: **64 requests / 900s / 16384 tokens per response (including reasoning)**.
- **Never edit `/input`**: `/input` is read-only ground truth. Edit ONLY inside `/app/work/project/` and export to `/app/output/`.
- **Checkpoint on Turn 1**: Always run `prepare` first — it stages `/input`, creates immutable `/app/work/original_snapshot/`, probes TeX Live + `fc-list :lang=zh` + bundled Fandol CJK fonts, and writes an early honest `status: "partial"` `/app/output/result.json`.
- **Autofix mechanical bugs first, batch manual edits per file**: Run `autofix` to fix unambiguous mechanical & Linux CJK font traps in <1s, then apply all remaining edits across subfiles in 1–2 cohesive turns before compiling.
- **Anti-Loop Rule**: Never repeat the exact same failed edit or command twice in a row; re-read primary root causes in `diagnostics.json`, pivot strategy, and export verified deliverables with honest `uncertainties` rather than looping.
- **Visual QA Honesty**: Only claim visual/layout QA passed after inspecting `build_manifest.json["pdf_inspection"]["layout_qa"]` and rendered `previews/page_*.png` (otherwise state clearly what was and was not visually checked).

---

## 7-Step Operational Workflow

### Step 1 — Turn-1 Bootstrap, Font Probe & Baseline Diagnosis (`prepare`)

```bash
python3 /skills/weekly-skill/scripts/latex_workflow.py prepare \
  --input-dir /input \
  --work-dir /app/work \
  --output-dir /app/output \
  --baseline-compile
```

Immediately inspect:
- `/input/task.md` and `/input/case.json` (exact deliverables, audience, template requirements, and **every key** in `output_contract`).
- `/app/work/manifest.json` (`task_mode`, `requested_outputs`, installed TeX engines, and `toolchain.fonts.cjk_font_plan` showing verified `recommended_ctex_fontset` / `recommended_cjk_serif`).
- `/app/work/project_inspection.json` and `/app/work/diagnostics.json` (DAG, `\graphicspath`, recommended `engine` & `bib_tool`, fuzzy closest `.bib` key matches, and primary vs cascade diagnostics).

### Step 2 — Deterministic Safe Pre-Flight Auto-Fix (`autofix`)

For broken LaTeX projects or Chinese templates containing Windows/macOS font names, run `autofix` immediately (use `--dry-run` first only if unsure):

```bash
python3 /skills/weekly-skill/scripts/latex_workflow.py autofix \
  --work-dir /app/work \
  --input-dir /input
```

What `autofix` safely repairs (with unified diffs logged in `/app/work/autofix_report.json`):
- **`F01`**: Moves `\label{...}` placed before `\caption{...}` inside floats to immediately after `\caption{...}`.
- **`F02`**: Reorders `\usepackage{cleveref}` immediately after `\usepackage{hyperref}` (+ `\hypersetup`).
- **`F03`**: Resolves package option clashes (e.g. `xcolor`) by prepending `\PassOptionsToPackage{merged}{pkg}` and removing conflicting duplicate options.
- **`F04`**: Escapes raw `%` immediately following digits (`92.4%` -> `92.4\%`) in prose and tables.
- **`F05`**: Converts illegal nested `\begin{align|gather}` inside `\begin{equation}` into `aligned`/`gathered`.
- **`F06`**: Substitutes unavailable Windows/macOS CJK fonts (`SimSun`, `SimHei`, `FangSong`, `KaiTi`, `Microsoft YaHei`, `PingFang SC`, `Songti SC`) and unavailable `ctex` `fontset=windows|mac|ubuntu` with verified installed Linux host fonts (`FandolSong`/`Noto Serif CJK SC`, `fontset=fandol`) and logs every substitution for transparent disclosure in `latex_change_log.md` and `result.json["uncertainties"]`.

### Step 3 — Read Sources & Apply Remaining Surgical Edits (`/app/work/project/`)

Consult targeted references when needed:
- `references/error_catalog_and_fixes.md` (`E01`–`E14` remedies)
- `references/package_load_order_rules.md` (`hyperref` -> `cleveref`, `PassOptionsToPackage`, Linux CJK fontset rules)
- `references/math_and_table_standards.md` (`aligned`, `\caption` before `\label`, `booktabs`, `tabularx` vs `\resizebox`)
- `references/template_migration_guide.md` (migrating `.md`/`.json`/`.docx`/`.csv` into custom `.cls`)

Apply remaining edits cleanly in `/app/work/project/`:
1. **Repair (`fix_broken_latex`)**: Fix remaining undefined macros (`\newcommand`), tabular `&` count mismatches, `.bib` syntax or citekey typos (check fuzzy hints in `diagnostics.json`), missing graphics paths, and wide-table overflows.
2. **Migration / Authoring (`migrate_to_template` / `author_from_materials` / `hybrid`)**:
   - Keep the target `\documentclass{...}` and populate **every mandatory template macro/environment** (`\title`, `\author`, `\affiliation`, `\keywords`, `abstract`, `\maketitle`, etc.).
   - Transfer **100% of verified numbers, equations, tables, sections, and citations** from source materials (`.md`, `.json`, `.docx`, `.csv`, `.txt`) without inventing data. Explicitly flag any missing template metadata in `uncertainties` and `manual_review_items`.

> **ANTI-DESTRUCTIVE GUARD**: NEVER comment out `\input{...}`, delete equations/tables/citations, downgrade a provided `.cls` to `article`, or mutate experimental numbers. `audit` checks `/app/work/project/` against `/app/work/baseline_invariants.json` and rejects destructive shortcuts.

### Step 4 — Convergent Multi-Pass Compilation & PyMuPDF Visual/Geometric QA (`compile`)

```bash
python3 /skills/weekly-skill/scripts/latex_workflow.py compile \
  --work-dir /app/work \
  --input-dir /input
```

`compile` runs up to 5 passes (`engine -> bibtex|biber|makeindex -> engine...`) in an isolated `build_stage/` with `TEXINPUTS`/`BIBINPUTS`/`BSTINPUTS` set recursively, then runs **PyMuPDF geometric visual QA**:
- Check `build_manifest.json["pdf_inspection"]["layout_qa"]`:
  - `clipped_count == 0` (no text/tables/images clipped past physical page boundaries),
  - `margin_overflow_count == 0` (no severe right-margin spillover),
  - `tofu_glyph_count == 0` (no `\ufffd` missing-glyph boxes),
  - `blank_page_count == 0` and `sparse_page_count == 0` (no stray blank or float-pushed sparse pages).
- Inspect `/app/work/compiled_pdf_text.txt` and `/app/work/previews/page_01.png`... If `compile` reports issues, run `diagnose --work-dir /app/work`, fix root causes, and recompile.

### Step 5 — 8-Axis Deterministic Audit (`audit`)

```bash
python3 /skills/weekly-skill/scripts/latex_workflow.py audit \
  --work-dir /app/work \
  --input-dir /input
```

All 8 axes should pass (inspect `audit_report.json` or stdout `PASS`/`FAIL`; `--strict` is optional for CI gating):
1. `COMPILATION_AND_CONVERGENCE`
2. `ZERO_UNRESOLVED_REFS_AND_CITES`
3. `PACKAGE_ORDER_AND_TEMPLATE_COMPLIANCE`
4. `MATH_AND_ENVIRONMENT_INTEGRITY`
5. `TABLE_AND_LAYOUT_QUALITY` (includes PyMuPDF clipping/margin/tofu QA!)
6. `ANTI_DESTRUCTIVE_FIX_AND_FACT_CONSERVATION`
7. `CLEAN_SOURCE_AND_PREVIEW_DELIVERABLES`
8. `REPRODUCIBILITY_RECIPE_COMPLETENESS`

### Step 6 — Contract-First Export (`export`)

If `/input/case.json` defines custom `output_contract` fields beyond standard LaTeX deliverables (e.g., `domain_notes`, `key_changes`, `template_compliance_notes`), write them into `/app/work/contract_values.json` and pass `--contract-values`:

```bash
python3 /skills/weekly-skill/scripts/latex_workflow.py export \
  --work-dir /app/work \
  --output-dir /app/output \
  --input-dir /input \
  --contract-values /app/work/contract_values.json
```

(If no extra custom fields are needed, omit `--contract-values`; `export` automatically maps standard contract fields like `compiled_pdf`, `main_tex`, `audit_clean`, `source_files`, `previews`, `compilation_status`, `errors_fixed`, `reproducibility`, `change_log`, and mirrors explicitly requested filenames from `case.json`/`task.md`. Re-running `compile` + `export` refreshes both `<jobname>.pdf` and all mirrored/requested filenames such as `camera_ready.pdf` and `.tex`/`.bib`/`.md` outputs.)

### Step 7 — Final Verification

Confirm `/app/output/` contains:
- `latex_src/` (clean modular UTF-8 sources, zero `.aux`/`.log`/`.fls` clutter) + refreshed mirrored root/requested `.tex`/`.bib`/`.pdf`
- `previews/page_01.png`... (real rendered PNG previews)
- `build_manifest.json`, `BUILD_REPRODUCIBILITY.md`, `Makefile`, `build.sh` (including all required `bibtex`/`biber`/`makeindex` passes for clean-directory rebuilds), `latex_change_log.md`, `audit_report.json`, `build_logs/`
- `result.json` with `case_id`, zero unfilled `output_contract` fields, honest `status`, `sources`, `change_records`, `uncertainties`, and `manual_review_items`.

---

## Exception & Degraded-Environment Handling

- **Missing Custom `.cls` / `.sty` (`E01`)**: Check nested project dirs and `kpsewhich` first. If a proprietary `.cls` is genuinely absent, **never downgrade `\documentclass` to `article`**. Fix all static syntax/math/table/bib issues, run `export` (or `export --allow-partial`), and report `status: "blocked"` with the missing filename in `uncertainties` and `manual_review_items`.
- **Missing Linux CJK Fonts (`E04`)**: Run `autofix` or substitute a verified installed font from `manifest.json["toolchain"]["fonts"]["cjk_font_plan"]` (`fontset=fandol` / `FandolSong` / `Noto Serif CJK SC`). Every font substitution is disclosed in `latex_change_log.md` and `result.json["uncertainties"]`.
- **Missing Compiler Binary**: Degrades gracefully to static AST inspection + `status: "blocked"` without fabricating PDFs or exit codes.
