# Local triple-evidence validator — `buct-20261126-16`

This is a reusable **local policy/validation helper**, not an extractor, benchmark submission, Skill, official ARM package, or platform-compatible reproduction. It does not infer relations, create triples, score the task, or emit a native agent/harness trace.

## Authoring-time status: blocked, no case

The workspace supplied for this package contains only the short task description and metadata. It contains no case-specific source text, runtime input/resource manifest, official ARM schema, or native trace specification/session. Therefore:

- No case triples or source evidence have been extracted or asserted.
- No case fixture or runtime result is included. The templates are intentionally blank and invalid until filled from an actual input.
- `characterization.json` and `arm_manifest.json` are local status/inventory notices only. The latter uses a clearly labeled local schema; it is **not** an official ARM manifest and makes no platform-compatibility claim.
- The benchmark metadata lists `trace/trace.jsonl`; that file is intentionally absent. `trace/README.md` explains why. The local helper report and `execution/run.log` are not native traces or benchmark execution records.

## Local runtime interface

`src/validate_triples.py` validates a JSON object supplied to it. The documented local wrapper fields are:

- `source_text`: the exact decoded source text used for checking.
- `triples`: a list of proposed triples with `head`, `relation`, `tail`, `evidence`, and exact source spans.
- Optional `case_id` and `output_contract`: copied unchanged into the local validation report if those keys are present. `output_contract` is opaque; the helper neither interprets nor claims to satisfy an unknown contract.

This wrapper is a local helper interface, **not** a claim about the platform's runtime schema. If a later-supplied runtime input uses different field names, map them explicitly and retain `case_id`/`output_contract`; do not silently guess or replace the real contract.

A triple has this local shape:

```json
{
  "head": "exact text at the stated source span",
  "relation": "使用",
  "tail": "exact text at the stated source span",
  "evidence": "the complete original sentence, verbatim",
  "head_span": {"start": 0, "end": 0},
  "tail_span": {"start": 0, "end": 0},
  "evidence_span": {"start": 0, "end": 0}
}
```

The blank zero offsets above are structural placeholders, not valid evidence. Offsets are zero-based, end-exclusive Python Unicode code-point indices into `source_text` exactly as decoded. No whitespace trimming, Unicode normalization, paraphrase, translation, or other repair is applied. Each span must slice to its corresponding text exactly. The relation must be one of `使用` / `属于` / `验证` / `对比`. The evidence span must slice to `evidence`, and both entity spans must lie within it.

The validator can establish substring identity and offsets, but cannot prove that the selected text is a **complete sentence**, that the normalized relation is semantically entailed, that the triples are exhaustive, or that an entity interpretation is correct. The author must select a complete original sentence and review each relation. For eventual runtime use, validate only triples actually grounded in the supplied source; do not generate them from this package's tests or templates.

## Run the local validator

Use the actual runtime input after it is supplied and explicitly adapted to the local wrapper, or create a filled local input from the template. The package makes no network or package-install calls.

```powershell
$env:PYTHONDONTWRITEBYTECODE="1"
python -u -B src/validate_triples.py --input "D:\path\to\actual-local-input.json"
```

To save a **local validation report** to a chosen path:

```powershell
python -u -B src/validate_triples.py --input "D:\path\to\actual-local-input.json" --output "D:\path\to\local-validation-report.json"
```

Exit code is `0` when the supplied local wrapper passes these mechanical checks and `2` when the input is invalid or cannot be read. A successful report means only `valid_local_input`; it is not extraction, semantic approval, benchmark completion, or official output. The helper does not overwrite package status files, produce triples, or write `trace/trace.jsonl`.

If a case source is later supplied and a local fixture/output is created, label it `nonofficial_local_fixture` and keep it distinct from any official output. No such fixture is present now.

## Blank templates

- `templates/runtime_input.template.json` shows the local wrapper with no case content.
- `templates/triple.template.json` shows the shape of one triple with empty fields and null offsets.

They are deliberately not valid runnable cases. An empty `triples` list is not evidence that the source contains no relations.

## Offline synthetic tests

Tests use clearly marked synthetic strings only. They contain no supplied case source, no benchmark answer, and no real evidence. From this directory:

```powershell
$env:PYTHONDONTWRITEBYTECODE="1"
python -u -B tests/test_validate_triples.py
```
