# Package Load-Order Rules, Option Clash Resolution & Linux CJK Font Safety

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
   - For `pdflatex`: `\usepackage[T1]{fontenc}` + `lmodern` or `newtxtext,newtxmath`.
   - For `xelatex` / `lualatex`: `\usepackage{fontspec}` or `\usepackage{ctex}` (**never** load `[T1]{fontenc}` or `[utf8]{inputenc}` with `xelatex`!).
4. **Page Geometry & Microtypography**:
   - `geometry`, `setspace`, `microtype`, `xurl` (skip `geometry` if a strict conference/journal `.cls` locks publication margins).
5. **Mathematics & Theorems**:
   - `amsmath` -> `amssymb` -> `mathtools` -> `bm` -> `amsthm` (`amsthm` MUST come **after** `amsmath`).
6. **Tables, Figures & Lists**:
   - `graphicx`, `booktabs`, `array`, `tabularx`, `multirow`, `longtable`, `siunitx`, `caption`, `subcaption`, `enumitem`.
   - **Never** mix `subfigure` or `subfig` with `subcaption`.
7. **Algorithms & Code Listings**:
   - Choose **either** `\usepackage{algorithm}` + `\usepackage{algpseudocode}` **or** `\usepackage[ruled,vlined]{algorithm2e}` — never both with default names.
8. **Citations**:
   - `natbib` or `cite` (for BibTeX) OR `biblatex` (for Biber; never load `natbib` and `biblatex` together unless passing `natbib=true` to `biblatex`).
9. **Hyperlinks & Smart Cross-References (CRITICAL END-OF-PREAMBLE ORDER)**:
   ```latex
   \usepackage[colorlinks=true,linkcolor=blue,citecolor=blue,urlcolor=blue]{hyperref}
   \usepackage{bookmark}          % optional, after hyperref
   \usepackage[nameinlink]{cleveref} % MUST be loaded AFTER hyperref and amsthm!
   ```
   - Declare `\newtheorem` **after** `cleveref` so `\cref` resolves theorem names accurately.

---

## 2. Resolving `Option clash for package ...`

When a `.cls` or custom `.sty` internally loads `\RequirePackage[dvipsnames]{xcolor}` and `main.tex` later loads `\usepackage[table]{xcolor}`, LaTeX halts with `! LaTeX Error: Option clash for package xcolor.`

**Clean Fix** (also automated by `autofix` rule `F03`):
```latex
\PassOptionsToPackage{dvipsnames,table}{xcolor}
\documentclass[11pt,a4paper]{article}
\usepackage{myconf}
\usepackage{xcolor} % bare load or omitted; merged options already forwarded
```

---

## 3. Linux Container CJK Font Discovery & Safe Fallback (`ctex` / `xeCJK`)

In Linux TeX Live containers, Windows/macOS commercial fonts (`SimSun`, `SimHei`, `FangSong`, `KaiTi`, `Microsoft YaHei`, `PingFang SC`, `Songti SC`) are typically **not installed**, causing `Package fontspec Error: The font "SimSun" cannot be found` or silent missing-glyph tofu boxes (`Missing character: There is no ...`).

**Verified Linux Fallback Hierarchy** (auto-probed in `manifest.json["toolchain"]["fonts"]["cjk_font_plan"]` and automated by `autofix` rule `F06`):
1. **CTeX classes/package (`ctexart`, `ctexrep`, `ctexbook`, `\usepackage{ctex}`)**:
   - Prefer `fontset=fandol` (TeX Live's bundled open-source Fandol OTF suite: `FandolSong`, `FandolHei`, `FandolKai`, `FandolFang`) whenever `fandol_available` is `true`:
     ```latex
     \documentclass[UTF8,fontset=fandol,a4paper,11pt]{ctexart}
     ```
   - Alternatively, if `Noto Serif CJK SC` + `Noto Sans CJK SC` are installed via `fc-list :lang=zh`, `fontset=ubuntu` or `fontset=none` with explicit `\setCJKmainfont{Noto Serif CJK SC}` works cleanly.
2. **Explicit `\setCJKmainfont` / `xeCJK`**:
   - Substitute unavailable `SimSun` -> `Noto Serif CJK SC` or `FandolSong` (verified via `fc-list :lang=zh` / `kpsewhich FandolSong-Regular.otf`).
   - Substitute unavailable `SimHei` / `Microsoft YaHei` -> `Noto Sans CJK SC` or `FandolHei`.
   - Always disclose any font substitution in `latex_change_log.md` and `result.json["uncertainties"]`.

---

## 4. TeX Engine & Bibliography Processor Selection Matrix

| Project Characteristic | Engine | Bib Processor |
| --- | --- | --- |
| Standard English classes (`article`, `IEEEtran`, `acmart`, `elsarticle`, `sn-jnl`, `revtex4-2`, `llncs`) | `pdflatex` | `bibtex` |
| `ctexart` / `\usepackage{ctex}` / `xeCJK` / UTF-8 Chinese prose | `xelatex` | `bibtex` or `biber` |
| `\usepackage{fontspec}` / `\usepackage{unicode-math}` | `xelatex` or `lualatex` | `bibtex` or `biber` |
| `\usepackage{luacode}` / `luatexja` / `\directlua` | `lualatex` | `bibtex` or `biber` |
| `\usepackage[backend=biber,...]{biblatex}` + `\addbibresource{refs.bib}` | Engine per above | `biber` |
| Inline `\begin{thebibliography}{99}` with `\bibitem{...}` | Engine per above | `none` |
