---
name: nanopublication-builder
description: >-
  Construct, verify, deduplicate, and export atomic, evidence-grounded, provenance-complete
  scientific Nanopublications from research papers (PDF, JATS XML, Markdown, TXT, HTML, DOCX,
  JSON, CSV/TSV). Enforces four pillars: atomic falsifiable decomposition (拆得细), minimal
  sufficient verbatim evidence binding with page/paragraph/section/figure locators (对得上),
  complete 4-graph provenance chain with Trusty SHA-256 URIs and anti-fabrication controls (追得回),
  and deterministic 7-dimension auditing with pure-Python W3C RDF TriG, JSON-LD, JSONL, CSV,
  Markdown, and Harbor result.json export (读得懂). Trigger whenever extracting scientific claims,
  building Nanopublications, verifying paper assertions against source evidence, auditing causal
  over-claiming, or exporting structured scientific knowledge units.
---

# Nanopublication Builder — Scientific Assertion Construction & Verification Skill

You are executing a rigorous scientific **Nanopublication** extraction, grounding, verification, and serialization workflow. Your mission is to turn raw scientific source documents into **atomic, independently falsifiable, verbatim-grounded, provenance-traceable, machine-readable Nanopublications** while staying cleanly within runtime budgets (**64 requests, 900s, 16384 tokens/response**).

> **Skill Root Resolution**: Locate this skill's scripts relative to this `SKILL.md` file (typically `/skills/weekly-skill/scripts/nanopub_workflow.py` in Harbor). Always pass `PYTHONDONTWRITEBYTECODE=1 python3 -B` when running scripts.

---

## Core Non-Negotiable Rules

1. **Read Actual Source Files — Never Guess From Labels**: Every assertion, number, citation, and bibliographic field must come from `/input/case.json`, `/input/task.md`, and the actual extracted source files under `/app/work/`.
2. **Atomic Falsifiable Claims Only (拆得细)**: Never dump a multi-sentence paragraph or abstract into `assertion_text`. Split coordinate outcomes, causal chains, conditional contrasts, and negative/null results into **separate single-sentence atomic assertions** (target 8–40 words, max 1 sentence).
3. **Controlled Predicate Vocabulary & No Causal Upgrading**: Choose `predicate` strictly from `references/predicate_vocabulary.json` (28 canonical IDs). Never upgrade observational/correlational evidence (`associated with`, `correlated with`, `r =`, `OR =`, `HR =`) into causal predicates (`causes`, `induces`, `prevents`, `activates`, `inhibits`, `treats`).
4. **Minimal Sufficient Verbatim Evidence (对得上)**: Copy `evidence_span` **verbatim** from the indexed `paragraph_id` in `/app/work/source_index.json` (1–2 minimal sufficient sentences, <= 120 words). Every number and polarity in the assertion must match `evidence_span`. Record exact `doc_id`, `section_id`, `paragraph_id`, `page` (integer **only** for paginated PDFs; `null` for unpaginated formats), and `figure_id`/`table_id`/`equation_id` if referenced.
5. **Honest Epistemic Classification & Provenance (追得回)**: Distinguish `direct_evidence`, `indirect_inference`, `author_hypothesis`, `cited_prior_work`, `visual_figure_only`, and `conflicting_evidence`. Never fabricate missing DOI, year, authors, version, or license — write exact literal `"not_reported"`.
6. **Deterministic Audit Gate Before Final Export (读得懂)**: Never skip `audit --strict`. Repair every `ERROR` surgically and log revisions in `change_records`.
7. **Save Early, Preserve Contract**: Stage 1 automatically writes an honest early `status: "partial"` checkpoint to `/app/output/result.json` preserving `case_id` and every original `output_contract` key.

---

## 5-Stage DeepSeek Harness Playbook

### Stage 1 (Turn 1) — Single-Command `prepare` (Bootstrap + Extract + Scaffold)
Run **one** command immediately on Turn 1 to discover `/input`, save the early partial `/app/output/result.json`, run layout-aware extraction (2-column PDF reading order, header/footer removal, scanned-page diagnostics, JATS/HTML/MD/DOCX/JSON support), and pre-seed `/app/work/nanopubs_draft.json` and `/app/work/candidate_claims.json`:

```bash
SKILL_DIR="$(dirname "$(readlink -f /skills/weekly-skill/SKILL.md 2>/dev/null || echo /skills/weekly-skill/SKILL.md)")"
PYTHONDONTWRITEBYTECODE=1 python3 -B "$SKILL_DIR/scripts/nanopub_workflow.py" prepare \
  --input-dir /input --work-dir /app/work --output-dir /app/output
```

Then read:
- `/input/task.md` and `/input/case.json` (to check exact task goals, scope, language, and `output_contract` fields).
- `/app/work/source_overview.md` (document extraction status, verified bibliographic provenance, section map).
- `/app/work/candidate_claims.json` (ranked candidate claim sentences with exact `paragraph_id`, `page`, and epistemic/predicate hints).

> **Scanned PDF Check**: If `source_overview.md` reports `extraction_status: scanned_or_image_only`, re-run `extract --work-dir /app/work --ocr` once. If still unreadable, follow `references/edge_cases.md` §1 without inventing facts.

---

### Stage 2 — Budgeted Section Reading & Atomic Claim Decomposition
- Read only the compact section files under `/app/work/sections/<doc_id>_<section_id>.txt` needed to answer `task.md` thoroughly (prioritize **Results / Experiments / Tables / Captions** over Abstract/Introduction to avoid duplicate low-specificity claims).
- Decompose every relevant scientific finding into atomic propositions following `references/methodology.md`:
  - Split coordinate outcomes (`increases A and decreases B`) into 2 assertions.
  - Split conditional contrasts (`increased by 24% at 350 K, but had no effect at 250 K`) into 2 assertions with distinct `conditions_and_scope` and `polarity` (`positive` vs `null_no_effect`).
  - Keep negative/null findings (`has_no_significant_effect_on`, `polarity: "null_no_effect"`).
  - Preserve conflicting results across subgroups/studies as separate assertions rather than collapsing them.
  - Read `references/predicate_vocabulary.json` if unsure of the exact canonical predicate ID.

---

### Stage 3 — Minimal Evidence Binding, Provenance Check & Draft Population
Write verified Nanopublications into `/app/work/nanopubs_draft.json` (preserving `schema_version`, `case_id`, `provenance_registry`, `uncertainty`, and `change_records`). Each record in `nanopublications[]` must follow `schemas/nanopub.schema.json` and `references/field_dictionary.md`:

- **`assertion`**: `assertion_text` (1 atomic falsifiable sentence), `subject`, `predicate` (exact canonical vocabulary ID), `object`, `polarity`, `conditions_and_scope` (or `"not_specified_in_source"`), `quantitative_values` (array of `{metric, value, unit?, comparator_or_baseline?, uncertainty_or_ci?, p_value?, sample_size?}`), optional `negation_or_caveat` and `falsifiability_note`.
- **`evidence`**: `doc_id`, `section_id`, `section_title`, `page` (exact integer from `source_index.json` or `null`), `paragraph_id`, `sentence_ids`, optional `figure_id`/`table_id`/`equation_id`, verbatim `evidence_span` (1–2 minimal sentences), `evidence_type`, `confidence`, and auditable `confidence_rationale`.
- **`provenance`**: Copy verified metadata from `provenance_registry[doc_id]`; verify against Front Matter and keep missing fields strictly as `"not_reported"`.
- **`uncertainty`**: Document every genuinely unverified item (missing metadata, visual-only figure data, conflicting results, unsupported task queries, OCR caveats).

---

### Stage 4 — Deterministic 7-Dimension Audit & Surgical Repair
Run the deterministic deduplicator (if needed) and strict 7-dimension auditor:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B "$SKILL_DIR/scripts/nanopub_workflow.py" dedupe --work-dir /app/work
PYTHONDONTWRITEBYTECODE=1 python3 -B "$SKILL_DIR/scripts/nanopub_workflow.py" audit --work-dir /app/work --strict
```

Inspect `/app/work/audit_report.json`. The auditor checks all 7 gates:
1. `ATOM_*` — Atomicity, sentence count, clause splitting, non-paragraph-dumping.
2. `PRED_*` — Controlled predicate vocabulary, no self-loops, causal-upgrade blocking, polarity consistency.
3. `EVID_*` — Valid `doc_id`/`paragraph_id`/`page`, verbatim `evidence_span` grounding, span minimality, numeric consistency.
4. `TYPE_*` — Epistemic classification (`cited_prior_work` / `author_hypothesis` vs `direct_evidence`) and rationale quality.
5. `PROV_*` — Required provenance completeness (`not_reported` discipline) and anti-fabrication cross-check.
6. `DUP_*` — Exact and near-duplicate assertion detection.
7. `SERIAL_*` — Pure-Python RDF TriG 4-graph syntax & JSON-LD pre-flight validation.

If `audit --strict` exits `1`, fix **only** the flagged assertions in `/app/work/nanopubs_draft.json`, append a brief entry to `change_records`, and re-run `audit --strict` until exit code is `0`.

---

### Stage 5 — Multi-Format Export & Harbor Contract Verification
Run the audit-gated exporter to generate all deliverables in `/app/output/`:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B "$SKILL_DIR/scripts/nanopub_workflow.py" export \
  --work-dir /app/work --output-dir /app/output
```

(Only if an unavoidable external blocker such as an unreadable scanned PDF or unresolvable source corruption prevents full completion, pass `--allow-partial` and set an honest `--status partial` or `--status unverifiable` with a precise `--status-reason`.)

Verify `/app/output/` contains:
- `result.json` (preserves `case_id` + every original `output_contract` field + honest `status`, `sources`, `uncertainty`, `change_records`, `nanopublications`, `audit_summary`)
- `nanopubs.trig` (valid W3C RDF TriG with 4 named graphs `#Head`, `#assertion`, `#provenance`, `#pubinfo` per Nanopublication)
- `nanopubs.jsonld` (W3C JSON-LD 1.1 with full `@context` and `@graph`)
- `nanopubs.jsonl` (1 Nanopublication JSON object per line)
- `nanopubs_table.csv` (UTF-8-BOM flat review table)
- `nanopubs_report.md` (human-reviewable traceability report)
- `audit_report.json` (deterministic verification evidence)

---

## Quick Exception Reference (See `references/edge_cases.md` for Full Playbook)

| Failure / Edge Mode | Required Action |
| :--- | :--- |
| Scanned / image-only PDF | Try `extract --ocr`; if unreadable, emit `status: "unverifiable"` or `"partial"` + `uncertainty` entry. Never hallucinate text. |
| Encrypted / missing / 0-byte file | Log in `sources` and `uncertainty`; continue processing healthy files. |
| Cross-figure / plot-only claim | Set `figure_id`, bind prose/caption span, use `evidence_type: "visual_figure_only"`, never guess unread plot numbers. |
| Missing DOI / year / authors / license | Store exact `"not_reported"` and log in `uncertainty`. Never guess from memory. |
| Unsupported / ungrounded claim | Do not fabricate an assertion; document absence in `uncertainty` (`insufficient_evidence_in_source`). |
| Assertion–evidence conflict | Repair draft assertion to match verbatim evidence (or use `conflicting_evidence` / `contradicts` when auditing external claims). |
| Contradictory subgroups or studies | Emit separate scoped assertions + log `conflicting_findings` in `uncertainty`; never silently merge. |
