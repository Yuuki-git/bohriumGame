# Reusable Scientific Nanopublication Extraction & Review Checklist (题集与复核清单)

> **[REUSABLE METHODOLOGY ARTIFACT — NOT A FORMAL CASE TEST SET]**
> Use this 12-question verification checklist to audit any set of extracted Nanopublications across scientific domains (biomedicine, materials science, chemistry, machine learning, physics, ecology).

---

## Part A: Decomposition & Atomicity Questions (拆得细)

- **Q1 (Single Falsifiability Test)**: Can each `assertion_text` be assigned a single true/false/inconclusive judgment independently, without splitting it further?
- **Q2 (Compound Outcome Split)**: When a source sentence reports two distinct effects (`increases PCE from 21.8% to 24.7% while reducing dark current by 64%`), were they decomposed into **2 separate atomic Nanopublications**?
- **Q3 (Boundary-Condition Preservation)**: When an effect holds under condition A (e.g., `85 C, 85% RH`) but disappears or reverses under condition B (e.g., `105 C dry aging` or `190 C`), are both assertions emitted with distinct `conditions_and_scope` and accurate `polarity`?
- **Q4 (Negative / Null Result Retention)**: Are statistically non-significant findings (`p = 0.62`, `p = 0.41`) preserved using `has_no_significant_effect_on` or `comparable_to` with `polarity: "null_no_effect"` / `"neutral"` instead of being omitted or distorted?

---

## Part B: Evidence Alignment & Epistemic Rigor Questions (对得上)

- **Q5 (Verbatim Quote Grounding)**: Does every `evidence_span` match the indexed source text verbatim without silent paraphrasing, number rounding, or fabricated quotes?
- **Q6 (Minimal Sufficiency Check)**: Is every `evidence_span` trimmed to the minimal 1–2 sentences required to justify the assertion (no unnecessary flanking sentences)?
- **Q7 (Causal Upgrade Guard)**: For every assertion using a causal predicate (`causes`, `induces`, `prevents`, `activates`, `inhibits`, `treats`, `catalyzes`), does the cited `evidence_span` reflect interventional/mechanistic/randomized evidence rather than an observational correlation (`r =`, `OR =`, `associated with`)?
- **Q8 (Epistemic Type Honesty)**: Are prior-work citations labeled `cited_prior_work`, untested explanations labeled `author_hypothesis`, discussion syntheses labeled `indirect_inference`, and unquantified plots labeled `visual_figure_only`?

---

## Part C: Provenance, Deduplication & Machine Readability Questions (追得回 & 读得懂)

- **Q9 (Locator Traceability)**: Can an independent reviewer jump directly to `doc_id -> section_id -> page (if PDF) -> paragraph_id -> figure_id/table_id` and confirm the assertion in under 15 seconds?
- **Q10 (Missing-Metadata Honesty)**: Are absent DOIs, years, authors, versions, or licenses explicitly recorded as `"not_reported"` (never blank, never fabricated)?
- **Q11 (Deduplication vs Conflict Separation)**: Were repeated Abstract/Results/Conclusion statements merged onto the highest-specificity empirical anchor (Results/Table) with `merge_history`, while genuinely conflicting subgroup/study claims remain unmerged and flagged in `uncertainty`?
- **Q12 (Downstream Machine Parseability)**: Do `nanopubs.trig` (4 named graphs per Nanopublication), `nanopubs.jsonld`, `nanopubs.jsonl`, `nanopubs_table.csv`, and `result.json` parse cleanly with zero manual cleaning and preserve all required `output_contract` fields?
