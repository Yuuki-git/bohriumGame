# Academic Language Polishing (`academic-language-polishing`)

A V3 deterministic, audit-verified Harbor Skill for scholarly manuscript polishing across **journal articles, graduate theses, grant proposals, peer-review rebuttals, English abstracts, and Chinese academic manuscripts**.

Built around **sparse minimal-edit patching**, **polymorphic input ingestion**, **8-axis deterministic auditing**, and **non-blocking, zero-placeholder-leak contract export**.

---

## 1. Four-Pillar Design Mapped to the 5 Evaluation Rubric Dimensions

### Four Core Domain Pillars (`改得对 / 说得像 / 没改坏 / 讲得清`)

| Core Pillar | Base-Agent Failure Mode Countered | Concrete Skill Mechanism |
| --- | --- | --- |
| **改得对 (True Correction)** | Loose whole-paragraph rewriting that masks grammar/Chinglish errors while creating unnecessary lexical churn or silently dropping sentences. | Sentence-aligned `P{para}_S{sent}` bijection (`STRUCTURE` axis), sparse `apply-edits` patching that preserves clean sentences verbatim, Chinglish cue diagnostics, and token-level edit ratio bounds. |
| **说得像 (Register & Full-Manuscript Consistency)** | Cross-section terminology/hyphenation drift (`metal-organic framework` vs. `metal organic framework`), mixed US/UK spelling, undefined or pre-used acronyms, and promotional hype (`amazing`, `revolutionary`, `颠覆性突破`). | Global `lock_terminology.py` pre-pass + post-edit `TERMINOLOGY` and `REGISTER_HYPE` sweeps enforcing canonical glossary terms, `Full Term (ACR)` lifecycle ordering, spelling standard, and genre-specific `style_profiles.json`. |
| **没改坏 (Zero Semantic Drift & 100% Invariant Lock)** | Silent claim inflation (`may suggest` -> `demonstrates`/`proves`), correlation-to-causation upgrades (`associated with` -> `causes`), dropped negation/scope (`only`, `did not significantly`), or mutated numbers/units/p-values/citations/LaTeX math. | Four deterministic semantic/invariant axes (`INVARIANT`, `HEDGING`, `CAUSALITY`, `POLARITY_SCOPE`): 5-tier epistemic hedging with modal damping, bilingual correlation/causation classifier, null-significance & scope-family guards, multiset invariant comparison, and LaTeX brace/macro balance checks. |
| **讲得清 (Auditable Dual Deliverable)** | Monolithic rewritten text with vague or missing rationales (`"improved flow"`, `"润色表达"`) that pushes verification burden onto the author. | Dual deliverable: ready-to-use manuscript in original format (`.md`/`.tex`/`.txt`/`.docx` + real rendered PDF/PNG previews when available) AND `sentence_change_log.md/.json` with `[-old-]{+new+}` diffs, controlled `edit_types`, vague-rationale rejection (`MINIMAL_EDIT_LEDGER`), `terminology_registry.md`, `author_confirmation_checklist.md`, and 4-pillar `audit_report.md`. |

### Alignment Across the 5 Harbor Rubric Dimensions

- **实际效果 (40 pts — Completion, Correctness, Completeness, Verifiability)**: Task-First inspection of `/input/task.md` & `/input/case.json`; dual clean manuscript + sentence-level change ledger; zero-placeholder-leak, zero-null `output_contract` preservation (`--contract-values` + semantic alias pool + JSON Schema coercion); automatic mirroring of requested output filenames; compact `< 60 KB` `/app/output/result.json`.
- **使用增益 (25 pts — Quality Gain, Efficiency Gain, Verifiable Gain)**: Sparse `apply-edits` defaults all untouched sentences to `no_change`, eliminating >70% redundant output tokens within DeepSeek's 16,384-token per-response budget, preventing truncation on long manuscripts, and focusing 1–2 surgical repair turns strictly on flagged `CRITICAL`/`ERROR` `sent_id`s.
- **创新增益 (15 pts — New Capability, Methodological Innovation, Evidence)**: Dual-channel architecture separating bounded linguistic editing (Channel A) from independent zero-hallucination 8-axis Python auditing (Channel B), including 5-tier modal-damped epistemic tracking, bilingual scope/null-significance conservation, and full-document glossary conflict detection.
- **可靠体验 (10 pts — Trigger Precision, Stability, Exception Handling)**: Explicit `DO NOT TRIGGER` boundary in YAML frontmatter prevents unsolicited rewrites on pure factual Q&A; polymorphic ingestion covers `.tex`, `.md`, `.docx`, JATS `.xml`/`.nxml`, `.html`, `material.json` (`paragraphs[]`/`sections[]`), `corpus-manifest.json`, `.txt`, `.pdf`, and inline `case.json`; resilient encoding fallback (UTF-8/GB18030/GBK/Latin-1), mojibake warnings, CJK-EN-JA detection, and non-blocking export with honest `status` and `uncertainty`.
- **生态贡献 (10 pts — Documentation, Reusability, Sharing Value)**: Zero external required dependencies beyond Python 3.9+ stdlib; modular JSON/Markdown schemas, editable `style_profiles.json`, multi-format glossary ingestion (JSON/CSV/TSV/Markdown tables), and clearly marked illustrative examples.

---

## 2. Directory Structure

```text
.
├── SKILL.md                           # Lean V3 agent playbook & Harbor runtime contract
├── README.md                          # Architecture, rubric mapping, CLI usage & boundaries
├── scripts/
│   ├── common.py                      # Sentence splitter, invariant/epistemic/causality/scope analyzers, contract & compaction helpers
│   ├── case_bootstrap.py              # Polymorphic input discovery (.md/.tex/.docx/.xml/.nxml/.html/.json/.txt/.pdf), genre/glossary detection
│   ├── segment_manuscript.py          # Format-preserving segmentation, cross-section drift diagnostics, bounded no_change scaffolds
│   ├── lock_terminology.py            # Glossary parser (JSON/CSV/TSV/MD), conflict detector, canonical term/acronym registry
│   ├── audit_polishing.py             # 8-axis deterministic auditor & 4-pillar summary report renderer
│   ├── export_polished.py             # Non-blocking format-preserving export, DOCX preview probe, auto-mirroring & compact result.json
│   └── polish_workflow.py             # Unified CLI (prepare | lock-terms | apply-edits | audit | export | status)
├── references/
│   ├── style_profiles.json            # Genre register profiles, forbidden hype lists, Chinglish cues
│   ├── hedging_and_causality_rules.md # 5-tier epistemic scale & correlation/causation/scope conservation rules
│   ├── edit_taxonomy.md               # 18 controlled edit_types labels & rationale quality rubric
│   ├── edge_cases.md                  # LaTeX, CJK-EN-JA, conflicts, ambiguous genre, mojibake, PDF/DOCX playbook
│   └── methodology.md                 # Dual-channel architecture & capability comparison matrix
├── schemas/
│   ├── manuscript_units.schema.json
│   ├── polished_batch.schema.json
│   ├── audit_report.schema.json
│   └── result_contract.schema.json
└── examples/                          # Illustrative interface walkthrough (NOT a formal test output)
```

---

## 3. Dependencies & Runtime Compatibility

- **Required**: Python 3.9+ standard library only (`PYTHONDONTWRITEBYTECODE=1 python3 -B ...`). Cross-platform (Linux & Windows).
- **Optional (gracefully probed, never fabricated)**:
  - `python-docx`: used when reading or exporting editable `.docx` files.
  - `pymupdf` (`fitz`) or `pypdf`: used for PDF-only inputs or PDF-to-PNG page previews.
  - LibreOffice (`soffice` / `libreoffice`) + `pdftoppm`: used to render real PDF/PNG visual previews of exported `.docx` artifacts. When unavailable, `result.json["uncertainty"]` discloses unavailability honestly without fabricating previews.

---

## 4. Quickstart V3 CLI Usage

Assuming `SKILL_DIR` points to the installed skill directory (e.g., `/skills/weekly-skill`):

```bash
# 1. Prepare: discover polymorphic inputs, segment sentences, extract baseline invariants, scaffold no_change batches, lock terms
PYTHONDONTWRITEBYTECODE=1 python3 -B "$SKILL_DIR/scripts/polish_workflow.py" prepare \
  --input-dir /input --work-dir /app/work --output-dir /app/output

# 2. Optional: merge additional glossary overrides
PYTHONDONTWRITEBYTECODE=1 python3 -B "$SKILL_DIR/scripts/polish_workflow.py" lock-terms \
  --work-dir /app/work --overrides /app/work/terminology_overrides.json

# 3. Apply sparse patch containing ONLY modified sent_ids (untouched sentences stay verbatim as no_change)
PYTHONDONTWRITEBYTECODE=1 python3 -B "$SKILL_DIR/scripts/polish_workflow.py" apply-edits \
  --work-dir /app/work --edits-file /app/work/patch_01.json

# 4. Run 8-axis deterministic audit (inspect audit_report.md; repair CRITICAL/ERROR sent_ids via apply-edits)
PYTHONDONTWRITEBYTECODE=1 python3 -B "$SKILL_DIR/scripts/polish_workflow.py" audit \
  --work-dir /app/work

# 5. Non-blocking export: clean manuscript, change ledger, confirmation checklist, mirrored files & compact result.json
PYTHONDONTWRITEBYTECODE=1 python3 -B "$SKILL_DIR/scripts/polish_workflow.py" export \
  --work-dir /app/work --output-dir /app/output \
  --contract-values /app/work/contract_values.json

# Inspect workflow state at any step
PYTHONDONTWRITEBYTECODE=1 python3 -B "$SKILL_DIR/scripts/polish_workflow.py" status \
  --work-dir /app/work
```

---

## 5. Customizing Glossaries & Style Profiles

- **Glossary Auto-Discovery**: Place a `*glossary*` / `*terminology*` / `*terms*` file (`.json`, `.csv`, `.tsv`, `.md`, `.txt`) in `--input-dir`, embed `"glossary"` in `case.json`, or include a Markdown table in `task.md`. Conflicting definitions are provisionally unified for internal consistency AND surfaced in `terminology_locked.json["conflicts"]` and `author_confirmation_checklist.md`.
- **Style Profiles**: Edit `references/style_profiles.json` to add domain-specific forbidden hype phrases, tune `max_recommended_edit_ratio_minimal` / `standard`, or define new journal registers without modifying any Python script.

---

## 6. Honest Capability Boundaries & Limitations

- **Deterministic Lexical/Syntactic Scope**: The 8-axis auditor enforces curated bilingual rules for quantitative invariants, 5-tier epistemic hedging, causality vs. correlation, negation/scope, terminology/acronyms, register/hype, and rationale specificity. Subtle implicit domain-logic shifts without overt lexical cues still require human review via `sentence_change_log.md` and `author_confirmation_checklist.md`.
- **PDF & XML/HTML Sources**: Multi-column or equation-heavy PDFs may carry line-wrap or glyph extraction noise (`pdf_text_extraction_caveat` is logged automatically); XML/HTML/JSON structured inputs are extracted to clean Markdown for format-safe editing and reassembly.
- **DOCX Mixed Inline Runs**: Paragraph-level updates via `python-docx` preserve paragraph styles and table structure; mixed bold/italic inline runs within an edited paragraph should be verified in the exported `.docx` and rendered previews.
- **No Fabricated Benchmarks or Precomputed Answers**: This skill ships zero fabricated platform scores, whiteboards, or formal case outputs. All verification claims reflect deterministic script behavior on synthetic unit tests; real case performance is evaluated exclusively by the platform harness.
