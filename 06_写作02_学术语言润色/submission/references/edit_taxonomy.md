# Standardized Edit Taxonomy & Rationale Quality Rubric

Every modified sentence in a polished batch MUST carry one or more controlled `edit_types` labels from this taxonomy AND a concrete, falsifiable `rationale` enabling a third-party reviewer or the manuscript author to judge whether the edit should be accepted or rejected.

---

## 1. Controlled `edit_types` Vocabulary

### A. Grammar & Morphosyntax (`改得对`)
- `grammar_agreement`: Subject-verb agreement, pronoun-antecedent agreement, singular/plural noun countability (`data are`, `equipments -> equipment`, `the results shows -> the results show`).
- `tense_voice`: Verb tense consistency across IMRaD sections or active/passive voice calibration.
- `article_preposition`: Missing/misused articles (`a/an/the`) or prepositions (`in/on/at/with/by/of/for`).
- `punctuation_mechanics`: Comma splices, serial comma, semicolons, hyphenation of compound modifiers (`high-resolution imaging`), capitalization, or Chinese/English punctuation width normalization.
- `collocation_word_choice`: Non-idiomatic verb-noun or adjective-noun pairings (`do an experiment -> conduct an experiment`, `get higher performance -> achieve higher performance`).
- `modifier_syntax`: Dangling/misplaced modifiers, faulty parallelism, run-on sentences, or broken relative clauses.

### B. Clarity, Flow & Bilingual Expression (`改得对 / 中英文表达`)
- `sentence_structure`: Restructuring long/tangled sentences or splitting overly complex clauses without altering scientific facts or claim scope.
- `conciseness_redundancy`: Removing filler words, redundant nominalizations, or pleonasms (`in order to -> to`, `the reason is because -> because`).
- `chinglish_idiomaticity`: Replacing literal Chinese-to-English constructions (`with the rapid development of`, `more and more`, `we can know that`) with natural scholarly English.
- `structural_chinglish_rewrite`: Explicit tag permitting higher edit ratio (>0.65) ONLY when a sentence suffers from severe literal-translation syntax requiring topic-comment or subject-focus reorganization while strictly preserving all invariants, hedging, causality, and scope.
- `bilingual_translation`: Cross-lingual translation or alignment explicitly requested by the task (e.g., translating a Chinese abstract/section into scholarly English).

### C. Register, Tone & Consistency (`说得像`)
- `register_academic_tone`: Elevating colloquialisms, contractions, or informal phrasing to the target genre register (`journal_paper`, `thesis`, `grant_proposal`, `rebuttal_letter`, `english_abstract`, `chinese_academic`).
- `hype_removal`: Eliminating promotional, exaggerated, or unscientific superlatives (`amazing`, `revolutionary`, `obviously`, `划时代`). If softening an absolute claim (`Tier 5 -> Tier 4`), set `needs_author_confirmation: true`.
- `terminology_unification`: Enforcing canonical domain terms, spelling (`US` vs `UK`), or compound forms locked in `terminology_locked.json`.
- `acronym_standardization`: Enforcing `Full Term (ACR)` on first occurrence and `ACR` on subsequent mentions across the full manuscript.
- `cohesion_transition`: Refining logical connectors (`however`, `furthermore`, `in contrast`) to accurately reflect logical relations without overusing stock transitions.

### D. Preservation & Review Markers (`没改坏 / 讲得清`)
- `formatting_markup`: Fixing minor spacing around Markdown/LaTeX markup while keeping all macros, math, and citations intact.
- `no_change`: Sentence was audited and intentionally left unchanged under the Minimal-Edit Principle because it is already grammatically sound, register-appropriate, and terminology-consistent.

---

## 2. Rationale Writing Rubric

### Required Elements of a Good Rationale
A valid rationale must answer **WHAT concrete defect was corrected** and **WHY it improves linguistic accuracy, register, or consistency** (and confirm invariant preservation if sensitive).

- **GOOD**: `"Fixed subject-verb agreement ('results shows' -> 'results show'), replaced literal phrasing 'get better performance' with 'achieved superior performance', and unified 'metal organic framework' to locked term 'metal-organic framework (MOF)' while preserving 'may suggest' hedging and '24.5 ± 0.8 mW cm^-2'."`
- **GOOD**: `"Replaced informal quantifier 'a lot of' with 'numerous', removed promotional adverb 'obviously', and corrected article omission before 'catalyst'; flagged for author confirmation due to hype removal."`
- **GOOD (no_change)**: `"No linguistic, terminological, or register defects identified; retained verbatim under minimal-edit policy."`

### REJECTED Vague Rationales (Caught Automatically by `audit_polishing.py`)
The deterministic auditor rejects empty or generic non-explanatory rationales such as:
- `"Improved flow."`
- `"Better wording."`
- `"Polished."`
- `"Made more academic."`
- `"Fixed grammar."` (without specifying what was fixed)
- `"润色表达"` / `"优化语言"` / `"修改语法"` (alone with no specifics)

---

## 3. When to Set `needs_author_confirmation: true`

Always flag `needs_author_confirmation: true` (and briefly state what the author must verify) when:
1. Original prose is **semantically ambiguous** (two plausible scientific readings exist; pick the most conservative reading and ask the author to confirm).
2. A **glossary conflict** exists in input materials (two competing translations or acronym expansions).
3. **Target genre/register** was not specified in `case.json`/`task.md` and conservative defaults were assumed.
4. **Hype removal** softened an absolute claim (`Tier 5 -> Tier 4`).
5. **High edit ratio** (>0.60) was required to rescue severe Chinglish or broken syntax.
6. **Suspected factual/numerical typo** in the original draft (NEVER silently change a number, unit, or citation! Keep the original value untouched and record a confirmation note asking the author to verify).
