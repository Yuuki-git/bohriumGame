---
name: literature-translation
description: Verifiable scientific literature translation (EN<->ZH and task-specified target languages) with layout-aware PDF/Markdown/DOCX/HTML/TXT segmentation, locked cross-section terminology enforcement, budget-aware semantic chunking with coreference carryover, deterministic 6-pillar quality auditing (bijection, glossary drift, numbers/units/p-values/citations/equations, negation/limitation polarity, truncation, and uncertainty), and paragraph-aligned bilingual export conforming strictly to the Harbor runtime output contract.
---

# Literature Translation Skill (`literature-translation`)

Use this Skill whenever the task requires translating a scientific paper, technical report, or specified section/paragraph range into a **verifiable, terminology-locked, paragraph-aligned bilingual deliverable**—not a summary or loose paraphrase.

**Installed Skill Root (Harbor runtime)**: `/skills/weekly-skill`  
**Runtime Input**: `/input/case.json`, `/input/task.md`, and source files under `/input/`  
**Working Directory**: `/app/work`  
**Final Deliverables**: `/app/output` (including contract-compliant `/app/output/result.json`)

---

## Core Guarantees (4 Pillars)

1. **Terminology Stability (术语稳)**: Mine domain terms and acronym-definition pairs across the entire source, merge any case-supplied glossary with mandatory priority, lock finalized target terms *before* translating body prose, and programmatically audit zero drift across Title, Abstract, Body, Captions, Table Headers, and Conclusions.
2. **Paragraph Completeness & Alignment (段落全)**: Extract PDFs with column-aware reading order, running header/footer stripping, hyphenation repair, and cross-page paragraph stitching into deterministic immutable `unit_id`s (`U0001_TITLE01`, `U0002_ABS01`, `U0003_P01`, `U0004_FIG01`, `U0005_TABHDR01`, `U0006_EQ01`, `U0007_IMG01`, ...), verifying strict 1-to-1 source-to-target bijection.
3. **Semantic, Numeric, Polarity & Markup Fidelity (关系准)**: Protect and deterministically audit numbers, `±` uncertainties, percentages, `p`-values, scientific units, equation numbers, figure/table IDs, citation markers (`[1, 2]`, `(Author, 2020)`), DOIs/URLs, and negation/limitation/contrast polarity cues (`did not exhibit significant`, `only`, `without`, `however`, etc.).
4. **Full Verifiability & Honest Uncertainty (可核验)**: Anchor every translated unit to exact `unit_id`, `page`, `section_path`, `bbox`/`line_span`, applied glossary terms, and translation rationale. Explicitly tag unreadable, image-only, low-confidence OCR, or ambiguous spans (`[IMAGE_ONLY]`, `[OCR_LOW_CONFIDENCE]`, `[MANUAL_REVIEW]`, `[AMBIGUOUS_TERM]`, `[UNVERIFIED]`, `[TRUNCATED_SOURCE]`) and output a human verification checklist—never fabricate unreadable content.

---

## Execution Budget & Checkpointing Discipline

You operate under a strict budget of **64 model requests / 900 seconds / 16384 tokens per response (including reasoning)**.
- **Read actual input files first** (`/input/case.json`, `/input/task.md`, and actual source documents); never guess content from labels.
- **Checkpoint early**: Stage 1 immediately writes an honest initial `status: "partial"` `/app/output/result.json` preserving all original `output_contract` fields and `case_id`.
- **Save every batch immediately** to `/app/work/translations/batch_XX.json` as soon as you translate it.
- **Reserve at least 8–10 requests** at the end for deterministic auditing, surgical defect repair, and final export.

---

## Mandatory 6-Stage Workflow

Always inspect `/input/case.json` and `/input/task.md` first to confirm translation direction, scope constraints (full paper vs specific pages/sections/paragraphs), case-provided glossary terms, and exact `output_contract` fields.

### Stage 1 & 2: Bootstrap, Layout-Aware Segmentation & Candidate Glossary Mining

Run the unified `prepare` command (runs `case_bootstrap.py` -> `segment_source.py` -> `build_glossary.py`):

```bash
python3 /skills/weekly-skill/scripts/translate_workflow.py prepare \
  --input-dir /input \
  --work-dir /app/work \
  --output-dir /app/output
```

Optional flags when required by `/input/task.md` or `/input/case.json`:
- `--target-lang zh` or `--target-lang en` (auto-detected if omitted)
- `--pages "1-4"` / `--sections "Abstract,Introduction,Methods"` / `--unit-range "1-20"` for explicit partial-range requests
- `--ocr` if scanned/image-only PDF pages are detected and `tesseract` is available (`ocr_available: true` in manifest)
- `--source /input/paper.pdf` / `--glossary /input/terms.csv` if files are nested or non-standard

Inspect:
- `/app/work/manifest.json` (discovered sources, backends, scope, `output_contract_keys`, warnings)
- `/app/work/extracted/units.json` (verify `stats`, check for `image_only` / `cross_page_merged` / `truncated_or_garbled` flags)
- `/app/work/glossary/glossary_draft.md` and `/app/work/glossary/glossary_candidates.json`

### Stage 3: Confirm & Lock Terminology Glossary + Plan Chunks

Before translating body prose:
1. Review `/app/work/glossary/glossary_candidates.json` (especially `mandatory` case terms and `high` priority cross-section terms spanning Title, Abstract, Captions, Table Headers, and Conclusions).
2. Write your confirmed target translations to `/app/work/glossary/glossary_updates.json` (schema: `[{"source_term": "...", "aliases": ["..."], "target_term": "...", "do_not_translate": false, "notes": "..."}]`).
   - **Never override `mandatory` case-provided target terms.**
   - Include any critical domain terms from Title/Abstract/Captions/Conclusions missed by automated n-gram mining.
   - Mark pure chemical formulas/symbols (`g-C3N4`, `TiO2`) with `"do_not_translate": true`.
3. Lock the glossary and generate bounded translation chunks + unit scaffolds in one step:

```bash
python3 /skills/weekly-skill/scripts/translate_workflow.py lock-glossary \
  --work-dir /app/work \
  --update-from /app/work/glossary/glossary_updates.json
```

Inspect `/app/work/chunks/chunk_plan.json` (confirm `batch_count` fits comfortably within your remaining request budget).

### Stage 4 & 5: Batch-by-Batch Faithful Translation (Checkpointed)

For each batch `batch_01` .. `batch_NN` listed in `/app/work/chunks/chunk_plan.json`:
1. Read `/app/work/chunks/batch_XX.json` (contains `context_before`, `active_glossary`, and `units` with `protected_tokens`, `polarity_cues`, `required_glossary`, and `translation_hints`) and `/app/work/chunks/batch_XX_scaffold.json`.
2. Follow `references/translation_standards.md` strictly:
   - Translate **every single `unit_id`** in exact order—zero omissions, zero merges, zero summaries.
   - Use the **exact locked `target_term`** from `active_glossary` / `required_glossary` in every matching unit (Title, Abstract, Body, Captions, Table Headers, Conclusions).
   - Keep **every number, `±` uncertainty, percentage, `p`-value, scientific unit, citation `[1, 2]`/`(Author, 2020)`, figure/table/equation number, and URL/DOI** exact.
   - Preserve **every negation, limitation/exclusive qualifier, contrast, causal link, and epistemic hedge** faithfully.
   - Resolve pronouns and elliptical references using `context_before`.
   - For `image_only` units, NEVER invent text—keep `[IMAGE_ONLY]` and `[MANUAL_REVIEW]`.
   - Populate concise `rationale` and exact `uncertainty_flags` for every unit.
3. Write the completed batch JSON immediately to `/app/work/translations/batch_XX.json` matching `schemas/translation_batch.schema.json`.
4. For large documents (> 8 batches), run an intermediate `export` halfway through so `/app/output/result.json` holds real incremental progress even if time runs low.

### Stage 6: Deterministic 6-Pillar Audit & Surgical Repair Loop

Run the deterministic auditor after all batches are saved:

```bash
python3 /skills/weekly-skill/scripts/translate_workflow.py audit \
  --work-dir /app/work
```

Inspect `/app/work/audit/audit_report.md` and `/app/work/audit/audit_report.json`:
- If `critical_count > 0` or `error_count > 0`:
  1. Snapshot the pre-repair translations folder (e.g., copy `/app/work/translations` to `/app/work/translations_before_repair`) so `export` can record exact truthful `change_records`.
  2. Read `repair_queue` in `audit_report.json`—repair **only** the affected `unit_id`s inside their respective `/app/work/translations/batch_XX.json` files (e.g., fix `TERMINOLOGY_DRIFT`, `MISSING_UNIT`, `NUMBER_MISMATCH`, `PVALUE_MISMATCH`, `CITATION_MISSING`, `REF_MARKER_MISMATCH`, `UNIT_MISMATCH`, `NEGATION_REVERSAL`, `NEGATION_MISSING`, `LIMITATION_MISSING`, `POSSIBLE_TRUNCATION_OR_SUMMARY`, `UNFLAGGED_IMAGE_ONLY`).
  3. Re-run `audit` until `critical_count == 0` and `error_count == 0` (at most 2–3 repair passes). Review `WARNING` items and resolve genuine defects while leaving false-positive warnings documented honestly.

### Final Export & Harbor Contract Packaging

Run the final export (passing `--prev-translations-dir /app/work/translations_before_repair` if repairs were performed):

```bash
python3 /skills/weekly-skill/scripts/translate_workflow.py export \
  --work-dir /app/work \
  --output-dir /app/output \
  --prev-translations-dir /app/work/translations_before_repair
```

Verify that `/app/output/` contains all required deliverables and that `/app/output/result.json`:
- Is valid UTF-8 JSON;
- Preserves **ALL original `output_contract` fields** from `/input/case.json` and exact `case_id`;
- Reports honest `status` (`completed` / `partial` / `blocked`), `status_reason`, `sources`, `uncertainty`, `change_records`, and `audit_metrics`.
- Also verify whether `/input/task.md` requested any specific extra output filename or custom JSON fields inside `output_contract` and populate them truthfully before finishing.

---

## Exception Handling Quick Reference

Consult `/skills/weekly-skill/references/edge_cases.md` for detailed rules:
- **Scanned / Image-Only PDF**: Keep `[IMAGE_ONLY]` unit (or try `--ocr` if `tesseract` is available and flag `[OCR_LOW_CONFIDENCE]` if noisy); never guess text.
- **Image-Only Formulas / Tables**: Note `[IMAGE_ONLY]` / `[UNVERIFIED]` where referenced in prose; never fabricate missing equations or table cells.
- **Mixed-Language Source**: Unify into the requested target language while keeping canonical acronyms/symbols and noting already-target-language passages in `rationale`.
- **Unparseable References / Truncated EOF**: Preserve readable text verbatim, append `[TRUNCATED_SOURCE]` / `[UNVERIFIED]`, and log in `uncertainty`.
- **No Extractable Text or Missing File**: Write honest `status: "blocked"` to `/app/output/result.json` with exact cause—never fabricate outputs.

---

## Bundled Resources

- Scripts: `/skills/weekly-skill/scripts/` (`translate_workflow.py`, `case_bootstrap.py`, `segment_source.py`, `build_glossary.py`, `plan_chunks.py`, `audit_translation.py`, `export_bilingual.py`, `common.py`)
- Schemas: `/skills/weekly-skill/schemas/` (`units`, `glossary`, `translation_batch`, `audit_report`, `result_contract`)
- References: `/skills/weekly-skill/references/` (`translation_standards.md`, `edge_cases.md`, `methodology.md`)
- Illustrative Examples: `/skills/weekly-skill/examples/` (marked `[ILLUSTRATIVE EXAMPLE ONLY — NOT A FORMAL CASE OUTPUT]`)
