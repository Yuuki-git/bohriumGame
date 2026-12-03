---
name: literature-structured-notes
description: >-
  Section-aligned, condition-preserving, anchor-verified scientific literature
  summarization and structured note-taking skill (文献总结与结构化笔记). Natively
  ingests PDFs, JATS XML (.xml/.nxml), material.json, corpus-manifest.json,
  DOCX, Markdown, HTML, LaTeX, TXT, and inline case text with zero fake page
  fabrication (page=null on non-PDF sources). Produces Native Section-Aligned
  Digest (对得上), Comparable Paper Card + Validity Condition Ledger (留得住),
  deterministically quote-snapped provenance anchors (找得回), and deduplicated
  searchable knowledge items (用得上) with incremental patching and compact
  zero-placeholder-leak Harbor result.json.
---

# Literature Summarization & Structured Note-Taking (`literature-structured-notes`)

Runtime root: `/skills/weekly-skill` | Input: `/input/case.json`, `/input/task.md`, source files | Work: `/app/work` | Output: `/app/output`

## 1. Turn-1 Priority (Task-First & Grounding Discipline)

1. **Read `/input/task.md` and `/input/case.json` FIRST** before writing notes. Identify:
   - Every explicit reading question, target output language, custom Paper Card field, and deliverable filename.
   - Every top-level field in `output_contract` (flat dict, `required_fields`, or JSON Schema `properties`).
2. **Follow the 4 Domain Pillars strictly**:
   - **对得上**: Keep the paper's OWN native section hierarchy, titles, and logical order — never force an IMRaD template onto non-IMRaD papers.
   - **留得住**: Pair every major finding with its enabling premises & failure regimes (`condition_boundaries`). Mark absent/blocked items explicitly as `not_reported` or `cannot_determine` with searched scope — never guess.
   - **找得回**: Copy `paragraph_id`, `section_id`, `page`, and verbatim `evidence_quote` directly from `/app/work/sections_text/{section_id}.txt`.
     - **Zero Fake Page Rule**: PDFs carry integer `page`; non-PDF sources (JATS XML, `material.json`, `.md`, `.html`, `.docx`, inline text) MUST keep `page: null` with their honest `location_type` — **never invent `p.1`**.
   - **用得上**: Merge acronyms and full expansions into ONE canonical knowledge item (`aliases: [...]`). Tag every item `machine_checkable` vs `human_review_required`.
3. **Never fabricate missing data or benchmark scores**; keep `/app/output/result.json` compact (`< 60 KB`) with zero leaked placeholder strings (`"string"`, `"array"`, `"论文卡片"`).

## 2. Lean 3-Command Workflow (Budget: 64 Reqs / 900s / 16k Tokens)

### Step 1 — Prepare (Turn 1: Bootstrap + Index + Scaffold)

```bash
python3 -B /skills/weekly-skill/scripts/notes_workflow.py prepare \
  --input-dir /input \
  --work-dir /app/work \
  --output-dir /app/output
```

Produces `/app/work/reading_outline.md`, `/app/work/sections_text/{section_id}.txt` (with `[pid | p.X]` or `[pid | location_type | page=null]` tags), `/app/work/notes_draft.json`, and an early partial checkpoint at `/app/output/result.json`.

### Step 2 — Read & Incrementally Patch `notes_draft.json` (Turns 2–6)

1. Read `/app/work/reading_outline.md` and check `Diagnostics & Edge-Case Alerts` (`scanned_pages`, `encrypted_docs`, `garbled_pages`, `needs_batched_reading`, `canonical_term_hints`).
2. Read `/app/work/sections_text/*.txt` (follow `Suggested Batched Reading Plan` on long papers `> 25k chars` to stay well inside 16,384 tokens).
3. **Avoid 16k-token truncation**: Write small focused JSON patch files (e.g., `paper_card` subset, 2–4 `section_summaries`, or `condition_boundaries` + `knowledge_items`) and merge incrementally via `patch` instead of rewriting the entire `notes_draft.json` in one turn:

```bash
python3 -B /skills/weekly-skill/scripts/notes_workflow.py patch \
  --notes /app/work/notes_draft.json \
  --patch-file /app/work/patch_part1.json
```

### Step 3 — Snap-Quotes, Audit & Non-Blocking Export (Turns 7–8)

Run `verify --snap-quotes` to deterministically align anchor metadata and snap minor whitespace/dash diffs (`>= 0.92` normalized overlap + exact numbers) directly to verbatim source substrings, then inspect `/app/work/verification_report.md`:

```bash
python3 -B /skills/weekly-skill/scripts/notes_workflow.py verify \
  --index /app/work/paper_index.json \
  --notes /app/work/notes_draft.json \
  --report-json /app/work/verification_report.json \
  --report-md /app/work/verification_report.md \
  --snap-quotes
```

If any `ERROR` remains (fabricated ID, ungrounded number, missing section, duplicate acronym split), apply one targeted `patch` and re-run `verify --snap-quotes`, then run **non-blocking `export`**:

```bash
python3 -B /skills/weekly-skill/scripts/notes_workflow.py export \
  --notes /app/work/notes_draft.json \
  --index /app/work/paper_index.json \
  --verification /app/work/verification_report.json \
  --manifest /app/work/bootstrap_manifest.json \
  --output-dir /app/output
```

- Pass `--contract-values /app/work/contract_overrides.json` on `export` if `/input/case.json` requires bespoke top-level `output_contract` fields beyond semantic auto-mapping.
- `export` ALWAYS writes valid `/app/output/result.json` (`< 60 KB`), `structured_notes.md`, `structured_notes.json`, `knowledge_items.jsonl`, `paper_card_row.csv`, `audit_report.md`, and auto-mirrors any extra filenames requested in `task.md`/`case.json`.

## 3. Exception Handling Quick Matrix

| Edge Case | Signal in `reading_outline.md` | Required Action |
| --- | --- | --- |
| Scanned / image-only PDF | `scanned_pages` non-empty | OCR fallback runs automatically; tag OCR-derived items `human_review_required`; if unreadable mark `cannot_determine`. |
| Encrypted / locked PDF | `encrypted_docs` non-empty | Do NOT bypass; keep `extraction_limit` uncertainty and export honest `failed`/`partial` status. |
| JATS XML / `material.json` / MD | `page=null` in `sections_text/` | Use native `paragraph_id` + `page: null`; never invent `p.1`. |
| Missing figure/table values | `missing_visual_refs` / `garbled_pages` | Never guess plot values; mark `cannot_determine` / `human_review_required` + log in `uncertainty_and_conflicts`. |
| Ultra-long paper (`> 25k` chars) | `needs_batched_reading == true` | Read 1 batch/turn, merge via `patch`, and export early if approaching budget limits. |
| Source conflicts | Contradictory numbers/claims | Report both values with both anchors and log `source_conflict` in `uncertainty_and_conflicts`. |

## 4. Reference Docs

- `references/field_dictionary.md`, `references/anchor_conventions.md`, `references/edge_cases.md`, `references/methodology.md`, `schemas/*.schema.json`, `examples/*` (illustrative only).
