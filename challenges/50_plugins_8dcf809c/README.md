# Research collaboration plugin: review handoff scaffold (`challenge-8dcf809c`)

> **Status: documentation and local-reference scaffold only.** There is no Science Space host adapter, plugin entry point, manifest, installer, or installation archive here. The official plugin protocol and compatibility list have not been obtained or verified against a desktop-client version. This directory is **not installable, not a runnable Science Space plugin, and not submission-ready**.
>
> No actual collaborator, authorized research task, research sample, collaboration output, desktop-client run, or measured benefit was available for this work. Nothing in this package is evidence of a real collaboration or a score. The unit tests use only synthetic in-memory records.

## Proposed workflow (design hypothesis, not an observed user need)

The local reference component illustrates one possible handoff: two people independently record `include`, `exclude`, or `uncertain` decisions against the same stable record IDs; a comparison lists agreements, disagreements, and missing decisions without choosing a final outcome. This is only a protocol-neutral design hypothesis inspired by the challenge guide's literature-screening example. It is not a supplied research sample, evidence of a real lab problem, or a claim that this workflow benefits a user. It does not include a literature database, abstracts, a shared service, authentication, persistence, or a Science Space integration.

## What is in this directory

- `ADAPTER_CONTRACT.md` — proposed host-neutral core input/output behavior, host boundary, safety constraints, and gates before implementing an adapter. It is not an official host API contract.
- `reference/compare_reviews.py` — pure local reference comparator. It accepts a Python mapping in memory and returns a new mapping; it performs no file, network, client, or persistence operations.
- `tests/test_reference_merge.py` — synthetic unit tests for the reference comparator only.
- `TEST_PLAN.md` — exact test scope, observed local-test status, and blocked integration/evidence gates.
- `templates/change-handoff.template.json` — blank, human-oriented handoff form; not a plugin input schema.
- `templates/review-session.template.md` — blank session/provenance form.
- `templates/conflict-reconciliation.template.md` — blank human reconciliation form.
- `templates/actual-use-evidence.template.md` — blank future-use and cost-comparison form.

No sanitized research sample or actual collaboration artifact is included. Blank forms and synthetic unit-test fixtures must not be represented as one.

## Current compatibility and use

| Item | Current state |
| --- | --- |
| Science Space client version | Not verified; no version is claimed. |
| Official plugin protocol / compatibility list | Not reviewed locally; adapter unverified and not implemented. |
| Plugin entry point, manifest, installation, invocation | Unknown; do not infer or attempt installation from this scaffold. |
| Runtime/dependencies for a host plugin | Unknown. The reference comparator and tests use only Python standard-library modules, but this does not establish a supported client runtime. |
| Desktop task execution | Not run. |
| Collaborator use and real research output | Not available / not run. |
| Benefit or time saved | Not measured; no benefit claim is made. |
| Installable archive / submission ZIP | Not created. |

There is currently no supported install or invocation procedure to provide. The challenge requires using the official custom-plugin guide and compatibility list, a supported desktop-client version, a local task, and a README with the **measured** client version, dependencies, installation and call instructions. Those facts must come from official documentation and an actual run; do not fill them in by guessing.

## Run the local synthetic unit tests

From this directory, run:

```sh
PYTHONDONTWRITEBYTECODE=1 python -u -B tests/test_reference_merge.py
```

Observed locally on Python 3.10.8: **11 tests passed**. These tests validate only the protocol-neutral reference comparator's deterministic comparison and input validation. They do **not** test a host adapter, plugin package, installer, desktop client, sample replay, collaborator workflow, privacy approval, or research benefit. See `TEST_PLAN.md` for the command/result and blocked gates. No test fixture is real research material.

## Work still required from the participant

This scaffold cannot complete the challenge's required real use or benefit evidence. The participant must:

1. **Obtain and review the official materials.** Use the challenge's [custom-plugin guide](https://dptechnology.feishu.cn/docx/PlgCdRNJmo4DnQxexiUcPVXjnrf), [protocol and compatibility list](https://dptechnology.feishu.cn/docx/I8dzdibpMoXbxnx4TMMcJBp9n9f), and, if useful, the [Agent-readable development Skill package](https://dptechnology.feishu.cn/drive/folder/RyACfk27Ul20F3dk6GccKmbQnAh). Record the document revisions/dates, supported client version, supported local-task entry point, package format, and required runtime/dependencies. Do not claim compatibility until these are mapped and verified.
2. **Choose an actual collaboration problem.** With a real research collaborator, identify the task and each person's step, where the existing handoff fails, what the group already uses (files, shared services, scripts, or Skills), and what evidence would show a worthwhile improvement. Obtain authorization for the materials and evidence before collecting or sharing them.
3. **Implement and verify the adapter.** Map the host-neutral behavior in `ADAPTER_CONTRACT.md` only to documented supported APIs. Add the official manifest/entry point and package format; test the adapter and package against the documented compatibility target. Keep this directory's local comparator separate from host compatibility claims.
4. **Run the real workflow.** In the verified desktop-client version, install and enable the resulting package using the official procedure, create a local task, and call it from the documented entry point. Have at least one actual collaborator complete their own step in an authorized real research task. Preserve the real inputs/outputs and provenance only as allowed; obtain consent, redact the shareable evidence, and have both people review the sanitized copy.
5. **Measure actual improvement.** Record the prior and assisted process using a comparable task and explicit units. Count setup, preparation, review, reconciliation, verification, and maintenance costs on both sides. Report only observed changes; if net benefit is absent or uncertain, say so.
6. **Prepare the challenge delivery.** Include the actual plugin installation package and runtime files, a permitted sanitized replay sample, real collaborator annotations/revision records/shared output, and a README with the measured client version, dependencies, install/call steps, handoff instructions, sample replay, and output location. Attribute reused work and state changes. The participant must personally submit the required ZIP from their own account and attend the required route/presentation.

The four blank forms under `templates/` are optional record-keeping aids, not evidence and not host API schemas. Complete them only from an actual authorized event. Never invent a collaborator, identity, decision, timestamp, contribution, result, or metric. The challenge guide states that when the collaboration is simulated, the combined 40-point “real use and research benefit” dimension receives 0.

## Challenge requirements and current blockers

The guide calls for an installable plugin package, a shareable sanitized sample **and** actual collaborator-produced evidence, and a README documenting measured client version, dependencies, installation/call instructions, the handoff, sample replay, and result location. Reviewers assess research problem/value (30 points), plugin capability/reliability (30), and actual use/benefit (40). This scaffold does not meet those delivery requirements: the adapter/protocol/client compatibility are unverified, no real collaborator run or shareable research artifact exists, and no benefit has been measured. No ZIP was created, nothing was installed or submitted, and no score is asserted.
