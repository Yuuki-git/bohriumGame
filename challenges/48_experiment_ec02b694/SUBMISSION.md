# Submission — Bounded Experimental Plan Skill

## Good task

Experimental parameter choices often trade response quality against cost, time, throughput, equipment/material limits, and safety constraints. A recommendation is only useful when its evidence, finite feasible domain, response definition, resource assumptions, arithmetic, and decision path can be checked. This Skill turns actual case inputs into a falsifiable, bounded plan or an explicit partial/blocked result instead of filling evidence gaps with customary values.

## Good work

Load `SKILL.md` as the Skill instructions. At runtime, recursively inspect every file under `/input`, read `/input/case.json` and `/input/task.md`, inspect the actual scientific sources and organizer planning contracts, and parse the complete `output_contract`. Preserve `case_id` exactly. Keep working notes under `/app/work`; save a contract-valid honest partial and final actual result to `/app/output/result.json` only when permitted by the full live contract. Do not use network access or prepared answers.

For each live case the workflow requires three version labels (`v1`–`v3`), but generates a candidate only when the actual evidence/contracts support a meaningful distinct option; otherwise the slot is explicitly `not_generated` and the case status is downgraded. It separates scientific `SOURCE_FACT`s, prospective `ORGANIZER_PLANNING_CONTRACT`s, assumptions, human approvals, and unknowns; enumerates finite sourced domains; specifies controls and stepwise gates; shows cost, person-time, elapsed-time, dependencies, and units; and validates contract shape and ledger arithmetic. Organizer planning terms are not claims of real inventory, vendor quotes, bookings, or approvals. The Skill does not perform experiments or claim measured responses.

The reusable blank ledger is `templates/plan_ledger_template.json`; `templates/ledger_field_guide.json` describes its structure. `scripts/validate_plan_ledger.py` performs local structural, finite-domain, evidence-reference, cost, and time-dependency checks; it does not validate scientific truth, source authenticity/applicability, safety, ethics, or actual resource availability. Run the synthetic-only tests from this directory with `PYTHONDONTWRITEBYTECODE=1 python -u -B tests/test_validator.py`.

## Good effect

No official case inputs, scientific source files, organizer contracts, output contract, platform evaluator, baseline comparison, runtime trace, or experimental results were available in the local authoring workspace. Thus no official case plan, benchmark/quality/efficiency gain, score, or real-world effect is claimed. Tests are synthetic structure/arithmetic checks, not official cases or prepared answers. The public guide's 16 scored subcriteria and 100-point category totals are preserved in `public_rubric.json`; available guide/meta do not expose numeric hard-threshold values, so none are guessed or claimed as verified. No GitHub URL or authorization to publish was provided; `GITHUB_URL.txt` is intentionally omitted.
