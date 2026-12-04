# Explainable Deduplication & Non-Merge Guard Rules

Implemented in `scripts/parse_and_dedup_library.py` and audited in `scripts/audit_citations.py`. Every merge decision and rejected near-duplicate is recorded transparently in `dedup_decisions.json`.

## 1. Hard Protection Guards (Never Violated)

1. **Distinct DOI Guard**:
   - Each merged cluster can contain at most one valid DOI. A DOI-less version can join a cluster, but cannot bridge two clusters with different valid DOIs. The rule also applies when a preprint and a published record each carry a different valid DOI.
   - If they share authors (overlap ≥ 0.5) or have moderate title similarity (≥ 0.45), the pair is logged explicitly in `rejected_near_duplicates` with reason `homonymous_author_distinct_work` or `distinct_published_dois`.
   - A merge rejected at the cluster boundary is logged as `distinct_dois_in_clusters` with both DOI values.
2. **Homonymous-Author False-Merge Guard**:
   - Common author names (e.g., `Zhang, Wei` / `张伟`, `Li, Ming` / `李明`, `Wang, Fang`) frequently appear on unrelated papers across different years or venues.
   - Shared first author or high author overlap NEVER triggers a merge by itself. Without matching DOI/arXiv/PMID, bilingual title/coordinate equivalence, or near-exact title similarity (≥ 0.90), pairs sharing authors are **kept strictly separate** and documented in `rejected_near_duplicates` (`homonymous_author_distinct_work`).
3. **Corrupted DOI Collision Guard**:
   - Even when two records carry the exact same normalized DOI, at least one corroborating signal (`title_sim >= 0.35`, `alt_title_sim >= 0.65`, `author_overlap >= 0.34`, first-author surname match, or compatible bilingual year) is required. Totally contradictory records sharing an obviously copy-pasted DOI are logged as `corrupted_doi_collision_suspected` instead of blindly merged.

## 2. Ordered Merge Rules

| Priority | Rule ID | Trigger Criteria | Confidence |
| --- | --- | --- | ---: |
| 1 | `doi_exact` / `doi_exact_bilingual` | Identical valid normalized DOI + corroborating title/author/bilingual signal | `1.00` |
| 2 | `arxiv_id_exact` / `pmid_exact` | Identical normalized base arXiv ID (`YYMM.NNNNN`) or PMID | `0.98` |
| 3 | `preprint_vs_published_consolidation` | Exactly one record is a preprint (`arXiv`, `bioRxiv`, `medRxiv`, `ChemRxiv`, `SSRN`, `ChinaXiv`, `10.48550/arXiv.*`, `10.1101/*`), title similarity ≥ 0.84, author overlap ≥ 0.50 (or first-author match), `|year_a - year_b| <= 3` | `0.80–0.97` |
| 4a | `bilingual_cn_en_alt_title` | One Chinese record + one English record, cross-title similarity (`title <-> alt_title`) ≥ 0.82, compatible authors/year | `0.82–0.96` |
| 4b | `bilingual_cn_en_biblio_coordinates` | One Chinese + one English record, identical `year + volume + pages` (non-empty) + pinyin-mapped author surname overlap ≥ 0.50 | `0.93` |
| 5 | `title_author_near_exact` | Same language, normalized title similarity ≥ 0.90 (min length ≥ 8), author overlap ≥ 0.50 (or first-author match / missing authors), `|year_a - year_b| <= 1` | `0.84–0.96` |

## 3. Canonical Winner Selection & Field Provenance

When a cluster of 2+ raw records merges into a single canonical record:
1. **Canonical Priority Tuple**: `(publication_type_rank, valid_doi_flag, metadata_completeness_score)`:
   - Formal peer-reviewed records (`journal_article` > `conference_paper` > `book`/`thesis`/`standard`/`patent` > `report`) **always outrank** `preprint` / `webpage`.
2. **Preprint-to-Published Provenance**:
   - When a preprint merges with its formally published version, the published version becomes canonical, while `preprint_provenance` preserves `preprint_raw_id`, `preprint_source_file`, `preprint_venue`, `preprint_year`, `preprint_arxiv_id`, and `preprint_doi`.
3. **Bilingual Preservation**:
   - When CN and EN records of the same paper merge, both `title_zh`/`title_en`, `authors_zh`/`authors_en`, and `venue_zh`/`venue_en` are preserved so target styles render the appropriate language form without losing metadata.
4. **Lossless Field Backfill & Provenance**:
   - Missing fields in the winning record (e.g., `abstract`, `volume`, `issue`, `pages`, `doi`, `keywords`) are backfilled from secondary records in the cluster, and `field_provenance[field] = raw_id` logs exactly which source supplied each field.
   - All original citation keys across all merged raw records are retained in `alias_keys`, ensuring any manuscript citation pointing to any duplicate key resolves atomically to the single canonical entry.
