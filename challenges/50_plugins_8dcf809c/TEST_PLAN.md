# Test plan and evidence status

> This is a custom-plugin challenge, not a Skill task. The local reference comparator has a small, meaningful synthetic unit suite. There is no host adapter or official protocol implementation to preflight; do not report these unit tests as plugin, desktop-client, collaboration, or research tests.

## Current verification record

| Layer | Status | What the evidence means |
| --- | --- | --- |
| Reference-core synthetic unit tests | **Passed: 11 tests** with Python 3.10.8. | Exercises only pure in-memory comparison and input validation in `reference/compare_reviews.py`. All fixture identifiers/data are synthetic. |
| Official protocol/compatibility review | **Not run / blocked.** | Official documents and verified compatibility target were not available locally. |
| Host adapter or manifest/package tests | **Not applicable / not implemented.** | No adapter, manifest, installer, or plugin archive exists. |
| Desktop-client install, enable, local-task invocation, and replay | **Not run.** | No client version/protocol has been verified and this scaffold is not installable. |
| Real collaborator run and collaboration artifact | **Not run / unavailable.** | No real collaborator or actual research/collaboration result was provided. |
| Actual benefit / cost comparison | **Not measured.** | No baseline or assisted real-task observations exist. No benefit claim is made. |
| Challenge submission ZIP or presentation | **Not created / not submitted.** | The challenge-required package/evidence are incomplete. |

### Local unit-test execution

Command (run from this directory):

```sh
PYTHONDONTWRITEBYTECODE=1 python -u -B tests/test_reference_merge.py
```

Observed result: **Ran 11 tests in 0.007s; OK** on Python 3.10.8. The one initial invocation failed because the script could not import the sibling `reference` directory; the test runner was corrected to add the package root to its import path, and this recorded run is the successful rerun. This remains unit-test evidence only and does not establish any host/client validation.

### Synthetic test coverage

The test suite is intended to check:

- agreement, disagreement, one-sided missing review, and both reviewers missing a record;
- canonical output ordering and that input objects are not modified;
- invalid reviewer counts/duplicate aliases, malformed fields, duplicate or unknown record IDs, unsupported decisions, and malformed rationales.

No fixture is a study record, scientific sample, collaborator annotation, or observed workflow.

## Future validation plan

| Gate | Procedure | Pass evidence required |
| --- | --- | --- |
| Protocol mapping | Read the official plugin guide and compatibility list; record revisions, APIs, supported versions, package/runtime rules; map each adapter interaction to a documented source. | Reviewed compatibility matrix and explicit API mapping; no guessed fields or entry points. |
| Core/adapter integration | Test correct serialization, error propagation, provenance, permissions, and output mapping for the declared client version. | Reproducible automated tests against documented host contracts; no silent coercion or loss of reviewer decisions. |
| Package checks | Build using only the official package procedure; inspect included files/dependencies and verify checksums if appropriate. | Installable output in official format, with no unreviewed/sample personal data. |
| Desktop task | Install and enable in the named client version, create a fresh local task, invoke through the documented entry point, replay the approved sanitized sample, and inspect the result. | Exact client build/version, operator/date, steps, logs/screenshots or equivalent consented evidence, expected output. |
| Reliability | Repeat with a second eligible dataset and at least one revision; verify stable IDs, completeness, deterministic output, preserved independent contributions, and human-owned disposition. | Test records and output checked against the source manifest; disagreements never auto-resolved. |
| Actual collaborator use | Invite at least one actual collaborator to complete their own step on an authorized real research task. Keep provenance and obtain consent for any retained evidence. | Real annotation, revision, or co-produced artifact that can be checked; shareable copy jointly reviewed after redaction. |
| Net benefit | Record the prior and assisted process with the same units and comparable task scope. Include setup, preparation, review, reconciliation, verification, and maintenance. | Raw observation method and calculations; report no benefit if net time/quality improvement is not supported. |
| Challenge delivery | Include actual package, sanitized replay sample, actual collaboration evidence, and README with verified client version, dependencies, install/call instructions, handoff, replay, and output location. | Participant has independently checked deliverables and personally submitted the required ZIP and prepared for the route. |

Do not fill missing gates with synthetic tests, plausible screenshots, imagined protocol facts, or simulated contributor records. The challenge guide assigns 0 to the combined real-use/research-benefit dimension when collaboration is simulated.
