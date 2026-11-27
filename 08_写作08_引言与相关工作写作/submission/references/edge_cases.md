# Edge Cases & Degraded-Material Protocols

This skill handles six common real-world failure scenarios deterministically without fabricating facts, references, or experimental data.

## 1. Empty Bibliography (`literature_catalog.total_works == 0`)
- **Rule**: NEVER invent external papers, DOIs, author names, or years from model pretraining memory!
- **Action**:
  1. Insert explicit `[CITATION_NEEDED: <specific method route or benchmark claim>]` placeholders in prose wherever external references are required.
  2. Set all `research_gaps[*].derivation_type = "author_judgment"`.
  3. Add an `epistemic_disclosures` record (`status: "author_judgment"`) and qualify gap statements in prose (*"In our engineering assessment..."* / *"基于本文问题分析判断..."*).
  4. `export_manuscript.py` automatically marks `result.json` as `status: "partial"` with actionable instructions in `author_confirmation_checklist.md`.

## 2. Metadata-Only References (`evidence_level == "metadata_only"`)
- **Scenario**: `.bib` or formatted reference list supplies only `author`, `title`, `venue`, and `year` without abstracts or full-text PDFs.
- **Rule**: Do NOT invent specific internal equations, ablation numbers, or hidden failure modes for metadata-only papers.
- **Action**: Scope each paper's `problem_setting` and `method_route` strictly from what its title and venue establish, note `[METADATA_ONLY]` in `evidence_source`, and avoid attributing unverified quantitative numbers to that paper.

## 3. Missing Experimental Results in Own Materials (`no_verified_experimental_metrics`)
- **Scenario**: Author provides only an abstract/method outline before experiments finish.
- **Rule**: NEVER fabricate accuracy percentages, speedups, or fake table IDs.
- **Action**: Anchor methodological contributions to `MC1`/`SEC_01` and write empirical validation placeholders using `[AUTHOR_CONFIRM: insert verified metric on <dataset> once Table 1 is finalized]`, adding a `missing_own_evidence` entry in `epistemic_disclosures`.

## 4. Unspecified Target Venue / Citation Style (`citation_style_explicit == false`)
- **Action**: `case_bootstrap.py` selects a clean language-appropriate default (`ieee` for English `.md`/`.docx`, `gbt7714_numeric` for Chinese, `latex_cite` for `.tex`), sets `citation_style_explicit: false`, and logs a `style_assumption` note in `epistemic_disclosures` and `result.json` `uncertainty`.

## 5. Language & Task-Mode Switching (`zh` / `en` / `bilingual` / `related_work_only` / `intro_only` / `revise_and_verify`)
- **`related_work_only`**: Skips `introduction_paragraphs` and `contributions`; focuses on multi-route comparison, gap derivation, and closing synthesis positioning our study.
- **`intro_only` / `integrated_intro`**: Embeds concise route tension directly inside the Introduction (Nature/Science/biomedical style) without a separate `2. Related Work` section.
- **`revise_and_verify`**: Preserves verified facts from the author's existing draft while eliminating cliché openers, restructuring single-paper laundry lists into comparative routes, fixing misattributed citations, and logging every change in `change_log`.
- **`bilingual`**: Produces primary manuscript prose plus complete counterpart prose in `section_prose.bilingual_secondary_markdown` compiled against the shared bibliography.

## 6. Editable Office / LaTeX Preview Requirement
- Whenever `.docx` or `.tex` output is requested, `export_manuscript.py` renders real visual inspection files (`introduction_and_related_work_preview.pdf` and `preview_page_1.png`) via multi-tier `soffice` -> `xelatex`/`pdflatex` -> `PyMuPDF` rendering.
