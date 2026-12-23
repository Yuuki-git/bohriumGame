---
name: research-materials-paper-writer
description: Use when an Agent must draft or revise an editable academic manuscript section or full paper from supplied research materials (Markdown, TXT, JSON, CSV/TSV, DOCX, XLSX, PDF, tables/figures, references) under explicit section/journal contracts while enforcing numerical/statistical fidelity, file:location anchors, citation alignment, completeness, and honest verification ledgers. Do NOT use to invent scientific findings without materials, write from a bare topic, claim unverified literature lookups, do standalone proofreading unrelated to source evidence, or claim unexecuted DOCX/PDF/visual QA.
---

# Research-Materials Paper Writer

Produce an author-editable academic manuscript—not an outline or writing advice—strictly bounded by files and sources actually inspected in this run. Filenames, labels, citation strings, and model memory are not evidence. Keep observed results, interpretations, author claims, and missing items distinct.

## Trigger Scope

- **Use when:** `/input` provides research materials (logs, tables, figures, drafts, bibliographies) plus `case.json` and `task.md` requesting an editable manuscript, revised section, or evidence/citation-aligned writing artifact.
- **Do NOT use when:** no research materials exist, fabrication of data/references is requested, full-text verification is claimed without reading sources, or visual layout QA is requested without an installed renderer.

## Harbor Runtime Contract

- Read `/input/case.json`, `/input/task.md`, all reachable regular files under `/input`, and `environment/resources.yaml` (resolving relative paths from its directory). Never execute/import `/input` files or follow symlinks.
- Installed scripts live under `/skills/weekly-skill/scripts/`. Always disable bytecode (`PYTHONDONTWRITEBYTECODE=1 python3 -B`).
- Put inventories, digests, and audit reports in `/app/work/`; put final manuscripts, optional rendered previews, and `/app/output/result.json` in `/app/output/`.
- Budget: 64 requests, 900s, 16,384 tokens/response. Emit an honest `partial` `result.json` in Step 1, then iterate.

## Workflow

### Step 1: Deterministic Intake & Material Extraction

Run `paper_case.py` first to hash inputs, parse `.md`/`.txt`/`.json`/`.csv`/`.tsv`/`.bib`/pure-stdlib `.docx`/`.xlsx` (and `.pdf` via installed `pymupdf`/`pypdf`/`pdftotext`), build the locked numerical & citation ledger, and write a provisional `partial` `/app/output/result.json`:

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/paper_case.py \
  --input-root /input --case /input/case.json --task /input/task.md \
  --work /app/work --output /app/output
```

Inspect `/app/work/materials_digest.json` immediately:
- Read `contract_summary` (`required_keys`, `declared_deliverables`, `template_descriptions`, `status_enum`) and `task_analysis` (`language_hint`, `requested_sections`, `length_constraints`, `citation_style_hints`).
- Exit 0 means intake succeeded, NOT completion. For any file in `summary.unparsed_paths` or `summary.error_paths` (raster figures, scanned PDFs, binaries), inspect `environment/resources.yaml` and run only installed container tools (`pdftotext`, `pdftoppm` + OCR, etc.); never guess from filenames.

### Step 2: Lock Contract, Evidence, Numbers, and Citations

1. Preserve exact `case_id` and complete `output_contract` verbatim (never reshape nested objects, enums, or literal tokens).
2. Read full raw files whenever `excerpt_truncated` is true; anchor every factual claim to `file:location` (`L#`, `rowN:col`, `tableT:rRcC`, `pN:L#`, or figure/panel).
3. Treat `locked_ledger.numbers_with_context` and `locked_ledger.citations_found` as ground truth. Preserve exact values, precision, signs, units, `n`, denominators, error bars, tests, exact `p`-values, CIs, and adjustments. Log any derived calculation in `evidence_map[].transformation`.
4. Keep conflicting source values side-by-side with both anchors and add a `human_confirmation_items` entry—never silently average or choose one.
5. In `reference_map`, track `metadata_status` (`source_reported` vs `externally_verified`), `support_status` (`supported`, `not_assessed`, `conflict`), and `accessed_in_run` (`true`/`false`) separately. Never complete missing DOIs/pages from memory.

### Step 3: Draft the Editable Manuscript

Write the contracted manuscript (e.g., `/app/output/draft.md`):
- Deliver complete, author-editable academic prose with requested section hierarchy, tables, captions, and cross-references—never outline-only bullets.
- Match `task.md` language, audience, genre, length, and citation style. Keep causal strength bounded to study design (do not turn correlation into causation or non-significance into equivalence).
- Mark genuinely missing facts, IDs, or unprovided declarations (ethics, funding, competing interests, data availability, author contributions) with explicit `[作者确认：原材料未提供伦理审批编号]` or `[Author confirmation: funding not provided]` and list them in `human_confirmation_items`. Never write unverified boilerplate (`"No competing interests"`, `"Not applicable"`, `"无利益冲突"`).

### Step 4: Assemble `result.json` & Optional Rendered Deliverables

Update `/app/output/result.json`:
- Keep `case_id` and `output_contract` untouched; answer every required contract key at its exact path/type (and compatible root mirrors, documented in `contract_answers`). Never leak `TBD`, `TODO`, `<...>`, standalone `...`, or `output_contract` template descriptions.
- Populate `deliverables`, `evidence_map`, `reference_map`, `change_log`, `human_confirmation_items`, `missing_information`, and `verification_ledger`.
- If DOCX/PDF/figure rendering or visual QA is required, run only installed declared tools (`libreoffice`/`soffice`, `xelatex`/`pdflatex`, `pdftoppm`), visually inspect the rendered output, and cite tool + artifact path in `verification_ledger`. Otherwise deliver permitted editable text, log `not_run`, and set `case_status` to `partial`/`blocked`.

### Step 5: Deterministic Audit & Fix Loop

Run `audit_manuscript.py --strict` against the digest, drafted manuscript, and `result.json`:

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_manuscript.py \
  --digest /app/work/materials_digest.json \
  --manuscript /app/output/draft.md \
  --result /app/output/result.json \
  --report /app/work/audit_report.json \
  --strict
```

(Substitute the actual manuscript path, or omit `--manuscript` only in a documented `blocked`/`failed` case with no draft.)
- Fix EVERY hard error (`placeholder_leak`, `missing_case_id`, `missing_contract_key`, `dangling_citation`, `empty_manuscript`, `dishonest_verification_claim`, `status_inconsistency`).
- Resolve or justify EVERY warning (`unanchored_number`, `missing_requested_section`, `unverified_boilerplate_declaration`, `unmatched_fig_table_ref`, `unused_reference`, `unanchored_doi`, `outline_only_risk`).
- Log the real audit run in `verification_ledger` and re-run `--strict` until exit code is 0.

## Required Result Structure

Retain all case-contracted fields alongside this minimum structure:

```json
{
  "case_id": "EXACT_CASE_ID_FROM_INPUT",
  "output_contract": {},
  "parse_status": "ok",
  "case_status": "completed",
  "status_note": "Summary of deliverables and remaining confirmation items.",
  "deliverables": {"manuscript": "draft.md"},
  "contract_answers": {},
  "evidence_map": [
    {"claim_id": "C1", "location": "Results", "class": "measurement", "source_anchor": "data/results.csv:row2:value", "quote": "42.3", "transformation": "none", "state": "supported"}
  ],
  "reference_map": [
    {"citation_id": "[1]", "linked_claims": ["C1"], "source_anchor": "refs.bib:bib:smith2021", "metadata_status": "source_reported", "support_status": "not_assessed", "accessed_in_run": false}
  ],
  "change_log": [
    {"location": "Results", "before": "source text", "after": "edited text", "reason": "align with table", "evidence_ids": ["C1"], "meaning_changed": false}
  ],
  "human_confirmation_items": [],
  "missing_information": [],
  "verification_ledger": [
    {"check": "deterministic_manuscript_audit", "status": "pass", "scope": "draft.md and result.json vs materials_digest.json", "evidence": "/app/work/audit_report.json (hard_error_count=0)", "limitation": "Checks fidelity/syntax; scientific meaning checked manually."}
  ]
}
```

## Validation

1. **Inputs:** `paper_case.py` ran; `/app/work/input_inventory.json` and `/app/work/materials_digest.json` exist; unparsed files are handled via declared tools or reported.
2. **Contract:** exact `case_id` and verbatim `output_contract` retained; required keys/types/deliverables answered; zero placeholder leaks while preserving literal tokens (`<LOD`, `<0.001`, opaque literals).
3. **Manuscript:** editable prose covers requested sections; absent facts/declarations use `[作者确认：...]` / `[Author confirmation: ...]`.
4. **Fidelity:** numbers, units, `n`, tests, `p`-values, CIs, captions, and Abstract/Body/Table values match sources; citations resolve; figure/table labels match captions.
5. **Honesty & Audit:** `parse_status` (`ok`/`partial`/`failed`) and `case_status` (`completed`/`partial`/`blocked`/`failed`) are independent; visual QA is `pass` only when executed; `audit_manuscript.py --strict` exits 0.

## Failure Modes & 900s Degradation Order

| Symptom | Cause | Action |
|---|---|---|
| `case.json`/`task.md` missing or invalid | Essential contract unreadable | Never guess ID/schema; record error, set `parse_status="failed"`, `case_status="blocked"`/`"failed"`. |
| Scanned PDF, missing PDF parser, or raster figure | No text layer or parser | Check `environment/resources.yaml`; run installed OCR/PDF/visual tools or list path in `missing_information` (`parse_status="partial"`). |
| Conflicting values across sources | Version/denominator mismatch | Keep both values and anchors visible; add `human_confirmation_items`; do not harmonize silently. |
| Bibliography metadata without full text | Uninspected source | Mark `metadata_status="source_reported"`, `support_status="not_assessed"`, `accessed_in_run=false`. |
| Missing DOCX/PDF renderer | Format/preview tool absent | Deliver permitted editable text, log `not_run` in `verification_ledger`, set `partial`/`blocked`. |
| Approaching 900s or 64-request budget | Long materials/revisions | **Degrade in order:** (1) save core editable manuscript + valid `result.json` preserving `case_id`/`output_contract`; (2) run `audit_manuscript.py --strict` and clear all hard errors + key numeric/citation mismatches; (3) polish prose only if budget remains. Never submit the intake skeleton or fake a verification pass. |

## Resources and Limits

- Python 3.9+ standard library only (optional read-only `pymupdf`/`pypdf`/`pdftotext` for PDFs); bytecode disabled (`-B`). No prepared answers, benchmark claims, or binary files.
