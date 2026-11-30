# Nanopublication Field Dictionary

This dictionary defines every field in the canonical Nanopublication data model, the four RDF named graphs (`Head`, `assertion`, `provenance`, `pubinfo`), and the Harbor `/app/output/result.json` output contract.

## 1. Missing-Value Discipline (`not_reported` vs `null`)

| Situation | Value to Store | Rationale |
| :--- | :--- | :--- |
| Bibliographic metadata missing from source (e.g., no DOI, no publication year, no license, anonymous preprint) | `"not_reported"` (string) | Explicitly distinguishes absent metadata from forgotten extraction; never fabricate DOIs, years, or authors. |
| Optional structural anchor not applicable (e.g., `page` for Markdown/JATS XML without pagination; `figure_id` when evidence is pure prose) | `null` | Distinguishes non-applicable locators from missing facts. Do **not** invent page numbers for unpaginated formats. |
| Conditions/scope genuinely unbounded in the source sentence | `"not_specified_in_source"` | Never leave `conditions_and_scope` blank; state experimental context or mark `"not_specified_in_source"`. |

---

## 2. Top-Level Nanopublication Record

| Field | Type | Required | Graph | Description |
| :--- | :--- | :--- | :--- | :--- |
| `nanopub_id` | string | Auto-generated | Head | Deterministic content-addressed Trusty-style URI: `urn:nanopub:sha256:<16-hex>` derived from canonical `(assertion, evidence, provenance)`. |
| `content_sha256` | string | Auto-generated | PubInfo | Full 64-character SHA-256 hex digest of canonical assertion+evidence+provenance payload. |
| `assertion_id` | string | Yes | Head | Stable local identifier within the case (e.g., `A001`, `A002`). |
| `assertion` | object | Yes | Assertion | Atomic, single truth-evaluable scientific claim. |
| `evidence` | object | Yes | Provenance | Minimal sufficient verbatim evidence snippet + fine-grained location + epistemic classification. |
| `provenance` | object | Yes | Provenance | Source document bibliographic metadata and locator chain. |
| `pubinfo` | object | Auto-filled | PubInfo | Nanopublication creation metadata (timestamp, generator version, creator, license, derivation IDs). |
| `tags` | string[] | Optional | PubInfo | Concise domain/topic tags (e.g., `["quantitative_result", "ablation"]`). |
| `merge_history` | string[] | Optional | PubInfo | Audit trail of deduplicated/merged candidate IDs when identical claims appeared in multiple sections. |

---

## 3. `assertion` Object (Assertion Graph)

| Field | Type | Required | Constraints & Rules |
| :--- | :--- | :--- | :--- |
| `assertion_text` | string | Yes | Single, atomic, independently falsifiable sentence (recommended 8–45 words, hard max 65 words, max 1 finite sentence). Must NOT bundle multiple independent outcomes or paste a whole paragraph. |
| `subject` | string | Yes | Concise normalized entity, intervention, method, or independent variable. Must differ from `object`. |
| `predicate` | string | Yes | Must be an exact canonical ID from `references/predicate_vocabulary.json` (28 controlled predicates). Causal predicates require interventional/mechanistic support. |
| `object` | string | Yes | Concise normalized target entity, outcome variable, benchmark baseline, or measured value. |
| `polarity` | enum | Yes | One of: `positive`, `negative`, `null_no_effect`, `neutral`, `uncertain`. Use `null_no_effect` for non-significant / zero-effect results. |
| `conditions_and_scope` | string | Yes | Explicit experimental conditions, cohort, organism, temperature, dataset, sample size, or boundary limits under which the claim holds (or `"not_specified_in_source"`). |
| `quantitative_values` | object[] | Recommended | List of structured measurements: `{metric, value, unit?, comparator_or_baseline?, uncertainty_or_ci?, p_value?, sample_size?}`. Every number must match `evidence_span`. |
| `negation_or_caveat` | string | Optional | Explicit boundary restriction, exception, or author qualification (e.g., "only holds above 300 K", "did not replicate in subgroup B"). |
| `falsifiability_note` | string | Optional | One-line operational test condition stating what empirical observation would falsify this assertion. |

---

## 4. `evidence` Object (Provenance Graph — Evidence Binding)

| Field | Type | Required | Constraints & Rules |
| :--- | :--- | :--- | :--- |
| `doc_id` | string | Yes | Exact `doc_id` registered in `source_index.json` (e.g., `doc01`). |
| `section_id` | string | Yes | Exact `section_id` from `source_index.json` (e.g., `sec_03_results`). |
| `section_title` | string | Recommended | Human-readable heading of the section. |
| `page` | int \| null | Yes | 1-based physical page number **only** when the source is a paginated PDF; `null` for Markdown/XML/TXT/JSON/HTML. Must match `source_index.json`. |
| `paragraph_id` | string | Yes | Exact `paragraph_id` from `source_index.json` (e.g., `doc01_p014`). |
| `sentence_ids` | string[] | Recommended | Exact `sentence_id`(s) from `source_index.json` covered by `evidence_span`. |
| `figure_id` | string \| null | Optional | Referenced figure identifier (e.g., `"Figure 2b"`), or `null`. |
| `table_id` | string \| null | Optional | Referenced table identifier (e.g., `"Table 1"`), or `null`. |
| `equation_id` | string \| null | Optional | Referenced equation identifier (e.g., `"Eq. (3)"`), or `null`. |
| `evidence_span` | string | Yes | **Minimal sufficient verbatim quote** copied directly from the cited `paragraph_id` (typically 1–2 sentences, <= 120 words). Must preserve original numbers and qualifiers without silent edits. |
| `evidence_type` | enum | Yes | `direct_evidence` \| `indirect_inference` \| `author_hypothesis` \| `cited_prior_work` \| `visual_figure_only` \| `conflicting_evidence`. |
| `confidence` | enum | Yes | `high` \| `medium` \| `low` \| `uncertain`. |
| `confidence_rationale` | string | Yes | Auditable justification explaining *why* the confidence level was assigned (study design, sample size, directness, statistical strength, visual-only caveat, or hedging). |
| `supporting_citations` | string[] | Optional | Inline citations appearing inside `evidence_span` (e.g., `["[14]", "Smith et al., 2021"]`) when `evidence_type` is `cited_prior_work` or comparative. |

---

## 5. `provenance` Object (Provenance Graph — Source Chain)

| Field | Type | Required | Constraints & Rules |
| :--- | :--- | :--- | :--- |
| `doc_id` | string | Yes | Matches `evidence.doc_id`. |
| `title` | string | Yes | Exact paper/document title from source or `"not_reported"`. |
| `authors` | string[] \| `"not_reported"` | Yes | Author names in source order, or `"not_reported"`. |
| `year` | int \| `"not_reported"` | Yes | Four-digit publication year verified from source/metadata, or `"not_reported"`. |
| `identifier` | string | Yes | Verified DOI (`doi:10.xxxx/...`), arXiv ID (`arXiv:...`), PMID, or `"not_reported"`. Never fabricate. |
| `venue` | string | Optional | Journal, conference, or repository name, or `"not_reported"`. |
| `version` | string | Yes | Version/revision/preprint tag (e.g., `"v2"`, `"published"`, `"manuscript_draft"`) or `"not_reported"`. |
| `source_locator` | string | Yes | Relative filename / input locator inside the case input (e.g., `paper_01.pdf`). |
| `license` | string | Yes | Document license if stated (e.g., `CC-BY-4.0`) or `"not_reported"`. |
| `source_sha256` | string | Auto-filled | SHA-256 digest of the raw input file bytes for tamper-evident reproducibility. |

---

## 6. `result.json` Harbor Contract Fields

`export_nanopubs.py` preserves **every original key** from `/input/case.json`'s `output_contract` and guarantees:

- `case_id`: Exact `case_id` from `/input/case.json`.
- `status`: `"completed"` | `"partial"` | `"unverifiable"` | `"failed"`.
- `status_reason`: Plain explanation of completion state or exact blocker.
- `summary`: Concise synthesis of extracted Nanopublications, coverage, and verification outcomes.
- `nanopublications`: Full list of verified atomic Nanopublications.
- `sources`: List of processed source documents with file hash, backend used, page/paragraph counts, extraction quality diagnostics, and bibliographic provenance.
- `uncertainty`: Explicit list of unverified claims, missing metadata (`not_reported`), visual-only figure dependencies, conflicting findings, or OCR degradation notes.
- `change_records`: Transparent ledger of splits, predicate normalizations, deduplication merges, and audit-driven repairs.
- `artifacts`: Relative filenames of exported machine-readable files inside `/app/output/` (`nanopubs.trig`, `nanopubs.jsonld`, `nanopubs.jsonl`, `nanopubs_table.csv`, `nanopubs_report.md`, `audit_report.json`).
- `audit_summary`: Compact summary from `audit_nanopubs.py`.
