# LaTeX Error Catalog & Root-Cause Remedies (`E01`–`E14`)

`diagnose_latex.py` classifies all static AST, TeX `.log`, BibTeX/Biber `.blg`, and PyMuPDF visual QA findings into 14 deterministic codes and separates **primary root causes** (`is_cascade: false`) from **downstream TeX recovery cascades** (`is_cascade: true`). Run `autofix` first for unambiguous mechanical issues (`F01`–`F06`), then resolve remaining primary root causes.

---

## `E01_MISSING_CLASS_OR_STY` — Missing `.cls`, `.sty`, or `.bst`
- **Log Signature**: `! LaTeX Error: File 'foo.cls' not found.` / `File 'bar.sty' not found.`
- **Actionable Fix**:
  1. Check nested `/app/work/project/` subdirectories (note: `compile_latex.py` sets recursive `TEXINPUTS`/`BSTINPUTS` automatically).
  2. Verify installed TeX Live equivalents via `kpsewhich` (e.g., `times.sty` -> `mathptmx` or `newtxtext,newtxmath`; `subfigure` -> `subcaption`).
  3. **Never** overwrite a required custom `.cls` with bare `article` if the `.cls` was genuinely omitted — export with `--allow-partial` and report `status: "blocked"` honestly.

## `E02_PACKAGE_OPTION_CLASH` — Option Clash for Package *(Autofix `F03`)*
- **Log Signature**: `! LaTeX Error: Option clash for package xcolor.` (or `hyperref`, `graphicx`, `babel`, `geometry`).
- **Actionable Fix**: Run `autofix` or place `\PassOptionsToPackage{optA,optB}{pkg}` **before** `\documentclass` and strip duplicate options from the second `\usepackage{pkg}`.

## `E03_PACKAGE_LOAD_ORDER_OR_CONFLICT` — Load Order or Macro Conflict *(Autofix `F02`)*
- **Log Signature**: `cleveref` before `hyperref`; `Command \algorithm already defined`; `Command \proof already defined`.
- **Actionable Fix**: Run `autofix` for `cleveref`/`hyperref` order (`amsmath` -> `hyperref` -> `cleveref`). Never mix `algorithm2e` with `algpseudocode`.

## `E04_ENGINE_OR_FONT_MISMATCH` — CJK / `fontspec` Engine, Missing Font, or Missing Glyph *(Autofix `F06`)*
- **Log Signature**: `Critical Package ctex Error`, `Package fontspec Error: The font "SimSun" cannot be found`, `Missing character: There is no ... in font ...`, or PyMuPDF `tofu_glyph` (`U+FFFD`).
- **Actionable Fix**:
  - Compile with `xelatex` whenever `ctex`, `ctexart`, `xeCJK`, `fontspec`, or raw UTF-8 Chinese prose is present.
  - Run `autofix` (or consult `manifest.json["toolchain"]["fonts"]["cjk_font_plan"]`) to substitute unavailable Windows/macOS fonts (`SimSun`, `SimHei`, `fontset=windows`) with verified Linux host fonts (`FandolSong`, `Noto Serif CJK SC`, `fontset=fandol`). Disclose substitutions transparently.

## `E05_UNDEFINED_CONTROL_SEQUENCE` — Undefined Macro
- **Actionable Fix**: Load the standard providing package (`amssymb`, `booktabs`, `graphicx`, `bm`, `siunitx`) or define the shorthand cleanly in the preamble (`\newcommand{\Rset}{\mathbb{R}}`, `\DeclareMathOperator*{\argmax}{arg\,max}`).

## `E06_ILLEGAL_NESTED_OR_MATH_MODE` — Math Mode & Nested Display Environments *(Autofix `F05`)*
- **Actionable Fix**: Run `autofix` to convert nested `align`/`gather` inside `equation` into `aligned`/`gathered`. Remove blank lines inside display math and pair every `\left` with `\right` (use `\right.` / `\left.` across `\\`).

## `E07_TABULAR_ALIGNMENT_OR_COLSPEC` — Tabular `&` Parity or Colspec Error
- **Actionable Fix**: Verify `1 + count(&) + sum(\multicolumn{N} -> N-1)` equals declared columns on every row, escape literal `&` as `\&`, and check the preceding row for an unescaped `%` eating `\\`.

## `E08_UNESCAPED_SPECIAL_OR_BRACE` — Unescaped `% _ & #` or Unbalanced `{...}` *(Autofix `F04` for `%`)*
- **Actionable Fix**: Run `autofix` for `<digit>%` -> `<digit>\%`, escape `\_`, `\&`, `\#` in prose/tables (use `\url{...}` for URLs), and balance all `{...}` and `\begin{...}...\end{...}`.

## `E09_MISSING_SUBFILE_OR_GRAPHIC` — Missing `\input` or `\includegraphics`
- **Actionable Fix**: Ensure paths are relative to `main.tex`'s directory or declared in `\graphicspath{{figs/}}`.

## `E10_FLOAT_LABEL_CAPTION_ORDER` — `\label` Placed Before `\caption` *(Autofix `F01`)*
- **Actionable Fix**: Run `autofix` or move `\label{...}` immediately **after** `\caption{...}` inside every `table`/`figure` float so `\ref` prints the float number instead of the section number.

## `E11_BIBLIOGRAPHY_SYNTAX_OR_ENGINE` — BibTeX / Biber Syntax or Engine Mismatch
- **Actionable Fix**: Fix missing commas/braces in `.bib`, ensure `bibtex` for `\bibliography` and `biber` for `biblatex` (`\addbibresource{...}` + `\printbibliography`). Note: harmless BibTeX metadata warnings (exit code 1 with 0 errors and 0 missing entries) are handled non-fatally by `compile_latex.py`.

## `E12_UNRESOLVED_CITATION_OR_REF` — Undefined `\cite` or `\ref` (`??` / `[?]`)
- **Actionable Fix**: Use the fuzzy closest `.bib` key match printed in `diagnostics.json` to repair citekey typos (never delete citations!), verify target `\label{...}` exists, and complete multi-pass compilation.

## `E13_LAYOUT_OVERFLOW_OR_RESIZE_ABUSE` — Overfull `\hbox`, PDF Margin Clipping, Blank/Sparse Pages, or Extreme `\resizebox`
- **Actionable Fix**: Inspect `build_manifest.json["pdf_inspection"]["layout_qa"]` and `previews/page_XX.png`. Fix wide tables with `tabularx{\textwidth}{l X ...}`, `\small`, tightened `\tabcolsep`, or `p{...}` columns; load `xurl` for long URLs; relax float options to `[!htbp]`; never shrink tables below `0.65\textwidth` with `\resizebox`.

## `E14_CONVERGENCE_RERUN_NEEDED` — Unconverged Auxiliary Files
- **Actionable Fix**: Run `compile_latex.py` (executes up to 5 passes automatically until `.aux`/`.toc`/`.out`/`.bbl`/`.bcf` hashes stabilize and all rerun notices clear).
