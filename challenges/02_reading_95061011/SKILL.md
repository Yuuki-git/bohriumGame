---
name: evidence-aligned-paper-comparison
description: >-
  Deterministic multi-paper comparison and evidence synthesis workflow for two or
  more supplied research papers (PDF, Markdown, TXT, JSON, XML, HTML, CSV). Use
  when an Agent must inventory a corpus, align shared fields with exact
  source_document_id and paragraph_id provenance, gate comparability across task,
  metric, units, material, pollutant, and budget, preserve conflicts without false
  consensus, and pass strict output_contract verification. Not for single-paper
  reading requests, external web/literature search when papers are not supplied,
  abstract-only claims, or pooling unlike datasets, materials, pollutants, or dyes.
---

# Evidence-Aligned Paper Comparison

## Runtime & Budget Discipline

Operate strictly on the mounted runtime inputs under `/input`; never assume paper content from filenames, domain labels, or package examples, and never fabricate missing data or benchmark scores.

- **Paths & bytecode:** Read inputs from `/input`; write intermediate extraction and audit artifacts to `/app/work`; write final deliverables (`/app/output/result.json` plus any requested editable Markdown/table artifact) only under `/app/output`. Always invoke bundled scripts with `PYTHONDONTWRITEBYTECODE=1 python3 -B`.
- **Budget:** Execution is bounded by **64 model requests, 900 seconds, and 16,384 tokens/response**. Run deterministic scripts on turn 1 and the final turn to eliminate manual inventory drift, truncation, and schema rework. Save an honest draft `/app/output/result.json` before polishing narrative prose.
- **Literal `output_contract` compliance:** Copy `case_id` verbatim from `/input/case.json` (or workorder). Match every required key, nested type, and enum in `output_contract`; never inject disallowed extra keys when `additionalProperties: false`, never emit placeholders (`TBD`, `TODO`, `<...>`, `...`), and never substitute `0` or blank strings for missing values.
- **Separate statuses:** Track corpus readability (`parse_status`: `ok` | `partial` | `failed`) independently from task completion (`case_status`: `completed` | `partial` | `blocked` | `failed`). Never claim `parse_status: "ok"` if any corpus file failed or parsed partially, and never claim `case_status: "completed"` when fewer than two readable papers remain for a multi-paper comparison.

## Workflow

### Step 1: Deterministic Corpus Ingestion & Contract Inventory

Immediately run the bundled ingestion script before reading individual papers:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/ingest_papers.py \
  --input-dir /input --work-dir /app/work
```

Inspect `/app/work/corpus_manifest.json` together with `/input/case.json`, `/input/task.md`, and `/input/comparison-workorder.json` (if present):

1. Confirm `case_id`, `output_contract_summary`, workorder research question, requested fields, and any declared exclusions or `environment_tools`.
2. Review every assigned paper `P01..PNN` with its exact `source_document_id`, `rel_path`, `parse_status`, `paragraph_id_source` (`native` vs `derived`), `section_headings`, `table_and_figure_captions`, and `quantitative_snippets`.
3. Check `duplicate_candidates` (exact SHA-256, matching DOI, or near-identical title): never double-count duplicate versions or preprint/published pairs as independent studies; either deduplicate with explicit justification or compare versions explicitly.
4. For any `parse_status` of `partial` or `failed` (e.g., scanned/image-only or corrupt PDF), inspect available tools in `/input/environment/resources.yaml` before attempting OCR/rendering; if unrecoverable, keep the document visible in the manifest and mark affected fields `not_extractable`.

### Step 2: Shared Schema & Independent Per-Paper Extraction

Load `references/field-dictionary.md` to fix one operational definition per shared column before comparing across papers (add workorder-specific fields once for all papers). Read each paper's full extracted file `/app/work/extracted/<paper_id>_*.txt` independently before cross-paper reconciliation:

- **One paper per value:** Every cell must come directly from that paper's own text/tables, never from another paper's citation or expectation. Prefer Methods, Results, and full tables over abstracts; label abstract-only evidence explicitly.
- **Exact provenance:** Record exact `source_document_id` (and `paper_id`), `paragraph_id` (preserve source-native IDs verbatim; if derived, keep `derived:...` and mark as derived), plus page/section/table/figure `locator` and a concise verification `evidence_note`.
- **Raw and normalized values coexist:** Always retain `reported_value` and `reported_unit` verbatim; place any unit conversion in separate `normalized_value`, `normalized_unit`, and `normalization_note` fields showing the conversion rule.
- **Explicit missingness:** Distinguish `reported`, `not_reported`, `not_extractable`, `not_applicable`, `ambiguous`, and `conflicting`. Never backfill `0`, blank, or an assumed condition.

### Step 3: Mandatory Comparability Gate (Before Quantitative Synthesis)

Before computing any cross-paper delta, ranking, or pooled summary, construct a pairwise (or explicitly stratified subgroup) comparability ledger covering every candidate paper pair. Assess all six mandatory v2 dimensions—**`task`, `metric`, `units`, `material`, `pollutant`, and `budget`**—plus `dataset_or_sample`, `version_or_split`, `method_or_baseline`, `conditions`, and `time_horizon` when relevant:

- Assign each dimension one of `comparable`, `partially_comparable`, `non_comparable`, `unreported`, or `uncertain`, citing both papers' actual values, `source_document_id`, and `paragraph_id`.
- State the operational meaning of `budget` (compute, wall-clock time, cost, reagent/catalyst dose, or workorder definition); record ambiguity instead of guessing.
- **Hard non-pooling rule:** Never pool or directly subtract results across unlike datasets, materials, pollutants, dyes, endpoints, or incompatible physical unit dimensions (e.g., `%` vs `mg/L`, `mg/g` vs `min^-1`, `USD` vs `GPU-hours`) without a documented, physically valid conversion. Retain all noncomparable and unreported studies visibly in the descriptive matrix.
- **Quantitative pooling gate:** Only compute a pooled estimate if explicitly requested, all central comparability dimensions pass, and compatible effect estimates plus uncertainty/sample-size inputs are reported; otherwise provide a stratified or narrative synthesis and state why pooling was withheld.

### Step 4: Cross-Paper Conflict Attribution & Bounded Synthesis

Synthesize findings strictly within verified comparable subsets without forcing false consensus:

1. Classify each compared claim as `consistent`, `partly_consistent`, `conflicting`, `not_comparable`, or `insufficient_evidence`, keeping effect direction distinct from magnitude and statistical significance (`p >= 0.05` is not proof of zero effect).
2. Preserve disagreements explicitly: cite anchored evidence for every side and attribute differences to documented dimensions (`task/outcome`, `material/pollutant`, `dataset/split`, `method/baseline`, `conditions`, `metric/unit`, `budget`, `reporting_location`, or `unresolved`). Label any untested mechanistic explanation as a `hypothesis`.
3. If an individual paper contradicts itself across abstract, prose, and tables, retain both locators and flag `conflicting` rather than silently choosing one.
4. Structure the synthesis into: (a) comparable-subset findings with exact denominators and contributing paper IDs, (b) conditional differences and attributed causes, (c) retained noncomparables and evidence gaps, and (d) a bounded conclusion that does not generalize beyond the supplied corpus.

### Step 5: Assemble Deliverables & Run Strict Deterministic Audit

Write contract-compliant `/app/output/result.json` (plus any workorder-requested Markdown/table deliverable under `/app/output`), then immediately audit it:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_synthesis.py \
  --manifest /app/work/corpus_manifest.json \
  --result /app/output/result.json --strict
```

Resolve every reported error (exit code `1` under `--strict`) and review every warning before finalizing. Re-run `audit_synthesis.py --strict` after any edit until `ok: true` with `error_count: 0`, and embed the audit verification ledger in `result.json` when permitted by `output_contract`.

## Validation

A run is complete only when `audit_synthesis.py --strict` returns `"ok": true` and all checks pass (or honest limitations are disclosed under `partial`/`blocked` status):

1. **Contract & ID integrity (`json_valid`, `case_id_match`, `output_contract_compliance`):** Valid UTF-8 JSON object, exact `case_id`, all required keys/types/enums satisfied, zero prohibited extra keys.
2. **Zero template leakage (`placeholder_audit`):** No `TBD`, `TODO:`, `FIXME:`, `{{...}}`, `<case_id>`, `...`, or unfilled template slots anywhere in `result.json`.
3. **Complete paper coverage (`paper_coverage`):** Every readable paper (`P01..PNN`) in `corpus_manifest.json` appears in the matrix/synthesis or an explicit exclusion entry; unreadable papers and `duplicate_candidates` are disclosed.
4. **Source provenance (`locator_traceability`):** Zero fabricated paper IDs or fabricated native/derived `paragraph_id`s; every reported factual/quantitative cell carries a paper ID and non-empty locator.
5. **Comparability & unit integrity (`comparability_and_units`):** No pooled estimate combines a `non_comparable` pair; no direct numeric comparison mixes incompatible unit dimensions without an explicit conversion note; v2 dimensions (`task`, `metric`, `units`, `material`, `pollutant`, `budget`) are assessed.
6. **Missingness, conflict & status honesty (`status_consistency`):** `not_reported`/`not_extractable`/`not_applicable` are never zero-filled; conflicts include evidence-backed attribution; `parse_status` and `case_status` accurately reflect manifest readability.

## Failure Modes & 900s Degradation Order

| Symptom | Root Cause | Action |
|---|---|---|
| Corrupt, empty, or scanned PDF (`parse_status: failed/partial`) | Missing text layer or broken PDF stream | Check `environment_tools` for OCR/rendering; otherwise keep paper in manifest, mark affected cells `not_extractable`, and set `parse_status` to `partial`/`failed` honestly. |
| Missing workorder or `< 2` readable papers | Incomplete mount or unreadable files | Do not synthesize from memory or treat 1 paper as multi-paper completion; emit contract-valid `partial`/`blocked` result naming the missing/unreadable files. |
| Duplicate or multi-version paper flagged | Matching SHA-256, DOI, or title in `duplicate_candidates` | Never count twice as independent evidence; exclude exact duplicate with reason or log version differences explicitly. |
| Identical metric label, different definition or unit | Incompatible endpoint, formula, or physical unit | Keep raw values/units separate, mark `metric`/`units` noncomparable or record explicit valid conversion, and block pooling. |
| Unresolved conflict across papers | Unreported confounder or missing protocol detail | Retain both anchored values, classify `conflicting` with attribution `unresolved`, and list the missing comparison dimensions. |
| `audit_synthesis.py --strict` fails | Omitted paper, fabricated ID, missing locator, or contract drift | Inspect `errors[]` JSON paths, patch `/app/output/result.json` from `/app/work/extracted/*.txt`, and re-run `--strict` until `ok: true`. |

**900s / 64-Request Degradation Ladder** (trigger when remaining budget drops below ~180s or ~10 requests):
1. **Priority 1 (Mandatory Floor):** Preserve valid `/app/output/result.json` matching `case_id`, `output_contract`, full `input_manifest`, honest `parse_status`/`case_status`, and passing `audit_synthesis.py --strict`.
2. **Priority 2 (Core Evidence):** Complete common-field extraction with exact `source_document_id`/`paragraph_id` anchors and the six-dimension comparability ledger (`task`, `metric`, `units`, `material`, `pollutant`, `budget`).
3. **Priority 3 (Bounded Synthesis):** Write concise comparable-subset synthesis, conflict attribution, retained noncomparables, and explicit gaps; cut repetitive prose first—never strip provenance, fabricate values, or skip `--strict` audit.

## Reusable Resources

- `scripts/ingest_papers.py`: Deterministic recursive corpus inventory, multi-format extraction (MD/TXT/JSON/XML/HTML/CSV + PDF fallback chain), `P01..PNN` & native/derived `paragraph_id` indexing, duplicate detection, and `corpus_manifest.json` generation.
- `scripts/audit_synthesis.py`: Deterministic `--strict` auditor for `output_contract`, placeholders, paper coverage, locator/ID validity, comparability/unit guards, missingness/conflict honesty, and status consistency.
- `references/field-dictionary.md`: Shared column definitions, missingness tokens, pairwise comparability statuses, unit-dimension boundaries, and claim relation labels.
- `references/minimal-example.md`: End-to-end CLI invocation sequence and content-free schematic output outline.
