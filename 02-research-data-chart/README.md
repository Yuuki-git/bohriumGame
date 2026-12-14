# Research Data Chart Skill

This numbered directory (`02-research-data-chart`) is organizational; the skill identifier and runtime install name are the frontmatter `name` (`research-data-chart`), unless actual packaging specifies otherwise. The skill generates or revises source-grounded scientific charts for the `source_value_chart` workorder and figure03 case, but reads the current case and task at runtime; it contains no precomputed case answers or data.

## What it does

The workflow reads the real case contract, task, and referenced source materials; identifies the designated biological source of truth; audits data and units; records field-to-mark and row-level provenance; creates an editable chart artifact and actual exports with available software; validates the rendered chart; and records changes and limitations. It does not choose statistical methods, infer significance, or fabricate missing values.

## Use

In a skill-enabled host, load this directory as a skill so `SKILL.md` is available to the agent. Harbor mounts/evaluates it at `/skills/weekly-skill`; that runtime path is set by the packaging/evaluation environment and does not rename the skill identifier in frontmatter. A user can request, for example: “Use the supplied case and task to create and verify figure03 from its primary biological source data; preserve the chart source and provenance.” This is an illustrative prompt, not a case result.

The skill intentionally has no bundled code or assumed software dependencies. At run time it must check the tools and renderers actually available, then use only those that can produce and verify the requested output. If a required source, renderer, or font is unavailable, it reports that limitation rather than substituting an unverified artifact.

## Runtime deliverables

Harbor tasks use `/input/case.json`, the supplied `task.md`, and the actual referenced resources. Intermediate work belongs under `/app/work`; final deliverables and `/app/output/result.json` belong under `/app/output`. The result must follow the case's actual `output_contract` and include the original `case_id`. For `source_value_chart`, produce an editable SVG source and explicitly attempt genuine PNG and PDF renders/exports from that final editable source. If either required format cannot be produced, report the actual limitation and a partial/blocked outcome using the contract-permitted status fields; never claim complete/success. Include source/provenance/change records as required by the case contract. Suggested filenames are not guarantees that a file was generated.

## Scope and safeguards

- Only charting and chart editing from supplied source data; not statistical inference, experiment design, or scientific claim generation.
- No data are inferred from the workorder name, a figure screenshot, or an example.
- Original source files remain unchanged; conversions, aggregations, and style edits are traceable.
- Any missing data, conflicting sources, unverified software capability, or failed export is disclosed in the result.
