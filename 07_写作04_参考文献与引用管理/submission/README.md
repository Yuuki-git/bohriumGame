# Reference and Citation Management Skill (`reference-citation-management`)

An agent-callable, deterministic Python workflow for academic **Reference and Citation Management** designed for high-reliability scientific manuscript editing, multi-format bibliography deduplication, atomic renumbering, publication-grade formatting, metadata auditing, and claim-to-reference alignment verification.

## Core Capabilities (4 Pillars)

1. **挂得对 — Claim-Level Citation Placement**: Distinguishes empirical/prior-work claim sentences from author-own results, anchors citations at the exact claim clause rather than paragraph ends or headings, supports multi-citations, shared references, and numeric / superscript / author-year / LaTeX `\cite{}` / footnote notations.
2. **编得顺 — Atomic Renumbering & Bi-Directional Sync**: Uses collision-free canonical placeholders (`<<CITE:...>>`) to apply insertions, deletions, replacements, duplicate collapses, and section reorderings across body prose, figure/table captions, and appendices; compresses contiguous runs (`[1, 2, 3]` -> `[1-3]` / `[1]–[3]` / `<sup>1–3</sup>`) and guarantees continuous `1..N` numbering with 100% body-to-bibliography sync.
3. **收得净 — Explainable Multi-Format Deduplication**: Pure-Python parsers (zero external bib-parsing dependencies) for **BibTeX (`.bib`)**, **RIS (`.ris`)**, **EndNote (`.enw`)**, **PubMed MEDLINE (`.nbib`)**, **CNKI Refworks / E-Study / NoteFirst XML (`.txt`/`.net`)**, **CSL-JSON (`.json`)**, **CSV/TSV**, **raw unstructured reference lists**, and **inline `case.json`/`material.json` payloads**. Deduplicates via normalized DOI, arXiv/PMID, preprint-to-published consolidation (preserving preprint provenance), and bilingual CN/EN matching while enforcing a strict **homonymous-author non-merge guard** and logging cross-source field conflicts in `dedup_decisions.json`.
4. **对得上 — Spec-Compliant Formatting, Anomaly Verification & Claim Alignment**: Formats bibliographies in **GB/T 7714—2015** (numeric & author-year), **APA 7th**, **IEEE**, **Nature**, and **Vancouver**, plus lossless `.bib`, `.ris`, and `.csl.json` exports. Flags invalid DOIs, inverted page ranges (`120-105`), DOI-year / arXiv-year mismatches, cross-source & manuscript-vs-library conflicts, duplicate authors, missing fields, and placeholder/fabricated records honestly offline (never fabricating external online checks), renders real PDF/PNG previews for both `.docx` and `.tex`, and pairs every cited sentence with library metadata/abstract excerpts in `claim_alignment_ledger.md`.

## Dependencies & Runtime Requirements

- **Required**: Python 3.10+ standard library only (runs cross-platform on Linux and Windows).
- **Optional** (auto-detected when present):
  - `python-docx`: direct in-place editing of `.docx` manuscripts with native Word superscript & italic/bold runs.
  - `pymupdf` (`fitz`) or `pypdf`: text extraction from `.pdf` manuscripts/source papers and PNG preview rendering.
  - `soffice` (LibreOffice) or `reportlab`: real PDF/PNG preview rendering for `.docx` outputs.

## Quick Start CLI

All workflow phases are exposed through `scripts/citation_workflow.py` (invoke with `python -B` to avoid `.pyc` artifacts):

```bash
# 1. Bootstrap case, parse & deduplicate libraries, analyze manuscript, write early partial result.json
python -B scripts/citation_workflow.py prepare \
  --input-dir /input \
  --work-dir /app/work \
  --output-dir /app/output

# 2. Apply scholarly edits safely via CLI (no manual JSON syntax risk!)
python -B scripts/citation_workflow.py plan-edit \
  --work-dir /app/work \
  --insert-block B004 --after "94.6% selectivity" --refs ref_003 \
  --delete-block B004 --target "[99]" --remove-fabricated

# 3. Synchronize & format manuscript + bibliography
python -B scripts/citation_workflow.py sync --work-dir /app/work

# 4. Run strict 7-axis independent audit on the written manuscript/bibliography
python -B scripts/citation_workflow.py audit --work-dir /app/work --strict

# 5. Export final editable manuscript, DOCX/LaTeX previews, ledgers, mirrored files & result.json
python -B scripts/citation_workflow.py export \
  --work-dir /app/work \
  --output-dir /app/output \
  [--contract-values /app/work/contract_values.json]

# One-command zero-friction pipeline (manuscript+library OR bibliography-only):
python -B scripts/citation_workflow.py auto-sync \
  --input-dir /input --work-dir /app/work --output-dir /app/output \
  --auto-clean-dangling --remove-fabricated

# Dedicated reference verification & metadata anomaly report:
python -B scripts/citation_workflow.py verify-library --work-dir /app/work --output-dir /app/output

# Standalone bibliography deduplication & style conversion (no manuscript required)
python -B scripts/citation_workflow.py convert-bib \
  --inputs library_a.bib library_b.ris pubmed.nbib cnki_export.txt \
  --output-dir /app/output \
  --style gbt7714_numeric
```

## Supported Formats & Styles

| Category | Supported Values |
| --- | --- |
| **Input Libraries** | BibTeX (`.bib`), RIS (`.ris`), EndNote (`.enw`), PubMed MEDLINE (`.nbib`), CNKI Refworks/E-Study/XML (`.txt`/`.net`), CSL-JSON (`.json`), CSV/TSV, raw formatted reference lists, inline `case.json`/`material.json` |
| **Input Manuscripts** | Markdown (`.md`), Plain Text (`.txt`), LaTeX (`.tex`), Word (`.docx`), PDF (`.pdf` -> editable `.md`) |
| **Target Styles** | `gbt7714_numeric`, `gbt7714_author_year`, `apa7`, `ieee`, `nature`, `vancouver` |
| **In-Text Notations** | `bracket_numeric`, `superscript_numeric`, `author_year`, `latex_cite`, `footnote` |
| **Structured Exports** | `references_canonical.bib`, `references_canonical.ris`, `references_canonical.csl.json`, `references_formatted.md` |

## Directory Structure

- `SKILL.md` — 6-stage DeepSeek Harness agent playbook and runtime budget discipline.
- `scripts/` — 8 modular pure-Python scripts (`common.py`, `case_bootstrap.py`, `parse_and_dedup_library.py`, `analyze_manuscript_citations.py`, `sync_and_format.py`, `audit_citations.py`, `export_package.py`, `citation_workflow.py`).
- `references/` — style rules (`citation_styles.md`), deduplication criteria (`dedup_rules.md`), format crosswalk (`format_mappings.md`), edge cases (`edge_cases.md`), and methodology (`methodology.md`).
- `schemas/` — JSON Schemas for canonical libraries, citation plans, 7-axis audit reports, and `result.json`.
- `examples/` — Minimal end-to-end illustrative input/output set (explicitly labeled as illustrative only).

## Scope, Boundaries & Honesty Policy

- **Offline Verification Boundary**: The deterministic pipeline never fabricates external online CrossRef/PubMed/CNKI verification statuses. Metadata completeness, DOI syntax, and anti-fabrication checks operate transparently on the provided input snapshot (`external_verification: "offline_not_queried"`), surfacing missing fields and unverified claims for human review.
- **Zero Invented Metadata**: Missing volume, issue, page numbers, or DOIs are never guessed or invented; they are omitted cleanly during formatting and logged in `uncertainty` and `dedup_and_sync_report.md`.
- **Self-Check**: Run `audit --strict` after every edit; exit code `0` confirms all 7 verification axes passed without error.
