<!-- [ILLUSTRATIVE EXAMPLE ONLY — NOT A FORMAL CASE OUTPUT] -->
# Example Task: Minimal LaTeX Manuscript Verification & Compilation

> **Note**: `[ILLUSTRATIVE EXAMPLE ONLY — NOT A FORMAL CASE OUTPUT]` — Demonstrates interface conventions for `latex-writing-compilation`.

1. Verify preamble package load order (`hyperref` before `cleveref`), float `\caption`-before-`\label` ordering, equation labels, and `booktabs` column parity in `example_main.tex` + `example_refs.bib`.
2. Execute convergent multi-pass compilation (`pdflatex -> bibtex -> pdflatex -> pdflatex`) and render page previews.
3. Export clean editable sources, compiled PDF, reproducibility scripts, and contract-preserving `result.json`.
