---
name: source-bounded-patent-literature-audit
description: Conduct a bounded, authorized patent and technical-literature search from supplied case records, preserving identifier types, source/query provenance, claim-version anchors, observed links, and legal-status uncertainty. Use for patent/technical prior-art discovery; not for infringement, freedom-to-operate, patent value, legal advice, or unauthorized live database access.
---

# Source-bounded patent and technical-literature search

## Purpose and boundaries

Use the actual case question to organize the supplied patent and technical-literature evidence into a reproducible, finite search and review record. Preserve each exact source identifier, query branch, source/version/date, text or claim locator, access/retention boundary, and uncertainty. Distinguish a patent publication, application, grant, priority claim, family link, technical paper, and legal-status event; these are not interchangeable.

This Skill supports discovery and source checking, not patent drafting, infringement analysis, freedom-to-operate conclusions, patent valuation, or legal advice. Never bypass paywalls, login controls, license terms, or confidentiality controls; never upload restricted records to an unapproved service. Do not query the live web by default. Search only sources and records explicitly authorized in the actual case. A source's presence in the case does not authorize redistribution of its full text.

## Runtime contract and source inventory

1. Read `/input/case.json` and `/input/task.md`, then recursively inventory and inspect every supplied patent record, technical paper, query input, registry response, PDF/facsimile, OCR/text extraction, license note, rubric, and other source. Preserve the exact `case_id` and complete `output_contract` (nested keys, types, literals, enums, artifact requirements). Do not infer source contents from labels or names.
2. Follow the current task and source evidence if any stale guide/metadata label conflicts. Note unresolved scope mismatch in an allowed field; do not fabricate records or a schema to reconcile it.
3. Record each supplied item with file path/ID, source name, version/snapshot and date if known, access basis/permissions stated in the case, readable range, extraction mode, response/request locator, and hash where feasible and permitted. Distinguish original facsimile, OCR text, aggregator export, and scientific comparison paper.
4. Work under `/app/work`. After input inventory and contract extraction, save an honest partial result under `/app/output` in the actual contract shape. Update it incrementally; retain the exact original `case_id` and unknowns. Finalize at `/app/output/result.json` when that agrees with the contract. Never create an alternative contract or invent official fields.

## Workflow

### 0. Deterministic Corpus Intake & Identifier Extraction

Immediately run the read-only patent corpus intake helper before linking records or drafting claims:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/patent_corpus_intake.py \
  --input-dir /input --work-dir /app/work --init-output /app/output/result.json
```

Inspect `/app/work/patent_intake.json` for SHA-256 hashes, `case_id`, `output_contract`, branch counts (patent records, USPTO facsimiles, technical comparison papers, official registers), raw publication/application/grant/priority numbers, DOIs, IPC/CPC codes, `official_legal_register_present`, and `ocr_boundary_warnings`.

### 1. Parse the task into separate evidence questions

Extract the requested targets and boundaries: known patent identifiers, technical concept, jurisdictions, date range, patent versus non-patent literature, family definition if any, legal-status question/date, and permitted sources. Keep number-location queries separate from technical-topic queries and technical-paper searches. Do not copy one query unchanged across sources unless the task/source syntax supports that exact query.

If case inputs contain six patent records, account for all six. More generally, report the actual candidate denominator and each supplied record/branch. A finite organizer snapshot is not live/global search coverage.

### 2. Preserve identifiers and bibliographic fields

For each identifier retain its original spelling, type, jurisdiction/authority, record source, and locator. Maintain separate fields for publication number, application number, grant number, priority number, DOI, and other identifiers. A normalized comparison string may be added only alongside the raw value and a written, reversible rule; normalization is not proof of identity or legal validity.

Do not treat publication, application, and grant numbers as synonyms. Do not silently discard kind codes, jurisdiction prefixes, check digits, leading zeros, or source-specific distinctions. If a number has multiple plausible interpretations, keep the alternatives and mark it unresolved until a source record supports one.

### 3. Build only source-supported record links

Represent each record as an entity with source-specific identifiers and each relationship as a separate, directed or typed link with an evidence locator. Keep simple-family, extended-family, priority, continuation/divisional, national-phase, citation, and same-topic relationships distinct. Apply a family grouping only when the case defines the family rule or a supplied source explicitly identifies the link; label the rule and evidence. Exact identifier match or a source-stated link may support a match, but does not prove identical claims, scope, or legal effect.

Do not infer an exhaustive family from observed links. Do not merge records just because their titles, abstracts, inventors, applicants, or technical subjects look alike. Preserve possible links as review candidates. A WO/PCT document with merged or ambiguous OCR boundaries must retain the extraction boundary issue; do not merge claims or passages across documents unless the source boundaries are independently verified.

### 4. Separate claims, technical disclosures, and legal status

For claim language, retain the exact document/version, claim number or page/paragraph locator, short verified quote, and extraction method. Treat claims as version-specific text. A summary, abstract, drawing, or family relationship does not establish claim scope or equivalence. Mark OCR-derived text and verify consequential passages against the facsimile when available; if a page is unreadable, mark it unresolved.

For scientific/technical literature, record it in a separate branch from patent records, with its own query, source, returned metadata, and evidence locator. Compare technical content only at the level requested and supported by source text. Similarity is not patent-family identity or proof of prior-art legal effect.

For legal status, report a state only when an authorized, dated official register or equivalent primary source is actually present and the jurisdiction/record matches. State the authority, exact source locator, query/record date, event and effective date where reported, and known lag/limits. A static case export, aggregator, old mirror, or search result snippet cannot certify current status. If no current official response is supplied, use the contract's unknown/pending/partial value and state that current official legal status is not established; do not infer active, expired, granted, or enforceable.

### 5. Record query provenance and coverage limits

For each attempted or supplied search branch preserve source, authorization basis, exact query and filters, fields/sort/page limits, run date or snapshot version, result count only if observed, response or artifact locator/hash, and outcome (`ok`, `empty`, `not_attempted`, `access_denied`, `rate_limited`, `timeout`, `schema_changed`, or the contract's exact enum). Never report an unrun query as searched or a failed source as empty.

State which source and record types were inspected, what was not available, the finite time/snapshot boundary, and how that affects discovery. Do not claim completeness, exhaustive families, global prior-art coverage, current legal status, equal claim scope, novelty, or freedom to operate from observed links alone.

### 6. Authorization and data minimization

For each source, record its license/access terms only to the extent supplied; do not invent permission. Use a practical dependency state only if useful and permitted: allowed for this task, restricted/unclear—use minimal metadata and request review, or not authorized—do not query/retain/share. Follow the case's exact data-handling rules over any local shorthand. Do not write credentials or tokens into files or output. If authorization is absent, stop that branch and report the limitation; continue only other clearly authorized sources.

### 7. Produce and validate

Populate the official `output_contract` exactly. Where permitted, include the question/scope, source inventory and authorization, query ledger, candidate records, typed source-supported links, identifier mappings, source-located claim/version excerpts, patent/non-patent separation, status evidence/date, failures and gaps, uncertainty, parse/case status, change record, and human-review needs.

## Validation

Before finalizing `/app/output/result.json`, run the strict deterministic auditor until `"ok": true`:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_patent_result.py \
  --intake /app/work/patent_intake.json --result /app/output/result.json --strict
```

Before finalizing, verify:

- every supplied record and query branch is accounted for, with no silently dropped or invented item;
- raw identifiers are retained and field types are not conflated;
- every family/link claim has a direct source locator and explicit grouping rule;
- each claim quote maps to the correct document, version, claim/page, and OCR boundary;
- legal status is supported by an authorized primary source with a date, or explicitly unknown/pending;
- license limits and source failures are visible;
- all output keys, enums, types, `case_id`, and artifacts match the actual contract.

## Minimal use example (synthetic only)

**Input:** A fictional query asks for a patent record identified by `SYN-US-PUB-0001` and related technical papers. The supplied local snapshot contains one synthetic metadata row with that raw string and no current official-register response.

**Call:** “Use only supplied authorized records. Preserve the raw number, record each query/source response, and distinguish observed relationships from inferred links. Do not infer current legal status.”

**Illustrative result:** “One supplied synthetic record was inspected; identifier type/jurisdiction remain unverified until a source record establishes them. No current official legal-status source was supplied, so current status is not established. No exhaustive family or novelty conclusion is made.” This is a structural illustration, not an actual patent or official case output.

## Failure modes

| Situation | Required handling |
|---|---|
| Source permission unclear or denied | Do not query, copy, or upload it; record the blocked branch and use only authorized material. |
| Identifier fields disagree | Preserve all raw values and provenance; do not overwrite or silently select a preferred number. |
| Family evidence is partial | Report observed links and explicit family definition; never call it exhaustive. |
| Legal-status response is stale, secondary, or absent | Do not claim current status; request an authorized, dated official register check. |
| OCR merges/loses document boundaries | Preserve the uncertain boundary, avoid cross-document quote attribution, and request page-level review. |
| Query returns no records or fails | Distinguish a verified empty response from timeout, access denial, rate limit, or not attempted. |
| Evidence exceeds review budget | Save a partial result, preserve all supplied identifiers and status unknowns, and list unchecked records/ranges. |

## Scope limits

This Skill does not provide legal opinion, infringement or freedom-to-operate conclusions, patentability/novelty determinations, exhaustive prior-art coverage, or a validated technology-value score. Human patent counsel must review legal questions; the Skill reports only source-grounded records and limitations.
