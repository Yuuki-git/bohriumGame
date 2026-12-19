# Submission — Reproducible systematic screening

## Scope

This package supports a bounded, reproducible literature retrieval record and title/abstract screening workflow. It covers the actual finite sources and source responses supplied or explicitly authorized for a run; it does not claim global recall, exhaustive coverage, or a complete live search. It preserves source occurrences, conservatively identifies deduplication candidates, records versioned criteria and independent reviewer decisions, requires human adjudication for conflicts, and reconciles stage counts with an append-only audit trail.

The review endpoint is title/abstract screening. Full-text quality appraisal, risk-of-bias assessment, data extraction, statistical analysis, evidence synthesis, and manuscript writing are out of scope. A record passed forward at this stage is not a final included study. No reviewer identity, decision, adjudication, source response, search execution, case answer, or result is fabricated. The package makes no network request.

## Runtime safeguards

At runtime, read `/input/case.json`, `/input/task.md`, and every actual item under `/input`; inspect the complete official `output_contract` and preserve its exact `case_id`. Keep working copies, protocol versions, ledgers, and audit artifacts under `/app/work`; preserve input artifacts. Write an early `/app/output/result.json` partial only after the full contract is known and only if that partial is contract-valid. Finalize the result only in the official structure. If a truthful partial cannot satisfy the contract, retain it in `/app/work` and report the blocker through an allowed channel.

The protocol, query log, source-record ledger, screening decisions, adjudication log, stage counts, and audit events are blank work templates, not case evidence or output schemas. The fixtures in tests are explicitly synthetic and must never be copied into a runtime result.

## Files and local validation

- `SKILL.md` defines the method, boundaries, paths, review independence, human-only adjudication, versioning, and count identities.
- `templates/` contains blank protocol, query, record, screening, adjudication, count, and JSON-Lines-text audit-ledger scaffolds.
- `scripts/ledger_tool.py` provides local package-template preflight, non-merging exact-identifier / strict title-author-year candidate suggestions, and count-identity checks; unknowns remain unknown. It uses only the Python standard library and makes no network requests. It does not validate a completed screening bundle, evidence excerpts, adjudications, or a populated audit event chain.
- `tests/` contains synthetic-only tests of those helpers; it does not run a search, adjudicate a real record, inspect a case packet, or assess review quality.

Run from this package directory:

```text
PYTHONDONTWRITEBYTECODE=1 python -u -B -m unittest discover -s tests -v
PYTHONDONTWRITEBYTECODE=1 python -u -B scripts/ledger_tool.py preflight
```

These local checks establish only that the package files and specified utility behavior pass the included checks. They do not establish source coverage, eligibility correctness, reviewer blinding, human adjudication, a valid case-specific output, platform-harness success, screening quality, or any benchmark/score improvement. No live search or case-specific run was performed; no commit or push was made.
