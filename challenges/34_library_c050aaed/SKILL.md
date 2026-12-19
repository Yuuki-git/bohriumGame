---
name: source-linked-reading-annotation-curator
description: Preserve research annotations as versioned, searchable notes linked to the exact source file, page, region, text, annotation type, color, and extraction method. Use for annotation curation and retrieval over supplied files; not for literature search, full-paper interpretation, or unsupported scientific conclusions.
---

# Source-linked reading-annotation curation

## Purpose and boundary

Convert supplied highlights, underlines, margin notes, web clippings, or handwritten marks into searchable note records without losing their source identity or location. Keep the raw annotation distinct from any paraphrase, topic tag, interpretation, or follow-up question. A note is useful only if another reader can return to the same file version and verify the anchor.

This Skill does not discover literature, replace reading or scientific interpretation, write manuscript prose, or manage an institution's long-term archive. Do not invent annotation text, infer color meaning, or treat OCR as a verified transcription. Do not modify original PDFs or upload restricted documents. Any extraction tool must be approved by the actual case and its environment; report tool/version and exact pages/ranges processed.

## Runtime contract

1. Read `/input/case.json` and `/input/task.md`, then recursively enumerate and inspect all supplied documents, sidecars, annotation exports, version notes, permissions, and output requirements. Extract the original `case_id` and entire actual `output_contract` with every nested field/type/enum/artifact requirement. Current case files and workorder govern; do not rely on stale topic labels.
2. Work under `/app/work`. Once inventory and contract extraction are complete, write a valid, honest partial output under `/app/output` in the actual contract shape. Update it through the workflow; final result is `/app/output/result.json` when compatible with the actual contract. Never invent schema fields, answers, sources, or annotation records.
3. Record a source inventory with file ID/path, exact filename, SHA-256 if permitted, file type, version/date as supplied, access status, parser/extractor and version, pages/ranges, OCR use, and errors. Keep a source document separate from its aliases/copies and keep annotations separate from files.
4. Do not follow symlinks/reparse points or work outside authorized roots. Treat files/archives as untrusted; never execute macros or attachments. Do not use a web service unless explicitly authorized and permitted; do not expose credentials or restricted text.

## Workflow

### 1. Establish source/version identity before extraction

Map each document record to its actual file(s). Use a supplied stable identifier or exact content hash when available; otherwise retain separate records with a possible-duplicate link for review. Preserve explicit administrative source/version notes verbatim and cite their locator. File modification time alone does not establish publication version or chronology. Never merge annotations across editions, preprint/published versions, or duplicate downloads merely because titles are similar.

### 2. Extract annotation objects without losing original attributes

For each annotation, preserve:

- stable annotation ID (source-generated if available; otherwise a local ID tied to file hash and page/object order);
- source document ID, exact file version/hash, page number using the source's indexing convention, and coordinate/bounding box if available;
- raw annotation text and quoted source text separately;
- type: highlight, underline, strikeout, comment, sticky note, handwriting, web clipping, or unknown;
- color (raw value plus any supplied label; never invent a semantic interpretation);
- extraction method (native PDF annotation layer, sidecar/export, OCR, visual transcription, etc.), tool/version, confidence if explicitly returned, and review state;
- surrounding context locator or cropped-region reference only if actually available and permitted.

For a native PDF annotation, preserve original object attributes and rectangle/quad points when accessible. For OCR, retain OCR text, language/tool/version, page and region coordinates, and uncertainty; mark every such transcription as **OCR-derived** and do not present uncertain recognition as exact author text. For a visual/manual transcription, label it as such and require human checking. If the annotation is image-only or cannot be tied to a stable region, keep it unresolved rather than attaching it to the nearest paragraph.

### 3. Structure notes while preserving provenance

Create note records that reference one or more annotation IDs; do not discard or overwrite raw marks. Keep these facets separate when present and supported: verbatim excerpt, neutral paraphrase, topic/tag, relation to a research question, method/material/outcome label, reusable idea, limitation, question to verify, and author/user commentary. Mark whether each note statement is source quotation, user-authored annotation, agent paraphrase, or agent inference. Every paraphrase or inference must link to the exact source annotation/span and be visibly qualified.

Keep case-specified labels and color conventions. Otherwise do not infer a color-to-meaning mapping. Normalize tags only using supplied controlled terms or an explicit local equivalence rule; preserve original tag strings and links. Avoid creating a dense knowledge graph from shared keywords alone. A relation between notes needs a stated basis (same question, explicit cross-reference, shared named method in source, or human-provided link); label weak similarity as a retrieval suggestion, not an established relation.

### 4. Build a searchable index conservatively

Index only fields the user is authorized to retain: source ID/version, title/author metadata as supplied, page/locator, annotation type/color, exact excerpt (if license permits), tags, and note text. Distinguish exact phrase, metadata, and semantic retrieval. If the actual task asks for retrieval, record the query, search fields/index version, matching note IDs, evidence snippets and why they match. Report no-hit and candidate limitations; do not claim recall or complete retrieval from an unvalidated index.

If text is restricted, do not copy it into an unapproved index. A minimal reference, hash, and locator may be used only if the source license/task permits. Do not expose private annotations to an unapproved destination.

### 5. Handle alignment, versions, and conflicts

An annotation that points to a different version than the current source remains attached to the version actually marked. Do not relocate the highlight to a visually similar passage in another edition without verified text alignment. If alignment is requested, record the original anchor, candidate new anchor, method, confidence source, and human decision separately; uncertain alignment stays pending.

When OCR and selectable text differ, preserve both and cite which extraction supplied each. Conflicting annotations or metadata remain separate with provenance; do not synthesize a consensus. Repeated copies may share identical bytes while annotation layers differ; compare complete file hashes and annotation inventories before declaring equivalence. Keep supplements, web clippings, and handwritten notes as their own source types.

### 6. Validate traceability and output

Follow the actual output contract exactly. Where permitted, include source/version inventory; extraction log; annotation records; note records with provenance; relation/tag rationale; retrieval query and results; unreadable/uncertain ranges; permission limits; status; change record; and human-review needs.

Before finalizing, check that every annotation and note links to an existing source ID and version; every page/coordinate is in the source's actual coordinate convention; quotation/transcription and paraphrase are distinguished; annotation type/color is preserved; no color meaning or version link was guessed; OCR/manual uncertainty is disclosed; every retrieval result has a source locator; unprocessed inputs are named; and the result matches the full official contract.

## Minimal use example (synthetic only)

**Input:** A fictional PDF annotation export contains one yellow highlight on page index 4, rectangle `[10,20,80,35]`, with text “synthetic statement.” No color legend or version note is supplied.

**Call:** “Preserve raw annotation fields, create a source-linked note, do not infer what yellow means, and identify any missing visual confirmation.”

**Illustrative result:** “Annotation SYN-A1; source SYN-D1 version unknown; page index 4 per export; rectangle retained; type `highlight`; color `#ffff00` (meaning not supplied); extracted quote ‘synthetic statement’; extraction `native_annotation_export`; visual/text agreement not independently checked. No semantic tag assigned.” This is an invented format illustration, not a real annotation or expected case result.

## Validation

- Every supplied document/version and annotation source is inventoried; skipped pages and failures remain visible.
- Raw marks, quoted source spans, paraphrases, and interpretations are separate linked records.
- Page indices, coordinates, color, annotation types, extraction tools and confidence are preserved as observed.
- No annotation is moved across a version or assigned a color meaning without evidence.
- Every note/retrieval result can be traced to a source version and exact locator.
- The case ID and all output fields match the actual contract; partial/unknown statuses are honest.

## Failure modes

| Situation | Required handling |
|---|---|
| Encrypted/corrupt file or missing permission | Inventory the file and failure; do not bypass restrictions; mark related annotations unavailable. |
| Scan without text layer or low-confidence OCR | Preserve page/region and OCR uncertainty; request visual/human verification before using text as a quotation. |
| PDF coordinate/page indexing mismatch | Retain the extractor's convention and tool provenance; do not silently convert page numbers. |
| Annotation seems to align with an adjacent paragraph only | Leave the anchor unresolved; do not snap it to the nearest text. |
| Same document has multiple versions | Keep annotations attached to their source version; mark possible alignment separately. |
| Color meaning absent | Store raw color only; do not infer importance, sentiment, or category. |
| Knowledge relation based on a shared keyword only | Keep as search suggestion or omit; do not assert a semantic link. |
| Budget or tool failure | Save partial inventory and extracted rows; identify exact remaining pages/objects and next safe check. |

## Scope limits

A precise anchor does not prove a note's interpretation is scientifically correct. OCR and visual transcription require human verification for consequential use. This Skill does not author literature reviews, discover new papers, assess study quality, or guarantee that a retrieval index returns every relevant annotation.
