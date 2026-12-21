# Output Schemas & Field Contract (`output-requirements.md` Alignment)

This reference defines the exact UTF-8 JSON and Markdown schemas for all 7 required case deliverables (plus the optional runtime `/app/output/result.json` bridge). All JSON skeletons below are **structural templates only** — never copy placeholder strings into real case outputs.

## 1. Required Files Under `<output_dir>` (and `<output_dir>/raw/`)

| File | Format | Empty-Array Rule |
|---|---|---|
| `terms.json` | UTF-8 JSON object | `terms: []` allowed only if no candidate has sufficient evidence |
| `pending.json` | UTF-8 JSON object | `terms: []` MUST still exist even when zero items are pending |
| `sources.json` | UTF-8 JSON object | One canonical source record per underlying `work_id` |
| `evidence.json` | UTF-8 JSON object | Every `evidence_id` referenced by `terms`/`pending`/`changes` must resolve here |
| `changes.json` | UTF-8 JSON object | `changes: []` allowed for fresh `build` (C02); MUST still exist |
| `run-log.json` | UTF-8 JSON object | Must reflect actual model, tools, mode, timestamps, and network usage |
| `summary.md` | UTF-8 Markdown | Concise completion summary, counts, key revisions, and unresolved gaps |

Save an unmodified copy of the initial automated 7 files under `<output_dir>/raw/`. If any human revision is later performed, update the top-level files and record `actor: "human"` in `changes.json` plus an entry in `run-log.json["human_revisions"]`.

---

## 2. `terms.json` — Collected Formal Terms

Top-level keys:
- `library_version` (`string`, required): Version identifier of this output table (e.g., `"1.0.0"`, `"1.1.0-audit"`, `"1.2.0-maintain"`).
- `terms` (`array[object]`, required): Formally collected terms.

Required fields on every element of `terms`:

| Field | Type | Constraints |
|---|---|---|
| `term_id` | `string` | Durable unique ID across `terms.json` + `pending.json`. Preserve old IDs in `audit`/`maintain`. |
| `zh` | `string` | Canonical Chinese expression supported by inspected sources (non-empty). |
| `en` | `string` | Canonical English expression supported by inspected sources (non-empty). |
| `subfield` | `string` | Declared subfield or scope topic from `input.json` (non-empty). |
| `definition` | `string` | Concise concept definition grounded strictly in read materials (non-empty). |
| `usage_boundary` | `string` | Applicability conditions, numeric thresholds, exclusions, or contrasts with adjacent terms (non-empty). |
| `aliases` | `array[string]` | Attested synonyms, abbreviations, plural/singular variants, or merged forms (`[]` if none). |
| `evidence_ids` | `array[string]` | **Non-empty** list of `evidence_id` values resolving to `evidence.json`. |
| `status` | `string` | MUST be `"collected"` (compiler inclusion state, NOT academic verification). |
| `status_reason` | `string` | Concise rationale for inclusion and evidence coverage (non-empty). |

Optional separate field:
- `review_status` (`string`, optional): Separate peer-review state (`"not_reviewed"`, `"pending_human_review"`, `"verified"`, `"rejected"`). Never set `"verified"` solely from automated checks.

Minimal structural template:

```json
{
  "library_version": "1.0.0",
  "terms": [
    {
      "term_id": "T001",
      "zh": "<canonical_zh>",
      "en": "<canonical_en>",
      "subfield": "<declared_subfield_or_scope_topic>",
      "definition": "<source_grounded_definition>",
      "usage_boundary": "<scope_thresholds_and_exclusions>",
      "aliases": [],
      "evidence_ids": ["E001"],
      "status": "collected",
      "status_reason": "<concise_inclusion_basis>",
      "review_status": "not_reviewed"
    }
  ]
}
```

---

## 3. `pending.json` — Terms Requiring Additional Evidence or Resolution

Top-level keys:
- `terms` (`array[object]`, required): Pending items (`[]` if none).

Fields on every element of `pending.json["terms"]`:
- Identical 10 fields as `terms.json`: `term_id`, `zh`, `en`, `subfield`, `definition`, `usage_boundary`, `aliases`, `evidence_ids`, `status`, `status_reason`.
- `status` MUST be `"pending"`.
- `status_reason` MUST be a non-empty explanation of what evidence is missing (`missing`, `unread`, `access_failed`) or what conceptual conflict exists (`concept_mismatch`).
- `evidence_ids` may be `[]` when no academic evidence exists; any listed ID MUST still resolve in `evidence.json`.
- Unknown fields (`zh`, `en`, `definition`, `usage_boundary`) may be `null` or `""` only when genuinely absent from supplied materials — never guess.

---

## 4. `sources.json` — Deduplicated Literature Sources & Short Excerpts

Top-level keys:
- `sources` (`array[object]`, required): **One canonical record per underlying scholarly work (`work_id`)**. Never create duplicate work counts for `source-cards/` vs `sources.json` or alternate URLs of the same paper.

Required & recommended fields per source:

| Field | Type | Constraints |
|---|---|---|
| `source_id` | `string` | Unique stable ID referenced by `evidence.json`. |
| `work_id` | `string` | Unique logical work identifier (1 canonical record per `work_id`). |
| `title` | `string` | Publication title as supplied in mounted materials (non-empty). |
| `authors` | `array[string]` or `string` | Authors as supplied (use `[]` or `null` if omitted in input; never guess). |
| `year` | `integer` or `string` or `null` | Publication year as supplied. |
| `identifier` | `string` or `null` | DOI, ISBN, standard number, or supplied identifier (never fabricate). |
| `language` | `string` | Source language (e.g., `"zh"`, `"en"`, `"zh/en"`). |
| `url` | `string` or `null` | Reference link as supplied for provenance verification. |
| `read_scope` | `string` | Exact inspected scope (e.g., `"excerpt_only"`, `"abstract_and_keywords"`, `"section_2"`, `"full_text"`, `"metadata_only"`). |
| `read_status` | `string` | One of `"read"`, `"excerpt_read"`, `"abstract_only"`, `"partial"`, `"unread"`, `"access_failed"`, `"missing"`. |
| `alternate_entrances` | `array[object]` | Optional list of merged alternate URLs/source IDs pointing to the same `work_id`. |
| `excerpts` | `array[object]` | Limited verbatim short excerpts used as evidence anchors. Each item requires `excerpt_id` (string), `quote` (verbatim string), and `locator` (specific page/section/table/figure/paragraph anchor). |

---

## 5. `evidence.json` — Term-to-Source Verbatim Evidence Links

Top-level keys:
- `evidence` (`array[object]`, required): Atomic evidence records linking a term to a specific source excerpt.

Required fields on every record:

| Field | Type | Constraints |
|---|---|---|
| `evidence_id` | `string` | Unique stable ID referenced by `terms.json`, `pending.json`, or `changes.json`. |
| `term_id` | `string` | Must resolve to an existing `term_id` in `terms.json` or `pending.json`. |
| `source_id` | `string` | Must resolve to an existing `source_id` in `sources.json`. |
| `excerpt_id` | `string` | Must resolve to an existing `excerpt_id` inside `sources[source_id]["excerpts"]`. |
| `quote` | `string` | **Verbatim** short original excerpt matching `sources[source_id].excerpts[excerpt_id].quote` (equal or exact contiguous substring after whitespace normalization). NEVER place editor paraphrase here. |
| `locator` | `string` | Specific location (section, page, table, figure, abstract, etc.) consistent with the source excerpt. |
| `support_type` | `string` | Strictly one of `"term_usage"`, `"definition"`, `"bilingual_mapping"`. |
| `concept_note` | `string` | Compiler note explaining how this verbatim quote supports the term's meaning, boundary, or bilingual mapping. |

---

## 6. `changes.json` — Version & Maintenance Change Log

Top-level keys:
- `changes` (`array[object]`, required): Empty array `[]` allowed for fresh `build` mode; MUST account for every modified/merged/moved old `term_id` in `audit`/`maintain` and every `request_id` in `change-requests.json`.

Required & recommended fields per change record:

| Field | Type | Constraints |
|---|---|---|
| `change_id` | `string` | Unique stable change ID (e.g., `"CHG-001"`). |
| `action` | `string` | Recommended enum: `"add"`, `"update"`, `"merge"`, `"move_to_pending"`, `"promote_from_pending"`, `"deduplicate_source"`, `"verify"`, `"defer_request"`, `"reject_request"`, `"annotate_limitation"`, `"retire"`. |
| `target_term_id` | `string` or `null` | Affected `term_id` (retired ID for `"merge"`, `null` only for source-level actions such as `"deduplicate_source"`). |
| `merged_into_term_id` | `string` | Required when `action == "merge"`; must resolve to a surviving `term_id` in `terms.json` or `pending.json`. |
| `request_id` | `string` | Required when addressing an entry from `change-requests.json` (must match its exact ID). |
| `before` | `object` / `string` / `null` | Original state prior to change (`null` for newly added items). |
| `after` | `object` / `string` / `null` | Resulting state after change (including redirect target for `"merge"`). |
| `reason` | `string` | Non-empty justification tied to inspected evidence or access status. |
| `evidence_ids` | `array[string]` | List of `evidence_id`s supporting this decision (`[]` allowed if none exist, e.g., `access_failed` or unbacked note). |
| `actor` | `string` | `"agent"` for automated runs; `"human"` for post-hoc human revisions. |

---

## 7. `run-log.json` — Execution Provenance & Limitations

Required & recommended fields:
- `case_id` (`string`): Case ID from `input.json` (e.g., `"C01"`, `"C02"`, `"C03"`).
- `mode` (`string`): Must match `input.json["mode"]` (`"audit"`, `"build"`, `"maintain"`).
- `model` (`string`): Actual runtime model name/identifier (never leave template text).
- `tools` (`array[string]`): Tools/scripts actually executed during the run.
- `network_policy` (`string`): Copied from `input.json` (e.g., `"offline_materials_only"`).
- `network_used` (`boolean`): Must be `false` whenever `network_policy == "offline_materials_only"`.
- `started_at` (`string`): ISO-8601 UTC timestamp when execution started.
- `finished_at` (`string`): ISO-8601 UTC timestamp when deliverables finished.
- `parse_status` (`string`): Input parsing state (`"ok"`, `"partial"`, `"failed"`), kept distinct from `case_status`.
- `case_status` (`string`): Task completion state (`"completed"`, `"partial"`, `"blocked_missing_materials"`).
- `raw_snapshot_dir` (`string`): Relative path to preserved automated raw snapshot (`"raw"`).
- `human_revisions` (`array[object]`): List of human edits (`[]` for pure automated runs).
- `known_limitations` (`array[string]`): Explicit access limits, unread ranges, offline scope boundaries, and unverified academic review caveat.
- `input_inventory` (`object`, optional): Summary from `inventory_case.py` (present/missing counts, SHA-256 hashes, distinct `work_id` count).

---

## 8. `summary.md` & Optional Runtime `/app/output/result.json`

`summary.md` must briefly and transparently cover:
1. Case metadata (`case_id`, `mode`, `domain`, `subfield`, `network_policy`, `case_status`).
2. Quantitative summary: collected formal terms vs pending terms, distinct logical works (`work_id`) vs raw source views, evidence count, and change count.
3. Key revisions / decisions (merges with ID redirects, bilingual corrections, source deduplications, handled vs deferred change requests).
4. Unresolved items, missing/unavailable full-text impacts, and explicit note that `status="collected"` is compiler inclusion rather than human peer review.

If Harbor runtime expects `/app/output/result.json`:
- Preserve any runtime `output_contract` object verbatim.
- Record `parse_status` and `case_status` separately.
- Reference the output directory and 7 deliverable paths.
- Ensure zero unresolved placeholder tokens (`TODO`, `TBD`, `<...>`, `BLOCKED_STUB`).
