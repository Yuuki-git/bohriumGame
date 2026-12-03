---
name: reference-citation-management
description: Deterministic academic reference and citation management workflow for scientific manuscripts and multi-format libraries (BibTeX, RIS, EndNote ENW, PubMed NBIB/MEDLINE, CNKI Refworks/E-Study/XML, CSL-JSON, CSV/TSV, raw unstructured reference lists, and inline case.json/material.json payloads). Handles claim-level citation insertion, atomic renumbering and bi-directional body-bibliography sync across Markdown/TXT/LaTeX/DOCX/PDF, explainable multi-signal deduplication (DOI/arXiv/PMID/preprint-to-published/bilingual CN-EN with homonymous-author protection), exact GB/T 7714-2015, APA 7th, IEEE, Nature, and Vancouver formatting, metadata anomaly & anti-fabrication verification, claim-to-reference alignment ledgers, real DOCX/LaTeX PDF+PNG previews, and contract-first result.json population.
---

# Reference and Citation Management (`reference-citation-management`)

Deterministic, evidence-grounded workflow solving all four pillars of academic citation management in **6–10 turns**:
1. **挂得对 (Claim-Level Placement)** — Anchor citations at the exact claim clause requiring source support (never blindly at paragraph ends, headings, or author-own results), handling multi-citations, shared sources, and numeric / superscript / author-year / LaTeX `\cite{}` / footnote styles.
2. **编得顺 (Atomic Renumbering & Bi-Directional Sync)** — Collision-free two-phase canonical placeholders (`<<CITE:...>>`) guarantee continuous `1..N` reading order (body + captions -> appendices), range compression (`[1-3]`, `[1]–[3]`, `<sup>1–3</sup>`), zero dangling citations, and zero uncited bibliography entries across `.md`, `.txt`, `.tex`, `.docx`, and `.pdf` (-> editable `.md`).
3. **收得净 (Explainable Multi-Format Deduplication)** — Pure-Python parsers for `.bib`, `.ris`, `.enw`, **PubMed `.nbib`**, CNKI (`.txt`/`.net`), CSL-JSON, CSV/TSV, **raw unstructured Chinese/English reference lists**, and **inline `case.json`/`material.json`/`task.md` inputs** (including manuscripts with NO external `.bib`). Consolidates DOI, arXiv/PMID, preprint-to-published, and bilingual CN/EN pairs while protecting homonymous authors and logging cross-source conflicts.
4. **对得上 (Spec Formatting, Anomaly Verification & Claim Alignment)** — Exact **GB/T 7714—2015** (`SMITH J A`, `等` vs `et al.`, `[J]`/`[J/OL]`/`[C]//`/`[M]`/`[M]//`/`[D]`/`[R]`/`[S]`/`[P]`/`[EB/OL]`), APA 7th, IEEE, Nature, Vancouver, plus lossless `.bib`/`.ris`/`.csl.json`. Detects invalid DOIs, inverted page ranges (`120-105`), DOI-year / arXiv-year mismatches, cross-source & manuscript-vs-library conflicts, duplicate authors, and fabricated placeholders **honestly offline** (never inventing online lookups).

## Runtime Contract & Budget Discipline

- **Skill root**: `/skills/weekly-skill` (resolve relative to script if run locally).
- **Inputs**: `/input/case.json`, `/input/task.md`, and all manuscript, bibliography, JSON material, or source PDF files in `/input/`. Always read actual inputs; never guess from labels.
- **Workspace & Outputs**: Work in `/app/work`; deliver editable final outputs + contract-compliant `/app/output/result.json` under `/app/output/`.
- **Always invoke Python with `python -B`** (`PYTHONDONTWRITEBYTECODE=1`) so zero `__pycache__` artifacts are created.
- **Budget target**: Run Turn-1 `prepare` immediately (writes an honest early `status: "partial"` checkpoint at `/app/output/result.json`). Spend model tokens only on scholarly judgment (exact insertion clause, claim-to-reference verification, ambiguous conflict review, custom contract notes).

## Fast Playbook (6–10 Turns)

### Turn 1: Universal Bootstrap, Deduplication, Anomaly Audit & Analysis

```bash
python -B /skills/weekly-skill/scripts/citation_workflow.py prepare \
  --input-dir /input \
  --work-dir /app/work \
  --output-dir /app/output
```

*(Pass `--style gbt7714_numeric|gbt7714_author_year|apa7|ieee|nature|vancouver` and/or `--notation bracket_numeric|superscript_numeric|author_year|latex_cite|footnote` if the task specifies one not auto-detected.)*

`prepare` automatically handles ALL input layouts:
- Standalone manuscript + `.bib`/`.ris`/`.enw`/`.nbib`/CNKI/CSL-JSON/CSV files.
- Manuscript with **NO external `.bib`** (extracts and deduplicates the manuscript's own embedded `## References` / `参考文献` section!).
- **Inline manuscripts or reference lists** embedded inside `/input/case.json`, `material*.json`, or `task.md`.
- **Bibliography-only / verification-only cases** (no manuscript file — initializes `bibliography_only` mode cleanly).

Inspect `/input/task.md`, `/input/case.json` (especially `output_contract` and any requested filenames), and the generated summaries in `/app/work/`:
- `manifest.json` (`workflow_mode`, `requested_output_files`, `target_style`)
- `dedup_decisions.json` (merged clusters, preprint upgrades, bilingual merges, `rejected_near_duplicates`, `field_conflicts`)
- `metadata_audit.json` (DOI syntax, DOI-year / arXiv-year mismatches, inverted pages, duplicate authors, `suspected_fabricated`, `incomplete_metadata`)
- `manuscript_analysis.json` (dangling markers, out-of-order refs, duplicate-pointing refs, `manuscript_ref_metadata_conflicts`, uncited `claim_candidates`)
- `citation_plan.json` (pre-scaffolded operations & `claim_alignments`)

*(Quick shortcut: for straightforward deduplication, reformatting, or clean sync tasks requiring no manual clause tweaks, you can run `auto-sync` directly: `citation_workflow.py auto-sync --input-dir /input --work-dir /app/work --output-dir /app/output [--auto-clean-dangling] [--remove-fabricated] [--auto-insert-claims]` — then inspect outputs and refine if needed!)*

### Turns 2–4: Apply Scholarly Edits Safely via `plan-edit` (Zero JSON-Typo Risk)

Use `plan-edit` instead of hand-editing nested JSON whenever applying edits to `/app/work/citation_plan.json`:

```bash
# Insert claim-level citation at exact clause (挂得对)
python -B /skills/weekly-skill/scripts/citation_workflow.py plan-edit \
  --work-dir /app/work \
  --insert-block B005 --after "reaches 94.2% accuracy" --refs ref_004 \
  --reason "Anchor benchmark metric to verified library record"

# Remove dangling/fabricated marker OR replace wrong marker with real library record
python -B /skills/weekly-skill/scripts/citation_workflow.py plan-edit \
  --work-dir /app/work --delete-block B004 --target "[99]" --reason "Remove dangling ungrounded citation"
python -B /skills/weekly-skill/scripts/citation_workflow.py plan-edit \
  --work-dir /app/work --replace-block B003 --target "[99]" --refs ref_002 --reason "Bind to verified record"

# Global exclusion / section reordering / claim-alignment judgment (对得上)
python -B /skills/weekly-skill/scripts/citation_workflow.py plan-edit \
  --work-dir /app/work --delete-ref ref_007 --remove-fabricated
python -B /skills/weekly-skill/scripts/citation_workflow.py plan-edit \
  --work-dir /app/work --section-order "## Introduction" "## Methods" "## Results" "## Discussion"
python -B /skills/weekly-skill/scripts/citation_workflow.py plan-edit \
  --work-dir /app/work --set-alignment CP001 --alignment-status supported \
  --evidence "Confirmed directly against library abstract reporting 94.6% selectivity."
```

**Scholarly rules**:
- Never place citations on headings or on sentences stating the author's own new results (`本研究`/`We propose`/`Our results`) unless explicitly comparing with prior work.
- Never fabricate missing DOIs, page numbers, or online verification statuses. If a cited reference contradicts the claim (`mismatch`) and the task asks to fix, replace it with a real supporting record; if the task is an audit-only review, keep it explicitly marked `mismatch` with clear `evidence_basis`.
- For pure verification/anomaly tasks, also run:
  `python -B /skills/weekly-skill/scripts/citation_workflow.py verify-library --work-dir /app/work --output-dir /app/output`

### Turns 5–7: Atomic Sync -> 7-Axis Audit -> Contract-First Export

```bash
# 1. Atomic renumbering, range compression, and publication-grade formatting
python -B /skills/weekly-skill/scripts/citation_workflow.py sync --work-dir /app/work

# 2. Independent 7-axis audit (re-parses written manuscript/bibliography from disk)
python -B /skills/weekly-skill/scripts/citation_workflow.py audit --work-dir /app/work
```

If `audit` reports `overall_status: "FAIL"`, inspect `errors` in `/app/work/citation_audit_report.json`, resolve fixable issues via `plan-edit`, and re-run `sync` -> `audit` (never repeat the exact same failed edit twice in a row; if an issue is unfixable under task constraints—such as a broken or mismatched citation that must remain reported rather than deleted—proceed directly to `export` so `result.json` records honest `status: "partial"` or `PASS_WITH_WARNINGS` with full error transparency; pass `--strict` only when a non-zero exit code on `FAIL` is explicitly desired).

```bash
# 3. Package editable manuscript, DOCX/LaTeX PDF+PNG previews, structured bibs, ledgers & result.json
python -B /skills/weekly-skill/scripts/citation_workflow.py export \
  --work-dir /app/work \
  --output-dir /app/output
```

*(If `/input/case.json` defines bespoke `output_contract` keys beyond auto-mapped citation/dedup/audit/alignment fields, write them to `/app/work/contract_values.json` and pass `--contract-values /app/work/contract_values.json` to `export`!)*

### Final Verification Checklist Before Finishing
Confirm `/app/output/` contains:
- Editable synced manuscript (`manuscript_synced.<ext>`) + real rendered `previews/*.pdf` and `previews/*.png` whenever `.docx` or `.tex` is delivered.
- `references_formatted.md`, `references_canonical.bib`, `references_canonical.ris`, `references_canonical.csl.json`.
- `dedup_and_sync_report.md`, `claim_alignment_ledger.md`, `metadata_audit.json`, `citation_audit_report.json`, `dedup_decisions.json`, `renumbering_map.json`, plus any explicit filenames requested in `case.json`/`task.md`.
- `result.json` preserving `case_id` and ALL `output_contract` fields populated with non-null structured data, honest `status`, `sources`, `uncertainty`, and `change_records`.

## On-Demand Reference Guides (`references/`)
- `references/citation_styles.md` — GB/T 7714—2015, APA 7th, IEEE, Nature, Vancouver formatting details.
- `references/dedup_rules.md` — multi-signal deduplication thresholds, preprint linking, homonymous-author guards.
- `references/format_mappings.md` — BibTeX, RIS, ENW, PubMed NBIB, CNKI, CSL-JSON crosswalk.
- `references/edge_cases.md` — offline verification boundaries, inline inputs, anomaly detection, DOCX/LaTeX previews.
- `references/methodology.md` — architectural rationale and verification contract.
