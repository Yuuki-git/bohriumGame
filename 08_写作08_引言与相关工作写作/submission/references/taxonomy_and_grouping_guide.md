# Taxonomy & Multi-Dimensional Related Work Grouping Guide (`分得清`)

## 1. Core Principle: Compare Along Shared Dimensions, Never Concatenate Abstracts

A baseline LLM failure mode in academic writing is the **chronological or author-by-author laundry list**:
> *Bad (Laundry List)*: "In 2020, Author A proposed Method X and achieved 85%. In 2021, Author B introduced Method Y based on attention. In 2022, Author C developed Method Z for graph data."

Peer reviewers immediately penalize this pattern because it fails to explain *why* methods differ, *under what conditions* each succeeds, and *what structural trade-off* remains unresolved.

## 2. Five Canonical Comparison Dimensions

Every `related_work_groups` entry in `argument_blueprint.json` compares works across explicit analytical dimensions:

1. **`problem_setting`**: Exact input/output assumptions, supervision regime (e.g., fully supervised vs. zero-shot shift, static vs. streaming), and physical/system constraints.
2. **`method_route`**: Core algorithmic, mathematical, or experimental mechanism uniting the group (e.g., spectral Laplacian eigen-filtering vs. local spatial message passing; physics-informed PDE regularization vs. purely data-driven neural operators).
3. **`data_and_eval_regime`**: Scale, modality, synthetic-vs-real nature, and evaluation metrics used in the cited study.
4. **`applicable_conditions`**: Necessary conditions for the method to hold (e.g., homophilic graph topology, high SNR, dense calibration labels, stationary distributions).
5. **`verified_limitation`**: Documented failure mode, computational bottleneck, or unaddressed regime grounded strictly in `literature_catalog.json` (`abstract_or_notes` or full text).

## 3. Paragraph Construction Blueprint for Each Thematic Subsection

Each subsection (`2.1 Route A`, `2.2 Route B`, ...) should follow a **3-move comparative arc**:

- **Move 1 — Route Formulation & Unifying Principle**: Open by defining what unites the route and why researchers pursue it, citing representative works together (`[cite:w1, w2]`).
- **Move 2 — Intra-Route Trade-Off Comparison**: Contrast how works within the route navigate key trade-offs (`While [cite:w1] enforces global consistency via ..., [cite:w2] reduces complexity to linear time by ..., yet at the cost of ...`).
- **Move 3 — Shared Route Boundary**: Synthesize the structural limitation that persists across the entire route (`Nevertheless, both formulations rely on ..., causing severe degradation when ...`), setting up the research gap naturally.

## 4. Closing Synthesis Transition

Always conclude the Related Work section (`related_work_closing_synthesis`) by contrasting the complementary failure modes of Route A and Route B and stating how the current manuscript's mechanism resolves that exact tension without inheriting their prohibitive assumptions.
