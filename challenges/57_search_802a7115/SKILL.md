---
name: bilingual-known-item-search
description: Audit and answer the fixed Portuguese-English cross-language known-item literature-search task from its supplied sources. Use when the case asks for bilingual queries, source-language evidence, version/translation classification, or duplicate control. Never substitute live web coverage, abstracts for full text, or generated translations for supplied evidence.
---

# Bilingual Known-Item Search

## Purpose and boundary

This Skill makes a small, auditable Portuguese-English literature search from the case's actual materials. It distinguishes a work from each supplied view/version, aligns each answer to visible source evidence, and prevents a translated, abstract-only, or duplicate view from being misreported as an original full text or a new work.

For this challenge, the required boundary is **three explicit bilingual known-item research questions, three real works, and six supplied views**. The observed materials must support original Portuguese- and English-language bodies, an actual publisher full translation, an English-abstract-only view, and an explicit exact duplicate. Treat these as checks against the actual case files, not as permission to invent missing questions, documents, metadata, or view assignments. If a required item is absent, unreadable, contradictory, or un-attributed, report that gap and return the truthful partial result. Do not make case answers or formal test results part of this Skill package.

This run is bounded to Portuguese (`pt`) and English (`en`) and to material supplied under `/input`. Do not claim coverage of other languages, other studies, a live index, or the literature at large. Do not browse, call a live search/translation service, or fetch outside sources. Do not write or translate a whole paper. Use only tools explicitly available for reading the provided files; record tool/version only when actually observed. The output is evidence-led search support, not a new scientific finding.

## Runtime contract: read first, preserve exactly

1. Read `/input/case.json` and `/input/task.md` in full, then enumerate and inspect **all files recursively under `/input`**. Read the supplied source documents themselves (including publisher material and any PDFs or parsed/rendered companions); labels or filenames alone are not evidence. Never assume a supplied file exists because a task mentions it.
2. Find the exact `case_id`, `output_contract`, and any original rubric/thresholds in the actual input. Treat those bytes/values as authoritative. Do not replace the schema with this Skill's ledger or a guessed schema.
3. Preserve the original 16-item model rubric and its hard thresholds **unchanged** if they are supplied: no rewriting, reordering, reweighting, normalizing, supplementing, rescoring, or inferring. If they are absent from accessible inputs, report that absence; do not reconstruct them from this Skill or the public scoring overview.
4. Make an early work checkpoint in `/app/work/partial.json` as soon as the case, contract, and source inventory are understood. Update it as evidence is checked. It is a working/partial record, not the final artifact. Create only needed runtime directories under `/app/work` and `/app/output`.
5. Write the final result to `/app/output/result.json`. It must contain the exact `case_id` and all fields required by the **actual** `output_contract`, with the original names, types, required/optional rules, and enumerations. Do not silently omit required fields or add incompatible fields. Include honest status, sources/locations, uncertainty, completed and incomplete work, and change records wherever the contract allows. A partial result must say why and what remains. The external platform records model, runtime, and traces; never fabricate those values or benchmark scores.
6. Validate the final JSON parses, has the exact case identifier, and conforms to the input contract. Use an available schema validator if one is actually installed; otherwise check each contract requirement explicitly. Re-open the saved result and check it before finishing. Do not use the blank ledger as a substitute for `result.json`.

## Workflow

### 1. Freeze the case inventory

Create a local inventory with one stable source ID per supplied file/view. For each, record the exact file/source locator, title as shown, source/publisher as shown, DOI exactly as printed (or explicitly absent/conflicting), version/date as shown, attributed author/translator/publisher, and what content is actually present. Retain a separate row per view, even when multiple views belong to one work. Do not normalize away source formatting; if a DOI is normalized for matching, retain both the printed and normalized forms and the normalization rule.

Classify the observed body independently of the title, abstract, interface language, and source label:

- `original_full_body`: source evidence identifies an original Portuguese or English work and the supplied body is present;
- `publisher_full_translation`: the supplied full body is identified by the actual publisher as a translation, with the publisher's attribution/source retained;
- `english_abstract_only`: only an English abstract is present, not an English full body;
- `exact_duplicate`: a separate supplied view proven to be an exact duplicate of another view;
- `partial_or_metadata_only` / `unresolved`: use when the body/version cannot be established.

These are **view** classifications, not distinct works. Never label a translation as an original. Never promote an abstract, snippet, title, or metadata record to a full body. A publisher attribution must be visible in the supplied publisher source; do not infer it from matching titles or fluent wording. If attribution is missing, retain the view but mark the translation relationship unverified.

### 2. Write the three bilingual questions without semantic drift

Transcribe exactly the three questions provided by the task, preserving punctuation, language, identifiers, and any user-supplied target-work clue. Make one row per question (`Q1`–`Q3`) and link each to the corresponding work only when source evidence supports that link. Record the exact question in its supplied language and its counterpart in the other language, with each language labelled `pt` or `en`.

A counterpart that is already present in the task is `task_provided`, not an agent translation. Create/translate a query only when the task or user explicitly authorizes it. For every authorized translation, record source wording, target wording, authorization evidence, translation method/service and version **only if actually known**, and a review status. If not authorized, do not create a translated query; preserve any supplied bilingual pair as-is, otherwise mark the counterpart unavailable and the question incomplete. Do not silently paraphrase, back-translate, or claim a translation service was used. Keep the three questions; do not add extra questions or turn these known-item checks into a broad discovery/search claim.

### 3. Keep terminology controlled and traceable

Build a term pair only from observed, attributable evidence: the task's wording/glossary, a phrase in an actual original body, or the actual publisher translation. For every pair record the exact source phrase and language, exact target phrase and language, relation (`equivalent`, `broader`, `narrower`, `related`, or `uncertain`), provenance kind, source/view locator and passage, method/version if translation was authorized, authorization, and confidence with a short reason. Do not treat word overlap as semantic equivalence. Do not invent synonyms, transliterations, expansions, or domain facts to improve recall. Leave an unverified term out of queries and mark it uncertain rather than laundering it into a controlled term.

### 4. Identify language and match work/version conservatively

Assess language at the **body** level, independently for each view. Use `high`, `medium`, or `low` confidence and state the visible basis (for example, language of multiple body sentences versus language of metadata only). An English abstract attached to a Portuguese body is `abstract_language=en`, `body_language=pt` if that body is observed; an abstract-only file has no observed full-body language. Mixed content should be marked mixed and localized. Do not decide language from title, publisher UI, PDF filename, or country alone.

Use DOI as a strong identity key only when the observed values agree; preserve exact printed values and document conflicts. Cross-check authors, title, publication/version/date, publisher source, and any explicit translation/correction notice. Title similarity or bilingual wording alone is insufficient to merge records. If identity is ambiguous or DOIs conflict, keep a candidate link with its evidence and uncertainty; do not force a merge.

Keep three levels separate: (1) `work_id` for one scholarly work, (2) `view_id` for each supplied file/version, and (3) `question_id` for each case question. A full translation is a separate view of a work, not a new study. An abstract-only view is neither a full-text translation nor an independent body. Preserve each version's source, DOI as seen, version, body language, and attribution even after grouping.

For an `exact_duplicate`, retain both view rows and link the duplicate to its source view. Prove exactness by matching file bytes where available; if only extracted text is available, compare exact text and state the normalization (if any). Similarity, shared DOI/title, or a translated body is not an exact duplicate. A newline-normalized match must be described as text-identical after that normalization, not byte-identical. Deduplicate at the work/count level without deleting source-level evidence: count a work once, retain every version/view and the duplicate decision.

### 5. Align each question to evidence before answering

For each question build an auditable chain:

`exact bilingual question → authorized/observed term pair → exact query/source searched → matched work/view → exact body passage and locator → relevance decision`.

Quote short exact source-language evidence and give page/section/paragraph or stable file locator. Preserve the quote language and its view ID. State whether the passage is from an original body, publisher full translation, abstract, metadata, or duplicate. Keep source text and any translation side by side, never replacing the source quote with a generated translation. A translated passage may aid matching but is not original-language evidence.

For every result distinguish `supported_by_full_body`, `abstract_only_support`, `metadata_only`, `uncertain_match`, and `not_supported` (or the equivalent allowed by the actual output contract). An abstract can support only a claim about what the abstract says. It cannot establish full-text methods, results, or conclusions. Do not claim body-level confirmation from an abstract, title, snippet, inferred translation, or inaccessible source. If multiple views disagree, show the conflict and keep their provenance separate.

Use the supplied case materials as the search corpus. If the task provides an allowed offline search/index tool, record its exact query, source scope, and observed result; otherwise inspect the supplied corpus directly and say that no external retrieval was performed. Do not report live coverage, recall, completeness, search volume, or an exhaustive search without actual evidence and an authorized source. Do not invent a result to fill the expected count.

### 6. Deduplicate and report all six views

Before finalizing, reconcile exactly three work identities and six supplied views against the file inventory. Confirm that the view ledger includes observed Portuguese/English original bodies, the actual publisher full translation, the English-abstract-only view, and the explicit exact duplicate where the input supports them. Do not hard-code an assignment of these categories to a specific question/work. If a view is missing, unreadable, or fails the required evidence test, identify it as missing/unresolved; never pad the count with a fabricated source. Preserve distinct view rows even when one is excluded from unique-work counts.

Report a result only when the case evidence supports it. Include positive candidates, exclusions, unresolved matches, duplicate links, and omissions, each with a reason and source locator. Keep per-question findings separate; do not imply one question's result answers another. If no evidence supports an answer, say so and identify the tried/available sources. No answer may rely only on an abstract when the task asks for an original full-body finding.

### 7. Finalize the contract-shaped result

Follow the actual output contract exactly; the package ledger is an audit aid, not a competing schema. Put the complete final JSON at `/app/output/result.json`; retain partials and working ledgers under `/app/work`. Keep all claims within source scope and language/version limits. State blocked steps, conflicts, missing metadata, unavailable full text, uncertain language/translation, query not executed, or contract-validation failure explicitly. Never turn a local structural test into official-case evidence or a platform score.

## Validation

Before final write, verify all of the following against actual inputs:

- Three exact question records are present, each bilingual Portuguese/English and linked to one of the three source-supported works; no unauthorized agent-generated counterpart query is presented as supplied.
- Three distinct work records and six distinct source-view records are accounted for; each observed view retains source locator, printed DOI/status, version, body language/confidence, and attribution (or an explicit “not stated/unavailable” value).
- Original full bodies, publisher full translation, English abstract-only view, and exact duplicate are classified only when evidence establishes those labels; translation is never labelled original; abstract-only evidence never supports a full-body claim.
- Every query/term translation has authorization and provenance; every terminology match has evidence and a relation/confidence label; every result has an exact evidence locator and a relevance/exclusion reason.
- Duplicate views are retained but counted once per work; exact duplicate status has an explicit comparison method and same-work link; ambiguous identity stays unresolved.
- Original 16-item rubric/hard thresholds are unchanged if supplied, or their absence is honestly stated.
- `/app/output/result.json` parses and satisfies every requirement of the exact input `output_contract`, includes exact `case_id`, and makes no unsupported coverage, new-study, source, attribution, version, language, or benchmark claim.

The package's `scripts/check_ledger.py` is an optional local structural check for a filled CSV evidence ledger. It checks record shape and the key separation rules only; passing it does not verify scientific truth or the official result schema. Run it without network access, for example:

`python -u -B /skills/weekly-skill/scripts/check_ledger.py /app/work/bilingual-evidence-ledger.csv`

## Failure modes and safe degradation

- **Missing case/question/source/view:** keep the expected slot, mark it missing, and return a partial result; do not infer content or use the web to fill it.
- **Uncertain body language:** preserve the text and source, use low confidence/unresolved, and do not route an unverified language label as fact.
- **No authorized query translation or term mapping:** use only exact supplied query strings/terms; state counterpart or expansion was not generated.
- **Publisher translation attribution absent:** classify as translation-unverified/unknown, not `publisher_full_translation`.
- **Only abstract available:** retain as `english_abstract_only`; restrict claims to the abstract and do not reconstruct missing full text.
- **DOI/version/identity conflict:** preserve all observed identifiers and versions, show both sources, and do not merge until evidence resolves it.
- **Duplicate uncertain:** retain both views and mark duplicate status uncertain; do not count a similarity match as exact or collapse work identity.
- **Extraction/tool/schema failure:** record exact failed input/tool step and affected fields; save a truthful partial checkpoint under `/app/work`; produce a final schema-valid partial result if possible. If the required contract cannot be satisfied, do not forge validity—describe the blocker in the allowed contract fields.
