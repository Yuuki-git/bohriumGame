# Submission: Deep Research Evidence Chain

## Good task

Multi-step research often fails because the question is not decomposed into answerable units, searches have no dependency or stop logic, and conclusions cannot be traced to source passages. This Skill provides an auditable workflow for bounded evidence synthesis: frame the decision, create a dependent question graph, plan and screen local evidence prospectively, preserve tool provenance, and map claims to precise locators. The organizer-authorized scope is nine actual sources represented by ten records; the Skill requires verifying this against the actual input rather than assuming or reconstructing it.

The scope is deliberately finite and local. It does not perform general web discovery, establish global completeness or novelty, or verify claims beyond inspected materials. Proposed scenarios remain proposals, not experimental results. Old placeholder/native populations are treated as a different input identity and are not reused.

## Good work

Install/load `SKILL.md` as the task's research procedure. At runtime it directs the agent to:

1. Inspect every `/input` item, the actual case ID, and the full actual `output_contract`.
2. Save an inventory and honest early checkpoint under `/app/work`.
3. Decompose the actual task into stable question IDs with a directed acyclic dependency graph and completion criteria.
4. Specify local queries, screening rules, exclusions, reasons, statuses, and stop conditions before execution.
5. Record each actual tool step, parameters, input/output references, failures, and bounded recovery attempts.
6. Build exact-source evidence records and claim-to-question-to-evidence links; compare conflicting findings by study context and preserve unresolved disagreement.
7. Evaluate any requested proposal/constraint scenario as a bounded option, including assumptions and validation still needed.
8. Write only schema-valid `/app/output/result.json`, preserving `case_id` exactly; if partial results are not permitted by schema, keep them in `/app/work`.

`WORKSHEET.md` is a blank, reusable capture template for inventory, decomposition, search planning, provenance, evidence, synthesis and final checks. Optional tests exercise generic structure only; they contain no domain or case answers. The workflow uses tools only when they are actually available and records real tool/version details rather than fabricating them.

## Good effect

No fixed-case runtime, baseline comparison, or official evaluation was performed during package authoring. Therefore no quality, speed, or benchmark-score improvement is claimed. Expected benefits—more explicit dependencies, fewer redundant searches, claim-level evidence traceability, and recoverable failures—are design goals to be assessed by the organizer's fixed-case runs against the corresponding baseline. The Skill explicitly separates prospective protocol from executed search and reports finite-corpus gaps only as bounded observations.

## Files

- `SKILL.md` — runtime procedure and output-contract safeguards.
- `WORKSHEET.md` — blank operational worksheet; contains no case-specific answers.
- `tests/test_structure.py` — synthetic-only checks of package invariants.

No prepared case answers, formal test outputs, network-derived sources, credentials, or API keys are included.
