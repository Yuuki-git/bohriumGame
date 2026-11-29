---
name: literature-translation
description: Verifiable scientific literature translation (EN<->ZH and task-specified languages) with layout-aware PDF/JATS-XML/material.json/inline-case/DOCX/Markdown segmentation, locked cross-section terminology enforcement, Quick Single-Batch & multi-batch chunking, PDFMathTranslate-style {v0}/{v1} protected-span verification/restoration, two-pass reflection QA (6-pillar deterministic audit + targeted repair), and compact Harbor contract-first bilingual export.
---

# Literature Translation Skill (`literature-translation`)

Use this Skill whenever a task requires translating a scientific paper, structured material, or specified section/paragraph range into a **verifiable, terminology-locked, paragraph-aligned bilingual deliverable**—never a summary or loose paraphrase.

- **Installed Skill Root**: `/skills/weekly-skill`
- **Inputs**: `/input/case.json`, `/input/task.md`, and source files under `/input/` (`.pdf`, `material.json`, JATS `.xml`/`.nxml`, `.docx`, `.md`, `.html`, `.tex`, `.txt`, or inline passages inside `case.json`)
- **Work Dir**: `/app/work` | **Final Deliverables**: `/app/output` (incl. compact `/app/output/result.json`)

---

## Four Core Guarantees

1. **Terminology Stability (术语稳)**: Mine domain terms & acronym definitions across all sections, merge any case/task glossary with mandatory priority, lock finalized target terms *before* translating prose, and programmatically audit 0% drift across Title, Abstract, Body, Captions, Table Headers, and Conclusions.
2. **Paragraph Completeness & Alignment (段落全)**: Extract 2-column PDFs (reading order, header/footer stripping, hyphenation repair, cross-page stitching), JATS XML, and `material.json` into immutable `unit_id`s (`U0001_TITLE01`, `U0002_ABS01`, `U0003_P01`, `U0004_FIG01`, `U0005_TABHDR01`, `U0006_EQ01`, `U0007_IMG01`), enforcing strict 1-to-1 bijection.
3. **Semantic, Numeric, Formula & Polarity Fidelity (关系准)**: Protect and audit inline LaTeX formulas (`$...$`), chemical formulas (`g-C3N4`, `H2O`), numbers, `±` uncertainties, percentages, `p`-values, scientific units, citations (`[1, 2]`, `(Author, 2020)`), figure/table/equation IDs, DOIs, and negation/limitation/contrast/hedging cues.
4. **Verifiability & Honest Uncertainty (可核验)**: Anchor every translated unit to `unit_id`, `page`, `section_path`, `source_id`/`bbox`/`line_span`, applied glossary terms, and concise `rationale`. Explicitly tag unreadable or ambiguous spans (`[IMAGE_ONLY]`, `[OCR_LOW_CONFIDENCE]`, `[MANUAL_REVIEW]`, `[AMBIGUOUS_TERM]`, `[UNVERIFIED]`, `[TRUNCATED_SOURCE]`)—never fabricate content.

---

## Pacing & Execution Ergonomics (Target: 6–12 Turns)

Hard container budget: **64 requests / 900s / 16384 tokens per response (incl. reasoning)**.
- **Read `/input/case.json` and `/input/task.md` first** to capture target language, scope constraints, mandatory glossary terms, custom requested output filenames, and exact `output_contract` fields.
- **Quick Single-Batch Path (`<= 30` units & `<= 9000` chars)**: `lock-glossary` automatically creates ONE single batch (`batch_01.json`)—translate the entire document in 1 turn instead of fragmenting turns.
- **Multi-Batch Path (`> 30` units or `> 9000` chars)**: Translate batch-by-batch, saving `/app/work/translations/batch_XX.json` immediately after each batch; run an intermediate `export --allow-partial` halfway through if > 8 batches.
- **Reserve 4–6 requests at the end** for deterministic audit, targeted reflection repair, and final export.

---

## 5-Step Execution Workflow

### Step 1: Prepare (Bootstrap + Segment + Candidate Glossary)

```bash
python3 /skills/weekly-skill/scripts/translate_workflow.py prepare \
  --input-dir /input \
  --work-dir /app/work \
  --output-dir /app/output
```

Optional flags (only when specified by `case.json` / `task.md`):
- `--target-lang zh|en` (auto-detected if omitted)
- `--pages "1-4"` / `--sections "Abstract,Methods"` / `--unit-range "1-20"` for partial-range tasks
- `--ocr` if scanned/image-only PDF pages are reported and `ocr_available: true`
- `--source <path>` / `--glossary <path>` if files are non-standard

This writes an early honest `status: "partial"` `/app/output/result.json` preserving all `output_contract` keys + `case_id`, segments the source into `/app/work/extracted/units.json`, and mines `/app/work/glossary/glossary_candidates.json`.

### Step 2: Confirm & Lock Glossary + Plan Batches

1. Inspect `/app/work/glossary/glossary_draft.md` (focus on `mandatory` case terms and `high`-priority cross-section terms).
2. Write confirmed target terms to `/app/work/glossary/glossary_updates.json`:
   ```json
   [{"source_term": "charge-carrier recombination", "aliases": ["CCR"], "target_term": "载流子复合", "do_not_translate": false}]
   ```
   - Never override `mandatory` case-supplied targets. Mark verbatim chemical symbols (`g-C3N4`, `TiO2`) `"do_not_translate": true`.
3. Lock terminology and generate batch inputs + scaffolds (add `--protect-tokens` on math/formula-heavy papers to emit `{v0}`/`{v1}` masked text):

```bash
python3 /skills/weekly-skill/scripts/translate_workflow.py lock-glossary \
  --work-dir /app/work \
  --update-from /app/work/glossary/glossary_updates.json
```

Check `/app/work/chunks/chunk_plan.json` (`planning_mode`: `quick_single_batch` or `multi_batch`).

### Step 3: Pass 1 — Glossary-Locked Faithful Translation

For each `batch_XX` in `/app/work/chunks/chunk_plan.json`:
1. Read `/app/work/chunks/batch_XX.json` (`context_before`, `active_glossary`, and `units` with `required_glossary`, `protected_spans`, `polarity_cues`, `translation_hints`) and `/app/work/chunks/batch_XX_scaffold.json`.
2. Follow `references/translation_standards.md`:
   - Translate **every `unit_id`** in exact order—zero omissions, merges, or summaries. (Note: `image_only`, pure verbatim `equation`, and verbatim `reference` entries are prefilled in the scaffold—keep them accurate.)
   - Use exact locked `target_term` across every section bucket.
   - **Protected-Span Preservation**: Keep every inline formula (`$...$`), chemical formula, number, `±` uncertainty, `p`-value, unit, citation (`[1, 2]`), and DOI exact—OR keep the `{v0}`/`{v1}` placeholders from `masked_source_text` (automatically verified and restored to byte-exact originals during audit & export!).
   - Preserve every negation, scope limitation (`only`/`unless`/`at least`), contrast, causality, and epistemic hedge; resolve pronouns using `context_before`.
   - Record concise `rationale` and `uncertainty_flags` per unit.
3. Save immediately to `/app/work/translations/batch_XX.json` (`{"batch_id": "batch_XX", "translations": [...]}`).

### Step 4: Pass 2 — Deterministic 6-Pillar Audit + Targeted Reflection Repair

Run the deterministic auditor:

```bash
python3 /skills/weekly-skill/scripts/translate_workflow.py audit \
  --work-dir /app/work
```

Inspect `/app/work/audit/audit_report.md` (and `.json`):
1. **If `critical_count > 0` or `error_count > 0`**:
   - Snapshot `/app/work/translations` to `/app/work/translations_before_repair` first (for truthful `change_records`).
   - Perform **Targeted Reflection Repair ONLY on flagged units in `repair_queue`** (do NOT waste turns re-translating clean batches!): check (a) locked terminology, (b) negation/limitation/hedging fidelity, (c) coreference, (d) academic register, and (e) numeric/unit/formula/citation exactness.
   - Edit only the flagged units inside `/app/work/translations/batch_XX.json` and re-run `audit` until `critical_count == 0` and `error_count == 0` (max 2 repair passes).
2. Spot-check Title, Abstract, Conclusions, and any `WARNING` items for subtle semantic/register polish.

### Step 5: Compact Contract-First Export

If `/input/case.json`'s `output_contract` or `task.md` asks for domain-specific summary/QA fields beyond standard translation deliverables, save them as a JSON object to `/app/work/contract_values.json` and pass `--contract-values`:

```bash
python3 /skills/weekly-skill/scripts/translate_workflow.py export \
  --work-dir /app/work \
  --output-dir /app/output \
  --prev-translations-dir /app/work/translations_before_repair
```

(Add `--contract-values /app/work/contract_values.json` if created; omit `--prev-translations-dir` if Pass 1 passed cleanly with 0 repairs; add `--export-docx /app/output/translation.docx` ONLY if `.docx` output is explicitly requested.)

Verify `/app/output/result.json`:
- Valid compact UTF-8 JSON (typically `< 60 KB`; full aligned text lives in `/app/output/bilingual_translation.md` & `bilingual_translation.json`—never bloat `result.json`);
- Preserves **ALL original `output_contract` fields** + exact `case_id`, with semantic aliases populated and no stale `null` placeholders when real data exists;
- Reports honest `status` (`completed` / `partial` / `blocked`), `sources`, `uncertainty`, `change_records`, and `audit_metrics`.

---

## Edge Cases & Bundled Resources

- **Edge Cases**: See `/skills/weekly-skill/references/edge_cases.md` (scanned PDF `[IMAGE_ONLY]`/`--ocr`, image-only formulas/tables `[UNVERIFIED]`, mixed-language passages, truncated EOF `[TRUNCATED_SOURCE]`, missing/unparseable sources `status: "blocked"`).
- **Scripts**: `/skills/weekly-skill/scripts/` (`translate_workflow.py`, `case_bootstrap.py`, `segment_source.py`, `build_glossary.py`, `plan_chunks.py`, `audit_translation.py`, `export_bilingual.py`, `common.py`)
- **References & Schemas**: `/skills/weekly-skill/references/` (`translation_standards.md`, `edge_cases.md`, `methodology.md`), `/skills/weekly-skill/schemas/`, `/skills/weekly-skill/examples/` (`[ILLUSTRATIVE EXAMPLE ONLY]`).
