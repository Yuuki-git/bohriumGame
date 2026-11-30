# Nanopublication Construction & Verification Methodology

This methodology operationalizes the four core engineering goals of scientific Nanopublication construction: **Atomic Decomposition (拆得细)**, **Minimal Sufficient Evidence Binding (对得上)**, **Complete Provenance Traceability (追得回)**, and **Machine-Readable Interoperability (读得懂)**.

---

## Pillar 1: Atomic Falsifiable Decomposition (拆得细)

### 1.1 The Atomicity Criterion
A scientific assertion is **atomic** if and only if:
1. It expresses **one single falsifiable proposition** `(subject, predicate, object)` under explicit `conditions_and_scope`.
2. It can be assigned a single truth/support status independently of other claims in the same paragraph.
3. Falsifying one clause does not leave another unrelated clause inside the same assertion true.

### 1.2 Compound-Sentence Splitting Rules

| Syntactic Pattern | Decomposition Rule | Example |
| :--- | :--- | :--- |
| **Coordinate outcomes** (`X increases A and decreases B`) | Split into 2 atomic assertions sharing the same `evidence_span` (or respective minimal clauses) and `conditions_and_scope`. | A1: `(X, increases, A)`<br>A2: `(X, decreases, B)` |
| **Coordinate subjects with distinct metrics** (`Method M1 reached 91% whereas M2 reached 84%`) | Split into separate metric assertions or explicit comparative assertion `(M1, outperforms, M2)` with both values in `quantitative_values`. | A1: `(M1, measured_as, 91% accuracy)`<br>A2: `(M1, outperforms, M2)` |
| **Causal chain** (`A activates B, which subsequently inhibits C`) | Split into 2 linked assertions preserving intermediate mechanism unless evidence only tests A -> C end-to-end. | A1: `(A, activates, B)`<br>A2: `(B, inhibits, C)` |
| **Main result + boundary condition** (`X improved yield by 24% at 350 K, but had no effect at 250 K`) | Split into 2 assertions with distinct `conditions_and_scope` and distinct `polarity` (`positive` vs `null_no_effect`). | A1: `(X, increases, yield)` under `350 K`<br>A2: `(X, has_no_significant_effect_on, yield)` under `250 K` |
| **Finding + prior-work contrast** (`Our catalyst reached 98% selectivity, contradicting Smith et al. who reported 72%`) | Split into empirical finding (`direct_evidence`) + epistemic contrast `(Our finding, contradicts, Smith et al. claim)` (`cited_prior_work` / `direct_evidence`). | Separate empirical measurement from literature comparison. |

### 1.3 Anti-Patterns Blocked by `audit_nanopubs.py`
- **Paragraph Dumping**: Copying 2+ sentences or >80% of a multi-sentence paragraph into `assertion_text`.
- **Multi-Clause Cramming**: Top-level semicolon-separated independent finite clauses or overly broad `assertion_text` (warning > 45 effective words, hard error > 65 effective words; statistical parentheticals and conditional noun phrases are allowed).
- **Self-Loops**: `subject` identical to `object`.
- **Condition Stripping**: Dropping dosage, organism, temperature, dataset split, or statistical subgroup that qualifies validity.

---

## Pillar 2: Minimal Sufficient Evidence Binding (对得上)

### 2.1 Minimal Sufficient Evidence Span Criterion
An `evidence_span` is **minimal and sufficient** when:
1. **Verbatim Grounding**: It is copied verbatim from the cited `paragraph_id` in `source_index.json` (never paraphrased or silently edited).
2. **Sufficiency**: Every entity, polarity, condition, and quantitative number in the assertion is directly entailed or grounded by the span.
3. **Minimality**: Removing any whole sentence from the span would remove essential justification, and unrelated flanking sentences from the same paragraph are excluded (target 1–2 sentences, <= 120 words).

### 2.2 Epistemic Evidence Classification (`evidence_type`)
- `direct_evidence`: Directly observed, measured, derived, or proved by the **present study** in the cited span (Results, quantitative tables, mathematical proofs).
- `indirect_inference`: Concluded by combining multiple observations, cross-section synthesis, or secondary mechanistic interpretation (e.g., Discussion inference not directly assayed).
- `author_hypothesis`: Speculative explanation, proposed mechanism, or future prediction marked by hedging (`we hypothesize`, `may suggest`, `could potentially`, `remains to be tested`).
- `cited_prior_work`: Finding attributed to earlier literature (`Smith et al. showed`, `previously reported [12]`) rather than newly demonstrated by the present paper.
- `visual_figure_only`: Quantitative or qualitative claim relying primarily on reading a plot/micrograph/chart whose exact numerical values are not printed in the text layer.
- `conflicting_evidence`: Span documenting internal inconsistency, failed replication, or contradiction between experiments or studies.

### 2.3 Causal Upgrade Guardrail
Never upgrade correlational/observational evidence into causal predicates (`causes`, `induces`, `prevents`, `activates`, `inhibits`, `treats`, `catalyzes`):
- If evidence reports observational correlation (`associated with`, `correlated with`, `r =`, `OR =`, `HR =`, `linked to`) without randomized intervention, genetic knockout, ablation, or mechanistic perturbation, you **MUST** use `correlates_with`, `associated_with`, or `predicts`.
- `audit_nanopubs.py` deterministically enforces this guardrail (`PRED_CAUSAL_UPGRADE`).

---

## Pillar 3: Complete Provenance Chain & Deduplication (追得回)

### 3.1 Four-Graph Nanopublication Architecture
Every exported Nanopublication strictly implements the standard W3C / Nanopub 4-named-graph model:
1. **Head Graph (`:Head`)**: Declares the Nanopublication container (`rdf:type np:Nanopublication`) and links `:assertion`, `:provenance`, and `:pubinfo`.
2. **Assertion Graph (`:assertion`)**: Encodes the atomic `(subject, predicate, object)` triple, `assertion_text`, `polarity`, `conditions_and_scope`, and structured `quantitative_values`.
3. **Provenance Graph (`:provenance`)**: Links `:assertion` via `prov:wasDerivedFrom` and `prov:hadPrimarySource` to the exact minimal `evidence_span`, `doc_id`, `section_id`, `paragraph_id`, `page` (if paginated), `figure_id`/`table_id`/`equation_id`, `evidence_type`, `confidence_rationale`, and complete source bibliographic metadata (`title`, `authors`, `year`, `identifier`, `version`, `source_locator`, `license`, `source_sha256`).
4. **Publication Info Graph (`:pubinfo`)**: Records `pav:createdOn`, `pav:createdBy`, `dcterms:license`, generator version, `content_sha256`, and deduplication derivation history.

### 3.2 Trusty-Style Content-Addressed Identifiers
Each Nanopublication receives a deterministic URI:
`urn:nanopub:sha256:<first-16-hex-of-canonical-sha256>`
computed over the canonical JSON serialization of `(assertion, evidence, provenance)`. Re-running on identical inputs yields identical `nanopub_id` values across repeated evaluations.

### 3.3 Deduplication & Conflict Preservation
- **Exact/Near Duplicates**: Claims repeated between Abstract, Results, and Conclusion with identical normalized `(subject, predicate, object, conditions_and_scope, polarity)` MUST be merged into one canonical Nanopublication anchored to the **highest-specificity empirical evidence** (Results/Table over Abstract/Conclusion), recording the merged location in `merge_history` and `change_records`.
- **Genuine Conflicts**: Two assertions with opposing `polarity` or conflicting measurements under comparable conditions are **NEVER merged**; both are preserved with `evidence_type` / tags noting the conflict and logged in `uncertainty`.

---

## Pillar 4: Machine-Readable Interoperability & Deterministic Audit (读得懂)

Before exporting final outputs, `audit_nanopubs.py --strict` verifies 7 deterministic gates:
1. Atomicity & non-dumping (`ATOM_*`)
2. Controlled predicate vocabulary, causal tier, & polarity direction (`PRED_*`)
3. Verbatim evidence span grounding, minimality, & numeric consistency (`EVID_*`)
4. Evidence type & confidence rationale discipline (`TYPE_*`)
5. Provenance completeness & anti-fabrication (`PROV_*`)
6. Exact & near-duplicate detection (`DUP_*`)
7. TriG 4-graph & JSON-LD serialization validity (`SERIAL_*`)

All final outputs are exported cleanly in five interoperable formats (`nanopubs.trig`, `nanopubs.jsonld`, `nanopubs.jsonl`, `nanopubs_table.csv`, `nanopubs_report.md`) alongside contract-preserving `/app/output/result.json`.
