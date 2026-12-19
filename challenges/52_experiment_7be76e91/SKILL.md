---
name: evidence-grounded-experiment-plan-comparison
description: Compare supplied experimental plans on a common evidence-backed matrix covering scientific fit, hard feasibility, resources, cost, time, risk, and evidence strength; explain a conditional choice without inventing weights or approvals. Use for bounded plan selection; not for experiment execution, safety approval, or unsourced optimization.
---

# Evidence-grounded experiment-plan comparison

## Purpose and boundary

Compare candidate plans for the same research goal using a common, explicit set of criteria. Preserve the differences that matter: hypothesis/endpoint, controls, equipment/material fit, parameter domain, time/cost, risk, and evidence. The output should support a defensible selection or explain why no candidate can be selected—not flatten distinct plans into an unexplained score.

This Skill does not invent or redesign the candidates, run experiments, certify laboratory readiness, or replace safety/ethics review. It does not treat a prospective organizer contract as actual inventory, booking, vendor quote, or approval. No optimization or ranking may exceed the source evidence. Unknowns and contradictions stay visible; no imaginary weights, cost conversions, assumed availability, or hard-threshold values.

## Runtime contract

1. Inspect `/input/case.json`, `/input/task.md`, every file under `/input`, candidate plan versions, scientific sources, explicit resource/price/booking contracts, finite parameter domains, and the complete `output_contract`. Preserve original `case_id`, nested schema, types, and exact enums. Actual case materials override old task labels or prior examples.
2. The concrete organizer scope may contain actual scientific sources, prospective resource contracts, three versioned candidate plans per case, finite parameter domains, and arithmetic checks. Use only records that are present. These contracts/plans are planning scenarios—not actual lab stock, vendor quotations, approvals, or experimental responses. Do not claim completed experiments.
3. Work under `/app/work`. After inventory and full contract extraction, save a valid honest partial result using the actual contract shape. Update it as the comparison proceeds; write `/app/output/result.json` only when permitted. Never use a local worksheet as a substitute schema.
4. No external search or cross-case reuse by default. Record source paths, versions, locators, extraction limitations, and units. Do not put credentials or private information into outputs.

## Workflow

### 1. Normalize the objective and establish comparable inputs

Restate the research objective, hypothesis, target/material, primary endpoint, controls, and hard constraints from the actual task. List every supplied plan version and preserve its identifier/version, source locator, and explicit change history. If the case supplies fewer than three candidates, do not fabricate additional plans; mark missing slots only where the contract allows.

Before scoring or ranking, create common comparison fields and map each candidate into them. Keep a missing field as `unknown/not supplied`, not zero or “not applicable.” Check each plan is addressing the same objective and endpoint; if not, compare the mismatch explicitly rather than ranking them as equivalent alternatives.

### 2. Separate hard constraints from trade-offs

**Hard constraints are gates, not compensable scores.** Examples only when supplied: permitted parameter domain, equipment compatibility, safety bound, resource availability, deadline, sample limit, or required approval. For each candidate, report pass/fail/unknown with source and locator. A candidate that violates a confirmed hard bound cannot be rescued by low cost or a high expected response. An unknown hard constraint remains conditional, not passed.

**Soft criteria** may be compared only with a case-supported scale or an explicit decision rule. Relevant dimensions may include scientific fit, response interpretability, cost, elapsed time, person-time, throughput, risk, and evidence strength. If no weights or trade-off rule are given, do not invent an aggregate score. Show a side-by-side matrix, identify dominated options only when evidence supports it, and state trade-offs and sensitivity to unresolved assumptions. A preferred candidate may be named only if the task asks for one and the supplied criteria justify it; otherwise provide a conditional shortlist or no-selection result.

### 3. Preserve evidence classes and source boundaries

For every comparison claim, label its basis:

- `SOURCE_FACT`: directly supported by an inspected scientific, technical, protocol, or equipment source, with exact page/section/table/field locator and applicability caveat.
- `ORGANIZER_PLANNING_CONTRACT`: explicit prospective capacity, price, booking, or resource term, cited to its exact locator. This is conditional planning evidence, not verified physical availability.
- `PLAN_ASSERTION`: a statement made by a candidate plan, not independently verified.
- `ASSUMPTION`: explicit, finite, sensitivity-tested, and marked for confirmation.
- `UNKNOWN_NOT_PROVIDED` or `CONTRADICTION`: unresolved or conflicting evidence; do not resolve by intuition.

A paper's reported result does not establish that a different device/material/scale will produce the same result. Never treat a plan claim as independent source evidence. Do not invent actual booking, price, safety, or approval status.

### 4. Compare science, design, parameters, and controls

For each candidate, compare: testable hypothesis; operational variables and units; experimental unit and independence; primary endpoint and measurement method/time; comparison baseline; relevant controls and what confounding they address; finite parameter settings/domains and source; sample/material assumptions; and interpretation possible under the design. Check whether candidate differences would answer different questions. Distinguish true scientific design differences from wording variation.

Use only domains supplied in the case or directly supported by sources. Check each selected value against hard intervals, step sizes, categorical options, material/equipment limits, and incompatible constraints. If domains conflict or cannot be reconciled, mark the plan blocked/conditional and request the exact missing rule. Do not add controls, steps, or measurements not in the candidates unless clearly labeled as proposed revisions.

### 5. Compare resources, cost, and schedule on common units

Use the same cost/time definitions across candidates. Include preparation, instrument setup, actual run time, queue/booking wait, sample preparation, characterization, analysis, repeats, cleanup, and expected rework only if supplied or explicitly stated as an assumption. Separate person-time from elapsed/critical-path time. Separate one-time costs from per-run costs and never add currencies without a provided conversion rate.

For every calculated cost show `quantity × unit price = line total`, currency, and evidence source. For schedules show tasks, predecessor dependencies, parallelism, duration and people. Missing operands mean `not estimable`, not a guessed total. Prospective organizer prices/booking terms remain prospective; actual readiness needs human confirmation.

### 6. Compare risks, failure modes, and approvals

For each plan, identify risk trigger, consequence, detection/stop condition, mitigation/fallback and source. Mark mitigations as proposal if not demonstrated. Compare failure modes such as unavailable equipment/material, parameter-window conflict, sample shortage, low signal, contamination, or queue delay only where relevant to actual input. Keep safety and ethics separate from technical feasibility. Required approval is `pending` until the supplied input proves it.

### 7. Make a conditional, auditable recommendation

Report the common matrix, per-plan hard-constraint gates, evidence-backed trade-offs, unresolved assumptions, and the reason for selection or non-selection. If selection depends on a future booking, price confirmation, approval, or parameter threshold, state that condition and what decision follows if it fails. Show the strongest argument against the preferred option and the human review needed.

Do not collapse uncertain evidence into a numeric score. If a numeric rubric is supplied, apply it exactly, document each component and do not alter its thresholds. If no rubric/weights exist, use qualitative comparisons or a Pareto-style frontier only when the input supports it; explain that incomparable dimensions remain incomparable.

### 8. Validate output

Before finalizing, verify every candidate version is present or explicitly missing; common fields use consistent units and definitions; hard constraints are not replaced by weighted preferences; every cost/time calculation recomputes; all evidence citations point to inspected sources; assumptions and prospective contracts are labeled; source disagreements remain; no approval or experiment is falsely claimed; and the final result matches every actual output-contract key/type/enum.

## Minimal use example (synthetic only)

**Input:** Two fictional plans target the same synthetic endpoint. Plan A has a supplied prospective booking term of 2 hours and a sourced equipment range; Plan B has a lower listed material cost but its required device capacity is unknown. No weighting rule is supplied.

**Call:** “Compare on common fields, treat verified limits as hard gates and prospective booking as conditional, calculate only sourced costs, and do not invent a weighted total.”

**Illustrative result:** “Plan A is conditionally feasible under the supplied prospective 2-hour booking term, pending actual confirmation. Plan B has lower supplied material cost but remains unknown on the required device-capacity gate; it cannot be declared feasible. No single winner is selected without the task's trade-off rule. This is a synthetic illustration, not case data or an actual recommendation.”

## Validation checklist

- All live candidate versions and source records are accounted for.
- Shared objective, endpoint, units, time/cost definitions, and comparison fields are aligned.
- Confirmed hard constraints are gates; unknowns are not passes; weights/thresholds are never invented.
- Cost, time, and resource arithmetic is traceable and currency-safe.
- Prospective contracts, plan assertions, source facts, assumptions, and approvals remain separate.
- Risks include trigger, consequence, detection/stop, mitigation/fallback, and evidence/approval status.
- Conditional recommendation states dependencies and alternatives; no experiment or approval is falsely claimed.
- Output schema and exact case ID are preserved; partial/blocked status is honest.

## Failure modes

| Situation | Required handling |
|---|---|
| Candidate plans use different outcomes or assumptions | Do not rank as equivalent; explain the mismatch and request a common objective or separate comparisons. |
| Critical equipment/material/booking evidence missing | Mark feasibility unknown/conditional and identify the exact evidence owner needed. |
| Hard constraints conflict | Report no evidenced feasible option, preserve the conflicting locators, and request redesign/approval; do not relax a bound silently. |
| Cost/time terms incomplete or currencies differ | Recalculate only known components; mark totals not estimable and avoid unsupported conversion. |
| No selection weights or acceptance rules | Present a transparent side-by-side/Pareto comparison without fabricated scalar score. |
| Safety/ethics approval unclear | Keep it pending and state that review is a required gate before execution. |
| Tool/output contract or parse failure | Save last contract-valid partial, identify the failed stage, and do not report a complete selection. |

## Scope limits

This Skill compares supplied candidate plans; it does not create experimentally proven results, establish actual facility availability, guarantee optimality, or provide safety/ethics approval. Human experimental leads, equipment owners, purchasing, biosafety/EHS and ethics committees must confirm relevant conditions before work begins.
