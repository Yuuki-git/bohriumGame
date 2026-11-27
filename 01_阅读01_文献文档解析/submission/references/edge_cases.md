# Edge-Case & Failure Handling Reference

Scientific PDFs from journals, preprints, theses, and archival scans exhibit frequent structural anomalies. This guide specifies exact detection rules and mitigation procedures.

## 1. Encrypted or Password-Protected PDFs

- **Detection**: `pdf_triage.py` inspects `doc.is_encrypted` / `doc.needs_pass` (PyMuPDF), `reader.is_encrypted` (pypdf), or `pdfinfo` stderr.
- **Action**:
  - Attempt empty password `""` once to handle owner-permission-only PDFs that allow reading without a user password.
  - If authentication fails, stop extraction immediately, record `status: "blocked"` and an `uncertainty` item with `category: "encrypted_or_blocked"`, and preserve all `output_contract` fields. Never attempt password cracking or fabrication.

## 2. Corrupted, Truncated, or Non-PDF Inputs

- **Detection**: File missing, zero bytes, or open failure across backends.
- **Action**: Record file path, size, SHA-256 (if file exists), and exact parser error in `sources` and `uncertainty`; emit `status: "blocked"`.

## 3. Scanned / Image-Only PDFs (Zero Text Layer)

- **Detection**: `char_count < 30` and (`image_coverage >= 0.30` or `image_count >= 1`).
- **Action**:
  - `ocr_fallback.py` renders each flagged page at 300 DPI and applies autocontrast + Otsu binarization + 2-column split detection.
  - If `tesseract` or `pytesseract` is installed, run TSV-mode OCR and gate by word confidence (`>= 75%` -> `reported`, `< 75%` -> `ocr_low_confidence`).
  - If no OCR binary is available in the container, keep the 300-DPI PNG in `/app/output/previews/` and mark `status: "partial"` with `uncertainty[].category = "image_only"`.

## 4. Garbled Fonts (CID / PUA / Mojibake / Missing ToUnicode CMap)

- **Detection**: `analyze_garble()` flags blocks or pages with `>= 5` unmapped chars and `garble_ratio >= 4%`, OR `garble_ratio >= 8%`, OR `>= 3` `(cid:N)` tokens.
- **Action**:
  - Do NOT guess missing words from context.
  - Mark affected blocks with `provenance.status = "garbled_glyph"` and log exact `page`, `block_id`, and `bbox` in `uncertainty`.
  - Automatically route flagged pages into `ocr_fallback.py` (300-DPI render + OCR if available) and render equation crops when display equations contain garbled glyphs.

## 5. Image-Only / Rasterized Tables

- **Detection**: A `Table N` caption has no extracted vector/text grid within 75pt above/below, and a raster image (`area >= 4000 pt^2`) sits adjacent to the caption.
- **Action**:
  - Emit a table entry with `extraction_mode: "image_only"`, `requires_visual_or_ocr_verification: true`, `matrix: []`, and a 300-DPI crop under `/app/output/previews/table_p{p}_t{idx}_image_only.png`.
  - Set final `status: "partial"` and log an `image_only` uncertainty item.

## 6. Rotated or Landscape Pages

- **Detection**: `pdf_triage.py` records `page.rotation` (`0`, `90`, `180`, `270`) and rendered `width`/`height` (PyMuPDF's `page.rect` reflects upright visual geometry automatically).
- **Action**: Wide landscape table pages naturally fail the balanced 2-column prose test and are processed as single-column spanning layouts, keeping wide tables intact.

## 7. Multi-Language (English + Chinese / CJK) Papers

- **Handling**:
  - Heading classifier recognizes both English (`1.1`, `II.A`, `Introduction`, `References`) and Chinese (`第一章`, `一、`, `摘要`, `引言`, `方法`, `结果`, `讨论`, `结论`, `参考文献`) structures.
  - Caption matcher recognizes `Table`/`Tab.`/`表` and `Figure`/`Fig.`/`图`, plus `续表` / `(续)` continued tables.
  - Line joiner suppresses artificial spaces between adjacent CJK characters while keeping normal spaces for Latin words.
  - `ocr_fallback.py --lang auto` automatically selects `eng+chi_sim` when both Tesseract traineddata packs are installed.

## 8. Printed Page Numbers Differing from PDF Page Index

- **Example**: A journal article spans printed pages `142–151` inside a 10-page PDF (PDF indices `1–10`), or front matter uses Roman numerals (`i–iv`).
- **Action**: Every block, table, equation, caption, and footnote stores BOTH `page_pdf_index` (1-based PDF index, always deterministic) and `printed_page_label` (from PDF `/PageLabels` or detected margin numerals).

## 9. Large PDFs (> 40 Pages) under 900s Timeout

- **Detection**: `triage.summary.large_document_mode == true`.
- **Action**:
  - Vector text & layout extraction is fast (~20–80ms/page in PyMuPDF). Run full-document triage first.
  - If many pages require OCR, pass `--pages <range>` targeting task-relevant pages (e.g. abstract, methods, key tables/results) first, save an honest partial deliverable, and expand page coverage iteratively within the remaining time budget.
