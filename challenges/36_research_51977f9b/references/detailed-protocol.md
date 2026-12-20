# Detailed Systematic-Review Protocol Reference

Read on demand when executing each stage of `SKILL.md`. Keep `/app/output/result.json` aligned with the live `output_contract`.

## Stage 1 — Source Inventory & Question Framing
- Assign stable `F` IDs to every file in `/input` (path, size, type, version/date, hash if computable, opened status, extraction method/tool, pages/ranges, errors).
- Keep file IDs (`F`), bibliographic record IDs (`R`), and underlying study IDs (`S`) distinct. Link multiple reports to one study only when source evidence establishes the link.
- Select a domain-appropriate framework: PICO (intervention/effect), diagnostic/forecasting (target condition, index, reference, setting, measures), qualitative (population, phenomenon, context), or engineering/computational (system/material, method, comparator/baseline, metric, operating conditions, context).
- Record question version, rationale, operational definitions, primary/secondary outcomes, unit of evidence, and unresolved ambiguities.

## Stage 2 — Prospective Protocol (`P0.1`) & Amendments
- Record scope, intended vs accessible databases, search fields/controlled vocabulary/synonyms/Boolean syntax/limits, date & language filters (or explicitly “no language/date filter planned”), eligibility criterion IDs & priority order, deduplication rules, screening roles/adjudication, appraisal tool & applicability, extraction fields, synthesis method, and constraints.
- Label each item `planned`, `executed`, `not executed`, or `amended`.
- For every amendment, record old/new text, date, author, reason, whether screening had begun, affected IDs, and whether prior records were re-screened.

## Stage 3 — Search Specification vs Execution
- Build concept blocks per database/platform separately: platform, fields, controlled terms/thesaurus version, free-text synonyms, exact query string, Boolean grouping, limits, planned vs actual date, result count if actually returned, export format, execution status.
- Separate publication-date coverage from query run date; mark syntax “not platform-tested” if not run.
- Without authorized network/API access, deliver a fully specified **prospective, unexecuted** search strategy and analyze only supplied evidence.

## Stage 4 — Deduplication & Two-Stage Screening
- Preserve every imported record ID; link confirmed duplicates with method/decision; keep suspected duplicates unresolved.
- **Record-level/title-abstract stage:** one row per record with criterion-by-criterion `yes/no/unclear/not assessable`, locator, reviewer, date, protocol version, decision (`include/exclude/await`), single primary exclusion reason + secondary reasons.
- **Full-text stage:** retrieval status, version/file ID, pages/sections examined, criterion decisions, reviewer/date/protocol version, adjudication outcome. Distinguish missing full text, language barrier, and insufficient reporting.
- Use two independent human screeners only if two actually ran; otherwise label single-agent/single-reviewer screening truthfully. Reconcile flow counts arithmetically.

## Stage 5 — Design-Appropriate Appraisal & Extraction
- Identify each report’s actual design and select a recognized tool (or explicitly labeled reviewer-defined, non-validated domain checklist with rules, or `not assessable` with rationale). Record item-level judgments and exact locators. Do not invent numeric scores.
- Key extraction matrix to record/report/study IDs; distinguish `not reported`, `not located`, `not applicable`, `not extracted`.
- Anchor every material fact/conclusion to file ID/version, citation identity, page (printed vs PDF index), section/paragraph, table/figure/equation, or brief exact quote.

## Stage 6 — Claim Map, Synthesis, Conflicts & Gaps
- Claim-to-evidence map fields: claim ID/text, type (`source fact`, `review judgment`, `inference`, `proposal`, `unknown`), supporting/contradicting IDs & exact anchors, count/design/appraisal, applicability, uncertainty, wording strength, evidence boundary.
- Pool quantitatively only when compatible and inputs exist; otherwise structured narrative synthesis.
- Surface conflicting evidence side-by-side without forcing consensus.
- Classify gaps into: (a) missing in supplied packet, (b) not searched/not accessible, (c) not reported within included sources, (d) broader gap requiring further evidence.
- Label any requested design/constraint plan as a **bounded proposal**; never claim novelty without an adequate authorized search.

## Stage 7 — Checkpoints & Minimum Output Checklist
- Internal stage labels: `inventory_partial`, `protocol_partial`, `search_plan_only`, `record_screening_partial`, `full_text_partial`, `appraisal_partial`, `synthesis_partial`, `complete_within_declared_scope`.
- Final audit: all `/input` items accounted for, exact `case_id` & `output_contract`, counts reconciled, criterion-linked exclusions, truthful reviewer independence, locator-backed claims, conflicts/gaps/uncertainty disclosed, valid JSON written to `/app/output/result.json`.
