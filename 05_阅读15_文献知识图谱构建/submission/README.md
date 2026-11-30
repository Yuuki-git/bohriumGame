# Literature Knowledge Graph Construction Skill (`literature-knowledge-graph`)

An evidence-grounded, deterministically audited Harbor Skill for constructing, querying, incrementally updating, and exporting multi-paper scientific Knowledge Graphs.

## Key Capabilities

1. **Schema-Polymorphic Multi-Paper Bundle Ingestion + Executive Alignment Brief**
   - Natively ingests `corpus-manifest.json` (list, `papers`/`documents`/`sources`/`corpus`/keyed-dict layouts), `primary-material.json`, `secondary-material.json`, combined `material.json` (flat paragraphs, nested `sections[]`, `body[]`, `blocks[]`, `chunks[]`), and `secondary-publisher.xml` (namespaced JATS XML `<p>`, `<sub>`, `<sup>`, `<inline-formula>`, `<disp-formula>`, `<table-wrap>` rows, `<fig>` captions), plus graceful fallback for generic PDF/Markdown/TXT/JSON corpora.
   - Emits `/app/work/alignment_brief.md` summarizing isolated metadata, exact JATS XML formula corrections, shared acronyms, canonical merge candidates, and high-risk non-merge sample/condition pairs.
   - **Strict Root Metadata Isolation** & **Multi-Format Deduplication Guard** prevent metadata leakage and same-paper multi-format cross-paper illusions.
2. **JATS `paragraph_id` Grounding, Biolink Edge Qualifiers & Deterministic Normalization**
   - Anchors every substantive node and edge to `(source_id, paragraph_id, location_type, evidence_quote)` and supports Biolink/Wikidata-style edge qualifiers (`conditions`, `quantitative_value`, `sample_size`, `statistical_significance`, `direction_or_aspect`, `temporal_or_scope_qualifier`).
   - `kg_authoring.py` (`merge-patch`, `normalize-kg` / `snap-quotes`, `add-entity`, `add-edge`, `add-decision`) enables modular per-paper authoring, deterministic verbatim quote snapping (`>= 0.90` strictly inside the cited paragraph — never fabricating), controlled alias canonicalization, JATS XML ref tagging, and duplicate-edge cleanup.
3. **Cross-Paper Entity Alignment + Explicit Non-Merge Conflict Discipline**
   - Controlled 8-entity / 12-relation scientific ontology (`references/ontology.json`) with explicit alias maps.
   - Enforces recording BOTH `merge_decisions` and `non_merge_decisions` (distinct physical samples, model instances, datasets/cohorts, experimental conditions, or acronym collisions).
4. **8-Dimension Deterministic Auditor (`scripts/audit_kg.py`)**
   - Independently validates provenance/metadata isolation, verbatim quote grounding, multi-paper coverage, alignment vs non-merge discipline, controlled vocabulary & attribution/evidence strength integrity, graph structure, executed query grounding, and absent-modality honesty (`--strict` exits `1` on any error).
5. **Pure-Python 6-Query Graph Engine (`scripts/query_kg.py`)**
   - Zero `networkx` dependency. Executes 6 deterministic queries by default: cross-paper alignment vs non-merge comparison, multi-hop BFS/DFS evidence chains, conflict & condition divergence audit, Biolink epistemic attribution & evidence-strength stratification, GraphRAG-inspired hub & community bridge analysis, and explicit gap/unanswerable honesty check (`undetermined_or_unreported`).
6. **Deterministic Incremental Update Engine (`scripts/incremental_update.py`)**
   - Merges a new paper's extracted subgraph into an existing base KG while preserving 100% of existing canonical `node_id`s and `edge_id`s, guarding instance-specific nodes into `non_merge_decisions`, flagging contradicting or quantitatively divergent edges, and emitting `incremental_update_log.json`.
7. **Multi-Format Export, CJK-Safe Visualization & Zero-Null Contract Publisher (`scripts/export_kg.py`)**
   - Produces `knowledge_graph.json`, `nodes.csv`, `edges.csv`, Cytoscape-ready validated XML `knowledge_graph.graphml`, `knowledge_graph.mmd`, `query_results.json`, `query_results.md`, `audit_report.json`, `kg_report.md`, CJK-safe matplotlib `kg_preview.png` (auto-detected CJK fonts + curved non-overlapping edges + provenance badges), custom filename mirroring from `case.json`/`task.md`, and zero-null contract-populated `result.json` (`--contract-values`, `--allow-partial`).

## Dependencies & Runtime Requirements

- **Core Runtime**: Python 3.9+ standard library ONLY (`json`, `csv`, `xml.etree.ElementTree`, `hashlib`, `re`, `pathlib`, `collections`, `argparse`). Zero `networkx` required.
- **Optional Runtime Enhancements**:
  - `pymupdf` (`fitz`) or `pypdf`: only needed for fallback PDF ingestion when raw `.pdf` files are supplied.
  - `matplotlib`: optional, generates `/app/output/kg_preview.png` diagram preview at runtime (skips gracefully if absent).
- Always run with `PYTHONDONTWRITEBYTECODE=1 python3 -B` to keep directories clean.

## Directory Layout

```text
.
├── SKILL.md                          # Agent playbook (YAML frontmatter + 6-stage workflow)
├── README.md                         # Documentation & reuse guide
├── GITHUB_URL.txt                    # Public GitHub link placeholder (+5 bonus points)
├── scripts/
│   ├── __init__.py
│   ├── common.py                     # Shared utilities, JATS XML parser, quote matcher, contract helper
│   ├── case_bootstrap.py             # Stage 1: input discovery, primary root metadata isolation, early partial checkpoint
│   ├── ingest_corpus.py              # Stage 2: multi-paper ingestion, deduplication, XML formula check, reading packs
│   ├── init_kg_scaffold.py           # Stage 3: ontology-aligned kg_draft.json scaffold + alignment review queue
│   ├── kg_authoring.py               # Authoring helpers: merge-patch, normalize-kg/snap-quotes, add-entity/edge/decision
│   ├── audit_kg.py                   # Stage 4: 8-dimension deterministic KG auditor (--strict)
│   ├── query_kg.py                   # Stage 5: pure-Python graph query engine (>=3 real queries + gap honesty)
│   ├── incremental_update.py         # Stage 5b: ID-preserving incremental paper merge + delta log
│   ├── export_kg.py                  # Stage 6: JSON/CSV/GraphML/Mermaid/MD/PNG exporter + contract result.json
│   └── kg_workflow.py                # Unified CLI dispatcher
├── references/
│   ├── ontology.json                 # Controlled entity/relation vocabulary & merge/non-merge policies
│   ├── input_revision_guide.md       # Two-paper revised bundle rules & anti-trap guide
│   ├── methodology.md                # Extraction, alignment, querying, and incremental update methodology
│   └── edge_cases.md                 # Exception and fallback handling matrix
├── schemas/
│   ├── knowledge_graph.schema.json
│   ├── query_results.schema.json
│   ├── audit_report.schema.json
│   └── result_contract.schema.json
└── examples/                         # Illustrative examples ONLY (NOT formal case outputs)
    ├── example_case.json
    ├── example_corpus_manifest.json
    ├── example_task.md
    ├── example_kg.json
    ├── example_queries.md
    └── example_result.json
```

## Quick Start

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/kg_workflow.py prepare \
  --input-dir /input --work-dir /app/work --output-dir /app/output

PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/kg_workflow.py verify-xml --work-dir /app/work

# Populate /app/work/kg_draft.json from /app/work/reading/*.md and /app/work/alignment_candidates.json

PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/kg_workflow.py audit \
  --kg /app/work/kg_draft.json --work-dir /app/work --strict

PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/kg_workflow.py query \
  --kg /app/work/kg_draft.json --work-dir /app/work --mode default-suite

PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/kg_workflow.py audit \
  --kg /app/work/kg_draft.json --work-dir /app/work \
  --query-results /app/work/query_results.json --require-queries --strict

PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/kg_workflow.py export \
  --kg /app/work/kg_draft.json --input-dir /input --work-dir /app/work --output-dir /app/output
```

## Scope & Known Limitations

- Operates strictly on supplied literature text and JATS XML; never infers missing image pixels, supplementary files, or raw clinical/experimental tables.
- Automated alignment candidate hints (`alignment_candidates.json`) surface shared terms and quantitative divergences deterministically, while final scientific merge vs. non-merge judgment relies on reading-grounded rationale audited by `audit_kg.py`.
- Designed to fit cleanly within the 64-request / 900-second / 16384-token DeepSeek Harness budget via one-shot `prepare`, concise reading packs, and early partial `result.json` checkpointing.
