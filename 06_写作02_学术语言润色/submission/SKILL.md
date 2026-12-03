---
name: academic-language-polishing
description: "Audit-verified academic language polishing for journal manuscripts, theses, grant proposals, rebuttals, English abstracts, and Chinese scholarly drafts (.md, .tex, .docx, .xml/.nxml, .html, .json, .txt, .pdf). Enforces sparse minimal-edit grammar/Chinglish fixes, genre register fidelity, full-manuscript terminology/acronym locking, 5-tier epistemic hedging and causality conservation, 100% numeric/citation/math invariant protection, and sentence-level change ledgers. TRIGGER when asked to polish, proofread, copyedit, refine tone, fix Chinglish, or unify terminology/acronyms. DO NOT TRIGGER or alter source prose on pure factual Q&A, literature summarization, or content-lookup requests without editing intent."
---

# Academic Language Polishing (`academic-language-polishing`)

Deliver **four-pillar scholarly polishing** (`改得对 / 说得像 / 没改坏 / 讲得清`):
1. **改得对 (True Correction)**: Fix real grammar, subject-verb agreement, tense/voice, articles/prepositions, collocations, punctuation, and Chinglish syntax via targeted minimal edits—never loose whole-paragraph rewrites.
2. **说得像 (Register & Term Lock)**: Match target genre (`journal_paper`, `thesis`, `grant_proposal`, `rebuttal_letter`, `english_abstract`, `chinese_academic`), lock cross-section terms/spelling, enforce `Full Term (ACR)` at first mention, and remove hype/colloquialisms.
3. **没改坏 (Zero Semantic Drift & Invariant Lock)**: Preserve 100% of numbers, units, `±`, `%`, p-values, citations, cross-refs, math, 5-tier hedging strength, causality vs. correlation, and negation/null-significance/scope qualifiers.
4. **讲得清 (Auditable Dual Deliverable)**: Export BOTH the clean ready-to-use manuscript (`.md`/`.tex`/`.txt`/`.docx` + real PDF/PNG preview when `.docx` is produced) AND sentence-level diffs, controlled edit tags, concrete rationales, confirmation checklist, and contract-compliant `/app/output/result.json`.

## Turn 1: Task-First Priority & Non-Trigger Boundary

Before running any script, **read `/input/task.md` and `/input/case.json` FIRST**:
- **Non-Trigger Check**: If the task is pure factual Q&A or summarization with no editing request, answer directly from `/input/` without modifying the manuscript.
- **Contract & Deliverable Audit**: Note target genre/spelling/glossary rules, every explicit question, every requested output filename under `/app/output/`, and every key in `output_contract`.
- **Budget & Hygiene**: Respect **64 requests / 900 s / 16,384 tokens per response**. Always invoke Python with `PYTHONDONTWRITEBYTECODE=1 python3 -B` (zero `__pycache__`). Never fabricate data, citations, software state, or previews.

## Lean V3 Workflow (`prepare` -> sparse `apply-edits` -> `audit` -> `export`)

Set `SKILL_DIR` once (directory containing this `SKILL.md`, e.g., `/skills/weekly-skill`).

### Step 1 — Prepare & Pre-Lock (`prepare`)
Discovers polymorphic inputs (`.tex`/`.md`/`.docx`/JATS `.xml`/`.nxml`/`.html`/`material.json`/`.txt`/`.pdf`/inline), detects genre/spelling/glossary, segments `P{para}_S{sent}` units, extracts baseline invariants, scaffolds `no_change` batches, locks terms, and saves an early `status: "partial"` checkpoint:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B "$SKILL_DIR/scripts/polish_workflow.py" prepare \
  --input-dir /input --work-dir /app/work --output-dir /app/output
```

Inspect `/app/work/manifest.json`, `/app/work/terminology_locked.json`, and `/app/work/style_and_term_diagnostics.json`. If `task.md` specifies extra glossary rules not auto-parsed, write `/app/work/terminology_overrides.json` and run `polish_workflow.py lock-terms --work-dir /app/work --overrides /app/work/terminology_overrides.json`. Flag any glossary `conflicts[]` via `needs_author_confirmation: true`.

### Step 2 — Sparse Minimal-Edit Patching (`apply-edits`)
Read `/app/work/batches/batch_XX_scaffold.json` (note `_baseline_hints`). **NEVER re-emit unchanged `no_change` sentences!** All untouched `sent_id`s are automatically preserved verbatim as `no_change`.

Write a **compact sparse patch JSON** (e.g. `/app/work/patch_01.json`) containing **ONLY modified `sent_id`s**:

```json
{
  "edits": [
    {
      "sent_id": "P2_S1",
      "polished": "Revised sentence preserving all numbers, citations, math, hedging, and scope.",
      "edit_types": ["grammar_agreement", "terminology_unification"],
      "rationale": "Fixed subject-verb agreement ('data shows' -> 'data show') and unified locked term while preserving p = 0.032.",
      "needs_author_confirmation": false,
      "confirmation_note": ""
    }
  ]
}
```

Apply the sparse patch onto scaffold-backed batch files (omit `--batch` to patch across all batches at once, or pass `--batch batch_01` per batch on long manuscripts):

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B "$SKILL_DIR/scripts/polish_workflow.py" apply-edits \
  --work-dir /app/work --edits-file /app/work/patch_01.json
```

**Hard Editing Rules** (details in `$SKILL_DIR/references/`):
- **100% Invariants**: Keep every number, sign, `±`, `%`, unit, p-value, `[1, 2]` / `(Author, 2020)` / `\cite{...}`, `Fig. 1` / `\ref{...}`, math span, and LaTeX `{...}` brace balance identical.
- **Semantic Conservation**: Never upgrade hedging (`may suggest` -> `proves`), strip hedges, weaken confirmed claims, flip correlation (`associated with`) <-> causation (`causes`), or drop negation/null-significance/scope (`only`, `unless`, `did not significantly`).
- **Auditable Ledger**: Use valid tags from `references/edit_taxonomy.md` and name the exact defect fixed (generic `"improved flow"` / `"润色表达"` fails audit). Set `needs_author_confirmation: true` with `confirmation_note` on ambiguity, glossary conflicts, hype softening (`Tier 5 -> 4`), suspected source typos, or `structural_chinglish_rewrite`.

### Step 3 — Deterministic 9-Axis Audit & Surgical Repair (`audit`)
Run the deterministic 9-axis auditor (`STRUCTURE`, `GRAMMAR_CORRECTNESS`, `INVARIANT`, `HEDGING`, `CAUSALITY`, `POLARITY_SCOPE`, `TERMINOLOGY`, `REGISTER_HYPE`, `MINIMAL_EDIT_LEDGER`):

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B "$SKILL_DIR/scripts/polish_workflow.py" audit \
  --work-dir /app/work
```

Inspect `/app/work/audit_report.md`:
- `CRITICAL` / `ERROR` = real factual, invariant, semantic, terminology, or rationale defects -> write a tiny repair patch with ONLY the flagged `sent_id`s, re-run `apply-edits` + `audit` (1–2 targeted repair turns max).
- `WARNING` = non-fatal stylistic/advisory notes; do not waste turns chasing zero warnings.

### Step 4 — Non-Blocking Export & Contract Population (`export`)
If `/input/case.json` `output_contract` or `/input/task.md` asks bespoke questions or custom fields not covered by automatic semantic mapping, write `/app/work/contract_values.json` (key -> real value, zero nulls/placeholders) and pass `--contract-values`:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B "$SKILL_DIR/scripts/polish_workflow.py" export \
  --work-dir /app/work --output-dir /app/output \
  --contract-values /app/work/contract_values.json
```

*(Omit `--contract-values` when no bespoke overrides are needed; add `--allow-partial` only if genuinely constrained by budget or incomplete inputs.)*

**Non-Blocking Export Guarantees**:
- `export` **ALWAYS** writes `/app/output/result.json` (`status: "completed"` when 0 critical/error and full coverage; `"partial"` with explicit `uncertainty` otherwise) plus all sibling deliverables—it never refuses export on warnings.
- **Zero Placeholder/Null Leaks**: `preserve_output_contract` maps semantic aliases and coerces JSON Schema / flat description keys cleanly.
- **Compact `result.json` (< 60 KB)**: Full polished text, sentence change ledger (`sentence_change_log.md/.json`), terminology registry (`terminology_registry.md/.json`), confirmation checklist (`author_confirmation_checklist.md`), audit report (`audit_report.md/.json`), real `.docx` previews (`previews/*.pdf|png` when LibreOffice is installed), and any requested filenames from `task.md`/`case.json` are written as sibling files under `/app/output/`.

## Reference Files
- `$SKILL_DIR/references/style_profiles.json` | `hedging_and_causality_rules.md` | `edit_taxonomy.md` | `edge_cases.md` | `methodology.md`
- `$SKILL_DIR/schemas/*.schema.json` | `$SKILL_DIR/examples/` (illustrative interface example only)
