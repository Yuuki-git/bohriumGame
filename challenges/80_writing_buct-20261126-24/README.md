# Grammar-review evidence helper — BUCT-24

**Local tooling only; no case proofreading performed.** The task asks to review a supplied ~200-word mixed Methods/Results paragraph for tense, subject–verb agreement, singular/plural, and article errors, then list each correction with its basis. The authoring workspace contains only the task description, not the paragraph, case input, runtime contract, official ARM schema, or native trace specification. No paragraph, correction, or rationale is invented.

## Included

- `src/reproduce.py` validates caller-provided source text, corrected text, categorized edit records, exact source spans, and numeric-token preservation. It does not auto-detect or fix grammar.
- `templates/input.template.json` is empty; tests use synthetic-only grammar examples.
- `arm_manifest.json` and `characterization.json` are local no-case notices.
- `execution/run.log` and `execution/results/README.md` are authoring-time blockers, not case outputs.
- `trace/README.md` explains why no native trace file is present.

## Validation limits

Passing checks establish only that edit records cite literal source spans, use an allowed correction category, provide a reason, and do not omit detected number-like tokens. They cannot establish that the grammar correction is right, that all errors were found, or that meaning is preserved. Human academic-language review is required. The helper preserves actual `case_id` and `output_contract` values when supplied, without interpreting the contract.

Run with `PYTHONDONTWRITEBYTECODE=1 python -u -B src/reproduce.py --input <actual-local-input.json>`. Optional report output must be a new path under an existing parent. No network, package install, or official runtime is used.