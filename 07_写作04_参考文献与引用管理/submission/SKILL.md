---
name: reference-citation-management
description: Deterministic academic reference and citation management workflow for scientific manuscripts and multi-format reference libraries (BibTeX, RIS, EndNote ENW, CNKI Refworks/E-Study/NoteFirst XML, CSL-JSON, CSV, and formatted lists). Handles claim-level citation placement, atomic renumbering and bi-directional body-bibliography synchronization across Markdown/LaTeX/DOCX, explainable multi-signal deduplication (DOI/arXiv/PMID/bilingual CN-EN/preprint-to-published with homonymous-author false-merge protection), publication-grade formatting (GB/T 7714-2015 numeric and author-year, APA 7th, IEEE, Nature, Vancouver), metadata & anti-fabrication auditing, and sentence-level claim-to-reference alignment ledgers.
---

# Reference and Citation Management (`reference-citation-management`)

Deterministic, evidence-grounded skill for solving the four core pain points of academic citation management:
1. **挂得对 (Claim-Level Citation Placement)** — Bind citations to the exact claim clause requiring source support (never blindly dumping markers at paragraph ends or headings), supporting multi-citation compression, shared citations across sentences, and numeric / superscript / author-year / LaTeX `\cite{}` / footnote notations.
2. **编得顺 (Atomic Renumbering & Bi-Directional Sync)** — Perform collision-free renumbering (`1..N` in order of first appearance across body, captions, and appendices) after insertions, deletions, duplicate collapses, and section reorderings, guaranteeing zero dangling in-text citations and zero uncited bibliography entries.
3. **收得净 (Explainable Multi-Format Deduplication)** — Parse BibTeX (`.bib`), RIS (`.ris`), EndNote (`.enw`), CNKI (`.txt`/`.net`), CSL-JSON (`.json`), CSV/TSV, and formatted lists natively; consolidate duplicates across exact DOI, arXiv/PMID, preprint-vs-published upgrades, and bilingual CN/EN pairs while strictly protecting homonymous authors' distinct papers from false merges.
4. **对得上 (Spec-Compliant Formatting, Metadata Verification & Claim Alignment)** — Format references cleanly in GB/T 7714—2015, APA 7th, IEEE, Nature, or Vancouver plus lossless `.bib`/`.ris`/`.csl.json` exports; catch placeholder/fabricated entries, invalid DOIs, and missing fields offline without faking online lookups; verify every cited claim sentence against actual library titles/abstracts/excerpts.

## Runtime Paths & Budget Discipline

- **Installed skill root**: `/skills/weekly-skill` (resolve dynamically from the script directory if invoked elsewhere).
- **Inputs**: `/input/case.json`, `/input/task.md`, and all manuscript, bibliography, or source PDF files inside `/input/`. Always read actual input files; never assume content from filenames or labels.
- **Working directory**: `/app/work`
- **Final outputs**: `/app/output` (including contract-compliant `/app/output/result.json` preserving ALL original `output_contract` fields and `case_id`).
- **Budget guardrails**: 64 model requests, 900 seconds, 16,384 tokens per response.
  - Execute Turn-1 `prepare` immediately so an honest `status: "partial"` checkpoint is persisted in `/app/output/result.json` within seconds.
  - Let deterministic Python scripts perform all parsing, deduplication, renumbering, range compression, formatting, and 7-axis verification — spend model reasoning only on scholarly judgment (claim-to-reference alignment, exact insertion anchor choice, ambiguous duplicate review, and edge-case resolution).
  - Always invoke Python with `python -B` (or `PYTHONDONTWRITEBYTECODE=1`) so no bytecode artifacts pollute the workspace.

## 6-Stage Execution Playbook

### Stage 1 (Turn 1): Bootstrap, Parse, Deduplicate & Analyze in One Command

Run the unified `prepare` stage immediately:

```bash
python -B /skills/weekly-skill/scripts/citation_workflow.py prepare \
  --input-dir /input \
  --work-dir /app/work \
  --output-dir /app/output
```

*(If the task specifies a style not auto-detected, pass `--style gbt7714_numeric|gbt7714_author_year|apa7|ieee|nature|vancouver` and optional `--notation bracket_numeric|superscript_numeric|author_year|latex_cite|footnote`.)*

What this produces deterministically in `/app/work/`:
- `manifest.json` — discovered manuscripts, libraries, source PDFs, detected style & actions.
- `library_raw_snapshot.json` — immutable snapshot of every raw record before merging (plus extracted excerpts from any source PDFs).
- `library_canonical.json` — deduplicated canonical records with `canonical_id`, `citekey`, `alias_keys`, `merged_raw_ids`, `field_provenance`, `preprint_provenance`, and `verification_status`.
- `dedup_decisions.json` — every merge rule/confidence AND `rejected_near_duplicates` proving homonymous-author protection.
- `metadata_audit.json` — per-record DOI syntax check, missing required/recommended fields, and suspected placeholder/fabricated flags.
- `manuscript_analysis.json` — indexed blocks/sentences, all existing citations, dangling/uncited/out-of-order diagnostics, duplicate-pointing old numbers, and `claim_candidates` lacking citations.
- `citation_plan.json` — editable execution scaffold ready for Stage 3 refinement.
- Early honest `status: "partial"` checkpoint at `/app/output/result.json`.

*(Special case: if the task is pure bibliography deduplication/conversion with no manuscript file, run `citation_workflow.py convert-bib --inputs ... --output-dir /app/output --style <target_style>` directly, inspect `dedup_decisions.json` and `metadata_audit.json`, and verify `result.json`.)*

### Stage 2: Read Actual Task Requirements & Inspect Deduplication / Metadata Diagnostics

Read `/input/task.md`, `/input/case.json`, and the compact summaries in `/app/work/dedup_decisions.json`, `/app/work/metadata_audit.json`, and `/app/work/manuscript_analysis.json`.

Verify:
1. Every merge in `dedup_decisions.json` is scientifically sound (especially preprint-to-published upgrades and bilingual CN/EN pairs).
2. No distinct papers by homonymous authors (e.g., `Zhang, Wei` 2022 vs 2023) were falsely merged — consult `references/dedup_rules.md` if an ambiguous case requires manual review.
3. Inspect any `suspected_fabricated`, `invalid_doi_syntax`, `incomplete_metadata`, `dangling_citations`, or `unmatched_existing_refs`. **Never fabricate missing DOIs, page numbers, or online verification results.** If a field is missing from all input sources, keep it empty and flag it for manual confirmation in `uncertainty`.

### Stage 3: Refine `citation_plan.json` (Claim Placement, Edits & Sentence-Level Alignment)

Edit `/app/work/citation_plan.json` to specify every required scholarly edit before running the deterministic sync engine:

1. **Resolve dangling, fabricated, or unwanted citations** via `operations`:
   - Delete a broken/fabricated marker:
     `{"op": "delete", "block_id": "B004", "target_raw": "[99]", "reason": "Remove dangling/fabricated citation"}`
   - Delete all mentions of a withdrawn/excluded canonical record:
     `{"op": "delete", "canonical_id": "ref_007", "reason": "Excluded per task instruction"}`
   - Replace a wrong or unmatched citation:
     `{"op": "replace", "block_id": "B003", "target_raw": "[99]", "canonical_ids": ["ref_002"], "reason": "Map to verified library record"}`
2. **Insert claim-level citations (`挂得对`)** at the exact claim clause (NOT blindly at paragraph end or on headings):
   - Use `after_substring` / `before_substring` / `sentence_substring`:
     `{"op": "insert", "block_id": "B005", "after_substring": "reaches 94.2% accuracy", "canonical_ids": ["ref_004"], "reason": "Anchor benchmark figure to supporting study"}`
   - Do NOT insert citations on sentences describing the author's own newly proposed method or experimental findings (`本研究` / `We propose` / `Our results`) unless comparing against prior work.
3. **Reorder sections if requested**:
   - Set `"section_order": ["## Introduction", "## Methods", "## Results", "## Discussion"]` in `citation_plan.json`.
4. **Verify & refine `claim_alignments` (`对得上`)**:
   - Review every cited sentence paired with its canonical record's actual title/abstract/keywords (and any source PDF excerpts in `library_raw_snapshot.json`).
   - Assign an honest `alignment_status` (`supported` | `partial_support` | `mismatch` | `insufficient_library_evidence`) and concise `evidence_basis`.
   - If a cited reference truly contradicts or does not support the claim (`mismatch`), either replace it with a supporting record from the input library (if task asks to fix) or keep it explicitly marked `mismatch` with clear explanation in `uncertainty`.

### Stage 4: Execute Atomic Synchronization & Formatting

Run the deterministic citation engine:

```bash
python -B /skills/weekly-skill/scripts/citation_workflow.py sync \
  --work-dir /app/work
```

This atomically:
- Rewrites all citations through collision-free canonical placeholder tokens (`<<CITE:...>>`).
- Deduplicates merged duplicate keys inside multi-citations (e.g., `[2, 5]` -> single canonical reference).
- Renumbers `1..N` strictly in reading order (body + inline captions -> appendices) for numeric styles, or sorts alphabetically/pinyin with automatic `2023a`/`2023b` disambiguation for author-year styles.
- Compresses contiguous runs of 3+ numbers (`[1, 2, 3]` -> `[1-3]` for GB/T 7714 / Vancouver, `[1]–[3]` for IEEE, `<sup>1–3</sup>` for Nature).
- Produces editable `manuscript_synced.<ext>` (`.md`/`.txt`/`.tex`/`.docx`), `references_formatted.md`, `references_canonical.bib`, `references_canonical.ris`, `references_canonical.csl.json`, and `renumbering_map.json`.

### Stage 5: Run Strict 7-Axis Bidirectional Audit

```bash
python -B /skills/weekly-skill/scripts/citation_workflow.py audit \
  --work-dir /app/work \
  --strict
```

The auditor re-parses the actual synced manuscript from disk and checks all 7 axes:
1. `bidirectional_sync` (zero dangling in-text citations, zero uncited bibliography entries, continuous `1..N`, strict first-appearance order).
2. `placement_and_notation` (zero unresolved placeholders, zero uncompressed `[1, 2, 3]` runs, zero unsorted/duplicate brackets, flags heading citations).
3. `deduplication_integrity` (zero remaining duplicate DOIs/arXiv/titles in final bibliography; zero illegal distinct-DOI merges).
4. `style_conformance` (GB/T 7714 type indicators `[J]`/`[C]`/`[M]`/`[D]`/`[EB/OL]`, CN `等` vs EN `et al`, half-width punctuation; APA 7th `(YYYY)` & `https://doi.org/`; IEEE `[n]`; Nature `n.` & `(YYYY)`; Vancouver `n.`).
5. `metadata_and_anti_fabrication` (100% traceability to `library_raw_snapshot.json`, flags suspected fabricated entries as errors, surfaces incomplete metadata honestly as warnings).
6. `claim_alignment_ledger` (100% cited-reference coverage, valid statuses, flags unresolved mismatches).
7. `manuscript_body_integrity` (non-citation prose preservation >= 85% preventing accidental truncation).

If exit code is `1` (`FAIL`), inspect `errors` in `/app/work/citation_audit_report.json`, fix the root cause in `citation_plan.json`, and re-run `sync` -> `audit --strict` until `PASS` or `PASS_WITH_WARNINGS`.

### Stage 6: Package Final Deliverables & Verify Contract Compliance

```bash
python -B /skills/weekly-skill/scripts/citation_workflow.py export \
  --work-dir /app/work \
  --output-dir /app/output
```

Verify that `/app/output/` contains:
- Editable synced manuscript (`manuscript_synced.<ext>`) + real rendered PDF/PNG previews under `previews/` if `.docx`.
- `references_formatted.md`, `references_canonical.bib`, `references_canonical.ris`, `references_canonical.csl.json`.
- `dedup_and_sync_report.md` and `claim_alignment_ledger.md` (complete human-verifiable traceability).
- `citation_audit_report.json`, `dedup_decisions.json`, `renumbering_map.json`.
- `result.json` preserving ALL original `output_contract` fields + `case_id`, honest `status` (`completed` or `partial`), `sources`, `uncertainty`, and `change_records`.

## Edge-Case & Reference Library

Consult these focused reference files inside `/skills/weekly-skill/references/` only when needed:
- `references/citation_styles.md` — exact formatting rules for GB/T 7714—2015, APA 7th, IEEE, Nature, Vancouver.
- `references/dedup_rules.md` — multi-signal thresholds, preprint-vs-published upgrade rules, bilingual CN/EN matching, homonymous-author guards.
- `references/format_mappings.md` — BibTeX, RIS, ENW, CNKI, and CSL-JSON tag crosswalk.
- `references/edge_cases.md` — handling corrupted bib files, offline DOI boundaries, embedded-only reference lists, PDF manuscripts, LaTeX `\cite{}` vs DOCX superscripts, and homonymous authors.
- `references/methodology.md` — design rationale and verification contract.
