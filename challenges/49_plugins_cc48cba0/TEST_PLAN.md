# Test plan and evidence checklist

## A. Local reference utility tests — available now

Run from the package directory:

```powershell
$env:PYTHONDONTWRITEBYTECODE = '1'; python -u -B -m unittest discover -s tests -v
```

The automated tests use only synthetic, temporary CSV rows. They cover the standalone validator's expected behavior, not client compatibility or research validity.

| Case | Expected check |
| --- | --- |
| Complete pending and verified records | Counts and clean report are correct |
| Required header missing, duplicate header, unexpected header | Header issue codes are returned; row parsing does not proceed |
| Missing required value, invalid status, verified row without verification note | Correct row/column issue codes are returned |
| Duplicate record ID, extra fields, empty data file | Corresponding issue is reported |
| Malformed CSV and missing input path | Safe parse/read issue; no cell values in report |
| CLI JSON output and exit status | Valid input exits 0; issues exit 1 |
| Explicit report path | Writes JSON without modifying input; refuses same input/output path |

These tests do not create a sample file in the package and do not assert that a `verified` claim is true.

## B. Adapter contract tests — blocked on official protocol

After the official protocol and compatibility list are obtained, first map each protocol requirement in `ADAPTER_CONTRACT.md`; do not begin by guessing an API. Then add tests for:

1. Package/manifest validation against the official format and the selected supported client version.
2. Installation, enablement, discoverability and user-visible invocation in a clean local client profile.
3. User-consented selection of exactly one ledger and correct handoff to the validator.
4. Correct rendering of clean and issue-bearing reports; cancellation and errors are recoverable.
5. No accidental input modification, source overwrite, content leakage to logs, or unapproved data transfer.
6. Repeatability with at least two independently prepared, permission-cleared sanitized fixtures, with expected results checked against the source by a person.
7. Uninstall/disable behavior and documented recovery from unsupported client versions.

Record client version, OS, protocol revision, setup steps, test date, observed behavior and any limitations. Until those steps pass, adapter status remains **UNVERIFIED**.

## C. Actual-use evidence — user action required

A successful synthetic test is not actual research use. Before claiming use or benefit, the user must:

- Select a real step in their own research and document the existing/manual workflow and specific failure or cost it addresses.
- Prepare a genuinely shareable sanitized sample and independently checked expected result; do not include confidential source text or identifying material without authorization.
- Install and run the plugin through the actual supported desktop-client entry point, not just the Python CLI.
- Apply its output to a real next research step and preserve a privacy-safe artifact proving where the output was used.
- Compare old and new workflows, including setup, correction and review effort; report measurements only if actually recorded and do not claim improvement if results do not support it.
- Keep actual-use evidence separate from synthetic test output. Record the client version and actual run date only when the user performs the run.

No such sample, client run, personal research artifact or benefit measurement is present in this scaffold. The challenge guide assigns zero for the “actual use and research benefit” portion when there is only a demonstration and no evidence of the participant's own research use.
