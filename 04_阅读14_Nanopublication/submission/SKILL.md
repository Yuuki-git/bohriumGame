---
name: nanopublication-builder
description: >-
  Construct, verify, deduplicate, and export atomic, evidence-grounded, provenance-complete
  scientific Nanopublications from papers (PDF, JATS/PubMed XML, Harbor material.json /
  corpus-manifest.json, Markdown, TXT, HTML, DOCX, CSV/TSV, or inline case.json passages).
  Enforces four pillars: atomic falsifiable decomposition (拆得细), minimal verbatim evidence
  binding with exact locators (对得上), W3C 4-graph provenance with Trusty SHA-256 URIs and
  anti-fabrication controls (追得回), and 7-dimension auditing + 8-item verification ledger with
  zero-dependency W3C TriG 1.1, JSON-LD 1.1, JSONL, CSV, Markdown, and contract-strict result.json
  export (读得懂). Trigger for extracting scientific claims, building Nanopublications, auditing
  assertions against verbatim evidence, or exporting RDF/JSON-LD knowledge units.
  Do NOT trigger for general prose summarization without claim-evidence grounding, literature
  search or PDF downloading, BibTeX conversion, manuscript polishing or translation, figure
  plotting, or general code/data debugging.
---

# Nanopublication Builder — Scientific Assertion Construction & Verification Skill

Build **atomic, falsifiable, verbatim-grounded, provenance-traceable, W3C machine-readable Nanopublications**.

> **Skill Root & Hygiene**: Scripts live beside this `SKILL.md` (typically `/skills/weekly-skill/scripts/nanopub_workflow.py`). Always run Python with `PYTHONDONTWRITEBYTECODE=1 python3 -B` (zero `__pycache__`/`.pyc`).

---

## Budget & Execution Discipline (64 requests / 900s / 16384 tokens)

Complete in **6–10 turns** under six hard rules:

1. **Source Grounding**: Every assertion, number, quote, and metadata field comes strictly from `/input/case.json`, `/input/task.md`, and `/app/work/`. Never infer from filenames or memory.
2. **Atomic Claims (拆得细)**: One falsifiable sentence per `assertion_text` (8–45 effective words, cap 65). Split coordinate outcomes, causal chains, subgroup contrasts, null findings, and limitations into separate Nanopublications.
3. **Controlled Predicates & Causal Guard**: Choose `predicate` from the 28 canonical IDs in `references/predicate_vocabulary.json` (in `/app/work/claim_workbench.md`). Never upgrade correlational/observational evidence (`associated with`, `r =`, `OR =`, `HR =`) into causal predicates (`causes`, `induces`, `prevents`, `activates`, `inhibits`, `treats`, `catalyzes`).
4. **Minimal Verbatim Evidence (对得上)**: Copy `evidence_span` verbatim from the exact `paragraph_id` (1–2 sentences, <=120 words), preserving numbers (`10-20%`, `1.5 × 10^-3` / `1e-4`) and polarity. Keep exact JATS/`material.json` `paragraph_id`s; set integer `evidence.page` **only** for paginated PDFs (`null` for XML/JSON/MD/TXT).
5. **Epistemic Honesty & Provenance Isolation (追得回)**: Use the 6-value `evidence_type` enum (`direct_evidence`, `indirect_inference`, `author_hypothesis`, `cited_prior_work`, `visual_figure_only`, `conflicting_evidence`). Keep per-paper provenance isolated; write `"not_reported"` for absent DOI, authors, year, version, or license; never treat historical Introduction years as publication year.
6. **State Decoupling & Zero Leaks (读得懂)**: Decouple `parse_status` (`ok`|`partial`|`failed`) from `case_status` (`completed`|`partial`|`blocked`|`unverifiable`|`failed`). Bootstrap checkpoints are never `completed`. Custom `output_contract` fields are never guessed or fabricated; supply them via `--contract-values`.

---

## Workflow

### Step 1 — Read `/input/case.json` (`output_contract`) & `/input/task.md` Line-by-Line FIRST
Before extraction, read `/input/case.json` and `/input/task.md` line-by-line to capture:
- Exact `case_id`, declared inputs, scope, and output language.
- Exact `output_contract` format (`dict` template, `list` of required keys, or JSON Schema `properties`): distinguish literal tokens (preserved verbatim), whitelisted canonical keys (auto-mirrored), and custom fields needing `/app/work/contract_values.json`.
- Explicit custom deliverable filenames (auto-mirrored on `export`).

### Step 2 — Run `prepare` (Discovery + Extraction + Workbench)
Run one polymorphic command (`corpus-manifest.json`, `material.json`, JATS XML, 2-column PDFs, MD/TXT/HTML/DOCX/CSV, and genuine inline passages — ignoring short single-line labels in `materials` when real files exist):

```bash
SKILL_DIR="$(dirname "$(readlink -f /skills/weekly-skill/SKILL.md 2>/dev/null || echo /skills/weekly-skill/SKILL.md)")"
PYTHONDONTWRITEBYTECODE=1 python3 -B "$SKILL_DIR/scripts/nanopub_workflow.py" prepare \
  --input-dir /input --work-dir /app/work --output-dir /app/output
```

Saves early non-completed `/app/output/result.json`, `/app/work/source_index.json`, `/app/work/sections/*.txt`, and `/app/work/claim_workbench.md`. On `scanned_or_image_only` PDFs, run once:
`PYTHONDONTWRITEBYTECODE=1 python3 -B "$SKILL_DIR/scripts/nanopub_workflow.py" extract --work-dir /app/work --ocr && PYTHONDONTWRITEBYTECODE=1 python3 -B "$SKILL_DIR/scripts/nanopub_workflow.py" scaffold --work-dir /app/work`.

### Step 3 — Read `/app/work/claim_workbench.md` & Populate `/app/work/nanopubs_draft.json`
Read `/app/work/claim_workbench.md` (**Results -> Abstract -> Discussion/Limitations -> Methods -> Introduction**); open `/app/work/sections/*.txt` only when tables/captions/limitations need extra context. Write atomic records per `schemas/nanopub.schema.json`, `references/field_dictionary.md`, and `references/methodology.md`:
- Cover primary results, benchmarks, null findings (`has_no_significant_effect_on`, `polarity: "null_no_effect"`), mechanisms, subgroup contrasts, and limitations (`applicable_to`/`requires_condition`).
- Prefer **Results/Tables/Captions** over Abstract restatements; emit conflicts as **separate scoped assertions** + `uncertainty[]`.
- Per item: `assertion_id`, `assertion` (`assertion_text`, `subject`, `predicate`, `object`, `polarity`, `conditions_and_scope`, `quantitative_values`), `evidence` (`doc_id`, `section_id`, `page`, `paragraph_id`, `evidence_span`, `evidence_type`, `confidence`, `confidence_rationale`, optional anchors), and `provenance` from `provenance_registry[doc_id]`.

### Step 4 — Supply `--contract-values`, Run Chained Audit & Export
Write verified answers for custom `output_contract` fields into `/app/work/contract_values.json`, then run:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B "$SKILL_DIR/scripts/nanopub_workflow.py" normalize-draft --work-dir /app/work && \
PYTHONDONTWRITEBYTECODE=1 python3 -B "$SKILL_DIR/scripts/nanopub_workflow.py" dedupe --work-dir /app/work && \
PYTHONDONTWRITEBYTECODE=1 python3 -B "$SKILL_DIR/scripts/nanopub_workflow.py" audit --work-dir /app/work --strict
```

If `audit --strict` exits `1`, inspect `/app/work/audit_report.json`, fix flagged items, log in `change_records`, and re-run until exit `0`. Then export (omit `--contract-values` if unused):

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B "$SKILL_DIR/scripts/nanopub_workflow.py" export \
  --work-dir /app/work --output-dir /app/output --strict \
  --contract-values /app/work/contract_values.json
```

Verify `/app/output/` contains `result.json` (`schemas/result_contract.schema.json`, `parse_status`, `case_status`, compact `document_structure`, `missing_information`, 8-item `verification`), `nanopubs.trig`, `nanopubs.jsonld`, `nanopubs.jsonl`, `nanopubs_table.csv`, `nanopubs_report.md`, `audit_report.json`, and mirrored files.

---

## Validation

Export unifies two deterministic gates in the top-level **8-item `verification` ledger** (`status: "pass" | "fail"`):

1. **7-Dimension Audit (`audit_nanopubs.py`, `schemas/audit_report.schema.json`)**: `atomicity` (`ATOM_*`), `predicate_direction` (`PRED_*`), `evidence_grounding` (`EVID_*` — verbatim span, PDF-only page, range `10-20%` & scientific `1.5 × 10^-3` <-> `1.5e-3`, ignoring `2D`/`3D`/`1st`–`4th`), `evidence_discipline` (`TYPE_*`), `provenance` (`PROV_*`), `deduplication` (`DUP_*`), and `serialization` (`SERIAL_*` TriG 1.1 + JSON-LD 1.1).
2. **Dimension 8 — Zero Placeholder Leak Gate (`output_contract_integrity`)**:
   - Checks every `output_contract` key (`dict`, `list`, or JSON Schema `properties`) via two-tier detection: missing keys, unchanged template descriptions, or strict sentinels (`None`, `""`, `TBD`/`TODO`/`FIXME`, `<...>`, `{{...}}`, `a|b|c`, bare types, Chinese `请填写`/`待填写`/`待补充`), with **0 false positives** on real Chinese/English prose via `--contract-values`.
   - **Anti-Contradiction Rule**: Any leak sets `output_contract_integrity.status = "fail"`, `verification.status = "fail"`, `audit_summary.passed = false`, downgrades `status`/`case_status` to `partial`, aligns `status_reason` in stdout & `result.json`, and logs details in `uncertainty` + `missing_information`.
   - **Exit Semantics**: Default `export` and `export --strict` exit `1` on audit errors or leaks (`--strict` overrides `--allow-partial`). `export --allow-partial` (without `--strict`) exports honestly as `partial` with exit `0`.

---

## Failure Modes & 900s Degradation Order

Full protocols live in `references/edge_cases.md`.

| Symptom | Action |
| :--- | :--- |
| Scanned / image-only PDF | Try `extract --ocr` once; if unreadable, log in `missing_information` + `uncertainty`, export `--allow-partial` (`unverifiable`/`partial`). Never invent text. |
| Missing, 0-byte, encrypted, or garbled file | Log in `sources`, `missing_information`, `uncertainty` (`parse_status: "partial"`/`"failed"`); continue healthy files. |
| Visual / plot-only claim | Set `figure_id`, bind caption/prose span, set `visual_figure_only`, log in `uncertainty`; never guess plot values. |
| Absent DOI / year / authors / version / license | Store `"not_reported"` and log in `uncertainty`; never guess or cross-leak metadata. |
| Unpaginated input (XML/JSON/MD/TXT/HTML) | Set `evidence.page: null` and keep `paragraph_id`; never fabricate `page: 1`. |
| Unsupported claim absent from source | Omit claim; log `insufficient_evidence_in_source` in `uncertainty`. |
| Conflicting subgroups or papers | Emit separate scoped assertions + log `conflicting_findings` in `uncertainty`. |
| `export --strict` exits `1` on contract leak | Fill leaked keys in `/app/work/contract_values.json` and re-run `export --strict --contract-values ...`. |

### 3-Tier Degradation Order (900s Ceiling)
1. **Tier 1 (`> 180s` remaining)**: Complete extraction, high-recall decomposition, `normalize-draft && dedupe && audit --strict`, supply `--contract-values`, and run `export --strict` (`case_status: "completed"`).
2. **Tier 2 (`60s–180s` remaining)**: Finalize primary Results, Abstract, Table, Null, and Limitation claims; supply `--contract-values`; run `normalize-draft && dedupe && audit --strict`; export (`--allow-partial --status partial` if secondary work remains).
3. **Tier 3 (`< 60s` remaining)**: Stop adding claims; run `normalize-draft` then `PYTHONDONTWRITEBYTECODE=1 python3 -B "$SKILL_DIR/scripts/nanopub_workflow.py" export --work-dir /app/work --output-dir /app/output --allow-partial --status partial --status-reason "Runtime ceiling reached; exported verified partial subset honestly."` so valid W3C files, `document_structure`, `missing_information`, and honest `result.json` are guaranteed on disk.
