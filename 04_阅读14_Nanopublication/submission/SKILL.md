---
name: nanopublication-builder
description: >-
  Construct, verify, deduplicate, and export atomic, evidence-grounded, provenance-complete
  scientific Nanopublications from research papers (PDF, JATS/PubMed XML, Harbor material.json /
  corpus-manifest.json, Markdown, TXT, HTML, DOCX, CSV/TSV, or inline case.json passages).
  Enforces four pillars: atomic falsifiable decomposition (拆得细), minimal sufficient verbatim
  evidence binding with exact paragraph/page/figure locators (对得上), complete W3C 4-graph
  provenance with Trusty SHA-256 URIs and anti-fabrication controls (追得回), and deterministic
  7-dimension auditing with quote-snapping and zero-dependency W3C RDF TriG 1.1, JSON-LD 1.1,
  JSONL, CSV, Markdown, and Harbor contract-preserving result.json export (读得懂). Trigger
  whenever extracting scientific claims, building Nanopublications, verifying paper assertions
  against source evidence, auditing causal over-claiming, or exporting structured knowledge units.
---

# Nanopublication Builder — Scientific Assertion Construction & Verification Skill (V2)

Turn raw scientific sources into **atomic, independently falsifiable, verbatim-grounded, provenance-traceable, W3C machine-readable Nanopublications** in **6–10 turns** cleanly within Harbor runtime budgets (**64 requests / 900s / 16384 tokens per response**).

> **Skill Root Resolution**: Locate this skill's scripts relative to this `SKILL.md` (typically `/skills/weekly-skill/scripts/nanopub_workflow.py` in Harbor). Always run scripts with `PYTHONDONTWRITEBYTECODE=1 python3 -B`.

---

## Core Non-Negotiable Rules

1. **Ground Strictly in Actual Files**: Every assertion, quantitative value, quote, and bibliographic field must come from `/input/case.json`, `/input/task.md`, and the extracted sources under `/app/work/`. Never guess from labels or filenames.
2. **Atomic Falsifiable Claims Only (拆得细)**: One independently falsifiable sentence per `assertion_text` (target 8–45 words, hard max 65 words). Split coordinate outcomes, causal chains, conditional contrasts, null/negative findings, and key limitations into separate Nanopublications.
3. **Controlled Predicates & Causal Discipline**: Pick `predicate` from the 28 canonical IDs (listed in `/app/work/claim_workbench.md` and `references/predicate_vocabulary.json`). **Never** upgrade correlational/observational evidence (`associated with`, `correlated with`, `r =`, `OR =`, `HR =`) into causal predicates (`causes`, `induces`, `prevents`, `activates`, `inhibits`, `treats`, `catalyzes`).
4. **Minimal Verbatim Evidence & Honest Locators (对得上)**: Copy `evidence_span` verbatim from the exact `paragraph_id` in `/app/work/claim_workbench.md` or `/app/work/source_index.json` (1–2 minimal sentences, <= 120 words). Match every number and polarity exactly. Preserve exact JATS/`material.json` `paragraph_id`s and set `page` to an integer **only** for paginated PDFs (`null` for XML/JSON/MD/TXT — never fabricate `page: 1`).
5. **Honest Epistemic Status & Anti-Fabrication Provenance (追得回)**: Classify `evidence_type` honestly (`direct_evidence`, `indirect_inference`, `author_hypothesis`, `cited_prior_work`, `visual_figure_only`, `conflicting_evidence`). Keep per-paper provenance isolated; write exact `"not_reported"` for genuinely absent DOI, authors, year, version, or license.
6. **Contract-First, Zero-Null Deliverables (读得懂)**: Inspect `output_contract` in `/input/case.json` and any explicit output filenames in `/input/task.md`. Export with `nanopub_workflow.py export` so every contract key is populated cleanly and custom requested filenames are mirrored automatically.

---

## 6–10 Turn DeepSeek Operational Playbook

### Turn 1 — Single-Command `prepare` (Polymorphic Discovery + Extraction + Claim Workbench)
Run **one** command immediately on Turn 1. It handles `corpus-manifest.json`, `material.json` / `primary-material.json` / `secondary-material.json`, JATS XML (including formulas/sub/sup/tables/floats), inline `case.json` passages, 2-column PDFs, MD/TXT/HTML/DOCX/CSV, saves an early honest `status: "partial"` `/app/output/result.json`, and builds `/app/work/claim_workbench.md`:

```bash
SKILL_DIR="$(dirname "$(readlink -f /skills/weekly-skill/SKILL.md 2>/dev/null || echo /skills/weekly-skill/SKILL.md)")"
PYTHONDONTWRITEBYTECODE=1 python3 -B "$SKILL_DIR/scripts/nanopub_workflow.py" prepare \
  --input-dir /input --work-dir /app/work --output-dir /app/output
```

> **Scanned PDF Check**: If `/app/work/source_overview.md` reports `extraction_status: scanned_or_image_only`, re-run `extract --work-dir /app/work --ocr` once. If still unreadable, follow `references/edge_cases.md` §1 and never invent text.

---

### Turn 2 — Contract & High-Recall Workbench Read
Read these files in parallel:
1. `/input/task.md` and `/input/case.json` (confirm exact task questions, scope, language, `output_contract` fields, and any custom output filenames).
2. `/app/work/claim_workbench.md` (token-budgeted high-recall map organized **Results -> Abstract -> Discussion/Limitations -> Methods -> Introduction**, complete with the 28-predicate quick reference, exact `(doc_id, section_id, paragraph_id, page)` headers, epistemic tags, and verbatim candidate sentences).
3. Only read targeted `/app/work/sections/<doc>_<sec>.txt` files if a Results table, figure caption, or Methods/Limitations section needs full context beyond the workbench.

---

### Turns 3–5 — Atomic Claim Decomposition & Draft Population
Write all verified Nanopublications into `/app/work/nanopubs_draft.json` (preserving `schema_version`, `case_id`, `provenance_registry`, `uncertainty`, and `change_records`). Maximize **completeness and fidelity**:
- Cover every major empirical result, comparative benchmark, null/negative finding (`has_no_significant_effect_on`, `polarity: "null_no_effect"`), mechanistic/causal finding (when backed by interventional data), subgroup contrast, and explicit study limitation/scope boundary (`applicable_to` / `requires_condition`).
- Prioritize **Results / Tables / Captions** over Abstract summaries when the same finding appears in both.
- Preserve genuine contradictions across subgroups or papers as **separate scoped assertions** (never merge conflicts!) and log them in `uncertainty[]`.
- Required structure per entry in `nanopublications[]` (see `schemas/nanopub.schema.json` & `references/field_dictionary.md`):
  - `assertion_id`: e.g. `"A001"`, `"A002"`.
  - `assertion`: `{assertion_text, subject, predicate, object, polarity, conditions_and_scope, quantitative_values, negation_or_caveat?, falsifiability_note?}`.
  - `evidence`: `{doc_id, section_id, section_title?, page, paragraph_id, sentence_ids?, figure_id?, table_id?, equation_id?, evidence_span, evidence_type, confidence, confidence_rationale, supporting_citations?}`.
  - `provenance`: Copy from `provenance_registry[doc_id]` (keeping missing fields strictly `"not_reported"`).

---

### Turn 6 — Chained `normalize-draft` + `dedupe` + `audit --strict`
Run normalization, deduplication, and the deterministic 7-dimension auditor in **one** command:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B "$SKILL_DIR/scripts/nanopub_workflow.py" normalize-draft --work-dir /app/work && \
PYTHONDONTWRITEBYTECODE=1 python3 -B "$SKILL_DIR/scripts/nanopub_workflow.py" dedupe --work-dir /app/work && \
PYTHONDONTWRITEBYTECODE=1 python3 -B "$SKILL_DIR/scripts/nanopub_workflow.py" audit --work-dir /app/work --strict
```

What `normalize-draft` (alias `snap-quotes`) automatically handles with zero fabrication:
- Snaps trivial punctuation/dash/whitespace drift in `evidence_span` to the exact verbatim substring **only** inside that exact `paragraph_id` when normalized overlap >= `0.92` and numbers match.
- Maps predicate aliases/inflections from `predicate_vocabulary.json` to exact canonical IDs.
- Syncs missing `section_id`, `sentence_ids`, `figure_id`/`table_id`/`equation_id` anchors, and `provenance_registry` fields.
- Assigns deterministic Trusty-style SHA-256 `nanopub_id` (`urn:nanopub:sha256:...`) and logs every edit in `change_records`.

---

### Turns 7–8 (Only If Needed) — Surgical Audit Repair
If `audit --strict` exits `1`, inspect `/app/work/audit_report.json` across the 7 hard gates (`ATOM_*`, `PRED_*`, `EVID_*`, `TYPE_*`, `PROV_*`, `DUP_*`, `SERIAL_*`). Fix **only** the flagged entries in `/app/work/nanopubs_draft.json`, append a concise entry to `change_records`, and re-run `normalize-draft && audit --strict` until exit code is `0`.

---

### Turn 9 — Contract-Complete Multi-Format `export`
If `/input/case.json`'s `output_contract` requests custom task-specific fields (e.g., a custom verdict, direct question answer, or special summary key) not already covered by automatic semantic mapping, write them to `/app/work/contract_values.json` and pass `--contract-values /app/work/contract_values.json`:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B "$SKILL_DIR/scripts/nanopub_workflow.py" export \
  --work-dir /app/work --output-dir /app/output
```

*(Pass `--allow-partial --status partial` or `--status unverifiable` with `--status-reason "..."` ONLY when an unavoidable external blocker such as an unreadable scanned PDF or runtime budget ceiling prevents full completion — never lose completed partial work!)*

---

### Turn 10 — Final Output Verification
Confirm `/app/output/` contains all verified deliverables (plus any mirrored custom filenames requested by `case.json`/`task.md`):
- `result.json` — preserves `case_id` + every `output_contract` field (zero `null`s, no raw-text bloat) + honest `status`, `sources`, `uncertainty`, `change_records`, `nanopublications`, `audit_summary`, `artifacts`.
- `nanopubs.trig` — valid W3C RDF TriG 1.1 with 4 named graphs (`#Head`, `#assertion`, `#provenance`, `#pubinfo`), `prov:wasDerivedFrom`, `cito:citesAsEvidence`, `pav:authoredBy`, `dcterms:created`, `npx:introduces`, and typed XSD literals.
- `nanopubs.jsonld` — W3C JSON-LD 1.1 (`@version: 1.1`) with full `@context` and 4 named `@graph` blocks per Nanopublication.
- `nanopubs.jsonl` — 1 Nanopublication JSON object per line.
- `nanopubs_table.csv` — UTF-8-BOM flat review spreadsheet.
- `nanopubs_report.md` — human-reviewable traceability report.
- `audit_report.json` — deterministic 7-dimension audit proof.

---

## Quick Exception Reference (Full Details in `references/edge_cases.md`)

| Failure / Edge Mode | Required Action |
| :--- | :--- |
| Scanned / image-only PDF | Try `extract --ocr`; if unreadable, export with `--allow-partial` (`status: "unverifiable"` or `"partial"`) + `uncertainty` entry. Never invent text. |
| Encrypted / missing / 0-byte file | Logged in `sources` and `uncertainty`; continue processing all healthy files cleanly. |
| Cross-figure / plot-only claim | Set `figure_id`, bind prose/caption verbatim span, use `evidence_type: "visual_figure_only"`, never guess unread plot coordinates. |
| Missing DOI / year / authors / license | Store exact `"not_reported"` and log in `uncertainty`. Never guess from memory or leak metadata across papers. |
| Unpaginated format (XML / JSON / MD / TXT) | Set `evidence.page: null` and preserve exact JATS/`material.json` `paragraph_id`. Never fabricate `page: 1`. |
| Unsupported claim / absent evidence | Do not fabricate an assertion; document absence in `uncertainty` (`insufficient_evidence_in_source`). |
| Contradictory subgroups or papers | Emit separate scoped assertions + log `conflicting_findings` in `uncertainty`; never silently collapse conflicts. |
