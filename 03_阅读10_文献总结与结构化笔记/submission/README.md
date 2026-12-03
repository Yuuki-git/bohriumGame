# Literature Summarization & Structured Note-Taking (`literature-structured-notes`)

A deterministic, section-aligned, condition-preserving, and provenance-verified research note-taking skill engineered for Harbor / DeepSeek Harness (`/skills/weekly-skill`). It directly implements the four core evaluation pillars of Challenge 03 (**对得上 / 留得住 / 找得回 / 用得上**) across PDFs and polymorphic Harbor inputs (JATS/PubMed XML, `material.json`, `corpus-manifest.json`, DOCX, Markdown, HTML, LaTeX, TXT, and inline `case.json` text).

## 1. Alignment with Four Core Pillars & Five Rubric Dimensions

| Core Pillar / Rubric Focus | Concrete Base-Agent Failure Mode Countered | Deterministic Mechanism in This Skill |
| --- | --- | --- |
| **对得上**（实际效果 · 结构保真） | Generic prose summaries collapse native section hierarchies or force IMRaD headings onto non-IMRaD papers. | `index_paper.py` extracts native multi-level headings + 2-column reading order; `init_notes_scaffold.py` locks exact native `section_id`s and order; `verify_notes.py` catches missing/reordered sections. |
| **留得住**（实际效果 · 条件与诚实度） | Summaries state headline metrics without enabling experimental/statistical premises or fabricate absent DOI/code fields. | Mandatory `condition_boundaries` ledger + strict `reported` / `not_reported` / `cannot_determine` discipline with searched scope + automated quantitative number grounding against cited paragraphs. |
| **找得回**（实际效果 · 可核验性） | Vague citations ("in Methods") or fabricated `p.1` on XML/`material.json` inputs break independent audit. | Every claim carries `{doc_id, section_id, page, paragraph_id, evidence_quote}`; non-PDF inputs preserve native `paragraph_id` with `page: null` (`FABRICATED_PAGE_ON_NON_PDF` check); deterministic `snap-quotes` eliminates whitespace/dash retry churn. |
| **用得上**（创新增益 · 可复用资产） | Duplicate entries split acronyms (`SSE` vs `Solid-State Electrolyte`), or monolithic Markdown cannot be queried across papers. | Acronym/synonym cluster deduplication, polarity contradiction screening, `machine_checkable` vs `human_review_required` tagging, and 4 reusable exports (`structured_notes.md`, `.json`, `knowledge_items.jsonl`, `paper_card_row.csv`). |
| **使用增益 & 可靠体验**（预算与契约） | Rewriting giant JSON drafts hits DeepSeek's 16,384-token limit; flat `output_contract` leaks description strings or bloats `result.json`. | Incremental `notes_workflow.py patch` CLI, `verify --snap-quotes`, non-blocking `export` with semantic alias auto-mapping + `--contract-values` + requested-filename mirroring + compact `< 60 KB` `result.json`. |
| **生态贡献**（文档与复用） | Ad-hoc prompts lack field specs, schemas, or reusable CLIs. | Standalone modular Python CLIs, JSON Schemas, field/anchor/edge-case references, illustrative examples (marked illustrative only), and defect-injection test suite. |

> Note: This package never fabricates platform benchmark scores, whiteboards, or formal case outputs. All verification claims reflect deterministic self-checks executed on runtime inputs and synthetic fixtures.

## 2. Package Architecture

```text
submission/                         (installed to /skills/weekly-skill)
├── SKILL.md                        # Lean Task-First DeepSeek playbook (<= 125 lines, zero --strict)
├── README.md                       # Rubric-aligned documentation, usage, limits & reuse guide
├── GITHUB_URL.txt                  # Public GitHub repository link
├── scripts/
│   ├── common.py                   # Normalization, acronym/number helpers, V3 contract resolver & compactor
│   ├── case_bootstrap.py           # Stage 1: Polymorphic discovery (incl. XML/material/inline), early partial result.json
│   ├── index_paper.py              # Stage 2: 2-col PDF + native JATS XML + material.json (page=null on non-PDF)
│   ├── init_notes_scaffold.py      # Stage 3: Structure-locked notes_draft.json scaffold
│   ├── verify_notes.py             # Stage 4: Deterministic snap-quotes + 5-axis grounding & consistency audit
│   ├── export_notes.py             # Stage 5: MD/JSON/JSONL/CSV + audit_report.md + compact Harbor result.json
│   └── notes_workflow.py           # Unified CLI: prepare, patch, snap-quotes, verify, export
├── schemas/                        # paper_index, structured_notes, verification_report, result_contract schemas
├── references/                     # field_dictionary, anchor_conventions, edge_cases, methodology
└── examples/                       # Illustrative input/output bundle (explicitly marked illustrative only)
```

## 3. Quick Start / Invocation

```bash
# 1. Bootstrap + Index + Scaffold (Turn 1)
python3 /skills/weekly-skill/scripts/notes_workflow.py prepare \
  --input-dir /input --work-dir /app/work --output-dir /app/output

# 2. Incrementally merge small JSON updates (avoids 16k-token truncation)
python3 /skills/weekly-skill/scripts/notes_workflow.py patch \
  --notes /app/work/notes_draft.json --patch-file /app/work/patch_part1.json

# 3. Deterministic quote snapping + 5-axis verification audit
python3 /skills/weekly-skill/scripts/notes_workflow.py verify \
  --index /app/work/paper_index.json --notes /app/work/notes_draft.json \
  --report-json /app/work/verification_report.json --report-md /app/work/verification_report.md \
  --snap-quotes

# 4. Non-blocking multi-format export & Harbor result.json packing
python3 /skills/weekly-skill/scripts/notes_workflow.py export \
  --notes /app/work/notes_draft.json --index /app/work/paper_index.json \
  --verification /app/work/verification_report.json --manifest /app/work/bootstrap_manifest.json \
  --output-dir /app/output
```

## 4. Known Scope & Honest Boundaries

- Text-layer verification covers claims grounded in extracted text/captions/XML tables; quantitative values shown solely inside raster plots or figures without text captions cannot be verified automatically and are flagged as `missing_visual_refs` / `human_review_required`.
- Scanned PDFs depend on runtime OCR availability (`tesseract`/`pytesseract`); when absent or low quality, pages are recorded honestly as `scanned_pages` and unverified fields remain `cannot_determine`.
- All scripts disable `.pyc` generation and run cleanly across Linux (Harbor) and Windows with stdlib XML/JSON/ZIP fallbacks.
