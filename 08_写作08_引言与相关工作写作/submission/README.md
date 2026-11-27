# `intro-related-work-writer` — Writing the Introduction and Related Work

A source-grounded, deterministically audited Harbor Skill for drafting, restructuring, and verifying academic **Introduction** and **Related Work** sections (`写作08｜引言与相关工作写作`).

## Key Capabilities & Innovations

1. **Decoupled Blueprinting & Verification (`写作与核对分离`)**: Separates evidence extraction (`own_work_facts.json` + `literature_catalog.json`) and structured argument synthesis (`argument_blueprint.json`) from surface citation compilation (`export_manuscript.py`).
2. **8-Axis Deterministic Strict Gate (`audit_intro_related.py --strict`)**:
   - **Axis 1 (`STRUCTURAL_COMPLETENESS`)**: Enforces complete section arcs, transitions, and task-mode fidelity (`draft_both`, `intro_only`, `related_work_only`, `revise_and_verify`).
   - **Axis 2 (`ANTI_CLICHE_BACKGROUND` — 立得住)**: Blocks empty EN/ZH throat-clearing openers (*"In recent years... widespread attention"* / *"近年来随着…受到广泛关注"*) and ungrounded background statistics.
   - **Axis 3 (`TAXONOMY_VS_LAUNDRY_LIST` — 分得清)**: Enforces `>= 2` methodological routes across `>= 3` analytical dimensions and detects sequential single-paper abstract dumps or chronological listings.
   - **Axis 4 (`CITATION_GROUNDING_AND_FIDELITY`)**: Guarantees 100% of cited keys exist in `literature_catalog.json` and cross-checks narrative author surnames, publication years, and prior-work numbers.
   - **Axis 5 (`GAP_DERIVATION_VALIDITY` — 说得实)**: Verifies every research gap derives from documented limitations/conflicts in cited works or carries an explicit `author_judgment` epistemic disclosure + prose qualifier.
   - **Axis 6 (`CONTRIBUTION_EVIDENCE_ALIGNMENT` — 对得上)**: Verifies 1-to-1 alignment between contributions and real internal sections/tables/figures/equations plus exact own experimental metrics (including derived table deltas), while blocking absolutist hype.
   - **Axis 7 (`CITATION_COVERAGE_AND_SYNC`)**: Checks catalog and recent-literature coverage ratios and bidirectional sync between blueprint tables and manuscript prose.
   - **Axis 8 (`EMPTY_OR_SPARSE_MATERIAL_HONESTY`)**: Enforces honest `[CITATION_NEEDED]` and `[AUTHOR_CONFIRM]` handling when bibliography or experimental results are absent.
3. **Multi-Format Input & Output**:
   - **Inputs**: `.md`, `.txt`, `.tex`, `.docx`, `.pdf`, `.csv`/`.tsv`, `.json`, `.bib`, `.ris`, `.enw`, and CNKI exports (`E-Study` & `Refworks`).
   - **Outputs**: Ready-to-merge `.md`, `.tex` (+ `references.bib`), `.docx`, `.txt`, real rendered PDF/PNG previews (`introduction_and_related_work_preview.pdf`, `preview_page_1.png`), `related_work_comparison_matrix.{md,csv}`, `gap_and_contribution_traceability.md`, `citation_mapping_ledger.json`, `author_confirmation_checklist.md`, and Harbor `result.json`.
   - **Supported Citation Styles**: `ieee`, `gbt7714_numeric`, `gbt7714_author_year`, `apa7`, `nature`, `latex_cite`.

## Quick CLI Usage

```bash
# 1. Bootstrap, ingest own facts + bibliography, checkpoint partial result.json, and create scaffold blueprint
python3 scripts/intro_workflow.py prepare --input-dir /input --work-dir /app/work --output-dir /app/output

# 2. Validate authored argument_blueprint.json across all 8 axes
python3 scripts/intro_workflow.py audit --work-dir /app/work --strict

# 3. Compile citations, render previews (for .docx/.tex), and export deliverables + result.json
python3 scripts/intro_workflow.py export --work-dir /app/work --output-dir /app/output
```

## Directory Structure

- `SKILL.md`: Agent execution playbook for DeepSeek Harness.
- `scripts/`: Pure-Python (`sys.dont_write_bytecode = True`) cross-platform workflow scripts (`common.py`, `case_bootstrap.py`, `ingest_materials.py`, `init_argument_blueprint.py`, `audit_intro_related.py`, `export_manuscript.py`, `intro_workflow.py`).
- `references/`: Grouping guide, gap/contribution rules, anti-cliché regex lexicon, edge-case protocols, and methodology overview.
- `schemas/`: JSON Schemas for blueprint, audit report, and Harbor `result.json`.
- `examples/`: Self-contained illustrative input/output bundle (explicitly stamped as illustrative examples, never formal case answers).

## Dependencies & Runtime Compatibility

- Python >= 3.10 standard library core; automatically leverages optional `pymupdf` (`fitz`), `pypdf`, `python-docx`, `pyyaml`, `xelatex`/`pdflatex`, and `libreoffice` (`soffice`) when available in the runtime container, with pure-stdlib fallbacks for XML `.docx` parsing and multi-tier PDF/PNG preview generation.
