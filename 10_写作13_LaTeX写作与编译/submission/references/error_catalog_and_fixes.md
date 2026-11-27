# LaTeX Error Catalog & Root-Cause Remedies (`E01`–`E14`)

`diagnose_latex.py` classifies all static AST, TeX `.log`, and BibTeX/Biber `.blg` findings into 14 deterministic codes and separates **primary root causes** (`is_cascade: false`) from **downstream TeX recovery cascades** (`is_cascade: true`). Always fix primary root causes first.

---

## `E01_MISSING_CLASS_OR_STY` — Missing `.cls`, `.sty`, or `.bst`
- **Log Signature**: `! LaTeX Error: File 'foo.cls' not found.` / `File 'bar.sty' not found.`
- **Root Cause**: Typo in `\documentclass` / `\usepackage`, local `.cls`/`.sty` placed in a sibling folder instead of the TeX working directory, or non-standard package name.
- **Actionable Fix**:
  1. Check `/app/work/project/` subdirectories for misplaced `.cls`/`.sty`/`.bst` files.
  2. Verify installed TeX Live equivalents via `kpsewhich` (e.g., `times.sty` -> `mathptmx` or `newtxtext,newtxmath`; ` subfigure` -> `subcaption`).
  3. **Never** overwrite a required conference/journal custom `.cls` with bare `article` if the `.cls` was genuinely omitted—report `status: "blocked"` honestly.

## `E02_PACKAGE_OPTION_CLASH` — Option Clash for Package
- **Log Signature**: `! LaTeX Error: Option clash for package xcolor.` (or `hyperref`, `graphicx`, `babel`, `geometry`).
- **Root Cause**: Package `P` was already loaded earlier (often inside `\documentclass` or a local `.sty` like `myconf.sty`) with no options or `[optA]`, and `main.tex` subsequently calls `\usepackage[optB]{P}`.
- **Actionable Fix**:
  - Place `\PassOptionsToPackage{optA,optB}{xcolor}` **before** `\documentclass` (or before the `.sty` that loads `xcolor`), and remove the duplicate conflicting options on the second `\usepackage{xcolor}`.

## `E03_PACKAGE_LOAD_ORDER_OR_CONFLICT` — Load Order or Macro Conflict
- **Log Signature**: `cleveref` broken links/names; `Command \algorithm already defined`; `Command \proof already defined` (`amsthm` vs class).
- **Actionable Fix**:
  - Load `hyperref` **after** almost all packages, and load `cleveref` **after** `hyperref` (`amsmath` -> `hyperref` -> `cleveref`).
  - Do not load `algorithm2e` alongside `algorithm` + `algpseudocode` (pick one consistent algorithm environment, or pass `[algo2e]` to `algorithm2e` if both are strictly needed).
  - Load `amsthm` after `amsmath`, and undefine `\proof` only if a legacy `.cls` defines an incompatible `\proof`.

## `E04_ENGINE_OR_FONT_MISMATCH` — CJK / `fontspec` Engine or Missing Font
- **Log Signature**: `Critical Package ctex Error`, `Package fontspec Error: The fontspec package requires either XeTeX or LuaTeX`, `Package inputenc Error: Unicode character ...`, `Font ... not found`.
- **Actionable Fix**:
  - Switch engine to `xelatex` (`compile --engine xelatex`) whenever `ctex`, `ctexart`, `xeCJK`, `fontspec`, or raw UTF-8 Chinese prose is present.
  - Check `manifest.json["toolchain"]["fonts"]` (`fc-list` output) before specifying explicit system font names in `\setmainfont` or `\setCJKmainfont`; disclose any font substitution in `latex_change_log.md`.

## `E05_UNDEFINED_CONTROL_SEQUENCE` — Undefined Macro
- **Log Signature**: `Undefined control sequence. l.42 ...where $x \in \Rset`
- **Root Cause**: Missing `\usepackage` (`\mathbb` needs `amssymb`/`amsfonts`; `\toprule` needs `booktabs`; `\includegraphics` needs `graphicx`; `\bm` needs `bm`) or un-declared shorthand macro (`\Rset`, `\eg`, `\argmax`).
- **Actionable Fix**: Load the standard providing package or define the macro cleanly in the preamble (`\newcommand{\Rset}{\mathbb{R}}`, `\DeclareMathOperator*{\argmax}{arg\,max}`).

## `E06_ILLEGAL_NESTED_OR_MATH_MODE` — Math Mode & Nested Display Environments
- **Log Signature**: `Erroneous nesting of equation structures`, `Package amsmath Error: \begin{align} allowed only in paragraph mode`, `Missing $ inserted`, `Display math should end with $$`.
- **Cascade Warning**: Nesting `\begin{align}` inside `\begin{equation}` triggers 4–6 cascade errors (`Missing $`, `Misplaced &`, `\begin{equation} ended by \end{align}`).
- **Actionable Fix**:
  - Inside `\begin{equation}...\end{equation}`, use `\begin{aligned}...\end{aligned}` or `\begin{split}...\end{split}`—**never** `\begin{align}` or `\begin{gather}`.
  - Remove blank lines inside `equation` / `align` blocks.
  - Pair every `\left` with `\right` on the same line (use `\right.` and `\left.` across `\\` line breaks).

## `E07_TABULAR_ALIGNMENT_OR_COLSPEC` — Tabular `&` Parity or Colspec Error
- **Log Signature**: `Extra alignment tab has been changed to \cr`, `Illegal character in array arg`.
- **Root Cause**: A row has more `&` separators than declared columns `{lccc}`, `\multicolumn{N}{c}{...}` span exceeds declared columns, OR the **previous** row had an unescaped `%` (`92.4% & 0.88 \\`) that commented out `\\` and merged two rows!
- **Actionable Fix**: Escape `%` as `\%`, verify `1 + count(&) + sum(N-1)` equals declared column count on every row, and load `array` if using `>{...}` / `<{...}` modifiers.

## `E08_UNESCAPED_SPECIAL_OR_BRACE` — Unescaped `% _ & #` or Unbalanced `{...}`
- **Log Signature**: `Runaway argument?`, `Too many }'s`, `Missing } inserted`, `You can't use 'macro parameter character #' in horizontal mode`.
- **Actionable Fix**: Escape `\%`, `\_`, `\&`, `\#` in prose/tables (use `\url{...}` for URLs with `%` or `_`), and balance all `{...}` and `\begin{...}...\end{...}`.

## `E09_MISSING_SUBFILE_OR_GRAPHIC` — Missing `\input` or `\includegraphics`
- **Actionable Fix**: Ensure paths are relative to the directory of `main.tex` (not a nested `sections/` folder!), as LaTeX resolves `\input` and `\includegraphics` relative to the root `.tex` working directory.

## `E10_FLOAT_LABEL_CAPTION_ORDER` — `\label` Placed Before `\caption`
- **Silent Semantic Bug**: Placing `\label{tab:main}` **before** `\caption{...}` inside `table` or `figure` compiles with **zero TeX errors**, but `\ref{tab:main}` prints the **section number** (e.g., `Table 4.2`) instead of the table number (`Table 1`)!
- **Actionable Fix**: Always place `\caption{...}` FIRST, immediately followed by `\label{...}`.

## `E11_BIBLIOGRAPHY_SYNTAX_OR_ENGINE` — BibTeX / Biber Syntax or Engine Mismatch
- **Log Signature**: `.blg`: `I was expecting a ',' or a '}'---line 18 of file refs.bib`; `Repeated entry`.
- **Actionable Fix**: Add missing trailing commas after `@article{key,` and field lines, balance braces in `.bib`, use `bibtex` for `\bibliography` + `natbib`, and use `biber` for `biblatex`.

## `E12_UNRESOLVED_CITATION_OR_REF` — Undefined `\cite` or `\ref` (`??` / `[?]`)
- **Actionable Fix**: Match citekeys between `.tex` and `.bib` (fixing key typos without deleting citations!), ensure target `\label{...}` exists, and complete the full `engine -> bibtex/biber -> engine -> engine` pass cycle.

## `E13_LAYOUT_OVERFLOW_OR_RESIZE_ABUSE` — Overfull `\hbox` / Float Overflow / Extreme `\resizebox`
- **Actionable Fix**: Replace wide `tabular` with `tabularx{\textwidth}{l X ...}` or `p{...}` columns, tighten `\setlength{\tabcolsep}{4pt}`, use `\small`, or break long inline equations—never shrink tables below `0.65\textwidth` with `\resizebox`.

## `E14_CONVERGENCE_RERUN_NEEDED` — Unconverged Auxiliary Files
- **Actionable Fix**: Run `compile_latex.py` (which executes up to 4 passes automatically until `.aux` SHA-256 hashes stabilize and rerun warnings vanish).
