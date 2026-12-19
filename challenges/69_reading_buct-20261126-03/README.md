# Local formula-and-symbol reproduction package

This is a reusable local parser package for benchmark `buct-20261126-03`. It is not a Skill, does not claim platform ARM compatibility, and does not contain the paper or precomputed answers.

## Authoring-time status

The workspace contains no actual case PDF, case/runtime resource manifest, or platform ARM schema. The metadata task description says the paper has 12 display equations; that count is stored only as a human coverage-review target. It is never used to create formula candidates, equation numbers, symbols, meanings, or missing-answer placeholders. No paper-specific extraction, page count, score, result, or runtime trace is available at authoring time.

`execution/run.log` and `characterization.json` are authoring-time blocker notices, not records of a paper run. `execution/results/` contains no reproduction output. The metadata requests `trace/trace.jsonl`, but that file is intentionally absent: this standalone parser cannot create a genuine native agent/harness trace. `trace/README.md` explains the omission. Do not substitute this package's local log for native trace evidence.

## Runtime

The runner uses only already-installed PyMuPDF (`pymupdf`). The authoring environment was checked and had Python 3.10.8 and PyMuPDF 1.28.2. It makes no package-install or network calls. `pdfinfo` and `pdftotext` were detected in the environment but are not used by the runner. If PyMuPDF is unavailable on another machine, the run stops; it does not install a fallback.

Run from this package directory with the actual supplied paper PDF:

```powershell
$env:PYTHONDONTWRITEBYTECODE="1"
python -u -B src/reproduce.py --pdf "D:\path\to\the\actual-paper.pdf"
```

The runner hashes and inventories the actual input, records Python/parser versions, page count, PDF page labels, parser blocks/lines, source text hashes and geometry, and emits equation-like text-line candidates. Each candidate retains its physical page, parser block/line IDs, geometry, and direct text evidence. The symbol table lists lexical tokens observed in those candidates, their first parser-sequence occurrence, and `meaning: null` / `unknown`; definitions are never inferred. A distinct equation label is attached only when directly present on a candidate line or uniquely aligned to its right by same-page parser geometry.

The result is written to `execution/results/reproduction.json`; the actual local invocation updates `execution/run.log`, `characterization.json`, and `arm_manifest.json`. Status remains partial and score remains null. The runner never writes `trace/trace.jsonl`.

### Important extraction limits

- A parser text line is not necessarily a complete formula or a display equation. Inline math may be missed; prose can still produce false candidates. Candidate count is not comparable to the task's 12-equation target until human review.
- Multi-line formulas are not joined automatically. Superscripts, subscripts, fractions, matrices, alignment, and glyphs may be flattened, omitted, or misordered by text extraction.
- Image-only and non-text blocks are recorded but not OCR processed. No extracted text does not prove an equation is absent.
- Printed folio numbers are not visually verified; PDF page labels are stored separately.
- The symbol list is a lexical candidate inventory, not a complete mathematical symbol parser. Every meaning stays explicitly unknown.
- IDs depend on the exact PDF bytes, PyMuPDF version, and parser block sequence.

## Offline synthetic tests

Tests use only synthetic text, geometry, and candidate dictionaries. They contain no paper, hidden answer, or expected paper formula. They do not invoke a PDF parser or produce a reproduction result.

```powershell
$env:PYTHONDONTWRITEBYTECODE="1"
python -u -B tests/test_reproduce.py
```

## Manifest status

`arm_manifest.json` is a transparent local inventory using a local schema label. The repository documents/tooling inspected here do not provide a platform ARM schema or a genuine native trace specification for this benchmark artifact set. Native compatibility is unverified.
