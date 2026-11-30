# Verification & Reproducible Build Methodology (V2)

## 1. Five-Layer Closed-Loop Verification Architecture

Unlike naive one-shot LLM LaTeX generation (which stops at the first TeX error, leaves `[?]` citations from single-pass builds, crashes on Windows CJK fonts in Linux containers, or "fixes" errors by commenting out broken tables), `latex-writing-compilation` V2 implements a deterministic five-layer verification loop:

1. **Layer 1 — Static AST, `\graphicspath`, Font Probe & Mode-Aware Invariants (`inspect_project.py`)**:
   - Comment-aware tokenization (`strip_latex_comments` + `mask_inline_verbatim`) preserving exact 1-based line numbers.
   - Recursive `\input` / `\include` / `\subfile` DAG resolution, `\graphicspath{{...}}` resolution, batched `kpsewhich` lookup, and Linux CJK font availability probing (`fc-list :lang=zh` + bundled TeX Live Fandol OTFs).
   - Mode-aware multi-format baseline invariants (`.tex`, `.md`, `.json`, `.csv`, `.docx`, `.pdf`) with canonical numeric equivalence (`1,024` == `1024`, `31.40` == `31.4`) to prevent false-positive template-migration failures.
2. **Layer 2 — Safe Deterministic Pre-Flight Auto-Fix (`autofix_latex.py`)**:
   - Repairs unambiguous mechanical hazards (`F01`–`F06`) with unified diffs logged in `autofix_report.json`: `\label` before `\caption`, `cleveref` before `hyperref`, `xcolor`/package option clashes via `\PassOptionsToPackage`, unescaped `<digit>%`, nested `align`/`gather` inside `equation`, and unavailable Windows/macOS CJK fonts / `ctex` fontsets (disclosed transparently in `latex_change_log.md` and `result.json["uncertainties"]`).
3. **Layer 3 — Clean-Stage Convergent Multi-Pass Build (`compile_latex.py`)**:
   - Syncs clean sources into `/app/work/build_stage/` with recursive `TEXINPUTS`/`BIBINPUTS`/`BSTINPUTS` so `/app/work/project/` and `/app/output/latex_src/` remain 100% free of auxiliary clutter.
   - Executes `engine (-interaction=nonstopmode -file-line-error -no-shell-escape -recorder) -> bibtex|biber|makeindex -> engine...` up to 5 passes until auxiliary hashes stabilize and rerun triggers clear, properly distinguishing harmless BibTeX exit-1 metadata warnings from real errors.
4. **Layer 4 — Full File-Stack `.log`/`.blg` Diagnosis & PyMuPDF Geometric Visual QA (`diagnose_latex.py` + `compile_latex.py`)**:
   - Tracks TeX's `(./subfile.tex ... )` file stack, parses all 3 `Overfull \hbox` forms, silent `Missing character` glyph gaps, and `.blg` errors/missing entries into `E01`–`E14` with fuzzy `.bib` citekey suggestions and primary-vs-cascade separation.
   - Runs PyMuPDF geometric visual QA on every compiled PDF page to detect physical page-edge clipping, severe right-margin spillover, blank/ultra-sparse pages, and `\ufffd` tofu glyphs, while rendering 150-DPI `previews/page_01.png`... images.
5. **Layer 5 — 8-Axis Deterministic Strict Gate & Contract-First Export (`audit_latex.py` + `export_latex.py`)**:
   - Enforces all 8 verification axes (including Anti-Destructive Fact Conservation) and exports clean `latex_src/`, compiled PDF, mirrored explicitly requested filenames, PNG previews, `Makefile`/`build.sh`, and contract-complete `/app/output/result.json` (`--contract-values` + semantic auto-mapping).

---

## 2. Reproducibility Guarantees

Every build emits synchronized reproducibility artifacts:
- `build_manifest.json`: engine/bib versions, loaded package versions, pass timings, PyMuPDF `layout_qa` report, PDF SHA-256, and clean source checksums.
- `BUILD_REPRODUCIBILITY.md`: human-readable toolchain, loaded packages, embedded PDF fonts, disclosed host font substitutions, and checksums.
- `Makefile` & `build.sh`: portable one-command reproduction scripts with `TEXINPUTS`/`BIBINPUTS`/`BSTINPUTS` and `-no-shell-escape`.
- `latex_change_log.md` & `autofix_report.json`: file-by-file change summary, applied mechanical rules, and unified diffs against `/app/work/original_snapshot/`.
