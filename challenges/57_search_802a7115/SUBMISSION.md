# Submission notes — Bilingual Known-Item Search

## What this package does

`SKILL.md` defines a bounded, source-grounded Portuguese-English known-item search workflow. It separates three scholarly works, individual source views/versions, and case questions; retains source, DOI, version, body language, and attribution; and prevents abstract-only or translated material from being treated as original full-body evidence. The package includes a blank bilingual CSV ledger and synthetic structural tests only. It contains **no case answers, source-derived terminology, retrieved citations, official case runs, or performance claims**.

## Runtime invocation

The evaluator installs the skill at `/skills/weekly-skill` and supplies `/input/case.json`, `/input/task.md`, and case materials. The agent must follow the exact runtime contract in `SKILL.md`: read all input files and actual source content first, create/update `/app/work/partial.json` early, and save the final contract-conforming result to `/app/output/result.json`. Preserve the input `case_id`, `output_contract`, and original 16-item rubric/hard thresholds unchanged. The blank ledger is an optional audit aid and does not replace the contract schema.

Example invocation shape (illustrative only; not a case answer):

1. Read `/input/case.json`, `/input/task.md`, and every source file under `/input`.
2. Inventory the observed views and create a copy of `templates/bilingual-evidence-ledger.csv` under `/app/work`.
3. Execute only authorized, source-bounded bilingual query steps; otherwise mark missing counterparts or searches as not performed.
4. Record evidence and uncertainty; run the local structural test only if the runtime has copied the package and ledger to those paths.
5. Write and validate `/app/output/result.json` exactly against the case's actual contract.

Synthetic check command from this package root:

`PYTHONDONTWRITEBYTECODE=1 python -u -B tests/test_check_ledger.py`

## Method and provenance

- Language scope: Portuguese (`pt`) and English (`en`) only, because that is the fixed challenge boundary. No claim is made about other languages.
- Corpus scope: actual supplied case files only. No live web search, external database query, or translation API is used or implied.
- Queries: only the exact bilingual wording provided by the case, or translations explicitly authorized in the case; provenance and method must be recorded.
- Terminology: use only source-observed, attributable phrase pairs. Keep uncertain relation/confidence explicit; do not add guessed synonyms.
- Identity: preserve distinct work and view IDs. DOI agreement is strong but not exclusive identity evidence. Conflicts remain unresolved until supported. Exact duplicate means byte-identical when bytes are available, or exact text-identical under a stated extraction/normalization rule.
- Evidence: quote short source-language passages with stable locators and identify whether the view is an original body, publisher full translation, abstract-only, metadata, or duplicate. Abstract-only support cannot establish full-text claims.
- Attribution/licensing: no external terminology list, translation service, publisher content, or third-party source has been bundled. Runtime source attribution must be transcribed from the actual supplied materials. Observe the case materials' access and reuse conditions; do not redistribute source documents.

## Dependencies and limits

The implementation is a natural-language Skill plus a Python 3 standard-library CSV shape checker; no third-party packages or network are required for the checker. The checker validates structure and a few safety invariants, not the truth of citations, actual source language, semantic equivalence, exactness of unseen files, or the official JSON output contract. Those require inspection against the real runtime input.

The six-view coverage and the three bilingual questions are requirements to verify against actual inputs, not preloaded answers or hard-coded mappings. If files, metadata, attributions, translations, bodies, or the contract are missing or contradictory, return an honest partial result and do not invent replacements. Platform execution/model/benchmark evidence is produced by the platform, not this package.

## Files

- `SKILL.md` — executable agent workflow, runtime contract, validation, and failure handling.
- `templates/bilingual-evidence-ledger.csv` — blank UTF-8 spreadsheet-compatible ledger header, with no populated case records.
- `scripts/check_ledger.py` — offline structural checks for a populated CSV ledger.
- `tests/test_check_ledger.py` — self-contained synthetic structural regression tests; it creates temporary data only and contains no case content.
