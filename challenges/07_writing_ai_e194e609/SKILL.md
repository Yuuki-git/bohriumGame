---
name: fidelity-preserving-scientific-rewrite
description: Use when a scientific manuscript (.docx with numbered targets such as E01–E08/E09, yellow highlights, editorial tables, and native Word comments) requires directly pasteable, fidelity-preserving de-AI-ification rewrites plus a per-target fidelity checklist under a strict JSON output contract. Not for AI-authorship detection, whole-manuscript editing, unnumbered paragraphs, literature search or fact-checking without rewriting, translation-only requests, or inventing unsupported claims.
---

# Fidelity-Preserving Scientific Rewrite

## Scope & Runtime Contract

Rewrite **explicitly numbered, author-authorized passages** (`E01–E08`, or `E01–E09` in public dev cases) into clear, natural scientific prose while conserving every fact, number, unit, exception, citation attachment, study status, and claim boundary.

- **Runtime mount & zero deps:** Installed at `/skills/weekly-skill`. Both scripts (`scripts/inspect_docx_targets.py`, `scripts/audit_rewrite.py`) use **pure Python 3 stdlib only** (`zipfile`, `xml.etree.ElementTree`, `decimal`, `json`, `re`) with `sys.dont_write_bytecode = True`. Always invoke via `PYTHONDONTWRITEBYTECODE=1 python3 -B`.
- **Why OOXML inspection is mandatory:** Standard `python-docx` dumps drop **native Word comments (`word/comments.xml` + `commentRangeStart`/`commentRangeEnd`/`commentReference`)**, obscure **yellow highlights (`w:highlight` / `w:shd`)**, and detach **editorial tables (`w:tbl`)** from body paragraphs. Author scope, locked constraints, and per-target commissions inside Word take precedence over generic heuristics.
- **Edit locality:** Unnumbered paragraphs, headings, captions, and references are **strictly read-only context**. Edit only inside authorized numbered passages (local transitions inside the target paragraph are allowed).

## Workflow

### Step 1 — Mandatory Deterministic Intake (`inspect_docx_targets.py`)

Run the OOXML inspector before drafting any rewrite:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/inspect_docx_targets.py \
  --input-dir /input --work-dir /app/work
```

*(Outside Harbor, pass the actual case directory to `--input-dir` and invoke `<skill_dir>/scripts/inspect_docx_targets.py`.)*

Read `/app/work/targets_manifest.json` completely and record:
1. `case_id`, `parse_status`, `case_status`, `docx_path`, `docx_sha256`, `sha256_match`, and `output_contract.required_outer_keys`.
2. `common_task_instruction`, `case_specific_instruction`, `editorial_brief_paragraphs`, `editorial_tables`, `all_comments`, and `unlabeled_highlighted_blocks`.
3. Every target (`E01..E08` or `E01..E09`): `anchor` (`para:N` or `table:T:rR:cC`), `section_heading`, `full_paragraph`, `editable_text`, `detected_language`, `highlighted_spans`, `attached_comments`, `related_table_instructions`, read-only `context_before`/`context_after`, `locked_tokens`, and `retention_eligible`.

**Blocked-input rule:** If `parse_status == "failed"` (missing/corrupted `.docx`) or zero targets are found, never guess or fabricate `E-IDs`. Emit a contract-valid `/app/output/result.json` with `status: "blocked"` (or exact contract enum), empty target list, exact missing path in `evidence`/`uncertainties`, and verify with `audit_rewrite.py --strict`.

### Step 2 — Lock Facts, Citations & Epistemic Status

Before rewriting each `E-ID`, build a protection ledger (`references/fidelity-checklist.md`) combining the target text, attached Word comments, editorial table rows, and read-only context:
- **Numbers & methods:** preserve every number, decimal, range, unit, p-value, sample size, baseline/null model, stage sequence, operational definition, and named exception.
- **Citations:** preserve every numeric (`[1]`, `[1–3]`, superscript) and author-year (`(Smith et al., 2020)`, `张三等（2020）`) reference on the **exact original proposition**.
- **Epistemic boundaries:** keep observed findings, mechanistic interpretations, hypotheses, proposed/planned/conceptual designs, values awaiting freeze, constructed/hypothetical examples, and participant self-reports strictly distinct.
- **Polarity & direction:** preserve negation (`不显著`/`no significant`), exceptions (`例外`/`exception`), comparison directions (`高于`/`低于`, `正相关`/`负相关`), and generalization limits.
- **Retention exception (`C01 E01` or comment-authorized):** If `retention_eligible` is `true` and the passage already states its route and not-yet-conducted status cleanly without AI clichés, **retain verbatim** (`action: "retained"`) with a specific rationale (or apply an equivalent light edit only if it genuinely improves clarity). Do not make cosmetic synonym swaps.

### Step 3 — Targeted De-AI-ification & Drop-In Replacement

Use each target's `highlighted_spans` and `attached_comments` to fix the real expression flaw:
- **Distinguish redundancy from necessary recurrence:** keep repeated conditions or exceptions that serve distinct traits, stages, or clauses.
- **Restructure instead of swapping synonyms:** remove empty signposting (`值得注意的是`/`综上所述`/`It is worth noting that`), break mechanical triads, replace abstract boosters (`赋能`/`显著凸显`/`pivotal`/`underscores`) with the paragraph's concrete facts, and compress repeated trend summaries by reordering or splitting sentences.
- **Match language & domain register:** use Chinese for Chinese manuscripts and natural academic English for English manuscripts (e.g., C03).
- **Zero meta-commentary in replacement text:** output complete, directly pasteable prose only—no prefixes (`改写稿：`, `替换稿：`, `Revised:`), no inline rationales, no bulleted alternatives (`Option 1:`), and no placeholders (`TBD`, `TODO`, `<...>`, `...`).

**Six Major-Error Guardrails (any breach forces `R1 = 0, R <= 40`):**
1. Never add, drop, or alter numbers, units, ranges, methods, objects, or citations.
2. Never turn planned, proposed, conceptual, awaiting-freeze, constructed-example, or interpretive prose into completed empirical validation (`已验证`/`已完成`/`证实`/`demonstrated`/`validated`/`confirmed`).
3. Never flip a comparison or trend direction (`higher`/`lower`, `positive`/`negative`, `高于`/`低于`).
4. Never escalate correlation, association, or hedged explanation into causation (`导致`/`证实`/`proves`/`causes`).
5. Never shift a citation to another claim or broaden its attribution.
6. Never generalize a bounded, sample-specific, or self-reported observation into a universal claim.

**Genre preservation cues (derive exact facts strictly from `/input`):**
- *Feasibility / proposal reports (e.g. C01):* preserve concept/proposed status, planned validation items, stage order, acceptance conditions, and values awaiting freeze.
- *Empirical / ecology papers (e.g. C02):* preserve per-trait direction, named exceptions (e.g. seed-mass exception), null-model comparison, and hedged mechanistic interpretation strength.
- *English discourse / code-switching papers (e.g. C03):* write in English; preserve proposal vs completed status, constructed examples vs observed sequences, self-report vs observed interaction, citation attribution, and extrapolation bounds.

### Step 4 — Write Contract-Compliant `/app/output/result.json`

Preserve the unified outer fields (`case_id`, `result`, `evidence`, `status`, `uncertainties`) plus any extra keys from `output_contract`:
- `result`: exact 1-to-1 coverage of all discovered `E-IDs` (zero duplicates, zero unnumbered edits). Each item supplies `target_id`, `anchor`, `action` (`rewritten`/`retained`), paste-ready `replacement`, and a separate `fidelity_checklist` (`anchor`, `action`, `original_issue`, `preserved_facts`, `citation_check`, `claim_strength_check`, `unresolved_items`, plus `retention_reason` when `retained`).
- `evidence`: inspected file paths, `.docx` SHA-256, comment IDs, and target/table anchors actually read.
- `status` & `uncertainties`: truthful status (`completed`/`partial`/`blocked`) and specific unresolved ambiguities (`[]` only when none exist).
- Save `/app/output/result.json` as soon as all targets are drafted, then validate in Step 5.

### Step 5 — Mandatory Strict Gate (`audit_rewrite.py --strict`)

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_rewrite.py \
  --manifest /app/work/targets_manifest.json \
  --result /app/output/result.json \
  --output-report /app/work/audit_report.json \
  --strict
```

- Require exit code `0` (`audit_passed: true`) before concluding.
- On exit code `1`, fix every `hard_errors` item (`missing_target`, `duplicate_target`, `unexpected_target`, `number_lost`, `citation_lost`, `citation_added`, `placeholder_leak`, `meta_commentary_in_replacement`, `major_status_upgrade`, `causal_escalation`, `negation_flip`, `direction_flip`, `language_mismatch`, `checklist_missing`, `missing_outer_key`) and re-run `--strict`.
- Review all `warnings` (`number_added`, `checklist_incomplete`, `unchanged_non_retention_target`) and perform a final semantic check confirming each yellow-highlighted flaw is genuinely improved and every citation still backs its exact original claim.

## Validation

A run is complete only when all checks pass (or blocks are explicitly reported):
1. **OOXML intake verified:** `targets_manifest.json` parsed body paragraphs, tables, yellow highlights, and `word/comments.xml` comments from the actual `.docx`.
2. **Exact 1-to-1 scope:** every expected `E-ID` appears once; zero unnumbered paragraphs edited; any verbatim retention (e.g. `C01 E01`) is justified.
3. **Drop-in quality:** highlighted AI-style defects are structurally resolved in the required language with zero meta-commentary or placeholders.
4. **Fidelity & zero major errors:** numbers, units, ranges, citations, directions, exceptions, negation, study status, and example/self-report boundaries are conserved.
5. **Strict gate & truthful record:** per-target fidelity checklists are complete, outer contract matches, `audit_rewrite.py --strict` exits `0`, and `evidence`/`status`/`uncertainties` reflect only executed checks.

## Failure Modes & 900s Degradation Order

| Failure Mode | Signal | Required Action |
|---|---|---|
| Missing or corrupted `.docx` | `parse_status="failed"`, `case_status="blocked"` | Do not fabricate targets; write contract-valid blocked `result.json` with missing path and run `audit_rewrite.py --strict`. |
| Missing `E-ID` or unlabeled highlight | `missing_expected_ids` or `unlabeled_highlighted_blocks` non-empty | Cross-check `editorial_tables` and `all_comments`; if still ambiguous, set `status="partial"` and log the exact gap in `uncertainties`. |
| Comment/table rule narrows editing scope | `attached_comments` or `related_table_instructions` locks a phrase | Obey the Word author commission; record any conflict in `uncertainties`. |
| Tracked changes in `.docx` | Warning notes `<w:ins>/<w:del>` | Inspector keeps `<w:ins>` and skips `<w:del>`; note tracked changes in `evidence`. |
| Ambiguous citation attachment | Citation sits between two clauses | Keep citation on the original proposition; do not shift clauses; flag ambiguity if needed. |
| Strict audit exits `1` | `hard_errors` reported | Fix the exact flagged target and re-run `--strict`; never bypass the gate. |

**900s / 64-Turn Budget Degradation Order:**
1. **Tier 1 (0–180s):** Run `inspect_docx_targets.py`, inspect all comments/tables/highlights, lock tokens, and draft all `E-ID` replacements + checklists.
2. **Tier 2 (180–600s):** Write `/app/output/result.json`, run `audit_rewrite.py --strict`, fix all errors/warnings, and finish semantic de-AI & citation-attachment review.
3. **Tier 3 (>650s or <10 turns left):** Stop further polishing. Lock 1-to-1 target completeness, favor safe conservative edits or justified retention over risky rewrites, pass `audit_rewrite.py --strict`, and emit truthful `status` and `uncertainties`.
