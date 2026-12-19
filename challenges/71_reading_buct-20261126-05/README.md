# Local translation reproduction package

This package is a local, deterministic reproduction for challenge `buct-20261126-05`. It is a non-Skill benchmark deliverable, not an official ARM submission, official runtime case, judged answer, or score. The source sentence was taken only from the supplied local `_guides/buct-20261126-05/guide.md` and `meta.json`; no web, citations, or external sources were used.

## Source and clearly labeled local draft

Source sentence:

> Samples were lyophilized for 48 h and then redissolved in 0.1 M PBS (pH 7.4). Spectra were acquired on a Bruker Avance III 600 MHz spectrometer at 298 K, with 64 scans per sample.

**Local Chinese draft answer (grounded only in that supplied sentence; not officially judged or scored):**

> 样品被冻干 48 h，随后被重新溶解于 0.1 M PBS（pH 7.4）中。光谱在 298 K 下使用 Bruker Avance III 600 MHz 光谱仪进行采集；每个样品均进行 64 次扫描。

The draft retains the two sample-preparation actions in order, all stated quantities and conditions, the instrument name and frequency, and 64 scans for each sample. The sample operations use explicit Chinese passive markers (`被`); the spectra clause remains impersonal and does not introduce a human actor. No additional experimental step is included.

## Local helper and validation

`src/reproduce.py` contains the fixed supplied source sentence and local draft. Running it performs a deterministic, offline checklist and can write the local result, characterization, and run log beneath this package only:

```text
PYTHONDONTWRITEBYTECODE=1 python -u -B src/reproduce.py --write-results
```

The validator is not an LLM or a full Chinese semantic judge. It splits the draft into clauses, recognizes documented Chinese/English term variants and normalized quantity forms, checks that each number is near its associated procedure or measurement, checks operation order, verifies the passive/agentless constructions, and scans a finite list of common extra-procedure and human-agent markers. The finite marker list cannot prove the absence of every possible unsupported addition; the authored sentence is also reviewed directly against the supplied English sentence. The result describes only this local checklist, not benchmark scoring.

Offline tests use only in-memory text fixtures—no external data or dependencies:

```text
PYTHONDONTWRITEBYTECODE=1 python -u -B tests/test_reproduce.py
```

The tests include alternative Chinese wording and spacing, as well as mutations for missing or changed quantities, wrong sequence, added agents, and selected unsupported procedures. Validate CLI help with:

```text
PYTHONDONTWRITEBYTECODE=1 python -u -B src/reproduce.py --help
```

## Artifact and trace status

Repository-local neighboring packages provide conventions for clearly labeling local artifacts, but the inspected conventions do not define an official ARM manifest schema or native trace format for this task. `arm_manifest.json` therefore identifies itself as a local, unverified manifest. The metadata lists `trace/trace.jsonl`, but no genuine native trace is available; that file is intentionally not fabricated. `trace/README.md` documents its absence. No official runtime case was run, and no score or judgment is claimed.
