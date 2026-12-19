---
name: source-bounded-web-paper-reading
description: Extract and translate an authorized scientific web paper into source-linked paragraph records while preserving article identity, version, section order, formulas, units, and access limits. Use for bounded webpage reading/translation; not for paywall circumvention, unsupplied sources, literature synthesis, or claims beyond observed content.
---

# Source-bounded web paper reading and translation

## Purpose and hard limits

Turn the actual, authorized webpage/source snapshot into an auditable reading artifact: identify whether the page is really an article or only an abstract/navigation/paywall page; preserve section and paragraph structure; optionally translate only when the case authorizes it; retain source, language, version and paragraph anchors so each translated segment can be checked against the original.

Do not bypass a paywall, login, robots or access control; do not use a hidden session or unapproved scraper; do not invent missing body text, formula meanings, article metadata, translations, timestamps, or browser results. An abstract is not the article body. Do not present paraphrase or translation as a verbatim quotation. This workflow does not interpret scientific validity, perform literature review, or produce publication-ready prose.

## Runtime contract: inspect inputs and permissions first

1. Read `/input/case.json`, `/input/task.md`, every file recursively under `/input`, and the actual browser/source environment manifest. Inspect source contents, not filenames. Preserve exact `case_id` and the complete actual `output_contract`—all fields, types, enums, artifact paths, and partial-state requirements.
2. Follow the actual case/task and source permissions. The concrete source appendix mentions unchanged scientific source HTML, Chromium `141.0.7390.37`, Playwright `1.56.0`, and Manifest V3 where applicable; verify each actual runtime artifact and supported operation before claiming it. Keep a supplied source snapshot distinct from a live publisher page. Never fetch or alter a source to make an assertion fit.
3. Work in `/app/work`. After reading the full contract and inventory, save an honest partial output early at `/app/output/result.json` only if it matches the actual contract. Update it as evidence is read. If the contract cannot represent an honest partial, retain the working draft in `/app/work` and state the blocker in a permitted channel; do not emit guessed schema fields.
4. Keep original HTML/source bytes unchanged. Record source URL or local artifact path, observed title/author/version metadata, access state, supplied snapshot/capture time only if present, hash if calculated, browser/tool/version and every page/segment actually loaded. Never fabricate a capture time. Keep credentials, cookies, authorization headers, and sensitive session values out of logs and outputs.

## Workflow

### 1. Classify the page before extraction

Determine from visible/parsed source evidence whether the supplied page is:

- article full text;
- article abstract/metadata only;
- search result or index entry;
- navigation/advertisement/related-content page;
- login, subscription, consent, or access-denied page;
- unavailable, malformed, or partly loaded content.

Use the source's actual title, author, publisher, DOI/URL and version values only where visible and preserve conflicting source assertions. Do not call an abstract page a full-text article. Record what is inaccessible and why; do not work around access controls.

### 2. Extract the original structure and anchors

Prefer a provided, authorized source HTML snapshot or reader interface. Preserve original section order, heading nesting, paragraph boundaries, links, list items, figure/table labels, notes, and formula/inline-code positions. Remove navigation or recommendation boilerplate only when its role is identifiable; keep uncertain blocks in a separate `unclassified_or_unread` state rather than deleting silently.

Create one stable source segment ID per paragraph/block. Retain its original text and exact locator (URL/source path, DOM selector or element ID if observed, section/heading and paragraph ordinal, and anchor/hash if actually calculated). Distinguish original-source coordinates from generated extracted-text offsets. For dynamic pages, log the actual route, loading/scroll steps, response/artifact locator and failures. Do not state that all paragraphs were loaded just because the page initially rendered.

Preserve equations, symbols, superscripts/subscripts, Greek characters, units, citation markers and table structure exactly as available. Never repair malformed text by guessing. For formula or layout uncertainty, point to the original block and mark it unresolved.

### 3. Translate with controlled source alignment

Translate only if translation is in the actual task and permitted by the supplied tools. Use paragraph-level units, not one flattened page. For each translated paragraph store:

- source segment ID and exact original text;
- translation text;
- source/target languages and method/tool/version only if actually known;
- glossary term mapping and provenance, if supplied or explicitly approved;
- omitted/untranslated formula, number, unit, proper noun, citation or ambiguous phrase;
- alignment status: exact segment pair, split/merged with a mapping, partial, or unresolved;
- human-review flag for ambiguity or high-impact terminology.

Keep original and translation adjacent. Do not silently merge, reorder, summarize, normalize, or “improve” the source. Terms, names, numbers, units and citation markers must be checked for preservation. If the translation tool is absent, disallowed or fails, do not synthesize a substitute translation; return extraction-only/partial status if the contract allows.

### 4. Maintain a glossary without inventing terminology

Build term pairs only from supplied glossary entries or actual source/translation evidence. Preserve raw source term, selected translation, variants, source locator, rule/owner, and confidence or review state. Keep synonyms, broader/narrower concepts and uncertain equivalents distinct. Do not claim consistency across a document unless the complete requested range was checked.

If the source uses a term ambiguously, retain the source wording and annotate the translation uncertainty rather than selecting a domain meaning from memory. A translated term is not evidence that the source author used the same technical term in another language.

### 5. Verify completeness, quality and coverage

Compare the extraction against the observed source structure: article blocks/sections, page or DOM range, expected paragraph IDs, figures/tables/footnotes and references where the task requires them. Report missing or inaccessible sections and any dynamic-load, parser, or truncation errors. For every translated unit, verify source-to-target pairing and preserve exact source text; do not assert “complete” if any required segment is absent or unresolved.

If the task requires a particular browser or plugin route, use only the verified local environment. If the advertised browser version or extension capability is absent or different, report the actual environment and do not claim compatibility with an untested version. Do not create synthetic translation output or comparison runs and describe them as real.

### 6. Deliver exact-contract artifacts

Use only the fields and artifact paths allowed by the actual output contract. Where permitted include input manifest, article/page classification, accessed ranges, source metadata, extraction status, original paragraph records, translated paragraph alignment, glossary/provenance, tool/browser versions, citations/anchors, omitted blocks, uncertainty, failures, partial status and change record.

Before finalizing, confirm:

- exact original `case_id` and every output-contract requirement are preserved;
- every extracted/translated segment maps to an actual supplied/authorized source locator;
- source HTML or source files remain unchanged;
- full text, abstract, snippets and metadata are distinguished correctly;
- equations, numbers, units, citations and paragraph order were checked where accessible;
- all missing, unloaded, inaccessible and untranslated ranges are disclosed;
- no prohibited access, unsupported translation, synthetic baseline or global claim appears.

## Minimal use example (synthetic only)

**Input:** A fictional supplied HTML snapshot contains a synthetic article title, two paragraph blocks in Portuguese, one visible inline equation, and an English abstract-only metadata field. No live publisher access or translation service is authorized.

**Call:** “Read only the supplied snapshot; record article/body vs abstract scope, preserve two original paragraph anchors and the equation, and do not call live services or invent a translation.”

**Illustrative result:** “Two Portuguese body paragraphs and one equation were extracted from the supplied snapshot; the English field is an abstract, not a translated full body. No translation was performed because no translation route was authorized. Coverage is limited to the supplied HTML snapshot.” This is a synthetic illustration, not a real article, source, or case output.

## Validation checklist

- Actual source identity, page/snapshot and access state were inspected and recorded.
- Article body, abstract-only view, navigation, paywall and unloaded content are not conflated.
- Paragraph order, section hierarchy and formulas are preserved with real locators.
- Translation is authorized, paragraph-aligned and separate from the original; unverified terms remain flagged.
- Coverage claims match the exact pages/DOM blocks actually inspected.
- Browser/client/tool versions are claimed only when observed in the runtime.
- Output contract and `case_id` validate; failures/partial work remain explicit.

## Failure modes

| Situation | Safe handling |
|---|---|
| Paywall/login/access denial | Stop at the accessible boundary; report abstract/metadata only and do not bypass access. |
| Page is only an abstract or navigation page | Classify accurately; do not call it a full article or infer its unseen sections. |
| Dynamic loading or page change | Record observed state and unloaded range; use authorized browser steps only, otherwise mark partial. |
| Formula, table or special character is damaged | Retain source locator and raw extraction; mark unresolved instead of guessing a correction. |
| Translation route unavailable or unauthorized | Do not translate; return only permitted extraction artifacts and mark translation not performed. |
| Paragraph alignment is split/merged/uncertain | Retain original segment IDs and explicit mapping; do not force a one-to-one alignment. |
| Tool/version differs from challenge appendix | Report actual version; do not claim compatibility or replay that was not performed. |
| Time/response budget runs low | Save a contract-valid partial and list unprocessed source ranges and next safe step. |

## Scope limits

This Skill can preserve and align text; it does not certify scientific correctness, completeness beyond the inspected source, or translation equivalence without review. Human review remains necessary for consequential formulas, ambiguous terminology, and any OCR-derived or partially loaded content.
