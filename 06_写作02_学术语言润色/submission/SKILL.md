---
name: academic-language-polishing
description: "Audit-verified academic language polishing for journal manuscripts, theses, grant proposals, rebuttals, English abstracts, and Chinese scholarly drafts (.md, .tex, .docx, .xml/.nxml, .html, .json, .txt, .pdf). Enforces sparse minimal-edit grammar/Chinglish fixes, genre register fidelity, terminology/acronym locking, 5-tier epistemic hedging and causality conservation, 100% invariant protection, sentence-level change ledgers, and zero-leak output_contract integrity. Trigger when asked to polish, proofread, copyedit, refine tone, fix Chinglish, or unify terminology/acronyms. Do NOT trigger for pure factual Q&A, literature summarization, content lookup, or non-editing requests."
---

# Academic Language Polishing (`academic-language-polishing`)

Deliver four-pillar polishing: **改得对** (minimal grammar/Chinglish fixes), **说得像** (genre register, terminology/acronym lock, hype removal), **没改坏** (100% numeric/unit/citation/math, 5-tier hedging, causality, polarity/scope conservation), and **讲得清** (clean manuscript + change log, terminology registry, checklist, 10-item `verification`, `document_structure`, and `/app/output/result.json`).

**Budget & Hygiene**: **64 requests / 900 s / 16,384 tokens/turn**. Every Python command MUST use `PYTHONDONTWRITEBYTECODE=1 python3 -B` (zero `__pycache__`/`.pyc`). Never fabricate metrics, citations, previews, or unfilled contract values.

## Workflow

Set `SKILL_DIR` once (directory containing this `SKILL.md`).

### Step 1 — Read `/input/task.md` & `/input/case.json` `output_contract` Line-by-Line
Start immediately before running any script by reading `/input/task.md` and `/input/case.json` (`output_contract`) line-by-line:
- **Non-Trigger Gate**: For pure factual Q&A, summarization, or lookup without editing intent, answer directly from `/input/` without editing prose.
- **Contract Extraction**: Record (a) every exact key/type in `output_contract`, separating literal constants (`"preserve-me-exact"`, `"format": "json"`) from fillable fields, (b) every bespoke key needing `/app/work/contract_values.json`, (c) every requested filename under `/app/output/`, and (d) genre, spelling (`US`/`UK`), or glossary rules.

### Step 2 — Prepare, Segment & Pre-Lock (`prepare`)
Discovers `.tex`/`.md`/`.docx`/`.xml`/`.nxml`/`.html`/`material.json`/`.txt`/`.pdf`/inline, skips metadata (`readme.md`, `notes.md`, `metadata.json`, `schema.json`), deduplicates merged DOCX cells, cleans stale batches, preserves PDF `page_count`, segments `P{para}_S{sent}`, locks terms/acronyms, and writes an early honest checkpoint (`case_status`: `"partial"` or `"blocked"`, never `"completed"`):

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B "$SKILL_DIR/scripts/polish_workflow.py" prepare \
  --input-dir /input --work-dir /app/work --output-dir /app/output
```

Inspect `/app/work/manifest.json`, `/app/work/manuscript_units.json` (`parse_status`, `case_status`, `missing_information`, `document_structure`), `/app/work/terminology_locked.json`, and `/app/work/style_and_term_diagnostics.json`. For extra glossary rules, write `/app/work/terminology_overrides.json` and run:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B "$SKILL_DIR/scripts/polish_workflow.py" lock-terms \
  --work-dir /app/work --overrides /app/work/terminology_overrides.json
```

### Step 3 — Sparse Minimal-Edit Patching (`apply-edits`)
Inspect `/app/work/batches/batch_XX_scaffold.json` (`_baseline_hints`). **Never re-emit unchanged sentences**—untouched `sent_id`s stay verbatim (`no_change`), and unmodified DOCX paragraphs keep original italic/superscript/subscript/equation runs intact. Write `/app/work/patch_01.json` with **ONLY modified `sent_id`s**:

```json
{
  "edits": [
    {
      "sent_id": "P2_S1",
      "polished": "Revised sentence preserving all numbers, units, citations, math, hedging, and scope.",
      "edit_types": ["grammar_agreement", "terminology_unification"],
      "rationale": "Fixed 'data shows' -> 'data show' and unified locked term (p = 0.032 preserved).",
      "needs_author_confirmation": false,
      "confirmation_note": ""
    }
  ]
}
```

Apply across all batches (or pass `--batch batch_01` on long drafts):

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B "$SKILL_DIR/scripts/polish_workflow.py" apply-edits \
  --work-dir /app/work --edits-file /app/work/patch_01.json
```

**Hard Rules** (`$SKILL_DIR/references/`):
- **100% Invariants**: Keep numbers, signs, `±`, `%`, units (`mW cm^-2` ↔ `mW/cm^2`, `.05` ↔ `0.05`, `1e-4` ↔ `10^-4`), p-values, citations (`[1, 2]`, `(Author, 2020)`, `\cite`/`\citep`/`\citet`), cross-refs, math, and LaTeX `{...}` balance intact.
- **Semantic Conservation**: Never upgrade/strip hedges, weaken confirmed claims, flip correlation ↔ causation, or drop negation/null-significance/scope. Tier 5 -> Tier 3/4 hype softening requires `hype_removal` + `needs_author_confirmation: true`.
- **Auditable Ledger**: Use valid tags (`references/edit_taxonomy.md`) and concrete rationales (e.g., `"Fixed 'shows' -> 'show'"`; generic `"improved flow"` / `"润色表达"` fails). Flag ambiguities, glossary conflicts, hype softening, or `structural_chinglish_rewrite` via `needs_author_confirmation: true`.

### Step 4 — Audit & Zero-Leak Export (`audit` + `export --strict`)
`preserve_output_contract` maps ONLY exact canonical root keys and preserves literal constants verbatim—no substring guessing, no fabricated `""`/`[]`/`0`/`false`. Write `/app/work/contract_values.json` for bespoke `output_contract` keys (real English/Chinese prose yields zero false positives), then run:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B "$SKILL_DIR/scripts/polish_workflow.py" audit --work-dir /app/work
PYTHONDONTWRITEBYTECODE=1 python3 -B "$SKILL_DIR/scripts/polish_workflow.py" export \
  --work-dir /app/work --output-dir /app/output \
  --contract-values /app/work/contract_values.json --strict
```

*(Omit `--contract-values` if no bespoke keys exist; inspect status via `PYTHONDONTWRITEBYTECODE=1 python3 -B "$SKILL_DIR/scripts/polish_workflow.py" status --work-dir /app/work`.)*

## Validation

1. **9-Axis Audit (`/app/work/audit_report.md`)**:
   - **改得对**: `STRUCTURE` (bijection, LaTeX braces/macros) + `GRAMMAR_CORRECTNESS` (agreement, existential, doubled words, articles).
   - **说得像**: `TERMINOLOGY` (glossary `ERROR`; auto-mined hyphens & proper nouns like `Gray et al.` `WARNING`; acronyms) + `REGISTER_HYPE` (hype/contractions `ERROR`; ambiguous `totally` `WARNING`).
   - **没改坏**: `INVARIANT` (numbers/units/p-values/citations/refs/math) + `HEDGING` (5-tier) + `CAUSALITY` (correlation vs. causation) + `POLARITY_SCOPE` (negation + morphological equivalences, null-significance, bounds).
   - **讲得清**: `MINIMAL_EDIT_LEDGER` (edit tags, concrete rationales, `UNJUSTIFIED_OVER_REWRITE` at `ERROR` only when `>= 10` tokens).
2. **10-Item `verification` Ledger & State (`result.json`)**:
   - Emits `parse_status` (`ok`|`partial`|`failed`), `case_status` (`completed`|`partial`|`blocked`|`failed`), `missing_information`, compact `document_structure` (format, encoding, PDF `page_count`, zh/en word counts, block/sentence counts, sections with `sent_id` ranges, figure/table/equation/citation counts), and 10-item `verification` (`9 audit axes + output_contract_integrity`).
3. **`export --strict` Zero-Leak Gate**:
   - Two-tier leak detection flags missing keys, untouched template defaults, or strict sentinels (`None`, blank strings, `TBD`/`TODO`/`FIXME`, `<...>`, `{{...}}`, `a|b`, bare types, `请填写...`/`待填写...`/`待补充...`, recursing via `any(...)`).
   - Any leak sets `output_contract_integrity.status="fail"`, `verification.status="fail"`, `audit_summary.passed=false`, downgrades `status`/`case_status` to `"partial"`, logs leaks in `uncertainty` + `missing_information`, and exits `1` under `--strict` (exit `0` under `--allow-partial` without `--strict`).
   - `compact_result_payload` keeps `result.json` < 60 KB while permanently protecting all `output_contract` keys + `parse_status`, `case_status`, `missing_information`, `verification`, `document_structure`. Repeated `export` refreshes mirrored files.

## Failure Modes & 900s Degradation Order

| Symptom | Action |
| --- | --- |
| Primary manuscript missing (`parse_status="failed"`, `case_status="blocked"`) | Never fabricate prose; preserve `missing_information`, run `export --allow-partial`, and report missing path/dependency. |
| `export --strict` exits `1` (`output_contract_integrity.status="fail"`) | Read `verification.output_contract_integrity.leaks`, fill real values in `contract_values.json`, re-run `export --strict`. |
| `audit` flags `CRITICAL`/`ERROR` | Patch ONLY flagged `sent_id`s from `audit_report.md`, re-run `apply-edits` + `audit` (1–2 loops max); skip non-fatal `WARNING`s. |
| Glossary/acronym conflict | Lock provisional form consistently, set `needs_author_confirmation: true`, disclose in `author_confirmation_checklist.md`. |
| LibreOffice missing for `.docx` preview | Deliver valid `.docx`, keep `preview_artifacts: []`, retain `docx_preview_unavailable` in `uncertainty`. |
| Non-UTF-8 fallback or PDF caveat | Keep `encoding_fallback`/`pdf_text_extraction_caveat` in `uncertainty` and flag suspect spans for author confirmation. |

**3-Tier 900s Degradation Order**:
1. **`>180s` remaining**: Full sparse `apply-edits`, <= 2 repair turns, complete `contract_values.json`, and `export --strict` (exit `0`, `case_status: "completed"`).
2. **`<180s` remaining**: Stop stylistic tuning; fix only `CRITICAL`/`ERROR` items in Abstract/Results/Conclusions, fill required `output_contract` keys, and run `PYTHONDONTWRITEBYTECODE=1 python3 -B "$SKILL_DIR/scripts/polish_workflow.py" export --work-dir /app/work --output-dir /app/output --contract-values /app/work/contract_values.json --allow-partial`.
3. **`<60s` remaining**: Materialize untouched batches as `no_change` and immediately run `PYTHONDONTWRITEBYTECODE=1 python3 -B "$SKILL_DIR/scripts/polish_workflow.py" export --work-dir /app/work --output-dir /app/output --allow-partial` to flush `result.json` (< 60 KB), deliverables, and `uncertainty`/`missing_information`.

## Reference Files
- `$SKILL_DIR/references/` (`style_profiles.json`, `hedging_and_causality_rules.md`, `edit_taxonomy.md`, `edge_cases.md`, `methodology.md`) | `schemas/*.schema.json` | `examples/` (illustrative only)
