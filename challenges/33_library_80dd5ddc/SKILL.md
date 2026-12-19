---
name: versioned-evidence-linked-qa
description: Answer questions over a supplied research library with claim-level citations to exact source versions and text spans, explicit evidence gaps, conflict handling, and abstention. Use for source-linked research-library Q&A; not for unsupplied literature, general web search, full-text claims beyond inspected text, or unsupported scientific conclusions.
---

# Versioned, evidence-linked research-library Q&A

## Purpose and boundaries

Answer only from the supplied, authorized knowledge base. Split the response into atomic claims; every material factual claim must cite the precise source version and a source span another person can reopen. Make the difference visible between direct evidence, synthesis across sources, conflict, and absence of evidence. A fluent answer with a citation that does not entail its claim is a failure.

This Skill does not search the open web or discover new literature by default, infer current external facts, provide a systematic review, or replace domain judgment. Do not upload restricted content or bypass permissions. If the question requires unsupplied evidence, state what is missing and abstain on that portion. Do not make a claim about a source version that was not inspected.

## Runtime contract and library inventory

1. Read `/input/case.json`, `/input/task.md`, and recursively inventory all supplied files, version notes, metadata, access rules, and source contents. Preserve original `case_id` and the entire actual `output_contract` including nested keys/types/enums and artifact requirements. Follow the actual workorder rather than inferring from an old label or file name.
2. Work under `/app/work`. Before answering, create an honest partial result under `/app/output` using the actual output contract and the original case ID; then update it. Final output must use `/app/output/result.json` when allowed by the contract. Do not invent fields, examples, sources, results, or status to fill a schema gap.
3. Enumerate each file once with original path/ID, version metadata as supplied, source/access, parser status, readable range, and content hash where permitted. Keep paper records distinct from physical files; preserve aliases and version links only as directly supported by supplied data. Do not follow symlinks/reparse points or traverse outside authorized roots.
4. Inspect only with approved parsers. For PDFs, record parser/render/OCR tool and version and exact pages/ranges actually accessible. For OCR, mark the source as OCR-derived; visually verify critical quotations against rendered pages if available. A filename or abstract is not a proxy for unseen full text.

## Workflow

### 1. Clarify the question and retrieve within a declared corpus

Restate the requested information, entities, population/system, outcome, timeframe, comparison, and intended use only as stated in the task. Declare the finite corpus, versions, files, and search approach actually inspected. Search all relevant supplied sources using a transparent strategy (exact terms, aliases, metadata filters, section/keyword search, and version-aware recall where appropriate). Record query strings or terms, source files, filters, and skipped/unreadable sources. Do not claim exhaustive recall unless the complete source index and retrieval process support it.

Search across current and historical versions when relevant, but never silently let an old version override a current one or vice versa. Preserve administrative notes about canonical/superseded status and cite the note. If version ordering is unclear, keep both and disclose the ambiguity.

### 2. Build an evidence ledger before drafting

For each candidate evidence span, capture source ID/path, version/date or `unknown`, page/section/paragraph/line locator as actually available, exact short quote, parse mode, and which part of the question it bears on. Keep source content and your interpretation separate. If only metadata or abstract is supplied, say so.

Use `scripts/verify_citations.py` to verify a text quote against a supplied UTF-8 text source when line anchors and source SHA-256 are available. It checks literal containment, one-based inclusive line range, hash consistency, and path containment; it does **not** determine whether a quote supports a claim. For PDFs or parser output, retain the original PDF locator and tool evidence; do not pretend a locally generated text excerpt is the original PDF.

### 3. Draft claim-by-claim with appropriate citation strength

Write concise answers organized by the question. Number or otherwise identify atomic claims and map each to evidence. A citation supports only what its quoted span and context actually establish. For multi-source synthesis, name the evidence from each source and the inference connecting them. Do not combine evidence across different populations, timepoints, definitions, versions, or denominators without noting the difference.

Do not paraphrase a source into a stronger causal, quantitative, or universal claim. Retain qualifiers and uncertainty. Separate author-reported results, background statements, task-provided instructions, and your own synthesis. If sources conflict, present both with their versions/locators and avoid selecting a winner unless the case supplies a resolution rule.

### 4. Abstain and state evidence gaps

Use the output contract's exact statuses. Otherwise, conceptually distinguish:

- **supported**: direct inspected evidence supports the stated claim and scope;
- **partially supported**: only some parts or qualifiers are supported;
- **conflicting**: inspected sources disagree on a material point;
- **not found in inspected corpus**: no supporting span was located within the explicitly stated search scope;
- **unavailable/unreadable**: relevant source or passage could not be accessed or parsed;
- **not assessed**: the query or source was not checked.

“No support found in the inspected corpus” does not mean “the statement is false” or “no relevant literature exists.” Do not answer beyond evidence just to fill a table. State the missing document, version, page, data, permission, or clarification needed. Keep parse status separate from case completion status.

### 5. Return exact, navigable citations

A citation must let a reviewer reopen the right file and version and find the quoted span. Use exact file path or stable source ID plus version/date; include PDF page and section/paragraph or text line range when available. Preserve source-provided line numbers if present; otherwise generate one-based line indices only for the exact extracted text artifact and label them as extracted-text coordinates. Never invent page numbers or cite a bibliography entry as proof of the cited work's content.

For each claim, place citation immediately next to it. Avoid a long paragraph with one citation at the end if the claims have different evidence. Where a strict result schema has a claim/evidence array, keep one row per meaningful claim or claim component; follow its exact field names and enums.

### 6. Produce and validate the result

Follow the case's actual output schema and requested artifacts exactly. Where permitted include corpus scope, source/version inventory, query/retrieval log, atomic answer claims, exact evidence quotes/locators, source hash or parser provenance, conflict/gap statement, uncertainty, human-review questions, parse/case status, and change record.

Before finalizing, check that every material answer claim has an evidence locator; every quote matches the cited version/source; each citation is adjacent to and sufficient for its claim; no evidence is borrowed from another case/package; conflicts and older/current versions are not silently merged; every unreadable/unsearched source is disclosed; the requested schema is valid; and unsupported portions are explicitly withheld.

## Minimal use example (synthetic only)

**Input:** A fictional task asks whether synthetic material X changed property Y at time T. A supplied synthetic note contains the line “At time T, Y increased in group A.” A separate supplied note says group A is not the same population as group B.

**Call:** “Answer only from supplied sources; separate atomic claims, cite exact version and line, preserve the population qualifier, and say what is not established.”

**Illustrative answer:** “The supplied note reports an increase in Y for group A at time T [synthetic-note-v1, line 4]. This does not establish the result for group B; the supplied comparison note identifies A and B as different populations [synthetic-note-v1, line 8]. Whether X caused the increase is not established by these excerpts.” This is synthetic demonstration text, not a real source or official case answer.

## Validation

- Full input inventory, actual contract, and `case_id` have been preserved.
- Every material claim maps to a precise source version and source location or is explicitly marked unsupported/unavailable.
- Quotes are verbatim, short, and checked against the cited source; OCR/extracted-text coordinates are labelled.
- Retrieval scope and unreadable/unsearched materials are disclosed; no global coverage is implied.
- Conflicts, version differences, and unknowns remain visible; unsupported claims are withheld.
- Final result uses only the actual contract's keys, types, status literals, and required artifacts.

## Failure modes

| Situation | Required handling |
|---|---|
| Empty or unreadable corpus | State no answer can be grounded; keep the relevant request unresolved and identify the missing source. |
| Scan, OCR, or parser uncertainty | Mark affected quotes OCR-derived or unavailable; verify critical text visually where possible; do not claim full inspection. |
| Conflicting versions or duplicate records | Keep distinct source IDs and versions; present conflict and request a resolution rule if needed. |
| Permission denied | Do not access or upload the source; report which claim cannot be answered. |
| Quote cannot be located | Remove or downgrade the claim; never retain a fabricated or approximate quotation as exact evidence. |
| Time/response budget limited | Save partial output; prioritize high-impact question parts, claim-level citations, and explicit abstention for unchecked items. |

## Scope limits

A valid quote is not by itself proof of relevance, entailment, or scientific correctness; humans must review material inference and domain-specific interpretation. This Skill does not validate external citations unless their source text is supplied, calculate statistics, or search the world outside the authorized corpus.
