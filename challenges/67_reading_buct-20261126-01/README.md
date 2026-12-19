# Local PDF reproduction package

This is a reusable local parser pipeline for challenge `buct-20261126-01`, not a Skill and not a platform-validated ARM package. The local guide describes the task (six section titles, first sentence of each paragraph, one cross-page table, two formula numbers, source locators) and metadata names the expected artifacts, but the repository contains no ARM manifest schema or execution protocol beyond that artifact list. The manifest here therefore labels itself as a local, unverified inventory rather than claiming platform compatibility.

## Authoring-time status

No case bundle, research-paper PDF, or runtime manifest was present in the workspace. Accordingly, this package does not contain paper-specific extraction facts, table counts, formula IDs, scores, or an official run/trace. `execution/run.log` and `characterization.json` explicitly document the authoring-time blocker; `execution/results/` has no reproduction result. `trace/trace.jsonl` is intentionally absent because this parser cannot create a genuine native agent/harness trace. A human or the actual benchmark harness must supply that trace separately.

## Runtime

The only parser used is installed PyMuPDF (`pymupdf` import). No installation, OCR, external service, or network access is performed. Run from the package root:

```powershell
$env:PYTHONDONTWRITEBYTECODE="1"
python -u -B src/reproduce.py --pdf "D:\path\to\the\actual-paper.pdf"
```

The program inventories the supplied file's byte size and SHA-256, Python and parser versions, page count, page labels, script hash, extraction outputs and hashes. It writes `execution/results/reproduction.json`, updates `characterization.json`, `execution/run.log`, and `arm_manifest.json`. It never writes `trace/trace.jsonl` and never assigns a score.

Block IDs use 1-based physical PDF pages and the parser's original `get_text("dict", sort=False)` block index (`p07-b012`). Their stability is scoped to the same PDF bytes, PyMuPDF version, and parser block sequence. PDF page-label metadata is preserved separately and is not asserted to equal the visually printed page number. Each anchored candidate includes physical page, PDF label (if present), and block IDs.

Double-column reading order is emitted only when block geometry supports two separated column groups or an aligned single-column layout. If center/gutter blocks prevent a safe order, the output records unresolved order and does not silently reorder. A parser text block is only a paragraph candidate, not a guaranteed paragraph. First-sentence extraction is punctuation-based and remains unverified. Table grids are reported only as page-local parser candidates; cross-page row and column totals remain `missing` because segments cannot be safely summed or linked without source review. Formula labels are candidates only when a trailing parenthesized/bracketed integer appears on the same parser line as an equation-like operator. Unreadable/non-text blocks remain missing; no OCR is attempted.

## Tests

Offline tests use only synthetic scalar geometry and abstract text/block fixtures; they do not include a paper or expected paper answers:

```powershell
$env:PYTHONDONTWRITEBYTECODE="1"
python -u -B tests/test_reproduce.py
```
