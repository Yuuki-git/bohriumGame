# Provenance Anchor & Quote Grounding Conventions

Fine-grained, machine-verifiable provenance ("找得回") guarantees that every claim in a structured note can be traced back to the exact paragraph, page, section, and visual element of the source paper.

---

## 1. Anchor Object Structure (JSON)

Every anchor in `notes_draft.json` and `structured_notes.json` MUST use this schema:

```json
{
  "doc_id": "d1",
  "section_id": "sec_04",
  "page": 3,
  "paragraph_id": "p3_b007",
  "figure_id": "Fig. 2",
  "table_id": null,
  "equation_id": null,
  "evidence_quote": "reached an ionic conductivity of 4.8 mS cm-1 at 25 C under dry Ar atmosphere"
}
```

### Field Rules

1. **`doc_id`**: Document identifier from `paper_index.json` (`"d1"` for single-document cases; `"d1"`, `"d2"`, ... for multi-document cases).
2. **`section_id`**: Exact native `section_id` containing the paragraph (e.g., `"sec_04"` or `"d2_sec_01"`). Must match the paragraph's indexed `section_id` (or its direct parent section).
3. **`page`**: 1-based integer page number matching `paper_index.json` for PDF sources, or **`null`** for non-PDF sources (JATS XML, `material.json`, Markdown, HTML, DOCX, LaTeX, TXT, inline `case.json`) paired with honest `location_type` (never fabricate `p.1` on non-PDF inputs!).
4. **`paragraph_id`**: Exact block ID printed at the start of every line in `sections_text/{section_id}.txt`:
   - PDF single-document format: `p{page}_b{block_index:03d}` (e.g., `p1_b004`, `p12_b019`); multi-document: `{doc_id}_p{page}_b{block_index:03d}`.
   - Non-PDF format: native JATS/`material.json` `paragraph_id` (e.g., `abs-p1`, `mat_p01`) or `b{block_index:03d}` (`{doc_id}_...` in multi-document cases).
5. **`figure_id` / `table_id` / `equation_id`** (optional): Include whenever the anchored paragraph discusses or captions a specific visual/mathematical element (e.g., `"Fig. 2"`, `"Table 1"`, `"Eq. (3)"`).
6. **`evidence_quote`** (mandatory):
   - A short verbatim excerpt (typically 8–35 words, or 15–80 Chinese characters) copied directly from the cited paragraph in `sections_text/{section_id}.txt`.
   - For non-Chinese papers summarized in Chinese, **ALWAYS keep `evidence_quote` in the original source language** so `verify_notes.py` can match it deterministically against `paper_index.json`!
   - If you omit middle clauses from a long sentence, join segments with `...` — `verify_notes.py` checks that every segment appears in order inside the cited paragraph.

---

## 2. Human-Readable Inline Anchor Syntax (Markdown)

`export_notes.py` renders anchors in `structured_notes.md` as:

- Single document, text only:
  `` `[sec_04 | p.3 | p3_b007]` "reached an ionic conductivity of 4.8 mS cm-1 at 25 C under dry Ar atmosphere" ``
- With figure/table/equation:
  `` `[sec_04 | p.3 | p3_b008 | Fig. 2]` "Fig. 2 shows the Arrhenius plot across 25-80 C..." ``
- Multi-document case:
  `` `[d2 | d2_sec_02 | p.4 | d2_p4_b005 | Table 1]` "..." ``

---

## 3. Deterministic Grounding Rules (`verify_notes.py`)

`verify_notes.py` verifies every anchor through four escalating checks:

1. **Structural Identity Check**:
   - `paragraph_id` must exist in `paper_index.json`.
   - `page` must equal `paragraph["page"]`.
   - `section_id` must equal `paragraph["section_id"]` (or its `parent_section_id`).
2. **Verbatim Quote Grounding Check** (in order of strictness):
   - *Exact normalized substring*: lowercased, Unicode NFKC + ligature-normalized (`fi`/`fl`), whitespace-collapsed match.
   - *Ordered ellipsis match*: if quote contains `...` or `…`, every segment (>= 4 chars) must appear in order in the paragraph.
   - *Punctuation-stripped match*: alphanumeric/CJK sequence (>= 8 chars) matches verbatim (handles stray PDF kerning spaces).
   - *High contiguous token overlap*: token coverage `>= 0.84` AND longest contiguous matching token run `>= min(3, len(quote_tokens))` (tolerates minor OCR noise while strictly rejecting paraphrased or hallucinated quotes).
   - When a quote fails, `verify_notes.py` searches all other paragraphs and prints a direct repair hint if the quote belongs to a different paragraph/page!
3. **Numeric Grounding Check**:
   - Every quantitative number (decimals, percentages, scientific notation, unit-bearing numbers, and numbers >= 10 excluding structural refs and citation years) written in a finding/evidence/condition claim must match a numeric value present in the cited anchor paragraph(s) (or its linked figure/table caption).
   - If a finding synthesizes numbers from two different paragraphs, attach **both paragraphs** as anchors!
4. **Granularity Discipline**:
   - Never cite an entire section or whole paper as `"p.1-12"` when a specific paragraph exists.
   - Attach multiple granular anchors (`anchors: [a1, a2]`) whenever a Paper Card field or Condition Boundary integrates evidence across multiple paragraphs.
