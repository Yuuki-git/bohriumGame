# Edge Cases & Defensive Operating Playbook

This guide specifies exact handling procedures for difficult real-world academic polishing inputs so the skill degrades gracefully without corrupting manuscripts or fabricating facts.

---

## 1. Trigger vs. Non-Trigger Discipline
- **TRIGGER** when the user/case asks to polish, proofread, copyedit, refine academic tone/register, fix Chinglish/literal translation, unify terminology/acronyms, improve grammar/syntax, or generate a polished manuscript + change log.
- **DO NOT TRIGGER / DO NOT REWRITE** when the user only asks a pure factual question about a manuscript (e.g., *"What sample size did Table 2 use?"*, *"Summarize Section 3"*, *"Does the paper mention catalyst stability?"*). Answer the question directly without rewriting the source text.

---

## 2. LaTeX Manuscripts (`.tex`) with Math, Macros, Citations & Comments
- **Never touch** preamble declarations (`\documentclass`, `\usepackage`, `\newcommand`), `\begin{...}` / `\end{...}` tags, citation keys (`\cite{...}`, `\citep{...}`, `\citet{...}`), labels (`\label{...}`), cross-refs (`\ref{...}`, `\eqref{...}`, `\cref{...}`), inline/display math (`$...$`, `\(...\)`, `\[...\]`, `equation`, `align`), or code environments (`verbatim`, `lstlisting`, `minted`).
- **Brace balance**: `audit_polishing.py` verifies exact `{` / `}` balance before and after editing every LaTeX sentence.
- **Comments**: Line comments (`% ...`) are preserved verbatim during segmentation and reassembly.
- **Section titles & captions**: Text inside `\section{...}`, `\subsection{...}`, and `\caption{...}` is extracted as editable units with wrapper preservation so `export_polished.py` reconstructs valid compilable LaTeX.

---

## 3. Mixed CJK-EN-JA Text & Bilingual Manuscripts
- Mixed Chinese, English, and Japanese tokens (e.g., Chinese academic prose citing English acronyms, chemical names, or Japanese reference titles) are segmented with a language-aware sentence splitter that respects both full-width (`。！？`) and ASCII (`.!?`) sentence boundaries while protecting abbreviations (`Fig.`, `et al.`, `i.e.`) and decimals.
- Do not translate quoted non-target-language reference titles, proper nouns, or deliberate bilingual parentheticals (`金属有机框架（metal-organic framework, MOF）`) unless explicitly instructed.
- Preserve consistent spacing between CJK and Latin/numeric tokens without corrupting math or inline code.

---

## 4. Glossary Internal Conflicts
- If the case input or user instructions supply a glossary containing conflicting entries (e.g., `金属有机框架` mapped to both `metal-organic framework` and `metal organic frameworks`, or `MOF` mapped to two different expansions):
  1. `lock_terminology.py` automatically flags every conflict in `terminology_locked.json["conflicts"]`.
  2. Do **NOT** silently erase the conflict. Select a provisional deterministic choice (first-listed or majority-used in manuscript), apply it consistently across the draft, mark every affected sentence `needs_author_confirmation: true`, and surface the conflict prominently in `author_confirmation_checklist.md` and `result.json["uncertainty"]`.

---

## 5. Ambiguous Target Genre / Register
- When `case.json` and `task.md` do not specify whether the draft is a `journal_paper`, `thesis`, `grant_proposal`, `rebuttal_letter`, `english_abstract`, or `chinese_academic`:
  1. `case_bootstrap.py` inspects structural cues (e.g., `"Dear Reviewer"` -> `rebuttal_letter`; `"Abstract"` only -> `english_abstract`; `"本项目 / 拟开展"` -> `grant_proposal`; CJK majority -> `chinese_academic`).
  2. If cues remain genuinely ambiguous, it selects `unspecified_default_academic` (conservative minimal-edit mode), logs `genre_ambiguity` in `uncertainty`, and adds an author confirmation item.

---

## 6. Garbled Encodings / Mojibake
- `common.py` attempts strict `utf-8` first, then `utf-8-sig`, `gb18030`, `gbk`, `big5`, and `latin-1` as fallback.
- If a non-UTF-8 encoding or replacement character (`\ufffd`) is detected, the bootstrapper logs an explicit `encoding_anomaly` warning in `manifest.json` and `result.json["uncertainty"]`.
- Never guess corrupted numeric values or mangled proper nouns; keep suspicious mojibake tokens flagged for author confirmation rather than fabricating replacements.

---

## 7. Ultra-Long Manuscripts & DeepSeek Harness Budget Discipline (64 reqs / 900s / 16384 tok)
- `segment_manuscript.py` automatically chunks editable sentences into bounded batches (`~25–35` sentences per batch, capped by character budget) so every LLM turn stays comfortably inside the 16,384-token response ceiling.
- **Early Checkpointing**: `prepare` writes an immediate honest `status: "partial"` `/app/output/result.json`. After completing subsets of batches, write batch JSON files incrementally to `/app/work/batches/batch_XX_polished.json` and re-export if approaching time (>650s) or request (>50) limits so partial progress is always preserved cleanly with explicit `completed_batches` / `remaining_batches` metadata.

---

## 8. DOCX Inputs/Outputs & Visual Preview Rendering
- When input is `.docx` (or the task requests `.docx` output):
  1. `segment_manuscript.py` extracts paragraphs and table cells with exact structural coordinates.
  2. `export_polished.py` writes an editable `/app/output/polished_manuscript.docx` preserving original styles and structure, PLUS a readable `/app/output/polished_manuscript.md`.
  3. Immediately attempts real PDF + PNG preview rendering via `soffice --headless --convert-to pdf` + PyMuPDF (`fitz`) / `pdftoppm`.
  4. If LibreOffice (`soffice`) is unavailable in the container, NEVER fabricate preview files; record exact missing dependency in `result.json["uncertainty"]` and `preview_artifacts: []`.

---

## 9. PDF-Only Source Manuscripts
- When the only source artifact is a `.pdf`, extract actual text directly with `fitz` (PyMuPDF) or `pypdf` without assuming content from labels.
- Flag PDF-specific artifacts (broken line-wrap hyphens, two-column reading order risks, formula glyph extraction loss) explicitly in `uncertainty` and `author_confirmation_checklist.md`.
