# Academic Language Polishing (`academic-language-polishing`)

A deterministic, audit-gated Harbor Skill for scholarly manuscript polishing across **journal articles, graduate theses, grant proposals, peer-review rebuttals, English abstracts, and Chinese academic manuscripts**.

Built around the four core requirements of trustworthy scientific editing:
- **改得对 (True Correction)**: Sentence-aligned fixes for grammar, syntax, collocations, punctuation, and Chinglish without burying errors under loose rewrites.
- **说得像 (Register & Full-Manuscript Consistency)**: Genre-aware tone profiles (`style_profiles.json`), locked terminology/spelling rules, and full-document `Full Term (ACR)` lifecycle verification.
- **没改坏 (Zero Semantic Drift & 100% Invariant Protection)**: Deterministic Python verification of 5-tier epistemic hedging strength, causality vs. correlation, negation/null-significance/scope conditions, and every numeric metric, unit, p-value, citation, cross-reference, and math expression.
- **讲得清 (Auditable Dual Output)**: Delivers both a clean, ready-to-use polished manuscript in the original format (`.md` / `.tex` / `.txt` / `.docx`) and a sentence-by-sentence change ledger with word diffs, edit tags, concrete rationales, and an author confirmation checklist.

---

## Directory Structure

```text
.
├── SKILL.md                          # Agent playbook & Harbor runtime contract
├── README.md                         # Usage, schema & customization guide
├── scripts/
│   ├── common.py                     # Sentence splitter, invariant/epistemic/causality/scope analyzers, atomic I/O
│   ├── case_bootstrap.py             # Input discovery, genre/mode/spelling/encoding detection, early partial checkpoint
│   ├── segment_manuscript.py         # Format-preserving block/sentence segmentation & cross-section drift diagnostics
│   ├── lock_terminology.py           # Glossary parser, conflict detector & canonical term/acronym registry
│   ├── audit_polishing.py            # 8-axis deterministic polishing auditor (--strict gate)
│   ├── export_polished.py            # Format-preserving manuscript reassembly, DOCX preview render, ledger & result.json
│   └── polish_workflow.py            # Unified CLI (prepare | lock-terms | audit | export | status)
├── references/
│   ├── style_profiles.json           # Genre register rules, forbidden hype lists, Chinglish cues
│   ├── hedging_and_causality_rules.md# 5-tier epistemic scale & correlation/causation/scope conservation rules
│   ├── edit_taxonomy.md              # 18 controlled edit_types labels & rationale quality rubric
│   ├── edge_cases.md                 # LaTeX, CJK-EN-JA, conflicts, ambiguous genre, mojibake, PDF/DOCX playbook
│   └── methodology.md                # Dual-channel architecture & capability boundaries
├── schemas/
│   ├── manuscript_units.schema.json
│   ├── polished_batch.schema.json
│   ├── audit_report.schema.json
│   └── result_contract.schema.json
└── examples/                         # Illustrative interface walkthrough (NOT a formal test output)
```

---

## Dependencies & Runtime Compatibility

- **Required**: Python 3.9+ standard library only (`PYTHONDONTWRITEBYTECODE=1 python3 -B ...`). Cross-platform (Linux & Windows).
- **Optional (auto-probed gracefully)**:
  - `python-docx`: required only when reading or exporting editable `.docx` files.
  - `fitz` (PyMuPDF) or `pypdf`: required only for PDF-only source manuscripts or PDF-to-PNG preview rendering.
  - LibreOffice (`soffice` / `libreoffice`) + `pdftoppm`: used when available to render real PDF/PNG visual previews of exported `.docx` artifacts. When unavailable, the exporter logs unavailability honestly in `result.json["uncertainty"]` without fabricating previews.

---

## Quickstart CLI Usage

Assuming `SKILL_DIR` points to the installed skill directory (e.g., `/skills/weekly-skill`):

```bash
# 1. Prepare: discover inputs, segment sentences, extract baseline invariants, scaffold batches, lock terms
PYTHONDONTWRITEBYTECODE=1 python3 -B "$SKILL_DIR/scripts/polish_workflow.py" prepare \
  --input-dir /input --work-dir /app/work --output-dir /app/output

# 2. Optional: apply extra domain glossary overrides
PYTHONDONTWRITEBYTECODE=1 python3 -B "$SKILL_DIR/scripts/polish_workflow.py" lock-terms \
  --work-dir /app/work --overrides /app/work/terminology_overrides.json

# 3. Polish each /app/work/batches/batch_XX_scaffold.json -> batch_XX_polished.json

# 4. Run 8-axis deterministic audit gate (exits 1 on any CRITICAL/ERROR defect)
PYTHONDONTWRITEBYTECODE=1 python3 -B "$SKILL_DIR/scripts/polish_workflow.py" audit \
  --work-dir /app/work --strict

# 5. Export clean polished manuscript, change ledger, confirmation checklist & Harbor result.json
PYTHONDONTWRITEBYTECODE=1 python3 -B "$SKILL_DIR/scripts/polish_workflow.py" export \
  --work-dir /app/work --output-dir /app/output

# Check workflow progress at any point
PYTHONDONTWRITEBYTECODE=1 python3 -B "$SKILL_DIR/scripts/polish_workflow.py" status \
  --work-dir /app/work
```

---

## Customizing Glossaries & Style Profiles

### Glossary Formats Supported Automatically
Place a glossary file (`*glossary*`, `*terminology*`, `*terms*`) in `--input-dir`, embed `"glossary"` in `case.json`, or include a Markdown table in `task.md`:
- **JSON list**: `[{"concept": "金属有机框架", "preferred_form": "metal-organic framework", "acronym": "MOF", "forbidden_variants": ["metal organic framework", "MOFs framework"]}]`
- **CSV / TSV**: columns `concept,preferred_form,acronym,forbidden_variants,note`
- **Markdown table**: `| Source / Concept | Preferred Form | Acronym | Forbidden Variants | Note |`

If conflicting mappings appear for the same concept or acronym, `lock_terminology.py` flags them explicitly in `terminology_locked.json["conflicts"]` and surfaces them in `author_confirmation_checklist.md`.

### Reusing Style Profiles Across Disciplines
Edit `references/style_profiles.json` to add journal-specific forbidden phrases, adjust `max_recommended_edit_ratio_minimal` / `standard`, or define custom genre profiles without modifying any Python script.

---

## Known Limitations & Boundaries

- **Deterministic Semantic Auditing Scope**: The 8-axis auditor uses curated bilingual lexical/syntactic rules for hedging, causality, negation, scope, and quantitative invariants. Subtle implicit domain-logic shifts without overt lexical markers still benefit from author inspection via `sentence_change_log.md` and `author_confirmation_checklist.md`.
- **PDF Inputs**: Text extracted from multi-column or formula-heavy PDFs may contain line-wrap or glyph artifacts; editable source formats (`.tex`, `.md`, `.docx`, `.txt`) yield higher structural fidelity.
- **DOCX Complex Runs**: Replacing paragraph text via `python-docx` preserves paragraph-level styles and table geometry; fine-grained mixed run formatting (e.g., bold/italic mid-sentence spans) should be verified in the exported `.docx` and rendered previews.
- **No Fabricated Evaluation Scores**: This package contains no hardcoded benchmark claims or precomputed formal test answers; actual quality gains are verified by running the workflow on target manuscripts.
