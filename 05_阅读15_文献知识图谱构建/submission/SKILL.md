---
name: literature-knowledge-graph
description: Build evidence-grounded multi-paper scientific Literature Knowledge Graphs with strict JATS paragraph_id anchoring, cross-paper entity alignment plus non-merge conflict guards, 8-dimension deterministic auditing, >=3 executable graph queries, incremental paper updates, and multi-format export (JSON/CSV/GraphML/Mermaid/Markdown/PNG + contract-compliant result.json). Supports the two-paper Harbor revised bundle (corpus-manifest.json, material.json, primary-material.json, secondary-material.json, secondary-publisher.xml) and generic PDF/Markdown/JSON corpora.
---

# Literature Knowledge Graph Construction (`literature-knowledge-graph`)

> **Core Principle**: Every node and every edge MUST trace back to an independent paper's verified `source_id`, exact `paragraph_id` (JATS paragraph ID, NEVER fabricated PDF page numbers), and verbatim short `evidence_quote`. Preserve both cross-paper canonical alignments (`merge_decisions`) and explicit do-not-merge boundaries (`non_merge_decisions`), execute >= 3 real graph queries with grounded subgraphs and gap honesty, and verify with the 8-dimension deterministic auditor before export.

---

## 0. Mandatory Special Input Revision & Guardrails (Read First!)

1. **Two-Paper Independent Input Bundle & Root Metadata Isolation**:
   - The input directory (`/input`) provides two independent, redistributable papers via `corpus-manifest.json`, `primary-material.json`, `secondary-material.json`, combined `material.json`, and `secondary-publisher.xml` (or fallback PDF/MD/TXT/JSON files).
   - **CRITICAL**: Root `DOI`, `title`, and `authors` in `/input/case.json` belong **ONLY to the primary paper**. NEVER copy or inherit primary root metadata onto the secondary paper — always read secondary metadata from `corpus-manifest.json`, `secondary-material.json`, or `secondary-publisher.xml`.
   - **Multi-Format Trap Guard**: Multiple file formats of the SAME paper (e.g., `primary-material.json` + `material.json`, or identical hash/DOI) do **NOT** count as cross-paper evidence. True `cross_paper: true` status requires `>= 2` distinct independent `source_id`s verified in `corpus_index.json`.

2. **JATS `paragraph_id` Anchoring — NEVER Fabricate PDF Pages**:
   - When `no_pdf_pages: true` (the revised JATS JSON/XML bundle has NO PDF pages), anchor every substantive node and edge to `location_type: "jats_paragraph_id"` using exact `(source_id, paragraph_id, evidence_quote)`.
   - **FORBIDDEN**: Never output `page: 1`, `pdf_page: 1`, `location_type: "pdf_page"`, or call self-created pagination `"原PDF页"` when the bundle has no PDF files! Only use `location_type: "pdf_page"` when parsing an actual `.pdf` file with real page numbers.
   - **Linearized Formula Cross-Check**: JSON text linearizes inline math, subscripts, and superscripts. Always check `work/jats_xml_verification.json` or run `verify-xml` against `secondary-publisher.xml` before quoting chemical formulas, exponents, or equations.
   - **Absent Modalities**: The bundle provides NO image pixels, supplementary files, or raw clinical/experimental data. NEVER infer or fabricate numerical values from absent figures, supplements, or raw datasets — record them explicitly in `unreported_items`.

3. **Strict Alignment vs. Non-Merge Conflict Discipline**:
   - Keep both papers' nodes, edges, and independent `source_id`s inside **ONE unified Knowledge Graph**.
   - **DO NOT force every shared term or alias to merge!** Sharing a generic material/method term (e.g., `TiO2 catalyst`, `CNN`, `patient cohort`) does NOT mean two papers used the same physical sample, model instance, dataset/cohort, or experimental condition.
   - Explicitly populate BOTH:
     - `merge_decisions`: verified cross-paper canonical concepts (`Method`, `Metric`, `Task`, `Researcher`, or explicitly canonical concepts) with `merge_type`, `canonical_node_id`, `aliases`, `source_ids` (>= 2 distinct independent papers), and `rationale`.
     - `non_merge_decisions`: shared-term or homonym candidates kept intentionally separate with `node_ids`, `shared_surface_term`, `reason_code`, `source_ids`, and `rationale`.
   - **NEVER** merge `Finding_Claim` nodes across papers and **NEVER** collapse differing numerical results or experimental conditions into a single conclusion — link paper-specific findings with `supports`, `contradicts`, or `compared_with` edges carrying explicit `conditions`.

4. **Budget & Early Checkpointing (64 requests / 900s / 16384 tokens)**:
   - Run `prepare` on Turn 1 to bootstrap inputs, ingest both papers, cross-check `secondary-publisher.xml`, generate concise per-paper reading packs (`work/reading/*.md`), and write an early honest `status: "partial"` checkpoint to `/app/output/result.json`.
   - Always invoke Python with `PYTHONDONTWRITEBYTECODE=1 python3 -B`.

---

## 1. 6-Stage Execution Playbook

Let `SKILL_DIR` be the installed skill directory (typically `/skills/weekly-skill`, or locate `scripts/kg_workflow.py` relative to this `SKILL.md`).

### Stage 1 & 2 — Prepare (Bootstrap + Multi-Paper Ingest + JATS XML Check + Scaffold)
Execute in a **single shell call** right after reading `/input/task.md`:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/kg_workflow.py prepare \
  --input-dir /input --work-dir /app/work --output-dir /app/output
```

If `secondary-publisher.xml` or other XML files exist, inspect all linearized sub/sup/inline-formula paragraphs immediately:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/kg_workflow.py verify-xml \
  --work-dir /app/work
```

Outputs created in `/app/work`:
- `bootstrap_manifest.json` (detected files, `no_pdf_pages`, isolated `primary_only_root_metadata`)
- `corpus_index.json` (authoritative `(source_id, paragraph_id)` lookup index + independent paper registry)
- `jats_xml_verification.json` (subscripts, superscripts, inline/display formulas, and tables from JATS XML)
- `alignment_candidates.json` (cross-paper acronyms, shared terms, acronym collisions, and non-merge risk hints)
- `reading/<source_id>.md` (annotated per-paper reading packs with exact `[source_id | paragraph_id]` headers)
- `kg_draft.json` (pre-populated with verified isolated `papers` metadata and controlled ontology reference)
- Early honest `status: "partial"` checkpoint written to `/app/output/result.json` preserving all `output_contract` fields and `case_id`.

---

### Stage 3 — Evidence-Grounded Extraction & Unified Graph Construction
Read `/input/task.md`, `/app/work/reading/<source_id>.md` for EVERY independent paper, and `/app/work/alignment_candidates.json`.
Populate `/app/work/kg_draft.json` strictly following `references/ontology.json` and `schemas/knowledge_graph.schema.json`:

- **Controlled `entity_type` (8 types)**: `Researcher`, `Material`, `Method`, `Task`, `Dataset_Cohort`, `Metric`, `Condition`, `Finding_Claim`.
- **Controlled `relation_type` (12 types)**: `uses`, `evaluates_on`, `measured_by`, `compared_with`, `outperforms`, `supports`, `contradicts`, `causes`, `correlates_with`, `requires_condition`, `derived_from`, `reported_by`.
- **Controlled `attribution`**: `author_direct` | `cited_prior_work` | `speculative_hypothesis`.
- **Controlled `evidence_strength`** (edges): `direct_experimental` | `quantitative_comparison` | `qualitative_observation` | `indirect_inference`. (NEVER add co-occurrence-only edges, and NEVER label `speculative_hypothesis` as `direct_experimental` or `quantitative_comparison`!)
- **Mandatory `evidence_refs` on EVERY node & edge**:
  ```json
  {
    "source_id": "<exact source_id from corpus_index.json>",
    "paragraph_id": "<exact JATS paragraph_id from reading pack>",
    "location_type": "jats_paragraph_id",
    "evidence_quote": "<exact verbatim short quote copied from that paragraph>"
  }
  ```
- **Preserve Conditions & Quantitative Values**: Every `measured_by`, `outperforms`, and `compared_with` edge carrying quantitative metrics MUST record `quantitative_value` AND explicit `conditions` (sample/cohort/temperature/protocol/baseline) so cross-paper results are never collapsed!
- **Document BOTH `merge_decisions` AND `non_merge_decisions`** plus `conflicts_and_uncertainties` and `unreported_items`.

---

### Stage 4 — 8-Dimension Deterministic Audit (Strict Self-Correction Gate)
Run the strict auditor before querying and again after querying:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/kg_workflow.py audit \
  --kg /app/work/kg_draft.json --work-dir /app/work --strict
```

The auditor enforces 8 deterministic checks:
1. Independent paper provenance & metadata isolation (catches leaked primary DOI/title/authors on secondary paper AND catches fabricated PDF page claims when `no_pdf_pages=true`).
2. Verbatim `evidence_quote` grounding in exact `(source_id, paragraph_id)` (+ JATS XML formula match).
3. Multi-paper coverage & multi-format trap guard (`cross_paper: true` requires `>= 2` distinct independent papers).
4. Alignment & non-merge discipline (validates `merge_decisions`, blocks `Finding_Claim` merging, catches undocumented cross-paper instance pairs sharing core terms!).
5. Controlled ontology, attribution, and evidence strength consistency (rejects co-occurrence-only and speculation-as-direct-evidence).
6. Graph structural integrity (unique IDs, zero dangling endpoints, no duplicate edges).
7. Executed query coverage (`>= 3` queries) & result subgraph verification (when `--query-results` is supplied).
8. Absent-modality honesty (flags fabricated claims of reading image pixels/supplements/raw data).

If exit code is `1`, inspect `/app/work/audit_report.md`, fix EVERY `ERROR` in `kg_draft.json`, and re-run until exit code is `0`!

---

### Stage 5 — Executable Graph Queries (>= 3 Real Queries) & Optional Incremental Update
Run the deterministic pure-Python query engine (executes >= 5 grounded scientific queries including cross-paper alignment vs non-merge comparison, multi-hop evidence paths, conflict & condition divergence audit, quantitative measurement pattern query, and explicit unanswerable/gap boundary check):

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/kg_workflow.py query \
  --kg /app/work/kg_draft.json --work-dir /app/work --mode default-suite
```

If `/input/task.md` specifies additional domain questions, write a JSON query spec file `/app/work/custom_queries.json` and pass `--custom-spec /app/work/custom_queries.json` to `query --mode default-suite`, OR run targeted `neighbors`, `path`, `pattern`, `cross-paper`, `conflicts`, `gap-check` queries.

**Incremental Update (when adding a new paper or demonstrating incremental ingestion)**:
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/kg_workflow.py update \
  --base-kg /app/work/base_kg.json --delta-kg /app/work/new_paper_kg.json \
  --out-kg /app/work/updated_kg.json --work-dir /app/work
```
This preserves 100% of existing canonical `node_id`s and `edge_id`s while conservatively aligning canonical concepts, guarding distinct instance nodes into `non_merge_decisions`, flagging conflicting edges, and writing `incremental_update_log.json`.

**Re-run Final Strict Audit including Executed Queries**:
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/kg_workflow.py audit \
  --kg /app/work/kg_draft.json --work-dir /app/work \
  --query-results /app/work/query_results.json --require-queries --strict
```

---

### Stage 6 — Multi-Format Export & Contract-Compliant Publishing
Export all final artifacts and `/app/output/result.json`:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/kg_workflow.py export \
  --kg /app/work/kg_draft.json --input-dir /input --work-dir /app/work --output-dir /app/output
```

Artifacts produced in `/app/output/`:
- `knowledge_graph.json` (canonical unified KG)
- `nodes.csv` & `edges.csv` (tabular exports with full provenance columns)
- `knowledge_graph.graphml` (validated XML GraphML)
- `knowledge_graph.mmd` (Mermaid flowchart showing per-paper clusters, cross-paper canonical nodes, and non-merge guards)
- `query_results.json` & `query_results.md` (>= 3 executed queries with grounded subgraphs & gap boundaries)
- `audit_report.json` (8-dimension verification report)
- `kg_report.md` (comprehensive scientific report with provenance, alignment/non-merge tables, conflicts, and queries)
- `kg_preview.png` (real rendered matplotlib visualization preview when matplotlib is available)
- `result.json` (preserves ALL original `output_contract` fields + `case_id`, with honest `status`, `sources`, `uncertainty`, and `change_records`)

---

## 2. Exception & Fallback Playbook (Summary)

- **Missing or malformed secondary file / PDF parse failure**: Do NOT fabricate missing text. Record exact failure in `unreported_items` and `uncertainty`, set honest `status: "partial"`, and deliver audited graph over available sources.
- **Unanswerable query or absent modality**: Return `answer_status: "undetermined_or_unreported"` with explicit reason rather than guessing.
- **Approaching turn/time budget**: Export the best audited checkpoint early (`export`) so `/app/output/result.json` and graph artifacts are always valid and inspectable.
- See `references/input_revision_guide.md`, `references/methodology.md`, and `references/edge_cases.md` for detailed guidance.
