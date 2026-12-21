---
name: scientific-bilingual-terminology
description: "Build, audit, and maintain evidence-linked Chinese-English scientific terminology libraries from supplied offline or declared literature materials (covering porous-material gas adsorption and pore-structure characterization as well as any frozen scientific domain task following writing25-input@1.0). Trigger for auditing existing bilingual term tables (audit/C01), building new term libraries from source cards and excerpts (build/C02), and executing tracked change requests with stable IDs and source deduplication (maintain/C03). Not for open-web literature discovery in offline cases, unverified machine translation, general manuscript polishing, or fabricating quotes or entries to meet a count target."
---

# Scientific Bilingual Terminology Library Skill

Build, audit, and maintain reproducible Chinese-English scientific terminology libraries with traceable verbatim literature evidence, stable term IDs, work-level source deduplication, and explicit change histories.

This Skill executes strictly within the `domain`, `subfield`, `scope`, `mode`, and `network_policy` declared in the case `input.json` (supporting the reference domain **材料科学 / 多孔材料的气体吸附与孔结构表征** as well as any frozen domain-or-general task using `writing25-input@1.0`).

## Core Epistemic Rules

1. **Evidence before inclusion**: Formal terms in `terms.json` MUST carry `status: "collected"` and non-empty `evidence_ids` backed by verbatim short `quote`s and exact `locator`s from `sources.json` / `source-cards/`. Unbacked or disputed items go to `pending.json` (`status: "pending"`) with a concrete `status_reason`. Never invent quotes or pad entries to hit `target_term_count`; fewer than target with an explicit explanation is valid.
2. **Keyword occurrence != definition**: A passing mention in a title or keyword list is `support_type: "term_usage"` only, never `definition` or `bilingual_mapping`.
3. **One logical work per `work_id`**: `sources.json` and `source-cards/*` are dual views of the same sources — never count them twice. Alternate URLs or entrances to the same paper share one `work_id` and consolidate into one canonical work record.
4. **Four distinct epistemic states**: Keep `missing` (not supplied), `unread` (present but not inspected), `access_failed` (full text unavailable/failed), and `concept_mismatch` (read evidence disproves equivalence) strictly separate.
5. **`collected` != academically verified**: `status: "collected"` means compiler inclusion only. Structural validation is not peer review; keep optional `review_status` separate (`not_reviewed`) and never mark `verified` without recorded human review.

## Budget & Execution Discipline

- **Offline enforcement**: When `network_policy == "offline_materials_only"` (or `run_profile.network == false`), make zero network calls, set `"network_used": false` in `run-log.json`, and never claim live literature search.
- **Immutability & raw snapshot**: Never overwrite mounted inputs. Write deliverables to `<output_dir>` (relative to `input.json` unless overridden by runtime instructions) and save an unmodified copy of the initial automated 7 files under `<output_dir>/raw/` before any post-hoc revision.
- **Step/time pacing**: Within a 40-step / 20-minute (or 900s Harbor) window, run inventory in 1 call, read mounted materials in compact batches, persist valid 7-file deliverables + `raw/` by ~60% budget, then run deterministic verification and iterate.
- **Zero bytecode**: Run scripts with `PYTHONDONTWRITEBYTECODE=1 python3 -B` (path: `/skills/weekly-skill/scripts/` in Harbor or `<skill_dir>/scripts/` locally).

## Workflow

### Step 1 — Read Runtime Contract & Inventory Mounted Materials

1. Read `/input/case.json` (if mounted), the case `input.json`, sibling `task.md`, and the common docs referenced by `input.json` (`instructions`, `output_requirements`). If an explicit `output_contract` JSON object is supplied, preserve it verbatim in `/app/output/result.json`.
2. Run the read-only inventory helper:
   ```sh
   PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/inventory_case.py <path/to/input.json>
   ```
   It resolves all paths relative to `input.json` (`materials/sources.json`, `materials/source-cards/*`, `materials/existing-library.json`, `materials/existing-evidence.json`, `materials/brief.json`, `materials/change-requests.json`, `materials/provenance.json`), computes exact SHA-256 hashes, flags `present` vs `missing`, extracts existing `term_id`s / `request_id`s, detects `access_limited_sources`, and surfaces `duplicate_work_clusters` (`work_id`, normalized DOI, normalized title).
3. Read EVERY present material file before making terminology decisions. Consult `references/output-schemas.md` for exact field contracts and `references/audit-maintain-checklist.md` for merge and concept-alignment rules.

### Step 2 — Mode-Specific Execution

Dispatch on `input.json["mode"]`:

- **`mode == "audit"` (C01 — Audit an existing table)**:
  1. Treat `existing-library.json` as immutable baseline and inspect EVERY row against `existing-evidence.json`, `sources.json`, `provenance.json`, and `source-cards/*`.
  2. Verify `zh`/`en` concept equivalence, `definition`, `usage_boundary`, `aliases`, and verbatim quote + locator backing.
  3. Merge justified duplicates (same concept: singular/plural, abbreviation, variant wording) while keeping ONE surviving stable `term_id`, folding alternate forms into `aliases`, and logging `action: "merge"` with `merged_into_term_id`, `before`, and `after` in `changes.json`. Never merge distinct physical quantities or pore-width regimes.
  4. Correct verified concept/expression mismatches with `action: "update"` (`before`/`after`) in `changes.json`; route unbacked old notes or unresolved conflicts to `pending.json` (`status: "pending"`) with original `term_id`, exact `status_reason`, and `action: "move_to_pending"`. Never fabricate quotes or silently delete rows.

- **`mode == "build"` (C02 — Build a new table offline)**:
  1. Extract candidates strictly from `brief.json`, `sources.json`, and `source-cards/*` (do not treat topic labels as verified answers or pad to hit `target_term_count`).
  2. Consolidate sources by `work_id` first with truthful `read_scope` and `read_status`.
  3. For each substantiated concept in `scope`: set canonical `zh`/`en`, `subfield`, concise `definition`, explicit `usage_boundary` (thresholds, assumptions, exclusions), `aliases`, and verbatim short `quote` + `locator` in `evidence.json` with accurate `support_type` (`term_usage` / `definition` / `bilingual_mapping`).
  4. Route under-evidenced or keyword-only candidates to `pending.json` with exact `status_reason`. Keep `changes.json` as `{"changes": []}` for a clean fresh build.

- **`mode == "maintain"` (C03 — Maintain from change requests)**:
  1. Preserve the original table and EVERY stable `term_id`; never reuse a retired ID or silently drop a row.
  2. Process EVERY entry in `change-requests.json` and log a matching `request_id` record in `changes.json` (`action`, `target_term_id`, `merged_into_term_id` if merged, `before`, `after`, `reason`, `evidence_ids`, `actor`).
  3. Execute the six core maintenance patterns strictly on supplied evidence:
     - **Bilingual/concept verification** (e.g., pore volume / 孔容): confirm or fix mapping from quotes; log `before`/`after`.
     - **Duplicate word-form merge**: keep one canonical `term_id`, add variant to `aliases`, log `merge` redirect.
     - **Same paper via alternate entrances**: unify under ONE `work_id` in `sources.json`, list alternate URL/ID in `alternate_entrances`, repoint `evidence.json`, log `deduplicate_source`.
     - **Usage-boundary check** (e.g., pore-width boundaries): verify exact numeric thresholds and conditions from quotes; update `usage_boundary` with `before`/`after`.
     - **New-term request** (e.g., hysteresis loop / 回滞环): add to `terms.json` ONLY if read excerpts substantiate meaning, boundary, and bilingual pair; otherwise place in `pending.json` and log `move_to_pending` / `defer_request`.
     - **Unavailable full text**: set truthful `read_scope`/`read_status` (`excerpt_only`, `abstract_only`, `access_failed`), document impact in `changes.json`, `run-log.json`, and `summary.md`; never invent quotes.

### Step 3 — Write the Exact 7-File Output Contract & Raw Snapshot

Emit all 7 UTF-8 files to `<output_dir>` conforming 100% to `references/output-schemas.md`:

| File | Required Top-Level & Core Fields |
|---|---|
| `terms.json` | `library_version`, `terms[]`: `term_id`, `zh`, `en`, `subfield`, `definition`, `usage_boundary`, `aliases`, `evidence_ids` (non-empty), `status` (`"collected"`), `status_reason` (optional separate `review_status`) |
| `pending.json` | `terms[]`: same 10 fields, `status: "pending"`, explicit `status_reason` (`[]` still required when empty) |
| `sources.json` | `sources[]`: `source_id`, `work_id`, `title`, `authors`, `year`, `identifier`, `language`, `url`, `read_scope`, `read_status`, `excerpts[{excerpt_id, quote, locator}]` (1 canonical work per `work_id`; optional `alternate_entrances`) |
| `evidence.json` | `evidence[]`: `evidence_id`, `term_id`, `source_id`, `excerpt_id`, `quote` (verbatim short excerpt, NOT paraphrase), `locator`, `support_type` (`term_usage` \| `definition` \| `bilingual_mapping`), `concept_note` |
| `changes.json` | `changes[]`: `change_id`, `action`, `target_term_id`, optional `merged_into_term_id`/`request_id`, `before`, `after`, `reason`, `evidence_ids`, `actor` (`"agent"`/`"human"`); `[]` allowed for `build` |
| `run-log.json` | `mode`, `model`, `tools`, `network_used`, `started_at`, `finished_at`, `human_revisions`, `known_limitations`, `parse_status`, `case_status` |
| `summary.md` | Completion status, collected vs pending counts, distinct `work_id` count, key revisions, unresolved/missing items & access limits |

Copy the initial automated 7 files unchanged into `<output_dir>/raw/`. If the runtime expects `/app/output/result.json`, emit it with verbatim `output_contract` (if supplied), distinct `parse_status` and `case_status`, output paths, and zero placeholder leaks.

### Step 4 — Deterministic Verification

Run the validator and fix EVERY error until `"ok": true`:

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_terminology.py <output_dir> --input-json <path/to/input.json>
```

Add `--result-json /app/output/result.json` when emitting a runtime result bridge. Re-sync `<output_dir>/raw/` after automated repairs.

## Validation

- [ ] All 7 deliverables exist in `<output_dir>` and `<output_dir>/raw/`, decode as UTF-8, and match `references/output-schemas.md` field names verbatim.
- [ ] Every `terms.json` row has `status == "collected"` and non-empty resolvable `evidence_ids`; every `pending.json` row has `status == "pending"` and a non-empty `status_reason`.
- [ ] Every `evidence.json` record resolves to valid `(term_id, source_id, excerpt_id)`, has `support_type` in `{"term_usage", "definition", "bilingual_mapping"}`, and its `quote` verbatim-matches the referenced excerpt in `sources.json`.
- [ ] Each `work_id` / DOI represents one canonical work in `sources.json` (no source-card or alternate-entrance double counting).
- [ ] In `audit`/`maintain`, every old `term_id` survives or has a `changes.json` `before`/`after` redirect, and every `request_id` in `change-requests.json` is explicitly recorded.
- [ ] `run-log.json` matches `input.json["mode"]`, obeys `network_policy` (`network_used: false` offline), distinguishes `collected` from human verification, and separates `parse_status` from `case_status` with zero placeholder leaks.

## Failure Modes & 900s Degradation Order

| Symptom | Action |
|---|---|
| Referenced input file absent | Classify as `missing` in `run-log.json` & `summary.md`; never fabricate substitute data. |
| Source card + `sources.json` or dual URLs for same paper | Unify under one canonical `work_id`, store secondary URL in `alternate_entrances`, repoint `evidence.json`, log `deduplicate_source`. |
| Keyword-only / abstract-only mention | Record exact `read_scope`, tag `support_type: "term_usage"`, place in `pending.json` if definition/mapping unsupported. |
| Unbacked legacy note in `existing-library.json` | Preserve `term_id`, move to `pending.json`, log `move_to_pending` (`before`/`after`); never delete silently or invent a quote. |
| New-term request lacks full text (`access_failed`) | Keep out of `terms.json`, add to `pending.json` with exact gap, log `defer_request`/`move_to_pending`, document full-text impact. |
| Validator flags quote mismatch | Copy exact verbatim substring from `sources.json` excerpt into `evidence.json["quote"]`; move explanation to `concept_note`. |
| Validator flags missing old `term_id` or `request_id` | Restore to `pending.json` or add explicit `merge`/`defer_request`/`reject_request` record in `changes.json`. |

### 3-Tier Degradation Order (900s / 40-Step Budget)

1. **Tier 1 — Full pass (<= 60% budget)**: Run `inventory_case.py`, inspect all mounted sources/cards, resolve all terms and requests, emit all 7 files + `raw/`, pass `validate_terminology.py` with `0` errors.
2. **Tier 2 — Tight budget / partial access (60%–85%)**: Commit verified terms to `terms.json`; place remaining/unread candidates in `pending.json` with exact `status_reason` (`unread` vs `access_failed` vs `missing`); log all handled + deferred requests in `changes.json`; pass validator.
3. **Tier 3 — Emergency checkpoint (> 85% or critical missing inputs)**: Emit all 7 valid files + `raw/` immediately with truthful `case_status` (`"partial"` or `"blocked_missing_materials"`), explicit `known_limitations`, and passing structural validation.
