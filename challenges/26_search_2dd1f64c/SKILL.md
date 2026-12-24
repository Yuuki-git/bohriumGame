---
name: evidence-grounded-literature-screening
description: Screen and prioritize a supplied finite candidate set against an explicit research question, preserving source evidence, exclusion reasons, uncertainty, and version/duplicate relationships. Use for evidence-based literature relevance screening and ranking; not for live database searching, full-text review, systematic-review eligibility, citation verification, or scientific conclusions.
---

# Evidence-grounded literature screening and prioritization

## Purpose and boundaries

Use this Skill to turn a supplied candidate set into a traceable screening and priority list. Decide whether each candidate is directly relevant, indirectly useful, not relevant, or unresolved **only from the task's stated question/criteria and evidence actually supplied**. Preserve evidence and uncertainty so another reviewer can reproduce the decision.

This is not a database connector, a full-text review, a systematic-review inclusion decision, a claim-verification service, or a substitute for human screening. Do not infer study methods, population, outcomes, publication status, or findings from a title, venue, abstract snippet, or metadata alone. No live search, browsing, or external source lookup by default. If the task explicitly authorizes an external lookup and the environment provides an authorized route, keep that route separate and record exact requests and responses; otherwise use only supplied material.

## Runtime contract: inspect first and preserve the real schema

1. Read `/input/case.json` and `/input/task.md`; enumerate and inspect every file under `/input`, including source records, reference lists, organizer query inputs, instructions, rubrics, and any response snapshots. Record file names/types and what was actually readable. Do not assume materials from a title, file name, or domain label.
2. Extract the exact `case_id` and the **entire** `output_contract`, including nested keys, types, literals, enums, and artifact requirements. Keep it unchanged. Never substitute this Skill's suggested ledger for the official contract. If contract elements are missing or ambiguous, preserve what is supplied and explain the limitation in the closest permitted field; do not invent a schema.
3. Work under `/app/work`. After inventory and contract extraction, save an honest partial result under `/app/output` using the real contract shape, with the original `case_id` and explicit unknowns. Then update it as checks proceed. The required final result is `/app/output/result.json` when compatible with the case contract; create any other required artifact only as requested by that contract.
4. Do not put prepared answers, expected labels, or fabricated sample papers in the Skill package. Do not fabricate database access, query execution, article text, human adjudication, time measurements, benchmark results, or citations.

## Workflow

### 1. Frame the screening question

Translate the task into a short question and an explicit criterion table before inspecting candidate relevance. Preserve the task's own wording and scope. Identify, when applicable:

- target concept/intervention/exposure and comparator;
- population, organism, system, or material;
- method/design or evidence type;
- outcomes or phenomena of interest;
- publication/date/language limits;
- document types and intended use of the result;
- required exclusions and any priority ordering supplied by the case.

Separate hard eligibility criteria from relevance or reading priority. Do not invent a cutoff, date range, preferred design, or population restriction. If the task has not defined a criterion that affects a decision, mark that decision unresolved and state what clarification is needed.

### 2. Inventory and preserve every candidate

Run the deterministic read-only intake helper first to hash all `/input` files, extract exact `case_id` and `output_contract`, parse every supplied candidate record in original order, tag `abstract_available` vs `title_or_metadata_only`, surface exact-DOI vs title-overlap manual-review leads without dropping any entry, and write an honest early partial checkpoint:

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/intake_screening_set.py /input --out /app/work/screening_intake.json --early-result /app/output/result.json
```

Create one ledger row for every supplied candidate or source record; keep the original order and identifier. Preserve exact title, author string, year/date semantics, DOI/other identifiers, document type, source name, source-record ID, abstract/text availability, and input location as provided. Represent absent, explicit null, empty, and unknown distinctly.

Do not silently drop malformed records, duplicate-looking entries, preprints, corrections, retractions, or records with missing abstracts. Link possible same-work/version records as a candidate relationship and retain every original record. Automatically treat records as the same identity only when an exact stable identifier or explicit source relationship supports it. Similar title/author/year is a manual-review lead, not proof of identity. Never use citation counts as a relevance proxy.

### 3. Screen against the criteria with evidence

For each record, compare the available evidence with each material criterion. Prefer the supplied abstract or full text when present; use title or metadata only for the limited facts they actually state. For every decisive match or mismatch, keep a short verbatim evidence span and its source locator (file plus page/section/paragraph, record ID and field, or other locator that exists). Do not invent page/line numbers or quote text not present in the input.

Use the case's required labels if provided. Otherwise use the following internal distinctions and map them to the official contract without changing it:

- **directly relevant**: supplied evidence explicitly matches the central question and the key hard criteria;
- **indirectly useful**: evidence addresses a related concept, method, context, or background question but does not directly answer the central question;
- **not relevant**: supplied evidence establishes a material mismatch with at least one hard criterion;
- **unresolved**: evidence is insufficient, conflicting, or unavailable to determine a required criterion.

An unresolved record is not an exclusion. Missing evidence is not negative evidence. A paper's presence in a search result is not evidence that it is relevant. A title-only match cannot establish population, design, outcome, or results.

### 4. Prioritize only after screening

Keep relevance disposition separate from priority. Order directly relevant records first, then indirectly useful records; unresolved records should be visible in a separate review queue, not buried as low-scoring exclusions. Within a tier, prioritize only using case-specified needs (for example, directness to the research question or a requested design type), with a one-sentence evidence-based reason. If the task supplies a validated numeric rubric, apply it exactly and show component evidence; do not invent weights or probabilities. If no justified distinction exists, use a tie and a stable, declared ordering (such as original input order or identifier) rather than false precision.

Never describe a priority position as proof of quality, truth, novelty, or causal strength. Keep methodological quality appraisal out of scope unless the case explicitly requests it and provides suitable criteria.

### 5. Explain exclusions, uncertainty, and version relationships

For each excluded/not-relevant record, cite the specific hard criterion and evidence span that fails it. Do not exclude just because metadata is incomplete, an abstract is absent, or a record cannot be opened. For conflicts, retain all values and provenance; do not silently choose one. For preprint/journal versions, corrections, or retractions, state only relationships directly supported by supplied identifiers/source data. Keep unresolved identity/version questions for human review.

State the finite candidate set and inspected materials. Distinguish:

- candidate-set screening from database search coverage;
- a supplied finite snapshot from live or global literature coverage;
- a record's publication date from a database's import/index date;
- direct evidence from inferred or missing evidence;
- no relevant item found in this set from no relevant literature existing.

If there are 9 records, screen all 9; otherwise screen every supplied record. Report the actual denominator and any records that could not be read. Do not claim global recall or search completeness from a supplied candidate set.

### 6. Produce and validate the result

Populate the actual output contract, preserving its structure and fields. Where permitted, include:

- original `case_id` and input/source inventory;
- research question, scope, criteria, and any criteria not specified;
- one result for every candidate, preserving original IDs and order reference;
- disposition, priority/tier, criteria-level rationale, exact evidence quote and source locator;
- metadata gaps, conflicts, identity/version candidates, unresolved questions;
- finite coverage statement, parse and case status using only contract enums;
- change record from the partial result and human-review handoff.

Before finalizing, run the deterministic contract, candidate-preservation, exclusion-evidence, and epistemic-boundary auditor until `"passed": true`:

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_screening_result.py --intake /app/work/screening_intake.json --result /app/output/result.json --strict
```

Check every supplied record is accounted for exactly once or explicitly linked as an additional version/record; every quote exists in its cited source span; every exclusion has evidence; unresolved items remain unresolved; no external search or unsupported claim is implied; ranking does not collapse different scopes; and the output conforms to the full official schema. If the contract forbids a suggested field, omit it rather than adding keys.

## Validation

- The actual contract and `case_id` are preserved exactly; every required enum and artifact requirement is honored.
- Every supplied source record is represented, including unreadable, duplicate-looking, missing-abstract, and unresolved entries.
- Every decision cites same-record evidence and an existing locator; no claim is based on title-only inference beyond what the title states.
- Every exclusion has a documented failed hard criterion; uncertainty is not silently converted into exclusion.
- Priority follows screening and uses only task-specified ranking rules; ties remain ties when evidence cannot distinguish candidates.
- No live-search, complete-coverage, quality-appraisal, or benchmark claim exceeds the inspected inputs.
- Any unchecked source, missing field, parse issue, or required human adjudication is disclosed in a permitted output field.

## Minimal use example (synthetic illustration only)

**Input:** A task asks whether a fictional intervention X affects outcome Y in population P. One explicitly synthetic candidate record `SYN-01` contains this abstract sentence: “In population P, the study measured outcome Y after intervention X.” No other study details are supplied.

**Call:** “Use the supplied task criteria and evidence only. Screen every candidate, quote the evidence for each criterion, separate relevance from priority, leave unsupported criteria unresolved, and format the result using the actual case output contract.”

**Illustrative result:** `SYN-01` is directly relevant to the stated X–Y–P question because the synthetic sentence explicitly names all three; study design and effect direction remain unresolved because the supplied sentence does not establish them. This is a format demonstration, not a real paper, a case answer, or an official output schema; in a real run, use only the source text actually provided and the official contract.

## Failure modes and degradation

| Situation | Required handling |
|---|---|
| Candidate file unreadable, truncated, or parse fails | Preserve the file/path and affected records as unavailable; continue other readable records; mark parsing/case status accordingly. |
| Abstract/full text missing | Screen only facts supported by remaining supplied material; use unresolved if a key criterion cannot be judged. |
| Criteria conflict or criterion is unspecified | Do not resolve by preference; preserve both and request human clarification. |
| Duplicate/version resemblance without exact support | Retain both records and label a possible relationship for manual review. |
| No directly relevant candidate in this set | Say exactly that; do not claim that no relevant literature exists. |
| Time or output budget is limited | Save the partial result; prioritize full record accounting, hard-criterion decisions, precise evidence anchors, and unresolved cases. Never label unchecked records as passed. |

## Scope limits

The Skill does not execute searches, guarantee recall, access paywalled content, assess every full text, judge publication ethics, or calculate a scientific meta-analysis. A human domain reviewer should confirm ambiguous eligibility and any decision with consequential downstream use. Platform evaluation is the only source of official case scores and baseline comparisons.
