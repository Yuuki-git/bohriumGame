# Literature Summarization & Structured Note-Taking Skill (`literature-structured-notes`)

A runnable, deterministic-verified Harbor Skill that turns real scientific papers into **section-aligned, condition-preserving, anchor-verified, and reusable** structured research notes.

---

## 1. What Problems This Skill Solves

Standard LLM summarization frequently fails on real scientific papers in four ways. This skill addresses all four directly through a 5-stage deterministic-grounded pipeline:

| Pillar | Common Base-Agent Failure | This Skill's Solution |
| --- | --- | --- |
| **对得上 (Section Alignment)** | Forces a flattened generic summary template; drops subsections or scrambles non-IMRaD structure. | `index_paper.py` reconstructs 2-column reading order, strips running headers/footers, and preserves native multi-level headings (`sec_01`, `sec_02`, ...); `init_notes_scaffold.py` locks the exact native section sequence; `verify_notes.py` rejects missing or reordered sections. |
| **留得住 (Findings & Validity Conditions)** | Captures headline numbers without the premises (temperature, atmosphere, stack pressure, sample size, assumptions) that make them valid; silently guesses missing fields. | Standardized 18-field comparable **Paper Card** + dedicated **Validity Conditions & Boundary Ledger** (`condition_boundaries`) enforcing explicit `reported` \| `not_reported` \| `cannot_determine` with searched scope. |
| **找得回 (Verifiable Anchors)** | Vague references ("Section 3") or hallucinated page numbers and paraphrased quotes. | Every paragraph gets a stable `[p{page}_b{idx:03d}]` ID; every claim carries `{section_id, page, paragraph_id, [figure_id/table_id/equation_id], evidence_quote}` deterministically audited against `paper_index.json` for location, verbatim quote match, and numeric consistency. |
| **用得上 (Reusable & Auditable Notes)** | One-off prose with duplicated acronym concepts (`SSE` vs `Solid-State Electrolyte`) and no review boundaries. | Exports PKM-ready `structured_notes.md` (Obsidian/Logseq/Notion YAML frontmatter), `structured_notes.json`, `knowledge_items.jsonl` (deduplicated with acronym/alias clustering), `paper_card_row.csv` (cross-paper comparison), and explicit **Machine-Checkable vs Human-Review-Required** checklists. |

---

## 2. Directory Structure

```text
submission/
├── SKILL.md                              # Operational agent playbook (with valid YAML frontmatter)
├── README.md                             # This user & reuse guide
├── GITHUB_URL.txt                        # Public GitHub repository link placeholder
├── scripts/
│   ├── common.py                         # Shared UTF-8 I/O, environment probe, text/number/contract helpers
│   ├── case_bootstrap.py                 # Stage 1: Input discovery + early honest partial result.json
│   ├── index_paper.py                    # Stage 2: Layout-aware multi-format extraction & section indexing
│   ├── init_notes_scaffold.py            # Stage 3: Structure-locked notes_draft.json scaffold generator
│   ├── verify_notes.py                   # Stage 4: Deterministic 5-axis grounding & consistency auditor
│   ├── export_notes.py                   # Stage 5: Markdown/JSON/JSONL/CSV & Harbor result.json exporter
│   └── notes_workflow.py                 # Unified CLI wrapper (prepare | bootstrap | index | scaffold | verify | export)
├── schemas/
│   ├── paper_index.schema.json           # Schema for /app/work/paper_index.json
│   ├── structured_notes.schema.json      # Schema for notes_draft.json / structured_notes.json
│   ├── verification_report.schema.json   # Schema for verification_report.json
│   └── result_contract.schema.json       # Schema for Harbor /app/output/result.json
├── references/
│   ├── field_dictionary.md               # Complete definitions for all Paper Card, Section, Boundary & Knowledge fields
│   ├── anchor_conventions.md             # Anchor JSON schema, inline Markdown format, and grounding rules
│   ├── edge_cases.md                     # Playbooks for scanned/encrypted/2-col/ultra-long/non-IMRaD/multilingual papers
│   └── methodology.md                    # Architecture, algorithms, backend fallbacks, and boundaries
└── examples/                             # [ILLUSTRATIVE EXAMPLES ONLY — NOT FORMAL CASE OUTPUTS]
    ├── example_case.json
    ├── example_task.md
    ├── example_paper.md
    ├── example_structured_notes.md
    └── example_result.json
```

---

## 3. Quick Start

### A. Inside Harbor Runtime (`/skills/weekly-skill`)

```bash
# 1. Run Stages 1-3 (bootstrap + layout-aware index + structure-locked scaffold)
python3 /skills/weekly-skill/scripts/notes_workflow.py prepare \
  --input-dir /input \
  --work-dir /app/work \
  --output-dir /app/output

# 2. Inspect /app/work/reading_outline.md and /app/work/sections_text/sec_XX.txt,
#    then populate /app/work/notes_draft.json with grounded notes and verbatim quotes.

# 3. Run deterministic 5-axis verification audit
python3 /skills/weekly-skill/scripts/notes_workflow.py verify \
  --index /app/work/paper_index.json \
  --notes /app/work/notes_draft.json \
  --report-json /app/work/verification_report.json \
  --report-md /app/work/verification_report.md \
  --strict

# 4. Export Markdown, JSON, JSONL, CSV, and Harbor-compliant /app/output/result.json
python3 /skills/weekly-skill/scripts/notes_workflow.py export \
  --notes /app/work/notes_draft.json \
  --index /app/work/paper_index.json \
  --verification /app/work/verification_report.json \
  --manifest /app/work/bootstrap_manifest.json \
  --output-dir /app/output
```

### B. Standalone Usage on Any Local Paper (Linux / macOS / Windows)

```bash
python3 scripts/notes_workflow.py prepare \
  --source path/to/paper.pdf \
  --work-dir ./work \
  --output-dir ./output
```

Then populate `./work/notes_draft.json`, run `verify --strict`, and run `export` to generate Obsidian-ready `./output/structured_notes.md`, `./output/knowledge_items.jsonl`, and `./output/paper_card_row.csv`.

---

## 4. Field Dictionary & Anchor Convention Overview

- **Paper Card (18 standardized fields + custom case fields)**: `title`, `authors`, `year`, `venue_or_source`, `doi_or_identifier`, `domain_and_study_type`, `research_problem_and_gap`, `research_questions_or_hypotheses`, `datasets_materials_and_samples`, `methods_and_experimental_setup`, `baselines_and_evaluation_metrics`, `key_quantitative_findings`, `enabling_premises_and_conditions`, `main_conclusions`, `author_stated_limitations`, `unreported_or_implicit_limitations`, `code_and_data_availability`, `applicability_and_generalization_boundaries`.
- **Mandatory Status Taxonomy**:
  - `reporting_status`: `reported` | `not_reported` (requires `reason_if_unreported`) | `cannot_determine` (requires `reason_if_unreported`).
  - `verification_mode`: `machine_checkable` (verified by `verify_notes.py`) | `human_review_required` (needs expert judgment, figure inspection, or OCR check).
- **Provenance Anchor Syntax**:
  - JSON: `{"doc_id": "d1", "section_id": "sec_04", "page": 3, "paragraph_id": "p3_b007", "figure_id": "Fig. 2", "evidence_quote": "..."}`
  - Markdown inline: `` `[sec_04 | p.3 | p3_b007 | Fig. 2]` "verbatim excerpt..." ``
- See `references/field_dictionary.md` and `references/anchor_conventions.md` for full specifications.

---

## 5. Dependencies & Multi-Backend Fallbacks

- **Runtime**: Python 3.9+ (tested on Python 3.14 Windows and standard Linux containers). Zero mandatory external packages for `.md`, `.txt`, `.html`, `.tex`, `.json`, and `.docx` (via stdlib `zipfile` + XML fallback).
- **PDF Backend Chain** (automatically selects best installed backend):
  1. `pymupdf` (`import pymupdf`) — full font/bold/bbox layout analysis, 2-column ordering, repeating header/footer removal, encryption detection, page rendering.
  2. `pdfplumber` — coordinate text extraction fallback.
  3. `pdftotext` (Poppler CLI) — page-delimited extraction fallback.
  4. `pypdf` — pure-Python text + encryption fallback.
- **Optional OCR Fallback**: `pytesseract` + `tesseract` (or `tesseract` CLI) for scanned/image-only PDF pages; gracefully degrades to explicit `scanned_no_ocr` diagnostic if absent.
- **Optional DOCX Acceleration**: `python-docx` (falls back to stdlib `zipfile` + `xml.etree.ElementTree`).

---

## 6. Cross-Paper Reuse Guide

- **Obsidian / Logseq / Notion**: Copy `structured_notes.md` directly into your vault; YAML frontmatter populates properties (`title`, `authors`, `year`, `tags`, `anchor_pass_rate`, `human_review_required_items`).
- **Multi-Paper Comparison Table**: Concatenate `paper_card_row.csv` across papers (keeping the header from the first file) to build an instant side-by-side literature matrix in Excel/Pandas/Notion.
- **Search / RAG / Knowledge Graph**: Append `knowledge_items.jsonl` across papers into one corpus file; every line is already deduplicated with canonical terms, aliases/acronyms, validity conditions, and verifiable anchors.

---

## 7. Self-Verification Checklist & Known Limitations

Before finalizing any run:
1. Confirm `verify_notes.py --strict` reports `errors_count == 0`, `section_coverage_ratio == 1.0`, `sections_in_native_order == true`, `anchor_pass_rate == 1.0`, and `numeric_pass_rate == 1.0`.
2. Review all items tagged `human_review_required` (especially plot-only data, OCR-recovered pages, and implicit methodological limitations).
3. Confirm `/app/output/result.json` preserves every original `output_contract` field and `case_id` with honest `status` and `change_records`.

**Limitations**: Values embedded solely inside raster plots/diagrams or corrupted math fonts cannot be read reliably from text layers; this skill flags them explicitly as `missing_visual_refs` / `garbled_encoding` / `cannot_determine` instead of guessing.

---

## 8. Maintenance & Reproducibility

- Schema version: `1.0.0`
- All paths are dynamically resolved relative to the skill directory; no OS-specific paths are hardcoded.
- No network access or hidden test fixtures are required at runtime.
