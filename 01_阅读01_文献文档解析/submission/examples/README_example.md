# Illustrative Invocation Example

> **[ILLUSTRATIVE EXAMPLE ONLY — NOT A FORMAL CASE OUTPUT]**  
> All files in this directory illustrate the Harbor input/output interface and invocation pattern. They are not formal test cases or benchmark outputs.

## 1. Expected Runtime Inputs

At evaluation time, Harbor places the actual scientific case files under `/input/`:
- `/input/case.json` (see [`example_case.json`](example_case.json))
- `/input/task.md` (see [`example_task.md`](example_task.md))
- One or more target `.pdf` files

## 2. Single-Command Execution

```bash
python3 /skills/weekly-skill/scripts/run_pipeline.py \
  --case /input/case.json \
  --task /input/task.md \
  --work-dir /app/work \
  --output-dir /app/output
```

To test on any local PDF outside `/input`:

```bash
python3 /skills/weekly-skill/scripts/run_pipeline.py \
  --case examples/example_case.json \
  --task examples/example_task.md \
  --pdf /path/to/paper.pdf \
  --work-dir ./tmp_work \
  --output-dir ./tmp_output
```

## 3. Produced Outputs

The pipeline writes:
- `/app/output/result.json` — Harbor contract envelope preserving `case_id` and all original `output_contract` fields (see [`example_result.json`](example_result.json)).
- `/app/output/parsed_document.json` — Full structured document JSON conforming to `schemas/parsed_document.schema.json`.
- `/app/output/parsed_document.md` — Clean Markdown with `[p{page}|{block_id}]` anchors (see [`example_parsed.md`](example_parsed.md)).
- `/app/output/tables.json` — Page-level and cross-page stitched tables in JSON matrix, HTML (`rowspan`/`colspan`), and Markdown.
- `/app/output/audit_report.json` — Deterministic self-audit checks and quantitative metrics.
- `/app/output/previews/*.png` — High-DPI PNG renders/crops for any scanned pages, raster tables, or flagged equations.

## 4. Contract Verification Command

After any task-specific enrichment to `/app/output/result.json`, run:

```bash
python3 /skills/weekly-skill/scripts/verify_and_pack.py \
  --case /input/case.json \
  --output-dir /app/output \
  --validate-only
```
