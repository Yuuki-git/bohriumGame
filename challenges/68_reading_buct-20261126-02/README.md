# Local scanned-paper reproduction package

This is a reusable local reproduction package for benchmark `buct-20261126-02`; it is not a Skill. It does not contain a paper, a completed extraction, precomputed coverage, a score, or an official platform trace.

## What was inspected

The full `_guides/buct-20261126-02/guide.md` and `meta.json` require extracting a scanned paper's title, abstract, five section bodies and reference entries, then reporting found/missing coverage, exact page gaps and the fallback path. The workspace did not contain the case PDF, case manifest or runtime manifest.

Repository docs and tooling (`README.md`, `_docs/PLAYBOOK.md`, `PROMPT_FOR_NEW_SESSION.md`, `_tools/preflight_pkg.py`, `_tools/submit_playground.py`) describe Skill-package submission and trace validation. They do not define an ARM manifest schema or an execution/results convention for this non-Skill benchmark. In particular, Skill preflight forbids `.log` and `.jsonl` files and requires `SKILL.md`, which conflicts with this benchmark's explicit deliverable list. This package follows the benchmark metadata, defines a clearly labeled local manifest/event format, and does not claim official ARM or harness compatibility. Do not use Skill-package preflight/submission as validation of this local artifact set.

## Run with an actual case

Runner uses only Python's standard library; it installs no dependencies and uses no network. It invokes only the fixed allowlist (`pdfinfo`, `pdftotext`, `pdftoppm`, `tesseract`, `unpaper`, `mutool`) when found on `PATH`; the external case manifest may restrict those tools by listing names, but cannot provide executable paths or commands. Unknown tool names and non-list declarations are rejected, and commands run without a shell. Hard safety bounds are 100 MiB per PDF, 500 pages, 2 MiB stdout and 256 KiB stderr per tool, 25 MiB per rendered page, 256 MiB of run outputs, 45 seconds per tool by default, and a 900-second monotonic wall-clock cap for the entire run. A case may lower `wall_clock_cap_seconds` (`0 < cap <= 900`) but cannot raise it; each subprocess timeout is clamped to the remaining overall budget, and later pages are explicitly marked `not_attempted` when the cap is reached. Tool-version probes share the same budget. Case `tool_timeout_seconds` is separately capped at 120 seconds. `render_dpi` defaults to 300 and is recorded in each actual renderer command. These are operational bounds, not OCR-quality thresholds. The authoring-run inventory found Poppler `pdfinfo`, `pdftotext` and `pdftoppm`; it found no Tesseract OCR, `unpaper` deskew or `mutool` executable.

Create a case manifest outside this package, referencing the actual PDF. The following is a schema illustration only; it is not a supplied case or an executed input:

```json
{
  "pdf_path": "<relative path to the actual supplied PDF, within this manifest's directory>",
  "tools": ["pdfinfo", "pdftotext", "pdftoppm", "tesseract", "unpaper", "mutool"],
  "render_dpi": 300,
  "tool_timeout_seconds": 45,
  "wall_clock_cap_seconds": 900,
  "deskew": {"enabled": false},
  "thresholds": {},
  "coverage_review_path": "<optional relative path to a human review JSON, within this manifest's directory>"
}
```

Run from any working directory:

```text
PYTHONDONTWRITEBYTECODE=1 python -u -B <package>/src/reproduce.py --case-manifest <external-case.json>
```

Both `pdf_path` and `coverage_review_path` must be relative to the case-manifest directory. Absolute paths, `..` traversal (including Windows drive/UNC forms and alternate streams), and any symlink/junction/reparse component are rejected; the case manifest itself is also rejected when reached through a reparse component. The runner checks the PDF signature and size, obtains page count from `pdfinfo` or `mutool`, then probes text per page with `pdftotext` or `mutool`. Pages without usable text are rendered and OCR'd only if the corresponding supported tools are actually available on `PATH`. Deskew is attempted only when requested by the case and `unpaper` is available on `PATH`. All attempted commands, tool versions, return codes, actual output paths, timing and errors are recorded per page. A missing tool produces a `not_attempted` record; it is not represented as a successful empty OCR result.

Per-run outputs live under `execution/results/runs/<run-id>/`; `execution/results/run_report.json` is the latest report. Output directories and files are constrained below the package root and existing symlink/reparse components are rejected before writing. `execution/run.log` and `trace/trace.jsonl` append real runner events across runs. The trace schema is `buct-local-execution-event/v1`, explicitly not an official native harness trace.

## Semantic coverage and review

The runner extracts page text but does not claim it has identified semantic boundaries. A valid, external human review JSON can be referenced with `coverage_review_path`. It should contain:

- `reviewed_by`, `reviewed_at`, and `complete`;
- `items`: records with `kind` (`title`, `abstract`, `section_body`, or `reference_entry`), an `index` (1-based within that kind), `status` (`found`, `missing`, `unreadable`, or `not_attempted`), and, for found records, the actual extracted `text` plus one or more source `pages`; the requested section body slots are 1–5;
- `expected_reference_entries` when known; and
- optional `page_reviews` with `page` and `status` (`blank_confirmed` or `unreadable_confirmed`) to distinguish a reviewer-confirmed blank/unreadable page from a page that was never attempted.

The script records reviewer-supplied semantic values and reports counts from explicit review rows; it does not independently verify a transcription against the image. If no review exists, semantic counts are `null`/`not_assessed`, not zero. Reference-entry count remains unknown until supplied. Page-level gaps are based on the actual run's extracted text and are independent of semantic coverage. A successful OCR command returning no words is `unreadable_or_blank_unresolved`, not a definitive blank-page diagnosis.

OCR confidence is reported as the mean of nonnegative Tesseract word confidence values where present. It is diagnostic, not a probability of correctness. No confidence or quality threshold is invented. If a case supplies `thresholds.ocr_page_mean_confidence_min`, the configured value and comparison are recorded; otherwise no threshold field is emitted. Header interference, skew, equations, tables and bibliography layout still require visual human review.

## Current authoring-run status

The requested case PDF and case/runtime manifest were absent. The actual runner invocation without `--case-manifest` is recorded as blocked in `execution/run.log`, `trace/trace.jsonl` and `execution/results/run_report.json`. Therefore page count, OCR coverage, extracted text, section content, reference entries and exact page gaps are unknown. The fallback path actually observed was “no case manifest supplied; no case PDF processing performed”; no OCR or deskew attempt on the paper is claimed.

Unit tests use explicitly labeled synthetic page-state, coverage, tool-output and path-safety fixtures; they cover executable-path rejection, traversal/absolute input rejection, reparse-point rejection and output containment. No test creates a paper or PDF.
