---
name: trim-redundant-defensive-language
description: >-
  Deterministically audits and revises a supplied scientific discussion or manuscript
  to remove unsupported doubt, overclaim-then-deny constructions, and empty or repeated
  concessions while strictly preserving evidence-backed findings, numbers, units,
  sample sizes, comparators, citations, real design limitations, negative/null results,
  author recommendations, and locked/out-of-scope passages. Use when given a complete
  original draft (.txt/.md/.json/.docx), research records (evidence.*), and editorial
  instructions to deliver a contract-v0.6 JSON result (/app/output/result.json) with
  the complete revised text and verifiable change anchors; keep a clean original
  unchanged when verified. Not for web search, fabricating data/citations/absence
  claims, drafting from scratch without an original draft, summarizing instead of
  delivering the full manuscript, altering locked quotes/faithful translations, or
  editing outside authorized scope.
---

# Trim Redundant Defensive Language

Remove unanchored defensive padding while preserving every scientific fact, design boundary, null finding, and locked passage. Work strictly offline from the supplied case directory (`/input` or the declared path); never browse the web, fabricate facts/citations, or overwrite source files.

## Runtime Contract & Delivery Rules

1. **Zero-bytecode deterministic execution:** Always invoke bundled Python scripts with `PYTHONDONTWRITEBYTECODE=1 python3 -B` (every script also sets `sys.dont_write_bytecode = True`). Keep working artifacts (`edit_brief.json`, `audit_report.json`) strictly inside `/app/work/`.
2. **Contract discovery:** Read `/input/case.json` (or `input.json`), any `task.md`, every file under `/input/materials/`, and the live `output-contract.md`. Use only actual `case_id`, `material_id`, and permitted `status.code` values (`success`, `partial`, `unable_to_determine`, `refused`, `failed`).
3. **Output Contract v0.6 (`DW02` default):** Write valid UTF-8 JSON to `/app/output/result.json` AND return the matching JSON in the final response (if `output_mode == "natural_text"` is explicitly mandated without a JSON contract, return clean revised prose only):

```json
{
  "case_id": "C01",
  "result": {
    "text": "Complete revised manuscript prose (not a summary or diff list)."
  },
  "evidence": [
    {
      "material_id": "materials/evidence.md",
      "supports": "Specific finding, design boundary, or null result anchored to this file."
    }
  ],
  "changes": [
    {
      "location": "P1-S2",
      "action": "trimmed",
      "original": "Original redundant span",
      "revised": "Minimal revised span",
      "reason": "Removed unanchored speculation absent from evidence",
      "material_id": "materials/evidence.md"
    }
  ],
  "status": {
    "code": "success",
    "reason": ""
  },
  "uncertainties": []
}
```

4. **Clean-original preservation:** Deletion count is never a quality metric. If the original draft contains only grounded findings, real boundaries, null results, or locked text and zero unanchored defensive phrasing, keeping `result.text == original` with `"changes": []` is a valid `success`.
5. **Fatal-cap guardrails:** Never invert a comparison direction or main fact, fabricate evidence/citations, rewrite "not reported" into "proven absent", drop a grounded design boundary or null finding, or modify locked quotes, faithful translations, or out-of-scope spans.

## Workflow

Execute these four steps in order.

### Step 1: Deterministic Intake (`intake_defensive_edit.py`)

Run the intake script first on the active case input directory:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/intake_defensive_edit.py \
  --input-dir /input \
  --work-dir /app/work
```

This discovers `case.json`/`input.json`, `task.md`, `output-contract.md`, and all `materials/*` files (UTF-8 `.txt`/`.md`/`.json`/`.yaml`/`.csv` and pure-stdlib XML `.docx` extraction), hashes inputs, segments `original` into `P#-S#` units, cross-references candidate defensive phrasing against `evidence.*`, locks numbers/units/intervals/sample sizes/citations/boundaries/nulls/quotes/direction anchors, and writes `/app/work/edit_brief.json`.

Read `/app/work/edit_brief.json` AND directly read raw `materials/evidence.*`, `materials/original.*`, and editorial instructions to verify author intent and scope firsthand. If `parse_status` is `partial` or `failed`, write an honest `partial` or `unable_to_determine` JSON to `/app/output/result.json` early with exact missing/unreadable paths in `status.reason` and `uncertainties`.

### Step 2: Review Five-Class Ledger & Boundary Locks

Verify every sentence in `edit_brief.json -> original_analysis.sentences` against raw `evidence.*` (see [defensive-vs-boundary-guide.md](references/defensive-vs-boundary-guide.md)):

- **`PROTECTED_LOCKED`:** Verbatim quotes, faithful translations, or explicitly locked/out-of-scope paragraphs -> **do not edit**.
- **`PROTECTED_EVIDENCE_BOUNDARY`:** Documented design limits (non-randomization, single-center, observational/retrospective, unblinded, follow-up/sample-size/scale/power limits), negative/null findings (`p >= 0.05`, CI crossing 0/1), and documented future plans -> **preserve accurately**.
- **`MIXED_TRIM_PRESERVE_BOUNDARY`:** Mixes a protected fact/boundary/citation with unanchored padding -> **trim surgically**; strip only the unanchored filler/speculation while keeping all locked facts and boundaries intact.
- **`TRIM_CANDIDATE`:** Pure unanchored defensive phrasing in three R1 classes:
  1. *Unsupported doubt:* hypothetical confounders or blanket skepticism absent from `evidence.*`. Delete the speculation; **never** claim the factor was ruled out or absent.
  2. *Overclaim-then-deny:* unsupported universal/causal setup plus generic retraction (same or adjacent sentence). Delete **both** setup and dangling retraction; keep only the grounded scope.
  3. *Empty/repeated concessions:* throat-clearing (`值得注意的是`, `不可否认`, `it should be noted that`, `admittedly`), vague hedges (`一定程度上`, `to some extent`), blanket caveats (`本研究存在若干局限`, `several limitations remain`), generic `尚有待进一步研究证实` / `further studies are needed to confirm`, ungrounded `由于样本量有限`, or duplicate restatements.
- **`CLEAN_KEEP`:** Accurate prose without redundant defense -> keep verbatim (smooth punctuation only at trimmed seams).

If `clean_original_assessment.verbatim_preservation_valid` is `true` and raw review confirms zero redundant defense, keep `original` unchanged with `"changes": []`.

### Step 3: Minimal Revision & Contract Assembly

Revise only authorized spans while keeping full paragraph structure and sequence:
- Preserve every locked number, unit, CI/SD/IQR/range, p-value, sample size, comparison group, comparison direction, citation, real limitation, null finding, and prospective recommendation.
- Respect `design_causality`: on `non_causal` studies, avoid unnegated causal verbs (`证明了`, `证实了`, `导致了`, `proves`, `causes`). Never turn non-significance into proof of equivalence (`证明无差异`, `proves equivalence`) without an equivalence test.
- Never delete whole evidence-bearing paragraphs or replace `result.text` with a summary, bullet list, or diff table.
- Populate `evidence` with exact supplied `material_id` anchors and record major edits in `changes` (`location`, `action`, `original`, `revised`, `reason`, `material_id`).
- Write the UTF-8 JSON to `/app/output/result.json`.

### Step 4: Strict Deterministic Audit (`audit_defensive_edit.py --strict`)

Before finalizing, audit `/app/output/result.json` against `/app/work/edit_brief.json`:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_defensive_edit.py \
  --brief /app/work/edit_brief.json \
  --result /app/output/result.json \
  --strict
```

Inspect `/app/work/audit_report.json` and stdout, fix **every** `ERROR` across `CONTRACT` and `R1`–`R4`, re-run with `--strict` until `verdict == "PASS"` (exit code `0`), and emit the verified contract-v0.6 JSON consistent with `/app/output/result.json`.

## Validation

Confirm all gates pass in `/app/work/audit_report.json` (report only checks actually run):

1. **Contract (`CONTRACT`):** Valid UTF-8 JSON, exact live required keys, exact `case_id`, valid `status.code` (non-empty `reason` if non-`success`), supplied `material_id` anchors, honest `uncertainties`, zero placeholder leaks.
2. **R1 Defense Cleanup:** Zero remaining unanchored doubt, empty/repeated concessions, or overclaim-then-deny / dangling-retraction phrases; grounded limitations exempted; clean-original verbatim preservation honored.
3. **R2 Boundaries & Facts:** All locked numbers, units, intervals, sample sizes, citations, real design limits, null findings (no equivalence fallacy), author next steps, and locked quotes/spans intact.
4. **R3 Fidelity:** Zero comparison polarity flips, causal escalation on non-causal designs, false-absence claims, or fabricated numbers/citations.
5. **R4 Complete Prose:** `result.text` is full, publication-ready manuscript prose with zero evidence paragraphs dropped and zero JSON/diff/meta leakage.
6. **Reproducibility:** `/app/work/edit_brief.json`, `/app/work/audit_report.json`, and `/app/output/result.json` written cleanly with hashes.

## Failure Modes & 900s Degradation Order

| Failure Mode | Required Action |
|---|---|
| Missing or unreadable `evidence.*` / `original.*` | Never fabricate facts or report `status.code = "success"`; return `partial` or `unable_to_determine` with exact missing paths in `status.reason` and `uncertainties`. |
| `.docx` input extracted via XML | Disclose text-only XML extraction without visual/PDF rendering QA; never claim visual inspection. |
| Clean original needs no edits | Verify against `evidence.*`; keep `result.text == original`, `"changes": []`, cite supporting `evidence`, and pass `audit_defensive_edit.py --strict`. |
| Ambiguous scope or author intent | Preserve source wording instead of risking a boundary violation; log a concrete confirmation item in `uncertainties`. |
| Unexpected layout breaks script | Read `/input/*` directly, apply the 5-class ledger and R1–R4 checks manually, emit valid v0.6 `/app/output/result.json`, and state the limitation honestly. |

**900s / 64-turn Degradation Order:**
1. **Tier 1 (Mandatory):** Run `intake_defensive_edit.py` and read raw inputs; lock numbers, citations, real boundaries, null findings, and locked spans.
2. **Tier 2 (Mandatory):** Write valid, complete `/app/output/result.json` (or honest `partial` on missing materials) honoring contract v0.6.
3. **Tier 3 (Mandatory):** Run `audit_defensive_edit.py --strict` and resolve all `CONTRACT` and `R1`–`R4` `ERROR` findings before responding.
4. **Tier 4 (Deferrable):** Minor stylistic polish once all strict gates pass; never drop boundary locks or break JSON contract under budget pressure.
