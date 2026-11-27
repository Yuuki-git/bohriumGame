# Edge Cases & Exception Handling Playbook

Real scientific corpora contain messy PDFs, non-standard structures, and incomplete inputs. Follow these deterministic procedures whenever `index_paper.py` or `verify_notes.py` flags an exception.

---

## 1. Scanned / Image-Only PDFs

- **Detection**: `paper_index.json` flags `quality == "scanned_or_image_only"` when a page has `< 35` alphanumeric/CJK characters and embedded image(s). Document status becomes `scanned_no_ocr` or `partial_quality_issues`.
- **Automatic Handling**:
  - If `tesseract` / `pytesseract` is installed in the runtime container, `index_paper.py` automatically renders scanned pages at 200 DPI and runs OCR (`eng+chi_sim` with `eng` fallback), tagging recovered blocks with `extraction_source = "ocr"`.
  - If OCR is unavailable or yields insufficient text, `index_paper.py` preserves a clean diagnostic and `init_notes_scaffold.py` auto-populates an `ocr_or_visual_gap` record in `uncertainty_and_conflicts`.
- **Authoring & Contract Rules**:
  - For OCR-recovered paragraphs: set `verification_mode = "human_review_required"` on every dependent claim and note OCR provenance.
  - For unreadable scanned pages (no OCR): NEVER invent content from filenames or metadata labels. Set affected fields to `reporting_status = "cannot_determine"`, explain which pages lacked a text layer, and allow `export_notes.py` to set honest `status = "partial"` (or `"cannot_determine"` if all pages are unreadable).

---

## 2. Encrypted / Permission-Restricted PDFs

- **Detection**: `pymupdf` / `pypdf` checks `is_encrypted` and attempts empty-password unlock (`""`). If locked, sets `extraction_status = "encrypted_locked"`.
- **Handling**:
  - Do NOT attempt password cracking or bypass.
  - Preserve the auto-generated `extraction_limit` entry in `uncertainty_and_conflicts`.
  - Set unreadable Paper Card fields to `cannot_determine` with clear searched scope, run `export_notes.py` to emit honest `status = "failed"` (or `"partial"` if other readable documents exist in a multi-document case) with human-takeover instructions ("Provide unlocked PDF").

---

## 3. Two-Column Layout Disorder & Running Headers/Footers

- **Detection & Repair (`index_paper.py`)**:
  - Repeating top/bottom margin lines (top/bottom 9.5% of page height appearing on >= 40% of pages for docs >= 3 pages, plus standalone page numbers) are automatically stripped and logged in `diagnostics.stripped_headers_footers`.
  - Pages with vertically overlapping left and right column blocks are classified `layout_mode = "two_column"`. Full-width bands (title, abstract, wide figures/tables) split the page vertically; within each band, left-column blocks are emitted top-to-bottom before right-column blocks.
- **Verification**:
  - If a complex 3-column newsletter or floating sidebar still creates minor paragraph fragmentation, note it in `uncertainty_and_conflicts` and anchor both paragraph fragments rather than fabricating a merged quote.

---

## 4. Missing or Unextractable Figures, Tables & Equations

- **Detection**: `index_paper.py` compares all figure/table references cited in body text (`Fig. 3`, `Table 2`, `图 1`) against extracted caption blocks and lists gaps in `diagnostics.missing_visual_refs`. Garbled math fonts trigger `quality == "garbled_encoding"` (CID / `\ufffd` / PUA glyphs).
- **Handling**:
  - Never read numbers out of thin air for a plot or garbled equation that is not present in the text layer.
  - Record only what is explicitly stated in body text or legible captions; mark visual-only measurements as `cannot_determine` (or `verification_mode = "human_review_required"`) and document the exact visual ref (`Fig. 3`, `Eq. (5)`) in `uncertainty_and_conflicts`.
  - When visual inspection is supported and helpful, pass `--render-problem-pages` to `index_paper.py` to render PNGs into `/app/work/renders/` for inspection.

---

## 5. Ultra-Long Papers (25–100+ Pages / DeepSeek 16,384-Token Budget)

- **Detection**: `diagnostics.needs_batched_reading = true` when `total_chars > 25,000` or `estimated_tokens > 7,500`.
- **Batched Workflow**:
  1. Read `/app/work/reading_outline.md` first — it provides `reading_batches` partitioned into ~8,000–10,500-character groups and excludes `references` by default.
  2. Read **1 batch per turn** via `sections_text/{section_id}.txt`.
  3. Update `/app/work/notes_draft.json` incrementally after each batch (writing section summaries, condition boundaries, and knowledge items while details are fresh in context).
  4. Never load the entire `paper_index.json` into model context! Use `reading_outline.md` + `sections_text/*.txt` exclusively, and run Python snippets only for targeted searches if needed.
  5. Save an intermediate `export` checkpoint once core sections are complete if approaching 45+ requests or 700s elapsed.

---

## 6. Non-Chinese & Mixed-Language Papers

- **Language Selection**: `case_bootstrap.py` detects requested output language (`zh`, `en`, `bilingual`, `zh_en_adaptive`) from `/input/task.md` and `/input/case.json`.
- **Bilingual Fidelity Rules**:
  - Write prose summaries in the requested output language.
  - Keep technical terms paired on first use: e.g., `固态电解质 (Solid-State Electrolyte, SSE)` and list BOTH Chinese and English forms in `knowledge_items[].aliases` so cross-lingual search works!
  - **ALWAYS keep `evidence_quote` verbatim in the source paper's original language** so deterministic quote verification succeeds with 100% fidelity.

---

## 7. Non-IMRaD Paper Structures (Math/Theory, Surveys, Nature/Science, Technical Reports)

- **Never force IMRaD templates!**
  - Math/theory papers: preserve native sections (`Preliminaries`, `Main Theorems`, `Proof of Theorem 2`, `Complexity Bounds`); record theorem assumptions (`Lipschitz continuity`, `convexity`) as `condition_boundaries` (`condition_type = "statistical_assumption"` or `"scope_constraint"`).
  - Survey/review papers: preserve the paper's native taxonomy headings; record review scope/time window/inclusion criteria in `datasets_materials_and_samples` and `enabling_premises_and_conditions`.
  - Short letters / memos with no headings: summarize the single native `sec_00` section faithfully without inventing artificial `Methods`/`Discussion` headings.

---

## 8. Multi-Document Cases & Source Conflicts

- When `/input/` contains multiple papers or a paper + supplementary file, `index_paper.py` assigns distinct `doc_id`s (`d1`, `d2`, ...) and prefixes `section_id` (`d1_sec_01`) and `paragraph_id` (`d1_p2_b004`).
- If two documents (or two sections of one paper, e.g., Abstract vs Table 2) report conflicting numbers or claims, **do NOT silently pick one**: record BOTH values with their respective anchors, set `reporting_status = "cannot_determine"` (if unresolved), and log a `source_conflict` entry in `uncertainty_and_conflicts`.
