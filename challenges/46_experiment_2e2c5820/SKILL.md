---
name: experimental-feasibility-audit
description: Audit versioned experimental plans against supplied scientific sources and explicit equipment, materials, booking, sample, parameter-domain, timing, ethics, and safety evidence. Use when asked whether a study plan can proceed, what blocks it, or what must be verified before sign-off. Return traceable, contract-compliant findings; never treat prospective arrangements as actual inventory, approval, or measured outcomes.
---

# Experimental Feasibility Audit

## Purpose and limits

Use this Skill to audit the feasibility of supplied experimental plans, not to execute experiments, perform data analysis, write a literature review, or invent a better protocol from unsupported assumptions. The question is whether each plan version is supported by the supplied evidence and constraints, what is blocked, what is conditional, and exactly who must verify or approve each unresolved item.

Use only the supplied case/task materials and local tools. Do not use external network searches or prepared answers. Do not infer facts from a file name, domain label, case title, or expected result. Scientific sources can support scientific or technical claims; they do not by themselves establish current local inventory, bookings, purchasing, sample availability, or approval.

Never describe an organizer's prospective planning contract as actual lab inventory, a vendor quote, an executed booking, an approved safety/ethics status, or a guarantee of future experimental outcomes. Do not invent resources, dates, prices, lead times, yields, sample counts, approvals, test results, or benchmark scores.

## Required runtime and output discipline

When running in the official case environment:

1. Run the read-only deterministic intake helper first to hash and enumerate the complete `/input` tree (including nested files, spreadsheets with formula inspection, and PDFs), partition candidate plan versions vs supplied sources vs prospective organizer contracts vs ethics/safety records, extract the exact `case_id` and complete `output_contract`, and write an honest early partial checkpoint:
   ```sh
   PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/intake_feasibility_case.py /input --out /app/work/feasibility_intake.json --early-result /app/output/result.json
   ```
   Enumerate the complete `/input` tree, including nested files and non-document attachments. Record each path and type in `/app/work`; distinguish “listed” from “inspected.” Do not make a case conclusion from names or summaries.
2. Read `/input/task.md` and `/input/case.json` in full, especially the **entire** `output_contract`: required fields, types, enums, nested constraints, nullability, additional-property rules, and result shape. Preserve the exact original `case_id` value and type. Do not rename, omit, or replace contract fields. Put the audit in the contract's intended fields; add no unpermitted keys where the schema disallows them.
3. After reading the complete contract, save an honest **partial** `/app/output/result.json` promptly, before detailed review of all remaining materials. The partial must preserve `case_id`, satisfy the output schema if the contract allows a partial/status representation, and state which listed items have and have not been inspected. Never label incomplete work complete merely to satisfy an enum. If the contract does not permit a truthful partial value, record the limitation in `/app/work` and still produce the most honest contract-conforming partial that is allowed.
4. Then read every other supplied item in full to the extent the available parser permits; inspect original sources, not just pre-extracted summaries. For PDFs, inspect extracted text and use page rendering/OCR for material that is image-only, ambiguous, or table/figure-dependent. For spreadsheets, inspect relevant sheets, cells, formulas, units, and hidden/omitted regions when tools expose them. Record unreadable pages/regions. Do not make a final case conclusion until the entire input set has been assessed or each limitation is recorded.
5. Keep intermediate notes and validation material under `/app/work`; put final runtime artifacts under `/app/output`. Do not modify `/input` or the installed Skill. Do not make network calls or install dependencies. Update the partial result as work progresses.
6. Before finishing, write `/app/output/result.json` with every original output-contract field and the exact `case_id`, then run the deterministic feasibility contract and epistemic-boundary auditor until `"passed": true`:
   ```sh
   PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_feasibility_result.py --intake /app/work/feasibility_intake.json --result /app/output/result.json --strict
   ```
   The auditor validates JSON parsing, exact `case_id` and literal `output_contract` compliance, zero placeholder leaks, `/input` SHA-256 immutability, `parse_status`/`case_status` coherence, exact human sign-off role and locator on every blocker, structured arithmetic recomputation, and prospective-contract boundary discipline. If schema validation is impossible, state why in the allowed status/uncertainty field and preserve a valid JSON result. Do not silently omit failed or unreadable inputs. Keep a concise change record in an allowed result field or `/app/work`.

If `/input` or a required file is absent, unreadable, or the output contract is missing, say so explicitly. Do not pretend the case was run, a complete evidence audit was achieved, or a schema check passed. A schema-valid honest partial is preferred to a fabricated complete answer.

## Evidence and claim ledger

Create a manifest and a traceable claim ledger for **each candidate plan version**. Use stable IDs such as `P1-C07` (plan claim), `S03` (supplied scientific/technical source), `K02` (prospective organizer contract), and `R04` (requirement or stated threshold). Keep the actual source path and locator behind every ID. A useful locator is:

- PDF: file path + printed page (and PDF page if different) + section/table/figure/equation;
- DOCX/Markdown/text: file path + heading + paragraph or line range;
- spreadsheet: file path + sheet + cell/range, noting whether the value is a formula or displayed value;
- JSON: file path + JSON Pointer;
- image: file path + page/panel/region and OCR/render limitation.

For every plan claim (at minimum every claim material to feasibility), capture the plan version, claim ID, a short faithful quotation or precise paraphrase, its locator, evidence/requirement ID and locator, evidence class, assessment, effect on feasibility, and any calculation or human confirmation required. Do not use a citation without checking that the cited locator exists. If a claim cannot be mapped to a source, mark it unsupported/unknown rather than filling the gap from memory.

Use these evidence classes consistently:

1. **Supplied source fact** — explicitly stated in an inspected scientific, technical, policy, inventory, or historical record. State what the record establishes and its date/scope. A paper's reported equipment or protocol does not establish the current availability of that equipment locally.
2. **Prospective organizer contract** — an explicit scenario/organizer planning commitment or conditional resource, cost, booking, or supply term. Quote its conditions and label it prospective throughout; it is not proof of actual inventory, a vendor quote, an executed purchase, a confirmed booking, or approval.
3. **User/plan assertion** — asserted by the user or candidate plan without independent supplied evidence. It may be a design requirement or assumption, not verified availability or approval.
4. **Unknown** — absent, unreadable, underspecified, not locatable, or not established by the supplied evidence. Record the exact missing proof needed.
5. **Contradiction** — two supplied statements conflict, or the plan's requirements cannot simultaneously be met under the supplied numeric constraints. Cite both sides; do not resolve by silently preferring one.

Do not collapse evidence class into feasibility status. A prospective contract can support conditional feasibility but cannot turn a pending condition into a confirmed fact. A source-confirmed scientific range can be relevant evidence but does not automatically validate a local SOP or approval.

## Workflow

### 1. Establish scope and version identity

Extract the objective, testable question, primary hypothesis, independent/dependent variables, controls/comparators, steps, decision/readout criteria, and safety/ethics implications from each plan. Preserve version labels and exact source locators. Verify which of the three candidate versions are actually supplied; do not invent a missing version or assume that a version number means it supersedes another. Compare versions explicitly, identifying changed claims and constraints with both locators. Assess each version against the same supplied hard thresholds and requirements.

If the input contains an original public 16-item rubric or hard thresholds, preserve them unchanged: use the exact criteria, order, wording, and numeric thresholds supplied. Do not rewrite, reweight, normalize, supplement, or infer thresholds, and do not fabricate rubric scores. If the rubric or thresholds are absent, report that gap and do not reconstruct them from memory. A feasibility conclusion is not a substitute for the original rubric.

### 2. Equipment and facilities

For every equipment/facility need, compare the plan's exact requirement against supplied evidence for make/model/version where specified, capability, operating range, accuracy/precision/resolution, calibration/qualification, required accessories/consumables, compatibility, location/access, operator requirements, capacity, and availability window. Record all dimensions actually stated; missing specs remain unknown. State a contradiction only where the supplied requirements and supplied capability demonstrably cannot overlap. Treat unverified access, maintenance, calibration, accessory fit, training, or booking as a condition or unknown, not as present.

### 3. Materials and procurement

For each material/reagent/consumable, compare identity, grade/specification, concentration or format, quantity, lot/batch constraints, storage/expiry, supplied quantity, lead time, and any stated price. Match units before calculating. Distinguish a prospective organizer supply/purchase term from an actual inventory record, vendor quote, purchase order, delivery, or validated lot. Do not estimate missing prices or lead times. Identify whether an explicit supply term can meet the plan's dated need, and list any unmet condition.

### 4. Schedule, bookings, and contracts

Break the schedule into only evidenced components: setup, hands-on work, instrument occupancy, waits/incubations, handoffs, readout turnaround, booking windows, procurement lead time, and approval dependencies. Calculate totals only from supplied durations and stated dependencies. Treat parallel work as parallel only if the source confirms it is feasible and the relevant capacity/booking permits it. Compare explicit required dates/windows with explicit booking/contract terms; if either side is missing, state unknown. A prospective booking/contract is conditional, not confirmation of a real facility calendar or executed service.

### 5. Samples and storage

For each sample type, identify the stated source, eligibility/collection route, independent biological unit, required and available counts, replicate structure, controls, collection timing, storage/transport conditions, chain of custody, consent/permissions, and disposal where applicable. Keep biological replicates distinct from technical replicates. Calculate requested counts only from supplied plan numbers; never invent attrition, yield, recruitment rate, or extra reserve samples. Compare explicit count and storage requirements against explicit supplied capacity and timeline. Unknown sample provenance, count, custody, stability, or permission remains unknown and may block start.

### 6. Finite parameter domains and exact arithmetic

Extract the finite permitted domain exactly as supplied: discrete allowed values, enumerated settings, bounded intervals, step sizes, units, boundary inclusivity, tolerances, and any per-version restrictions. Do not convert a finite set into a continuous range, interpolate values, infer a tolerance, or accept an out-of-domain value without an explicit supporting source and required sign-off. Check every planned setting and relevant boundary against the stated domain. If a planned value or domain is missing, classify it unknown.

Calculate resource/time/sample totals only when all operands and their units are supplied. Show a reproducible equation, every input value with its evidence locator, units, conversion, and result. Preserve precision; avoid unrequested rounding. Do not insert contingency, yield, utilization, waste, or safety factors unless the input supplies them. Independently recompute critical arithmetic before finalizing. Label calculated outputs as derived arithmetic, not observations or measured outcomes.

Examples of acceptable calculation structure (not case data): `required units = explicit units per run × explicit number of runs`; `total scheduled hours = sum of explicitly stated occupied intervals`; `required samples = stated number per group × stated number of groups`, adding controls or repeats only if the plan specifies them. If an operand is absent, state that the calculation cannot be completed instead of substituting a typical value.

### 7. Ethics and safety

Determine from supplied evidence whether the plan involves human participants/samples, animals, hazardous agents/materials, personal or sensitive data, or other regulated work. For each applicable approval, record the exact committee/role or institutional route named in the materials, required document, status, scope, validity period, and the evidence locator. Call an approval **approved** only when an inspected record explicitly shows current approval for the relevant work. A plan statement, proposed application, organizer contract, or generic policy is not approval. If status or applicability is missing, mark unknown and block the affected work pending the appropriate institutional review. Do not guess approval timelines or issue experimental execution directions for unapproved hazardous work.

### 8. Feasibility classification, blockers, and risk treatment

Classify each plan version independently using the following plain-language outcomes:

- **Feasible on supplied evidence** — all stated hard constraints relevant to starting are supported by applicable supplied evidence; no material unknown or contradiction remains. This is an evidence-bounded assessment, not certification or safety approval.
- **Conditionally feasible** — no unresolved fatal contradiction is shown, but named, verifiable conditions must be met before the affected work can start. State the condition, evidence needed, owner/approver role, and gate/milestone.
- **Not feasible under supplied constraints** — at least one sourced hard constraint is contradicted or a supplied finite-domain/capacity constraint is demonstrably violated. Cite the exact conflict and quantify it only when supplied numbers allow.
- **Indeterminate** — a material missing or unreadable input prevents deciding whether the plan can proceed. Name the uncertainty and the minimum evidence required to resolve it.

For every blocker, write: affected plan version/step/claim; locator(s); whether it is a hard blocker, conditional gate, or risk; consequence if unresolved; concrete verification or redesign action; exact human sign-off role (and named person only if supplied); required artifact/decision; and the point before which sign-off is needed. If the approver identity is not supplied, name the appropriate role/committee generically and explicitly mark the identity as not provided. Do not write only “confirm with an expert.”

For risks, state trigger, consequence, detection/stop condition, and a mitigation or fallback that is actually supported by supplied materials. Label a newly proposed mitigation as a proposal, not as an available resource or validated workaround. If no supported fallback exists, say so and route the decision to the exact institutional/technical owner. Keep unknowns separate from contradictions and from material unreadability.

### 9. Concrete case appendix and independent validation

When the runtime case supplies actual scientific source records, prospective organizer contracts, and three versioned candidate plans, build a case-specific appendix from those actual inputs (within the output contract):

- source register with the actual record identity and exact locators;
- contract register with every relevant condition and explicit prospective status;
- all supplied plan versions with version/claim locators and a change comparison;
- the exact finite parameter domains and each candidate's tested settings;
- an arithmetic ledger showing only input-backed calculations; and
- a validation checklist recording coverage, unresolved evidence, and human sign-offs.

This is a procedure, not a prewritten case answer. If any expected source, contract, plan version, parameter domain, or numeric operand is missing, name it as missing and do not create a substitute. Do not claim that a plan was experimentally validated or that any future result was measured.

Before returning, independently check: every `/input` item appears in the manifest; all three versions are present if supplied; every material plan claim has a locator or is marked unknown; each prospective contract remains clearly conditional; every equipment/material/time/sample requirement has a comparison; finite domains and supplied hard thresholds are unchanged; calculations recompute from cited values and units; approvals are not inferred; blockers include exact human sign-off; and each conclusion follows from cited evidence. Then validate the output schema and case ID as described above.

## Result content and matrix

Use the output contract's schema and field names exactly. Where the schema permits, the audit should contain:

- preserved `case_id`, run status, inspected-input manifest, and concise overall conclusion;
- a separate assessment for every supplied candidate plan version;
- hypothesis/variables/controls/steps/readout, with source locators;
- claim-to-evidence ledger, equipment/material/schedule/sample/parameter/ethics/safety checks;
- explicit calculations and units, blockers, risk/mitigation, unresolved unknowns/contradictions, and exact human sign-offs;
- uncertainty and limitations, change record, and schema-validation state.

If the schema is restrictive, map this content into its intended fields rather than changing the schema. Use the bundled blank `feasibility-matrix.csv` as a reusable worksheet; it is a header-only template and contains no case facts. In runtime, create an output copy only if the contract permits an accompanying matrix or the result can reference it. Never substitute the blank worksheet for the required JSON result.

## Validation

- Preserve the actual case ID and every required output-contract key, type, and enum.
- Account for all source, resource-contract, plan-version, and parameter-domain inputs; record each unreadable/missing item.
- Recalculate every feasibility number from cited operands, units, and formula.
- Compare equipment, material, booking, sample, and parameter constraints against the same plan version and exact condition.
- Keep prospective contract scenarios distinct from actual inventory, quotes, approvals, and measured results.
- Every blocker has a locator, consequence, action, and approval gate; unknown is not silently treated as pass.
- No experimental execution, safety approval, or future response is claimed without direct evidence.

## Failure modes

| Situation | Required handling |
|---|---|
| Missing or contradictory plan/resource evidence | Preserve the actual source conflict or missing locator; classify the affected check as unknown/blocked and ask for the exact item. |
| Prospective organizer contract only | Treat it as a planning constraint, not evidence of an actual booking, purchase, lab inventory, or approval. |
| Parameter/price/time operands incomplete | Do not calculate a numeric estimate; state which operands and units are missing. |
| No feasible plan under the supplied hard constraints | State that no feasible candidate was evidenced; identify the exact conflicting constraints and route redesign/sign-off. |
| Safety/ethics approval absent | Do not infer approval or recommend starting; identify the responsible role and required artifact. |
| Long document, parser failure, or version ambiguity | Save a partial result and name unreadable ranges/versions; do not mark those checks passed. |
| Budget or tool interruption | Preserve the last contract-valid checkpoint and completed ledger rows; report unfinished checks and resume only from validated evidence. |
