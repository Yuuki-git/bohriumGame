---
name: latex-writing-compilation
description: >-
  Deterministic LaTeX academic writing, multi-file debugging, template
  migration, safe mechanical pre-flight autofix, Linux CJK font discovery and
  fallback, math/table/citation checks, convergent multi-pass TeX Live builds
  (pdflatex/xelatex/lualatex + bibtex/biber/makeindex), full .log/.blg
  root-cause diagnosis, PyMuPDF geometric layout QA + PNG previews,
  anti-destructive fact conservation, and contract-preserving reproducible
  packaging. Activate for .tex/.bib/.cls/.sty authoring, repairing broken LaTeX
  builds, migrating Markdown/JSON/DOCX/notes into journal/thesis templates, or
  delivering verified LaTeX source + compiled PDF + reproducibility recipes. Do
  NOT trigger for pure literature reading/translation, Word-only prose polishing
  without LaTeX source or template target, or pure citation search without LaTeX
  compilation.
---

# LaTeX Writing and Compilation Playbook (`latex-writing-compilation` V2)

Deterministic LaTeX verification, autofix, compilation, visual QA, and export suite at `SKILL_DIR` (`/skills/weekly-skill` in Harbor environments).

**Scope & Negative Boundaries**:
- **Use for**: Authoring/repairing `.tex`/`.bib`/`.cls`/`.sty` projects, migrating `.md`/`.json`/`.docx`/`.csv` notes into journal/conference/thesis templates, fixing TeX Live / CJK / BibTeX / Biber / MakeIndex builds, and delivering clean source + compiled PDF + reproducibility recipes.
- **Do NOT use for**: Pure literature reading/translation, Word-only prose polishing without LaTeX source/template, or pure citation/reference search without LaTeX compilation.

**Four Pillars**:
1. **编译得通**: Full `.log` + `.blg` stack diagnosis across nested `\input`/`\include` (`TEXINPUTS`/`BIBINPUTS`/`BSTINPUTS` + `\graphicspath` aware), silent missing-glyph detection, and convergent multi-pass builds (`engine -> bibtex/biber/makeindex -> engine...`).
2. **改得对**: Zero `??`/`[?]` in `.log`/PDF, clean math/table alignment (including `\newcolumntype`), `\caption` **before** `\label` inside floats, preserved `\documentclass`, zero physical clipping/tofu, and **zero destructive shortcuts** (never comment out `\input`, delete equations/tables/citations, or mutate experimental numbers).
3. **交得可用**: Clean UTF-8 `latex_src/` with zero `.aux`/`.fls` clutter, exact refreshed mirrored root/requested `.tex`/`.bib`/`.pdf`/subfile deliverables, and 150-DPI `previews/page_01.png`... images.
4. **复现得了**: `build_manifest.json`, `BUILD_REPRODUCIBILITY.md`, `Makefile`, `build.sh`, `latex_change_log.md`, `autofix_report.json`, `audit_report.json`, and `/app/output/result.json` with `parse_status`, `case_status`, 9-item `verification` ledger, compact `document_structure`, and zero placeholder leaks.

---

## Budget & Execution Discipline (6–10 Turns Target)

- **Hard Budget**: **64 requests / 900s / 16384 tokens per response**. Never edit `/input`; edit ONLY inside `/app/work/project/` and export to `/app/output/`.
- **Turn-1 Checkpoint & Batching**: Run `prepare` first (creates `/app/work/original_snapshot/` and early honest `status/case_status: "partial"` `result.json`), run `autofix` for mechanical/CJK fixes in <1s, then batch remaining manual edits per file before compiling.
- **Anti-Loop Rule**: Never repeat the exact same failed edit or command twice in a row; re-read primary root causes in `diagnostics.json`, pivot strategy, or export honest partial/blocked deliverables with explicit `uncertainty`.

---

## Workflow

### Step 1 — Contract Audit & Bootstrap (`prepare`)

First read `/input/case.json` (`output_contract`, `case_id`, `task_mode`) and `/input/task.md` **line-by-line** to extract exact requested filenames, JSON keys, and field types (distinguishing literal evaluation tokens from fillable placeholders).

Bootstrap `/app/work/` (omit `--baseline-compile` on broken projects so you run fast `prepare -> autofix -> compile` without wasting Turn 1; add `--baseline-compile` only when pre-edit `.log` output is needed):

```bash
python3 -B /skills/weekly-skill/scripts/latex_workflow.py prepare \
  --input-dir /input \
  --work-dir /app/work \
  --output-dir /app/output
```

Inspect `/app/work/manifest.json` (`task_mode`, `requested_outputs`, `toolchain.fonts.cjk_font_plan`) and `/app/work/project_inspection.json` (DAG, `\graphicspath`, `engine`, `bib_tool`, fuzzy `.bib` keys, static hazards).

### Step 2 — Safe Pre-Flight Auto-Fix (`autofix`)

```bash
python3 -B /skills/weekly-skill/scripts/latex_workflow.py autofix \
  --work-dir /app/work \
  --input-dir /input
```

Deterministically repairs (logged in `/app/work/autofix_report.json`):
- **`F01`**: Moves float `\label{...}` before `\caption{...}` to immediately after `\caption{...}`.
- **`F02`**: Reorders `\usepackage{cleveref}` after `\usepackage{hyperref}` (+ `\hypersetup`).
- **`F03`**: Resolves package option clashes via `\PassOptionsToPackage{merged}{pkg}`.
- **`F04`**: Escapes raw `%` after digits (`92.4%` -> `92.4\%`).
- **`F05`**: Converts nested `\begin{align|gather}` inside `\begin{equation}` to `aligned`/`gathered`.
- **`F06`**: Substitutes unavailable Windows/macOS/Adobe CJK fonts (`SimSun`, `SimHei`, `FangSong`, `KaiTi`, `Microsoft YaHei`, `PingFang SC`, `fontset=windows|mac|ubuntu|adobe`) with verified Linux fonts (`FandolSong`/`Noto Serif CJK SC`, `fontset=fandol`) and logs every substitution in `latex_change_log.md` and `result.json["uncertainty"]`.

### Step 3 — Surgical Edits (`/app/work/project/`)

Consult references when needed: `references/error_catalog_and_fixes.md` (`E01`–`E14`), `references/package_load_order_rules.md`, `references/math_and_table_standards.md`, `references/template_migration_guide.md`.

1. **Repair (`fix_broken_latex`)**: Fix remaining undefined macros, tabular `&` overflows, `.bib` syntax/citekey typos, graphics paths, and wide tables.
2. **Migration / Authoring (`migrate_to_template` / `author_from_materials` / `hybrid`)**: Keep target `\documentclass{...}`, populate every mandatory macro/environment (`\title`, `\author`, `\affiliation`, `\keywords`, `abstract`, `\maketitle`), and transfer **100% of verified numbers, equations, tables, sections, and citations** without inventing data.

> **ANTI-DESTRUCTIVE GUARD**: NEVER comment out `\input{...}`, delete equations/tables/citations, downgrade `.cls` to `article`, or mutate experimental numbers (`audit` enforces `/app/work/baseline_invariants.json`).

### Step 4 — Convergent Compilation & Visual QA (`compile`)

```bash
python3 -B /skills/weekly-skill/scripts/latex_workflow.py compile \
  --work-dir /app/work \
  --input-dir /input
```

Runs up to 5 passes in isolated `build_stage/` with recursive `TEXINPUTS`/`BIBINPUTS`/`BSTINPUTS`, renders 150-DPI PNG previews (`pymupdf`/`fitz` or `pdftoppm`), and runs `twocolumn`-safe geometric layout QA. For remaining errors run:

```bash
python3 -B /skills/weekly-skill/scripts/latex_workflow.py diagnose --work-dir /app/work
```

---

## Validation

### Step 5 — 8-Axis Strict Audit (`audit --strict`)

```bash
python3 -B /skills/weekly-skill/scripts/latex_workflow.py audit \
  --work-dir /app/work \
  --input-dir /input \
  --strict
```

All 8 axes must pass:
1. `COMPILATION_AND_CONVERGENCE`
2. `ZERO_UNRESOLVED_REFS_AND_CITES`
3. `PACKAGE_ORDER_AND_TEMPLATE_COMPLIANCE`
4. `MATH_AND_ENVIRONMENT_INTEGRITY`
5. `TABLE_AND_LAYOUT_QUALITY` (PyMuPDF physical clipping / severe margin overflow / tofu QA + tabular overflow)
6. `ANTI_DESTRUCTIVE_FIX_AND_FACT_CONSERVATION`
7. `CLEAN_SOURCE_AND_PREVIEW_DELIVERABLES`
8. `REPRODUCIBILITY_RECIPE_COMPLETENESS` (`build.sh`/`Makefile`/`BUILD_REPRODUCIBILITY.md`, SHA-256 & `makeindex` parity)

**Visual QA Honesty**: Only claim visual/layout QA passed after verifying `build_manifest.json["pdf_inspection"]["layout_qa"]` (`clipped_count == 0`, `tofu_glyph_count == 0`, `passed == True`) AND inspecting `previews/page_*.png` (otherwise state explicitly what was and was not visually checked).

### Step 6 — Contract-First Export & 9-Item Verification Ledger (`export --strict`)

Write any custom `output_contract` values into `/app/work/contract_values.json` and run:

```bash
python3 -B /skills/weekly-skill/scripts/latex_workflow.py export \
  --work-dir /app/work \
  --output-dir /app/output \
  --input-dir /input \
  --contract-values /app/work/contract_values.json \
  --strict
```

- **9-Item `verification` Ledger & Zero Placeholder Leaks**: `result.json` writes `parse_status`, `case_status`, compact `document_structure`, `uncertainty`/`uncertainties`, and 9-item `verification` (8 audit axes + `output_contract_integrity`). Any unresolved placeholder (`TBD`, `""`, `["string"]`, `"completed|partial|blocked"`, unfilled required key) sets `output_contract_integrity.status = "fail"`, downgrades `status`/`case_status` from `"completed"` to `"partial"` (zero contradiction), and causes `--strict` to exit `1`.
- **Escape Hatch (`--allow-partial`)**: For genuine external blockers (missing proprietary `.cls` or missing TeX binary), pass `--allow-partial` so verified deliverables and an honest `blocked`/`partial` `result.json` export with exit code `0`.
- **Refresh & Clean-Dir Guarantees**: Repeated `compile` + `export` refreshes `<jobname>.pdf`, exact mirrored project subfiles (`chapters/methods.tex`), alias filenames (`camera_ready.pdf`), and cross-platform `build.sh`/`Makefile`/`BUILD_REPRODUCIBILITY.md` matching the active compiled DAG (`bibtex`/`biber`/`makeindex`).

---

## Failure Modes & 900s Degradation Order

| Symptom | Deterministic Action |
| --- | --- |
| Missing custom `.cls`/`.sty` (`E01`) | Check nested dirs + `kpsewhich`. If absent, **never downgrade `\documentclass` to `article`**; fix static issues and run `export --allow-partial` (`status: "blocked"`, log in `uncertainty` / `manual_review_items`). |
| Missing CJK font / `fontset=*` (`E04`) | Run `autofix` (`F06`) or pick verified host font from `manifest.json` (`fontset=fandol` / `FandolSong` / `Noto Serif CJK SC`); disclose substitution. |
| Missing TeX compiler binary | Degrade cleanly to static AST + `export --allow-partial` (`status: "blocked"`), never fabricating PDFs. |
| `Overfull \hbox` / PDF clipping (`E13`) | Use `tabularx`/`p{...}`, reduced `\tabcolsep`/`\small`, or `xurl`; avoid `\resizebox{<0.65\textwidth}`. |
| `export --strict` exits `1` on `contract_leaks` | Populate exact leaked keys listed on stderr in `/app/work/contract_values.json` without altering literal tokens, then re-run `export --strict`. |

**3-Tier Degradation Order (`< 180s` remaining OR `< 8` requests left)**:
1. **Tier 1 (Freeze polish, lock build)**: Stop cosmetic tweaks; ensure `compile` yields a converged PDF with zero unresolved refs/cites.
2. **Tier 2 (Populate contract & strict gate)**: Fill custom `output_contract` fields in `/app/work/contract_values.json` and run `audit --strict` + `export --strict`.
3. **Tier 3 (Honest fallback at `< 60s` / `< 3` req)**: Run `export --allow-partial`, verify `/app/output/result.json`, `latex_src/`, and `build.sh` reflect honest `status`, `case_status`, `verification`, and `uncertainty`, and finish cleanly.
