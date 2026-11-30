---
name: literature-knowledge-graph
description: Build high-recall, evidence-grounded multi-paper scientific Literature Knowledge Graphs with schema-polymorphic two-paper JATS ingestion, strict JATS paragraph_id anchoring, cross-paper canonical alignment plus explicit non-merge conflict guards, Biolink-style edge qualifiers, deterministic quote snapping and 8-dimension auditing, 6 executable graph queries, ID-preserving incremental updates, and multi-format export (JSON/CSV/GraphML/Mermaid/Markdown/CJK-safe PNG + zero-null contract-populated result.json).
---

# Literature Knowledge Graph Construction (`literature-knowledge-graph`)

> **Mission**: Turn independent scientific papers into ONE unified, high-recall, fully verifiable Knowledge Graph where EVERY substantive node and edge traces to an independent paper's `(source_id, paragraph_id, evidence_quote)`, cross-paper canonical alignments (`merge_decisions`) and do-not-merge boundaries (`non_merge_decisions`) are explicitly documented, 6 real graph queries execute with grounded subgraphs and gap honesty, and `result.json` populates 100% of `output_contract` fields with zero `null`s.

---

## 0. Non-Negotiable Input Revision Guardrails (Read Before Any Extraction!)

1. **Two-Paper Independent Bundle & Strict Root Metadata Isolation**:
   - The bundle (`/input`) provides two independent real papers via `corpus-manifest.json`, `primary-material.json`, `secondary-material.json`, combined `material.json`, and `secondary-publisher.xml` (plus graceful fallback for generic PDF/MD/TXT/JSON corpora).
   - **IRON RULE**: Root `DOI`, `title`, and `authors` in `/input/case.json` belong **ONLY to Paper 1 (primary)**. NEVER copy or inherit them onto Paper 2 (secondary) — always read Paper 2's metadata from `corpus-manifest.json`, `secondary-material.json`, or `secondary-publisher.xml`.
   - **Multi-Format Trap Guard**: Multiple formats of the SAME paper (`primary-material.json` + `material.json`, or same-paper `.json` + `.md`) NEVER count as cross-paper evidence. `cross_paper: true` requires `>= 2` distinct independent `source_id`s verified in `corpus_index.json`.

2. **JATS `paragraph_id` Anchoring — NEVER Fabricate PDF Pages**:
   - When `no_pdf_pages: true`, anchor every substantive node & edge to `location_type: "jats_paragraph_id"` (or `"xml_element_id"` for verified XML tables) with exact `(source_id, paragraph_id, evidence_quote)`.
   - **FORBIDDEN**: NEVER output `page: 1`, `pdf_page: 1`, `location_type: "pdf_page"`, or call self-created pagination `"原PDF页"` when the bundle has no PDF files!
   - **JATS XML Formula Cross-Check**: JSON text linearizes inline math, subscripts, and superscripts (e.g., `10-3` vs `10^{-3}`, `TiO2` vs `TiO_{2}`). ALWAYS inspect `/app/work/alignment_brief.md` and `verify-xml` against `secondary-publisher.xml` before writing chemical formulas, exponents, or numerical metrics.
   - **Absent Modalities**: The bundle provides NO figure image pixels, supplementary files, or raw clinical/experimental tables. NEVER infer numbers from absent modalities — document them honestly under `unreported_items`.

3. **Alignment vs. Non-Merge Conflict Discipline (Never Collapse Samples or Conditions!)**:
   - Keep BOTH papers' nodes, edges, and independent `source_id`s inside **ONE unified Knowledge Graph**.
   - **NEVER force every shared term to merge!** Sharing a generic material, method, or cohort term (e.g., `TiO2 catalyst`, `CNN`, `patient cohort`, `mice`) does NOT mean two papers used the same physical sample, model instance, dataset/cohort, or experimental condition.
   - Explicitly populate BOTH:
     - `merge_decisions`: verified cross-paper canonical concepts (`Method`, `Metric`, `Task`, `Researcher`, or canonical concept classes) spanning `>= 2` distinct independent `source_id`s with `merge_type`, `canonical_node_id`, `aliases`, `source_ids`, and `rationale`.
     - `non_merge_decisions`: shared-term or homonym candidates kept intentionally separate (`Material` physical samples, `Dataset_Cohort`, `Condition`, parameterized `Method` variants, or acronym collisions) with `node_ids`, `shared_surface_term`, `reason_code`, `source_ids`, and `rationale`.
   - **NEVER** merge `Finding_Claim` nodes across papers and **NEVER** collapse differing numerical findings or experimental conditions into one conclusion — link them via `supports`, `contradicts`, or `compared_with` edges carrying explicit `conditions`.

4. **Budget & Runtime Discipline (64 requests / 900s / 16384 tokens)**:
   - Execute this workflow cleanly in **6–10 turns** using `PYTHONDONTWRITEBYTECODE=1 python3 -B`.
   - `prepare` saves an early honest `status: "partial"` checkpoint to `/app/output/result.json` on Turn 1.

---

## 1. Executive 7-Turn Execution Playbook

Let `WF=/skills/weekly-skill/scripts/kg_workflow.py` (or locate `scripts/kg_workflow.py` relative to this `SKILL.md`).

### Turn 1 — One-Shot Prepare + JATS XML Verification + Read Briefing
Run `prepare` and `verify-xml` in a single shell turn:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/kg_workflow.py prepare \
  --input-dir /input --work-dir /app/work --output-dir /app/output
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/kg_workflow.py verify-xml \
  --work-dir /app/work
```

Immediately read:
1. `/input/task.md` and `/input/case.json` (note all `output_contract` keys and any explicitly requested filenames!).
2. `/app/work/alignment_brief.md` (isolated Paper 1 vs Paper 2 metadata table, exact JATS XML formula corrections, cross-paper canonical merge candidates, and high-risk non-merge sample/condition pairs).
3. `/app/work/reading/<source_id>.md` for **EVERY** independent paper.

---

### Turns 2–4 — High-Recall Paper-by-Paper Extraction via `merge-patch`
Build a **comprehensive, high-recall** Knowledge Graph covering **BOTH independent papers** cleanly without giant single-file JSON truncation!
- **Coverage Target**: Extract rich grounded entities across ALL applicable controlled types from BOTH papers (**aim for 20–40 grounded nodes and 25–50 grounded edges** when full-paper text supports it — include `Researcher`, `Material`, `Method`, `Task`, `Dataset_Cohort`, `Metric`, `Condition`, and `Finding_Claim` from both studies!).
- **Controlled Vocabulary (`references/ontology.json`)**:
  - `entity_type` (8): `Researcher`, `Material`, `Method`, `Task`, `Dataset_Cohort`, `Metric`, `Condition`, `Finding_Claim`.
  - `relation_type` (12): `uses`, `evaluates_on`, `measured_by`, `compared_with`, `outperforms`, `supports`, `contradicts`, `causes`, `correlates_with`, `requires_condition`, `derived_from`, `reported_by`.
  - `attribution` (3): `author_direct` | `cited_prior_work` | `speculative_hypothesis`.
  - `evidence_strength` (4): `direct_experimental` | `quantitative_comparison` | `qualitative_observation` | `indirect_inference`. *(NEVER emit co-occurrence-only edges, and NEVER label `speculative_hypothesis` as `direct_experimental` or `quantitative_comparison`!)*
- **Biolink-Style Edge Qualifiers** (populate whenever reported in text):
  - `conditions` (mandatory on quantitative `measured_by`/`outperforms`/`compared_with`), `quantitative_value`, `sample_size`, `statistical_significance`, `direction_or_aspect`, `temporal_or_scope_qualifier`.
- **Mandatory `evidence_refs` on EVERY node & edge**:
  ```json
  {
    "source_id": "<exact source_id from corpus_index.json>",
    "paragraph_id": "<exact JATS paragraph_id from reading pack>",
    "location_type": "jats_paragraph_id",
    "evidence_quote": "<exact verbatim short quote copied from that paragraph>"
  }
  ```
- **Modular Authoring via `merge-patch`** (Paper 1 patch -> Paper 2 patch -> Cross-Paper Alignments & Decisions patch):
  ```bash
  PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/kg_workflow.py merge-patch \
    --kg /app/work/kg_draft.json --patch /app/work/patch_p1.json
  PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/kg_workflow.py merge-patch \
    --kg /app/work/kg_draft.json --patch /app/work/patch_p2.json
  PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/kg_workflow.py merge-patch \
    --kg /app/work/kg_draft.json --patch /app/work/patch_align.json
  ```
  *(Shared canonical `node_id`s appearing in both patches automatically merge `aliases` + `evidence_refs` and mark `cross_paper: true`!)*

---

### Turn 5 — Deterministic Normalization (`normalize-kg`) + Strict 8-Dimension Audit
Normalize minor quote punctuation/whitespace drift (`>= 0.90` strictly inside that exact paragraph — never fabricating!), canonicalize controlled aliases, auto-tag JATS XML verification, and deduplicate exact edges, then run the strict auditor:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/kg_workflow.py normalize-kg \
  --kg /app/work/kg_draft.json --work-dir /app/work
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/kg_workflow.py audit \
  --kg /app/work/kg_draft.json --work-dir /app/work --strict
```

The auditor enforces 8 deterministic dimensions:
1. Independent paper provenance & primary-to-secondary metadata isolation (+ zero fabricated PDF pages).
2. Verbatim `evidence_quote` grounding in exact `(source_id, paragraph_id)` (+ JATS XML verification).
3. Independent multi-paper coverage & multi-format trap guard (`cross_paper: true` requires `>= 2` independent papers).
4. Alignment (`merge_decisions`) & non-merge discipline (`non_merge_decisions`, blocks `Finding_Claim` over-merge).
5. Controlled ontology, attribution, and evidence-strength consistency.
6. Graph structural integrity (unique IDs, zero dangling endpoints, zero duplicate edges).
7. Executed query coverage (`>= 3`, target 6) & result subgraph verification.
8. Absent-modality honesty & conflict disclosure.

If `audit --strict` exits `1`, inspect `/app/work/audit_report.md`, fix EVERY `ERROR` (using `add-entity`, `add-edge`, `add-decision`, or editing `kg_draft.json`), and re-run until `errors=0`!

---

### Turn 6 — Executable 6-Query Suite (+ Custom Queries & Optional Incremental Update)
Execute the pure-Python 6-query scientific suite (Q1 Cross-Paper Alignment & Non-Merge Guard, Q2 Multi-Hop Evidence Chain, Q3 Conflicts & Condition Boundaries, Q4 Biolink Attribution & Evidence-Strength Audit, Q5 GraphRAG Hub & Community Bridge Analysis, Q6 Gap/Absent-Modality Honesty):

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/kg_workflow.py query \
  --kg /app/work/kg_draft.json --work-dir /app/work --mode default-suite
```

- If `/input/task.md` poses specific domain questions, write `/app/work/custom_queries.json` and pass `--custom-spec /app/work/custom_queries.json` to `query --mode default-suite` (or run `--mode neighbors`, `path`, `cross-paper`, `conflicts`, `attribution`, `hubs`, `pattern`, `gap-check`).
- If incremental paper ingestion is requested or applicable, demonstrate 0% base ID churn with:
  ```bash
  PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/kg_workflow.py update \
    --base-kg /app/work/base_kg.json --delta-kg /app/work/new_paper_kg.json \
    --out-kg /app/work/updated_kg.json --work-dir /app/work
  ```
- Re-run final strict audit including executed queries:
  ```bash
  PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/kg_workflow.py audit \
    --kg /app/work/kg_draft.json --work-dir /app/work \
    --query-results /app/work/query_results.json --require-queries --strict
  ```

---

### Turn 7 — Contract-First Multi-Format Export & Final Verification
If `/input/case.json` defines domain-specific `output_contract` fields that benefit from bespoke text, save them to `/app/work/contract_values.json` and pass `--contract-values /app/work/contract_values.json`. Even without it, `export` automatically populates every `output_contract` key with ZERO `null`s and mirrors any custom filenames requested in `case.json` or `task.md`:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/kg_workflow.py export \
  --kg /app/work/kg_draft.json --input-dir /input --work-dir /app/work --output-dir /app/output
```

Verify final deliverables in `/app/output/`:
- `knowledge_graph.json`, `nodes.csv`, `edges.csv`, `knowledge_graph.graphml` (validated XML), `knowledge_graph.mmd`
- `query_results.json` & `query_results.md` (6+ grounded queries with explicit `undetermined_or_unreported` boundaries)
- `audit_report.json` (`passed: true`, `error_count: 0`) & `kg_report.md`
- `kg_preview.png` (CJK-safe layered matplotlib preview with provenance badges & curved non-overlapping edges)
- `result.json` (preserves ALL `output_contract` keys + `case_id` with ZERO `null` fields, honest `status`, `sources`, `uncertainty`, and `change_records`)

---

## 2. Exception & Recovery Rules

- **Malformed/missing file or PDF parse failure**: Do NOT fabricate missing content. Log exact failure in `unreported_items` and `uncertainty`, export cleanly with `--allow-partial` (`status: "partial"`), and deliver the audited graph over available sources.
- **Unanswerable query or absent modality**: Return `answer_status: "undetermined_or_unreported"` with explicit gap reasoning.
- **Approaching budget limit**: Run `normalize-kg`, `query --mode default-suite`, and `export --allow-partial` immediately so all outputs and `result.json` are valid and inspectable.
- See `references/input_revision_guide.md`, `references/methodology.md`, and `references/edge_cases.md`.
