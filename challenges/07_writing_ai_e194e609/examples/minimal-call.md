# Minimal Invocation & Contract Interface Example

This file illustrates the deterministic workflow and output contract shape without containing any official case passage, answer, or benchmark score. Never copy explanatory text into `/app/output/result.json`.

## Step 1: Deterministic OOXML Intake

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/inspect_docx_targets.py \
  --input-dir /input --work-dir /app/work
```

Outputs `/app/work/targets_manifest.json`, capturing:
- discovered `case_id`, `.docx` SHA-256, `output_contract`, common/case instructions,
- body paragraphs and tables (`w:tbl`) in exact document order,
- yellow/colored highlights (`w:highlight` and `w:shd`),
- native Word comments (`word/comments.xml` linked via `commentRangeStart`/`commentRangeEnd`/`commentReference`),
- per-target read-only context (preceding/following 2 paragraphs) and locked tokens (numbers, citations, polarity/negation, modality/study status).

## Step 2: Output Contract Shape (`/app/output/result.json`)

Preserve the unified outer keys (`case_id`, `result`, `evidence`, `status`, `uncertainties`) plus any extra keys specified in the live case contract:

```json
{
  "case_id": "<exact case_id from manifest>",
  "status": "completed",
  "result": {
    "targets": [
      {
        "target_id": "E01",
        "anchor": "para:12",
        "action": "retained",
        "replacement": "<paste-ready paragraph with zero meta-commentary>",
        "fidelity_checklist": {
          "anchor": "para:12",
          "action": "retained",
          "retention_reason": "<explicit reason when retained>",
          "original_issue": "<diagnosed issue or why passage is already clear>",
          "preserved_facts": "<locked facts, numbers, stages, exceptions>",
          "citation_check": "<verified citations and claim attachment>",
          "claim_strength_check": "<verified study status, modality, direction, bounds>",
          "unresolved_items": []
        }
      }
    ]
  },
  "evidence": {
    "docx_path": "<actual inspected path>",
    "docx_sha256": "<actual sha256>",
    "targets_inspected": ["E01"]
  },
  "uncertainties": []
}
```

## Step 3: Mandatory Strict Fidelity Gate

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_rewrite.py \
  --manifest /app/work/targets_manifest.json \
  --result /app/output/result.json \
  --output-report /app/work/audit_report.json \
  --strict
```

Confirm exit code `0` (`"audit_passed": true`) before concluding.
