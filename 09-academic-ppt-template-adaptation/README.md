# Academic PPT Template Adaptation Skill

**Package version:** 0.1.5 (local authoring snapshot, 2026-12-15)
**Package contents:** `SKILL.md` and `pptx_audit.py`
**Source basis:** [`../_requirements/09-academic-ppt-template-adaptation/requirements.md`](../_requirements/09-academic-ppt-template-adaptation/requirements.md) (challenge `ppt-710fbc72`) and its frozen-task/Harbor requirements. The official guide URL is recorded there; no case-specific source, template, starting deck, benchmark answer, or score is bundled here.

## Install

Install the entire directory as the skill directory named `weekly-skill` so the runtime can discover `SKILL.md` and the adjacent audit utility. In Harbor, the evaluator installs it at `/skills/weekly-skill`; do not alter that install path from a running task. For another compatible local skill host, use that host's skill-install flow and preserve the directory structure. No symlinks are needed. Do not copy challenge answers, hidden tests, or binary files into this package.

No case has been executed as part of authoring this package. It does not contain a prepared answer or a sample PPTX/PDF.

## Runtime dependencies and provenance

- **Structural audit utility:** Python 3.10 or newer; standard library only (`zipfile`, `xml.etree`, `hashlib`, `json`, and `pathlib`). No `pip install` is required for `pptx_audit.py`.
- **Editing and export:** The skill requires a real PowerPoint-compatible editing path and a real renderer for PDF/PNG export. Use whichever Office/LibreOffice automation is actually available in the task runtime. Probe the executable and version before use, and record the result. This package does not bundle or assert the presence of Microsoft PowerPoint, LibreOffice, fonts, Poppler, or any third-party PPTX library.
- **Optional editing library:** `python-pptx` may be used only if installed and if a staging round-trip is shown to preserve the required master/layout/placeholder/notes/chart relationships. Its version must be read from the runtime and recorded. It is not a dependency of the bundled audit utility and is not installed by this package.
- **Optional PDF checks:** `pdftoppm`, `pdfinfo`, and `pdffonts` may be used if actually available; otherwise render and inspect with the verified Office-compatible application and record which checks could not be performed.

Do not silently install software or claim compatibility based on this README. If the case requires an unavailable editor, renderer, or font, report the verified limitation in the task result rather than fabricating the tool state or falling back to a generic deck.

## Minimal invocation example

This is an illustrative utility invocation only. The filenames are placeholders and do not represent a real challenge case or answer. In Harbor, read the actual case/task first and replace them with paths from that input bundle.

```text
python /skills/weekly-skill/pptx_audit.py /input/example-template.pptx /input/example-starting-deck.pptx --out /app/work/example-audit.json
```

The JSON report is structural evidence (masters/layouts/placeholders, slide order, geometry, theme/font hints, chart/image links, notes presence, and hashes). It does **not** assess science, render slides, catch visual text clipping, or certify export parity. Follow the per-slide render-and-inspect workflow in `SKILL.md`. The utility refuses any existing `--out` path, including one that resolves to or identifies the same file as an input; choose a new output path rather than overwriting an existing report or source.

## Version and change record

- **0.1.5 — 2026-12-15:** Make `pptx_audit.py --out` refuse existing paths; make deck-base editing conditional, trace content dispositions at useful granularity, and use hashes diagnostically rather than as an exhaustive checklist. Improve the hypothetical example and add early checkpoint guidance. No result schema or deliverable change.
- **0.1.4 — 2026-12-15:** Added an auditable disposition record for meaningful starting-deck objects and before/after hashes for relevant master/layout/theme package parts, with explicit limits on what hashes establish and a distinction between task-grounded changes and unexplained drift. No result schema or new artifact requirement added.
- **0.1.3 — 2026-12-15:** Clarified the distinction between the live JSON contract and required physical deliverables, resolved fallback artifact naming/location guidance, and expanded the hypothetical example categories without defining a fixed schema or claiming execution. No case assets or case outputs included.
- **0.1.2 — 2026-12-15:** Rewrote the workflow as six ordered execution phases; made the starting-deck/template conflict decision explicit; consolidated repeated delivery and verification rules; removed the schematic case/output-schema example to avoid implying a fixed contract. No case assets or case outputs included.
- **0.1.1 — 2026-12-14:** Reorganized the workflow around the live case contract; clarified honest partial handling, per-slide rendering/inspection, and version/deviation records; removed a non-source-based global font-size threshold. No case assets or case outputs included.
- **0.1.0 — 2026-12-13:** Initial package containing the operational Harbor workflow and read-only OOXML audit helper. No source case assets or case outputs included.
