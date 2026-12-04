---
name: literature-translation
description: Verifiable scientific literature translation (EN<->ZH and task-specified languages) with layout-aware PDF/JATS-XML/material.json/inline-case/DOCX/Markdown segmentation, locked cross-section terminology enforcement, Quick Single-Batch & multi-batch chunking, {v0}/{v1} protected-span restoration, two-pass reflection QA, and compact Harbor contract-first bilingual export. Do NOT trigger full-document translation for pure Q&A, concept explanation, polishing-only, summary-only, or numerical reproduction tasks not requesting bilingual translation delivery.
---

# Literature Translation Skill (`literature-translation`)

Use this Skill whenever a task requires translating a scientific paper, structured material, or specified range into a **verifiable, terminology-locked, paragraph-aligned bilingual deliverable**—never a summary or loose paraphrase.

- **Negative-Trigger Boundary**: Do **NOT** invoke this full-translation pipeline for pure Q&A, concept explanation, polishing-only, summary-only, or numerical/code reproduction requests not asking for bilingual translation delivery.
- **Paths**: Skill `/skills/weekly-skill` | Inputs `/input/` (`case.json`, `task.md`, `.pdf`, `material.json`, JATS `.xml`/`.nxml`, `.docx`, `.md`, `.html`, `.tex`, `.txt`, or inline `case.json` passages) | Work `/app/work` | Deliverables `/app/output` (incl. compact `/app/output/result.json`).

---

## Four Core Guarantees

1. **Terminology Stability (术语稳)**: Mine domain terms & acronym pairs across all sections, merge case/task glossaries with mandatory priority, lock target terms *before* translating prose, and audit 0% drift across Title, Abstract, Body, Captions, Tables, and Conclusions.
2. **Paragraph Completeness & Alignment (段落全)**: Extract 2-column PDFs (reading order, header/footer removal, hyphenation repair, cross-page stitching), JATS XML, and `material.json` into immutable `unit_id`s (`U0001_TITLE01`..`U0007_IMG01`), enforcing strict 1-to-1 bijection and honest pagination (`paginated: true|false`; no fabricated `Page 1` on non-paginated inputs).
3. **Semantic, Numeric, Formula & Polarity Fidelity (关系准)**: Audit inline LaTeX (`$...$`), IUPAC-validated chemical formulas (`g-C3N4`, `H2O`, `BiVO4`), numbers, `±` uncertainties, percentages, `p`-values, units, citations (`[1, 2]`, `(Author, 2020)`, `（Author 等，2020）`), fig/table/eq IDs, DOIs, and negation/limitation/contrast/hedging cues.
4. **Verifiability & Honest Uncertainty (可核验)**: Anchor each unit to `unit_id`, honest location (`Page N` or `ID`/`Lines`), `section_path`, applied glossary terms, and concise `rationale`. Explicitly tag unreadable/ambiguous spans (`[IMAGE_ONLY]`, `[OCR_LOW_CONFIDENCE]`, `[MANUAL_REVIEW]`, `[AMBIGUOUS_TERM]`, `[UNVERIFIED]`, `[TRUNCATED_SOURCE]`)—never fabricate content.

---

## Pacing & Execution Ergonomics (Target: 6–12 Turns)

Hard budget: **64 requests / 900s / 16384 tokens per response (incl. reasoning)**.
- **Quick Single-Batch (`<= 30` units & `<= 9000` chars)**: `lock-glossary` emits ONE `batch_01.json`—translate in 1 turn.
- **Multi-Batch (`> 30` units or `> 9000` chars)**: Save `/app/work/translations/batch_XX.json` after each batch; run a mid-run `export --allow-partial` if > 8 batches.
- **Reserve 4–6 requests** at the end for strict audit, targeted repair, and strict export.

---

## Workflow

### Step 1: Contract Inspection & Prepare

**Read `/input/case.json` (`output_contract`: dict, JSON Schema `required`/`properties`, or list-shaped) and `/input/task.md` line-by-line FIRST** to extract exact target language, scope (`pages`/`sections`/`unit_range`), mandatory glossary terms, requested output filenames under `/app/output/`, and exact `result.json` keys, literal tokens, and field types. Then run:

```bash
python3 -B /skills/weekly-skill/scripts/translate_workflow.py prepare \
  --input-dir /input \
  --work-dir /app/work \
  --output-dir /app/output
```

Optional flags (only when specified): `--target-lang zh|en`, `--pages "1-4"`, `--sections "Abstract,Methods"`, `--unit-range "1-20"`, `--ocr` (if scanned PDF & `ocr_available: true`), `--source <path>`, `--glossary <path>`. This writes an early honest `status: "partial"` `result.json`, segments `/app/work/extracted/units.json`, and mines `/app/work/glossary/glossary_candidates.json`.

### Step 2: Confirm & Lock Glossary + Plan Batches

1. Inspect `/app/work/glossary/glossary_draft.md` (`mandatory` case terms and `high`-priority cross-section terms).
2. Save confirmed targets to `/app/work/glossary/glossary_updates.json`:
   ```json
   [{"source_term": "charge-carrier recombination", "aliases": ["CCR"], "target_term": "载流子复合", "do_not_translate": false}]
   ```
   Never override `mandatory` case targets; set `"do_not_translate": true` on verbatim formulas (`g-C3N4`, `TiO2`).
3. Lock glossary and plan batches (add `--protect-tokens` on formula-dense papers for `{v0}`/`{v1}` masking):

```bash
python3 -B /skills/weekly-skill/scripts/translate_workflow.py lock-glossary \
  --work-dir /app/work \
  --update-from /app/work/glossary/glossary_updates.json
```

Check `/app/work/chunks/chunk_plan.json` (`quick_single_batch` vs `multi_batch`).

### Step 3: Pass 1 — Glossary-Locked Faithful Translation

For each `batch_XX` in `/app/work/chunks/chunk_plan.json`:
1. Read `/app/work/chunks/batch_XX.json` (`context_before`, `active_glossary`, `units`) and `batch_XX_scaffold.json`.
2. Follow `references/translation_standards.md`:
   - Translate **every `unit_id`** in order—zero omissions, merges, or summaries (keep prefilled `image_only`, verbatim `equation`, and `reference` entries accurate).
   - Enforce locked `target_term` across every section bucket.
   - Keep formulas (`$...$`), chemical formulas, numbers, `±` uncertainties, `p`-values, units, citations, and DOIs byte-exact—or preserve `{v0}`/`{v1}` placeholders (auto-verified and restored verbatim on audit/export).
   - Preserve negation, scope limitation (`only`/`unless`/`at least`), contrast, causality, and hedging; resolve coreference via `context_before`; record concise `rationale` and `uncertainty_flags`.
3. Save immediately to `/app/work/translations/batch_XX.json` (`{"batch_id": "batch_XX", "translations": [...]}`).

### Step 4: Pass 2 — Deterministic Audit + Targeted Reflection Repair

```bash
python3 -B /skills/weekly-skill/scripts/translate_workflow.py audit \
  --work-dir /app/work \
  --strict
```

1. **If `--strict` exits non-zero (`critical_count > 0` or `error_count > 0`)**:
   - Snapshot `/app/work/translations` to `/app/work/translations_before_repair` first (for truthful `change_records`).
   - Repair **ONLY units listed in `repair_queue`** inside `/app/work/audit/audit_report.md` (check terminology lock, polarity/hedging, coreference, register, and numeric/formula/citation fidelity). Re-run `audit --strict` until exit `0` (max 2 passes).
2. Spot-check Title, Abstract, Conclusions, and non-blocking `WARNING` notices (`HEDGING_ESCALATION`, `CONTRAST_MISSING`).

### Step 5: Compact Contract-First Export

If `output_contract` or `task.md` declares custom domain fields not auto-mapped by semantic aliases, save concrete values to `/app/work/contract_values.json` and pass `--contract-values`. For clean final delivery, run strict export:

```bash
python3 -B /skills/weekly-skill/scripts/translate_workflow.py export \
  --work-dir /app/work \
  --output-dir /app/output \
  --prev-translations-dir /app/work/translations_before_repair \
  --strict
```

- Omit `--prev-translations-dir` if Pass 1 needed 0 repairs; add `--export-docx /app/output/translation.docx` ONLY when `.docx` is explicitly requested.
- Use `export --allow-partial` (without `--strict`) **only** for mid-run checkpoints, genuinely scanned/unreadable partial inputs, or budget-floor protection.

---

## Validation

Verify `/app/output/result.json` and paired deliverables before completion:
- **7-Check `verification` Ledger**: `verification.status == "pass"` across `unit_bijection`, `terminology_lock`, `protected_tokens`, `polarity_and_limitation`, `length_and_completeness`, `uncertainty_honesty`, and `output_contract_integrity`.
- **Zero Placeholder Leaks**: `export --strict` exits `1` if any contract-declared field still holds an unfilled placeholder (`None`, `""`, `TBD`, `<...>`, `["string"]`, `[{}]`, `"completed|partial|blocked"`, or unchanged template text), while preserving real prose and literal evaluator tokens verbatim.
- **Decoupled Status & Compact Size**: Confirm `status`, `parse_status` (`ok`/`partial`/`partial_ocr`/`partial_image_only`/`failed`), `case_status`, `sources`, `uncertainty`, `missing_information`, `change_records`, and compact `result.json` (~12–15 KB default, `< 60 KB`; full bilingual text lives in `bilingual_translation.md/.json`).
- **Hedging Ladder**: `uncertain/尚不清楚 < may/可能 < suggest/indicate/提示 < show/demonstrate/表明 < confirm/prove/证实`; **forbid causal escalation of correlation** (`associated with`/`correlated with` must never become `导致`/`证实因果`).

---

## Failure Modes & 900s Degradation Order

- **Edge Cases**: See `/skills/weekly-skill/references/edge_cases.md` (scanned PDF `[IMAGE_ONLY]`/`--ocr`, unreadable tables/equations `[UNVERIFIED]`, mixed-language passages, truncated EOF `[TRUNCATED_SOURCE]`, missing/unparseable source `parse_status: "failed"`, `status: "blocked"`).
- **900s / 64-Request Degradation Order** (trigger when `< 180s` or `< 8` requests remain):
  1. **Floor 1**: Stop optional polish and `.docx` previews; finish remaining untranslated `in_scope` batches first.
  2. **Floor 2**: Run `audit` and repair only `CRITICAL` defects (missing units, number/`p`-value/uncertainty corruption, `NEGATION_REVERSAL`, mandatory terminology drift).
  3. **Floor 3**: Run `python3 -B /skills/weekly-skill/scripts/translate_workflow.py export --work-dir /app/work --output-dir /app/output --allow-partial` to deliver a valid contract-intact `result.json` (`status: "partial"`), completed bilingual/glossary files, and an honest `manual_review_checklist.md`.
- **Resources**: `/skills/weekly-skill/scripts/`, `/skills/weekly-skill/references/` (`translation_standards.md`, `edge_cases.md`, `methodology.md`), `/skills/weekly-skill/schemas/`, `/skills/weekly-skill/examples/` (`[ILLUSTRATIVE EXAMPLE ONLY]`).
