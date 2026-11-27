# Edge Cases & Exception Handling Playbook

Concrete deterministic strategies for messy real-world citation tasks:

## 1. Missing Metadata & Offline DOI Verification Boundaries
- **Never fabricate missing fields** (volume, issue, pages, DOI, publisher) or invent online CrossRef lookup statuses when operating offline.
- `parse_and_dedup_library.py` validates DOI syntax (`^10\.\d{4,9}/[-._;()/:a-z0-9]+$`) and flags placeholder markers (`10.0000/`, `10.1234/fake`, `TBD`, `Placeholder`, `待补充`).
- Records missing recommended fields or having malformed DOIs receive `verification_status: "incomplete_metadata"` (or `"suspected_fabricated"` for placeholders) and `external_verification: "offline_not_queried"`.
- All such items are surfaced in `dedup_and_sync_report.md` and `result.json["uncertainty"]` for explicit human confirmation.

## 2. Fabricated or Dangling In-Text Citations (e.g., `[99]`, `\cite{nonexistent}`)
- `analyze_manuscript_citations.py` isolates every dangling marker into `dangling_citations` and `citation_plan.json["unresolved_items"]`.
- **Never synthesize a fake reference entry** to make a dangling marker pass sync!
- Resolution paths in `citation_plan.json["operations"]`:
  - If an actual supporting paper exists in `library_canonical.json` for that claim, use `"op": "replace"` to bind it to the real `canonical_id`.
  - If no real record exists in the library and the task asks to remove unsupported/fabricated references, use `"op": "delete"` and log the removal in `change_records` and `uncertainty`.
  - If the task asks to audit without altering unresolved claims, leave it flagged and honestly report `status: "partial"` with the exact audit finding.

## 3. Homonymous Authors (e.g., `Zhang, Wei` / `张伟` 2022 vs 2023)
- Distinct papers by the same author name are protected by the hard Distinct-DOI Guard and Title-Similarity Guard.
- Both papers remain distinct canonical records and the non-merge decision is documented in `dedup_decisions.json["rejected_near_duplicates"]`.
- In Author-Year styles (`apa7`, `gbt7714_author_year`), if the same author publishes two cited works in the **same year**, `sync_and_format.py` automatically disambiguates them as `2023a` and `2023b` in both text and bibliography.

## 4. Preprint vs. Published Versions
- When an arXiv/bioRxiv/medRxiv preprint and its formally published journal or conference version both appear in the input library (or manuscript cites the preprint while the library includes the published version):
  - They merge automatically into the **published** record as canonical.
  - The preprint's `raw_id`, `arxiv_id`, `preprint_doi`, and `preprint_year` are preserved inside `preprint_provenance`.
  - Any manuscript citation using the old preprint key resolves cleanly to the published canonical entry.

## 5. Bilingual Chinese + English Mixed Bibliographies
- Chinese and English records are auto-classified via `language` field and CJK character detection.
- GB/T 7714—2015 automatically applies `, 等` to Chinese entries with >3 authors and `, et al` to English entries with >3 authors, while maintaining uniform half-width ASCII bibliographic separators.
- When a single paper appears as BOTH a Chinese record (e.g., CNKI) and an English record (e.g., BibTeX/RIS with `TT`/`alt_title` or matching DOI/coordinates), they consolidate into one canonical record preserving both `title_zh` and `title_en`.

## 6. Manuscript Format Diversity (`.md`, `.txt`, `.tex`, `.docx`, `.pdf`)
- **LaTeX (`.tex`)**: Preserves `\cite{...}` notation with canonical keys and synchronizes `references_canonical.bib` (or inline `\begin{thebibliography}`) 1-to-1 with zero uncited or dangling keys.
- **Word (`.docx`)**: Updates body paragraphs in place via `python-docx` (preserving headings and creating real Word superscript runs when `superscript_numeric` is active, plus italics/bold in references), and renders PDF/PNG previews under `/app/output/previews/`.
- **PDF Manuscript (`.pdf`)**: Extracts real text via `pymupdf`/`pypdf`, performs full citation sync, delivers an editable `manuscript_synced.md`, and honestly records the PDF-to-Markdown conversion in `uncertainty`.
- **Embedded-Only Reference List (No Separate `.bib`/`.ris`)**: If `/input` contains only a manuscript with an embedded reference section, `analyze_manuscript_citations.py` routes the embedded list through `parse_and_dedup_library.py` so deduplication, metadata auditing, renumbering, and style conversion still execute end-to-end.

## 7. Numbering Collisions During Swap / Reorder
- Replacing `[1]` -> `[2]` and `[2]` -> `[1]` via naive regex corrupts citations.
- `sync_and_format.py` strictly uses two-phase atomic canonical placeholders (`<<CITE:ref_001>>`) before assigning sequential numbers `1..N`, making numbering collisions mathematically impossible.
