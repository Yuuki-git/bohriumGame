# Local evidence ledger and minimal call

This is a reusable working format, not an official output schema or a formal
case answer. All values must come from the current task. Keep local ledger and
text extractions under `/app/work`, not inside the installed Skill package.

## Minimal invocation (schematic)

> Read the case/task/output contract, the complete manuscript and supplied source
> corpus. Audit reference identity separately from subclaim support; review each
> requested facet and return source-linked, typed findings, severity and minimal
> corrections, with pending checks separate. Do not force findings or invent a
> reference/retraction lookup. Use exact case ID and original contract structure.

## UTF-8 anchor helper interface

A ledger has these root members:

- `case_id`: actual nonempty string/integer, never inferred.
- `expected_claim_ids`: unique string list copied from the actual review inventory.
- `evidence`: list of records with unique `id`, `file`, `sha256`, `start_line`,
  `end_line`, `quote`. Files are regular UTF-8 extracts within the designated root;
  hashes are SHA-256 of their exact bytes. Lines are inclusive, one-based, and
  `quote` must occur verbatim within that span. No whitespace normalization.
- `claims`: list of records with unique `id`, nonempty `evidence_ids`, and `verdict`
  from `fully_supported`, `partially_supported`, `not_supported`,
  `unable_to_determine`. These are local semantic labels mapped by the runtime
  agent to the actual output contract; the helper never decides them.

An unresolved claim can cite a manuscript anchor and carry
`unable_to_determine`; this does not claim a missing source was read. The main
review report must explain what source is unavailable. For a source PDF, the
Agent retains original filename/page/paragraph and extraction method separately;
text line validity does not prove the original page locator or interpretation.

Run from the package directory:

```sh
PYTHONDONTWRITEBYTECODE=1 python -u -B scripts/verify_anchors.py /app/work/ledger.json --root /app/work/text
PYTHONDONTWRITEBYTECODE=1 python -u -B tests/test_verify_anchors.py
```

The helper reports only quote, hash, range and ID checks. Exit 0 does not certify
semantic support, completeness of original-document reading, publication status,
impact severity or compliance with an unprovided official JSON contract.
