# Nanopublication Builder Skill (`nanopublication-builder`)

A deeply engineered, pure-Python, zero-RDF-dependency Harbor Skill for constructing, deterministically auditing, deduplicating, and exporting **scientific Nanopublications** from real research papers.

---

## Four Core Engineering Pillars

1. **拆得细 (Atomic Falsifiable Assertions)**
   - Decomposes dense scientific paragraphs and compound sentences into single, independently falsifiable propositions `(subject, controlled_predicate, object, polarity, conditions_and_scope, quantitative_values)`.
   - Blocks paragraph-dumping, multi-sentence cramming, and unsplit compound clauses deterministically.
2. **对得上 (Minimal Sufficient Evidence Binding)**
   - Binds every assertion to a minimal verbatim `evidence_span` verified directly against indexed paragraphs (`doc_id`, `section_id`, `page` for PDFs / `null` for unpaginated formats, `paragraph_id`, `sentence_ids`, optional `figure_id`/`table_id`/`equation_id`).
   - Distinguishes `direct_evidence`, `indirect_inference`, `author_hypothesis`, `cited_prior_work`, `visual_figure_only`, and `conflicting_evidence`, with auditable `confidence_rationale` and numeric consistency checking.
3. **追得回 (Complete 4-Graph Provenance Chain)**
   - Implements the full W3C / Nanopub 4-named-graph model (**Head**, **Assertion**, **Provenance**, **PubInfo**) with deterministic content-addressed SHA-256 Trusty-style URIs (`urn:nanopub:sha256:...`).
   - Enforces explicit `"not_reported"` discipline and anti-fabrication cross-checks on DOIs, publication years, authors, and file SHA-256 digests.
4. **读得懂 (Machine-Readable Export & Deterministic Verification)**
   - Includes a **7-dimension deterministic auditor** (`audit_nanopubs.py`) checking atomicity, controlled predicate vocabulary & causal-upgrade blocking, verbatim & numeric grounding, epistemic discipline, provenance honesty, deduplication, and serialization syntax.
   - Exports valid **W3C RDF TriG (`nanopubs.trig`)**, **JSON-LD 1.1 (`nanopubs.jsonld`)**, **JSONL (`nanopubs.jsonl`)**, **UTF-8-BOM CSV (`nanopubs_table.csv`)**, **Markdown Review Report (`nanopubs_report.md`)**, and Harbor contract-preserving **`result.json`** using **zero external RDF packages** (`rdflib` not required).

---

## Architecture Overview

```text
/input (case.json, task.md, corpus-manifest.json, material.json, PDF/XML/MD/TXT/HTML/DOCX/JSON/CSV)
   │
   ▼  Stage 1: nanopub_workflow.py prepare  (Turn-1 single command)
   ├── case_bootstrap.py       ──▶ /app/work/manifest.json + early partial /app/output/result.json
   ├── extract_source.py       ──▶ /app/work/source_index.json + /app/work/sections/*.txt + source_overview.md
   └── init_nanopub_scaffold.py──▶ /app/work/claim_workbench.md + candidate_claims.json + nanopubs_draft.json
   │
   ▼  Stages 2–3: Agent Atomic Decomposition & Minimal Evidence Binding
   │   (Guided by SKILL.md + claim_workbench.md + references/predicate_vocabulary.json)
   │
   ▼  Stage 4: nanopub_workflow.py normalize-draft && dedupe && audit --strict
   └── audit_nanopubs.py       ──▶ Smart Quote-Snap (>=0.92) + Predicate Alias Map + 7-Dimension Gate
   │
   ▼  Stage 5: nanopub_workflow.py export [--contract-values ...]
   └── export_nanopubs.py      ──▶ /app/output/{nanopubs.trig, nanopubs.jsonld, nanopubs.jsonl,
                                                nanopubs_table.csv, nanopubs_report.md,
                                                audit_report.json, result.json + requested mirrors}
```

---

## Directory & Resource Map

| Path | Role |
| :--- | :--- |
| `SKILL.md` | Agent entry point (YAML frontmatter + 6–10 turn DeepSeek operational playbook) |
| `scripts/nanopub_workflow.py` | Unified CLI (`prepare`, `bootstrap`, `extract`, `scaffold`, `normalize-draft`/`snap-quotes`, `dedupe`, `audit`, `export`) |
| `scripts/common.py` | Path resolution, atomic UTF-8 I/O, CJK-fair word count, hyphen-entity-safe numeric parser, Trusty SHA-256 URI, type-aware `preserve_output_contract()` |
| `scripts/case_bootstrap.py` | Polymorphic Harbor discovery (`corpus-manifest.json`, `material.json`, inline `case.json` passages, PDF/XML/MD/DOCX/CSV) & early partial checkpoint |
| `scripts/extract_source.py` | Layout-aware multi-backend extractor (PyMuPDF 2-column + header/footer strip + OCR probe -> pdfplumber -> pdftotext -> pypdf; JATS XML with formulas/sub/sup/tables/floats; Harbor `material.json`; HTML; MD; TXT; DOCX; CSV/TSV) |
| `scripts/init_nanopub_scaffold.py` | Token-budgeted `claim_workbench.md`, ranked `candidate_claims.json`, & verified provenance scaffold |
| `scripts/audit_nanopubs.py` | Smart quote-snapper (`>=0.92`), predicate alias normalizer, deterministic 7-dimension auditor & exact-duplicate merger |
| `scripts/export_nanopubs.py` | Pure-Python W3C RDF TriG 1.1 (4 named graphs + CiTO/PAV/PROV/NPX) + JSON-LD 1.1 + JSONL + CSV + Markdown + contract-complete `result.json` + custom filename mirroring |
| `references/predicate_vocabulary.json` | 28 controlled scientific predicates with causality tiers, inverses, symmetry, and aliases |
| `references/field_dictionary.md` | Canonical field definitions & `not_reported` vs `null` rules |
| `references/methodology.md` | Detailed 4-pillar decomposition, grounding, provenance, and deduplication rules |
| `references/edge_cases.md` | Operational handling for scanned PDFs, missing metadata, visual-only figures, conflicts, and multilingual papers |
| `schemas/*.schema.json` | Formal JSON Schemas (Draft 2020-12) for Nanopublications, Audit Reports, and Result Contracts |
| `examples/` | Complete synthetic mini-case + **20 reusable grounded assertion examples** + verified TriG/JSON-LD/result outputs + reusable extraction checklist (`[ILLUSTRATIVE SYNTHETIC EXAMPLE ONLY]`) |

---

## Quickstart (Standalone or Harbor)

```bash
# 1. Turn-1 single-command preparation
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/nanopub_workflow.py prepare \
  --input-dir /input --work-dir /app/work --output-dir /app/output

# 2. Populate atomic assertions in /app/work/nanopubs_draft.json
#    using /app/work/claim_workbench.md, /app/work/source_overview.md, and /app/work/sections/*.txt

# 3. Normalize quotes/predicates, deduplicate & run strict 7-dimension deterministic audit
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/nanopub_workflow.py normalize-draft --work-dir /app/work
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/nanopub_workflow.py dedupe --work-dir /app/work
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/nanopub_workflow.py audit --work-dir /app/work --strict

# 4. Export verified W3C TriG 1.1, JSON-LD 1.1, JSONL, CSV, Markdown, and Harbor result.json
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/nanopub_workflow.py export \
  --work-dir /app/work --output-dir /app/output
```

---

## Dependencies & Runtime Requirements

- **Core Pipeline (Audit, Dedupe, TriG/JSON-LD/JSONL/CSV/MD/JSON Export, Markdown/TXT/XML/HTML/JSON/CSV/DOCX-ZIP)**: Python 3.9+ standard library only (zero third-party dependencies required).
- **PDF Extraction (Automatic Fallback Cascade)**: `pymupdf` (preferred, layout-aware 2-column & header/footer stripping) -> `pdfplumber` -> `pdftotext` CLI -> `pypdf`.
- **Optional OCR Recovery**: `pytesseract` + `tesseract` binary + `Pillow` (only invoked when `--ocr` is passed on scanned/image-only PDFs).
- **License & Reuse**: All schemas, controlled predicate vocabulary, scripts, 20 synthetic assertion examples, and reusable extraction checklist are designed for direct reuse across scientific domains.
