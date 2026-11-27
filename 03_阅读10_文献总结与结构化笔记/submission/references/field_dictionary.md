# Field Dictionary & Verification Taxonomy

This dictionary specifies every structured field in `notes_draft.json`, `structured_notes.json`, `structured_notes.md`, `knowledge_items.jsonl`, and `paper_card_row.csv`. Consistent field semantics ensure that notes produced across different papers can be compared side-by-side without schema drift.

---

## 1. Core Status & Verification Enums

### `reporting_status` (Mandatory on Paper Card, Condition Boundaries, Task Answers)

| Value | Meaning | Required Accompaniment |
| --- | --- | --- |
| `reported` | Explicitly stated in the indexed source text (or legible extracted caption/table). | Non-empty `value` + at least 1 valid provenance `anchor` with verbatim `evidence_quote`. |
| `not_reported` | Searched across the relevant sections of the paper and genuinely absent (e.g., no code URL, no sample size `n`, no temperature specified). | Non-empty `reason_if_unreported` naming the searched sections/pages. Do NOT extrapolate or fill guessed values. |
| `cannot_determine` | Present only in unreadable/missing media (e.g., scanned page without OCR, encrypted PDF, plot value without table, garbled formula, or internal contradiction in source). | Non-empty `reason_if_unreported` explaining the exact blockage or conflict, plus matching entry in `uncertainty_and_conflicts`. |

### `verification_mode` (Mandatory on Every Item)

| Value | Meaning | Examples |
| --- | --- | --- |
| `machine_checkable` | Directly checkable against the indexed text layer by `verify_notes.py` (exact strings, numbers, dates, sample sizes, explicit experimental parameters, author-stated limitations, code URLs). | `title`, `year`, `datasets_materials_and_samples`, `key_quantitative_findings`, explicit numeric condition boundaries, verbatim definitions. |
| `human_review_required` | Requires domain judgment, synthesis across sections, interpretation of non-text figures/plots, OCR verification, or identification of implicit/unreported flaws. | `research_problem_and_gap`, `enabling_premises_and_conditions` (when synthesized), `unreported_or_implicit_limitations`, `applicability_and_generalization_boundaries`, OCR-derived items. |

---

## 2. Standardized Comparable Paper Card (`paper_card`)

Every key in `paper_card` is an object:
```json
{
  "label": "Human-Readable Label",
  "value": "Concise grounded text",
  "reporting_status": "reported | not_reported | cannot_determine",
  "reason_if_unreported": "Required when status != reported",
  "verification_mode": "machine_checkable | human_review_required",
  "anchors": [ /* >= 1 anchor when reported */ ]
}
```

| Field Key | Default Verification Mode | What to Record | Cross-Paper Comparison Role |
| --- | --- | --- | --- |
| `title` | `machine_checkable` | Exact title from frontmatter. | Unique paper display key. |
| `authors` | `machine_checkable` | Author names (and affiliations if stated). | Attribution & lab/group linkage. |
| `year` | `machine_checkable` | 4-digit year as printed in source (or `not_reported`). | Chronological ordering. |
| `venue_or_source` | `machine_checkable` | Journal, conference, preprint server, or report series. | Publication tier / peer-review status. |
| `doi_or_identifier` | `machine_checkable` | DOI, arXiv ID, PMID, or patent/report ID. | Persistent machine join key. |
| `domain_and_study_type` | `human_review_required` | Discipline + design (experimental, computational, clinical RCT, benchmark, theoretical proof, survey). | Prevents apples-to-oranges comparison. |
| `research_problem_and_gap` | `human_review_required` | Concrete scientific bottleneck and what prior approaches failed to resolve. | Problem-space clustering. |
| `research_questions_or_hypotheses` | `human_review_required` | Explicit RQs, hypotheses, or design criteria. | Alignment with findings. |
| `datasets_materials_and_samples` | `machine_checkable` | Exact datasets, chemical compositions, material batches, cohorts, sample size `n`, splits. | Controls & data-scope comparability. |
| `methods_and_experimental_setup` | `machine_checkable` | Apparatus, synthesis/protocol steps, model architecture, hyperparameters, instrumentation. | Reproducibility & protocol comparison. |
| `baselines_and_evaluation_metrics` | `machine_checkable` | Comparator methods/controls and exact quantitative metrics/units. | Fair benchmark comparison. |
| `key_quantitative_findings` | `machine_checkable` | Headline numbers with units, baseline deltas, error bars/SD/CI, and statistical significance if reported. | Quantitative evidence synthesis. |
| `enabling_premises_and_conditions` | `human_review_required` | Core environmental, operational, statistical, or theoretical conditions required for findings to hold. | **Prevents over-generalization ("留得住")**. |
| `main_conclusions` | `human_review_required` | Conclusions strictly bounded by the reported data and conditions. | Claim-to-evidence boundary. |
| `author_stated_limitations` | `machine_checkable` | Limitations, failure modes, or caveats explicitly acknowledged by authors. | Honest scope comparison. |
| `unreported_or_implicit_limitations` | `human_review_required` | Missing controls, absent uncertainty bounds, untested regimes, or omitted details noticed during reading. | Critical appraisal (clearly separated from author claims). |
| `code_and_data_availability` | `machine_checkable` | URLs, repository names, accession numbers, or `not_reported` after checking end-matter. | Reproducibility audit. |
| `applicability_and_generalization_boundaries` | `human_review_required` | Where the result transfers reliably vs where transfer is unsupported. | Downstream reuse guidance. |

Custom fields specified in `/input/case.json` (`custom_fields`, `required_note_fields`, etc.) are appended automatically with the exact same object schema.

---

## 3. Native Section-Aligned Digest (`section_summaries[]`)

Each entry corresponds 1-to-1 with a native section in `paper_index.json` in exact original reading order:

| Field | Type | Requirement |
| --- | --- | --- |
| `section_id` | string | Exact ID from `paper_index.json` (e.g., `sec_02`). |
| `native_number` | string | Exact numbering from paper (`"2.1"`, `"II"`, `""`). |
| `native_title` | string | Exact heading text from paper (do not rename into generic IMRaD labels). |
| `level` | integer | Hierarchy depth (`1` = top section, `2` = subsection, `3` = sub-subsection). |
| `page_start`, `page_end` | integer | First and last page of the section. |
| `paragraph_id_range` | string | Span of indexed paragraph IDs (e.g. `p2_b003..p3_b011`). |
| `purpose` | string | Role of this section in the paper's argumentative arc. |
| `core_argument_and_methods` | string | Key reasoning, formulation, experimental design, or analytical steps. |
| `key_evidence_and_results` | string | Specific metrics, tables/figures, proofs, or `"No empirical results (conceptual/setup section)"`. |
| `transition_from_previous` | string | How this section logically follows from the preceding section. |
| `transition_to_next` | string | What question, artifact, or result this section passes to the next section. |
| `conditions_and_caveats` | string | Assumptions, control parameters, or caveats stated inside this section. |
| `verification_mode` | enum | `machine_checkable` or `human_review_required`. |
| `anchors` | anchor[] | At least 1 verified provenance anchor inside this section. |

---

## 4. Validity Conditions & Boundary Ledger (`condition_boundaries[]`)

Captures the premises that make each major claim hold ("留得住"):

| Field | Type / Values | Requirement |
| --- | --- | --- |
| `boundary_id` | string | Unique ID (`cb_01`, `cb_02`, ...). |
| `claim_ref` | string | Short name of the linked finding/conclusion. |
| `finding_statement` | string | Exact finding or conclusion being bounded. |
| `condition_type` | enum | `experimental_setup`, `material_parameter`, `sample_population`, `statistical_assumption`, `environmental_regime`, `computational_regime`, `scope_constraint`, or `not_specified`. |
| `enabling_conditions` | string | Specific parameters/assumptions required (e.g., `"25 °C under dry Ar atmosphere (H2O < 0.5 ppm)"`). |
| `failure_or_exclusion_regime` | string | Tested failure regime, excluded population, or explicit `"not_reported in source"`. |
| `reporting_status` | enum | `reported`, `not_reported`, or `cannot_determine`. |
| `reason_if_unreported` | string | Required when `condition_type == "not_specified"` or `reporting_status != "reported"`. |
| `verification_mode` | enum | `machine_checkable` or `human_review_required`. |
| `anchors` | anchor[] | At least 1 verified anchor when `reporting_status == "reported"`. |

---

## 5. Atomic Searchable Knowledge Items (`knowledge_items[]`)

Self-contained reusable entries exported into `knowledge_items.jsonl` and Markdown Section 4:

| Field | Type / Values | Requirement |
| --- | --- | --- |
| `item_id` | string | Unique ID (`ki_01`, `ki_02`, ...). |
| `item_type` | enum | `concept`, `variable`, `method`, `finding`, `equation`, `material`, `dataset`, `metric`, `limitation`. |
| `canonical_term` | string | Standardized canonical name. **Never split an acronym and its full name into two items** (e.g. put `"Solid-State Electrolyte"` as `canonical_term` and `["SSE"]` in `aliases`). |
| `aliases` | string[] | Acronyms, abbreviations, bilingual equivalents (`"固态电解质"`), or synonym variants. |
| `summary` | string | Self-contained, reusable explanation understandable outside the paper. |
| `quantitative_values` | string | Exact numbers/units/ranges if applicable (audited by `verify_notes.py`). |
| `conditions_of_validity` | string | When/where this item holds (required to avoid false cross-item contradictions). |
| `related_items` | string[] | Related `item_id` values (`["ki_02", "ki_05"]`). |
| `tags` | string[] | Lowercase kebab-case retrieval tags (e.g., `["solid-state-battery", "ionic-conductivity"]`). |
| `verification_mode` | enum | `machine_checkable` or `human_review_required`. |
| `anchors` | anchor[] | At least 1 verified provenance anchor. |
