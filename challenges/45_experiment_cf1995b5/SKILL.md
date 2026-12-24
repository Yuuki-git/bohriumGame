---
name: experiment-plan
description: "Use when a researcher asks to generate, revise, compare, or feasibility-check an experimental plan from supplied objectives, scientific materials, and resource constraints. Converts evidence into falsifiable hypotheses, operational variables, matched controls, sourced finite parameter domains, versioned alternatives, stepwise protocols, auditable time/budget arithmetic, and risk/approval gates. Not for literature reviews, data analysis, manuscript writing, conducting experiments, inventing missing evidence, or granting safety/ethics approval."
---

# Experimental Plan Generation and Revision

## Purpose and boundaries

Turn an objective and the **actual supplied case materials** into a reviewable planning document. The useful output is either (a) a plan that is executable after named human approvals, or (b) an honest partial/blocked plan that says exactly what information prevents execution. A complete-looking generic protocol is not a successful result.

This Skill plans; it does not perform experiments, establish inventory, obtain vendor quotes, reserve equipment, predict measured responses, or authorize work. It is not a substitute for biosafety, chemical safety, animal/human-subjects, clinical, institutional, or domain-expert review. Never write that an experiment was performed or approved unless the input provides verifiable evidence of that fact.

Evidence labels are mandatory and mutually distinguishable:

- **SOURCE FACT** — claim directly supported by an inspected scientific or technical source supplied with the case. Cite the actual file and exact page/section/table/figure/line locator, and state what the source does *not* establish.
- **ORGANIZER PLANNING CONTRACT** — prospective resource, price, capacity, or booking terms explicitly supplied by the organizer. Cite its exact file/field/locator and preserve its prospective status. It is not proof of a real laboratory, actual stock, a vendor quote, a reservation, or approval.
- **ASSUMPTION** — planning choice not given as fact. State rationale, value/domain, sensitivity, and who must confirm it. Do not turn it into a fact by repetition.
- **HUMAN APPROVAL / CONFIRMATION** — a named question or gate for an authorized person. Default status is `pending`; never infer approval from silence.
- **UNKNOWN / NOT PROVIDED** — unresolved. Keep null/unknown and explain what evidence would resolve it; do not silently substitute a customary value.

## Runtime contract — mandatory first actions

1. Run the deterministic read-only intake helper first to recursively inventory **every file** under `/input` with SHA-256 hashes, partition `scientific_source` vs `organizer_planning_contract` vs `prior_or_candidate_plan` vs `safety_ethics_or_rubric`, extract exact `case_id` and complete `output_contract`, index price/duration/domain/approval cues, and save an honest early partial checkpoint:
   ```sh
   PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/intake_experiment_case.py /input --out /app/work/plan_intake.json --early-result /app/output/result.json
   ```
   Then inspect **every file** under `/input` recursively, in stable path order, not just files whose names look relevant. Read `/input/case.json`, `/input/task.md`, all scientific materials, and all accompanying contracts/artifacts. List each path and its parse/read status in working notes. Never infer a source's contents from a filename, abstract snippet, metadata label, or domain tag. For PDF or image sources, inspect the actual pages with available parsing/rendering/OCR tools; identify pages not machine-readable and report those limitations. Use only installed/available tools; do not claim a tool ran if it did not.
2. Read the complete `output_contract` from the actual case input. Record required filenames, keys, nesting, types, nullability, exact enum spellings, and hard constraints. Preserve `case_id` byte-for-byte/string-for-string as supplied. Do not translate, normalize, or replace IDs.
3. Before drafting, create `/app/work` notes with an input inventory, a source/contract/assumption/approval ledger, and a contract checklist. Save an early **honest partial** `/app/output/result.json` only after the full output contract and original `case_id` are known, and only in a structure satisfying that contract. If the contract or `case_id` is missing/unreadable, do not fabricate a contract-shaped result or placeholder ID; report `blocked` via the permitted runtime channel and state why. Do not save outside `/app/work` or `/app/output`.
4. Build final output against the exact contract, preserving every required field and value constraint. Include source locators, current status, uncertainties, and change/version records wherever the contract permits. If the contract prohibits extra fields, do not add them. If it allows a nested appendix, use the ledger/template described below. Validate JSON syntax and every contract field before finalizing. A partial result must remain truthful and contract-valid.
5. Do not use the internet, external search, unrelated local projects, or prepared answers. Only the provided case materials and explicitly supplied organizer contracts are evidence for case-specific claims. Do not submit benchmark answers, whiteboards, hidden tests, or claimed evaluation scores as Skill resources.

## Workflow

### 1. Establish the task and constraints

Extract verbatim (or quote with a precise locator) the research objective, requested revision, target population/material, endpoint, constraints, and decision the experiment should support. Separate facts from requests and desired outcomes. Identify whether the task is generate, revise, compare, or feasibility-only. Preserve the prior plan and its version if supplied; never overwrite it silently.

Build a gap list before plan generation. At minimum check: sample/source identity and eligibility; experimental unit and independent replicate; primary endpoint and measurement method; target contrast; available ranges and units; equipment configuration/range; material quantities; budget/currency; booking/capacity and calendar; time window; control standards; safety/ethics jurisdiction and approvals; and stopping/decision threshold. Unknown fields remain explicit. Distinguish a hard constraint from a preference.

### 2. Make the objective falsifiable

Write the primary hypothesis as a directional or contrast-based statement that can be refuted. Specify population/material, intervention or exposure, comparator, primary endpoint, measurement time point, and contrast. State the null/alternative or the exact qualitative decision rule. Only include an effect threshold, acceptance criterion, sample size, or statistical method if it is supplied or supported by an inspected source; otherwise mark it `TBD—expert/statistical confirmation required` and explain why the plan cannot yet answer that question. Avoid implying power or causality not supported by design.

Create an operational-variable table. For every independent, dependent, controlled, blocking, and nuisance variable record: operational definition, unit, measurement method, finite allowable domain, selected value(s), source/contract/assumption reference, and out-of-domain action. Use a finite set, or a closed interval with explicit step/increment and endpoint rule. State any conversion and its arithmetic. Do not use vague domains such as “standard conditions,” “appropriate dose,” or “optimize as needed.”

### 3. Select matched controls and design logic

For each control, state exactly which alternative explanation or measurement failure it tests, the treatment, expected role (not a predicted result), and decision if it fails. Consider negative/vehicle/untreated, positive/reference, blank, calibration, and dose/time controls only when relevant and actually feasible. A control is not valid merely because it is conventional. Explain why each chosen control matches the hypothesis and why omitted controls are unnecessary or unavailable. Identify randomization, blinding, blocking, batch effects, and independence at the design level; mark implementation details requiring human confirmation.

### 4. Produce three case-specific, versioned candidate plans

For each official case, create exactly three **candidate slots** (`v1`, `v2`, `v3`) when the supplied evidence permits; these are generated from the live case, never copied from a prewritten case answer. Give each a distinct design role (e.g., minimum-feasible, balanced/preferred, and higher-discrimination/robust alternative), not merely three paraphrases. Keep all candidates inside the finite sourced domains and hard organizer constraints. Compare what each can and cannot infer, required controls, resource use, elapsed/person time, budget, and principal failure risk. Identify the preferred candidate and the evidence-based reason, or say selection is blocked.

A candidate can vary only a decision that is supported by the case sources/contracts or is explicitly labeled an assumption for expert confirmation. If the evidence yields fewer than three scientifically distinct feasible options, do **not** invent options to fill a quota: retain all three version labels, mark unsupported candidates `not_generated` with the limiting evidence/gap, and set case status to `partial` or `blocked`. Never present a not-generated slot as a plan. Keep previous-plan baseline → change → rationale → source/constraint → expected inferential consequence in the version history.

### 5. Make each plan stepwise and reviewable

For each generated candidate provide ordered steps with: step ID; purpose; input/sample; action; parameter and unit; accepted finite range; equipment/material; expected artifact/output; duration and people; predecessor/dependency; QC/decision gate; source locator or explicit assumption; stop/hold criteria; and recovery/alternative. Distinguish hands-on time from elapsed incubation, queue, and analysis time. A proposed parameter is not “validated” just because a source reports it; check material, instrument, assay, scale, and context match. Do not give unsupported procedural specifics.

### 6. Ground resources, prices, booking and time

Keep scientific evidence and organizer planning contracts in separate tables. For each resource list the exact supplied identifier/name/specification, amount/units, role, availability/capacity, prospective price and currency (if present), booking window/lead time (if present), restrictions, evidence class, locator, and confirmation status. Do not label a resource “in stock,” “booked,” “approved,” “vendor quoted,” or “free” unless the source explicitly establishes that exact fact. Alternatives must have their own source/contract support and compatibility check.

Show arithmetic, not rounded unsupported totals. For each line, write `quantity × unit price = extended cost`; sum line costs by currency; show any stated fees separately; state exclusions/tax/shipping only as specified or unknown. Never combine currencies without a supplied conversion basis. For time, list each task duration, predecessor, hands-on staff count, parallelism, queue/booking assumptions, and calculate (a) person-time as the sum of `duration × people` and (b) elapsed time as the critical path through dependencies plus explicitly stated queue/calendar waits. Label derived totals and assumptions. If any input is absent, report `not estimable` and identify the minimum information needed; do not invent rates or booking availability.

### 7. Define interpretation, failure modes and alternatives

Before results exist, define how to interpret each possible observation without predicting the observation. State what conclusion is allowed, what remains ambiguous, and when to repeat, stop, troubleshoot, or switch plans. Include relevant failure modes such as contamination, no/weak signal, saturation, failed positive control, calibration drift, sample loss/insufficiency, high variability, instrument unavailability, budget/time conflict, or source/contract mismatch. For each record: observable symptom/threshold if sourced; likely causes as hypotheses; immediate safe action; whether to stop/quarantine/escalate; what evidence to capture; and a sourced alternative or a clear statement that none is established. Do not prescribe unsafe actions or bypass institutional procedures.

### 8. Append a source-grounded audit trail

Where the output contract permits, provide a per-case appendix containing: (i) inspected scientific-source register with claim-level locators and applicability notes; (ii) organizer prospective resource/price/booking contract register; (iii) the three versioned candidate slots and their full ledger; (iv) finite parameter domains; (v) worked quantity/cost/time arithmetic; (vi) validation checklist with `pass`, `fail`, `not_assessable`, or `not_generated`; and (vii) version/change log. Every scientific number, instrument range, reagent specification, and method parameter must point to an actual inspected source or be explicitly marked as an assumption. Every resource price/capacity/booking assertion must point to the organizer contract. If no source/contract is provided, record the absence; do not fill it from memory or external lookup.

### 9. Finalize and state status

Use distinct fields/statuses when the contract allows:

- `parse_status`: `ok`, `partial`, or `failed` — whether required inputs were readable.
- `case_status`: `completed`, `partial`, `blocked`, or `failed` — whether the plan satisfies the task and contract.

Status must be determined by the checks, not optimism. `completed` requires all mandatory inputs, a falsifiable objective, matched controls, source-grounded parameter domains, feasibility arithmetic, all required version candidates, risk/alternative coverage, and approvals clearly separated as pending. Missing required evidence means `partial` or `blocked`; unreadable/malformed required input means `failed` or `blocked` according to the contract. List unresolved items and next human action. Never claim measured responses, actual run, safety/ethics approval, inventory, booking, comparison advantage, or score unless directly evidenced.

## Deterministic checks and useful ledger

Use `/skills/weekly-skill/plan_ledger_template.json` as a blank, internal working ledger if compatible with the live output contract; it is a template, not a case answer. Keep exact output-contract JSON separate unless the contract explicitly permits embedding the ledger. Run both deterministic validators before finalizing:

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/validate_plan_ledger.py /app/work/plan_ledger.json
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_plan_result.py --intake /app/work/plan_intake.json --result /app/output/result.json --ledger /app/work/plan_ledger.json --strict
```

`validate_plan_ledger.py` checks finite-domain membership, three version-slot coverage, reference IDs, cost totals, time/person arithmetic, and dependency/critical-path arithmetic; `scripts/audit_plan_result.py --strict` verifies exact `case_id`, literal `output_contract` compliance, zero placeholder leaks, `/input` SHA-256 immutability, `parse_status`/`case_status` coherence, and blocks unhedged claims of actual experimental execution, physical stock, confirmed booking, or granted approval. A validator pass proves only structural/arithmetic consistency, not scientific correctness, source authenticity, safety, availability, or approval. Record all failed or unassessable checks; never make a validator appear to pass by deleting an unresolved field.

### Minimum synthetic-only interface illustration

The following is a **shape illustration only**, not an experiment, source, contract, case answer, or measured result:

```text
Input: objective + actual case files + output_contract + organizer planning contract (if supplied)
Call: invoke this Skill; inspect all inputs; return result.json plus permitted editable ledger
Output: exact case_id; contract-shaped plan; evidence classes/locators; status and uncertainty; three live-generated candidate slots or explicit not_generated slots
```

No parameter, price, duration, equipment, or case content is asserted by this example.

## Public rubric preservation

The unchanged public 16-subcriterion point structure is retained in `public_rubric.json`, derived from the guide's scoring dimensions. Its public category/subcriterion weights sum to 100; the optional public GitHub-link bonus is separate (up to 5). The available guide/meta do not expose hard-threshold values: do not guess, replace, or claim their satisfaction; preserve any thresholds supplied by the live evaluator untouched. Do not claim any score or effect.

## Validation

Before returning, check the actual output against the complete live `output_contract`: exact required keys and nesting, JSON value types, enum spellings, required files, and unchanged `case_id`. Report each contract check as `pass`, `fail`, or `not_assessable`; do not represent missing evidence as passed. Check that each falsifiable hypothesis maps to operational variables, the controls address its alternatives, each selected numeric parameter belongs to a finite sourced domain, every source/contract claim has an exact locator, each generated candidate has a distinct inferential/resource tradeoff, and all assumptions and human approvals remain labeled. Independently recalculate all quantities, unit conversions, line costs, currency totals, person-time, elapsed critical paths, and dependency cycles. Confirm that each failure mode has an observable trigger or is marked unknown, a safe hold/escalation action, and an evidence-grounded alternative or `none established`. Use the deterministic ledger validator only as a second structural/arithmetic check; never describe its pass as scientific or safety validation. If any hard contract or scientific feasibility gate is unmet, downgrade to `partial`/`blocked` as allowed and list the exact missing evidence and responsible human decision.

## Failure handling

| Symptom | Required action |
|---|---|
| Missing `/input`, `case_id`, task, or output contract | Inventory what exists; do not synthesize official case content or contract fields; produce only a permitted honest partial/blocked response. |
| Scientific source unreadable or locator uncertain | Mark source parse failure and affected claims not assessable; use no unsupported numeric parameter. |
| No resource/price/booking contract | Mark prospective terms unknown; do not estimate actual availability/quotes; time/cost may be not estimable. |
| Conflicting ranges or constraints | Show conflict with source locators; list feasible intersection if computable; otherwise block selection and ask for the precise decision. |
| Three distinct candidates not supported | Do not fabricate differences; mark unsupported slots `not_generated` and explain. |
| Arithmetic or dependency cycle fails validation | Correct the ledger or report failure; never manually assert a passing total. |
| Safety/ethics/approval uncertainty | Stop at planning gate, mark pending, identify responsible authorized reviewer; no procedural workaround. |
| Runtime/tool/budget failure | Save the last contract-valid partial output if available, state exactly what remains incomplete, and do not claim final validation. |
