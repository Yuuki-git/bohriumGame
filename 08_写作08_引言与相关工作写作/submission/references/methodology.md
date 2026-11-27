# Methodology: Decoupled Argument Blueprinting & 8-Axis Deterministic Verification

## 1. Why Baseline Agents Fail on Introduction & Related Work

Standard single-pass LLM prompting conflates **fact extraction**, **taxonomic reasoning**, **prose generation**, and **citation formatting** in one unconstrained text stream. This causes four recurring defects:
1. Generic throat-clearing openings (*"In recent years, X has attracted widespread attention"*).
2. Chronological single-paper abstract concatenation (*"Author A did X. Author B did Y."*).
3. Post-hoc or hallucinated research gaps disconnected from the cited literature's actual limitations.
4. Inflated contribution claims citing nonexistent figures/tables or rounded-up experimental metrics.

## 2. Core Architectural Innovation: Write-Verify Separation (`写作与核对分离`)

This skill separates **evidence-bound argument structuring** from **surface citation compilation and verification**:

```
[Raw Inputs: case.json, task.md, own methods/tables/PDFs, .bib/.ris/.enw/CNKI/notes]
        │
        ▼  Stage 1-2: case_bootstrap.py + ingest_materials.py (Deterministic)
[own_work_facts.json]  +  [literature_catalog.json]  +  [Early partial result.json]
  (Exact metrics, table      (Deduplicated works,
   deltas, Fig/Tab/Eq IDs)    abstracts, evidence_level)
        │
        ▼  Stage 3: init_argument_blueprint.py -> Agent Synthesis
[argument_blueprint.json]
  - Grounded background_framing (domain + concrete bottleneck + why-now)
  - Multi-route related_work_groups (>= 3 comparison dimensions + cross_work_synthesis)
  - Traced research_gaps (literature_limitation | inter_study_conflict | uncovered_regime | author_judgment)
  - 1-to-1 anchored contributions (internal_artifact_anchors + exact verified_numbers + scope_and_boundary)
  - Symbolic inline citations [cite:work_id]
        │
        ▼  Stage 4: audit_intro_related.py --strict (8-Axis Deterministic Gate)
  [1] Structural Completeness       [5] Gap Derivation Validity
  [2] Anti-Cliché Background        [6] Contribution-Evidence Alignment
  [3] Taxonomy vs. Laundry List     [7] Citation Coverage & Sync
  [4] Citation Grounding & Fidelity [8] Sparse-Material Honesty
        │
        ▼  Stage 5: export_manuscript.py (Deterministic Compiler & Renderer)
[/app/output/]
  - introduction_and_related_work.{md,tex,docx,txt} + real PDF/PNG previews
  - related_work_comparison_matrix.{md,csv}
  - gap_and_contribution_traceability.md + citation_mapping_ledger.json
  - author_confirmation_checklist.md + contract-preserving result.json
```

## 3. Efficiency & Reliability Gains Under DeepSeek Harness (64 Requests / 900s)

- **1-Command Preparation (`intro_workflow.py prepare`)**: Runs file classification, multi-format parsing, table delta calculation, bibliography deduplication, route pre-clustering, and partial `result.json` checkpointing in `< 2 seconds` and `1` tool call.
- **Symbolic `[cite:work_id]` Authoring**: Eliminates manual renumbering errors (`[1]..[N]`) and author-year formatting typos during drafting; `export_manuscript.py` compiles `[cite:work_id]` deterministically into `ieee`, `gbt7714_numeric`, `gbt7714_author_year`, `apa7`, `nature`, or `latex_cite`.
- **Zero-Guesswork Repair Loop**: If `audit --strict` flags an issue, it outputs exact JSON field paths, offending numbers/IDs, and `fix_hint` instructions so repairs take 1 targeted edit.
