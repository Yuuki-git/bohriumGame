# Special Two-Paper Input Bundle Guide (Harbor Revision)

This reference explains the revised multi-paper evaluation input layout and the exact safeguards implemented in `case_bootstrap.py`, `ingest_corpus.py`, and `audit_kg.py`.

## 1. Expected Input Files

| File | Role | Critical Handling Rule |
| --- | --- | --- |
| `case.json` | Case metadata, `case_id`, `output_contract`, and primary paper root fields | Root `DOI`, `title`, and `authors` belong **ONLY to the primary paper**. NEVER copy them onto secondary papers! |
| `task.md` | Domain instructions, entity/relation priorities, and required queries | Read thoroughly before entity/relation extraction; encode any custom questions into `custom_queries.json`. |
| `corpus-manifest.json` | Authoritative registry of independent papers (`source_id`, DOI, title, authors, source hash, license) | Defines the true set of independent `source_id`s. |
| `primary-material.json` | Paragraph-indexed text of the first (primary) paper | Anchored to primary `source_id` + exact JATS `paragraph_id`. |
| `secondary-material.json` | Paragraph-indexed text of the second (independent) paper | Anchored to secondary `source_id` + exact JATS `paragraph_id`; metadata strictly isolated from primary root fields. |
| `material.json` | Combined paragraph index covering both papers | Deduplicated against `primary-material.json` and `secondary-material.json` by `(source_id, paragraph_id)` and text hash — NEVER treated as a third paper! |
| `secondary-publisher.xml` | Original JATS publisher XML for the second paper | Cross-checked via `ingest_corpus.py` and `verify-xml` to recover `<sub>`, `<sup>`, `<inline-formula>`, `<disp-formula>`, `<tex-math>`, and `<table-wrap>` fidelity lost during JSON linearization. |

## 2. Five Traps Eliminated Automatically

1. **Root Metadata Contamination Trap**: Copying `case.json`'s root `DOI`/`title`/`authors` onto Paper 2.
   - *Defense*: `case_bootstrap.py` isolates root fields into `primary_only_root_metadata`; `audit_kg.py` raises `PRIMARY_METADATA_LEAKED_TO_SECONDARY` if Paper 2 inherits Paper 1's DOI, title, or author list.
2. **Fabricated PDF Page Number Trap**: Citing `page: 1`, `pdf_page: 1`, or `"原PDF页"` when no PDF exists in the bundle.
   - *Defense*: `case_bootstrap.py` sets `no_pdf_pages: true` and `default_location_type: "jats_paragraph_id"`. `audit_kg.py` rejects any `pdf_page` field, `location_type: "pdf_page"`, or regex match for fabricated PDF page labels.
3. **Multi-Format Same-Paper Illusion Trap**: Counting `primary-material.json` + `material.json` (or `.json` + `.md` of the same article) as "two papers" for `cross_paper: true`.
   - *Defense*: `ingest_corpus.py` deduplicates by content hash & DOI; `audit_kg.py` verifies every `cross_paper: true` node/edge and `merge_decision` maps to `>= 2` distinct independent paper identities.
4. **Forced Over-Merge & Condition Collapse Trap**: Merging distinct physical samples, doped materials, cohorts, or numerical results just because two papers share a generic term (e.g., `TiO2`, `BERT`, `mice`).
   - *Defense*: `ontology.json` marks instance-specific types (`Material`, `Dataset_Cohort`, `Condition`, `Finding_Claim`); `audit_kg.py` blocks `Finding_Claim` merges and raises `MISSING_NON_MERGE_DECISION` if cross-paper instance nodes share core tokens without an explicit `non_merge_decisions` entry.
5. **Linearized Math & Absent-Modality Hallucination Trap**: Misreading `10-3` instead of `10^{-3}` or inventing numbers from absent figure pixels / supplementary spreadsheets / raw clinical files.
   - *Defense*: `ingest_corpus.py` parses `secondary-publisher.xml` and prints XML-marked formula callouts in `work/reading/*.md`; `audit_kg.py` flags `ABSENT_MODALITY_FABRICATION`.
