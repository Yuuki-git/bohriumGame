---
name: federated-literature-search
description: >-
  Use when a supplied research question requires authorized searches across multiple scholarly sources, source-aware field mapping, candidate deduplication, conflict-preserving merges, or reproducible search logs. Not for bypassing paywalls, unauthorized databases, uploading restricted text/tokens, full-text review, citation counts, or claims of global novelty/latest coverage.
---

# Federated literature search

Coordinate a bounded, auditable search across only explicitly authorized sources. The package contains no precomputed case answers and makes no live remote calls by itself. It provides a query planner and merge-contract checker; an Agent or approved connector performs actual source access. Do not claim a source was queried unless its request and response evidence exist.

## Workflow

1. **Read the contract first.** First run the read-only deterministic intake helper (`PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/intake_federated_case.py /input --out /app/work/federated_intake.json`) to hash every `/input` response/file (SHA-256), extract `case_id` and `output_contract`, and preview conservative exact-DOI vs manual-review clusters. Read the actual `/input/case.json`, `/input/task.md`, and recursively inventory/read all relevant files in `/input`. Extract `case_id` and the complete `output_contract` (including file names, keys, types, enums, and nested constraints). Preserve the original contract structure verbatim in the final output and satisfy it exactly. Never infer a missing contract field or fill placeholders with invented defaults. If no official contract is supplied, say so and use the local interface described in `references/local-interface.md`, explicitly labeled non-official.
2. **Inventory permission and evidence.** Record which supplied files and source responses are authorized, whether they are organizer-local snapshots/imports or live access, their version/time and access constraints. Use the provided case materials and actual source evidence as facts. Do not search outside authorized offline inputs unless the user explicitly authorizes it. No cross-case/other-package data reuse.
3. **Frame the search.** State the fixed question, population/topic/concepts, scope, inclusion/exclusion criteria, language/date/document constraints and what cannot be assessed. Break the question into concepts and synonyms. For each source, record source-specific field syntax, planned query, filters, sort, page/limit, iteration/reference-following rule, and why the query is appropriate. Use `PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/query_plan.py /app/work/plan.json` to render a transparent plan; it does not execute queries.
4. **Query only authorized sources.** Run branches independently with documented per-source limits and timestamps. Retain source name, exact request parameters, response status, pagination, raw response or authorized response reference, and SHA-256 of exact response bytes. Preserve organizer-local incremental-import state as local state, not as global database coverage. Never bypass a paywall, upload restricted text, or expose credentials/tokens. Do not use citation counts.
5. **Map without erasing semantics.** For each source, map original fields to canonical fields and retain original values, mapping rule and field-level provenance. Keep absent, null, empty, and unknown distinct. Record source-specific year semantics (online/print/issue), author representation, journal/venue and identifier type. Do not normalize away meaningful differences.
6. **Deduplicate conservatively.** Normalize DOI for exact comparison first, retaining both raw DOI and normalized key. An exact DOI match is a strong merge candidate, not permission to discard source records. If DOI is absent or conflicts, title/author/year similarity only creates a `manual_review` candidate; never auto-merge from a heuristic. Preserve multiple versions/identifiers and explain any known relationship. DOI conflict, duplicate versions, corrections/retractions, or uncertain identity remain explicit.
7. **Merge with evidence.** Preserve every raw record and source record identifier. For each canonical field, choose a value only with a stated source-priority/selection reason and list competing values; do not silently overwrite conflicts. Record the chosen field's provenance and unresolved conflicts. Use `PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/check_contract.py /app/output/result.json` against the merge/official contract before delivery.
8. **Assess relevance and coverage.** Keep screening decision, rationale tied to actual supplied evidence, and uncertainty separate. Describe only the finite sources, query iterations, dates/versions, and authorized materials actually checked. Report branch failures, empty sets, rate limits, access limits, missing fields and unsearched routes as coverage gaps. Do not infer full-text content, citation graph completeness, retraction status, global novelty or latestness without direct evidence.
9. **Deliver and validate.** Write the exact official output contract first. Include input/case identifiers, query and iteration ledger, source/response hashes, mapping rules, merged candidates, evidence and source locations, status, missing information and uncertainty. If output contract is absent, use the local non-official interface; do not represent it as organizer schema. Distinguish `parse_status` (readability) from `case_status` (completion).

## Source branch outcomes and degradation

A source failure is not an empty result. Record `ok`, `empty`, `rate_limited`, `timeout`, `access_denied`, `schema_changed`, `not_authorized`, or `not_attempted` and preserve the reason/evidence. Continue other authorized branches, mark partial coverage, and never imply that a failed branch was searched. If limits are reached, stop safely and report query/record cutoffs. If a response schema changes, retain the original response and mark unmapped fields rather than guessing.

## Validation

- Contract: original contract is preserved and all required keys/types/enums are checked; otherwise explain the exact missing contract details.
- Provenance: every mapped/selected canonical field links to source record, original field/value, and response hash or authorized artifact locator.
- Identity: DOI exact-match decisions are reproducible; heuristic title/author/year pairs remain manual review.
- Conflicts: all competing values and merge rationale are retained; no silent overwrite.
- Coverage: each planned source/query has a branch outcome; failures and unsearched areas are explicit.
- Safety: no unauthorized source, restricted text, token, paywall circumvention, made-up record, citation count, or unsupported novelty/status claim.
- Status: use `parse_status` (`ok`/`partial`/`failed`) separately from `case_status` (`completed`/`partial`/`blocked`/`failed`) and justify them from evidence.

## Failure modes

| Symptom | Action |
|---|---|
| No contract or case files | Do not invent them. Return a blocked/partial explanation and the non-official local interface only if useful. |
| Source unavailable, rate limited, or unauthorized | Stop that branch, record outcome and limits, continue authorized branches. |
| Empty response | Record exact query and empty response; do not fabricate a candidate. |
| DOI disagreement or title-only overlap | Retain both records and request manual identity adjudication. |
| Missing/changed fields | Preserve raw response, map only known fields, list unmapped/missing values. |
| Runtime/response budget low | Prioritize contract compliance, query ledger, proven candidates and gap report; omit speculative expansion. |

## Resources

See `references/local-interface.md` for the explicitly non-official local record shape and CLI use. Python tools use only the standard library. Tests use synthetic records only and are not official case data or expected results. Run Python as `PYTHONDONTWRITEBYTECODE=1 python -u -B ...`.
