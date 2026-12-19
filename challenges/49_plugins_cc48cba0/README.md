# Evidence Ledger — local reference scaffold

## Status: not an installable plugin

This directory is a text-based developer scaffold for the desktop-plugin challenge. It is **not** a Bohrium/Science Space plugin, extension, Skill, Agent, or installable package. No client manifest, entry point, SDK use, or compatibility claim is supplied. The only executable is a standalone Python validator for a researcher-curated CSV; it does not connect to or run inside the desktop client.

The desktop-plugin adapter is **UNVERIFIED / NOT IMPLEMENTED**. The challenge guide requires development against the desktop client's plugin protocol and compatibility list. Those resources are linked in the guide but are not present in this package, and this scaffold has not fetched network material or guessed a client version, API, plugin format, or invocation mechanism. See [ADAPTER_CONTRACT.md](ADAPTER_CONTRACT.md).

## What the reference utility does

`src/evidence_ledger.py` checks the structure and completeness of a manually prepared evidence ledger. It reports row numbers, column names and issue codes, not research-cell contents. It does not read the cited sources, establish that a claim is true, extract quotations or values, normalize units, or verify a citation. A `verified` status is only a curator-entered assertion; the utility cannot independently verify it.

The CSV header template is at `templates/evidence-ledger-template.csv`. It contains no sample research records. A passing synthetic test is only a software test, not a sanitized research sample, plugin demonstration, or evidence of research use.

## Local setup and run

Requirements: Python 3.10 or later; standard library only. No installation step is needed for the reference utility.

From this directory, validate a CSV you prepared yourself:

```powershell
$env:PYTHONDONTWRITEBYTECODE = '1'; python -u -B src/evidence_ledger.py validate PATH_TO_YOUR_LEDGER.csv
```

The JSON report is printed to standard output. Exit status is `0` for no structural issues, `1` when issues are reported, and `2` when the requested report cannot be written or would overwrite the input. To save a report explicitly:

```powershell
$env:PYTHONDONTWRITEBYTECODE = '1'; python -u -B src/evidence_ledger.py validate PATH_TO_YOUR_LEDGER.csv --json-out PATH_TO_REPORT.json
```

The input file is never modified. Keep source material and reports in a location appropriate to your data-handling rules. Review each issue and verify claims, locators, quotations and units against the original material yourself.

## Local tests

Run the standard-library tests from this directory:

```powershell
$env:PYTHONDONTWRITEBYTECODE = '1'; python -u -B -m unittest discover -s tests -v
```

Tests build temporary synthetic CSV rows in a temporary directory. They do not use a real or sanitized research sample, a desktop client, a plugin adapter, or a client run. See [TEST_PLAN.md](TEST_PLAN.md) for the required integration and real-use steps still outstanding.

## Required next actions before calling this a plugin or submitting

1. Obtain the official desktop-plugin development guide, compatibility list, and (if applicable) agent-readable development package from the challenge resources. Keep a local copy and record its source and revision/date. Do not infer APIs from examples for another product or version.
2. Record the exact desktop client version and operating system on which you will test. Confirm a supported plugin entry point, manifest/package format, permissions, task context, input-selection mechanism, output mechanism, and logging/error behavior from the official local protocol.
3. Map those verified requirements into `ADAPTER_CONTRACT.md`; then implement the adapter using only confirmed interfaces. Until this is done, do not install or present this reference utility as a plugin.
4. Choose and describe your own research workflow and the specific bottleneck it addresses. Supply a genuinely shareable, sanitized example only after checking consent, confidentiality and data policy; independently calculate expected output for it.
5. Install and enable the resulting package in the specified desktop client. Run the sanitized sample through the actual client entry point, save the client version, run steps and reviewable output, and independently check output against source material.
6. Use it in your own research before claiming research benefit. Preserve truthful, privacy-safe evidence of which research step used the output and compare the old and new workflow, including preparation and review time/cost. Do not estimate or invent a benefit when it was not measured.
7. Add the real sanitized sample and the user's own actual-use artifact/log only if safe and permitted, then update this README with factual setup and run instructions. The challenge asks for a plugin package, a shareable sanitized sample plus actual research output, and a README.

## Evidence and submission limitations

At scaffold completion, there is **no actual plugin package, no real sanitized sample, no real client installation/run, and no user-research artifact or measured benefit** in this directory. Therefore it is not submission-ready. The challenge guide states that a demonstration/test sample without evidence of personal research use earns zero for the “actual use and research benefit” dimension (40 points total, with actual use and actual improvement each worth 20). Do not represent this scaffold or its synthetic unit tests as satisfying that requirement.

No source reuse is claimed. No commit, push, archive, or challenge submission has been made.
