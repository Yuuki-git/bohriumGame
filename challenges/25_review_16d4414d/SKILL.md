---
name: paper-argument-audit
description: Review a supplied scientific manuscript for source-grounded claim–evidence reasoning and cross-section consistency. Use when asked to audit claims, evidence, inference, methods/statistical reporting as relevant, or promises/results alignment; not for language polishing, plagiarism or misconduct decisions, reference formatting, raw-data reanalysis/statistical recalculation, or publication strategy.
---

# Paper Argument and Cross-Section Audit

## Purpose and boundaries
Produce a review a human can verify directly against the supplied materials. Focus on author claims, evidence, reasoning, and consistency across abstract, introduction, methods, results, discussion, tables/figures and conclusion. Avoid summary-as-review: every reported finding must identify the exact source span, explain why it matters, and propose an actionable revision or verification step. A clean pass is not a claim that the paper is error-free.

Do not invent a flaw to fill a category. Examine the six common facets—factual claims, citation support, method fit, statistical reporting, argument chain, and scholarly norms—only where the actual task and available source make them applicable. Stay within the user's requested scope. Do not perform language polishing, plagiarism detection, misconduct adjudication, reference-format checks, raw-data reanalysis or statistical recalculation, or journal/submission strategy. Do not browse the web unless the actual task explicitly authorizes it and tools authorize it; default is no network. A citation's support cannot be independently established from its bibliographic entry alone: mark it pending unless the cited source is actually supplied or accessible within authorized inputs.

## Harbor runtime contract

1. Read `/input/case.json`, `/input/task.md`, and enumerate and inspect every file under `/input` before reviewing. Read the full contents of every supplied manuscript, task, rubric/facets, source evidence, and contract. For PDFs, use the provided parser/render/OCR tools as appropriate; report exactly what was parsed or visually inspected. Never claim to have read a figure, table, appendix, or PDF page that was not actually accessible. If a file is truncated, unreadable, image-only, or too large to inspect completely, record the affected range and limit the review to inspected content.
2. Read `case_id` and the entire `output_contract` object verbatim, including every nested field, type, allowed enum, and required literal. Treat the actual current task and materials as authoritative; ignore stale discipline labels or legacy metadata when they conflict. Do not omit, rename, flatten, normalize, or replace any contract fields. Produce the required shape exactly. If the contract is absent or ambiguous, do not manufacture a default schema: report the ambiguity and preserve supplied identifiers and values as far as possible.
3. Work under `/app/work`. Early checkpoint: after input inventory and contract extraction, save a valid honest `partial` result at `/app/output/result.json` using the actual contract shape; update it as evidence is checked. Never put prepared case answers in this Skill. Do not fabricate missing inputs, quotations, references, metrics, status, or tool results.
4. Keep a working claim/evidence ledger and verification ledger. Save concise partial findings promptly, then revise them after cross-section checks. Final result belongs at `/app/output/result.json`; preserve all original `output_contract` fields and `case_id` exactly as required. Include a change record and human-review handoff where the contract permits. If there is no contract slot, do not silently add keys that would violate its schema; include them in an allowed narrative field or mark the limitation.

## Workflow

### 1. Establish scope and source inventory
Record input file paths, file types, versions/identifiers if provided, readable portions, and task-specific review facets. Separate task requirements from manuscript assertions and from any rubric. Note missing sections, references, figures, tables, appendices, or inaccessible evidence. If the task supplies concrete case-specific facets and typed finding requirements, use those faithfully rather than imposing a generic rubric.

### 2. Extract claims with attribution
Identify only review-relevant claims, especially claims in the abstract, introduction, results, discussion, and conclusion. For each, capture a short exact quotation and precise location, then tag its role:
- `author_claim`: presented as the authors' own finding or interpretation;
- `cited_claim`: explicitly attributed to another source;
- `hypothetical`: explicitly conditional, illustrative, or a stated assumption;
- `unclear_attribution`: source/voice cannot be resolved from the available text.

Preserve qualifiers, population, timeframe, outcome, comparison, and uncertainty. Do not turn a hypothesis, planned analysis, counterfactual, limitation, or quoted position into an asserted result. Where attribution is unclear, request clarification rather than alleging contradiction.

### 3. Match claims to evidence
For each important claim, find the nearest supporting evidence and any relevant contrary or qualifying evidence in the supplied materials. Record whether evidence is direct, indirect, absent from inspected material, or inaccessible. Compare the strength and scope of the wording with design, sample/context, measures, reported results, and stated limitations. For citations, assess only what can be verified from supplied text/source; do not infer the cited paper's contents from its title or citation formatting. Distinguish:
- demonstrable contradiction or factual mismatch;
- support not shown in the available material;
- inference stronger than the presented evidence;
- plausible alternative explanation or omitted premise;
- suggestion that could improve clarity but is not a demonstrated defect.

“Not found in inspected material” is not equivalent to “does not exist.”

### 4. Trace the inference chain
For candidate issues, write the minimal chain `premise/evidence → inferential step → claim`. Test whether the stated design can answer the research question, whether an implicit assumption is needed, whether association is being represented as causation, whether competing explanations are acknowledged where material, and whether the conclusion outruns the presented evidence. Do not recalculate statistics or reanalyse raw data. Report a statistical-reporting issue only when an inconsistency or omission is directly visible in supplied reporting and relevant to interpretation; otherwise mark it unassessed or pending.

### 5. Cross-section consistency pass
Build a compact alignment table for applicable elements:
- introduction question/promise ↔ methods and results delivered;
- abstract ↔ body results and conclusion;
- method/population/measure/timepoint ↔ reported results;
- table/figure label, direction, units, denominator, and timepoint ↔ corresponding prose, only if the source was actually inspected;
- results ↔ discussion/conclusion strength and scope;
- limitations ↔ claims that rely on the limited aspect.

Compare like with like. A change in terms is not a contradiction unless it changes the population, variable, direction, denominator, timeframe, or inference. Check deliberate controls, subgroup contrasts, sensitivity analyses, conditional scenarios, and attributed views before raising inconsistency. Link related observations under one finding when they describe the same underlying issue; do not inflate counts by duplicating it.

### 6. Validate each candidate finding
Before reporting, verify: (a) exact quotation exists in the read source; (b) location resolves to the span; (c) evidence is relevant and not contradicted by an overlooked qualifier; (d) attribution is correct; (e) issue is in scope; (f) severity is justified; and (g) the proposed fix is concrete. If a candidate fails, remove it or downgrade it to a clearly labeled pending check. Do not claim categories were checked if they were not applicable or not inspectable.

### 7. Prioritize and produce final report
Use severity based on impact, not count or tone:
- `critical`: directly undermines the central result/conclusion or makes the core inference untenable on the presented record;
- `major`: materially weakens a principal claim, important inference, or promised analysis; correction may require substantial evidence or reframing;
- `moderate`: localized but consequential gap or inconsistency; a targeted clarification, qualification, or analysis/reporting correction may resolve it;
- `minor`: limited effect on interpretation, traceability, or a secondary claim; narrowly fixable;
- `advisory`: optional improvement without an established defect (never present as an error).

State impact explicitly (which claim or interpretation changes, and why), and indicate whether the issue seems fixable by wording, needs evidence/reporting clarification, or requires author/human verification. Do not conflate severity with confidence. Confidence is `high`, `medium`, or `low` and reflects source completeness and decisiveness; use pending/unknown where the contract defines it, never silently substitute a default enum.

## Finding fields and evidence anchors
Follow the case's `output_contract` exactly. Where its schema allows, each finding should contain:
- stable `finding_id` (e.g. `F01`, unique within case);
- `category` and `severity` using only the contract's accepted values;
- `claim_role` and concise claim description;
- `location`: file plus page/section/subsection/paragraph, table/figure/row/cell or line/character range as actually available;
- `quote`: a brief verbatim anchor from the source (retain wording and qualifiers; avoid long reproduction);
- `evidence`: corresponding source location/quotation, or explicitly `not located in inspected material` / `unavailable`;
- `reasoning`: the premise-to-claim gap or inconsistency and its consequence;
- `impact`: effect on central/secondary conclusion, interpretation, or reproducibility;
- `fix_suggestion`: an executable next step (e.g. specify the missing comparison/timepoint, align the denominator, qualify “causes” to an association, or identify which result must be reported); never generic “strengthen logic”;
- `confidence`, `verification_status`, and any needed `human_review` / `pending_reason`.

Anchor hierarchy: exact page and paragraph/sentence; section plus table/figure/cell; line numbers if source-provided; otherwise section/subheading and paragraph ordinal with a short exact quote. Give enough context to disambiguate repeated text. Do not invent page/line numbering. For OCR-derived text, label the anchor as OCR-derived and quote only text checked against the rendered source when possible.

## Status, ledger, and uncertainty
Keep `parse_status` (`ok` / `partial` / `failed`, if present) separate from `case_status` (`completed` / `partial` / `blocked` / `failed`, if present). Use the actual contract's enums if different. Status is evidence-based: `completed` only when all required source materials and requested checks were completed; `partial` when some review was possible but inputs/checks are incomplete; `blocked` when a required input or tool prevents meaningful completion; `failed` for execution failure. Preserve exact contract literals and types. Unknown/not reported means unknown/not reported, not false, zero, an empty substitute, or a definite error.

Maintain an explicit verification ledger where permitted, one row per review facet or required check, with `pass`, `fail`, `pending`, `not_applicable`, or the contract's exact vocabulary; state the inspected source and reason. `pass` means checked with no finding in the inspected scope, not proof of correctness. Track unchecked categories and missing files. A change log should briefly say what was added, revised, downgraded, or removed and why. Include `human_review` for unresolved source attribution, inaccessible citations/figures, ambiguous metrics, OCR uncertainty, or a judgment that depends on domain expertise.

## Validation
Before finalizing, confirm all of the following:
1. Exact `case_id` retained and every `output_contract` key, nested structure, type, literal, and enum honored.
2. Every finding maps to a real source anchor and short verbatim quote; no fictional text, issue, evidence, or rubric.
3. Author claim, cited claim, hypothetical, and unclear attribution are distinguished.
4. Claim and same-target evidence are connected; reasoning and impact are explicit.
5. Cross-section comparisons cover only applicable and actually inspected material; deliberate controls/qualifiers are not misreported.
6. Six common facets are dispositioned as applicable, pending, or not assessed—never forced into an irrelevant case.
7. Severity and confidence are separate and explained; suggestions specify an actionable change/check.
8. Status, uncertainty, missing inputs, partial coverage, and change/human-review records are honest and contract-compatible.
9. No forbidden task (polishing, plagiarism/misconduct adjudication, formatting, recalculation/reanalysis, submission strategy) was performed.

## Failure modes and degradation
| Symptom | Cause | Action |
|---|---|---|
| PDF text missing or OCR uncertain | Scan, extraction failure, or unreadable figures | Try authorized parser/OCR/render tools; state inspected pages and OCR uncertainty; mark affected claims pending and case partial/blocked as appropriate. |
| Citation's actual content unavailable | Only a reference entry or in-text citation was supplied | Do not search by default or assert support/failure; mark citation support pending and name the exact source needed. |
| Long manuscript or response budget near limit | Full text exceeds the inspection budget | Inventory all files first; use section-wise claim ledger and prioritized cross-section passes; disclose uninspected ranges; do not claim full review. |
| Section, figure, table, or appendix absent | Input is incomplete | Mark relevant checks not assessable, identify missing source, preserve partial result. |
| Conflicting statements may refer to different scopes | Population, subgroup, timepoint, outcome, or attribution differs | Compare qualifiers and context; merge only if same target; otherwise report ambiguity for human review rather than contradiction. |
| Contract schema unclear or incompatible with requested fields | Missing/underspecified contract | Preserve actual supplied fields and literals, avoid invented defaults/keys; explain limitation in an allowed field and request clarification. |
| Time/request budget becomes critical | Review cannot be completed | Keep valid partial output; prioritize central claims, evidence matching, and abstract/body plus promise/results consistency; list remaining checks and their status. Never convert unreviewed items to pass. |

## Invocation example (synthetic only)
Give the agent the complete manuscript and task, then say: “Use the paper-argument-audit Skill. Read every supplied input and the complete output contract first. Review the specified facets, preserve the contract exactly, and save an honest partial result before completing the claim/evidence and cross-section passes. Do not browse.”

Synthetic illustration, not a real case or review result: if a manuscript says “X was associated with Y” in Results but “X caused Y” in its conclusion, and the supplied design is observational, the reviewer may cite both exact spans, explain that association alone does not establish causality, and suggest revising the conclusion to match the design or supplying appropriate causal identification evidence. Do not assume this pattern exists in any actual case.
