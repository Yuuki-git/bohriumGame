# Reference Reconciliation Utility

Local package for the challenge `buct-20261126-20` (guide title: **参考文献｜正文引用与列表对账**). The guide asks for uncited bibliography entries, repeated in-text uses, and numbering discrepancies. The checked-in workspace contains the guide and metadata, but not the manuscript citation markers, bibliography records, runtime manifest, official ARM schema, or native trace. This package therefore contains a reusable utility and synthetic tests only; it reports no findings for the real challenge case.

## What it does

- Accepts caller-supplied, ordered marker occurrences and ordered bibliography entries, including exact source spans and optional locators.
- Preserves marker order, repeated marker occurrences, and duplicate IDs within a marker.
- Compares identifier strings literally. It does not infer matches from titles, authors, order, or meaning.
- Classifies an entry as **uncited** only when both supplied inventories are declared complete and every marker is parseable. For incomplete/truncated input it reports `not_observed_in_supplied_markers`, not `uncited`.
- Emits numbering-discrepancy **proposals for manual review** only when the declared inventories are complete and a literal citation ID is absent from the supplied bibliography. It does not guess which unused entry is the intended match and never renumbers automatically.
- Passes through the actual `case_id` and `output_contract` JSON values if those fields are present in caller input. If absent, they remain absent in the result.

The convenience parser accepts only an exact numeric square-bracket span containing one or more comma-separated integers, such as a standard compact numeric marker. It does not expand ranges, strip surrounding prose, or guess other citation styles. For any other style, provide each occurrence's exact `span` and explicit ordered `ids`.

## Input contract

Start from `templates/input.template.json` and fill it only with supplied source material. Required top-level fields:

- `inventory_status.markers` and `inventory_status.bibliography`: each must be `complete`, `partial`, or `truncated`. Use `complete` only after verifying the entire relevant source inventory.
- `markers`: ordered array with one object per actual marker occurrence. Each item requires an exact non-empty `span`; optionally supply an opaque `locator`. Supply `ids` as an ordered array when the parser grammar does not exactly cover the marker. IDs are strings or integers; repeated values are preserved.
- `bibliography`: ordered array with an exact non-empty `span`, a literal `id`, and optional `locator` for every entry.
- `case_id` and `output_contract` are optional passthrough values. Keep the caller's actual values unchanged; do not substitute this package's local metadata.

A marker with an unsupported span and no explicit `ids` is retained as unresolved and downgrades a nominally complete inventory to effective `partial`. A declared `truncated` status remains `truncated`. The helper preserves caller-supplied spans but cannot verify them against the underlying manuscript text unless that text is separately supplied; retain and review the original source locators.

## Run

From this directory, run:

```text
PYTHONDONTWRITEBYTECODE=1 python -u -B src/reconcile_references.py path/to/caller-input.json
```

JSON output goes to stdout. To save a caller-specific runtime result, pass `--output path/to/result.json`; its parent directory must already exist, and the helper refuses to overwrite any existing target or follow symlink/junction/reparse components. The tool does not create a default result, trace, or run log. It uses only the Python standard library.

Synthetic tests:

```text
PYTHONDONTWRITEBYTECODE=1 python -u -B -m unittest discover -s tests -v
```

## Result interpretation

- `marker_occurrences` and `citation_uses_in_input_order` retain the supplied order and duplicates.
- `repeated_uses` counts literal identifier mentions (including duplicate IDs in a single occurrence) and separately reports distinct marker-occurrence count.
- `uncited_entries` contains proven uncited bibliography entries only for an effective complete inventory. `uncited_candidates_not_proven` is deliberately not a finding.
- `numbering_mismatch_proposals` records only that a cited identifier is absent from a declared complete bibliography. Its unused-ID list is a review pool, not a proposed mapping. Review source context before making any correction.
- `duplicate_bibliography_ids` identifies literal duplicate bibliography identifiers without merging the underlying entries.
- If case input is partial or truncated, orphan citation identifiers are reported as unresolved rather than mismatches.

## Scope and provenance

`local_manifest.json`, `PACKAGE_STATUS.txt`, and `characterization.json` describe this local package, not an ARM runtime manifest or formal challenge execution. The challenge guide's metadata lists expected ARM artifacts, but the official ARM schema and native trace were not present. No network or Git operation was performed. No actual marker, bibliography entry, result table, mismatch, trace, or challenge score has been fabricated.
