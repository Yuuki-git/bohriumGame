# Edge Cases, Failure Modes & Recovery Playbook

| Scenario | Detection Signal | Required Handling |
| --- | --- | --- |
| **No PDF pages in input bundle** | `bootstrap_manifest.json` has `no_pdf_pages: true` | Anchor exclusively via `location_type: "jats_paragraph_id"`. NEVER write `page: 1`, `pdf_page: 1`, or `"原PDF页"`. |
| **Root DOI/title/authors in `case.json`** | Only belongs to primary paper | Isolate to primary paper only; read secondary metadata from `corpus-manifest.json`, `secondary-material.json`, or `secondary-publisher.xml`. |
| **Same paper provided in JSON + Markdown** | Identical content hash or DOI in `ingest_corpus.py` | Deduplicated under ONE `source_id` (`duplicate_format_files`). NEVER tag as `cross_paper: true` unless `>= 2` independent `source_id`s exist. |
| **Linearized inline math / sub / sup** | `xml_linearization_differs: true` in `jats_xml_verification.json` | Inspect `xml_marked_text` (e.g., `10^{-3}`, `TiO_{2}`) before recording quantitative values and chemical formulas. |
| **Unreadable or corrupt PDF in fallback bundle** | `pymupdf` & `pypdf` warnings in `corpus_index.json` | Do NOT fabricate text. Document failure in `unreported_items` & `uncertainty`, set `status: "partial"`, and process readable files honestly. |
| **Missing secondary paper or empty paragraph list** | `independent_paper_count < 2` or `paragraph_count == 0` | Report missing source transparently in `result.json` (`status: "partial"`), do NOT invent a synthetic second paper. |
| **Acronym collision across papers** | `acronym_collisions` in `alignment_candidates.json` | Keep separate nodes and log `non_merge_decisions` with `reason_code: "homonym_or_acronym_collision"`. |
| **Shared generic material/method under different conditions** | `non_merge_risk_candidates` in `alignment_candidates.json` | Keep physical sample / cohort / protocol nodes separate and log `non_merge_decisions` (`different_physical_sample` / `different_experimental_condition`). |
| **In-source or cross-paper numerical conflict** | Opposing claims or differing metric numbers | Preserve BOTH edges/claims with separate `conditions` and `evidence_refs`; record in `conflicts_and_uncertainties` (never average or pick one silently). |
| **Query has no grounded path or asks about absent raw data/pixels** | `query_kg.py` returns empty match or gap check | Return `answer_status: "undetermined_or_unreported"` with explicit `undetermined_or_unreported` explanation. |
| **Audit fails (`--strict` exits 1)** | `audit_report.md` lists `ERROR` items | Fix exact `target_id` issues using `fix_hint` and re-run `audit --strict` before final `export`. |
| **Approaching 64-request or 900s runtime budget** | Remaining turns low | Run `query --mode default-suite` and `export` immediately so `/app/output/result.json` (honest `status: "partial"` if unaudited) and all graph artifacts are cleanly persisted. |
