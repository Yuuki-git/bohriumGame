---
name: bounded-experimental-plan
description: "Use for source-grounded, constraint-aware experimental parameter planning, comparison, and feasibility checks from the actual supplied case materials and organizer planning contracts. Produces finite parameter domains, up to three case-generated versioned candidates, explicit evidence classes, matched controls, resource/cost/time arithmetic, validation, and approval gates. Never invents case data or claims real availability, quotes, bookings, approvals, or measured responses."
---

# Bounded Experimental Plan Skill

## Mission and limits

Turn the live case's objective, inspected scientific sources, and explicitly supplied organizer planning contracts into a falsifiable, auditable experimental plan—or an honest partial/blocked result naming the missing evidence. Focus on bounded parameter optimization: traceable feasible domains, response measurement, candidate trade-offs, prospective resource/time/cost arithmetic, and decision/stop rules. This is planning, not experimentation, scientific approval, procurement, booking, inventory verification, or response prediction. Never claim a result, optimum, real stock, vendor quote, reservation, safety/ethics approval, or performance gain unless the live input directly proves it.

The three official cases are not supplied with this package. Generate each plan from the actual live case; do not embed case answers, benchmark fixtures, whiteboards, or hidden tests. This package's tests use synthetic-only arithmetic/structure fixtures and are not scientific examples.

## Required evidence vocabulary

Label every material assertion as exactly one of:

- `SOURCE_FACT`: supported by an inspected scientific/technical source. Cite file plus exact page/section/table/figure/line locator, quote or paraphrase the supported proposition, and note applicability limits. A paper's result is not automatically transferable to a different device, material, scale, or assay.
- `ORGANIZER_PLANNING_CONTRACT`: an explicit prospective resource, price, capacity, booking, or timing term supplied by the organizer. Cite exact file/field/locator. It is a planning contract only—not actual laboratory stock, vendor quotation, reservation, access, or authorization.
- `ASSUMPTION`: an explicit planning choice not provided as fact, with rationale, finite value/domain, sensitivity, and confirmer. Never disguise it as sourced evidence.
- `HUMAN_APPROVAL`: a named decision/gate for an authorized expert; default `pending`.
- `UNKNOWN_NOT_PROVIDED`: unavailable or unverified information, with the evidence/person needed to resolve it.

Never use an unreferenced scientific numeric value, equipment/material range, price, duration, safety limit, expected response, or threshold as if factual. Do not use external search/network, unrelated local projects, or memory to fill case gaps.

## Runtime protocol (do this first)

1. Recursively enumerate **every** file below `/input` in stable path order. Read `/input/case.json`, `/input/task.md`, all supplied scientific/technical materials, contracts, and artifacts. For each path record read/parse status, file type, and any parsing limitation in `/app/work/input_inventory`. Inspect actual PDF/image pages using available tools (not a filename or abstract); mark non-readable pages and source claims they cannot support. Use only available tools and never claim an unrun parser/OCR step.
2. Parse and preserve the complete `output_contract` from the actual case. Record all required keys, nested shapes, types, enum values, nullability, exact values, and file/artifact requirements in a contract checklist. Preserve `case_id` exactly, without translation or normalization. If either is missing/unreadable, do not invent a placeholder ID or contract-shaped response.
3. Before substantive planning, create working notes under `/app/work`: input inventory, evidence/assumption/approval ledger, gap list, and contract checklist. Only after the contract and exact `case_id` are known, save an honest **contract-valid partial** to `/app/output/result.json` if the contract permits. Work only under `/app/work` and `/app/output`; keep final editable artifacts there too. If output location/contract is disallowed or unknown, report the blocker through the permitted runtime channel instead of fabricating output.
4. Do not access the internet, use prepared answers, or assume contents from labels. Do not submit formal case outputs, benchmark answers, hidden tests, or comparison whiteboards as Skill resources.

## Workflow: bounded planning and optimization

### A. Extract task and gaps

Quote the objective and task type (`generate`, `revise`, `compare`, `feasibility-only`) from the case with a locator. Extract target material/population, intended decision, primary endpoint, constraints, preferences, and any provided baseline version. Preserve a supplied baseline and its version; do not overwrite it silently. Make a gap list covering, as applicable: sample/source identity and eligibility; experimental unit and independence; primary endpoint and measurement method/time; contrast; all parameter names/units/domains/steps; equipment configuration/range; material quantities/specifications; controls; budget/currency; resource capacity and booking window; calendar/time window; safety/ethics jurisdiction and approvals; and stopping/decision criteria. Unknown remains explicitly unknown. Separate hard constraints from preferences.

### B. Falsifiable objective and finite domains

State a refutable hypothesis/contrast with material/population, intervention, comparator, endpoint, measurement time, and allowed interpretation. State the null/alternative or decision rule only to the extent the case/source supports it. Mark unsupplied effect size, acceptance threshold, sample size, power, statistical method, and precision as `TBD—confirmation required`; do not fabricate them.

Build an operational variable ledger for independent, dependent, controlled, blocking, and nuisance variables. Each entry must include identifier, definition, unit, measurement method, allowable **finite** domain, selected value(s) only if supported, evidence class/reference, and out-of-domain action. A domain must be a finite enumerated set or a closed interval with explicit increment and endpoint rule, or another explicitly bounded/discrete contract domain. Record unit conversions and arithmetic. Intersect all sourced constraints; if units, applicability, or limits conflict, show each locator and the intersection/calculation. If not computable, block parameter selection. Never use vague domains such as “standard conditions” or “optimize as needed.”

### C. Controls and design validity

For each feasible control identify the exact alternative explanation or measurement failure it addresses, matching treatment, role (not a predicted result), and failure decision. Consider untreated/vehicle/negative, positive/reference, blank, calibration, dose/time controls only when relevant and supported as feasible. Explain why chosen controls match and why omitted controls are unnecessary or unavailable. Describe randomization, blinding, blocking, batch handling, and independent experimental unit only at the evidence-supported level; mark implementation details for human confirmation. Do not imply causal inference or power beyond the design.

### D. Three live-generated versioned candidates

Create candidate slots `v1`, `v2`, and `v3` **for every case**. Generate each only when inspected case evidence and contracts support a scientifically meaningful distinct choice. When generated, use distinct roles where applicable (for example minimum-resource, balanced, and higher-discrimination/robust), explain the real design difference and inferential consequence, and keep every selected value inside the finite sourced domains and hard organizer constraints. Compare controls, response interpretability, resource use, person-time, elapsed time, cost by currency, and key failure risk. Make a preferred selection only if evidence and stated decision criteria justify it.

Do not fill an unsupported slot with a made-up plan. Preserve its version label and mark it `not_generated` with the specific limiting evidence/gap; set overall case status to `partial` or `blocked` as warranted. Track baseline → change → reason → evidence/constraint → expected inferential consequence for each version. A version is not an observed experiment or result.

### E. Stepwise plan

Every generated candidate has ordered, dependency-linked steps. Each step records: step ID and purpose; sample/input; action; parameter, unit, and accepted finite range; equipment/material; expected artifact/output; duration and people; hands-on versus elapsed/queue/analysis time; predecessor; QC/decision gate; exact evidence locator or labeled assumption; hold/stop criteria; and safe recovery/alternative. Distinguish a proposed parameter from one validated for the live lab. Do not add unsupported procedural specifics.

### F. Prospective resources, costs, and times

Keep scientific sources and organizer planning contracts in separate registers. For each resource include supplied ID/name/specification, amount/unit, role, capacity/availability term, prospective price/currency, booking window/lead time, restrictions, evidence class, exact locator, and confirmation status. Leave absent terms unknown. Never call an item available/in stock, free, booked, vendor-quoted, or approved unless explicitly verified by input.

For each cost line show `quantity × unit price = extended cost`, with units. Sum only same-currency line items, state provided fees separately, and do not infer taxes, shipping, discounts, or currency conversion. If a term is absent, mark total `not estimable` and list the minimum missing input. For time, list duration and predecessor for every task, hands-on people, parallelism, queue/booking assumptions; calculate person-time as `duration × people` summed over tasks and elapsed duration as the dependency critical path plus explicitly provided/assumed waits. Label derived totals and every assumption. If needed values are missing, report `not estimable` rather than making up a rate or booking.

### G. Interpretation, risk, and safety gates

Before results exist, define allowed interpretations for possible observations; do not predict observations. For each relevant failure mode specify observable trigger/threshold if sourced (else `unknown`), likely causes explicitly as hypotheses, immediate safe hold/troubleshooting action, stop/quarantine/escalation decision, evidence to capture, and a sourced alternative—or `none established`. Address as relevant: contamination, weak/no signal, saturation, failed positive control, calibration drift, sample insufficiency/loss, variability, instrument unavailability/error, resource/budget/time conflict, source mismatch, and contradictory indicators. Never bypass institutional procedures. List safety, ethics, access, equipment compatibility, material handling, and expert review gates with named decision-maker role if known and status `pending` until evidenced.

### H. Audit trail and validation

Where the live output contract allows, include a case appendix with: inspected source register and claim-level locators/applicability; separate organizer-contract register; finite domains; all three version slots and full plan ledgers; quantity/cost/time arithmetic; validation checklist; unresolved items; and change log. Keep exact contract shape—never add fields if prohibited. Check independently: case ID, every contract key/type/enum, source locators, all selected values within finite domains, evidence labels, three candidate slots/statuses, candidate distinctness, resource terms, arithmetic/unit/currency consistency, dependency acyclicity and critical path, and risk/approval completeness. Use the package ledger validator only for structural/arithmetic checks. Its pass cannot prove scientific correctness, source authenticity, applicability, availability, safety, or approval. Report each check as `pass`, `fail`, `not_assessable`, or `not_generated` where permitted; do not delete unresolved entries to make checks pass.

### I. Status and finish

Keep `parse_status` (`ok`, `partial`, `failed`) distinct from `case_status` (`completed`, `partial`, `blocked`, `failed`) where the contract allows. `completed` requires readable required inputs, falsifiable objective, matched controls, evidence-grounded finite domains, feasible resource/cost/time arithmetic or a clearly contract-supported not-applicable finding, required candidate coverage, risk/alternative handling, and approvals explicitly separate and pending as appropriate. Missing required evidence means `partial`/`blocked`; unreadable or malformed required input means `failed`/`blocked` as contract permits. List exact unresolved questions, next action, and responsible human role. Never claim measured responses, experiments, approval, inventory, booking, baseline comparison, score, or superiority without direct evidence.

Validate final JSON syntax and all contract requirements; keep `case_id` exactly unchanged. Save any permitted partial early, then update incrementally. If tools/time fail, preserve the last contract-valid partial and state what remains incomplete.

## Local reusable resources

- `templates/plan_ledger_template.json`: blank internal planning ledger; never a live case answer. Keep it separate from strict `output_contract` JSON unless that contract explicitly permits embedding it.
- `scripts/validate_plan_ledger.py`: deterministic structural, finite-domain, evidence-reference, cost arithmetic, time dependency/critical-path checks. `tests/test_validator.py` uses only synthetic fixtures and checks the blank template plus finite-domain, arithmetic, and dependency guards. A pass is not a scientific/safety review.
- `public_rubric.json`: verbatim public category/subcriterion point structure transcribed from the available guide. The guide/meta expose no hard-threshold values; do not infer or claim threshold satisfaction. Any thresholds in a live evaluator remain untouched.

## Validation

Before finalizing a live plan, check the contract and case ID; every input/source and locator; all candidate versions and their supported distinctions; finite parameter membership; cost/currency arithmetic; time/person-time and dependency graph; resource constraints; response/measurement definitions; risk and approval gates. Independently recompute figures from source values. The local validator checks structure and arithmetic only; it cannot validate scientific correctness, source authenticity/applicability, equipment availability, safety, ethics, or actual laboratory feasibility.

## Failure modes and safe degradation

- **No evidence for parameter domain:** retain the variable as unknown and do not select an operational setting.
- **Prospective contract mistaken for actual availability:** keep it labeled prospective and request local confirmation.
- **No feasible candidate:** explain the constraint intersection and stop; do not relax hard limits silently.
- **Missing price/time operands:** report totals as not estimable rather than inventing rates.
- **No measured response data:** do not fit an optimizer or claim a predicted optimum; provide only a bounded proposal if supported.
- **Approval or safety condition unknown:** block execution and name the required approval artifact/role.
- **Schema or tool failure:** preserve the last contract-valid partial and state exact unfinished checks.

## Minimal call illustration (shape only)

Input: actual case files + organizer prospective contracts + complete case output contract. Invoke this Skill; inspect all input files; write work notes; build a live-source-grounded plan or a partial/blocked result; validate; return the contract-shaped `result.json` with exact `case_id`. This is an interface illustration only, not an official example, source, answer, experiment, parameter, price, or result.
