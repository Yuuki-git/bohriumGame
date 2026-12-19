# Local nanopublication packaging helper — BUCT-28

No experimental result, source evidence, figures, statistics, method or case runtime is available. This package validates caller-supplied claim/evidence/method records only; it does not invent a claim, calculate confidence, run statistics, or produce a nanopublication answer. Every claim must reference exact evidence/source IDs and a method, and confidence requires an explicit rationale. Statistics/figure references are checked when supplied; scientific sufficiency remains human review.

Run `PYTHONDONTWRITEBYTECODE=1 python -u -B src/validate_nanopub.py --input <actual-local.json> [--output <new-report.json>]`. Outputs are create-only with reparse rejection. Case context is preserved opaquely. No official ARM schema, case result, score or native trace is claimed; `trace.jsonl` is intentionally absent.
