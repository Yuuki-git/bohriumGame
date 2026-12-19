# Local interface and field mapping

This is a reusable **non-official local interface**, not an organizer-provided `output_contract`. If the runtime supplies an official contract, preserve and follow that contract instead; the local shape must not replace or modify it.

## Query plan input

`query_plan.py` accepts a UTF-8 JSON object with `research_question`, `scope`, and `sources`. Each source has `name`, `authorized` (must be true), source-specific `query`, `fields`, `filters`, `sort`, `page_limit`, and a non-empty list of `iterations`. Each iteration needs an `id`, exact `query`, and `purpose`. This planner only validates and prints the plan; it does not contact a source or promise that its syntax is accepted remotely.

## Field mapping rules

Map fields per source, not by guessing from a label. For each mapped value preserve `original_field`, `original_value`, `mapping_rule`, `source_record_id`, and response provenance (`response_sha256` or an authorized `response_locator`). Keep source year semantics and identifier types explicit. Canonical keys are suggestions: `title`, `authors`, `year`, `publication_date`, `venue`, `doi`, `identifiers`, `document_type`, `abstract`, and `language`. Missing, explicit null, empty string, and unknown are not interchangeable.

## Local merged-record shape

Each `records[]` item uses:

- `record_id`: stable local identifier; not a DOI or assertion of canonical global identity.
- `source_records[]`: source name, source record identifier, raw response hash or authorized locator, and raw record locator/field mapping context.
- `fields`: canonical field name to `{value, original_field, original_value, mapping_rule, source_name, source_record_id, response_sha256, selection_reason}`. A field may include `alternatives[]` for other source values and their provenance.
- `conflicts[]`: field, all competing values and provenance, selected value or null, and resolution state/reason. Keep unresolved conflict records.
- `identity`: DOI normalization notes, candidate match keys and decision. Only normalized exact DOI equality may be auto-classified as an exact DOI match; title/author/year resemblance is `manual_review`, never an automatic merge.
- `screening`: decision, criteria, evidence locator, and uncertainty; omit or mark unknown when no evidence supports screening.

Top-level local interface keys: `case_id`, `contract_disclosure`, `parse_status`, `case_status`, `scope`, `source_runs`, `records`, and `missing_information`. `contract_disclosure` must say `official` only when an actual official contract was read; this local package expects the non-official label `non_official_local_interface` when absent. Each source run records source, authorization basis, exact query/filters/iteration/page information, timestamp or snapshot version, status, response hash/locator, result count if actually observed, and failures/limits.

## Example (shape only; not case data)

The following is a structural fragment with no purported source or paper record:

```json
{
  "case_id": "<input case_id or explicitly unavailable>",
  "contract_disclosure": "non_official_local_interface",
  "parse_status": "partial",
  "case_status": "blocked",
  "scope": {"research_question": "<from input>", "sources": []},
  "source_runs": [],
  "records": [],
  "missing_information": ["<actual missing input or authorization>"]
}
```

## Commands

From the package root, use `PYTHONDONTWRITEBYTECODE=1 python -u -B scripts/query_plan.py PLAN.json` to validate/render a plan and `PYTHONDONTWRITEBYTECODE=1 python -u -B scripts/check_contract.py MERGED.json` to check the local merged-record evidence contract. They use only Python's standard library and perform no network requests. Example/test fixtures must be identified as synthetic, not official data or expected results.
