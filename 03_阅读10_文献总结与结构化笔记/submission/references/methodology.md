# Architecture & Methodology

## 1. Problem Analysis: Why Naive LLM Summarization Fails

When a base LLM summarizes a scientific paper directly from raw PDF text without deterministic indexing and verification, four systematic failure modes recur:

1. **Structure Flattening (失真 — fails "对得上")**: The model forces a generic Background/Method/Result/Conclusion template, collapsing subsections, reordering non-IMRaD arguments, or skipping dense technical sections in long papers.
2. **Condition Erasure (断章 — fails "留得住")**: Headline numbers ("95.4% accuracy", "4.8 mS/cm conductivity") are copied without the enabling premises (temperature, dry atmosphere, dataset split, exclusion criteria, statistical assumptions) that make those numbers valid; absent details (e.g., code availability, sample size) are silently omitted or guessed.
3. **Unverifiable Citations (难回链 — fails "找得回")**: Citations degrade to vague references ("Section 3", "p. 4–6") or hallucinated page numbers and paraphrased quotes that fail audit against the actual PDF.
4. **Fragmented, Non-Reusable Prose (难复用 — fails "用得上")**: Output is one-off narrative text with duplicated concepts (`GNN` and `Graph Neural Network` listed separately), inconsistent fields across papers, and no distinction between machine-verified facts and human-judgment claims.

---

## 2. Five-Stage Grounded Pipeline

```text
/input/ (case.json, task.md, PDF/MD/DOCX/HTML/TXT)
   │
   ▼ [Stage 1: case_bootstrap.py]
   ├── /app/work/bootstrap_manifest.json   (files, SHA-256, language, questions, custom fields)
   └── /app/output/result.json             (early honest partial checkpoint preserving output_contract)
   │
   ▼ [Stage 2: index_paper.py]
   ├── /app/work/paper_index.json          (2-col ordered blocks, native sections, captions, acronyms, diagnostics)
   ├── /app/work/reading_outline.md        (compact navigation map + token-budgeted reading batches)
   └── /app/work/sections_text/sec_XX.txt  (annotated text with exact [pX_bYYY | p.X] tags)
   │
   ▼ [Stage 3: init_notes_scaffold.py]
   └── /app/work/notes_draft.json          (structure-locked native sections + Paper Card + acronym hints)
   │
   ▼ [Agent Authoring — Section-by-Section / Batched Reading]
   └── Populates 4 linked views in /app/work/notes_draft.json
   │
   ▼ [Stage 4: verify_notes.py]  ◄── deterministic 5-axis audit & surgical repair loop
   ├── /app/work/verification_report.json
   └── /app/work/verification_report.md    (exact JSON paths + repair hints)
   │
   ▼ [Stage 5: export_notes.py]
   ├── /app/output/structured_notes.md     (Obsidian/Logseq/Notion YAML + 6 structured sections)
   ├── /app/output/structured_notes.json   (full normalized JSON + verification_summary)
   ├── /app/output/knowledge_items.jsonl   (atomic searchable records for RAG / multi-paper synthesis)
   ├── /app/output/paper_card_row.csv      (1-row comparable spreadsheet export)
   └── /app/output/result.json             (complete contract-preserving Harbor result)
```

---

## 3. Core Algorithmic Choices

### 3.1 Multi-Column Reading Order & Margin Stripping (`index_paper.py`)
- **Repeating headers/footers**: For PDFs with >= 3 pages, text blocks inside the top 9.5% or bottom 9.5% of page height are digit-normalized (`Page 4` -> `page #`). Lines appearing on >= 40% of pages (or standalone page numbers) are stripped and recorded in `diagnostics.stripped_headers_footers` instead of corrupting cross-page paragraphs.
- **Band-segmented two-column reconstruction**: Blocks are categorized as `full` (spanning midline `0.42W..0.58W` or width > `0.58W`), `left` (`x1 <= 0.54W`), or `right` (`x0 >= 0.46W`). When `left` and `right` blocks exhibit vertical overlap (> 25 pt), full-width elements (titles, abstracts, wide tables/figures) act as horizontal band dividers; within each band, `left` blocks are sorted top-to-bottom followed by `right` blocks.
- **Cross-line hyphenation repair**: Joins line-end `[A-Za-z]-` + next-line `[a-z]` without hyphen while preserving known intentional compound prefixes (`solid-`, `non-`, `multi-`, `electro-`, `self-`, etc.).

### 3.2 Native Section Hierarchy Detection (`index_paper.py`)
Combines three signals without imposing IMRaD labels:
1. Explicit structural markup (Markdown `#`, HTML `<h1>-<h6>`, DOCX `Heading N`, LaTeX `\section`).
2. Academic numbering (`1`, `2.1`, `2.1.3`, `I.`, `A.`, `一、`, `第1章`, `Appendix A`) and canonical academic headings (English & Chinese).
3. Typography cues from PDF font metadata (median body font size ratio >= 1.12 or bold short heading lines).
Once a `References` / `Bibliography` / `参考文献` heading is entered, citation list items are locked out from spawning spurious sections until an explicit `Appendix` / `Supplementary` heading appears.

### 3.3 Five-Axis Deterministic Verification (`verify_notes.py`)
1. **Native Section Alignment**: Checks 100% coverage of required native sections, rejects fabricated `section_id`s, enforces monotonic native ordering, and flags placeholder text.
2. **Anchor & Quote Grounding**: Validates `paragraph_id`, `page`, and `section_id` against `paper_index.json`, and checks `evidence_quote` via exact normalized substring -> ordered ellipsis segments -> punctuation-stripped match -> high contiguous token overlap (>= 0.84 overlap + contiguous run >= 3). When mismatched, searches the entire index to suggest the true paragraph/page.
3. **Numeric Grounding**: Extracts significant numbers (decimals, percentages, scientific notation, unit-bearing values, numbers >= 10) from quantitative claims and verifies match within 0.5% tolerance (or fraction/percent equivalence) against the cited anchor paragraphs and linked captions.
4. **Acronym/Synonym Deduplication & Contradiction Detection**: Clusters acronyms extracted from `paper_index.json` (`Full Phrase (ACR)`) together with declared `aliases`; flags split duplicate items as `ERROR` and flags opposite-polarity claims on overlapping topics lacking distinct `conditions_of_validity` as `WARNING`.
5. **Discipline & Transparency**: Enforces `reported | not_reported | cannot_determine` (requiring `reason_if_unreported` for non-reported fields), requires `condition_boundaries` when findings exist, requires `verification_mode` (`machine_checkable | human_review_required`) on every item, and checks that scanned/encrypted/garbled diagnostics are explicitly disclosed in `uncertainty_and_conflicts`.

---

## 4. Runtime Dependencies & Fallback Chains

All scripts use Python 3 standard library plus graceful optional backends:

| Capability | Primary | Fallbacks |
| --- | --- | --- |
| PDF layout + font extraction | `pymupdf` (`import pymupdf`) | `pdfplumber` -> `pdftotext` CLI -> `pypdf` |
| Scanned PDF OCR | `pytesseract` + `tesseract` | `tesseract` CLI -> honest `scanned_no_ocr` diagnostic |
| PDF page rendering | `pymupdf` | `pdftoppm` CLI |
| DOCX extraction | `python-docx` | stdlib `zipfile` + `xml.etree.ElementTree` |
| HTML extraction | stdlib `html.parser` | — |
| Markdown / TXT / LaTeX / JSON | stdlib UTF-8 parsers | — |
| YAML / CSV / JSONL export | stdlib serializers | Zero external dependency required |

---

## 5. Known Boundaries & Non-Goals

- **Plots and non-text diagrams**: Numeric values encoded exclusively in scatter/bar plots without accompanying text or tables cannot be read from the text layer and are honestly flagged as `human_review_required` / `cannot_determine`.
- **Deep mathematical proofs**: `verify_notes.py` verifies theorem statements, assumption anchors, and extracted numbers, but formal proof correctness remains `human_review_required`.
- **No external network calls**: All processing is 100% local and deterministic against the provided case files.
