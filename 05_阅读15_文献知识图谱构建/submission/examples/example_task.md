# [ILLUSTRATIVE EXAMPLE ONLY — NOT A FORMAL CASE OUTPUT]

## Example Task Prompt
Construct a unified, evidence-grounded multi-paper Literature Knowledge Graph covering two independent papers (`paper_primary` and `paper_secondary`):

1. Bind every node and edge to its independent `source_id`, JATS `paragraph_id` (`location_type: "jats_paragraph_id"`, NO fabricated PDF pages), and verbatim `evidence_quote`.
2. Keep primary root metadata isolated from the secondary paper.
3. Cross-check linearized formulas/subscripts/superscripts against `secondary-publisher.xml`.
4. Align shared canonical methods/metrics (`merge_decisions`) while explicitly guarding distinct physical catalyst samples and operating conditions against improper merging (`non_merge_decisions`).
5. Execute at least 3 real graph queries showing result subgraphs, evidence trails, and explicit `undetermined_or_unreported` boundaries.

## Minimal CLI Invocation Example
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/kg_workflow.py prepare --input-dir /input --work-dir /app/work --output-dir /app/output
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/kg_workflow.py verify-xml --work-dir /app/work
# (Populate /app/work/kg_draft.json from /app/work/reading/*.md)
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/kg_workflow.py audit --kg /app/work/kg_draft.json --work-dir /app/work --strict
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/kg_workflow.py query --kg /app/work/kg_draft.json --work-dir /app/work --mode default-suite
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/kg_workflow.py audit --kg /app/work/kg_draft.json --work-dir /app/work --query-results /app/work/query_results.json --require-queries --strict
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/kg_workflow.py export --kg /app/work/kg_draft.json --input-dir /input --work-dir /app/work --output-dir /app/output
```
