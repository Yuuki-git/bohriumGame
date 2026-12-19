# Local nanopublication evidence-gap helper — BUCT-29

No nanopublication draft, claims, sources, statistics, figures or case runtime is supplied. This package mechanically checks caller-provided claim/evidence links, missing statistics/figure links, and minimum-experiment proposal fields. It cannot judge scientific sufficiency and never claims an experiment was performed. Proposals remain proposals and must include rationale/design.

Run `PYTHONDONTWRITEBYTECODE=1 python -u -B src/review_gaps.py --input <actual-local.json> [--output <new-report.json>]`. Outputs are create-only; no official ARM/native trace or case result exists.
