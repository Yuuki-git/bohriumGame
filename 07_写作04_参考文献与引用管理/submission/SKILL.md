---
name: reference-citation-management
description: Manage references and citations for supplied academic manuscripts or bibliographies. Use for claim-level placement, renumbering, deduplication, format conversion, metadata checks, or a claim-to-source ledger. Handles Markdown, text, LaTeX, DOCX, PDF, BibTeX, RIS, EndNote, PubMed, CNKI, and CSL-JSON. Do NOT trigger for general manuscript drafting, open-ended literature discovery, paper translation, or figure design when the task does not ask to manage citations or a supplied reference library.
---

# Reference and Citation Management

Ground each citation at the claim it supports and retain the source record and reason for each edit. The workflow checks supplied records offline. Report DOI resolution only when external evidence confirms it.

Work in `/app/work` and deliver files in `/app/output`. Keep the Skill resources in UTF-8. The runtime allows 64 model requests and 900 seconds. The commands below disable Python bytecode writes.

## Workflow

### Step 1. Read the contract and task before running prepare

Read `/input/case.json` and `/input/task.md` line by line, including all of `output_contract`. Record `case_id`, required fields and types, literal tokens, and requested paths. Field declarations can be a dictionary, a list of names or objects, or JSON Schema properties.

Check the actual manuscript and reference files. Identify the requested editing or verification, marker form, previews, and custom fields that need scholarly input. `prepare` saves a checkpoint after discovery.

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/citation_workflow.py prepare \
  --input-dir /input --work-dir /app/work --output-dir /app/output
```

Use `--style` or `--notation` for an explicit override. Styles are `gbt7714_numeric`, `gbt7714_author_year`, `apa7`, `ieee`, `nature`, and `vancouver`. Markers are `bracket_numeric`, `superscript_numeric`, `author_year`, `latex_cite`, and `footnote`.

Confirm the primary file, library, style, and requests in `manifest.json`. On-disk drafts take priority. The pipeline accepts embedded bibliographies, genuine inline records in case or material JSON, and fenced references in the task.

### Step 2. Inspect evidence and plan citation changes

Read `dedup_decisions.json` for merges, rejected pairs, and provenance. Distinct valid DOIs keep works in separate clusters. Check `metadata_audit.json` for identifier, date, page and author anomalies, and `manuscript_analysis.json` for unresolved markers, metadata conflicts, and claim candidates.

Choose an exact clause and canonical record before inserting a marker. Preserve scientific values, equations, and narrative author names. Resolve author–year suffixes against the bibliography. Document conflicts that need confirmation in the deliverable.

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/citation_workflow.py plan-edit \
  --work-dir /app/work --insert-block B005 --after "reaches 94.2% accuracy" --refs ref_004 \
  --reason "Anchor the benchmark metric to the verified library record"

PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/citation_workflow.py plan-edit \
  --work-dir /app/work --delete-block B004 --target "[99]" --reason "Remove an ungrounded marker"

PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/citation_workflow.py plan-edit \
  --work-dir /app/work --replace-block B003 --target "[99]" --refs ref_002 \
  --reason "Use the supplied record for this claim"

PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/citation_workflow.py plan-edit \
  --work-dir /app/work --delete-ref ref_007 --remove-fabricated

PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/citation_workflow.py plan-edit \
  --work-dir /app/work --section-order "## Introduction" "## Methods" "## Results" "## Discussion"

PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/citation_workflow.py plan-edit \
  --work-dir /app/work --set-alignment CP001 --alignment-status supported \
  --evidence "The supplied abstract reports 94.6% selectivity."
```

Use `supported`, `partial_support`, `mismatch`, or `insufficient_library_evidence` with an evidence basis. Record the contradictory clause and source in audit-only work. Replace a mismatched citation only with a source that supports the claim. See `references/edge_cases.md` and `references/dedup_rules.md` for ambiguous markers and merges.

Run the focused metadata report when the case calls for verification and manual-confirmation items.

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/citation_workflow.py verify-library \
  --work-dir /app/work --output-dir /app/output
```

### Step 3. Synchronize and populate case-specific values

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/citation_workflow.py sync --work-dir /app/work
```

Spot-check body, caption and appendix order, numeric ranges, repeated markers, narrative citations, footnotes, and LaTeX keys. Compare the formatted bibliography and `renumbering_map.json` with the canonical sources.

For bespoke values, create `/app/work/contract_values.json` with the exact field names, requested types, and grounded prose or data. Source mappings should include the block, claim, and canonical reference. Save requested custom files at their safe relative paths.

The exporter fills standard fields such as `references`, `renumbering_map`, `claim_alignments`, `bibliography_output`, and `verification_report` from the run. Inspect each value required by the case. For optional scholarly conclusions, state what the supplied evidence establishes and identify gaps when the evidence stops short. Leave unfilled required fields visible in the checkpoint so they can be completed before delivery.

## Validation

Run the independent audit on the written files after the last synchronization.

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/citation_workflow.py audit \
  --work-dir /app/work --strict
```

| Axis | Evidence to verify |
| --- | --- |
| 1. Bidirectional sync | Match every marker to a cited reference or footnote. Check first-appearance numbering and exact LaTeX keys. |
| 2. Placement and notation | Check claim anchors, heading citations, range notation, and unresolved markers. |
| 3. Deduplication | Inspect duplicate titles and identifiers. Trace merge decisions and preserve distinct valid DOIs. |
| 4. Style conformance | Check numbering, years and suffixes, type markers, and bibliographic format. |
| 5. Metadata and provenance | Ground each emitted entry in the input snapshot and record metadata gaps. |
| 6. Claim alignment | Give each cited canonical ID a claim, evidence basis, and verdict. |
| 7. Manuscript integrity | Preserve prose, units, equations, captions, and appendices outside the authorized edits. |

Use `citation_audit_report.json` to repair the plan, then rerun `sync` and `audit`. Record unresolved items in `missing_information` and the evidence ledgers.

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/citation_workflow.py export \
  --work-dir /app/work --output-dir /app/output --strict
```

Add `--contract-values /app/work/contract_values.json` if the case needs the supplied values. Inspect `result.json` for all of the following.

- Check `case_id`, the original `output_contract`, literal tokens, required fields and types. Remove scaffold descriptions, `TBD`, `TODO`, option tokens, and unresolved citation placeholders from actual outputs.
- `parse_status` records input parsing. `case_status` records delivery. Checkpoints remain partial after successful parsing. Inspect `missing_information` for blockers and gaps.
- `document_structure` records the file and format, sections with block and line/page locations, PDF pages, style and notation, reference and citation counts, unresolved and uncited items, and alignment totals.
- `verification.checks` contains the seven axes and `output_contract_integrity`. Audit failures and contract leaks fail overall verification, clear the audit booleans, and downgrade completion. Bibliography-only runs mark manuscript checks as inapplicable.
- Confirm `artifacts` lists the requested manuscript, references, structured exports and ledgers. Verify any named copies and inspect the actual DOCX or LaTeX PDF and PNG previews.

Strict export writes `result.json` and exits `1` on a failed or incomplete delivery. With `--allow-partial` it still reports the same failed checks and case status and exits `0`.

## Failure Modes & 900s Degradation Order

| Symptom | Action |
| --- | --- |
| No usable input | Save the blocked checkpoint. For a scanned PDF, record affected pages and use available OCR or a supplied text version. |
| Inline formatting instructions | Check the manifest and use actual reference records. |
| DOI or metadata conflict | Preserve distinct works and record what needs confirmation. |
| Weak or contradictory evidence | Record the claim, cited evidence and verdict. |
| Missing requested file | Check the path and supply the correct artifact or bespoke value. |
| Renderer or audit failure | Save the editable file and evidence, report the gap, and export partial work. |

1. **At least 180 seconds remaining.** Complete the edits, verify suspicious records and claims, run strict audit and export, and inspect the previews.
2. **Under 180 seconds remaining (`<180s`).** Prioritize grounded edits, synchronized references, numbering checks, and exact contract fields. Record remaining gaps.
3. **Under 60 seconds remaining (`<60s`).** Export the best synchronized result and audit. Check status, fields and paths. Use partial export when gaps remain.

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/citation_workflow.py export \
  --work-dir /app/work --output-dir /app/output --strict --allow-partial
```

## Reference guides

- `references/citation_styles.md` for formatting rules and examples.
- `references/format_mappings.md` for field mappings across library formats.
- `references/methodology.md` for the matching, renumbering, and verification model.
- `examples/` for illustrative input and output files. Apply the live case contract to each run.
