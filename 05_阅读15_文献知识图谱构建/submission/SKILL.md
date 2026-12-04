---
name: literature-knowledge-graph
description: Build evidence-grounded multi-paper scientific Literature Knowledge Graphs with JATS paragraph_id anchoring, isolated per-paper provenance, cross-paper entity alignment plus non-merge guards, 8-dimension deterministic auditing, numeric traceability, >=3 pure-Python graph queries, ID-preserving incremental updates, and multi-format export (JSON/CSV/GraphML/Mermaid/Markdown/PNG + contract-strict result.json). Supports revised Harbor JATS bundles (corpus-manifest.json, material.json, primary/secondary-material.json, secondary-publisher.xml/.nxml) and PDF/MD/TXT/JSON corpora. Do NOT use for single-paper prose summaries, manuscript polishing/translation, literature search/PDF downloading, BibTeX formatting, figure plotting, or general code debugging.
---

# Literature Knowledge Graph Construction (`literature-knowledge-graph`)

Construct **evidence-grounded, provenance-isolated, conflict-honest multi-paper scientific Knowledge Graphs** verified by deterministic auditing, numeric traceability, and output-contract leak gates.

> **Runtime & Budget (`64 requests / 900s / 16384 tokens`)**: Scripts live beside this `SKILL.md` (`/skills/weekly-skill/scripts/kg_workflow.py`). Always invoke Python with `PYTHONDONTWRITEBYTECODE=1 python3 -B` (zero `__pycache__`/`.pyc`). Decouple `parse_status` (`ok|partial|failed`) from `case_status`/`status` (`completed|partial|blocked|failed`); bootstrap checkpoints are never `completed`.

---

## Workflow

Let `SKILL_DIR="$(dirname "$(readlink -f /skills/weekly-skill/SKILL.md 2>/dev/null || echo /skills/weekly-skill/SKILL.md)")"`.

### Step 1 — Read `/input/case.json` (`output_contract`) & `/input/task.md` Verbatim FIRST
Read `/input/case.json` (depth `<= 4` if nested) and `/input/task.md` line-by-line before ingesting files:
- Record exact `case_id`, paper roles, domain questions, and required deliverables.
- Inspect `output_contract` (`dict` template, `list[str]`/`list[dict]`, `required_fields`/`required_keys`/`fields`, or JSON Schema `properties`/`required`): preserve literal fixed tokens verbatim, and list custom keys for `/app/work/contract_answers.json` (`--contract-answers`) so no `TBD`/`TODO`/`<...>`/`a|b`/`string` or unchanged template text leaks.
- **Metadata Isolation**: root `doi`/`title`/`authors` in `case.json` belong **ONLY to the primary paper**—never copy onto secondary papers.

### Step 2 — Prepare Corpus, Verify JATS XML & Scaffold
Run bootstrap, multi-paper ingestion (JSON, dict-keyed `material.json`, JATS `.xml`/`.nxml`, PDF, MD/TXT), format dedup, XML formula verification, and scaffolding:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B "$SKILL_DIR/scripts/kg_workflow.py" prepare \
  --input-dir /input --work-dir /app/work --output-dir /app/output
PYTHONDONTWRITEBYTECODE=1 python3 -B "$SKILL_DIR/scripts/kg_workflow.py" verify-xml --work-dir /app/work
```

Writes `/app/work/`: `bootstrap_manifest.json`, `corpus_index.json`, `jats_xml_verification.json`, `alignment_candidates.json`, `reading/<source_id>.md`, `kg_draft.json`, plus an early non-completed `/app/output/result.json`.

### Step 3 — Populate Grounded `/app/work/kg_draft.json`
Read `/app/work/reading/*.md` and `/app/work/alignment_candidates.json`; verify linearized formulas against `jats_xml_verification.json`. Follow `references/ontology.json` and `schemas/knowledge_graph.schema.json`:
- **Entities (8)**: `Researcher`, `Material`, `Method`, `Task`, `Dataset_Cohort`, `Metric`, `Condition`, `Finding_Claim`.
- **Relations (12)**: `uses`, `evaluates_on`, `measured_by`, `compared_with`, `outperforms`, `supports`, `contradicts`, `causes`, `correlates_with`, `requires_condition`, `derived_from`, `reported_by`.
- **Epistemic fields**: `attribution` (`author_direct|cited_prior_work|speculative_hypothesis`), `evidence_strength` (`direct_experimental|quantitative_comparison|qualitative_observation|indirect_inference`; no co-occurrence-only; never label speculation direct/quantitative).
- **Evidence**: every node/edge needs `evidence_refs` (`source_id`, `paragraph_id`, `location_type`, verbatim `evidence_quote`). Non-PDF papers use `jats_paragraph_id` (or MD/TXT) with `page_count: null`—NEVER fabricate `page: 1`/`pdf_page: 1`/`"原PDF页"`. Use `pdf_page` only for `.pdf`.
- **Unified Graph & Non-Merge**: `cross_paper: true` needs `>= 2` independent `source_id`s. Merge canonical concepts (`Method`/`Metric`/`Task`/`Researcher`) in `merge_decisions`; keep distinct `Material` samples, `Dataset_Cohort`s, and `Condition`s in `non_merge_decisions`. Never merge `Finding_Claim`—link via `supports`/`contradicts`/`compared_with` with `quantitative_value` + `conditions`. Link `conflicts_and_uncertainties` with `node_ids`/`edge_ids`/`evidence_refs`; log absent images/supplements/raw data in `unreported_items`.

### Step 4 — Strict 8-Dimension Audit
Verify provenance isolation, verbatim quotes, coverage, alignment/non-merge guards, ontology, structure, and numeric traceability:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B "$SKILL_DIR/scripts/kg_workflow.py" audit \
  --kg /app/work/kg_draft.json --work-dir /app/work --strict
```

Fix every `ERROR` listed in `/app/work/audit_report.md` and re-run until exit `0`.

### Step 5 — Execute Graph Queries (`>= 3`), Optional Update & Final Audit
Run the pure-Python query engine (5 default queries: cross-paper compare, bounded-BFS shortest path, conflict/condition audit, measurement pattern, gap honesty; optional `--custom-spec` or targeted modes `neighbors`/`path --directed`/`pattern`/`cross-paper`/`conflicts`/`gap-check`):

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B "$SKILL_DIR/scripts/kg_workflow.py" query \
  --kg /app/work/kg_draft.json --work-dir /app/work --mode default-suite
```

Optional ID-preserving incremental update (`update --base-kg ... --delta-kg ... --out-kg ... --work-dir /app/work`), then re-verify with executed queries:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B "$SKILL_DIR/scripts/kg_workflow.py" audit \
  --kg /app/work/kg_draft.json --work-dir /app/work \
  --query-results /app/work/query_results.json --require-queries --strict
```

### Step 6 — Contract-Strict Export
Write verified custom `output_contract` answers to `/app/work/contract_answers.json` (omit `--contract-answers` if none) and export:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B "$SKILL_DIR/scripts/kg_workflow.py" export \
  --kg /app/work/kg_draft.json --input-dir /input --work-dir /app/work \
  --output-dir /app/output --strict --contract-answers /app/work/contract_answers.json
```

Export auto-reruns stale/missing `audit` (`kg_sha256`), strips scaffold keys from `knowledge_graph.json`, sanitizes XML 1.0 control chars for GraphML, and outputs `knowledge_graph.json`, `nodes.csv`, `edges.csv`, `knowledge_graph.graphml`, `knowledge_graph.mmd`, `query_results.json/.md`, `audit_report.json`, `kg_report.md`, optional `kg_preview.png`, and `result.json`.

---

## Validation

Export records an 11-check **`verification`** ledger, compact **`document_structure`** (`source_id`, `role`, `title`, `authors`, `year`, `doi`, `location_type`, `page_count`=`null` for non-PDF, `sections`, `xml_verified_paragraphs`, `kg_counts`), and **`missing_information`** in `result.json`:

1. **8-Dimension Audit (`audit_kg.py`)**: `dim1` metadata isolation & per-paper PDF-page guard; `dim2` verbatim/XML-formula/ellipsis quote grounding; `dim3` independent multi-paper coverage & format-dedup guard; `dim4` merge validation & `Material`/`Dataset_Cohort` non-merge guard; `dim5` controlled ontology/attribution/strength; `dim6` unique IDs, zero dangling endpoints, full-signature edge dedup; `dim7` `>= 3` grounded queries; `dim8` absent-modality & conflict honesty.
2. **Numeric Traceability (`numeric_traceability`)**: checks `edge.quantitative_value` numbers against grounded quotes/paragraphs/XML (scientific notation, rounding, Unicode minus).
3. **Contract Integrity & Placeholder Leak Gate (`output_contract_integrity`, `placeholder_leak_gate`)**:
   - Tier 1 catches missing keys, `null`/`""`, strict sentinels (`TBD`/`TODO`/`FIXME`/`<...>`/`{{...}}`/`string`/`a|b`/`待填`/`待补充`/scaffold prompts), and nested sentinels via recursive `any(...)`.
   - Tier 2 catches unchanged `case.json` templates with 0 false positives on real EN/ZH answers via `--contract-answers`.
   - **Exit & Anti-Contradiction**: audit failure, `< 3` queries, or leaks set `verification.output_contract_integrity.status="fail"` (on leak), `verification.status="fail"`, `audit_summary.passed=false`, and downgrade `case_status`/`status` to `"partial"`. `--strict` (without `--allow-partial`) exits `1`; `--allow-partial` exits `0`.

---

## Failure Modes & 900s Degradation Order

See `references/edge_cases.md`, `references/input_revision_guide.md`, and `references/methodology.md`.

| Symptom | Action |
| :--- | :--- |
| Missing/malformed file | Never fabricate text; log in `unreported_items` + `missing_information`; export audited subset with `--allow-partial`. |
| Mixed JSON + PDF bundle | Each paper resolves its own `location_type` and `page_count` (`null` for non-PDF). |
| JATS XML-only (`.xml`/`.nxml`) or dict-keyed JSON | Ingested natively; verify formulas in `jats_xml_verification.json` before quoting. |
| `MISSING_NON_MERGE_DECISION` error | Add `non_merge_decisions` entry with `shared_surface_term` and concrete rationale. |
| Unlinked declared conflict / absent link | Query engine downgrades to `undetermined_or_unreported` (never empty-evidence `conflicting_evidence`). |
| `export --strict` exits `1` on leak | Populate leaked keys in `/app/work/contract_answers.json` and re-run `export --strict --contract-answers ...`. |

### 3-Tier Degradation (`64 requests / 900s / 16384 tokens`)
1. **Tier 1 (`> 180s` left)**: Full extraction, `audit --strict`, `query --mode default-suite`, final `audit --require-queries --strict`, `--contract-answers`, `export --strict` (`case_status: "completed"`).
2. **Tier 2 (`60s–180s` left)**: Finalize core entities/relations/alignments/non-merge guards, run `audit --strict` + `query`, export (`--strict` or `--allow-partial`).
3. **Tier 3 (`< 60s` left)**: Freeze `kg_draft.json`, run `query --mode default-suite`, and run `PYTHONDONTWRITEBYTECODE=1 python3 -B "$SKILL_DIR/scripts/kg_workflow.py" export --kg /app/work/kg_draft.json --input-dir /input --work-dir /app/work --output-dir /app/output --allow-partial`.
