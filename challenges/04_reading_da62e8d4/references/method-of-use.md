# Method of use and limits

## Intended use

Use the Skill when the actual task supplies two candidate numerical methods and asks for an auditable comparison against paper-grounded metrics. It is designed to prevent common provenance errors: treating code defaults as paper settings, treating a successful command as scientific reproduction, choosing tolerances after seeing outputs, and hiding missing original materials.

## Run sequence

1. Read actual case/task/output contract and all supplied inputs. Record the exact two candidates and requested target metrics.
2. Resolve paper/supplement identifiers, source repository commit or supplied artifact hash, dataset and split, dependency declarations, installed versions, and execution environment. Mark absent material.
3. Extract candidate parameters and classify each as paper-explicit, code-inferred, participant-set, unavailable, or conflict.
4. Define comparison units, evaluation split, statistic, and per-metric tolerance before either run; preserve a timestamped/hashable record and rationale.
5. Inspect and execute the supplied candidate commands separately under documented settings. Preserve the raw outputs and errors. Do not silently patch code or alter dependencies.
6. Compare only comparable metrics; use the helper for scalar arithmetic only. Document evidence-backed causes or mark the cause unresolved.
7. Return a contract-conforming result with source anchors, statuses, missing items, scoped grade, and explicit boundaries.

## Dependencies, files, and versions

The included comparator and its tests require Python's standard library only; there is no third-party package dependency for this helper. Python is used from the environment supplied to the runtime. The helper does not invoke or install candidate dependencies. Candidate dependencies must be derived from actual case materials and reported as declared versus actually installed; never state that a dependency version is present without observing it. No network access is needed by the helper.

The template is plain YAML text for humans/agents; no YAML parser is required. It intentionally contains nulls and empty slots. Fill it only in the case work area from actual evidence; do not submit it as a completed case report.

## Validation and failure handling

Run only synthetic checks included with this package:

```text
PYTHONDONTWRITEBYTECODE=1 python -u -B tests/test_compare_metrics.py
```

To compare a real case, first prepare the helper's documented input from actual frozen tolerances, paper-anchored reference values, and measured values, then run:

```text
PYTHONDONTWRITEBYTECODE=1 python -u -B scripts/compare_metrics.py <case-comparison.json>
```

The comparison input is case-specific working data and must not be placed in this Skill package. A missing or invalid input should remain `not_assessable`; do not fabricate a reference or tolerance to satisfy the script. Script success means only that the JSON passed structural checks and the arithmetic completed.

## Boundaries

This package does not embed candidate algorithms, paper data, fixed-case answers, hidden tests, a whiteboard, or official platform outputs. It is not a benchmark runner, package manager, source verifier, or proof of the truth of caller-supplied anchors. An organizer-provided synthetic experiment must be labeled as such and cannot establish author-code execution, a physical result, original-data validation, or full PMLB coverage. The runtime case and original sources, not this template, determine the facts.
