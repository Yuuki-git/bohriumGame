# Synthetic usage example

All names, source locations, quotations, records, and the unit policy in this folder are invented solely to demonstrate the interface. They are not a paper, official case, answer, or author-reported experimental data. The second row is explicitly `organizer_augmentation`; the tool preserves this distinction from `paper_extraction`.

From the package root, run:

```sh
PYTHONDONTWRITEBYTECODE=1 python -u -B scripts/normalize_records.py examples/synthetic_input.json --rules examples/synthetic_rules.json --output /tmp/synthetic-cleaning-audit.json
```

The command emits a structured audit and retains both rows. Their identical synthetic source locator/context and explicit synthetic rules produce a `duplicate_extraction_candidate`; this is a review flag, **not** permission to delete or merge. The audit reports applied unit-rule IDs, raw values/units, provenance, pending review and verification. It does not verify synthetic quotations or adjudicate scientific claims.

**Illustrative stdout only (synthetic example; not an official case result):**

```json
{"output":"/tmp/synthetic-cleaning-audit.json","parse_status":"ok","case_status":"partial","record_count":2,"pending_review_count":3}
```

The audit is `partial` because the helper cannot verify source anchors and flags the duplicate candidate for human review; this example does not establish any scientific conclusion.

This is an interface example, not an expected output fixture. Actual-case inputs and results must be read and created at runtime in `/app/work` and `/app/output`, never copied from this example.
