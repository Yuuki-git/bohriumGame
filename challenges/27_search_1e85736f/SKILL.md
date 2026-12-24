---
name: source-bounded-literature-tracking
description: >-
  Use when an Agent must run source-bounded literature discovery and incremental
  tracking over a finite `/input` packet containing scientific source documents,
  Crossref / Europe PMC / publisher responses, a retained reference graph, and
  organizer-local import-state snapshots, producing a contract-valid, fully
  auditable `/app/output/result.json`. Do NOT use for live internet literature
  monitoring without authorized runtime connectors, global novelty or
  latest-publication claims, ungrounded full-text summarization, automatic
  review writing, or citation-count / graph-degree scientific merit ranking.
---

# Source-Bounded Literature Tracking

## Scope, Triggers & Evidence Boundary

**When to activate (positive triggers):**
- Tracking literature updates, candidate screening, query replay, deduplication, version/retraction reconciliation, reference-graph auditing, or organizer-local incremental snapshot diffing over a supplied `/input` packet.
- Tasks requiring strict provenance anchors, exact `output_contract` conformance, separation of publication dates from local import timestamps, and reproducible delta accounting.

**When NOT to activate / prohibited claims (negative triggers):**
- Do not claim live database coverage, real-time API search, global database watermarks, exhaustive literature coverage, global novelty, or "latest paper" status unless explicitly authorized live tool traces prove it.
- Do not fabricate substitute documents to meet the expected nine-document scope; count and verify actual readable material.
- Do not derive citation-count rankings, graph-degree impact scores, full-text facts from metadata alone, or retraction/deletion status merely from absence in a local snapshot.
- Do not include prepared case answers, external network calls, or unverified benchmark estimates.

This Skill is a deterministic, script-backed operating procedure installed at `/skills/weekly-skill`. Actual runtime facts live strictly under `/input` (`case.json`, `task.md`, up to nine real attributed scientific source documents, raw Crossref / Europe PMC / publisher responses, retained reference graphs, query logs, and organizer-local state snapshots).

## Workflow

### Step 0 — Run deterministic packet intake first

Before reading individual files ad hoc or drafting any output, execute the stdlib intake script to inventory every item under `/input`, extract `case_id` and `output_contract`, reconcile source document counts, parse provider responses, build the directed reference graph, and diff organizer-local snapshots:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/track_packet_intake.py \
  --input-dir /input --work-dir /app/work
```

Inspect the stdout summary and `/app/work/tracking_digest.json`. The digest deterministically provides:
1. Recursive file inventory (`rel_path`, `size_bytes`, exact raw-byte `sha256`, detected format, `readability`, `parse_status`, and content-first classification into `source_documents`, `provider_responses`, `reference_graphs`, `query_logs`, `local_import_states`, and `other`).
2. Exact `case_id` and complete `output_contract` analysis (`json_schema`, `dict_template`, or `field_list`, including required keys, enums, and `additionalProperties` rules).
3. Nine-document reconciliation (`observed_distinct_document_count` vs `expected_count = 9`, readable vs unreadable counts, exact SHA-256 per file, zero fabricated substitutes).
4. Provider response branches (Crossref, Europe PMC, publisher JSON/XML/CSV/HTML) and embedded query trace, preserving HTTP errors, timeouts, rate limits, and malformed responses as explicit failures rather than empty results.
5. Canonical record provenance with raw + exact-normalized DOIs (`doi:` / `https://doi.org/` stripped + lowercase), PMID/PMCID/arXiv IDs, exact-ID identity clusters with exposed `field_conflicts`, explicit source `relation` links, and unmerged `manual_review_leads` for title/author/year resemblance.
6. Strictly separated `publication_dates` vs `local_or_indexing_timestamps` with `late_import_signal` flags.
7. Directed reference graph (`citing -> cited`) keeping `exact`, `manual_review`, and `unmatched` targets intact with exact locators.
8. Organizer-local snapshot diff (`newly_present_in_local_snapshot`, `changed_in_local_state`, `unchanged`, `absent_from_snapshot`, or `baseline_indeterminate`) with scope/config/timezone/window continuity checks.

### Step 1 — Inspect primary instructions, contract, and source documents

1. Read `/input/task.md` and `/input/case.json` directly. Lock the exact `case_id` and full `output_contract`—the runtime `output_contract` overrides every template in this Skill or `references/trace-ledger-template.md`.
2. Never trust filenames, discipline tags, or manifests over actual contents. Read the readable scientific source documents (and decisive provider spans) directly to extract topic criteria, inclusion/exclusion rules, date windows, and evidence quotes.
3. If any PDF is flagged `binary_pdf_needs_pdf_tool`, extract its text using the environment's PDF/OCR tools (`pdftotext` / `pypdf` / OCR) into `/app/work` before drawing content conclusions; if still unreadable, record `unreadable` honestly.

### Step 2 — Reconstruct query iterations (Q0–Q4) & candidate provenance

Replay observed search history from `provider_and_query_trace` and `/input` logs; keep observed executions strictly separate from `planned` / `not_attempted` iterations:
- **Q0 (scope transcription):** exact research question, window, timezone, date semantics, and explicit unknowns.
- **Q1 (concept blocks):** task-supported core terms, synonyms, and provider syntax evidenced in supplied traces.
- **Q2 (targeted refinement):** changes triggered by documented misses or false positives, keeping both prior and refined queries.
- **Q3 (reference-led iteration):** backward references in supplied documents/graphs, plus forward citations ONLY when an actual authorized response supplies them.
- **Q4 (stop & coverage check):** finite sources inspected plus explicit list of branches not observed, failed, rate-limited, or inaccessible.

Preserve every original source record independently with its source record ID and exact locator (`rel_path#anchor`). Never auto-merge title/author/year similarity leads—keep them `manual_review`. Link preprint/journal versions, corrections, or retractions only when an explicit identifier or source relation evidences them. Screen candidates strictly against explicit task criteria, keeping `unresolved` distinct from `excluded`, and never inventing scores when evidence ties.

### Step 3 — Audit the retained reference graph & organizer-local state diff

- **Reference graph:** Preserve direction `citing -> cited`, raw cited text/ID, normalized ID (if exact), exact locator, and target resolution (`exact`, `manual_review`, `unmatched`). Retain all unmatched and ambiguous nodes. Describe the graph strictly as the packet's finite retained/observed graph; never report completeness or rank papers by citation count / degree.
- **Organizer-local incremental state:** Compare only compatible snapshots (matching `owner_scope`, `subscription_id`, `topic_id`, `config_version`, `schema_version`). Record window continuity and timezone mismatches. Use strictly local semantics:
  - `newly_present_in_local_snapshot`: newly observed in this local snapshot, NOT globally new or newly published.
  - `changed_in_local_state`: field/hash diff across both snapshots; call it a publication revision or retraction ONLY if a supplied source explicitly states so.
  - `unchanged`: identical supplied identity and compared fields.
  - `absent_from_snapshot`: absent from current local snapshot, NOT proof of deletion, withdrawal, or retraction.
  - `baseline_indeterminate`: no prior snapshot exists, or prior/current scope/version is incompatible.
- Keep publication dates separate from indexing/import timestamps (a late import of an older paper is an import event, not a new publication). Report notifications as sent only when a delivery log proves delivery; otherwise treat them as preview/proposed only if permitted by the contract.

### Step 4 — Deliver progressively and run strict pre-delivery audit

1. Keep working ledgers and drafts in `/app/work` (optionally using `references/trace-ledger-template.md` as a non-official worksheet).
2. Write an early partial to `/app/output/result.json` only if it already satisfies `output_contract` (including allowed partial status); otherwise keep interim drafts in `/app/work`.
3. Assemble the final `/app/output/result.json` preserving exact `case_id` and every required `output_contract` key, type, enum, and extra-key rule. Keep `parse_status` (input parsing/readability outcome) explicitly distinct from `case_status` (overall task completion/partial/blocked outcome) whenever the contract allows both; if the contract is closed (`additionalProperties: false`), surface parse gaps inside permitted status/limitation fields without adding forbidden keys.
4. Before finishing, run the deterministic result auditor in strict mode:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_tracking_result.py \
  --digest /app/work/tracking_digest.json --result /app/output/result.json --strict
```

Resolve every reported error and strict warning (contract mismatch, placeholder leak, ungrounded DOI/PMID/path, fabricated doc count, overclaim phrasing, missing locator, status conflation, date conflation, or silent fuzzy merge) and re-run until exit code is `0`.

## Validation

A delivery is ready only when ALL checks pass and `audit_tracking_result.py --strict` exits `0`:
- Every item under `/input` is inventoried with SHA-256 and parse/readability status; `case_id` and complete `output_contract` are preserved verbatim.
- Expected nine scientific documents are reconciled to actual readable files with zero fabricated substitutes.
- Every candidate, query iteration, reference edge, and local-state delta carries a verified `/input` source locator (and every cited DOI/PMID/PMCID/arXiv ID exists in the packet).
- Exact DOI normalization preserves raw strings; title/author-only overlaps remain `manual_review` with competing field values visible.
- Directed reference edges (`citing -> cited`) preserve unmatched/ambiguous nodes and avoid citation-count ranking or completeness claims.
- Organizer-local diffs keep publication dates distinct from import timestamps and avoid global-novelty, live-coverage, or unsupported retraction/deletion claims.
- `parse_status` and `case_status` are logically distinct and honest; zero placeholders leak into `/app/output/result.json`.

## Failure Modes & 900s Degradation Order

| Failure mode | Deterministic handling |
|---|---|
| `output_contract` absent, malformed, or ambiguous | Do not invent an official schema. Record the blocker in `/app/work` and emit output only in a valid contract-compatible shape. |
| Fewer than 9 readable source documents | Report exact observed vs expected count and SHA-256 inventory; never synthesize missing papers; mark affected conclusions partial/limited. |
| Provider response missing, HTTP 429/5xx, timeout, or malformed JSON/XML | Record exact branch failure (`rate_limited`, `timeout`, `observed_error`, `malformed`); never convert a failure into zero hits; keep unrun queries labeled `planned`/`not_attempted`. |
| Unreadable PDF or missing full text | Use PDF/OCR tool if available; otherwise rely strictly on evidenced metadata/abstract without inferring full-text methods or results. |
| DOI conflict or title-only overlap | Keep both source records and competing values exposed; route pair to `manual_review`; never auto-merge. |
| Missing prior organizer-local state or incompatible config/version | Classify all snapshot records as `baseline_indeterminate`; emit zero incremental add/change/absent claims. |
| Window gap or timezone mismatch | Do not treat windows as continuous; flag the exact boundary gap or timezone shift explicitly. |

**900s / 64-request budget degradation order:**
1. **0–90s (Mandatory floor):** Run `track_packet_intake.py`, read `/input/task.md` + `/input/case.json`, lock exact `case_id` and `output_contract`, reconcile source document count and local-state comparability.
2. **90–420s (Core evidence pass):** Inspect readable scientific documents and decisive provider/graph/state records; build grounded candidate screening, query trace, reference edges, and local-state deltas.
3. **420–600s (First audited checkpoint):** Write a contract-valid `/app/output/result.json` covering all inspected evidence and honest gaps; run `audit_tracking_result.py --strict` until exit code `0`.
4. **600–810s (Refinement pass):** Resolve remaining PDFs, conflict explanations, secondary reference edges, and nuance notes; update `/app/output/result.json` and re-run `audit_tracking_result.py --strict`.
5. **810–900s (Safe freeze):** Stop deep exploration; never overwrite an audited, contract-valid `/app/output/result.json` with an unverified draft. List any uninspected items explicitly as remaining gaps.

## Package Resources

- `scripts/track_packet_intake.py`: pure-stdlib deterministic `/input` inventory, normalization, graph, and snapshot-diff extractor.
- `scripts/audit_tracking_result.py`: pure-stdlib strict contract, grounding, locator, and anti-overclaim auditor.
- `references/trace-ledger-template.md`: non-official `/app/work` audit worksheet (never overrides `output_contract`).
- `tests/test_tracking_toolkit.py` & `tests/test_trace_structure.py`: synthetic-only verification suites (zero real case data, zero network calls).
