# Methodology & Verification Architecture

## Core Design Principle: Deterministic Engine + Scholarly Reasoning Split

Base LLM agents frequently fail at reference management in predictable ways:
1. **Numbering drift & swap collisions** when inserting/deleting/reordering citations across multi-section manuscripts.
2. **Dangling in-text numbers or orphan bibliography items** because end-of-document lists are rewritten from memory rather than synchronized from parsed spans.
3. **Unexplained deduplication errors** — either failing to merge arXiv preprints with published versions / CNKI+RIS bilingual duplicates, or falsely merging distinct papers by homonymous authors (`Zhang, Wei`).
4. **Formatting drift** — mixing Chinese `等` and English `et al.`, dropping GB/T 7714 `[J]`/`[C]`/`[EB/OL]` type indicators, forgetting range compression (`[1, 2, 3]` -> `[1-3]`), or fabricating missing DOIs/pages.
5. **Paragraph-end citation dumping** — placing markers at paragraph ends or section headings without verifying whether each claim sentence actually matches the cited reference's content.

This skill eliminates those failure modes by splitting the workflow cleanly:
- **Deterministic Pure-Python Pipeline (`scripts/`)**: Handles 100% of multi-format parsing, explainable clustering & non-merge guards, two-phase atomic placeholder renumbering, range compression, spec-compliant formatting, structured exports (`.bib`, `.ris`, `.csl.json`), and independent 7-axis disk re-parse auditing.
- **Agent Scholarly Layer (`SKILL.md` Stage 2–3)**: Reviews actual input text, decides exact claim-clause anchor placements, verifies sentence-to-abstract semantic alignment, and resolves flagged ambiguities in `citation_plan.json`.

## 7-Axis Verification Contract (`scripts/audit_citations.py`)

Every final deliverable is verified directly by re-parsing the written manuscript file on disk against 7 orthogonal axes:
1. **Bi-Directional 1-to-1 Sync** — `cited_set == bibliography_set`, continuous `1..N`, strict first-appearance order (numeric) or 1-to-1 key/author-year resolution.
2. **Placement & Notation Quality** — zero leftover placeholders, zero uncompressed 3+ runs, zero unsorted/duplicate brackets, flags heading placements and mixed notation.
3. **Deduplication Integrity** — zero remaining duplicate DOIs/arXiv/titles in the final bibliography and zero illegal distinct-DOI merges in `dedup_decisions.json`.
4. **Style & Format Conformance** — enforces target specification markers (GB/T 7714—2015, APA 7th, IEEE, Nature, Vancouver).
5. **Metadata & Anti-Fabrication Provenance** — every cited entry traces back to `library_raw_snapshot.json`, suspected fabricated records block `--strict` pass, and incomplete metadata is disclosed honestly.
6. **Claim-to-Reference Alignment Coverage** — every cited reference has an explicit sentence-level alignment verdict backed by input library evidence.
7. **Manuscript Body Prose Integrity** — verifies non-citation prose preservation (>= 85% token multiset retention) so section reordering or citation edits never silently truncate body text.

## Traceability Chain

Every number and claim in `/app/output/` is backward-traceable through immutable JSON artifacts:
`input files (sha256)` -> `library_raw_snapshot.json (raw_id)` -> `dedup_decisions.json (field_provenance, rejected_near_duplicates)` -> `library_canonical.json (canonical_id)` -> `citation_plan.json (operations, claim_alignments)` -> `renumbering_map.json (old_keys -> new_number)` -> `citation_audit_report.json` -> `result.json`.
