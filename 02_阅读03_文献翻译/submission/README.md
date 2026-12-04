# Literature Translation Skill (`literature-translation`)

A reproducible, verifiable Harbor Skill for scientific literature translation (**EN ↔ ZH** and task-specified target languages) engineered around four core requirements: **Terminology Stability (术语稳)**, **Paragraph Completeness & Alignment (段落全)**, **Semantic/Numeric/Polarity Fidelity (关系准)**, and **Full Verifiability & Honest Uncertainty (可核验)**.

---

## 1. Architecture & Pipeline Overview

Instead of relying solely on prompt instructions, this Skill separates deterministic structural engineering (reproducible Python 3 CLI tools) from domain-faithful translation (executed by the LLM Agent on bounded, glossary-locked scaffolds):

1. **`scripts/case_bootstrap.py`** — Reads `/input/case.json`, `task.md`, source documents (`.pdf`, JATS `.xml`/`.nxml`, `material.json`, `.docx`, `.md`, `.txt`, `.html`, `.tex`, or inline passages inside `case.json`), and optional glossary files; detects language direction, range constraints, and custom requested output filenames; probes available PDF/OCR backends; initializes `/app/work/`; writes an early honest partial `/app/output/result.json` preserving all original `output_contract` fields and `case_id`.
2. **`scripts/segment_source.py`** — Multi-backend layout-aware extractor (`pymupdf` → `pdfplumber` → `pdftotext` → `pypdf`, native stdlib JATS/PMC XML, rich Harbor `material.json` / inline case JSON, plus Markdown/TXT/HTML/DOCX/LaTeX). Handles 2-column scientific reading order, running header/footer stripping, cross-line hyphenation repair, cross-column/cross-page paragraph stitching, and scanned/image-only page detection (with optional `--ocr`). Outputs deterministic `unit_id`s with `protected_tokens`, PDFMathTranslate-style `{v0}`/`{v1}` `protected_spans`, and `polarity_cues`.
3. **`scripts/build_glossary.py`** — Mines acronym-definition pairs (`Full Phrase (ACR)`), recurring technical phrases, and chemical/symbol codes across all sections (`title`, `abstract`, `body`, `caption`, `table`, `conclusion`); merges any case/user-provided glossary (`.json`, BabelDOC-compatible `.csv`, `.tsv`, `.md`, inline `case.json`/`task.md`) with `priority: mandatory`; validates conflicts and freezes `glossary_locked.json`.
4. **`scripts/plan_chunks.py`** — Adaptive chunk planner with **Quick Single-Batch Path** (`<= 30` units & `<= 9000` chars -> 1 single batch) and budget-aware semantic multi-batch mode for long papers. Preserves heading/table coherence, attaches sliding `context_before` snippets, slices `active_glossary`, emits `{v0}`/`{v1}` protected-span scaffolds (`--protect-tokens`), and prefills verbatim `equation`/`reference`/`image_only` units.
5. **`scripts/audit_translation.py`** — Deterministic 6-pillar quality auditor powering Pass-2 Targeted Reflection Repair:
   - 1-to-1 unit bijection, empty targets, duplicates, resilient batch JSON parse checks, per-unit language-aware untranslated leakage;
   - Locked terminology enforcement across all sections (catching caption/table/conclusion drift);
   - Protected token & `{vN}` placeholder fidelity (inline LaTeX `$...$`, chemical formulas, numbers, `±` uncertainties, percentages, `p`-values, units, citations, figure/table/equation IDs, URLs/DOIs);
   - Bidirectional EN↔ZH polarity, negation, scope-limitation, and contrast guards;
   - Length-ratio summarization/truncation and sentence-collapse detection;
   - Honest uncertainty tagging verification (`[IMAGE_ONLY]`, `[OCR_LOW_CONFIDENCE]`, etc.).
6. **`scripts/export_bilingual.py`** — Auto-restores any `{vN}` placeholders to byte-exact originals, exports `bilingual_translation.md`, `bilingual_translation.json`, `glossary.md`, `glossary.json`, `manual_review_checklist.md`, `audit_report.json/.md`, mirrors custom requested filenames (incl. `.csv` glossary or optional `.docx` + PDF/PNG preview), and writes a compact `< 60 KB` Harbor `result.json` with full `output_contract` preservation, type-aware semantic alias population, `--contract-values` overrides, and auto-diffed `change_records`.
7. **`scripts/translate_workflow.py`** — Unified CLI wrapper (`prepare`, `lock-glossary`, `plan`, `audit`, `export`, `status`).

---

## 2. Quick Start (Harbor Runtime or Standalone Local Use)

In Harbor runtime, the Skill is installed at `/skills/weekly-skill`. Locally, replace `/skills/weekly-skill` with your path to `submission/`.

```bash
# Stage 1-2: Bootstrap, segment source, and mine candidate glossary
python3 /skills/weekly-skill/scripts/translate_workflow.py prepare \
  --input-dir /input --work-dir /app/work --output-dir /app/output

# Stage 3: Confirm candidate terms into /app/work/glossary/glossary_updates.json, then lock & plan chunks
python3 /skills/weekly-skill/scripts/translate_workflow.py lock-glossary \
  --work-dir /app/work \
  --update-from /app/work/glossary/glossary_updates.json

# Stage 4-5: Translate each /app/work/chunks/batch_XX.json -> /app/work/translations/batch_XX.json

# Stage 6: Deterministic audit -> repair any CRITICAL/ERROR units -> re-audit
python3 /skills/weekly-skill/scripts/translate_workflow.py audit --work-dir /app/work

# Final export & Harbor contract packaging
python3 /skills/weekly-skill/scripts/translate_workflow.py export \
  --work-dir /app/work --output-dir /app/output
```

---

## 3. Unit ID & Alignment Conventions

Every extracted segment receives a deterministic, immutable ID: `U<4-digit-order>_<TYPE><2-digit-seq>`:

| Unit Type | Code | Meaning |
| --- | --- | --- |
| `title` | `TITLE` | Document title |
| `abstract` | `ABS` | Abstract paragraph |
| `heading` | `H` | Section or subsection heading |
| `paragraph` | `P` | Body paragraph (including cross-page stitched paragraphs) |
| `caption` | `FIG` | Figure caption |
| `table_caption` | `TABCAP` | Table caption |
| `table_header` | `TABHDR` | Table header row |
| `table_row` | `TABROW` | Table data row |
| `equation` | `EQ` | Display equation (with equation tag) |
| `footnote` | `FN` | Footnote or table note |
| `reference` | `REF` | Bibliographic reference entry |
| `image_only` | `IMG` | Scanned/image-only page lacking extractable text layer |

Each unit records `page`, `pages`, `section_path`, `section_bucket` (`title|abstract|body|caption|table|equation|conclusion|footnote|reference|image_only`), `bbox_or_line`, `sentences`, `protected_tokens`, `polarity_cues`, and `quality_flags`.

---

## 4. Glossary Input Formats

`build_glossary.py` automatically merges case/user glossaries in `.json`, `.csv`, `.tsv`, `.md` tables, or inline `case.json` / `task.md` definitions. See `schemas/glossary.schema.json` and `examples/example_glossary.json` for exact fields:

```json
[
  {
    "source_term": "photocatalytic hydrogen evolution",
    "aliases": ["PHE"],
    "target_term": "光催化析氢",
    "do_not_translate": false,
    "notes": "Enforce identically across title, abstract, body, captions, tables, and conclusions."
  }
]
```

---

## 5. Uncertainty Tagging Conventions

Never fabricate unreadable or ambiguous content. Use standardized tags (automatically collected into `manual_review_checklist.md`, `result.json['uncertainty']`, and `result.json['missing_information']`):
- `[IMAGE_ONLY]` — Scanned page or image-only formula/table without extractable text.
- `[OCR_LOW_CONFIDENCE]` — OCR-derived text requiring visual verification of digits/terms.
- `[MANUAL_REVIEW]` — Any span requiring human domain verification.
- `[AMBIGUOUS_TERM]` — Term with multiple plausible domain renderings not resolved by a glossary.
- `[UNVERIFIED]` — Missing cross-referenced equation/table/citation value not present in text layer.
- `[TRUNCATED_SOURCE]` — Truncated or corrupted source text.

---

## 6. Dependencies, Reusability & Limitations

- **Runtime**: Python 3.9+ stdlib core; optional PDF backends probed in priority order (`pymupdf` → `pdfplumber` → `pdftotext` → `pypdf`); optional `.docx` (`python-docx`); optional OCR (`pytesseract` + `tesseract`).
- **Cross-Discipline Reuse**: All extraction, glossary locking, chunk planning, and 6-pillar auditing scripts are domain-agnostic and reusable across chemistry, materials, biology, medicine, physics, and computer science papers in both EN→ZH and ZH→EN directions.
- **Known Limitations**: Exotic 3-column magazine layouts, rotated vertical tables, and bitmap-only mathematical equations without OCR require visual inspection (honestly flagged in `manual_review_checklist.md`). Deterministic auditing checks structural, lexical, numeric, and polarity invariants; subtle stylistic or implicit discourse nuances still benefit from human spot-checking.
- **Examples Notice**: Files under `examples/` are synthetic illustrative interface demonstrations marked `[ILLUSTRATIVE EXAMPLE ONLY — NOT A FORMAL CASE OUTPUT]`.
