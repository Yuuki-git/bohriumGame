---
name: paper-data-normalizer
description: Use for cleaning and standardizing structured records extracted from scientific papers when row identity, source anchors, field aliases, and explicit numeric or unit rules are available. Preserve raw records, audit conversions, and separate duplicate extractions from repeated experiments. Not for inventing missing measurements, inferring unknown units or locale rules, merging different conditions or sources, resolving scientific conflicts by arithmetic alone, or replacing paper reading and source verification.
---

# Paper Data Normalizer

A conservative, traceable workflow for paper-extracted records. The deterministic helper uses only Python's standard library; the agent remains responsible for reading the source, interpreting the task, and making scientific decisions. Never treat organizer-added formatting variants or duplicate rows as data reported by the paper's authors.

## Harbor runtime contract

1. **Read the live contract first.** Read `/input/case.json`, `/input/task.md`, and enumerate/read every relevant file under `/input` before interpreting a label or drafting an answer. Inspect the actual paper, extraction records, row identities, source locators, numeric-region rules, unit rules and task-specific `output_contract`. Do not infer content from a filename, domain label, or a prior case.
2. **Preserve the contract.** Record `case_id` and copy the original `output_contract` object exactly into the result. Extract its exact required keys, types, allowed states and literal tokens; provide answers at the locations it specifies. Do not overwrite contract metadata with answers. Mirror an answer at the root only when that is compatible with the contract. Do not replace an unfilled field with an unlabelled `""`, `[]`, `0`, `null`, or generic summary. If the contract requires a value that cannot be verified, expose the missing field and reason and set a non-complete case status; use `null` only when the contract permits it and label it as unresolved.
3. **Separate status dimensions.** `parse_status` is `ok`, `partial`, or `failed` and describes whether the supplied material could be read. `case_status` is `completed`, `partial`, `blocked`, or `failed` and describes whether the actual task/contract is satisfied. A readable paper with unresolved measurements is not a completed case. Status must follow deterministic checks, never optimism.
4. **Write an honest early partial.** After input inventory and contract extraction, create `/app/output/result.json` with `case_id`, the untouched `output_contract`, known input IDs, `parse_status`, `case_status: "partial"`, `missing_information`, and a verification ledger. Keep required-but-unknown answers visibly unfilled and list them under `contract_coverage.missing`. Update this same file as evidence is checked; do not create a prepared answer in the Skill package.
5. **Keep work and deliverables separate.** Temporary adapters, configs and intermediate tables belong in `/app/work`; actual final artifacts and `result.json` belong in `/app/output`. Do not modify source files. Do not use network access. Runtime output is not part of this package.

## Scope and invariants

- This version supplies actual paper-extraction records, row identities, and explicit number/unit-region rules. Organizer-added format variants, repeated extraction rows, missing values and unknown units have identities but are **not author-reported experimental observations**. Preserve their supplied origin label on every output row; never promote them to author data.
- A row identity is not a scientific observation identity. Keep both. Never invent either. Preserve each complete input row and its raw value/unit alongside every normalized value.
- A conversion aligns notation only. It does not show that two materials, protocols, conditions, populations, timepoints, sources or experiments are scientifically comparable. Different explicit contexts are separate; missing context is not a wildcard.
- Never automatically delete, average, aggregate, or select a duplicate. Distinguish a repeated extraction of the same source cell from repeated experiments / observations using explicit source locator and observation identifiers. Produce a review candidate, retain every row, and defer any merge to a documented human decision.
- A same-context disagreement is not settled by a unit conversion, synonym map, majority vote, or plausibility guess. Preserve both values and source evidence; mark scientific/extraction conflict for review.

## Workflow

1. **Inventory and contract.** Identify the task's requested deliverable, fixed-case ID, source files, original paper(s), output contract and permitted runtime tools. Build an inventory with filenames, row counts, identity columns, source locator fields, stated extraction origin, available conditions and explicit region/unit rules. Do not make values from the task description or expected domain conventions.
   - **Checkpoint:** every required file was actually opened or its absence is recorded; the complete original contract is captured.
   - **Invariant:** original rows and row IDs are immutable and countable.
2. **Read and ground.** Verify each record against the actual paper location where available: page/table/figure/section/row and exact supporting text or cell. Keep separate evidence for an author-reported record and an organizer-added variant. If a source cannot be opened or the locator is ambiguous, label it unresolved; do not claim a source check passed.
   - **Checkpoint:** every material claim has a source anchor, or is listed in `missing_information`.
3. **Map fields explicitly.** Map each input header to one canonical field using an exact documented alias or case-specific mapping. Review collisions (multiple source columns for one canonical field), unmapped columns, absent fields and conflicting synonyms. Do not fuzzy-match scientific names. Keep the source header/value and mapping rule ID in the change log. Add only case-supported aliases to a work-copy rules file.
   - **Invariant:** a column is never silently dropped or assigned by guess.
4. **Apply declared number and unit rules.** Use only the case-provided region/format rule and conversion rules. Preserve raw value, raw unit, row ID, source, context, formula, factor/offset, target unit, rule ID and precision/rounding. Do not infer locale from punctuation, guess prefixes or parse unconfigured composite units. Keep intervals as intervals; convert both bounds under the same explicit rule and preserve their order. Censored, malformed or ambiguous values remain raw and pending.
   - **Checkpoint:** each emitted canonical number can be recomputed from the input value and named rule. If any input cannot be parsed or its unit is unknown, leave canonical value unavailable and list the exact row for review.
5. **Audit duplicates and conflicts without merging.** First compare only records sharing an explicit paper/source ID, exact source locator, exact context, entity and measure; classify equal rows as `duplicate_extraction_candidate`, and disagreement as an extraction conflict. Separately compare repeated-observation candidates only when the same explicit experiment and observation/sample/replicate identity is present. Different source IDs can corroborate or conflict, but are not duplicates by default. Different conditions/contexts never enter the same merge group. Keep all original rows in all cases.
   - **Invariant:** this Skill makes no destructive merge. A candidate group has row IDs, comparison basis, evidence and a human-review action.
6. **Build the result and audit it.** Produce the task-requested table/report plus `changes`, `pending_review`, `missing_information`, `sources`, uncertainty and verification ledger. Each transformed value links to its input row, original value/unit, source location, and rule ID. Keep missing values missing; distinguish source-not-reported from extraction-blank only when source evidence supports that distinction.
   - **Checkpoint:** actual output satisfies every exact contract field/type, preserves contract literals, and has no unsupported claims.
7. **Finalize states.** Use `parse_status: ok` only when all required material was readable; use `partial` when some material could not be read and `failed` when parsing failed. Use `case_status: completed` only when contract fields are answered or explicitly handled under the contract, every emitted transformation is verified, and no required scientific decision is silently unresolved. Use `partial` for actionable unresolved rows/conflicts, `blocked` for absent/invalid essential input or an impossible contract, and `failed` for an unrecoverable execution failure. Report the reason and takeover point.

### Deterministic helpers

Three pure-stdlib offline helpers live under `/skills/weekly-skill/scripts/` (or `<skill_dir>/scripts/` locally):

1. **Read-only intake & early partial checkpoint** (inventories `/input` SHA-256, extracts exact `case_id` and `output_contract`, profiles CSV/TSV/XLSX/JSON tables and PDF page readability):
   ```sh
   PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/intake_paper_records.py /input --out /app/work/paper_intake.json --early-result /app/output/result.json
   ```
2. **Row-level normalization & duplicate/conflict auditor** (audits a JSON adapter in the schema in `README.md`; never merges, imputes, or guesses units):
   ```sh
   PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/normalize_records.py /app/work/records.json --rules /app/work/rules.json --output /app/work/cleaning_audit.json
   ```
3. **Final Harbor `result.json` contract & row-preservation auditor** (verifies exact `case_id`, literal `output_contract`, zero placeholder leaks, `/input` SHA-256 immutability, row-count and `record_origin` preservation, and status coherence):
   ```sh
   PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_normalized_result.py --intake /app/work/paper_intake.json --result /app/output/result.json --cleaning-audit /app/work/cleaning_audit.json --strict
   ```

The helpers are offline and standard-library-only. A valid run writes a structured audit even when `case_status` is `partial` or `blocked`; inspect the status and pending items rather than treating exit code 0 as scientific approval. Default aliases in `/skills/weekly-skill/rules/default_rules.json` are conservative examples; case-specific aliases and unit/number rules belong in an explicit work-copy rules JSON. No unit conversion is attempted by default.

## Validation

Run the deterministic synthetic regression suite (never against official cases as tests):

```sh
PYTHONDONTWRITEBYTECODE=1 python -u -B tests/test_normalize_records.py
```

For the actual case, verify each item and record `pass` or `fail` with a short check detail. A script pass does not prove a scientific fact or source quotation.

1. **Contract fidelity:** `case_id`, original contract, exact keys/types/tokens, explicit `contract_coverage`, and no silent placeholder defaults.
2. **Material/readability:** all required inputs opened; `parse_status` matches the observed read result; missing, unreadable and empty materials are distinguished.
3. **Row preservation:** one output row per input row, original row/value/unit and original identity retained; duplicates are not dropped.
4. **Source verification:** source identifier and locator resolve in the actual original paper; exact quote/table cell and page/row are checked by reading the source, not inferred by the script.
5. **Field mapping:** each used source header has one documented mapping; collisions, unmapped fields and unresolved synonyms are listed.
6. **Number audit:** numeric-region rule is explicit; every canonical number/range recomputes from its raw value; precision and any rounding are recorded.
7. **Unit audit:** every conversion has exact measure/source-unit match, target, formula, factor/offset and rule ID; unknown units remain unchanged and pending.
8. **Identity and duplicate audit:** same-source extraction candidates and repeated experimental observations are separate classifications; groups contain explicit IDs/context; no cross-context merge occurs.
9. **Conflict/missing audit:** source absence, extraction blank, not-reported value, unknown unit, unparseable value, and scientific conflict are not conflated; no missing number is imputed.
10. **Verification ledger:** each check is `pass` or `fail`, reflects a check actually performed, and failures are consistent with case status.
11. **Final contract/status:** all available required answers are complete and evidence-linked; `completed` is impossible while a required answer, source check or scientific decision remains unresolved.

## Failure modes

| Symptom | Cause | Action |
|---|---|---|
| A source file or paper is absent/unreadable | Essential evidence is unavailable | Preserve IDs and any readable evidence; set `parse_status: partial` or `failed`, `case_status: blocked` if essential; name the missing file/tool and stop unsupported claims. |
| A header maps to two canonical fields or two headers map to one field | Mapping is ambiguous or schema changed | Do not choose by order; preserve raw columns, add a case-specific explicit mapping, rerun, and list the ambiguity if unresolved. |
| Numeric punctuation has no explicit region rule | Decimal/grouping convention is ambiguous | Keep raw text; do not guess from other rows or country; request the exact rule and mark the row pending. |
| Unit has no exact rule for that measure | Unit is unknown or conversion table incomplete | Preserve raw value/unit; do not convert using dimensional intuition; request authoritative mapping and keep status partial. |
| Same-source rows share a locator but disagree | Duplicate extraction or source/context alignment conflict | Retain both; recheck the original cell and row identity; do not average/select or call it a scientific result. |
| Different sources or conditions yield different values | May be distinct studies/conditions or a true scientific conflict | Keep contexts and sources separate; compare only after explicit observation identity is established; require human scientific adjudication. |
| Value is blank, censored, interval-valued or malformed | Missingness/format semantics are not explicit | Preserve the raw representation; never substitute zero or a point estimate; handle intervals only with explicit rule and escalate unsupported forms. |
| Script output is `partial` or `blocked` | One or more deterministic checks found unresolved input/data | Read `pending_review`, fix only with evidence, retain the failed run as work evidence if useful, then rerun. Do not override status manually. |

### Budget degradation

If time is short, preserve this order: (1) read contract and inventory all inputs; (2) create/update an honest partial `result.json` with IDs, exact contract, missing information and status; (3) retain source rows, source locators and raw values; (4) normalize only explicit field/number/unit rules and produce a row-level change log; (5) audit duplicate/conflict candidates and finish optional narrative. Under no time budget may you guess a unit, merge contexts, invent evidence, or claim a check that was not run.
