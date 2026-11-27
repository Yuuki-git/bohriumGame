# Methodology, Architecture & Runtime Provenance

## 1. Design Philosophy: Why Deterministic Scaffolding Beats Prompt-Only Translation

Baseline LLM translation of scientific literature routinely suffers from four structural failure modes:
1. **Terminology Drift**: A term translated one way in the Abstract drifts into synonyms in Methods, Figure Captions, Table Headers, or Conclusions—especially across multi-turn long-paper translations.
2. **Paragraph Loss & Layout Scrambling**: Naive PDF text extraction interleaves 2-column text lines, leaves running headers/page numbers embedded inside sentences, splits cross-page paragraphs, and drops captions or table headers.
3. **Silent Semantic & Numeric Corruption**: Subtle mutations—digit transpositions (`12.4` → `14.2`), dropped citation indices (`[1, 2]`), shifted figure/table numbers, or flipped negations/restrictions (`did not exhibit significant...`, `only under anaerobic conditions`)—produce fluent but scientifically wrong prose.
4. **Unverifiable & Overconfident Output**: Plain prose translations lack unit-to-source anchors and silently guess over scanned/image-only pages or corrupted text.

This Skill addresses all four failure modes with a **six-stage deterministic pipeline** separating *structural extraction, terminology governance, and programmatic verification* (executed by reproducible Python CLI scripts) from *domain-faithful scientific translation* (executed by the LLM Agent on clean, bounded, scaffolded batches):

```text
/input (case.json, task.md, PDF/MD/DOCX/HTML/TXT, optional glossary)
   │
   ▼  [1] case_bootstrap.py        -> /app/work/manifest.json + early partial /app/output/result.json
   ▼  [2] segment_source.py        -> /app/work/extracted/units.json (layout-aware immutable unit IDs)
   ▼  [3] build_glossary.py        -> glossary_candidates.json -> Agent confirmation -> glossary_locked.json
   ▼  [4] plan_chunks.py           -> /app/work/chunks/batch_XX.json + batch_XX_scaffold.json
   ▼  [5] Agent Batch Translation  -> /app/work/translations/batch_XX.json (checkpointed per batch)
   ▼  [6] audit_translation.py     -> audit_report.json / .md -> surgical repair of CRITICAL/ERROR units
   ▼  [7] export_bilingual.py      -> /app/output/{bilingual_translation.md/.json, glossary.md/.json,
                                                   manual_review_checklist.md, audit_report.*, result.json}
```

## 2. Core Algorithmic Components

### 2.1 Layout-Aware Segmentation (`segment_source.py`)
- **Multi-column Reading Order**: Using `pymupdf` span/block bounding boxes, each page's blocks are classified as `full` (spanning centerline or width > 56% of page width), `left`, or `right`. When left and right columns vertically overlap, the page is segmented into vertical bands separated by full-width elements (titles, abstracts, wide figures/tables), reading `left` top-to-bottom then `right` top-to-bottom within each band.
- **Header/Footer Stripping**: Blocks in the top/bottom 8.5% margin band that match pure page numbers or repeat across ≥ 2 pages (digit-normalized) are stripped cleanly.
- **Hyphenation & Cross-Page Stitching**: Wrapped lines ending in `-` followed by lowercase text are re-joined (preserving true hyphenated compounds such as `self-`, `non-`, `state-of-the-art`). Adjacent body paragraphs lacking terminal punctuation across column/page breaks are stitched and explicitly flagged (`cross_page_merged` / `cross_column_merged`).
- **Scanned Page Detection**: Pages with `< 35` extractable characters are never silently dropped; they either invoke optional OCR (`--ocr`, tagged `ocr_derived`/`ocr_low_confidence`) or emit an explicit `image_only` unit.

### 2.2 Terminology Mining & Priority Locking (`build_glossary.py`)
- Extracts acronym-definition pairs (`Full Phrase (ACR)` with initial-letter alignment), recurring technical 2–3 word n-grams, and chemical/symbol codes.
- Computes cross-section occurrence maps (`section_buckets`: `title`, `abstract`, `body`, `caption`, `table`, `conclusion`) to prioritize terms most vulnerable to cross-section drift.
- Merges any case-supplied glossary (`.json`, `.csv`, `.tsv`, `.md`, inline `case.json`/`task.md`) with `priority: "mandatory"` so case terminology rules can never be overwritten by automated guesses.

### 2.3 Deterministic 6-Pillar Auditor (`audit_translation.py`)
Every translated unit is audited programmatically across six orthogonal checks:
1. **Bijection & Completeness**: Exact 1-to-1 unit coverage, zero duplicates/unknowns, empty-target detection, untranslated leakage check.
2. **Locked Terminology Enforcement**: Boundary-safe regex/substring verification across every occurrence unit, tracking per-bucket consistency (`title`/`abstract`/`body`/`caption`/`table`/`conclusion`).
3. **Protected Token Preservation**: Cross-lingual canonicalization of numbers, `±` uncertainties, percentages, `p`-values / `R^2`, scientific units (including `mmol g^-1 h^-1` ↔ `mmol·g⁻¹·h⁻¹` and time/temp unit synonyms), expanded citation indices (`[1, 3-5]` → `1,3,4,5`), canonical figure/table/equation cross-references (`Fig. 1` ↔ `图1`, `Table 2` ↔ `表2`, `Eq. (1)` ↔ `式(1)`), and verbatim DOIs/URLs.
4. **Polarity, Limitation & Contrast Guard**: Bidirectional EN↔ZH cue matrices catching flipped statistical non-significance (`CRITICAL`), omitted strong negations (`ERROR`), omitted exclusive scope qualifiers (`ERROR`), and omitted contrast pivots (`WARNING`).
5. **Length Ratio & Sentence-Collapse Guard**: Flags suspicious EN↔ZH length compression indicative of summarizing instead of translating.
6. **Verifiability & Honest Uncertainty**: Verifies `image_only` and `ocr_low_confidence` units carry mandatory uncertainty tags and compiles `manual_review_items`.

## 3. Value Boundaries & Limitations

- **What deterministic auditing catches reliably**: Missing/duplicated paragraphs, locked terminology drift, numeric/percentage/p-value/unit mutations, dropped citations or figure/table numbers, missing negation or scope-restriction markers, severe truncation/summarization, and unflagged scanned pages.
- **What still requires LLM / human judgment**: Subtle semantic nuances that preserve surface tokens (e.g., inverted causal direction between two noun phrases when causality cue is still present), idiomatic academic fluency, and visual reading of raster-only charts/formulas when OCR is unavailable.
- **No Fabricated Benchmarks**: Actual comparative gains against baseline agents are measured exclusively by the evaluation harness on fixed unseen scientific cases; this Skill reports only real per-run deterministic audit metrics observed on the current document.

## 4. Runtime Dependencies & Backend Fallbacks

All scripts target **Python 3.9+** using only the standard library as mandatory baseline, with graceful multi-backend probing:

| Capability | Primary Backend | Fallbacks | Behavior When Missing |
| --- | --- | --- | --- |
| PDF Extraction | `pymupdf` (`import pymupdf`) | `pdfplumber` → `pdftotext` → `pypdf` | Reports `status: "blocked"` cleanly |
| Scanned Page OCR | `pytesseract` + `tesseract` | None (honest `[IMAGE_ONLY]` unit) | Flags unit `[IMAGE_ONLY]` + adds to checklist |
| DOCX Extraction | `python-docx` | — | Required only for `.docx` inputs |
| MD / TXT / HTML / JSON / TEX | Python stdlib (`re`, `json`, `html.parser`) | Built-in | Always available |
