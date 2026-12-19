# BUCT-07 local Methods evidence validator

This is an offline, non-Skill support package for `buct-20261126-07`. It does not write a Methods paragraph. Its validator checks that each supplied Methods claim is individually mapped to an exact, direct span from an eligible source and reports independent completeness states for design, statistics, and ethics.

## Source boundary and current blocker

The only task material available here was read in full from:

- `../../_guides/buct-20261126-07/guide.md`
- `../../_guides/buct-20261126-07/meta.json`

The guide asks for experimental design, statistical methods, and an ethics statement based on a result description, and mentions 3 comparator groups, 2 statistical tests, and sample size 120. Those are prompt-level descriptors, not a supplied study result/source description or methods facts. No source/result text, actual group allocation, endpoints, named tests, analysis plan, ethics/consent status, official `case_id`, full `output_contract`, official ARM schema, or native trace schema was supplied. The package therefore starts blocked and contains no scientific Methods sentences, source evidence, or result data.

The metadata lists expected artifacts (`arm_manifest.json`, `README.md`, `src/reproduce.py`, `execution/run.log`, `execution/results/`, `characterization.json`, `trace/trace.jsonl`), but it does not supply the official ARM manifest/schema or native trace contract. This local `local_manifest.json` and `characterization.json` record the blocker; they are not represented as native ARM artifacts. No `arm_manifest.json` or `trace.jsonl` is fabricated.

## Use when actual sources are supplied

1. Copy `templates/methods_input.template.json` to a working input JSON.
2. Paste complete source texts verbatim into `sources`, assigning a stable `source_id` and an honest `source_kind` (`protocol_record`, `methods_record`, `analysis_plan`, `ethics_record`, `sample_count_only`, `results_only`, or `unknown`). Do not relabel results as methods/protocol evidence.
3. Add one claim object per Methods sentence / atomic field assertion. Use a required `section` and `field`; leave missing facts out or mark the statement `TODO`.
4. For each claim, add one or more evidence pointers with the source ID, exact quote, 0-based Python character offsets (`start`, inclusive; `end`, exclusive), and `relation: "direct"`. Offsets and quote must match the verbatim source exactly. The claim-to-quote semantic match still requires human verification; exact substring validation is not semantic proof.
5. Preserve any later-provided `case_id` and full `output_contract` exactly in the input. The validator passes those identity values through unchanged and does not invent either.

Run the validator from the package root:

```text
PYTHONDONTWRITEBYTECODE=1 python -u -B validate_methods.py --input templates/methods_input.template.json
```

It prints a JSON report. A valid but incomplete/TODO input exits 0 and reports `BLOCKED` or `PARTIAL`; malformed schemas or evidence violations exit 2. Use `--output PATH` to save a report if useful. The validator writes no Methods prose.

Run the synthetic test suite:

```text
PYTHONDONTWRITEBYTECODE=1 python -u -B tests/test_validate_methods.py
```

## Completeness fields

- **Design:** study design; setting; population/eligibility; sampling/allocation; groups/procedures; outcomes/measurement; target sample size; sample-size basis.
- **Statistics:** analysis population; named tests and comparisons; descriptive statistics; assumptions/model handling; alpha/multiplicity; missing-data handling; software/version.
- **Ethics:** review determination; reviewing body/reference; consent/waiver; participant protections.

A missing fact remains TODO/missing; the validator does not substitute conventional methods, typical thresholds, or assumed ethical approvals. A count-only source can support only the target sample-size field. Any `results_only` source is ineligible for every Methods field, including sample size. Thus group counts, a number of tests, or `n=120` in a result description cannot establish study design, identify tests, or support an ethics declaration.

`COMPLETE` means only that all configured fields in that section have at least one structurally valid, direct evidence mapping and no section validation errors. It is not scientific, statistical, ethical, or semantic approval.
