# Methodology: Four-Pillar Dual-Channel Academic Language Polishing

## 1. Core Philosophy

Generic LLM rewriting frequently degrades scientific manuscripts in four subtle ways:
1. **Masking rather than fixing errors**: Rewriting entire paragraphs hides grammatical fixes while introducing unnecessary lexical churn.
2. **Register & terminology drift**: Terms oscillate between Introduction and Methods (`metal-organic framework` vs `metal organic framework`; `analyze` vs `analyse`), acronyms appear before definition, or promotional hype slips in.
3. **Silent semantic corruption**: Polishing upgrades cautious claims (`may suggest` -> `demonstrates`), converts correlation into causation (`associated with` -> `causes`), drops restrictive conditions (`only under dry nitrogen`), or mutates numbers, units, and citations.
4. **Opaque diffing**: Authors receive a monolithic rewritten block with no sentence-level justification and cannot tell *why* a sentence was altered or whether scientific intent shifted.

This skill eliminates all four failures through a **Dual-Channel Architecture**:
- **Channel A (Bounded Minimal-Edit Linguistic Polishing)**: Guided by a locked full-manuscript terminology registry (`terminology_locked.json`) and genre-specific register rules (`style_profiles.json`), edits are performed at the exact sentence unit (`P{para}_S{sent}`) with controlled `edit_types` and falsifiable `rationale`.
- **Channel B (Deterministic 8-Axis Python Audit Gate)**: Independent, zero-hallucination code checks every edited sentence against its original baseline fingerprint before export is allowed to complete cleanly.

---

## 2. The Four Pillars Mapped to Implementation

| Pillar | Problem Solved | Deterministic Mechanism |
| --- | --- | --- |
| **改得对 (True Correction)** | Fix real grammar, syntax, collocation, punctuation, and Chinglish flaws without hiding behind loose paraphrases | Sentence-aligned editing (`P{para}_S{sent}`), Chinglish diagnostic scanner, token-level edit ratio guard, controlled `edit_types` |
| **说得像 (Register & Term Lock)** | Match genre register (`journal_paper`, `thesis`, `grant_proposal`, `rebuttal_letter`, `english_abstract`, `chinese_academic`) and unify terms/acronyms across all sections | Global `lock_terminology.py` pre-pass + full-manuscript post-audit sweep for forbidden variants, spelling consistency, acronym first-mention lifecycle, and forbidden hype/colloquialisms |
| **没改坏 (Semantic & Invariant Conservation)** | Prevent silent claim strengthening/weakening, correlation-to-causation drift, negation/scope loss, or number/citation/math corruption | 5-tier epistemic hedging comparator, causality-vs-correlation classifier, negation/scope/quantifier guard, 100% numeric/unit/p-value/citation/ref/math invariant comparator, LaTeX brace balance check |
| **讲得清 (Auditable Change Ledger)** | Give authors and reviewers complete transparency on every single edit | Dual deliverable: clean directly usable manuscript (`.md`/`.tex`/`.txt`/`.docx`) + sentence-by-sentence change log with inline word diffs (`[-old-]{+new+}`), edit types, concrete rationales, epistemic delta, and `author_confirmation_checklist.md` |

---

## 3. Comparison Boundaries vs. Existing Approaches

| Capability | Unassisted Base LLM | Generic Grammar Checkers | Machine Translation Tools | This Skill (`academic-language-polishing`) |
| --- | --- | --- | --- | --- |
| Preserves numbers, units, p-values, citations, LaTeX math | Best-effort; silent drift on long drafts | Partial; often breaks LaTeX/math | Frequent citation/unit corruption | **100% deterministic invariant audit** |
| Guards 5-tier hedging strength & correlation vs. causation | Frequently inflates `may suggest` -> `demonstrates` | Not tracked | Frequently shifts modality | **Deterministic before/after epistemic & causality gate** |
| Enforces cross-section glossary & `Full Term (ACR)` lifecycle | Drifts across long sections | Sentence-local only | Inconsistent across paragraphs | **Global pre-lock + full-manuscript post-sweep** |
| Produces auditable sentence-level ledger + confirmation checklist | Rarely unless heavily prompted; often vague rationales | Inline popups only | None | **Mandatory structured ledger + vague-rationale rejection** |
| Format fidelity (`.md` / `.tex` / `.txt` / `.docx` + preview) | Often outputs prose snippets | Platform-locked | Plain text | **Format-preserving reassembly + DOCX preview probe** |

*Note: Table above describes architectural capability boundaries rather than claimed benchmark scores. Empirical quality gain on formal cases is measured exclusively by the evaluation harness.*
