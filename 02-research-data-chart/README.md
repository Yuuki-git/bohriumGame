# Research Data Chart Skill

This numbered directory (`02-research-data-chart`) is organizational; the skill identifier and runtime install name are the frontmatter `name` (`research-data-chart`), unless actual packaging specifies otherwise. The skill generates or revises source-grounded scientific charts for the `source_value_chart` workorder and figure03 case, but reads the current case and task at runtime; it contains no precomputed case answers or data.

## What it does

The workflow reads the real case contract, task, and referenced source materials; identifies the designated biological source of truth; audits data and units; records field-to-mark and row-level provenance; creates an editable chart artifact and actual exports with available software; validates the rendered chart; and records changes and limitations. It does not choose statistical methods, infer significance, or fabricate missing values.

## Use

In a skill-enabled host, load this directory as a skill so `SKILL.md` is available to the agent. Harbor mounts/evaluates it at `/skills/weekly-skill`; that runtime path is set by the packaging/evaluation environment and does not rename the skill identifier in frontmatter. A user can request, for example: “Use the supplied case and task to create and verify figure03 from its primary biological source data; preserve the chart source and provenance.” This is an illustrative prompt, not a case result.

The skill does not assume a plotting backend or renderer. An optional Python 3 standard-library helper checks delimited source cells without generating or editing charts. At run time the agent must still check which tools and renderers can actually produce and verify the requested output. If a required source, renderer, or font is unavailable, report the limitation rather than substituting an unverified artifact.

## Optional raw-cell audit

`scripts/audit_csv_cells.py` independently compares original CSV/TSV cell text with a CSV projection of the **final provenance mapping**. Do not populate expectations by reading the source again: that would merely check the source against itself. Keep existing mapping schemas; project one source at a time into checks with `source_record`, `source_column`, and `source_raw` columns. Other columns (such as mark keys) are retained but ignored. Field names can be adapted with `--record-field`, `--column-field`, and `--raw-field`.

Source positions are one-based; the header is record 1 and blank CSV records count. A quoted multiline cell remains one record, not several physical lines. `source_raw` is exact decoded CSV cell text, not its surrounding CSV quotes, a rounded display label, or a parsed number. Blanks, zero, leading-zero identifiers, spaces and decimal formatting remain distinct. Multiple marks may reference the same cell. The checks file is comma-delimited UTF-8; source defaults to UTF-8 with optional BOM and double-quoted CSV. Set `--delimiter` and `--source-encoding` from observed source properties, never by guessing.

Illustrative runtime command; substitute actual paths and the source digest already recorded in the final mapping:

```bash
python -I -B "$SKILL_DIR/scripts/audit_csv_cells.py" \
  /input/source.csv /app/work/final_mapping_cells.csv \
  --source-sha256 "$SOURCE_HASH_FROM_FINAL_MAPPING" \
  > /app/work/source_cell_audit.json
```

Exit codes are 0 (exact addressed cells and digest match), 1 (mismatch/absent cell), and 2 (input/encoding/format error). The JSON report binds the exact source/checks snapshots with SHA-256 and identifies mismatching records/columns. Files are read only; JSON goes to stdout. Each input defaults to a 16 MiB read limit, adjustable with `--max-bytes` for the actual runtime budget. Missing locators never count as blank cells, and empty or malformed checks cannot pass.

This is not a chart generator, statistical check, numeric/unit-conversion validator, or SVG/coverage check; unlisted cells are not audited. Reconcile checks to the final mapping and retain its mark links; independently validate all requested records, units, transformations and rendered geometry. For XLSX/PDF or unsupported dialects, use an available format-aware reader and disclose anything unchecked instead of treating a CSV conversion as original-source proof.

The synthetic self-test requires no dependencies beyond Python 3: `python -I -B -m unittest discover -s "$SKILL_DIR/tests" -p 'test_*.py' -v`. It creates and cleans temporary text fixtures; it does not run official cases or produce chart artifacts.

## Runtime deliverables

Harbor tasks use `/input/case.json`, the supplied `task.md`, and the actual referenced resources. Intermediate work belongs under `/app/work`; final deliverables and `/app/output/result.json` belong under `/app/output`. The result must follow the case's actual `output_contract` and include the original `case_id`. For `source_value_chart`, produce an editable SVG source and explicitly attempt genuine PNG and PDF renders/exports from that final editable source. If either required format cannot be produced, report the actual limitation and a partial/blocked outcome using the contract-permitted status fields; never claim complete/success. Include source/provenance/change records as required by the case contract. Suggested filenames are not guarantees that a file was generated.

## Scope and safeguards

- Only charting and chart editing from supplied source data; not statistical inference, experiment design, or scientific claim generation.
- No data are inferred from the workorder name, a figure screenshot, or an example.
- Original source files remain unchanged; conversions, aggregations, and style edits are traceable.
- Any missing data, conflicting sources, unverified software capability, or failed export is disclosed in the result.
