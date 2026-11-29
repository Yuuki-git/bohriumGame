# Edge-Case Handling & Failure Recovery Playbook

This guide specifies deterministic handling for noisy, incomplete, or non-standard scientific inputs so the pipeline remains honest, stable, and verifiable.

## 1. Missing Text Layer / Scanned PDF Pages

- **Detection**: `segment_source.py` checks per-page extractable character counts and raster image presence. Any page with `< 35` non-whitespace characters is classified as `image_only`.
- **Action**:
  1. If `tesseract` / `pytesseract` is available in the container, you may re-run `segment_source.py --ocr` to attempt OCR recovery.
  2. OCR-recovered units carry `quality_flags: ["ocr_derived"]` (plus `"ocr_low_confidence"` if mean confidence `< 75%`). Always inspect digits, units, and formulas carefully and retain `[OCR_LOW_CONFIDENCE]` / `[MANUAL_REVIEW]` if any doubt remains.
  3. If OCR is unavailable or yields unreadable output, NEVER fabricate page content. Preserve the unit with `[IMAGE_ONLY]` in `target_text` and `uncertainty_flags`, ensure it appears in `manual_review_checklist.md`, and keep `result.json` `status` honest (`"partial"` if major content is unreadable, or `"completed"` with explicit `uncertainty` records if only an auxiliary figure/scan page is image-only).

## 2. Image-Only Formulas, Tables, and Figures Inside Mixed Pages

- **Detection**: On pages that have extractable text PLUS embedded raster images (visible in `extraction.page_diagnostics[i].image_count`), equations or complex tables are sometimes rendered as bitmap images and absent from extracted text.
- **Action**:
  - If prose references `Table 2` or `Eq. (3)` whose body never appears as a text unit, do NOT invent the missing equation or table values.
  - Record an explicit `[IMAGE_ONLY]` / `[UNVERIFIED]` note in the referencing unit's `rationale` and `uncertainty_flags` (e.g., `"[UNVERIFIED] Eq. (3) appears to be rendered as an image in the PDF and was not extracted as text"`).

## 3. Blurry Scans & OCR Noise / Garbled Characters

- **Detection**: `segment_source.py` tags units containing replacement glyphs (`\ufffd`) or high non-standard character density with `truncated_or_garbled`.
- **Action**:
  - Translate only what is clearly supported by context.
  - Wrap unrecoverable fragments with `[MANUAL_REVIEW]` / `[OCR_LOW_CONFIDENCE]` and quote the raw corrupted characters in `rationale`.

## 4. Two-Column Layouts, Cross-Page Splits, and Hyphenation Artifacts

- **Handled automatically by `segment_source.py`**:
  - Column-aware reading order separates full-width titles/abstracts/figures from left/right column vertical bands.
  - Running headers, footers, and margin page numbers repeated across pages are stripped before segmentation.
  - Cross-line hyphenation (`photo-\ncatalytic` → `photocatalytic`) is repaired while retaining genuine compound hyphens (`state-of-the-art`).
  - Paragraphs split across column or page boundaries without terminal punctuation are stitched into a single coherent unit flagged `cross_page_merged` / `cross_column_merged`, preserving multi-page spans (`pages: [1, 2]`).
- **Verification**: If a PDF has an exotic 3-column or boxed sidebar layout where block ordering looks slightly off, inspect `units.json` before translating and note any layout caveat in `rationale`.

## 5. Unparseable or Broken References

- **Action**:
  - Keep `unit_type: "reference"` entries aligned 1-to-1 without dropping entries.
  - Preserve authors, years, journal abbreviations, volumes, page numbers, and DOIs verbatim.
  - If a reference entry is corrupted/truncated in source text, append `[TRUNCATED_SOURCE]` / `[UNVERIFIED]` rather than inventing missing authors or page numbers.

## 6. Mixed-Language Source Passages

- **Detection**: Units containing substantial proportions of both Chinese and English are tagged `mixed_language`.
- **Action**:
  - Translate into the unified target language requested by the case while keeping established English acronyms/symbols, proper nouns, or case-glossary terms consistent.
  - If a segment is already in the target language (e.g., Chinese abstract inside an English paper being translated EN→ZH), preserve it cleanly without redundant distortion and note `"Source unit already in target language; verified for terminology consistency"` in `rationale`.

## 7. Truncated or Corrupted Source Files

- **Action**:
  - If a PDF fails to open in `pymupdf`, `segment_source.py` automatically falls back through `pdfplumber` → `pdftotext` → `pypdf`.
  - If all backends fail or yield 0 characters, export `result.json` with `status: "blocked"`, exact error details in `status_reason` and `uncertainty`, and NEVER fabricate translation text.
  - If the file cuts off mid-sentence at EOF, translate up to the exact cut-off, append `[TRUNCATED_SOURCE]`, and document the truncation in `uncertainty`.

## 8. Partial Range Requests & Huge Papers Under Execution Budget

- **Partial Range Requests**: When `case.json` or `task.md` asks to translate only a specific section, page range, or paragraph range, pass `--pages`, `--sections`, or `--unit-range` to `prepare` / `segment_source.py`. Out-of-scope units remain indexed in `units.json` (`in_scope: false`) for document context without wasting tokens.
- **Huge Papers (64 Requests / 900s / 16384 Tokens Budget)**:
  - Short/medium inputs (`<= 30` units & `<= 9000` chars) automatically use Quick Single-Batch mode (`batch_01.json`); long papers automatically widen batch sizes against `--max-batches 18` (`effective_max_chars` up to 11000) so the full workflow finishes comfortably within budget while reserving requests for audit and Pass-2 reflection repair.
  - Write EVERY completed batch immediately to `/app/work/translations/batch_XX.json` and periodically run `export --allow-partial` if time/budget gets tight so `/app/output/result.json` always holds an honest, compact deliverable.
