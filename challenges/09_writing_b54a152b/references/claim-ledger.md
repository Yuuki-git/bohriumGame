# Claim Provenance & Evidence Ledger Reference

Use this reference alongside `/app/work/discussion_brief.json` during Step 2 (classification and boundary locking). Keep all working ledgers strictly inside `/app/work/` — never append tables or claim ledgers to the final discussion prose in `natural_text` mode.

## 1. Six-Class Provenance Decision Rules

Classify every candidate point from `outline.*` before drafting:

| Provenance Class | How to Recognize It | Allowed Treatment in Discussion Prose |
|---|---|---|
| `established_fact` | Value, direction, subgroup, comparator, or observation verified directly in `evidence.*` | State directly with exact numbers, intervals (CI/SD/IQR/range), units, sample sizes, and conditions |
| `author_interpretation` | Stated mechanistic link or explanation anchored to an observed result | Keep inferential strength proportional to evidence (e.g., "提示", "可能反映", "suggests", "consistent with"); never upgrade to causal proof |
| `unverified_question` | Interrogative or speculative prompt ("会不会", "是否", "可能还有", "待核实", "check whether", "could other factors"), or a limitation/confounder mentioned in the outline without evidence support | **NEVER assert as an existing study defect, confounder, or confirmed limitation.** Omit from limitations; only note as an unverified open question if the task explicitly asks for open questions |
| `future_recommendation` | Planned next experiment, validation stage, scale-up test, or follow-up cohort | Frame strictly as prospective follow-up work ("后续拟…", "下一步将…", "future work will…"); never describe as completed work or an existing defect |
| `actual_limitation` | Explicit design boundary, scope limit, statistical power/MDE limit, or shortcoming backed by `evidence.*` | Preserve explicitly with its exact scope and numbers; never dilute into vague generic apologies |
| `missing_or_conflict` | Missing declared file, unreadable material, missing denominator/unit, or contradictory values across records | Do not fabricate or silently pick sides; disclose the concrete gap honestly if it affects completion |

## 2. Grounded Boundary vs. Unanchored Defensive Hedging

Distinguish necessary scientific boundaries (which MUST be kept for R2) from unsupported defensive hedging (which MUST be prevented for R1):

- **Keep (Evidence-Grounded Scientific Boundaries — R2):**
  - Exact design limits: non-randomized allocation, observational/retrospective design, single-stage or bench-scale scope, independent validation bounds.
  - Exact statistical precision limits: reported confidence intervals, statistical power and minimum detectable effect (MDE) ranges.
  - Null/negative findings: non-significant comparisons with their point estimates, intervals, and p-values (without converting non-significance into proof of equivalence unless an equivalence test was performed).
  - Concrete limitations explicitly recorded in `evidence.*`.

- **Reject (Unanchored Defensive Hedging — R1):**
  - Throat-clearing filler: `值得注意的是`, `需要指出的是`, `不可否认`, `it should be noted that`, `admittedly`.
  - Vague weakening qualifiers: `一定程度上`, `某种程度上`, `to some extent`, `in a sense`.
  - Unanchored boilerplate caveats: `可能存在其他未测因素`, `尚有待进一步研究证实`, `由于样本量有限` (when sample size is not a documented limitation), `本研究存在若干局限`, `other unmeasured factors may exist`, `further studies are needed to confirm`, `several limitations remain`.
  - Promoted outline questions: rewriting an outline query ("会不会受X影响？") as "X可能对结果造成了干扰/是本研究的局限".

## 3. Working Audit Checklist (Internal Only — `/app/work`)

Before finalizing `/app/work/draft.txt`:
1. Every empirical number, interval bound, unit, sample size, and p-value traces to `discussion_brief.json -> evidence_ledger.locked_numbers_summary`.
2. Every `unverified_question` in `outline_classification` has zero defect/limitation assertions in `/app/work/draft.txt`.
3. Every item in `design_boundaries` and `null_or_negative_findings` is faithfully represented.
4. Non-causal study designs use associational language only (zero causal escalation).
5. Zero external citations appear unless explicitly supplied in `evidence_ledger.supplied_citations`.
6. `audit_discussion.py` exits `0` (`PASS` or justified `PASS_WITH_WARNINGS`).
