# Sentence-splitting evidence helper — BUCT-23

**Local tooling only; no case rewrite performed.** The guide requests splitting a supplied four-clause long sentence into 3–4 short academic sentences, adding logical connectors, and explaining the split. No source sentence, case input, runtime contract, official ARM schema, or native trace specification was supplied in this workspace. No source, revision, or rationale is fabricated.

## Included

- `src/reproduce.py` mechanically validates a caller-provided source sentence, 3–4 revised sentence strings, a four-clause map, connective rationale, exact source spans, and numeric-token preservation. It does not split or rewrite text.
- `templates/input.template.json` is blank; tests use explicitly synthetic strings only.
- `arm_manifest.json` and `characterization.json` are local unverified no-case notices.
- `execution/run.log` is an authoring-time blocker notice; results and native trace are absent, with explanatory READMEs.

## Run

```text
PYTHONDONTWRITEBYTECODE=1 python -u -B src/reproduce.py --input <actual-local-input.json>
```

The optional `--output` path must be new and its parent directory must exist. The helper rejects overwrite and reparse-point paths. Its report only checks mechanical structure; a human must judge the logical connectors, clause coverage, academic tone, and preserved meaning.

A real task run requires the supplied source text and full runtime `output_contract`. Until then, this package is a reusable validator, not an answer or official benchmark result.
