# Local booktabs table helper — BUCT-26

No Word table or case runtime input is available. This package converts only an explicit structured JSON table supplied by a caller into escaped booktabs LaTeX; it does not parse DOCX, infer units, or interpret p-values. A Word file with merged/layout cells must first be mapped explicitly and reviewed.

Run: `PYTHONDONTWRITEBYTECODE=1 python -u -B src/convert_table.py --input actual.json --output new-report.json --emit-tex`.
The payload requires headers, rectangular rows, one unit per column, caption, label, table note if needed, and an explicit significance legend. `case_id`/`output_contract` are preserved opaquely. Output is create-only with reparse-point rejection. No case table, official run, score, ARM compatibility, or native trace exists; `trace.jsonl` is intentionally absent.
