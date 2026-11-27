---
name: academic-language-polishing
description: "High-precision, audit-gated academic language polishing for research manuscripts, theses, grant proposals, peer-review rebuttals, English abstracts, and Chinese scholarly drafts (.md, .txt, .tex, .docx, .json, .pdf). Enforces minimal-edit grammar/syntax/Chinglish correction, target-genre register fidelity, full-manuscript terminology and acronym locking, 5-tier epistemic hedging and causality-vs-correlation conservation, 100% invariant protection (numbers, units, p-values, citations, cross-refs, LaTeX math), and sentence-level auditable change logs. TRIGGER when asked to polish, proofread, copyedit, refine academic tone, unify terminology/acronyms, remove Chinglish/hype, or produce a polished manuscript with sentence-level edit explanations. DO NOT TRIGGER or rewrite source prose on pure factual Q&A, literature summarization, or content-lookup requests that do not ask for language editing."
---

# Academic Language Polishing (`academic-language-polishing`)

Deliver **four-pillar scholarly polishing** (`改得对 / 说得像 / 没改坏 / 讲得清`):
1. **改得对 (True Correction)**: Fix real grammar, subject-verb agreement, tense/voice, articles/prepositions, collocations, punctuation, dangling modifiers, and Chinglish/literal-translation syntax without hiding errors behind loose whole-paragraph rewrites.
2. **说得像 (Register & Full-Manuscript Term Lock)**: Match target genre (`journal_paper`, `thesis`, `grant_proposal`, `rebuttal_letter`, `english_abstract`, `chinese_academic`), lock terminology/spelling/hyphenation across all sections, enforce `Full Term (ACR)` on first mention, and remove promotional hype/colloquialisms.
3. **没改坏 (Zero Semantic Drift & 100% Invariant Conservation)**: deterministically guard 5-tier epistemic hedging strength (`speculative` -> `absolute`), causality vs. correlation, negation/null-significance/scope conditions, and every number, unit, `±` range, percentage, p-value, citation, cross-reference, and math expression.
4. **讲得清 (Auditable Dual Deliverable)**: Always export BOTH the clean, directly usable polished manuscript (in original `.md` / `.tex` / `.txt` / `.docx` format, plus real PDF/PNG preview when `.docx` is produced) AND a structured sentence-by-sentence change ledger + author confirmation checklist + contract-compliant `/app/output/result.json`.

---

## Trigger vs. Non-Trigger Boundary

- **USE THIS WORKFLOW** whenever `/input/task.md` or the user asks to polish, proofread, edit grammar/style, adapt academic register, resolve Chinglish/literal translation, unify manuscript terminology/acronyms, or deliver an edited manuscript with edit rationales.
- **DO NOT REWRITE** if the request is purely factual Q&A (e.g., *"What catalyst loading was reported?"*, *"Summarize the methodology"*). Answer directly from source files without altering the manuscript.

---

## Runtime Contract & Budget Discipline (DeepSeek Harness)

- **Hard Runtime Limits**: **64 model requests**, **900 seconds**, **16,384 tokens per response** (including reasoning).
- **Directories**:
  - Input: `/input/case.json`, `/input/task.md`, and actual source materials in `/input/`. Never assume content from labels; read actual files.
  - Working state: `/app/work/`
  - Final deliverables: `/app/output/` (including `/app/output/result.json` preserving `case_id` and every field from `output_contract`).
  - Skill scripts: `$SKILL_DIR/scripts/` (where `SKILL_DIR` is the directory containing this `SKILL.md`, e.g., `/skills/weekly-skill`).
- **Always run Python with `-B`** (`PYTHONDONTWRITEBYTECODE=1 python3 -B ...`) so no `__pycache__` is ever generated.
- **Early Checkpointing**: Stage 1 (`prepare`) immediately writes an honest `status: "partial"` `/app/output/result.json`. On long manuscripts (>3 batches), save each `batch_XX_polished.json` immediately after editing it; if approaching 50 requests or 650 seconds, run `export --allow-partial` so partial work is preserved honestly.
- **Zero Fabrication**: Never invent missing data, citations, software state, preview images, or benchmark scores. If a tool (e.g., LibreOffice `soffice`) is unavailable or a source text has ambiguity/encoding loss/glossary conflict, flag it explicitly in `uncertainty` and `author_confirmation_checklist.md`.

---

## Six-Stage Execution Playbook

Set `SKILL_DIR` once (the directory containing this `SKILL.md`, typically `/skills/weekly-skill`).

### Stage 1 — Turn-1 Preparation (`prepare`)
Run ONE command to bootstrap `/input/case.json` + `/input/task.md`, probe runtime dependencies, detect language/genre/spelling/glossaries, segment the manuscript into sentence units (`P{para}_S{sent}`), extract per-sentence invariants & epistemic/causality baselines, scaffold bounded editing batches, pre-lock terminology, and write an early `status: "partial"` checkpoint:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B "$SKILL_DIR/scripts/polish_workflow.py" prepare \
  --input-dir /input \
  --work-dir /app/work \
  --output-dir /app/output
```

Inspect `/app/work/manifest.json`, `/app/work/style_and_term_diagnostics.json`, and `/app/work/terminology_locked.json`.

### Stage 2 — Lock Terminology, Acronyms & Style Profile (`lock-terms`)
Review `/app/work/terminology_locked.json` and `$SKILL_DIR/references/style_profiles.json` for the detected `target_genre`:
- Check `conflicts[]` in `terminology_locked.json`. If the input glossary has internal conflicts, keep the deterministic provisional choice for consistency AND flag every affected sentence `needs_author_confirmation: true`.
- If you identify additional domain terminology drift or canonical preferences from `task.md`, write a small JSON override file `/app/work/terminology_overrides.json` and re-run:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B "$SKILL_DIR/scripts/polish_workflow.py" lock-terms \
  --work-dir /app/work \
  --overrides /app/work/terminology_overrides.json
```

### Stage 3 — Sentence-Aligned Minimal-Edit Polishing (Batch-by-Batch)
Read each scaffold `/app/work/batches/batch_XX_scaffold.json` and write `/app/work/batches/batch_XX_polished.json` strictly conforming to `$SKILL_DIR/schemas/polished_batch.schema.json`:
- **1-to-1 Sentence Bijection**: Every `sent_id` in the scaffold MUST appear verbatim once in `edits[]`. Never drop or merge sentences silently.
- **Minimal-Edit Rule**: Leave already clean sentences untouched (`edit_types: ["no_change"]`). Fix real grammatical, syntactic, lexical, Chinglish, terminology, acronym, and register defects without gratuitous rephrasing.
- **Hard Semantic & Invariant Rules** (see `$SKILL_DIR/references/hedging_and_causality_rules.md`):
  - Keep 100% of numbers, decimals, `±` uncertainties, percentages, p-values, units, citations (`[1, 2]`, `\cite{...}`, `(Author, 2020)`), cross-references (`Fig. 2`, `\ref{...}`), and math spans (`$...$`, `\(...\)`) **identical**.
  - Never strengthen epistemic hedging (`may suggest` -> `demonstrates`/`proves`) or strip hedges (`may indicate` -> bare assertion), and never weaken strong confirmed claims into vague speculation.
  - Never upgrade correlation (`associated with`, `correlated with`) into causation (`causes`, `drives`, `leads to`), or vice versa.
  - Never drop or flip negation (`not`, `did not significantly`), restrictive scope (`only`, `solely`, `unless`, `except`), or bounds (`at least`, `at most`).
  - Keep LaTeX braces `{...}` and macros balanced and untouched.
- **Controlled `edit_types` & Concrete `rationale`** (see `$SKILL_DIR/references/edit_taxonomy.md`):
  - Every modified sentence MUST use valid tags from `references/edit_taxonomy.md` and a concrete rationale naming the exact defect corrected (generic `"improved flow"` / `"better wording"` / `"润色表达"` will fail audit!).
  - Set `needs_author_confirmation: true` with a specific `confirmation_note` for semantic ambiguities, glossary conflicts, hype softening (`Tier 5 -> Tier 4`), suspected source typos (never silently alter numbers!), or severe Chinglish restructurings (`structural_chinglish_rewrite`).

### Stage 4 — Deterministic 8-Axis Audit Gate (`audit --strict`)
Run the zero-hallucination deterministic auditor across all completed batches:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B "$SKILL_DIR/scripts/polish_workflow.py" audit \
  --work-dir /app/work \
  --strict
```

The auditor checks all 8 axes:
1. `STRUCTURE` (sentence bijection, non-empty outputs, LaTeX braces & macros)
2. `INVARIANT` (numbers, units, `±`, `%`, p-values, citations, cross-refs, math)
3. `HEDGING` (5-tier epistemic strength conservation)
4. `CAUSALITY` (correlation vs. causation conservation)
5. `POLARITY_SCOPE` (negation, null significance, restrictive scope & conditions)
6. `TERMINOLOGY` (locked glossary terms, full-manuscript `Full Term (ACR)` lifecycle, US/UK spelling standard)
7. `REGISTER_HYPE` (residual hype, colloquialisms, contractions for target genre)
8. `MINIMAL_EDIT_LEDGER` (edit ratio guard, controlled `edit_types`, concrete rationale check)

### Stage 5 — Surgical Defect Repair Loop
If `audit --strict` exits `1`:
1. Read `/app/work/audit_report.md` (and `audit_report.json`).
2. Patch ONLY the flagged `sent_id` entries in the corresponding `/app/work/batches/batch_XX_polished.json` following each `repair_hint`.
3. Re-run `audit --strict` until exit code is `0` (`critical=0`, `error=0`). Cap repair iterations to 3 cycles so budget is preserved.

### Stage 6 — Final Format-Preserving Export (`export`)
Once `audit --strict` passes (or with `--allow-partial` if constrained by budget):

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B "$SKILL_DIR/scripts/polish_workflow.py" export \
  --work-dir /app/work \
  --output-dir /app/output
```

Verify all required deliverables exist in `/app/output/`:
- Clean directly usable polished manuscript (`polished_manuscript.md` / `.tex` / `.txt` / `.docx`, plus `previews/*.pdf` & `*.png` if `.docx` rendered with LibreOffice)
- `sentence_change_log.md` and `sentence_change_log.json` (with original, polished, `[-old-]{+new+}` word diff, `edit_types`, concrete `rationale`, epistemic strength before/after)
- `terminology_registry.md` and `terminology_registry.json`
- `author_confirmation_checklist.md`
- `audit_report.md` and `audit_report.json`
- `result.json` (preserving `case_id`, all original `output_contract` fields, honest `status`, `sources`, `change_records`, `audit_summary`, and `uncertainty`)

---

## Reference Resources

- Style & register profiles: `$SKILL_DIR/references/style_profiles.json`
- Epistemic hedging, causality & invariant rules: `$SKILL_DIR/references/hedging_and_causality_rules.md`
- Edit taxonomy & rationale rubric: `$SKILL_DIR/references/edit_taxonomy.md`
- Edge cases (LaTeX, CJK-EN-JA, glossary conflicts, ambiguous genre, mojibake, PDF/DOCX): `$SKILL_DIR/references/edge_cases.md`
- Methodology & capability boundaries: `$SKILL_DIR/references/methodology.md`
- Schemas: `$SKILL_DIR/schemas/*.schema.json`
- Illustrative end-to-end example (NOT a formal test output): `$SKILL_DIR/examples/`
