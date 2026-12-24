# Minimal Invocation Example (Schematic)

This reference illustrates the deterministic CLI workflow and content-free output outline only. It contains no real paper readings, test-case answers, or benchmark scores.

## 1. Runtime Script Invocation Sequence

At runtime, the platform mounts `/input/case.json`, `/input/task.md`, `/input/comparison-workorder.json` (when applicable), and all corpus files under `/input`.

### Step A — Ingest & Inventory Corpus

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/ingest_papers.py \
  --input-dir /input --work-dir /app/work
```

Outputs created under `/app/work`:
- `/app/work/corpus_manifest.json`: `case_id`, `output_contract_summary`, `overall_parse_status`, `papers[]` (`P01..PNN` with `source_document_id`, `parse_status`, `paragraph_id_source`, `valid_paragraph_ids`, captions, quantitative snippets), and `duplicate_candidates[]`.
- `/app/work/extracted/<paper_id>_<source_document_id>.txt`: full per-paper text with explicit `[paragraph_id=... | page=... | section=... | lines=...]` headers.

### Step B — Build Comparison Matrix, Comparability Ledger & Bounded Synthesis

Read `/app/work/corpus_manifest.json` and each `/app/work/extracted/*.txt` independently, align columns using `references/field-dictionary.md`, gate comparability on `task`, `metric`, `units`, `material`, `pollutant`, and `budget`, preserve noncomparable/unreported/conflicting evidence without false consensus, and write `/app/output/result.json` obeying `/input/case.json`'s exact `output_contract`.

### Step C — Strict Deterministic Audit

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_synthesis.py \
  --manifest /app/work/corpus_manifest.json \
  --result /app/output/result.json --strict
```

The command returns JSON with `ok`, `summary`, `verification[]`, `errors[]`, and `warnings[]`, exiting `0` only when `error_count == 0`.

## 2. Content-Free `result.json` Outline

Always obey the current case's actual `output_contract` verbatim. When the contract permits a rich structured object, include these logical blocks (replace every description with verified evidence from the current run; never emit placeholder text):

- `case_id`: verbatim string from `/input/case.json`.
- `status`: `{ "parse_status": "ok | partial | failed", "case_status": "completed | partial | blocked | failed" }` (or top-level equivalents if required by contract).
- `input_manifest`: every `P01..PNN` / `source_document_id`, `parse_status`, duplicate/version note, and inclusion/exclusion disposition with reason.
- `comparison_matrix`: per-paper, per-field evidence records containing `paper_id`, `source_document_id`, `field_key`, `reported_value`, `reported_unit`, optional separate `normalized_value`/`normalized_unit`/`normalization_note`, exact `paragraph_id`, `locator`, `evidence_note`, and `extraction_status`.
- `comparability_ledger`: pairwise decisions across `task`, `metric`, `units`, `material`, `pollutant`, `budget` (plus task-specific dimensions), citing anchored values from both papers and marking whether quantitative pooling is permitted or blocked.
- `synthesis`: comparable-subset findings (with denominators and contributing paper IDs), conflict explanations with attribution categories, retained noncomparables/evidence gaps, and bounded conclusion.
- `uncertainty_and_limits`: parse/OCR gaps, unresolved discrepancies, noncomparable exclusions, and human handoff items.
- `verification`: deterministic check results copied from `audit_synthesis.py --strict`.

## 3. Schematic `audit_synthesis.py` Report Shape

```text
{
  "ok": true,
  "strict": true,
  "case_id": "<exact case_id from input>",
  "summary": { "error_count": 0, "warning_count": 0, "papers_in_manifest": 3, "papers_readable": 3 },
  "verification": [
    { "check": "json_valid", "status": "pass", "detail": "..." },
    { "check": "case_id_match", "status": "pass", "detail": "..." },
    { "check": "output_contract_compliance", "status": "pass", "detail": "..." },
    { "check": "placeholder_audit", "status": "pass", "detail": "..." },
    { "check": "paper_coverage", "status": "pass", "detail": "..." },
    { "check": "locator_traceability", "status": "pass", "detail": "..." },
    { "check": "comparability_and_units", "status": "pass", "detail": "..." },
    { "check": "status_consistency", "status": "pass", "detail": "..." }
  ],
  "errors": [],
  "warnings": []
}
```
