# Evidence-linked Q&A ledger template

Working notes only; the actual `/input/case.json` output contract governs the final answer. This template is not a replacement schema.

## Corpus inventory

| Source ID | Original path / record ID | Version/date as supplied | Readable pages/sections | Parser/OCR mode | Hash or authorized locator | Access limitation |
|---|---|---|---|---|---|---|
| | | | | | | |

## Retrieval ledger

| Query/term | Source IDs searched | Filters / version handling | Result or no-hit | Skipped/unreadable sources | Search limitation |
|---|---|---|---|---|---|
| | | | | | |

## Atomic answer claims and evidence

| Claim ID + exact wording | Claim scope/qualifiers | Evidence ID | Source ID + version | Exact quote | Page/section/paragraph/line | Relation: direct / synthesis / conflict | Remaining gap |
|---|---|---|---|---|---|---|---|
| | | | | | | | |

## Status and handoff

- What is supported within the inspected corpus:
- What was not found in the inspected corpus (not equivalent to false):
- Unreadable, restricted, or unsearched materials:
- Conflicting source versions and resolution status:
- Parse status / case status using actual contract enums:
- Change record from partial result:
- Human review needed:

### Optional local quote-checker interface

When and only when source text is UTF-8 plain text with stable line breaks, a **local working ledger** may use:

- top level: `case_id`, `sources[]`, `claims[]`;
- `sources[]`: `source_id`, root-relative POSIX `path`, exact byte `sha256`;
- `claims[]`: `claim_id`, `text`, `evidence_ids[]`;
- evidence: `evidence_id`, `source_id`, one-based inclusive `start_line`/`end_line`, literal `quote`.

Run `PYTHONDONTWRITEBYTECODE=1 python -u -B scripts/verify_citations.py LEDGER.json --root SOURCE_ROOT`. This validates hash, path containment, line range and literal quote inclusion only; it does not prove relevance, entailment, factual truth, PDF page correspondence, or official schema compliance. Do not add this interface to the final output if the actual case contract disallows it.
