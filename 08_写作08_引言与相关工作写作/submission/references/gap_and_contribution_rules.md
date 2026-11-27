# Grounded Background, Gap Derivation & Contribution Alignment Rules (`立得住` · `说得实` · `对得上`)

## 1. Grounded Background (`立得住`) — Zero Throat-Clearing Openers

- **Forbidden Clichés**: Never open with empty popularity appeals such as *"In recent years, X has attracted widespread attention"*, *"With the rapid development of Y"*, or *"近年来，随着…的快速发展，…受到了广泛关注"*.
- **Required Opening Formula**:
  1. **Operational Domain & Task**: Name the concrete scientific or engineering task and its operational requirement.
  2. **Technical Constraint**: Specify the exact physical, statistical, or computational tension that makes existing solutions brittle.
  3. **Why Now**: Explain the realistic regime shift (e.g., edge latency budgets, non-stationary operating conditions, multi-modal sensor coupling) driving the need for a principled solution now, anchored to verified citations `[cite:...]` and `own_work_facts.json`.

## 2. Literature-Derived Research Gaps (`说得实`) — Epistemic Discipline

Every item in `research_gaps` must use one of four explicit `derivation_type` values:

| `derivation_type` | When to Use | Required Evidence |
| --- | --- | --- |
| `literature_limitation` | >= 1 cited work explicitly exhibits a bottleneck, strong assumption, or scalability limit. | `derived_from_work_ids` (>= 1) + non-empty `verified_limitation` in `related_work_groups` + `addressed_by_our_mechanism`. |
| `inter_study_conflict` | Two or more cited works report tensioning trade-offs or conflicting conclusions across regimes. | `derived_from_work_ids` (>= 2) + contrast summary + `addressed_by_our_mechanism`. |
| `uncovered_regime` | Existing routes cover Regime A and Regime B separately, leaving their coupled intersection unaddressed. | `derived_from_work_ids` (>= 1) documenting each covered regime + `addressed_by_our_mechanism`. |
| `author_judgment` | External bibliography is absent/incomplete, or the gap arises from practical deployment constraints not yet benchmarked in catalog papers. | Matching entry in `epistemic_disclosures` + explicit prose qualifier (*"in our assessment"*, *"working hypothesis"*, *"本文判断"*). |

## 3. 1-to-1 Contribution-to-Evidence Alignment (`对得上`)

Every contribution bullet must satisfy four deterministic invariants enforced by `audit_intro_related.py`:

1. **Internal Artifact Anchor**: Must cite >= 1 real `method_components` ID (`MC1`, ...), section (`SEC_02`, `Section 3.2`), figure (`Fig. 1`), table (`Table 1`), or equation (`Eq. (2)`) present in `own_work_facts.json`. Never invent `Table 9` or `Fig. 7`!
2. **Exact Metric Fidelity**: Every percentage, metric value, delta, or speedup claimed for our work in the Introduction or Contributions must match `own_work_facts.json` (`verified_metrics`, which includes both raw table cells and exact derived table deltas). Never round `94.2%` up to `95%` or inflate numbers!
3. **Explicit Scope Boundary**: State the evaluated benchmark/regime in `scope_and_boundary` so claims match actual experiments.
4. **Zero Absolutist Hype**: Never write *"completely solves all challenges"*, *"universally optimal"*, or *"彻底解决所有难题"*.
