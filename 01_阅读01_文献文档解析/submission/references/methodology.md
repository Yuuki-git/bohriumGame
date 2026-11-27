# Parsing Methodology & Algorithms

This reference documents the deterministic algorithms implemented in `/skills/weekly-skill/scripts/` so agents and reviewers can audit how each parsing challenge is solved.

## 1. Span Clustering & Horizontal Line Splitting (`layout_extractor.py`)

Standard PDF text extractors frequently merge left-column and right-column text on the same Y baseline into a single block or line. To prevent column interleaving:

1. **Span-level ingestion**: Extract raw text spans with exact `bbox`, `font`, `size`, `flags`, and `origin` baseline.
2. **Script-tolerant vertical clustering**: Group spans into horizontal visual rows when vertical overlap `>= 20%` or vertical center distance `<= 0.42 * max_height` (`0.55 * max_height` for smaller superscript/subscript spans so exponents stay attached to their parent line).
3. **Intra-line gutter splitting**: Sort spans left-to-right within each row. Split whenever horizontal gap exceeds `max(18pt, 2.0 * dominant_font_size)`, with an explicit exception preserving right-margin numbered equation tags (`(1)`, `(2.3)`, `[1]`) attached to their equation expression.

## 2. Running Header, Running Footer & Footnote Separation

1. **Cross-page signature clustering**: Every line in the top margin (`y1 <= 0.125 * H`) or bottom margin (`y0 >= 0.875 * H`) is normalized by replacing digits with `<N>` and binning its normalized vertical position `round(y0 / H * 25)`.
2. **Suppression into `running_elements`**: Normalized signatures repeating across `>= 2` pages in the same margin band—plus standalone page numerals in extreme top/bottom margins—are removed from body prose and stored in `running_elements` with role `running_header`, `running_footer`, or `page_number`. Detected numerals populate `printed_page_label`.
3. **Footnote isolation**: Horizontal vector rules (`35pt <= width <= 0.65 * W`, `height <= 3pt`) in the lower 38% of the page combined with smaller font size (`<= 0.88 * body_size`) and footnote markers (`*`, `†`, `‡`, `1`, `[1]`, `a`) isolate page footnotes into `footnotes` before prose grouping.

## 3. Mixed-Span & Multi-Column Reading Order

1. **Gutter detection via X-projection**: Project column-width candidate lines (`0.14 * content_w <= width <= 0.54 * content_w`, `len >= 12`) onto a 2pt horizontal occupancy histogram. Interior valleys (`<= 6%` of peak occupancy, width `>= 8pt`) with at least 4 lines and `>= 40pt` vertical spread on both sides identify true 2-column (1 central gutter) or 3-column (2 balanced gutters) grids without being fooled by narrow multi-column tables.
2. **Alternating Band Decomposition**:
   - Any line crossing a detected gutter by `> 10pt` on both sides is tagged `is_spanning: true` (`column_index: -1`), capturing full-width titles, author blocks, abstracts, wide figures, and wide tables.
   - Contiguous spanning lines partition the page vertically into alternating `spanning` bands and `multi_column` bands.
   - Spanning bands sort strictly by `(y0, x0)`; multi-column bands sort strictly by `(column_index, y0, x0)`.
   - Thus column 0 finishes completely before column 1 begins in each multi-column band, while mid-page wide tables/figures stay anchored in exact vertical order.
3. **Cross-column & cross-page continuation**: Adjacent body blocks across columns (`col c -> col c+1`) or pages (`page p -> page p+1`) are linked (`continued_from`, `continued_to`, `stitched_paragraphs`) when the predecessor lacks terminal punctuation or ends with a word-break hyphen and the successor continues with matching body font size and lowercase/CJK continuation.

## 4. Typography, Formulas & Symbol Fidelity

1. **Superscript / Subscript recovery**: Within each line, short spans (`<= 24` chars) with `size <= 0.86 * dominant_size` are formatted as `^{...}` when PyMuPDF's superscript bit is set or `(dominant_baseline - span_baseline) >= max(1.4pt, 0.16 * dominant_size)`, and as `_{...}` when `(span_baseline - dominant_baseline) >= max(1.0pt, 0.12 * dominant_size)`. Both formatted `text` and raw `raw_text` are preserved.
2. **Ligature & Symbol normalization**: Repairs Unicode presentation ligatures (`fi`, `fl`, `ffi`, `ffl`, `st`), normalizes thin/NBSP spaces, strips soft hyphens, and maps legacy `Symbol`-font Greek/math codepoints safely.
3. **Explicit garble auditing**: Unmapped PUA characters (`U+E000–U+F8FF`), `\ufffd`, and `(cid:N)` tokens are counted per block and page; blocks exceeding the threshold are tagged `garbled_glyph` rather than silently corrupted or guessed.

## 5. Complex & Cross-Page Table Reconstruction (`table_extractor.py`)

1. **Ruled tables, stroke-artifact pruning & span-clipped cell text**: Runs `pymupdf.find_tables()` (or `pdfplumber` fallback) for grid geometry, then extracts every cell's text directly via span-level `get_text("dict", clip=cell_rect)` instead of PyMuPDF's char-level `Table.extract()` (which can mis-sort decimal points and hyphens such as `0.96 -> 096 .` on TrueType fonts). Removes spurious `<= 8pt` completely empty columns created by vertical rule stroke widths and infers `colspan`/`rowspan` from identical cell bboxes and `None` merge continuations.
2. **Booktabs / three-line academic tables**: Groups aligned horizontal vector rules (`toprule`, `midrule`, `bottomrule`, plus interior `cmidrule` segments) into candidate table envelopes not already covered by ruled detection. Uses the midrule Y-coordinate to determine exact `header_rows`, computes a 1pt X-projection on body rows to infer column boundaries, and detects multi-column spanning headers (`colspan > 1`) automatically.
3. **Caption/footnote pairing & cross-page stitching**: Matches nearest `Table N` caption and bottom notes, detects `Table N (continued)` / `续表` or compatible page-boundary continuation tables, deduplicates repeated continuation headers, and outputs `matrix`, `cells`, `html` (with `rowspan`/`colspan`), and GFM `markdown`.
4. **Raster table honesty**: Unmatched `Table N` captions paired with large raster images are marked `extraction_mode: "image_only"` with a 300-DPI PNG crop and zero fabricated cells.

## 6. Targeted OCR Preprocessing & Confidence Gating (`ocr_fallback.py`)

1. Pages triaged as `scanned_image_only`, `hybrid_needs_ocr`, or `garbled_font` are rendered at 300 DPI (`pymupdf` -> `pdftoppm`).
2. Images undergo PIL/numpy grayscale, 1% autocontrast, sharpening, and pure-numpy Otsu soft binarization.
3. Vertical ink projection checks for a clean 2-column central gutter (`width >= 1.5%` of page width with substantial ink on both halves); if present, left and right columns are OCR'd independently to prevent cross-column OCR scrambling.
4. Tesseract TSV output supplies exact word-level confidence scores (`>= 75%` -> `reported`, `< 75%` -> `ocr_low_confidence`, missing engine -> `image_only` with preserved PNG render).
