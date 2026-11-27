# Edge Cases & Exception Handling Playbook

Real scientific corpora frequently exhibit extraction hazards, incomplete metadata, visual-only results, or internal contradictions. Never silently patch over these issues or hallucinate missing details. Follow the exact protocol below for each scenario.

---

## 1. Scanned / Image-Only PDF (No Text Layer)
- **Detection**: `extract_source.py` flags `extraction_status: "scanned_or_image_only"` when average extracted characters per page `< 60` and embedded page images exist.
- **Automated Recovery**: If `pytesseract` + `tesseract` binary are installed in the runtime, `extract_source.py --ocr` renders pages via PyMuPDF and runs OCR, tagging every OCR-derived paragraph with `extraction_method: "ocr"` and reducing maximum confidence to `medium` (unless numbers are crystal clear and cross-checked).
- **Fallback When OCR Unavailable or Unreadable**:
  - Do **NOT** invent paper claims from the filename or task label.
  - Record an explicit entry in `uncertainty` with `category: "unreadable_scanned_pdf"` and `handling: "manual_ocr_or_visual_review_required"`.
  - If no readable source documents remain, export `result.json` with `status: "unverifiable"` (or `"partial"` if other readable documents succeeded) and clear `status_reason`.

## 2. Encrypted, Corrupted, or Missing Source Files
- **Detection**: `case_bootstrap.py` / `extract_source.py` detects missing referenced paths, zero-byte files, password-locked PDFs (`doc.is_encrypted`), or garbled encoding (`garbled_ratio > 0.25`).
- **Action**:
  - Log the exact filename, error code, and byte size in `sources[]` and `uncertainty[]`.
  - Continue processing all healthy files in the case rather than crashing the entire run.
  - Mark final `result.json` as `"partial"` (if some sources succeeded) or `"failed"`/`"unverifiable"` (if zero sources are readable).

## 3. Evidence Spanning Figures, Plots, or Complex Tables (`visual_figure_only`)
- **Detection**: Prose states `"As shown in Fig. 3b, performance drops sharply above 400 K"` without stating exact coordinates in text, or numbers live in an image-embedded table.
- **Action**:
  - Record `figure_id` / `table_id` explicitly in `evidence`.
  - Bind `evidence_span` to the verbatim prose/caption sentence that references the figure/table.
  - Set `evidence_type: "visual_figure_only"` (if visual inspection is needed to verify exact values) and **never guess exact bar-chart/curve numbers** not written in the text or caption!
  - Add an entry to `uncertainty[]` (`category: "cross_figure_visual_dependency"`) noting what visual verification is needed.

## 4. Missing Bibliographic Provenance (No DOI, Year, Authors, or License)
- **Detection**: Preprints, anonymized review manuscripts, internal technical notes, or plain `.md`/`.txt` excerpts often omit DOI, publication year, authors, or license.
- **Action**:
  - Populate every genuinely unverified bibliographic field with the exact string `"not_reported"`.
  - Record `category: "missing_provenance_metadata"` in `uncertainty[]` listing which fields were absent from the source.
  - **Strictly forbidden**: guessing a DOI from memory, inserting the current year (`2026`) as publication year, or filling `"Unknown Author"` instead of `"not_reported"`.

## 5. Assertion Cannot Find Sufficient Verbatim Support in Source
- **Detection**: A task asks about a topic or candidate claim that is absent or only vaguely alluded to in the provided document.
- **Action**:
  - **Do NOT emit a fabricated Nanopublication** with an irrelevant quote.
  - Omit the unsupported assertion from `nanopublications` (or if the task explicitly asks to audit a pre-supplied claim list, emit `polarity: "uncertain"`, `confidence: "uncertain"`, and log it as unsupported in `uncertainty[]` and `nanopubs_report.md`).
  - Document the unsupported question/claim explicitly in `uncertainty[]` (`category: "insufficient_evidence_in_source"`).

## 6. Assertion–Evidence Contradiction / Misrepresentation
- **Detection**: Either an input claim to verify contradicts the paper, OR an extracted draft assertion disagrees with `evidence_span` in numbers, polarity, or causal strength.
- **Action**:
  - During construction: `audit_nanopubs.py` catches numeric mismatches (`EVID_NUMERIC_CONFLICT`), polarity flips (`PRED_POLARITY_CONFLICT`), and causal upgrades (`PRED_CAUSAL_UPGRADE`). Fix the assertion to match the verbatim evidence faithfully, and record the correction in `change_records`.
  - When auditing external claims against a paper: emit `evidence_type: "conflicting_evidence"` and use predicate `contradicts` (or correct polarity) with explicit numeric delta in `confidence_rationale`.

## 7. Conflicting Findings Within a Paper or Across Papers
- **Detection**: Subgroup A shows an increase (`+18%, p = 0.004`) while Subgroup B shows no effect (`p = 0.71`), or Paper 1 contradicts Paper 2.
- **Action**:
  - Emit **separate atomic Nanopublications** with explicit `conditions_and_scope` distinguishing the subgroups or studies.
  - Optionally emit an epistemic linking assertion using predicate `contradicts` referencing the conflicting claim.
  - Log a `category: "conflicting_findings"` item in `uncertainty[]` so downstream consumers do not blindly collapse them.

## 8. Negative / Null Results
- **Detection**: Evidence reports `"no significant difference"`, `"did not alter"`, `"failed to improve (p = 0.58)"`.
- **Action**:
  - Preserve negative/null results as first-class Nanopublications! Do not drop them or mislabel them as `positive`.
  - Use predicate `has_no_significant_effect_on` (or `comparable_to` for non-inferiority) with `polarity: "null_no_effect"` and exact p-value/CI in `quantitative_values`.

## 9. Multi-Column Layouts, Footnotes, and Hyphenation Artifacts
- **Detection**: Two-column journal PDFs often interleave left/right column text if read naively, or split words across line breaks (`inhi-\nbits`).
- **Action**:
  - `extract_source.py` sorts PyMuPDF text blocks by column band (detecting 2-column page geometry), strips repeated page headers/footers, and rejoins soft line-break hyphens cleanly while preserving original punctuation and numbers.
  - Always anchor `evidence_span` verbatim to the indexed `source_index.json` text so `audit_nanopubs.py` verifies exact span alignment.

## 10. Multilingual / Chinese–English Scientific Materials
- **Action**:
  - Keep `evidence_span` **strictly in the original source language** (do not translate the quote!).
  - Keep controlled `predicate` IDs in canonical English from `references/predicate_vocabulary.json` for machine interoperability.
  - Write `assertion_text`, `conditions_and_scope`, and `confidence_rationale` in the language requested by `task.md` (defaulting to the primary language of the source/task) while preserving exact technical terms, symbols, and numbers from the original text.
