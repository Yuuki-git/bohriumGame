# BUCT-30 local multi-source reconciliation helper

The case asks to merge one conclusion from three sources while resolving wording/value differences and recording provenance. No case sources, conclusion, values, locators, runtime contract, ARM schema, or native trace were supplied. This package is therefore a reusable local validator only; it contains no case result.

`src/reconcile_sources.py` accepts three caller-supplied source records with literal claim wording, value/unit strings, short quote and locator. Exact value+unit agreement is only a merge candidate requiring human review. Numeric or unit disagreement remains an unresolved conflict and requires caller-supplied explanation. It never averages, converts, selects a preferred result, or merges automatically. `case_id` and `output_contract` pass through unchanged when supplied.

Run with `PYTHONDONTWRITEBYTECODE=1 python -u -B src/reconcile_sources.py --input <actual-local.json> [--output <new-report.json>]`. No real source, published claim, conflict finding, score, or official trace is present. Synthetic tests are not scientific data or a case answer.