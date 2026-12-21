# Audit, Build, and Maintenance Decision Checklist

Use this checklist during Step 2 to make disciplined, evidence-grounded terminology judgments across any declared scientific domain — with concrete cautionary examples for the reference subfield **多孔材料的气体吸附与孔结构表征** (gas adsorption and pore-structure characterization of porous materials).

> **Important**: Examples below illustrate *reasoning patterns* only. Always verify every definition, numeric threshold, and Chinese-English mapping against the **actual mounted excerpts** for the current case. Never write a quote or citation from memory.

---

## 1. Concept Alignment vs Surface Similarity

| Failure Pattern | How to Detect | Correct Decision |
|---|---|---|
| **False-friend translation** | Chinese and English strings look cognate or loosely related, but source excerpts assign different physical quantities or units (e.g., total pore volume vs specific surface area vs pore size distribution). | Do NOT accept on lexical similarity. Check both definitions in read quotes; correct the mismatched side (`action: "update"`) if the mounted sources unambiguously specify the canonical equivalent, or route to `pending.json` with `concept_mismatch`. |
| **Regime / threshold conflation** | Two terms share a parent concept (e.g., pore-width classes such as micropore / mesopore / macropore, or monolayer vs multilayer adsorption) with distinct quantitative boundaries. | Keep as separate `term_id`s with explicit numeric and methodological conditions in `usage_boundary` grounded in the cited standard/paper excerpt. |
| **Curve vs phenomenon conflation** | An overall measurement curve (e.g., adsorption-desorption isotherm) vs a specific feature on that curve (e.g., hysteresis loop / 回滞环). | Treat as distinct concepts with explicit cross-boundary clarification in `usage_boundary`; only add a requested new term to `terms.json` if the mounted materials substantiate its own bilingual mapping and meaning. |
| **Keyword-only hit** | Term appears solely in a title, abstract keyword list, or passing mention without explanation or cross-lingual pairing. | Record `support_type: "term_usage"` only. Do NOT promote to `terms.json` unless another inspected excerpt substantiates its meaning and bilingual equivalence; otherwise route to `pending.json`. |

---

## 2. Merge vs Keep-Separate Rules

Merge two entries ONLY when ALL three conditions hold:
1. Inspected excerpts confirm they denote the **exact same scientific concept** in the declared subfield.
2. Differences are purely morphological, orthographic, or notational (singular vs plural, hyphenation/spacing, abbreviation vs full expression, minor Chinese wording variant for the identical concept).
3. You preserve ONE surviving canonical `term_id`, move the retired expression into `aliases`, merge non-redundant evidence links, and write an explicit `action: "merge"` record in `changes.json` containing `target_term_id` (retired), `merged_into_term_id` (surviving), `before`, `after`, `reason`, and `evidence_ids`.

Keep entries **separate** (do NOT merge) when:
- They refer to distinct physical quantities, measurement methods, or pore-width / pressure regimes.
- One is a special case or sub-component of the other with narrower applicability.
- Evidence is insufficient to confirm equivalence -> keep separate or flag in `pending.json` with `status_reason`.

---

## 3. Evidence Sufficiency Ladder

| Evidence Level Available in Mounted Materials | `support_type` | Target File |
|---|---|---|
| Verbatim excerpt defines concept / scope boundaries AND excerpts establish both `zh` and `en` usage for the same concept | `definition` + `bilingual_mapping` (and/or `term_usage`) | `terms.json` (`status: "collected"`) |
| Verbatim excerpt explicitly pairs `zh` and `en` with sufficient context to verify meaning & boundary within the declared subfield | `bilingual_mapping` (+ `definition` if defined) | `terms.json` (`status: "collected"`) |
| Term appears only as a keyword/passing mention; no definition or reliable bilingual alignment in mounted sources | `term_usage` only | `pending.json` (`status: "pending"`) — explain exact missing evidence |
| Old note, personal memo, or broken source link with no academic excerpt | None (`evidence_ids: []`) | `pending.json` (`status: "pending"`) — preserve `term_id`, record `move_to_pending` |
| Inspected excerpts directly contradict the proposed bilingual pair or definition | Document conflicting excerpt(s) | `pending.json` (`status: "pending"`) — cite `concept_mismatch` in `status_reason` |

---

## 4. Source & Work-Level Deduplication Protocol

1. **Source card vs `sources.json`**: A markdown/JSON card under `materials/source-cards/` and its structured entry in `materials/sources.json` describe the SAME source. Merge their metadata and excerpts into ONE entry in output `sources.json`; never count them as two sources.
2. **Alternate entrances to the same paper**: Two entries sharing the same `work_id`, normalized DOI (case-insensitive, stripped of `https://doi.org/` or `doi:`), or identical normalized title + authors/year represent ONE underlying scholarly work.
   - Retain ONE canonical `source_id` / `work_id` in output `sources.json`.
   - Store the secondary URL / original entrance ID inside `alternate_entrances: [{"original_source_id": "...", "url": "...", "note": "alternate entrance to same work"}]`.
   - Repoint all `evidence.json` records to the canonical `source_id` and valid `excerpt_id`.
   - Record `action: "deduplicate_source"` in `changes.json` (with `request_id` if triggered by `change-requests.json`).
3. **Full-text unavailability**: Never extrapolate beyond the actually read excerpt or abstract. Set `read_scope` truthfully (`"excerpt_only"`, `"abstract_and_keywords"`, `"metadata_only"`) and `read_status` (`"excerpt_read"`, `"abstract_only"`, `"access_failed"`). Explain downstream effects on affected terms in `changes.json`, `run-log.json["known_limitations"]`, and `summary.md`.

---

## 5. Mode-Specific Quick Checklists

### C01 (`mode == "audit"`)
- [ ] Every row of `existing-library.json` accounted for in output `terms.json`, `pending.json`, or a `merge` redirect in `changes.json`.
- [ ] Every justified duplicate merged with preserved surviving `term_id` and `before`/`after` trace.
- [ ] Every bilingual/concept mismatch fixed from verified quotes (or moved to `pending.json` if unresolved).
- [ ] Every unbacked old note moved to `pending.json` with `status_reason` and `move_to_pending` change record.
- [ ] `sources.json` deduplicated by `work_id`; zero double-counting of source cards.

### C02 (`mode == "build"`)
- [ ] Every concept in `brief.json` evaluated strictly against mounted `sources.json` and `source-cards/`.
- [ ] Zero fabricated terms or guesses to meet `target_term_count`; any shortfall explained honestly in `summary.md` and `run-log.json`.
- [ ] Every formal term in `terms.json` has verbatim `quote`, exact `locator`, valid `support_type`, concise `definition`, and explicit `usage_boundary`.
- [ ] Under-evidenced candidates placed in `pending.json` with clear `status_reason`.
- [ ] `changes.json` present (`{"changes": []}` for clean build); `run-log.json` states `network_used: false` and offline scope.

### C03 (`mode == "maintain"`)
- [ ] Original `existing-library.json` untouched; every old `term_id` preserved or explicitly redirected in `changes.json`.
- [ ] Every `request_id` in `change-requests.json` explicitly mapped to a `changes.json` entry (`update`, `merge`, `deduplicate_source`, `add`, `move_to_pending`, `defer_request`, `reject_request`, or `annotate_limitation`).
- [ ] Alternate entrances of the same paper unified under one `work_id` in `sources.json`.
- [ ] Boundary revisions (e.g., pore-width thresholds) verified against verbatim quotes.
- [ ] Newly requested term added to `terms.json` ONLY if evidence suffices; otherwise placed in `pending.json`.
- [ ] Impact of unavailable full text documented explicitly without inventing quotes or silently dropping entries.
