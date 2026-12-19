# Paper Data Normalizer

## Purpose and boundary

This package contains a Harbor Skill and an offline audit helper for paper-extracted records. It applies only exact configured field aliases, number-format policies, and measure-specific unit rules. It preserves each input row and value; flags review candidates; never merges, imputes, averages, guesses units, accesses the network, reads papers by itself, or adjudicates scientific disagreement. It uses the Python standard library only; no installation is needed.

This challenge version provides actual paper-extraction records, row identities, and explicit numeric/unit-region rules at runtime. Organizer-added format variants, repeated extractions, missing values, and unknown units have identities but are not original author data. Preserve the supplied origin label and source context. Do not copy any official case, answer, whiteboard, or result into this package.

## Runtime call sequence

1. Load `SKILL.md`; inspect the actual `/input/case.json`, `/input/task.md`, every relevant `/input` file, paper/materials, and actual `output_contract`. Confirm source identity, context, number rules, unit rules, permitted tools, and required output fields. Never assume a schema from a filename.
2. After inventory, write an honest partial `/app/output/result.json`; preserve `case_id` and the untouched contract, separate parse and case states, and list unresolved requirements. Work/adapters/configs go under `/app/work` only.
3. Adapt actual rows to the JSON schema below only if needed; retain the entire original record in `raw_record` when adapting. Put case-grounded mapping/conversion rules in a work-copy JSON file. Do not change this package's defaults for one case.
4. Run the helper; inspect rows, changes, duplicate events, pending review, and verification. Read source anchors against the actual paper yourself; the helper does not validate quotations or scientific semantics.
5. Write actual results and editable deliverables under `/app/output`; satisfy the real contract and include evidence, uncertainty, missing information, changes, and honest statuses.

## JSON adapter schema

The helper expects one UTF-8 JSON object containing a `records` array. Each record has a supplied string `row_id`, supplied `record_origin`, source provenance, context, optional explicit `number_format_id`, and a `fields` object with original headers.

```json
{
  "schema_version": "paper-records-v1",
  "records": [
    {
      "row_id": "input-supplied-stable-id",
      "record_origin": "paper_extraction",
      "source": {
        "source_id": "input-supplied-source-id",
        "citation": "input-supplied citation",
        "locator": {"page": 3, "table": "Table 2", "row": "4"},
        "quote": "verbatim source text or cell"
      },
      "context": {"experiment_id": "input-supplied-id", "condition": {"arm": "input-supplied-value"}},
      "number_format_id": "the-explicit-format-id",
      "fields": {"Analyte": "source value", "Endpoint": "source measure", "Value": "1.25", "Unit": "mg/L"},
      "raw_record": {"optional": "unaltered original row if fields were adapted"}
    }
  ]
}
```

`record_origin` must preserve the input's own distinction. Default labels are `paper_extraction`, `organizer_augmentation`, and `unknown`; do not present organizer variants as author data. `row_id` must not be generated from array position. Missing source/context is never treated as a wildcard; the helper lists identity limits and does not use incomplete rows for duplicate grouping.

## Rules file

Start with `rules/default_rules.json`, then create a case-specific work-copy outside this package.

- `field_aliases`: canonical field to exact source-header aliases. Defaults are examples, not universal truth. Header collisions or multiple headers mapping to one canonical field are ambiguous and require review.
- `synonym_rules`: exact `rule_id`, `field` (`entity` or `measure`), source `alias`, and `canonical` value. No fuzzy matching.
- `number_formats`: ID to explicit decimal separator and optional grouping separator. A row must name its format, or the rules must explicitly set `default_number_format_id`. Punctuation-bearing strings without a rule remain pending.
- `unit_rules`: unique `rule_id`, canonical `measure`, exact case-sensitive `source_units`, `target_unit`, decimal-string `factor`, `offset` (default zero), and optional precision/rounding policy. Formula: `target = source × factor + offset`. There are no default unit conversions; each rule must match the supplied policy and measure.
- `missing_markers`: exact marker and its interpretation. Empty strings in the default template mean only `blank_in_input`, not that the paper did not report the value.

A unit rule can align literal values; it cannot establish equivalence of sample, condition, endpoint definition, study, or experiment.

## Output interpretation

The helper emits JSON containing `parse_status` (`ok`/`partial`/`failed`), `case_status` (`completed`/`partial`/`blocked`/`failed`), row-level `records`, `changes`, `duplicate_events`, `pending_review`, `missing_information`, and a `verification` ledger with `pass`/`fail`. Each output row includes its untouched `input_record`, row ID, source/context, canonical fields, raw value/unit, normalized value/unit when safe, rule trace, and issues. `value_exact` keeps the exact decimal string beside a JSON numeric convenience value.

Readable input can still produce `case_status: partial`. Missing, ambiguous, unparseable, unconverted, and scientifically disputed values remain visible. The helper's audit is not the Harbor `result.json`: the runtime agent must separately satisfy the actual case contract, including `case_id`, exact contract fields, evidence, uncertainty, and performed checks. The helper intentionally marks source verification as not performed; it cannot establish a complete case by itself.

## Calls

Synthetic demonstration only:

```sh
PYTHONDONTWRITEBYTECODE=1 python -u -B scripts/normalize_records.py examples/synthetic_input.json --rules examples/synthetic_rules.json --output /tmp/synthetic-cleaning-audit.json
PYTHONDONTWRITEBYTECODE=1 python -u -B tests/test_normalize_records.py
```

For a live case, use actual paths under `/app/work` and case-grounded rules. The helper is offline and has no external-package dependency. Put runtime outputs outside this package.

## Limitations and maintenance

The helper accepts JSON adapters, not arbitrary spreadsheets/PDFs. Inspect source material with approved tools, then adapt without dropping original fields. The helper refuses to infer locale, parse unsupported interval/censored forms, or compare unlike units. Exact quotation, mapping semantics, scientific validity, and conflict adjudication require review against the paper. Version rule files with their source task, preserve every change, rerun synthetic tests after code changes, and run package preflight before any authorized submission.
