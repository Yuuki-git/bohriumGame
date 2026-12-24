---
name: evidence-bounded-research-topic-assessment
description: Assess a supplied research idea by converting it into testable claims, comparing the closest supplied work, classifying novelty claim types, and auditing feasibility assumptions with source-linked evidence and explicit uncertainty. Use for evidence-bounded project/topic assessment; not for proving global novelty, replacing peer review, or providing legal/ethics approval.
---

# Evidence-bounded research-topic and novelty assessment

## Purpose and boundaries

Produce a decision aid that clarifies what a research proposal claims, what the supplied record already establishes, what is genuinely different, and which feasibility premises remain to be verified. Do not render a single “novel/not novel” verdict without explaining the specific comparison and evidence scope.

This Skill does not establish absolute originality, certify patentability, replace scientific peer review, approve ethics/safety, or guarantee experimental success. A search miss is **not proof that no prior work exists**. Distinguish a methodological contribution from new data, application transfer, a changed population/scale, a new comparison, a replication, and a changed interpretation. Treat feasibility as conditional on explicit resources/assumptions; never certify an experiment that has not been performed.

## Runtime contract

1. Read `/input/case.json`, `/input/task.md`, and every supplied proposal, literature record, source passage, protocol, feasibility note, data/resource description, and rubric. Inspect the actual contents; do not infer facts from titles, filenames, discipline tags, or legacy challenge labels. Preserve exact `case_id` and the complete `output_contract` (nested keys, types, enums, required literals, artifacts).
2. If task/guide wording conflicts with actual input identity or source materials, follow current case/task/materials and record the mismatch in a permitted field; do not fabricate a bridge. Runtime contract forbids reliance on unrelated placeholder/native populations. An organizer note about nine sources/ten records applies only if those actual items are present; enumerate what really arrived.
3. Work under `/app/work`. After input inventory and complete contract extraction, write an honest partial result under `/app/output` using the actual schema; update it as claims and evidence are checked. Final result is `/app/output/result.json` when the actual contract permits it. Never invent an output schema or use this Skill's worksheet as official schema.
4. Do not browse externally by default. Use only materials and expressly authorized tools/routes. Do not upload restricted content, access private credentials, or claim unperformed searches/experiments. Keep all source and tool provenance.

## Workflow

### 1. Make the idea testable before judging novelty

First run the read-only deterministic intake helper to inventory every file under `/input` (with SHA-256 hashes), classify proposal/literature/search-trace/feasibility roles, tag evidence depth (`full_text` vs `abstract_or_metadata_only` vs `unreadable`), extract the exact `case_id` and complete `output_contract`, index proposal claim cues with hedging qualifiers, and write an honest early partial checkpoint:

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/intake_topic_packet.py /input --out /app/work/topic_intake.json --early-result /app/output/result.json
```

Restate the supplied idea and split it into atomic, falsifiable research claims. Capture, when present: target/problem, system/population/material, intervention/method, comparator/baseline, outcome/metric, conditions/scale, expected result, and what observation would refute the hypothesis. Mark missing elements as underspecified rather than filling them from assumptions.

Separate a research question from proposed method, expected result, contribution statement, and feasibility premise. Identify which claims are central and which are supporting. Preserve user qualifiers such as “may,” “under condition X,” or “in this subset.”

### 2. Define the comparison space and evidence scope

Use the task's explicit research questions and scope. Break the candidate idea into comparison axes: task/question, target or population, method/mechanism, data/material, conditions/scale, comparator, outcome/evaluation, and conclusion. Use only relevant dimensions; do not force an inapplicable axis.

Inventory the actual supplied sources and retrieval traces. Distinguish directly supplied papers, abstracts, protocol text, registry/search response, and user assertions. Record source identifier/version, readable range, search date/query/source only if actually logged, and access/parse limitations. A bibliographic record alone does not establish the cited study's methods or results. A finite source packet or organizer-local snapshot does not establish global coverage, novelty, or “first” status.

### 3. Build a nearest-work comparison matrix

For each potentially relevant supplied work, capture a short exact passage and locator supporting each comparison field. Keep unknowns and conflicting metadata explicit. Compare like with like: population, outcome, measurement, conditions, timeframe, sample/material, and evaluation must align before calling two results the same or different.

Classify similarity as:

- **directly comparable**: same task/target and key conditions with enough source evidence to compare;
- **partially comparable**: a meaningful overlap exists but at least one material axis differs or is missing;
- **contextual only**: informs background or feasibility but does not test the proposed claim;
- **unresolved**: the supplied passage/source is insufficient or ambiguous.

Do not equate shared keywords with methodological overlap. Do not infer a prior method or result from a paper title. Keep counterexamples and contradictory works in the matrix, not just supporting ones.

### 4. Evaluate each novelty claim separately

For every proposed contribution, identify its type and test the exact boundary against the closest supplied works:

- **method/mechanism**: what algorithm/protocol/mechanism is new, and which component is already described;
- **data/material**: what is newly measured/curated, with provenance and whether it changes the question;
- **application transfer**: which population/context changes and whether the underlying method is already known;
- **scale/condition**: which range or boundary is newly tested and whether existing evidence covers it;
- **comparison/evaluation**: whether a new baseline, metric, or controlled test changes inference;
- **replication/extension/interpretation**: what is intentionally reproduced or extended, and what new inference follows.

Use only evidence-bounded dispositions such as “not distinguished from supplied work X on axis Y,” “potentially distinct on axis Y, pending evidence Z,” or the contract's exact labels. Never call something globally first, unprecedented, or fully novel from a finite packet or search miss. State the evidence threshold used and what further comparison/search would be needed.

### 5. Audit feasibility as a conditional dependency graph

List each feasibility premise separately: dataset availability/rights, sample size/quality, instruments, computational access, software/dependencies, time, personnel skill, recruitment, safety/ethics/permissions, cost, and operational conditions when relevant. For each item, record supplied evidence, source locator, status (`confirmed in supplied material`, `user assertion`, `assumption`, `missing`, `conflicting`, or the actual contract vocabulary), consequence if false, and a concrete verification step.

Map dependencies (e.g., data permission → data access → preprocessing → analysis → validation). Identify the critical path and risks, but do not invent durations, probabilities, budgets, or required sample sizes. If the task gives no resources/timeline, state that feasibility cannot be fully assessed rather than assuming they exist. Separate technical feasibility, logistical feasibility, and ethical/legal approval; do not substitute one for another.

### 6. Synthesize with evidence boundaries

Return a structured assessment, not a persuasive verdict. Where permitted, include: testable question; scope and actual source inventory; closest-work matrix; novelty-claim table with contribution type and bounded distinction; feasibility dependency/risk table; supporting and contrary evidence; unresolved assumptions; and the smallest next experiment/search/verification that would resolve the highest-impact uncertainty.

Each conclusion must be traceable to source passages or explicitly labelled as reasoning/assumption. Distinguish source facts, user-provided claims, interpretation, and recommendations. Explain how missing or conflicting evidence limits the conclusion.

### 7. Validate

Before finalizing, run the deterministic contract, anti-overclaim, feasibility-discipline, and source-grounding auditor on `/app/output/result.json` and fix every error until `"passed": true`:

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_topic_assessment.py --intake /app/work/topic_intake.json --result /app/output/result.json --strict
```

The auditor enforces exact `case_id` and `output_contract` fidelity, zero placeholder leaks, `/input` SHA-256 immutability, `parse_status`/`case_status` coherence, anti-overclaim novelty guards (blocking unhedged `"globally first"` / `"unprecedented"` / `"proves no prior work exists"` claims from finite packets), source-file/page-bound anchor checks, novelty contribution-type visibility, and feasibility verification-step discipline. Also verify manually that every factual comparison has an exact source and locator; citation contents were not inferred from metadata; each novelty statement is scoped to the actual supplied literature and recorded searches; feasibility assumptions are not silently promoted to facts; counterevidence is represented; no fabricated sample sizes, costs, tool outputs, or completed experiments appear; statuses/enums and all output fields match the actual contract; and unchecked materials are named.

## Minimal use example (synthetic only)

**Input:** A fictional proposal claims “method M improves outcome Y in group P.” A supplied synthetic paper describes M on group Q and reports Y, but provides no evidence about group P. A task note says the project may have access to a dataset, without confirmation.

**Call:** “Make the proposal testable, compare only source-supported axes, classify novelty narrowly, and mark feasibility premises as confirmed or unverified.”

**Illustrative result:** “The supplied paper is partially comparable: it uses M and reports Y, but its stated group Q differs from proposed P. This does not establish that M on P is new or that it improves Y in P. The dataset access note is an unverified user assertion; verify permission and availability before feasibility sign-off. No global novelty claim is made.” This example is synthetic and is not a case answer or evidence about any real topic.

## Validation checklist

- Proposal claims are atomic, testable, and retain their qualifiers.
- Each comparison identifies the same/different target, method, outcome, condition, and exact source locator.
- Novelty type is named; finite-scope gaps are not called global originality.
- Contrary evidence and unresolved identity/scope issues remain visible.
- Every feasibility dependency is sourced or labelled assumption/missing, with a verification action.
- Exact input ID, full contract, statuses, and artifact requirements are preserved.

## Failure modes

| Situation | Required handling |
|---|---|
| Idea is vague or lacks a measurable outcome | Return an underspecified question and ask for target/comparator/outcome; do not manufacture metrics. |
| Only abstracts or metadata supplied | Compare only visible facts; mark methods/results/feasibility fields that require full text as unassessed. |
| No nearest work located | State “not located in the inspected finite material”; do not infer novelty. |
| Conflicting or near-duplicate versions | Preserve both sources and exact differences; request adjudication when consequential. |
| Feasibility resource asserted but not evidenced | Mark as an assumption or user assertion and specify how to verify. |
| External search or experiment not authorized/available | Do not perform or imply it; describe the missing evidence needed. |
| Time/budget limit | Save a valid partial output, prioritize nearest-work evidence, central novelty boundary, feasibility blockers, and human handoff. |

## Scope limits

This Skill does not grant permission to use data/equipment, approve ethics, validate an external citation without source text, prove global novelty, or replace expert review. Its conclusion is bounded by actual inspected materials and stated conditions.
