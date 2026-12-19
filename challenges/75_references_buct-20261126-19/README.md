# Conservative reference-list helper

**Local package status: unverified.** The locally available guide and metadata for `buct-20261126-19` describe a task over 12 messy references, but the authoring workspace does not contain those references, a runtime `case_id`, an `output_contract`, an official ARM schema, or a native trace format. This package therefore does not produce a bibliography, claim completed deduplication, or fabricate runtime artifacts.

## What it does

`src/reproduce.py` accepts an explicitly supplied JSON wrapper and emits a **local analysis report only**. It preserves raw reference text, applies a short and explicit normalization list, classifies type only when it sees a recognized explicit code, identifies exact normalized-text duplicate candidates for human review, and separates unknown, empty, present, explicitly missing, and contradictory field states. It never merges items and never extracts DOI/volume/issue/pages from unstructured citation text.

It does **not** generate GB/T 7714 formatted output. The actual runtime output contract is unavailable, and this helper has no verified runtime-contract adapter or validated GB/T formatter. The `output_contract` value, if supplied in a caller's JSON, is copied unchanged into the local report; its presence is not treated as permission to emit a different/native output shape. Likewise, a supplied `case_id` is copied unchanged.

## Input wrapper (local proposal, not a runtime schema)

Start from `templates/input.template.json`. The `references` array may contain strings or objects. For object entries, `text` is the raw reference; `id` is an optional caller-provided identifier. Add only structured values that were actually supplied or verified:

```json
{
  "case_id": "copy the actual runtime value here only if supplied",
  "output_contract": "copy the actual runtime value here only if supplied",
  "references": [
    {
      "id": "optional source identifier",
      "text": "paste one actual reference verbatim",
      "fields": {
        "volume": "a value only if explicitly supplied/verified"
      },
      "explicitly_missing_fields": ["doi"],
      "type_code": "J"
    }
  ]
}
```

The JSON above is a **shape illustration**, not a real reference, actual case payload, or official schema. Do not insert placeholder values as evidence. Omit a field to mean unknown; use `null` or an empty string only when an empty value was actually observed; use `explicitly_missing_fields` only where the source explicitly states absence. If both a non-empty value and an explicit-missing marker are supplied, the helper reports a conflict.

`templates/reference-entry.template.json` is intentionally empty. `templates/local-analysis-output.template.json` describes only the helper's local report shape; neither template is a runtime contract.

## Precisely limited normalization

The helper retains `source_text` and creates a separate `normalized_text`. It trims leading/trailing whitespace, collapses whitespace runs to one ASCII space, and substitutes only these characters:

- `，` → `,`
- `．` → `.`
- `：` → `:`
- `；` → `;`
- `（` → `(`, `）` → `)`
- `［` → `[`, `］` → `]`

It does not use NFKC; fold case; normalize dash or quote variants; transliterate; reorder authors; infer dates or fields; or perform external lookup. Type markers are checked in the unmodified source text, and only `[J]`, `[M]`, `[C]`, `[D]`, `[N]`, `[R]`, `[S]`, `[P]`, `[EB/OL]` or an explicitly supplied matching `type_code` count as evidence. Conflicting markers stay ambiguous. Heuristics based on punctuation or journal-like appearance are deliberately absent.

Duplicate proposals require exact equality after the listed normalization. A proposal is not proof of identity: every pair is for manual review, no group is merged, and near matches are not suggested.

## Run locally

With an actual caller-provided input file:

```sh
PYTHONDONTWRITEBYTECODE=1 python -u -B src/reproduce.py path/to/actual-input.json
```

Write the local analysis to a caller-selected path with `--output path/to/local-analysis.json`. The parent directory must already exist; output creation is exclusive and refuses to overwrite an existing file or follow symlink/junction/reparse components. Do not represent that JSON as the official challenge deliverable unless the runtime contract explicitly permits it.

Run tests from this package directory:

```sh
PYTHONDONTWRITEBYTECODE=1 python -u -B -m unittest discover -s tests -v
```

All citation-like strings in tests are conspicuously synthetic and are not real references. Test results are not task results. No trace is generated because the native trace contract is unavailable.

## Package inventory

- `arm_manifest.json` is deliberately labeled **LOCAL / UNVERIFIED**, not official ARM.
- `characterization.json` records known guide/meta facts and unavailable inputs/contracts.
- `execution/run.log` records only the local synthetic test run.
- `execution/results/` is left empty until a permitted, actual-data run exists.
- There is intentionally no `trace/trace.jsonl` and no imitation of native trace format.
