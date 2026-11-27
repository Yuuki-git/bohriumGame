# Package Load-Order Rules, Option Clash Resolution & Engine Selection

## 1. Canonical Preamble Load Order

Loading LaTeX packages in the wrong order causes silent cross-reference corruption or macro redefinition errors. Follow this canonical layering unless a custom `.cls` already preloads specific packages:

1. **Pre-Class / Pre-Style Option Forwarding**:
   ```latex
   \PassOptionsToPackage{dvipsnames,table}{xcolor}
   \PassOptionsToPackage{hyphens}{url}
   ```
2. **Document Class**:
   ```latex
   \documentclass[11pt,a4paper]{article} % or target template .cls
   ```
3. **Encoding & Fonts** (`pdflatex` vs `xelatex` / `lualatex`):
   - For `pdflatex`: `\usepackage[T1]{fontenc}` + `\usepackage[utf8]{inputenc}` (optional in modern TeX Live) + `lmodern` or `newtxtext,newtxmath`.
   - For `xelatex` / `lualatex`: `\usepackage{fontspec}` or `\usepackage{ctex}` (**never** load `[T1]{fontenc}` or `[utf8]{inputenc}` with `xelatex`!).
4. **Page Geometry & Microtypography**:
   - `geometry`, `setspace`, `microtype` (skip `geometry` if a strict conference/journal `.cls` locks margins!).
5. **Mathematics & Theorems**:
   - `amsmath` -> `amssymb` -> `mathtools` -> `bm` -> `amsthm` (`amsthm` MUST come **after** `amsmath`).
6. **Tables, Figures & Lists**:
   - `graphicx`, `booktabs`, `array`, `tabularx`, `multirow`, `longtable`, `caption`, `subcaption`, `enumitem`.
   - **Never** mix `subfigure` or `subfig` with `subcaption`.
7. **Algorithms & Code Listings**:
   - Choose **either** `\usepackage{algorithm}` + `\usepackage{algpseudocode}` **or** `\usepackage[ruled,vlined]{algorithm2e}`—never both with default names.
8. **Citations**:
   - `natbib` or `cite` (for BibTeX) OR `biblatex` (for Biber; never load `natbib` and `biblatex` together unless passing `natbib=true` as an option to `biblatex`!).
9. **Hyperlinks & Smart Cross-References (CRITICAL END-OF-PREAMBLE ORDER)**:
   ```latex
   \usepackage[colorlinks=true,linkcolor=blue,citecolor=blue,urlcolor=blue]{hyperref}
   \usepackage{bookmark}          % optional, after hyperref
   \usepackage[nameinlink]{cleveref} % MUST be loaded AFTER hyperref and amsthm!
   ```
   - Theorem `\newtheorem` declarations should appear **after** `cleveref` (or after `amsthm` + `hyperref` + `cleveref`) so `\cref` resolves theorem names accurately.

---

## 2. Resolving `Option clash for package ...`

When a `.cls` or custom `.sty` (e.g., `myconf.sty`) internally executes `\RequirePackage[dvipsnames]{xcolor}` and `main.tex` later executes `\usepackage[table]{xcolor}`, LaTeX halts with:
`! LaTeX Error: Option clash for package xcolor.`

**Clean Fix**:
```latex
\PassOptionsToPackage{dvipsnames,table}{xcolor}
\usepackage{myconf}
% Remove duplicate \usepackage[table]{xcolor}, or call bare \usepackage{xcolor}
```

---

## 3. TeX Engine & Bibliography Processor Selection Matrix

| Project Characteristic | Engine | Bib Processor |
| --- | --- | --- |
| Standard English classes (`article`, `IEEEtran`, `acmart`, `elsarticle`, `llncs`) | `pdflatex` | `bibtex` |
| `ctexart` / `\usepackage{ctex}` / `xeCJK` / UTF-8 Chinese prose | `xelatex` | `bibtex` or `biber` |
| `\usepackage{fontspec}` / `\usepackage{unicode-math}` | `xelatex` or `lualatex` | `bibtex` or `biber` |
| `\usepackage{luacode}` / `luatexja` / `\directlua` | `lualatex` | `bibtex` or `biber` |
| `\usepackage[backend=biber,...]{biblatex}` + `\addbibresource{refs.bib}` | Engine per above | `biber` |
| Inline `\begin{thebibliography}{99}` with `\bibitem{...}` | Engine per above | `none` |
