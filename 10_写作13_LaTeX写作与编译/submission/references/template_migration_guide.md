# Academic Template Migration & Fact Conservation Guide

When migrating an existing draft (`.md`, `.txt`, notes, or a generic `article.tex` manuscript) into a target journal, conference, or thesis template (`.cls` / `.sty`), follow this strict protocol.

---

## 1. Inspect the Target Template Contract First

1. Read the provided `.cls`, `.sty`, and any template sample `.tex` inside `/app/work/project/`.
2. Identify:
   - Exact `\documentclass[<required_options>]{<template_class>}` declaration.
   - Mandatory frontmatter commands:
     - Standard: `\title{...}`, `\author{...}`, `\date{...}`, `\maketitle`, `\begin{abstract}...\end{abstract}`.
     - Custom journal/conference macros: `\affiliation{...}`, `\institute{...}`, `\keywords{...}`, `\corrauthor{...}`, `\runningtitle{...}`, `\journalname{...}`, `\IEEEkeywords`, `\CCSXML`.
   - Preloaded packages inside `.cls`: avoid re-loading packages with conflicting options (use `\PassOptionsToPackage` if extra options are needed) and never load `geometry` if the `.cls` enforces publication margins.
   - Required bibliography style (`\bibliographystyle{...}` / `.bst` or `biblatex` style).

---

## 2. Anti-Destructive Migration & Fact Conservation Checklist

`audit_latex.py` compares the migrated `.tex` sources against `/app/work/baseline_invariants.json` (computed from immutable `/app/work/original_snapshot/`). Every item below must hold:

1. **Zero Fabricated Data**:
   - Every experimental metric, sample size, hyperparameter, p-value, and improvement delta in prose and `tabular` cells must come verbatim from the source materials in `/input`.
   - If source materials contain a placeholder or missing metadata (e.g., an unspecified grant number or author ORCID required by a template field), insert an explicit, honest marker (e.g., `Not specified in source material`) and list it in `result.json["uncertainties"]` and `manual_review_items`—**never invent grant IDs, affiliations, or experimental numbers**.
2. **100% Section, Equation, Table & Citation Coverage**:
   - Preserve all substantive sections/subsections from the source draft.
   - Convert every display equation (`$$...$$` in Markdown or `equation`/`align` in source `.tex`) into clean numbered or unnumbered LaTeX math environments, preserving labels and variable notation.
   - Convert every Markdown pipe table (`| Col1 | Col2 |`) into a properly aligned `booktabs` `table` + `tabular`/`tabularx` with `\caption` **before** `\label` and 100% identical numeric cell values.
   - Bind every bibliography citation (`[1]`, `[@key]`, `\cite{key}`) to its corresponding `.bib` entry and verify zero `[?]` / `??` in the compiled PDF.
3. **Modular Maintainability**:
   - Keep multi-section manuscripts cleanly organized (`main.tex` + `sections/*.tex` + `refs.bib` when modular structure exists or improves clarity) with UTF-8 encoding and clean indentation.
