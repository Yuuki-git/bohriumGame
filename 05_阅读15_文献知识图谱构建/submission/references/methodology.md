# Scientific Literature Knowledge Graph Methodology

This methodology targets the four core evaluation criteria of scientific KG construction: **Extraction Accuracy (抽得准)**, **Relation Fidelity (连得对)**, **Alignment Precision (对得齐)**, and **Queryability & Traceability (查得到、回得去)**.

## 1. Controlled Ontology Design (`references/ontology.json`)

### Entity Types (8)
- `Researcher`: Named authors, labs, consortia, or cited investigators.
- `Material`: Compounds, catalysts, drugs, alloys, biological specimens, substrates, devices. *(Instance-sensitive across papers!)*
- `Method`: Experimental assays, algorithms, synthesis protocols, characterization instruments, statistical tests.
- `Task`: Scientific problem, catalytic reaction, clinical endpoint, prediction benchmark.
- `Dataset_Cohort`: Named datasets, patient cohorts, cell lines, simulation corpora. *(Instance-sensitive across papers!)*
- `Metric`: Quantitative evaluation measures, physical observables, kinetic/clinical endpoints.
- `Condition`: Temperature, pH, electrolyte, dosage, annealing atmosphere, hyperparameter or control setting. *(Instance-sensitive!)*
- `Finding_Claim`: Empirical result, quantitative outcome summary, or mechanistic claim bound to a specific paper. *(NEVER merge across papers!)*

### Relation Types (12)
- Structural/Experimental: `uses`, `evaluates_on`, `measured_by`, `requires_condition`, `derived_from`, `reported_by`.
- Comparative/Epistemic: `compared_with`, `outperforms`, `supports`, `contradicts`, `causes`, `correlates_with`.

## 2. Attribution & Evidence Strength Matrix

Every edge MUST declare both `attribution` and `evidence_strength`:

| `attribution` | Valid `evidence_strength` | Disallowed / Caution |
| --- | --- | --- |
| `author_direct` | `direct_experimental`, `quantitative_comparison`, `qualitative_observation`, `indirect_inference` | Never use `co_occurrence_only`. |
| `cited_prior_work` | `qualitative_observation`, `quantitative_comparison` (if explicitly quoted from cited study), `indirect_inference` | Avoid `direct_experimental` unless current paper directly replicated it. |
| `speculative_hypothesis` | `indirect_inference`, `qualitative_observation` | **FORBIDDEN**: `direct_experimental`, `quantitative_comparison`. |

## 3. Merge vs. Non-Merge Decision Protocol

Before merging candidate entity A (Paper 1) and entity B (Paper 2), run this 4-step decision test:

1. **Type Compatibility**: Are A and B the same `entity_type`? If not -> DO NOT MERGE.
2. **Finding_Claim Prohibition**: Is the type `Finding_Claim`? -> NEVER MERGE (connect with `supports`/`contradicts`/`compared_with`).
3. **Canonical Concept vs. Physical/Experimental Instance**:
   - If `Method` or `Metric` or `Task` refers to the identical standardized technique/definition (e.g., `Electrochemical Impedance Spectroscopy` and `EIS`, or `Faradaic efficiency` and `FE`) -> **MERGE** into one canonical node (`merge_decisions`), keeping all paper-specific numbers & conditions on separate paper-bound edges.
   - If `Material`, `Dataset_Cohort`, `Condition`, or parameterized `Method` refers to different physical batches, dopants, synthesis temperatures, patient cohorts, or datasets -> **DO NOT MERGE**! Keep distinct nodes (optionally linked via `derived_from` to a shared parent concept) and record an explicit entry in `non_merge_decisions`.
4. **Acronym Collision Guard**: If the same acronym expands differently across papers (e.g., `DFT` = Density Functional Theory vs Discrete Fourier Transform) -> **DO NOT MERGE**; record `reason_code: "homonym_or_acronym_collision"`.

## 4. Verbatim Provenance & JATS XML Verification

- Every `evidence_quote` MUST be copied verbatim from the exact `(source_id, paragraph_id)` text.
- Keep quotes concise (typically 8–45 words) yet semantically complete enough for an independent reviewer to verify the entity/relation without guesswork.
- When `secondary-publisher.xml` indicates subscript/superscript/formula linearization (e.g., JSON writes `TiO2` or `10-3 M` while XML encodes `TiO<sub>2</sub>` and `10<sup>-3</sup> M`), verify numeric exponents and chemical stoichiometry against `work/jats_xml_verification.json` before recording `quantitative_value` or `conditions`.

## 5. Executable Graph Queries (6-Query Default Suite; >= 3 Required)

The pure-Python `query_kg.py` engine runs deterministic traversal, epistemic stratification, and structural community queries directly on `knowledge_graph.json`:
1. **Cross-Paper Alignment & Non-Merge Audit (`cross_paper_compare`)**: Surfaces aligned canonical nodes alongside intentionally separated `non_merge_decisions` (LightRAG dual-level concept vs instance pattern).
2. **Multi-Hop Evidence Chain (`multi_hop_path`)**: Traverses 2–4 hop paths linking Materials/Methods/Datasets through Tasks/Conditions to Metrics/Findings, preserving per-hop paper provenance.
3. **Conflict & Condition Boundary Query (`conflict_and_condition_audit`)**: Surfaces `contradicts` edges and cross-paper shared-metric measurements WITHOUT collapsing differing conditions (KAG conflict-preserving claim pattern).
4. **Epistemic Attribution & Evidence-Strength Audit (`attribution_evidence_audit`)**: Stratifies `author_direct`, `cited_prior_work`, and `speculative_hypothesis` edges alongside Biolink-style edge qualifiers (`conditions`, `quantitative_value`, `sample_size`, `statistical_significance`, `direction_or_aspect`, `temporal_or_scope_qualifier`).
5. **High-Degree Hub & Cross-Paper Community Structure (`hub_community_analysis`)**: Identifies structural bridge hubs spanning `>= 2` independent papers versus paper-specific clusters with 1-hop grounded ego-subgraphs (GraphRAG community summary pattern).
6. **Unanswerable / Gap Honesty Query (`gap_honesty_check`)**: Explicitly documents missing head-to-head comparisons, speculative edges, and absent-modality boundaries (`answer_status: "undetermined_or_unreported"`).

## 6. Incremental Update Protocol (`incremental_update.py`)

When a new paper (Paper $N+1$) arrives:
1. All existing canonical `node_id`s and `edge_id`s in the base graph are frozen (0% ID churn).
2. Canonical concept matches merge new aliases and `evidence_refs` into the preserved `node_id` and mark `cross_paper: true`.
3. Overlapping instance-specific entities (`Material` samples, `Dataset_Cohort`, `Condition`, `Finding_Claim`) are automatically kept separate and logged into `non_merge_decisions` + `non_merge_guarded`.
4. Opposing relations (`supports` vs `contradicts`), reversed `outperforms`, or divergent quantitative values across papers are flagged in `conflicting_edges` while preserving BOTH edges with their respective conditions.
