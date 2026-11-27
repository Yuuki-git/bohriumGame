---
name: literature-structured-notes
description: >-
  Section-aligned, condition-preserving, anchor-verified scientific literature summarization
  and structured note-taking skill (文献总结与结构化笔记). Transforms real research papers
  (PDF, Markdown, DOCX, HTML, LaTeX, TXT, JSON) into four linked, reusable outputs:
  (1) Native Section-Aligned Digest preserving the paper's own heading hierarchy and
  argumentative transitions (对得上), (2) Standardized Cross-Paper Comparable Paper Card
  explicitly marking reported vs not_reported vs cannot_determine (留得住),
  (3) Validity Conditions & Boundary Ledger capturing the exact premises that make each
  finding hold, and (4) Deduplicated Atomic Searchable Knowledge Items with acronym/synonym
  merging and fine-grained, programmatically verified provenance anchors
  [section_id | page | paragraph_id | verbatim quote] (找得回、用得上). Exports
  Obsidian/Logseq/Notion Markdown, JSON, JSONL, comparable CSV, and Harbor-compliant
  result.json. Use whenever reading, summarizing, extracting structured notes, building
  paper cards, extracting knowledge items, or answering grounded questions on scientific papers.
---

# Literature Summarization & Structured Note-Taking (`literature-structured-notes`)

Transform scientific papers into **structure-faithful, condition-aware, provenance-verified, and directly reusable** structured research notes — never a flattened generic summary.

Runtime install root: `/skills/weekly-skill` (scripts dynamically resolve their own directory via `Path(__file__).resolve().parent.parent`).

---

## Core Design Principles (The 4 Pillars)

1. **对得上 (Native Section & Argument Alignment)**: Follow the paper's OWN native section hierarchy, numbering, titles, and logical transitions (`motivation -> problem -> method/assumptions -> evidence -> conclusions -> limits`). NEVER force an IMRaD template onto non-IMRaD papers.
2. **留得住 (Findings + Validity Conditions + Honest Reporting Status)**: Record comparable Paper Card fields and pair every major finding with its **enabling premises and validity boundaries** (temperature, atmosphere, sample criteria, stack pressure, dataset splits, statistical assumptions, failure regimes). Explicitly distinguish `reported` vs `not_reported` vs `cannot_determine` — NEVER extrapolate omitted facts.
3. **找得回 (Machine-Verifiable Provenance Anchors)**: Every Paper Card field, section digest, condition boundary, knowledge item, and task answer carries exact `{doc_id, section_id, page, paragraph_id, [figure_id/table_id/equation_id], evidence_quote}` verified programmatically against `paper_index.json`.
4. **用得上 (Multi-Format Reusable & Auditable Outputs)**: Export human/PKM-ready `structured_notes.md` (with YAML frontmatter and Machine-vs-Human review checklist), `structured_notes.json`, `knowledge_items.jsonl` (search/RAG-ready), `paper_card_row.csv` (cross-paper spreadsheet row), and contract-compliant `/app/output/result.json`.

---

## Operational 5-Stage Workflow (Budget: 64 Requests / 900s / 16,384 Tokens)

Use the unified CLI `/skills/weekly-skill/scripts/notes_workflow.py` (each stage script also runs standalone).

### Stage 1–3 (Turn 1): Prepare — Bootstrap, Index & Scaffold in One Command

Run this FIRST on every case:

```bash
python3 /skills/weekly-skill/scripts/notes_workflow.py prepare \
  --input-dir /input \
  --work-dir /app/work \
  --output-dir /app/output
```

What this automatically completes in one step:
- **Stage 1 (`case_bootstrap.py`)**: Reads `/input/case.json` and `/input/task.md`, discovers all actual source documents, detects requested language & custom questions/fields, writes `/app/work/bootstrap_manifest.json`, and saves an **early honest partial checkpoint** to `/app/output/result.json` preserving ALL original `output_contract` fields + `case_id`.
- **Stage 2 (`index_paper.py`)**: Runs layout-aware extraction (`pymupdf -> pdfplumber -> pdftotext -> pypdf` + OCR fallback on scanned pages; plus `.md/.txt/.html/.docx/.tex/.json`), strips repeating running headers/footers, reconstructs 2-column reading order, repairs cross-line hyphenation, detects native sections, captions, numbers, visual gaps, and acronyms, and generates:
  - `/app/work/paper_index.json` (machine ground truth — do NOT dump whole file into context!)
  - `/app/work/reading_outline.md` (compact navigation map + token-budgeted reading batches)
  - `/app/work/sections_text/{section_id}.txt` (per-section text with exact `[pX_bYYY | p.X]` prefix on EVERY paragraph!)
- **Stage 3 (`init_notes_scaffold.py`)**: Generates `/app/work/notes_draft.json` pre-seeded with the exact native section list in order, standardized Paper Card fields (+ custom case fields), acronym canonicalization hints, task questions, and auto-populated extraction-limit uncertainties.

### Stage 4 (Turns 2–N): Grounded Section-by-Section Authoring

1. **Read orientation files first**:
   - Read `/input/task.md`, `/input/case.json` (check `output_contract` and custom requirements), and `/app/work/reading_outline.md`.
   - Check `Diagnostics & Edge-Case Alerts` in `reading_outline.md` immediately (encrypted, scanned, garbled, missing visual refs, `needs_batched_reading`).
2. **Read source text cleanly via `sections_text/{section_id}.txt`**:
   - Short/medium papers (`needs_batched_reading = false`): read all non-reference `sections_text/*.txt` files.
   - Ultra-long papers (`needs_batched_reading = true`): follow `Suggested Batched Reading Plan` in `reading_outline.md` (1 batch of ~8–10k chars per turn) and update `/app/work/notes_draft.json` incrementally after each batch so context never exceeds 16,384 tokens!
3. **Populate `/app/work/notes_draft.json`** (consult `references/field_dictionary.md` and `references/anchor_conventions.md` if needed):
   - **`paper_card`**: Fill every field strictly from source text.
     - If present: `reporting_status: "reported"`, concise grounded `value`, `>= 1` anchor with verbatim `evidence_quote`.
     - If absent after checking relevant sections: `reporting_status: "not_reported"`, clear `reason_if_unreported` naming the searched sections/pages (leave `value` empty or `"not_reported"`).
     - If blocked by scanned/encrypted/garbled/visual-only gap or source conflict: `reporting_status: "cannot_determine"`, clear `reason_if_unreported`, plus entry in `uncertainty_and_conflicts`.
     - Set `verification_mode`: `"machine_checkable"` for directly text-verifiable facts/numbers, `"human_review_required"` for domain synthesis, implicit limitations, visual-only interpretation, or OCR-derived text.
   - **`section_summaries`**: Keep EVERY pre-seeded native section in its EXACT native order and keep `section_id`/`native_title` unchanged. Fill `purpose`, `core_argument_and_methods`, `key_evidence_and_results`, `transition_from_previous`, `transition_to_next`, `conditions_and_caveats`, `verification_mode`, and `anchors`.
   - **`condition_boundaries`**: For EVERY major quantitative finding or conclusion, add an entry capturing `finding_statement`, `condition_type`, `enabling_conditions`, `failure_or_exclusion_regime`, `reporting_status`, `verification_mode`, and `anchors` (or explicitly mark `condition_type: "not_specified"` + `reporting_status: "not_reported"` if the paper omitted premises).
   - **`knowledge_items`**: Extract atomic, reusable concepts, variables, methods, materials, datasets, metrics, findings, and limitations.
     - **Acronym/Synonym Rule**: Check `canonical_term_hints`! NEVER create separate items for an acronym and its full expansion (e.g., merge `SSE` and `Solid-State Electrolyte` into ONE item with `canonical_term: "Solid-State Electrolyte"` and `aliases: ["SSE", "固态电解质"]`).
     - Record `conditions_of_validity` on every item so regime-dependent results do not look contradictory.
   - **`task_specific_answers`**: Directly answer EVERY question/requirement from `/input/task.md` and `/input/case.json` with exact anchors.
   - **`uncertainty_and_conflicts`**: Keep all auto-populated extraction limits and add any source contradictions, missing controls, or visual-only gaps.
4. **Anchor & Quote Rules (CRITICAL)**:
   - Copy `paragraph_id`, `page`, and `section_id` directly from the `[pX_bYYY | p.X]` tags in `sections_text/{section_id}.txt`.
   - Copy `evidence_quote` **verbatim in the source paper's original language** (8–35 words, or 15–80 Chinese chars). Use `...` only to bridge omitted middle text within the same paragraph.
   - If a finding combines numbers from multiple paragraphs, attach **all relevant paragraphs** in `anchors` so numeric grounding passes 100%!
   - Write your prose summaries in the requested output language (`output_language` from `bootstrap_manifest.json`), keeping bilingual technical terms paired on first mention when translating.

### Stage 5A: Deterministic 5-Axis Audit & Surgical Repair

Run the deterministic auditor BEFORE final export:

```bash
python3 /skills/weekly-skill/scripts/notes_workflow.py verify \
  --index /app/work/paper_index.json \
  --notes /app/work/notes_draft.json \
  --report-json /app/work/verification_report.json \
  --report-md /app/work/verification_report.md
```

What `verify_notes.py` deterministically audits:
1. **Native Section Alignment**: Missing sections, fabricated section IDs, out-of-order sections, title drift, TODO placeholders.
2. **Anchor & Verbatim Quote Grounding**: `paragraph_id` existence, `page` and `section_id` exactness, verbatim quote verification (with automatic search hints if the quote belongs to a different paragraph!).
3. **Numeric Grounding**: Verifies quantitative numbers/percentages/units in claims actually exist in the cited anchor paragraphs.
4. **Knowledge Deduplication & Contradictions**: Catches duplicate IDs, duplicate canonical terms, split acronym/expansion pairs, and opposite-polarity items without distinct validity conditions.
5. **Discipline & Transparency**: Enforces `reported|not_reported|cannot_determine` with searched scope, `condition_boundaries` coverage, `verification_mode` tags, and disclosure of scanned/encrypted/garbled diagnostics.

**Repair Loop**:
- Read `/app/work/verification_report.md`.
- If `errors_count > 0`, fix EVERY listed `ERROR` at its exact `json_path` in `/app/work/notes_draft.json`, then re-run `verify --strict`.
- Repeat up to 3 iterations until `errors_count == 0` (or if an error is genuinely blocked by an unreadable document, document it honestly in `uncertainty_and_conflicts`).

### Stage 5B: Multi-Format Export & Harbor Contract Packing

```bash
python3 /skills/weekly-skill/scripts/notes_workflow.py export \
  --notes /app/work/notes_draft.json \
  --index /app/work/paper_index.json \
  --verification /app/work/verification_report.json \
  --manifest /app/work/bootstrap_manifest.json \
  --output-dir /app/output
```

Verify all deliverables exist under `/app/output/`:
- `/app/output/structured_notes.md` (Obsidian/Logseq/Notion Markdown + YAML frontmatter + 6 structured sections)
- `/app/output/structured_notes.json` (clean structured JSON + `verification_summary`)
- `/app/output/knowledge_items.jsonl` (atomic searchable JSONL records)
- `/app/output/paper_card_row.csv` (cross-paper comparable CSV row)
- `/app/output/result.json` (ALL original `output_contract` fields + `case_id`, honest `status`, `sources`, `uncertainty`, `verification_summary`, `change_records`)

If `/input/case.json` defines custom top-level fields in `output_contract` that need tailored prose/JSON values beyond auto-mapping, update those fields cleanly inside `/app/output/result.json` (preserving every existing key and appending a `change_records` entry) without dropping any contract field.

---

## Exception Handling Quick Matrix

See `references/edge_cases.md` for full playbooks:

| Condition | Automated Detection | Required Action |
| --- | --- | --- |
| **Scanned / image-only PDF** | `quality == "scanned_or_image_only"` | OCR fallback runs automatically if `tesseract` exists (tag dependent items `human_review_required`); otherwise set unreadable fields to `cannot_determine` and keep honest `partial`/`cannot_determine` status. |
| **Encrypted / locked PDF** | `extraction_status == "encrypted_locked"` | Do NOT bypass. Record `extraction_limit`, mark unreadable fields `cannot_determine`, export honest `failed`/`partial` status with human-takeover instructions. |
| **2-column / header-footer noise** | `two_column_pages_count > 0`, `stripped_headers_footers` | Handled automatically by `index_paper.py`; cite exact `[pX_bYYY]` from `sections_text/`. |
| **Missing figures/tables/formulas** | `missing_visual_refs` or `garbled_pages` | Never guess plot values or garbled equations. Mark visual-only items `cannot_determine` or `human_review_required` and log in `uncertainty_and_conflicts`. |
| **Ultra-long paper (> 25k chars)** | `needs_batched_reading == true` | Read 1 batch per turn from `reading_outline.md`; update `notes_draft.json` incrementally; save an intermediate `export` if > 45 turns elapsed. |
| **Non-Chinese / mixed-language** | `output_language` in manifest | Write summaries in requested language; pair technical terms bilingually; ALWAYS keep `evidence_quote` verbatim in source language. |
| **Source conflict** | Contradictory values across sections/docs | Report BOTH values with both anchors, set `cannot_determine` if unresolved, and log `source_conflict` in `uncertainty_and_conflicts`. |

---

## Non-Negotiable Grounding & Contract Rules

1. **Read actual source files only**: NEVER fabricate content from filenames, topic labels, or prior parametric knowledge.
2. **Preserve ALL `output_contract` fields + `case_id`**: Never delete or rename any key from `/input/case.json`'s `output_contract` in `/app/output/result.json`.
3. **Never fabricate anchors, quotes, numbers, or benchmark scores**: Every `reported` claim must pass `verify_notes.py` against `paper_index.json`.
4. **Honest status & partial limits**: If extraction or verification is incomplete, report `status: "partial"` (or `"cannot_determine"` / `"failed"`) with explicit `partial_limits` and human-takeover points.
5. **Save early, improve incrementally**: Always run `prepare` in Turn 1 so an honest partial `/app/output/result.json` exists immediately, and run `export` once verified.

---

## Bundled References & Schemas

- `references/field_dictionary.md`: Complete field definitions, `reporting_status` rules, and `verification_mode` taxonomy.
- `references/anchor_conventions.md`: Exact anchor schema, inline syntax, and quote/numeric verification mechanics.
- `references/edge_cases.md`: Detailed exception-handling playbooks for messy PDFs, long papers, non-IMRaD structures, and multi-doc conflicts.
- `references/methodology.md`: Pipeline architecture, layout/heading/verification algorithms, and backend fallback chains.
- `schemas/*.schema.json`: Formal JSON Schemas for `paper_index.json`, `structured_notes.json`, `verification_report.json`, and `result.json`.
- `examples/*`: Illustrative end-to-end input/output examples (explicitly marked illustrative only).
