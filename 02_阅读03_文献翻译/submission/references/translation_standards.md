# Scientific Literature Translation Standards (EN ↔ ZH)

These rules govern every translation batch produced under the `literature-translation` Skill. Accuracy, terminology stability, logical fidelity, and traceability strictly outrank stylistic polish.

## 1. Locked Terminology Enforcement (术语稳)

1. **Zero Drift Across All Sections**: Every term marked `locked: true` in `/app/work/glossary/glossary_locked.json` MUST be rendered using its exact `target_term` across **Title, Abstract, Headings, Body Paragraphs, Figure Captions, Table Captions, Table Headers/Cells, Footnotes, and Conclusions**.
2. **Case-Provided Glossary Priority**: Any term supplied in `/input/case.json`, `task.md`, or an attached glossary file (`priority: mandatory`) overrides domain conventions and automated guesses.
3. **Acronym Convention**:
   - At first appearance of a `Full Term (ACR)` pair in EN→ZH: render as `锁定中文译名（Full Term，ACR）` or `锁定中文译名（ACR）` (keep the exact locked target term verbatim so automated checks pass cleanly).
   - At subsequent appearances where the source uses only `ACR`, either keep `ACR` verbatim or use the locked `target_term`. Never invent a second Chinese synonym for the same acronym.
4. **Verbatim Scientific Identifiers**: Preserve chemical formulas (`g-C3N4`, `TiO2`, `BiVO4`), gene/protein symbols, model names, standard statistical acronyms (`ANOVA`, `RMSE`), DOIs, and URLs verbatim unless the case glossary explicitly specifies a translation.

## 2. Structural Completeness & 1-to-1 Alignment (段落全)

1. **No Summarization or Omission**: Translate every sentence in every `in_scope` unit completely. Never compress multi-sentence paragraphs into gists or merge two `unit_id`s into one.
2. **Strict Unit Bijection**: Output JSON MUST contain the exact ordered `unit_id`s provided in `batch_XX_scaffold.json` — zero missing units, zero invented unit IDs, zero duplicates.
3. **Sentence Boundary Preservation**: Maintain clear sentence correspondence whenever grammatical structure allows so reviewers can verify every sentence against the source.
4. **Tables, Captions, and Equations**:
   - Translate `caption` and `table_caption` in full, keeping exact numbering (`Fig. 1` → `图1` or `Fig. 1`, `Table 2` → `表2` or `Table 2`).
   - Preserve Markdown pipe table column count (`| col1 | col2 |`) in `table_header` and `table_row` units, translating all header labels consistently with the locked glossary while keeping numeric cell values exact.
   - Keep pure mathematical formulas and display equation tags `(1)`, `(2a)` verbatim; translate any surrounding prose explanation faithfully.
5. **References (`unit_type: reference`)**: Preserve bibliographic entries verbatim (authors, title, journal, year, volume, pages, DOI) unless `task.md` explicitly requests translating reference titles.

## 3. Logical, Numeric, and Relational Precision (关系准)

1. **Negation & Statistical Significance**:
   - Never soften or flip negative findings:
     - `did not exhibit statistically significant degradation` → `未表现出具有统计学意义的降解` (NEVER omit `未` / `不显著`).
     - `failed to converge` → `未能收敛`; `in the absence of` → `在缺乏……的情况下`; `without altering` → `且未改变`.
2. **Limitation & Exclusive Scope**:
   - Preserve exact scope qualifiers: `only` (`仅` / `只`), `solely` (`唯独` / `仅仅`), `exclusively` (`仅限于`), `unless` (`除非`), `except` (`除……外`), `at least` (`至少`), `at most` (`至多` / `不超过`), `under anaerobic conditions` (`仅在厌氧条件下`).
3. **Contrast, Concession, and Causality**:
   - Retain logical pivots explicitly: `however` (`然而`), `whereas` (`而`), `although` (`尽管`), `unlike` (`与……不同`), `therefore` (`因此`), `attributed to` (`归因于`).
4. **Epistemic Hedging**:
   - Match claim strength precisely: do not escalate `may suggest` / `indicates` / `could potentially` (`可能提示` / `表明` / `潜在地`) into absolute claims (`证明` / `证实`).
5. **Coreference & Nested Clauses**:
   - Consult `context_before` in `batch_XX.json` to resolve pronouns (`this catalyst`, `these results`, `the former`, `its`) across chunk boundaries accurately.
   - Break deeply nested English relative clauses or passive chains into clear, natural Chinese academic syntax without losing modifiers, conditions, or agent/patient roles.
6. **Protected Tokens & `{v0}`/`{v1}` Placeholders (Zero Tolerance for Mutation)**:
   - Numbers, decimals, scientific notation (`1.5 × 10^-4`), uncertainties (`12.4 ± 0.3`), percentages (`95.2%`), and `p`-values (`p < 0.01`, `R^2 = 0.994`) MUST match source digits identically.
   - Inline LaTeX formulas (`$...$`, `\(...\)`), chemical formulas (`g-C3N4`, `TiO2`, `H2O`), scientific units (`mmol g^-1 h^-1`, `nm`, `°C`, `MPa`, `eV`), DOIs/URLs, and citation markers (`[1]`, `[1, 2]`, `[3-5]`, `(Smith et al., 2020)`) MUST remain verbatim and stay attached to the exact claim they support.
   - On formula-dense passages, you may preserve the `{v0}`/`{v1}` placeholders shown in `masked_source_text` / `protected_spans`; `audit_translation.py` and `export_bilingual.py` deterministically verify and restore every `{vN}` placeholder to its byte-exact original span.

## 4. Two-Pass Reflection Repair Protocol (Targeted, Token-Efficient)

- **Pass 1 (Glossary-Locked Draft)**: Translate every unit faithfully following Sections 1–3 and save each batch immediately.
- **Pass 2 (Scripted Audit + Targeted Reflection)**: Run `translate_workflow.py audit`. Only revisit units flagged in `repair_queue` (plus spot-checking Title, Abstract, Conclusions, and `WARNING` polarity/collapse items). For each flagged unit, verify five dimensions before editing:
  1. Exact locked terminology match;
  2. Negation, scope limitation, contrast, and epistemic hedging accuracy;
  3. Coreference alignment with preceding context;
  4. Formal, objective academic register (no colloquialisms or ungrounded additions);
  5. Exact preservation of numbers, units, formulas, citations, and figure/table IDs.

## 5. Verifiability & Honest Uncertainty Tagging (可核验)

1. **Rationale Field**: For every substantive unit, populate `rationale` concisely (e.g., noting locked terms enforced, coreference resolved from previous unit, or syntactic restructuring applied).
2. **Standardized Uncertainty Tags**: Whenever source text is missing, blurry, ambiguous, or unverified, explicitly include the appropriate tag in BOTH `target_text` and `uncertainty_flags` — NEVER silently guess or fabricate content:
   - `[IMAGE_ONLY]` — Scanned page, embedded image-only figure/table/formula with no extractable text layer.
   - `[OCR_LOW_CONFIDENCE]` — Text recovered via OCR with low confidence or suspected character/digit corruption; must be checked against original PDF.
   - `[MANUAL_REVIEW]` — Any span requiring human domain verification (e.g., damaged text, conflicting numbers in source).
   - `[AMBIGUOUS_TERM]` — Term with multiple plausible domain translations where no case glossary disambiguates it; state chosen rendering and alternative in `rationale`.
   - `[UNVERIFIED]` — Formula symbol, citation index, or table cell that could not be verified unambiguously from extracted text.
   - `[TRUNCATED_SOURCE]` — Source file cuts off mid-sentence or mid-table.
