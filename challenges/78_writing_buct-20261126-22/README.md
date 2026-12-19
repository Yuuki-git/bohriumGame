# Chinese-English abstract polishing helper — BUCT-22

**Local tooling only; no case rewrite performed.** The official guide requests an academic-English rewrite of a supplied Chinese-English abstract, preservation of meaning/data, a before/after comparison, and five major edit rationales. The authoring workspace contains only this task description—not the abstract itself, a case input/runtime manifest, official ARM schema, or native trace specification. No source text, revision, reasons, or score is fabricated.

## Included

- `src/reproduce.py`: mechanical validator for a caller-provided source, revision, five edit notes, and exact source spans. It does not translate or judge semantics.
- `templates/input.template.json`: blank local wrapper, not a case input.
- `tests/test_reproduce.py`: synthetic-only fixtures.
- `arm_manifest.json`/`characterization.json`: local unverified inventory and blocked status.
- `execution/run.log` and `execution/results/README.md`: authoring-time blocker notices, not case execution.
- `trace/README.md`: native trace absent; no `trace.jsonl` is fabricated.

## Local validation behavior

Use `PYTHONDONTWRITEBYTECODE=1 python -u -B src/reproduce.py --input <actual-local-json> [--output <new-report.json>]`. The helper checks nonempty source and revision text, exactly five edit-note records, nonempty rationale and a literal nonempty `source_span` present in the supplied source. It compares digit tokens, optionally verifies a caller-provided numeric preservation list, and preserves `case_id` and `output_contract` exactly if supplied. These checks cannot establish fluent English, semantic equivalence, correct grammar, or that each reason describes a real edit. Human review remains required. Output is create-only; parent directory must exist; symlink/reparse components and existing output targets are rejected.

## Current blocker

No actual abstract is supplied locally, so there is no defensible before/after text or edit ledger. Obtain the actual case text, task/runtime contract, and any allowed terminology/context before using the helper. Do not invent a sample answer or claim an official case run/score.
