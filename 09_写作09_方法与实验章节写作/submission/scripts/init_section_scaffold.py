#!/usr/bin/env python3
"""Stage 3: Initialize source-grounded 6-pillar Methods & Experiments draft scaffold."""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
from pathlib import Path
from typing import Any

from common import (
    atomic_write_json,
    get_param_display_meta,
    load_json,
    utc_now_iso,
)


def _format_val_str(val: Any) -> str:
    if isinstance(val, list):
        return ", ".join(str(x) for x in val)
    return str(val)


def build_scaffold(work_dir: Path) -> dict[str, Any]:
    """Create initial methods_experiments_draft.json pre-seeded with extracted facts, conflicts, and gaps."""
    work_dir = work_dir.resolve()
    manifest = load_json(work_dir / "manifest.json")
    extracted = load_json(work_dir / "extracted_facts.json")
    cg = load_json(work_dir / "conflicts_and_gaps.json")

    case_id = manifest["case_id"]
    domain = manifest["domain_profile"]
    lang = manifest["language"]
    is_zh = lang == "zh"

    facts: list[dict[str, Any]] = extracted.get("facts", [])
    reconciled: list[dict[str, Any]] = extracted.get("reconciled_parameters", [])
    conflicts: list[dict[str, Any]] = cg.get("conflicts", [])
    gaps: list[dict[str, Any]] = cg.get("missing_gaps", [])

    conflict_by_id = {c["conflict_id"]: c for c in conflicts}
    gap_by_slot = {g["slot"]: g for g in gaps}

    # 1. Build author_inquiry_items from all conflicts requiring confirmation + all missing gaps
    inquiry_items: list[dict[str, Any]] = []
    inq_idx = 0
    for conf in conflicts:
        if not conf.get("requires_author_confirmation", False):
            continue
        inq_idx += 1
        cid = conf["conflict_id"]
        inquiry_items.append({
            "inquiry_id": f"INQ_{inq_idx:03d}",
            "category": "cross_artifact_conflict",
            "linked_id": cid,
            "severity": conf["severity"],
            "description": conf["description"],
            "observed_evidence": "; ".join(
                f"{o['value']} ({o['locator']} [{o['authority_tier']}])" for o in conf["conflicting_observations"]
            ),
            "question_for_author": conf["question_for_author"],
            "placeholder_tag": f"[AUTHOR_CONFIRM: {cid} - confirm authoritative '{conf['canonical_key']}']",
        })

    for gap in gaps:
        inq_idx += 1
        gid = gap["gap_id"]
        inquiry_items.append({
            "inquiry_id": f"INQ_{inq_idx:03d}",
            "category": gap["category"],
            "linked_id": gid,
            "severity": gap["severity"],
            "description": gap["description"],
            "observed_evidence": "Not present in supplied input artifacts",
            "question_for_author": gap["question_for_author"],
            "placeholder_tag": gap["placeholder_tag"],
        })

    # 2. Build parameter_table from reconciled_parameters
    param_rows: list[dict[str, Any]] = []
    for idx, rparam in enumerate(reconciled, start=1):
        ckey = rparam["canonical_key"]
        name_disp, sym, def_unit = get_param_display_meta(ckey, "zh" if is_zh else "en")
        unit_val = rparam["unit"] if rparam["unit"] and rparam["unit"] != "-" else def_unit
        cid = rparam.get("conflict_id")
        conf_obj = conflict_by_id.get(cid) if cid else None
        status = "conflict_requires_confirm" if (conf_obj and conf_obj.get("requires_author_confirmation")) else "verified"
        note_str = ""
        if conf_obj:
            alts = [
                f"{o['value']} ({o['locator']})"
                for o in conf_obj["conflicting_observations"]
                if o["locator"] != rparam["source_locator"]
            ]
            if is_zh:
                note_str = f"运行优先级取值自 {rparam['source_locator']}；冲突记录 {cid}：{', '.join(alts)} [AUTHOR_CONFIRM: {cid}]"
            else:
                note_str = (
                    f"Runtime precedence winner from {rparam['source_locator']}; "
                    f"conflict {cid} vs {', '.join(alts)} [AUTHOR_CONFIRM: {cid}]"
                )

        param_rows.append({
            "param_id": f"P{idx:02d}",
            "canonical_key": ckey,
            "name": name_disp,
            "symbol": sym,
            "value": _format_val_str(rparam["value"]) if isinstance(rparam["value"], list) else rparam["value"],
            "unit": unit_val,
            "target_scope": rparam["target_scope"],
            "fact_id": rparam["winning_fact_id"],
            "source_locator": rparam["source_locator"],
            "conflict_id": cid or "",
            "notes": note_str,
            "status": status,
        })

    if not param_rows:
        param_rows.append({
            "param_id": "P01",
            "canonical_key": "primary_parameter",
            "name": "关键实验参数" if is_zh else "Primary experimental parameter",
            "symbol": "\\theta",
            "value": "[AUTHOR_CONFIRM: provide parameter value]",
            "unit": "-",
            "target_scope": "global",
            "fact_id": "",
            "source_locator": "[AUTHOR_CONFIRM: missing config/protocol parameter source]",
            "conflict_id": "",
            "notes": "",
            "status": "author_confirmation_required",
        })

    # 3. Extract hardware, software, seeds, CLI commands, and candidate pipeline steps
    hw_facts = [f for f in facts if f["fact_type"] in ("hardware", "instrument")]
    sw_facts = [f for f in facts if f["fact_type"] in ("software_version", "reagent")]
    cli_facts = [f for f in facts if f["fact_type"] == "cli_command"]
    ds_facts = [f for f in facts if f["fact_type"] == "dataset_stat"]
    pipe_facts = [f for f in facts if f["fact_type"] == "pipeline_symbol"]

    seed_param = next((r for r in reconciled if r["canonical_key"] == "random_seed"), None)
    rep_param = next((r for r in reconciled if r["canonical_key"] == "sample_size"), None)

    if seed_param:
        raw_seeds = seed_param["value"] if isinstance(seed_param["value"], list) else [seed_param["value"]]
        seed_status = "verified"
        seed_refs = [seed_param["source_locator"]]
    else:
        s_gap = gap_by_slot.get("random_seed")
        raw_seeds = [s_gap["placeholder_tag"] if s_gap else "[AUTHOR_CONFIRM: specify random seed]"]
        seed_status = "author_confirmation_required"
        seed_refs = ["[AUTHOR_CONFIRM: random_seed]"]

    if rep_param:
        rep_count: int | str = rep_param["value"]
        rep_refs = [rep_param["source_locator"]]
        rep_status = "verified" if seed_status == "verified" else "author_confirmation_required"
    else:
        r_gap = gap_by_slot.get("repeat_runs") or gap_by_slot.get("replicate_count")
        rep_count = r_gap["placeholder_tag"] if r_gap else "[AUTHOR_CONFIRM: specify repeat count]"
        rep_refs = ["[AUTHOR_CONFIRM: repeat_runs]"]
        rep_status = "author_confirmation_required"

    # Candidate method steps
    method_steps: list[dict[str, Any]] = []
    if pipe_facts:
        for idx, pf in enumerate(pipe_facts[:6], start=1):
            method_steps.append({
                "step_id": f"S{idx}",
                "order": idx,
                "title": str(pf["raw_key"]).replace("_", " ").title(),
                "inputs": f"Input artifacts/tensors passed to `{pf['raw_key']}` (refine from {pf['locator']})",
                "operation": f"{pf['value']} (grounded at {pf['locator']})",
                "outputs": f"Processed outputs from `{pf['raw_key']}`",
                "criterion_or_check": "Verify shape/convergence/quality check from source implementation",
                "equations_or_formulas": [],
                "source_refs": [pf["locator"]],
                "status": "verified",
            })
    else:
        first_src = facts[0]["locator"] if facts else "[AUTHOR_CONFIRM: method_source]"
        method_steps.append({
            "step_id": "S1",
            "order": 1,
            "title": "实验准备与核心流程" if is_zh else "Core Experimental / Algorithmic Procedure",
            "inputs": "待根据原始材料细化输入前驱体/原始数据" if is_zh else "Populate grounded inputs from source artifacts",
            "operation": "待根据原始材料展开具体步骤操作" if is_zh else "Populate step-by-step operations from source artifacts",
            "outputs": "待补充中间产物与最终输出" if is_zh else "Populate resulting intermediate/final outputs",
            "criterion_or_check": "待补充终点判据或收敛条件" if is_zh else "Populate stopping criterion or quality check",
            "equations_or_formulas": [],
            "source_refs": [first_src],
            "status": "verified" if facts else "author_confirmation_required",
        })

    # Compute / Instrument items
    env_items: list[dict[str, Any]] = []
    for hf in hw_facts:
        missing_m = hf.get("unit") == "missing_model"
        env_items.append({
            "category": hf["raw_key"],
            "specification": (
                f"{hf['value']} [AUTHOR_CONFIRM: 补充仪器具体型号与厂家]"
                if (missing_m and is_zh)
                else (f"{hf['value']} [AUTHOR_CONFIRM: specify exact model/manufacturer]" if missing_m else str(hf["value"]))
            ),
            "source_ref": hf["locator"],
            "status": "author_confirmation_required" if missing_m else "verified",
        })
    if not env_items:
        hw_gap = gap_by_slot.get("hardware_spec") or gap_by_slot.get("instrument_model")
        tag = hw_gap["placeholder_tag"] if hw_gap else "[AUTHOR_CONFIRM: hardware/instrument specification]"
        env_items.append({
            "category": "hardware_or_instrument",
            "specification": tag,
            "source_ref": tag,
            "status": "author_confirmation_required",
        })

    sw_items: list[dict[str, Any]] = []
    seen_sw: set[tuple[str, str]] = set()
    for sf in sw_facts:
        pair = (str(sf["raw_key"]), str(sf["value"]))
        if pair in seen_sw:
            continue
        seen_sw.add(pair)
        sw_items.append({
            "name": str(sf["raw_key"]),
            "version_or_grade": str(sf["value"]),
            "role": sf["target_scope"],
            "source_ref": sf["locator"],
            "status": "verified",
        })
    if not sw_items:
        sw_gap = gap_by_slot.get("software_version") or gap_by_slot.get("reagent_lot_or_grade")
        tag = sw_gap["placeholder_tag"] if sw_gap else "[AUTHOR_CONFIRM: software/reagent versions]"
        sw_items.append({
            "name": "runtime_or_reagent_spec",
            "version_or_grade": tag,
            "role": "environment",
            "source_ref": tag,
            "status": "author_confirmation_required",
        })

    # Datasets or Materials initial entry
    ds_ver_gap = gap_by_slot.get("dataset_version") or gap_by_slot.get("reagent_lot_or_grade")
    split_gap = gap_by_slot.get("split_protocol")
    ds_name_fact = next((f for f in ds_facts if f["canonical_key"] == "dataset_name"), None)
    split_cnt_fact = next((f for f in ds_facts if f["canonical_key"] == "split_counts"), None)
    split_ratio_param = next((r for r in reconciled if r["canonical_key"] == "split_ratio"), None)

    ds_refs = [f["locator"] for f in ds_facts]
    if split_ratio_param:
        ds_refs.append(split_ratio_param["source_locator"])

    datasets_or_materials = [
        {
            "item_id": "DM1",
            "name": str(ds_name_fact["value"]) if ds_name_fact else ("实验样品/数据集" if is_zh else "Primary Dataset / Experimental Material"),
            "version_or_lot": ds_ver_gap["placeholder_tag"] if ds_ver_gap else "[AUTHOR_CONFIRM: version or lot]",
            "scale_or_quantity": str(split_cnt_fact["value"]) if split_cnt_fact else "[AUTHOR_CONFIRM: total scale / sample quantity]",
            "preprocessing_or_preparation": "Populate grounded preprocessing/synthesis steps from source files",
            "splits_or_groups": (
                str(split_cnt_fact["value"])
                if split_cnt_fact
                else (str(split_ratio_param["value"]) if split_ratio_param else (split_gap["placeholder_tag"] if split_gap else "[AUTHOR_CONFIRM: splits or groups]"))
            ),
            "split_method_and_seed": (
                f"Seed(s): {_format_val_str(raw_seeds)}"
                if seed_status == "verified"
                else "[AUTHOR_CONFIRM: split randomization method & seed]"
            ),
            "subset_roles": (
                "训练集用于参数拟合，验证集用于超参数选择与早停，测试集严格隔离用于最终评估"
                if is_zh
                else "Training subset for parameter fitting; validation subset for model selection/early stopping; held-out test subset strictly isolated for final evaluation"
            ),
            "access_or_acquisition": ds_ver_gap["placeholder_tag"] if ds_ver_gap else "See repository / protocol source",
            "source_refs": ds_refs or ["[AUTHOR_CONFIRM: dataset/material source]"],
            "status": "author_confirmation_required" if (ds_ver_gap or split_gap) else "verified",
        }
    ]

    # Baselines & Controls initial entry
    bp_gap = gap_by_slot.get("baseline_budget_parity") or gap_by_slot.get("control_group_spec")
    table_rows = [f for f in facts if f["fact_type"] == "baseline_or_condition_row"]
    baselines: list[dict[str, Any]] = []
    if table_rows:
        for idx, tr in enumerate(table_rows[:6], start=1):
            baselines.append({
                "baseline_id": f"B{idx}",
                "name": str(tr["raw_key"]),
                "version_or_source": f"Recorded in {tr['locator']}",
                "budget_parity_status": "unverified_requires_confirm" if bp_gap else "matched_budget",
                "comparison_protocol": bp_gap["placeholder_tag"] if bp_gap else "Evaluated on identical held-out split",
                "evaluation_metrics": ["Populate exact metrics from source"],
                "statistical_aggregation": f"Across {rep_count} runs (mean ± SD)" if rep_status == "verified" else str(rep_count),
                "source_refs": [tr["locator"]],
                "status": "author_confirmation_required" if bp_gap else "verified",
            })
    else:
        baselines.append({
            "baseline_id": "B1",
            "name": "对照基线 / 参比组" if is_zh else "Reference Baseline / Control Group",
            "version_or_source": bp_gap["placeholder_tag"] if bp_gap else "[AUTHOR_CONFIRM: baseline source/version]",
            "budget_parity_status": "unverified_requires_confirm",
            "comparison_protocol": bp_gap["placeholder_tag"] if bp_gap else "[AUTHOR_CONFIRM: confirm equal tuning budget and split parity]",
            "evaluation_metrics": ["Primary metric (populate from source)"],
            "statistical_aggregation": str(rep_count),
            "source_refs": [bp_gap["placeholder_tag"] if bp_gap else "[AUTHOR_CONFIRM: baseline_source]"],
            "status": "author_confirmation_required",
        })

    # Reproducibility commands
    exec_cmds: list[dict[str, Any]] = []
    for cf in cli_facts:
        exec_cmds.append({
            "stage": "run_pipeline",
            "command_or_action": str(cf["value"]),
            "source_ref": cf["locator"],
            "status": "verified",
        })
    if not exec_cmds:
        py_files = [f["relative_path"] for f in manifest.get("files", []) if f["category"] == "code"]
        if py_files:
            exec_cmds.append({
                "stage": "train_and_evaluate",
                "command_or_action": f"python {py_files[0]} [AUTHOR_CONFIRM: confirm exact CLI flags / config override]",
                "source_ref": f"{py_files[0]}:1",
                "status": "author_confirmation_required",
            })
        else:
            exec_cmds.append({
                "stage": "execute_protocol",
                "command_or_action": "Follow ordered experimental steps S1..Sn under calibrated conditions",
                "source_ref": method_steps[0]["source_refs"][0],
                "status": method_steps[0]["status"],
            })

    draft = {
        "schema_version": "1.0.0",
        "case_id": case_id,
        "domain_profile": domain,
        "language": lang,
        "title": (
            str(manifest.get("case_metadata", {}).get("title") or "")
            or ("方法与实验设置" if is_zh else "Methods and Experimental Setup")
        ),
        "method_steps": method_steps,
        "experimental_setup": {
            "training_or_preparation_regime": {
                "regime_role": "train_or_prep",
                "data_or_sample_scope": "Training split / precursor synthesis batch (refine from source)",
                "procedure": "Populate exact optimization or synthesis procedure from extracted facts",
                "key_hyperparameters_or_conditions": "Align all numbers strictly with parameter_table",
                "isolation_guarantee": "No validation or held-out test samples participate in gradient updates or fitting",
                "source_refs": [param_rows[0]["source_locator"]],
                "status": "verified" if facts else "author_confirmation_required",
            },
            "validation_or_calibration_regime": {
                "regime_role": "validation_or_calibration",
                "data_or_sample_scope": "Validation split / instrument calibration standards",
                "procedure": "Checkpoint selection, hyperparameter tuning, or calibration curve verification",
                "key_hyperparameters_or_conditions": "Evaluated without gradient updates / non-destructive QC check",
                "isolation_guarantee": "Disjoint from training updates and strictly separated from final held-out test set",
                "source_refs": [param_rows[0]["source_locator"]],
                "status": "verified" if facts else "author_confirmation_required",
            },
            "testing_or_evaluation_regime": {
                "regime_role": "test_or_eval",
                "data_or_sample_scope": "Held-out test split / blind characterization replicates",
                "procedure": "Single final evaluation using validation-selected checkpoint or calibrated assay",
                "key_hyperparameters_or_conditions": f"Aggregated across repeats ({rep_count})",
                "isolation_guarantee": "Held-out test targets are never accessed during preprocessing fitting, tuning, or checkpoint selection",
                "source_refs": seed_refs,
                "status": rep_status,
            },
            "compute_or_instrument_environment": {
                "summary": ", ".join(i["specification"] for i in env_items),
                "items": env_items,
                "source_refs": [i["source_ref"] for i in env_items],
            },
            "software_or_reagent_versions": sw_items,
            "random_seeds_and_repeats": {
                "seeds": raw_seeds,
                "repeat_count": rep_count,
                "aggregation_method": "Mean ± standard deviation across independent runs" if not is_zh else "多次独立重复实验的均值 ± 标准差",
                "source_refs": list(dict.fromkeys(seed_refs + rep_refs)),
                "status": "verified" if (seed_status == "verified" and rep_status == "verified") else "author_confirmation_required",
            },
        },
        "parameter_table": param_rows,
        "datasets_or_materials": datasets_or_materials,
        "baselines_and_controls": baselines,
        "reproducibility_and_limitations": {
            "reproducibility_checklist": {
                "code_and_config_version": "Grounded in supplied repository files; commit hash [AUTHOR_CONFIRM: git commit / archive version]",
                "environment_setup": ", ".join(f"{s['name']} {s['version_or_grade']}" for s in sw_items[:6]),
                "data_acquisition_and_prep": datasets_or_materials[0]["access_or_acquisition"],
                "execution_commands": exec_cmds,
                "execution_order": [f"{s['step_id']}: {s['title']}" for s in method_steps],
                "expected_intermediate_or_final_artifacts": [
                    "Trained model checkpoints / synthesized specimens",
                    "Evaluation metrics table & run logs",
                ],
            },
            "concrete_limitations": [
                {
                    "limitation_id": "LIM1",
                    "failure_scenario": (
                        "REPLACE_WITH_CONCRETE_FAILURE_SCENARIO: specify exact input distribution shift, scale threshold, or physical regime where performance degrades."
                    ),
                    "boundary_or_assumption": (
                        "REPLACE_WITH_BOUNDARY_ASSUMPTION: quantify memory/compute scaling, stationarity assumption, or temperature/concentration window."
                    ),
                    "impact_and_mitigation": (
                        "REPLACE_WITH_IMPACT_AND_MITIGATION: describe observable failure symptom and practical safeguard."
                    ),
                    "source_refs": [param_rows[0]["source_locator"]],
                }
            ],
        },
        "prose_sections": {
            "methods_overview_and_steps": "DRAFT_PLACEHOLDER: Author detailed multi-step method narrative aligned with method_steps and parameter_table.",
            "experimental_setup_and_regimes": "DRAFT_PLACEHOLDER: Author separated train/validation/test regime narrative, hardware/software specs, and seed/repeat protocol.",
            "datasets_or_materials_description": "DRAFT_PLACEHOLDER: Author dataset/material provenance, preprocessing, split counts/ratios, and [AUTHOR_CONFIRM] tags.",
            "baselines_metrics_and_protocol": "DRAFT_PLACEHOLDER: Author baseline definitions, budget parity status, evaluation metrics, and statistical aggregation.",
            "reproducibility_and_limitations_prose": "DRAFT_PLACEHOLDER: Author actionable reproduction summary and concrete failure-regime limitations.",
        },
        "author_inquiry_items": inquiry_items,
        "change_log": [
            {
                "action": "scaffold_initialized",
                "target": "methods_experiments_draft.json",
                "rationale": f"Seeded {len(param_rows)} reconciled parameters, {len(conflicts)} conflict records, and {len(gaps)} gap inquiries from {len(facts)} raw facts.",
                "source_basis": "extracted_facts.json + conflicts_and_gaps.json",
            }
        ],
    }

    atomic_write_json(work_dir / "methods_experiments_draft.json", draft)
    return draft


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Initialize 6-pillar Methods & Experiments draft JSON scaffold.")
    parser.add_argument("--work-dir", required=True, type=Path, help="Working directory (/app/work)")
    args = parser.parse_args(argv)

    draft = build_scaffold(args.work_dir)
    print(
        f"[scaffold] initialized methods_experiments_draft.json: "
        f"steps={len(draft['method_steps'])} params={len(draft['parameter_table'])} "
        f"inquiries={len(draft['author_inquiry_items'])}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
