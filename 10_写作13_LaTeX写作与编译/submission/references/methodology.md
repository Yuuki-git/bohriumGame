# Verification & Reproducible Build Methodology

## 1. Four-Layer Closed-Loop Verification Architecture

Unlike naive one-shot LLM LaTeX generation (which often stops at the first TeX error, leaves `[?]` citations from single-pass builds, or "fixes" errors by commenting out broken tables), `latex-writing-compilation` implements a deterministic four-layer verification loop:

1. **Layer 1 — Static AST & Dependency Graph Inspection (`inspect_project.py`)**:
   - Comment-aware tokenization (`strip_latex_comments` accounting for `\\` vs `\%`, `\verb`, and verbatim environments) preserving exact 1-based line numbers.
   - Recursive `\input` / `\include` / `\subfile` DAG resolution and commented-out `\input` detection.
   - Batched `kpsewhich` verification of `.cls`, `.sty`, and `.bst` files.
   - Static detection of silent semantic bugs that TeX compilers do **not** report as errors—most notably `\label` placed before `\caption` inside floats (`E10_FLOAT_LABEL_CAPTION_ORDER`), `cleveref` loaded before `hyperref` (`E03`), and extreme `\resizebox` micro-shrinking (`E13`).
2. **Layer 2 — Clean-Stage Convergent Multi-Pass Build (`compile_latex.py`)**:
   - Syncs clean source files into `/app/work/build_stage/` so `/app/work/project/` remains completely free of auxiliary build artifacts.
   - Executes `engine (-interaction=nonstopmode -file-line-error -no-shell-escape -recorder) -> bibtex/biber -> engine -> engine`, computing SHA-256 hashes over `.aux`/`.toc`/`.out`/`.bbl` after each pass and terminating early once auxiliary state converges and zero rerun warnings remain.
3. **Layer 3 — Full File-Stack `.log` & `.blg` Root-Cause Diagnosis (`diagnose_latex.py`)**:
   - Tracks TeX's `(./subfile.tex ... )` stack across the entire `.log` using non-file inner-parenthesis reference counting so parenthetical log messages (`(Font)`, `(see transcript)`) never corrupt active subfile attribution.
   - Combines `-file-line-error` entries, `!` error blocks, `l.<num>` macro contexts, `.blg` database diagnostics, and static AST hazards into `E01`–`E14`, separating **primary root causes** from **downstream TeX recovery cascades**.
4. **Layer 4 — Compiled PDF Inspection, PNG Rendering & 8-Axis Strict Audit (`audit_latex.py`)**:
   - Extracts compiled PDF page count, embedded fonts, and full page text via `pymupdf` to verify zero rendered `??` or `[?]` placeholders, and renders 150-DPI `previews/page_01.png`... images.
   - Enforces the 8-axis `--strict` gate, including the **Anti-Destructive Fact Conservation** check against immutable `baseline_invariants.json`.

---

## 2. Reproducibility Guarantees

Every build emits four synchronized reproducibility artifacts:
- `build_manifest.json`: machine-readable record of engine/bib versions, exact command sequence, per-pass exit codes & durations, PDF SHA-256, and SHA-256 of every clean source file.
- `BUILD_REPRODUCIBILITY.md`: human-readable specification listing Document Class version, all loaded package versions from `.log`, embedded PDF fonts, and checksums.
- `Makefile` & `build.sh`: portable one-command reproduction scripts using `-no-shell-escape`.
- `latex_change_log.md`: file-by-file summary table and unified diffs against `/app/work/original_snapshot/`.
