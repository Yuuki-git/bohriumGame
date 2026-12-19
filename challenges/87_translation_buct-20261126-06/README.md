# Local translation round-trip review helper — BUCT-06

This is a local, non-Skill package for the BUCT-06 task. The complete local guide and metadata specify only this glossary—`attention=注意力`, `token=词元`, `benchmark=基准`—and the task of translating an English passage into Chinese, translating it back into English, comparing semantic differences, and proposing corrections. They do not supply an English passage, case input, source text, or actual `output_contract`. Metadata describes scoring and expected artifact names, but this package has not fetched the rubric endpoint or used a network.

No passage, translations, semantic differences, corrections, official result, score, or native trace is invented here. The empty input template is deliberately incomplete. No `SKILL.md` is included: this is a reusable local validator/workflow helper, not a Skill and not an official ARM-compatible submission.

## Local workflow

1. Start from `templates/input.template.json`. Replace the empty text fields only with the actual supplied English source, its Chinese translation, and its English back-translation. Preserve the source string exactly; do not normalize whitespace, punctuation, or line breaks. If later supplied, copy `case_id` and the entire `output_contract` value unchanged.
2. Use the fixed glossary values exactly in the Chinese translation wherever applicable. The helper counts source glossary-term occurrences (including a simple English plural `s`) and requires at least that many literal glossary targets in the Chinese text. This is a conservative count check, not source-to-target alignment: it can flag legitimate consolidation and cannot detect every mixed synonym use. A human must check term consistency in context.
3. For each human-observed semantic difference, add one record to `review_records`. Keep `observed_difference` and `proposed_correction` as separate fields. Cite exact, non-empty spans in `source_span` and `back_translation_span`; a `chinese_translation_span` may also be supplied. Offsets are zero-based Python Unicode-code-point offsets, with `end` exclusive, and `quote` must equal the exact slice. For an omission, cite the smallest exact surrounding back-translation context and explain the omission in the observation.
4. Run the validator. It checks JSON structure, glossary occurrence counts and span/quote consistency only. It does not find, verify, rank, or adjudicate semantic differences. Empty `review_records` means only that no records were supplied; it does not establish that the translations have no differences.
5. A structurally ready report still requires human semantic review against the actual source and both translations. Do not treat local validation as satisfaction of a later-supplied runtime contract.

## Input and output

The accepted top-level input fields are shown in the blank template. `case_id` and `output_contract` are optional opaque values: if present, the report carries their complete JSON values through without rebuilding or shortening them. The source, translations, glossary, and review records are likewise preserved in the report as supplied. Review record span fields have this shape:

```json
{
  "observed_difference": "Human-authored description of the observed semantic difference",
  "proposed_correction": "Human-authored proposed correction, kept separate from the observation",
  "source_span": {"start": 0, "end": 1, "quote": "exact source slice"},
  "back_translation_span": {"start": 0, "end": 1, "quote": "exact back-translation slice"},
  "chinese_translation_span": {"start": 0, "end": 1, "quote": "optional exact Chinese slice"}
}
```

The quoted shape is a schema illustration only; its text is not a BUCT-06 passage, translation, finding, or correction.

Run from this directory (or pass absolute paths):

```sh
PYTHONDONTWRITEBYTECODE=1 python -u -B src/validate_translation.py --input templates/input.template.json
PYTHONDONTWRITEBYTECODE=1 python -u -B tests/test_validate_translation.py
```

The first command emits a JSON `blocked_incomplete_input` report for the intentionally blank template and exits non-zero. For a real local input, use its path. An optional `--output` path is create-only and must not already exist; without it, the report is written to standard output. The helper uses only the Python standard library and performs no network or Git operations.

## Status and limitations

The present case is blocked because no actual passage, case input, source text, or runtime `output_contract` is available in the local guide/meta. The official ARM compatibility and schema are unverified; the score is unknown. `execution/run.log` and `execution/results/README.md` record the blocker rather than a fabricated run. `trace/README.md` explains why no `trace.jsonl` exists. The only executable checks in this package are explicitly synthetic unit tests for helper behavior; they are not translation quality results or official case results.
