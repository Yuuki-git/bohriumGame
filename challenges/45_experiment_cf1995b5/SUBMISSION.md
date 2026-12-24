# Submission — Experimental Plan Skill

## Good task

Research goals often arrive as narrative requests, while planning needs an explicit falsifiable contrast, measurable variables, matched controls, feasible resource and timing arithmetic, and predefined failure handling. This Skill standardizes that planning/revision path and leaves evidence gaps visible instead of filling them with generic protocols.

## Good work

Load `SKILL.md` as the Skill instructions. At runtime, run `scripts/intake_experiment_case.py` to hash and inventory every file under `/input`, partition scientific sources from prospective organizer planning contracts, parse the full `output_contract`, preserve `case_id` exactly, and write an honest early partial checkpoint. Work in `/app/work`; write only contract-valid actual results to `/app/output/result.json`. A blank reusable ledger is provided in `plan_ledger_template.json`; `validate_plan_ledger.py` validates that ledger's structure, finite parameter membership, references, arithmetic, and dependencies, while `scripts/audit_plan_result.py --strict` audits final `result.json` contract fidelity, zero placeholder leaks, source immutability, status coherence, and epistemic boundaries. Neither verifies scientific truth or approvals. For local synthetic checks run:

```text
PYTHONDONTWRITEBYTECODE=1 python -u -B tests/test_validator.py
PYTHONDONTWRITEBYTECODE=1 python -u -B tests/test_plan_toolkit.py
```

The scientific sources supplied with each live case are facts only to the extent their inspected passages support them. Organizer resource, price, booking, and capacity terms are prospective planning contracts, not proof of real stock, vendor quotations, reservations, or authorization. Assumptions and human approvals stay explicitly distinct. Three version slots are produced from the live case only where evidence supports three meaningful candidates; unsupported slots remain `not_generated`. The Skill does not perform experiments or claim measured responses.

## Good effect

No official case inputs, scientific source files, organizer contracts, evaluator output, baseline comparison, runtime trace, or experiment results were present in the local working environment at authoring time. Therefore no official plan, benchmark result, quality/efficiency gain, or score is claimed. The included tests use synthetic arithmetic/structure fixtures only and are not official test cases or prepared answers. The public guide's 16 scored subcriteria are reproduced unchanged. The guide and metadata available in this authoring environment do not expose separate hard-threshold values, so none were guessed, altered, or claimed as verified.

## Files and limitations

This package contains the Skill, a blank ledger template, the unchanged public point rubric, `validate_plan_ledger.py`, runtime intake/audit scripts (`scripts/intake_experiment_case.py`, `scripts/audit_plan_result.py`), and synthetic-only regression tests. Runtime `/input` and `/app/output` are unavailable in this local authoring environment, so official runtime cases were not exercised here.
