# Submission — Reproducible research-code run

## Good task

Research analysis often fails between “code was generated” and “the reported result is trustworthy.” This Skill treats the supplied data dictionary and complete output contract as runtime authority, then makes input identity, environment, code execution, result checks, and error recovery auditable. It addresses common silent errors such as wrong field semantics, accidental imputation, duplicate inflation, stale dataset assumptions, and mistaking a successful process exit for a correct result.

## Good work

At runtime, the Skill requires inventory of every `/input` item, exact `case_id` and full contract preservation, read-only work under `/app/work`, and an early honest partial followed by a contract-compliant `/app/output/result.json`. It records observed source hashes, versions, dependencies, seed status, command, logs, return code, changes, and validation limits. It requires independent checks of calculations/queries and actual artifact validation; code execution, artifact existence, parsing, and visual inspection remain distinct claims. Recovery is bounded and tied to an observed error, with no network access, installation, fabricated values, or mutation of source data/SQLite databases.

The guide appendix’s Concrete/Iris/Wine snapshot repair note is included only as a provenance warning. Actual runtime files and their data dictionary/task/contract remain decisive; the package contains no official inputs, case answers, whiteboards, or expected numerical results. It makes no claim that Lin approved the repaired cases.

## Evidence and limits

This package’s local tests are synthetic/static checks of the Skill text and ledger only. They do not execute official cases or establish scientific correctness. No official case run, A/B comparison, platform score, runtime artifact, or GitHub publication was performed or claimed. The official cases, runtime environment, and output contracts were not supplied to this package build as execution inputs; results must be established from the actual files when the Skill is loaded by the evaluator.
