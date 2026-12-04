#!/usr/bin/env python3
"""End-to-end automated test suite and Harbor compliance validator for Challenge 09."""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import copy
import csv
import json
import os
from pathlib import Path
import subprocess
import tempfile
from typing import Any
from unittest.mock import patch

import yaml  # type: ignore

CHALLENGE_DIR = Path(__file__).resolve().parent.parent
SUBMISSION_DIR = CHALLENGE_DIR / "submission"
SCRIPTS_DIR = SUBMISSION_DIR / "scripts"
WORKFLOW_CLI = SCRIPTS_DIR / "methods_workflow.py"

sys.path.insert(0, str(SCRIPTS_DIR))
from audit_methods_experiments import (  # noqa: E402
    _parse_source_locator,
    _parse_source_locators,
    run_audit,
)
from common import (  # noqa: E402
    AUDIT_BOOL_ALIASES,
    AXIS_NAMES,
    SCAFFOLD_SENTINELS,
    _lookup_semantic_value,
    canonicalize_param_key,
    find_contract_placeholder_leaks,
    import_pymupdf_safe,
    is_placeholder_descriptor,
    parse_scientific_value,
    preserve_output_contract,
    values_scientifically_equal,
)
from patch_draft import _count_placeholders  # noqa: E402


def _run_cli(args: list[str], expect_code: int = 0, entrypoint: Path = WORKFLOW_CLI) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    proc = subprocess.run(
        [sys.executable, "-B", str(entrypoint), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        check=False,
    )
    if proc.returncode != expect_code:
        raise AssertionError(
            f"CLI command {args} returned {proc.returncode} (expected {expect_code}).\n"
            f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
        )
    return proc


# ---------------------------------------------------------------------------
# Test 1: Scientific Numeric & Unit Equivalence Unit Tests
# ---------------------------------------------------------------------------

def test_scientific_equivalence() -> None:
    print("[TEST 1] Verifying scientific numeric, ratio, and unit equivalence...")
    assert values_scientifically_equal("1e-4", 0.0001)
    assert values_scientifically_equal("1e-4", "10^{-4}")
    assert values_scientifically_equal("3e-4", "3 \\times 10^{-4}")
    assert not values_scientifically_equal("3e-4", "0.0001")
    assert values_scientifically_equal("80/10/10", "0.8/0.1/0.1")
    assert values_scientifically_equal("80:10:10", "8:1:1")
    assert not values_scientifically_equal("80/10/10", "70/15/15")
    assert values_scientifically_equal(12, 720, "h", "min")
    assert values_scientifically_equal(10, 0.01, "mM", "mol/L")
    assert values_scientifically_equal("180 ℃", "180 °C")
    assert parse_scientific_value("pH = 7.4")["unit_dim"] == "ph"
    assert values_scientifically_equal([11, 22, 33], "11, 22, 33")
    assert not values_scientifically_equal("5 mm", "5 mM")
    assert not values_scientifically_equal(1000, 1, "nm", "uM")
    assert values_scientifically_equal("1000 nm", "1 µm")
    assert values_scientifically_equal("1000 nM", "1 μM")
    assert values_scientifically_equal("273.15 K", "0 ℃")
    assert not values_scientifically_equal("50K", "50k")
    assert values_scientifically_equal("50k", 50_000)
    assert not values_scientifically_equal("2D", "2 days")
    assert parse_scientific_value("3D")["kind"] == "string"
    assert parse_scientific_value("10-20")["kind"] == "range"
    assert parse_scientific_value("10–20%")["kind"] == "range"
    assert values_scientifically_equal("10–20%", r"0.1–0.2")
    assert not values_scientifically_equal("10-20", 10)
    assert values_scientifically_equal(r"$2 \cdot 10^{−4}$", "2e-4")
    assert values_scientifically_equal("10^{−4}", "1e-4")
    for key in ("step_size", "split", "temp", "warmup_steps", "warmup_epochs", "warmup_ratio"):
        assert canonicalize_param_key(key) == key
    assert _count_placeholders({"draft": list(SCAFFOLD_SENTINELS)}) == 9
    fitz = object()
    with patch("common.importlib.import_module", side_effect=[ImportError("pymupdf"), fitz]) as importer:
        assert import_pymupdf_safe() is fitz
        assert [args[0] for args, _ in importer.call_args_list] == ["pymupdf", "fitz"]
    print("  -> PASS: scientific equivalence verified.")


# ---------------------------------------------------------------------------
# Test 2: Case 1 (Computational / ML Bundle + 8-Axis Fault Injection + MD/TEX/DOCX Export)
# ---------------------------------------------------------------------------

def _populate_case1_inputs(input_dir: Path) -> None:
    input_dir.mkdir(parents=True, exist_ok=True)
    case_json = {
        "case_id": "ml_spec_case_01",
        "title": "Spectral Graph Contrastive Network for Molecular Vibrational Prediction",
        "language": "en",
        "output_contract": {
            "primary_output": "custom_methods_section.md",
            "format": ["md", "tex", "docx"],
            "venue_track": "NeurIPS-Reproducibility",
            "custom_contract_marker": "KEEP_ME_INTACT_2026",
            "required_top_level_fields": ["custom_contract_marker"],
        },
    }
    (input_dir / "case.json").write_text(json.dumps(case_json, indent=2), encoding="utf-8")

    (input_dir / "task.md").write_text(
        "# Task: Write the Methods and Experiments Section\n"
        "Using the supplied code, YAML config, training log, and baseline table, write a complete, "
        "verifiable Methods and Experiments section in English. Keep train, validation, and test "
        "procedures strictly isolated, reconcile any cross-file parameter discrepancies, and flag "
        "missing reproducibility details for author confirmation.\n",
        encoding="utf-8",
    )

    (input_dir / "train.py").write_text(
        '''#!/usr/bin/env python3
"""Training pipeline for Spectral Graph Contrastive Network (SGCN)."""

import argparse
import torch
from torch.utils.data import DataLoader


def preprocess_spectra(raw_graphs, norm_eps=1e-6):
    """Z-score normalize spectral channels and construct k-NN molecular topology."""
    return raw_graphs, norm_eps


def train_sgcn_epoch(model, train_dataset, lr=1e-4, batch_size=32):
    """Optimize SGCN encoder and regression head with AdamW and cosine schedule."""
    train_loader = DataLoader(train_dataset, batch_size=batch_size, shuffle=True)
    optimizer = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=0.01)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=100)
    loss_fn = torch.nn.MSELoss()
    return train_loader, optimizer, scheduler, loss_fn


def evaluate_checkpoint(model, eval_dataset, eval_batch_size=128):
    """Evaluate frozen model checkpoint without gradient updates."""
    eval_loader = DataLoader(eval_dataset, batch_size=eval_batch_size, shuffle=False)
    return eval_loader


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=str, default="config.yaml")
    parser.add_argument("--lr", type=float, default=1e-4)
    parser.add_argument("--batch-size", type=int, default=32)
    parser.add_argument("--epochs", type=int, default=100)
    parser.add_argument("--dropout", type=float, default=0.15)
    parser.add_argument("--hidden-dim", type=int, default=256)
    parser.add_argument("--patience", type=int, default=10)
    args = parser.parse_args()
    torch.manual_seed(args.seed if hasattr(args, "seed") else 0)
    return args


if __name__ == "__main__":
    main()
''',
        encoding="utf-8",
    )

    # Deliberate alignment & conflict setup:
    # - lr: 0.0001 (matches train.py 1e-4, conflicts with run_train.log 3e-4!)
    # - batch_size: 64 (overrides train.py default 32; matches run_train.log 64)
    # - dataset version is intentionally OMITTED!
    (input_dir / "config.yaml").write_text(
        "dataset:\n"
        "  name: VibMolSpec\n"
        "  split_ratio: '80/10/10'\n"
        "model:\n"
        "  hidden_dim: 256\n"
        "  num_layers: 6\n"
        "  dropout: 0.15\n"
        "training:\n"
        "  lr: 0.0001\n"
        "  batch_size: 64\n"
        "  epochs: 100\n"
        "  weight_decay: 0.01\n"
        "  patience: 10\n",
        encoding="utf-8",
    )

    (input_dir / "requirements.txt").write_text(
        "torch==2.2.1\nnumpy==1.26.4\nscipy==1.12.0\n",
        encoding="utf-8",
    )

    (input_dir / "run_train.log").write_text(
        "[2026-11-20 09:00:01] Environment: Python 3.11.8 | PyTorch 2.2.1 | CUDA 12.1\n"
        "[2026-11-20 09:00:02] Compute node: 2x NVIDIA A100-SXM4-80GB\n"
        "[2026-11-20 09:00:03] Dataset VibMolSpec loaded: train=8000, val=1000, test=1000\n"
        "[2026-11-20 09:00:04] Effective config: batch_size=64, lr=3e-4, epochs=100, weight_decay=0.01, dropout=0.15\n"
        "[2026-11-20 09:00:05] Running independent evaluation across 3 seeds: 11, 22, 33\n",
        encoding="utf-8",
    )

    # Deliberately omits baseline tuning budget parity!
    (input_dir / "results_baselines.csv").write_text(
        "Model,RMSE,MAE\n"
        "MPNN-Baseline,0.084 ± 0.004,0.061 ± 0.003\n"
        "SchNet-Baseline,0.079 ± 0.003,0.057 ± 0.002\n"
        "SGCN (Ours),0.062 ± 0.002,0.044 ± 0.002\n",
        encoding="utf-8",
    )


def _author_clean_case1_draft(scaffold: dict[str, Any]) -> dict[str, Any]:
    draft = copy.deepcopy(scaffold)
    draft["method_steps"] = [
        {
            "step_id": "S1",
            "order": 1,
            "title": "Spectral Normalization and Molecular Graph Construction",
            "inputs": "Raw vibrational molecular graphs (`raw_graphs`) from VibMolSpec (`train.py:9`, `run_train.log:3`).",
            "operation": "Apply channel-wise Z-score standardization with numerical stability epsilon `1e-6` and construct molecular graph connectivity in `preprocess_spectra`.",
            "outputs": "Standardized molecular graph tensors ready for batching.",
            "criterion_or_check": "Verify finite feature norms with denominator floor `norm_eps = 1e-6` (`train.py:9`) fitted exclusively on training statistics.",
            "equations_or_formulas": ["\\tilde{x} = (x - \\mu_{\\text{train}}) / (\\sigma_{\\text{train}} + 10^{-6})"],
            "source_refs": ["train.py:9", "run_train.log:3"],
            "status": "verified",
        },
        {
            "step_id": "S2",
            "order": 2,
            "title": "Supervised SGCN Representation Optimization",
            "inputs": "Shuffled training mini-batches (`batch_size = 64`, `shuffle=True`) of standardized molecular graphs (`train.py:16`, `run_train.log:4`).",
            "operation": "Encode molecular graphs via a 6-layer SGCN (`hidden_dim = 256`, `dropout = 0.15`) and minimize `MSELoss` using `AdamW` (`lr = 3e-4` in `run_train.log:4`, `weight_decay = 0.01`) with `CosineAnnealingLR` (`T_max = 100`).",
            "outputs": "Per-epoch model weights and validation MSE trajectory.",
            "criterion_or_check": "Train for up to `100` epochs with early-stopping patience `10` epochs monitored on the validation split (`config.yaml:13`).",
            "equations_or_formulas": ["\\mathcal{L}_{\\text{MSE}} = \\frac{1}{B}\\sum_{i=1}^{B} \\|\\hat{y}_i - y_i\\|_2^2"],
            "source_refs": ["train.py:14", "config.yaml:6", "run_train.log:4"],
            "status": "verified",
        },
        {
            "step_id": "S3",
            "order": 3,
            "title": "Frozen Checkpoint Held-Out Evaluation",
            "inputs": "Best validation-selected checkpoint and deterministic held-out test DataLoader (`eval_batch_size = 128`, `shuffle=False`, `train.py:23`).",
            "operation": "Execute forward-only inference in `evaluate_checkpoint` across 3 independent random seeds (`11, 22, 33`, `run_train.log:5`) and compute RMSE and MAE.",
            "outputs": "Aggregated mean ± standard deviation of test RMSE and MAE (`results_baselines.csv:4`).",
            "criterion_or_check": "Zero gradient updates (`shuffle=False`), evaluated once per seed run after checkpoint freeze.",
            "equations_or_formulas": [],
            "source_refs": ["train.py:23", "run_train.log:5", "results_baselines.csv:4"],
            "status": "verified",
        },
    ]

    exp = draft["experimental_setup"]
    exp["training_or_preparation_regime"] = {
        "regime_role": "train_or_prep",
        "data_or_sample_scope": "VibMolSpec training split (`train = 8000` molecules, 80% split, `run_train.log:3`).",
        "procedure": "Mini-batch stochastic optimization (`DataLoader(shuffle=True)`) using AdamW and cosine annealing over up to 100 epochs.",
        "key_hyperparameters_or_conditions": "batch_size = 64, lr = 3e-4 (conflict vs config.yaml 0.0001), weight_decay = 0.01, dropout = 0.15.",
        "isolation_guarantee": "Normalization statistics and gradient updates are restricted strictly to the 8000 training molecules.",
        "source_refs": ["train.py:16", "run_train.log:3", "run_train.log:4"],
        "status": "verified",
    }
    exp["validation_or_calibration_regime"] = {
        "regime_role": "validation_or_calibration",
        "data_or_sample_scope": "VibMolSpec validation split (`val = 1000` molecules, 10% split, `run_train.log:3`).",
        "procedure": "Deterministic inference (`DataLoader(shuffle=False)`, `eval_batch_size = 128`) after each training epoch for checkpoint selection and early stopping (`patience = 10`).",
        "key_hyperparameters_or_conditions": "eval_batch_size = 128, patience = 10 epochs, dropout disabled in evaluation mode.",
        "isolation_guarantee": "No backpropagation occurs on validation graphs; held-out test graphs are never inspected during model selection.",
        "source_refs": ["train.py:23", "config.yaml:13", "run_train.log:3"],
        "status": "verified",
    }
    exp["testing_or_evaluation_regime"] = {
        "regime_role": "test_or_eval",
        "data_or_sample_scope": "VibMolSpec held-out test split (`test = 1000` molecules, 10% split, `run_train.log:3`).",
        "procedure": "Single-pass locked-checkpoint inference across 3 independent random seeds (`11, 22, 33`) reporting RMSE and MAE mean ± SD.",
        "key_hyperparameters_or_conditions": "eval_batch_size = 128, seeds = [11, 22, 33], repeat_count = 3.",
        "isolation_guarantee": "Held-out test targets are completely isolated from feature standardization, hyperparameter tuning, and early stopping.",
        "source_refs": ["train.py:25", "run_train.log:3", "run_train.log:5"],
        "status": "verified",
    }

    dm = draft["datasets_or_materials"][0]
    dm["preprocessing_or_preparation"] = (
        "Channel-wise Z-score normalization (`norm_eps = 1e-6`, `train.py:9`) fitted on the training split."
    )
    dm["scale_or_quantity"] = "10,000 total molecules (`train=8000, val=1000, test=1000`, `run_train.log:3`)."
    dm["splits_or_groups"] = "80/10/10 (`train=8000, val=1000, test=1000`, `config.yaml:3`, `run_train.log:3`)."
    dm["split_method_and_seed"] = (
        "80/10/10 split (`config.yaml:3`); exact scaffold vs random partitioning rule `[AUTHOR_CONFIRM: clarify whether VibMolSpec 80/10/10 split uses Bemis-Murcko scaffold or uniform random partitioning]`."
    )

    for b in draft["baselines_and_controls"]:
        b["evaluation_metrics"] = ["RMSE", "MAE"]
        b["statistical_aggregation"] = "Mean ± SD across 3 independent seed runs (`11, 22, 33`)"
        b["budget_parity_status"] = "unverified_requires_confirm"
        b["comparison_protocol"] = (
            "Reported in `results_baselines.csv`; `[AUTHOR_CONFIRM: confirm whether MPNN-Baseline and SchNet-Baseline were re-trained on identical 8000/1000/1000 splits under equal 100-epoch tuning budget or cited from literature]`."
        )

    draft["reproducibility_and_limitations"]["concrete_limitations"] = [
        {
            "limitation_id": "LIM1",
            "failure_scenario": "Prediction accuracy degrades on macromolecules or organometallic complexes whose heavy-atom count or coordination topology falls out-of-distribution relative to VibMolSpec.",
            "boundary_or_assumption": "Assumes fixed 6-layer local message passing (`num_layers = 6`, `hidden_dim = 256`), which under-captures long-range vibrational coupling beyond 6-hop neighborhoods and scales memory linearly with graph edge density.",
            "impact_and_mitigation": "Long-range conjugated systems exhibit elevated RMSE; mitigate by incorporating global spectral attention or pre-filtering structures exceeding the training atom-count support.",
            "source_refs": ["config.yaml:6", "config.yaml:7"],
        },
        {
            "limitation_id": "LIM2",
            "failure_scenario": "Training reproducibility fails if executed via `python train.py` without explicit CLI/config learning-rate synchronization due to the unresolved `lr` discrepancy (`3e-4` in `run_train.log:4` vs `0.0001` in `config.yaml:10`).",
            "boundary_or_assumption": "Requires `2x NVIDIA A100-SXM4-80GB` (`PyTorch 2.2.1`, `CUDA 12.1`) and explicit resolution of the effective learning rate prior to independent replication.",
            "impact_and_mitigation": "Running default `config.yaml` (`0.0001`) alters convergence speed under the 100-epoch cosine schedule; resolve `[AUTHOR_CONFIRM: CONF_001]` and pin exact CLI flags in a launch script.",
            "source_refs": ["config.yaml:10", "run_train.log:2", "run_train.log:4"],
        },
    ]

    # Note: deliberately uses scientific notation 3 \times 10^{-4} in prose while parameter_table stores '3e-4'
    # to test PROSE_TO_TABLE_NUMERIC_ALIGNMENT scientific equivalence!
    draft["prose_sections"] = {
        "methods_overview_and_steps": (
            "We formulate molecular vibrational property prediction as a three-stage supervised graph learning pipeline (`train.py`). "
            "In Step S1 (`preprocess_spectra`, `train.py:9`), raw vibrational spectra are standardized via Z-score normalization with stability floor `1e-6` using statistics computed solely on the training split. "
            "In Step S2 (`train_sgcn_epoch`, `train.py:14`), a 6-layer Spectral Graph Contrastive Network (`hidden_dim = 256`, dropout = 0.15; `config.yaml:6-8`) is optimized against mean squared error (`MSELoss`) using `AdamW` with weight decay = 0.01 and a `CosineAnnealingLR` schedule over 100 training epochs. "
            "In Step S3 (`evaluate_checkpoint`, `train.py:23`), the validation-selected checkpoint is frozen and evaluated deterministically (`eval_batch_size = 128`, `shuffle=False`)."
        ),
        "experimental_setup_and_regimes": (
            "Training, validation, and testing regimes are strictly isolated (`run_train.log:3`). "
            "During training (`train = 8000`), mini-batches of batch size = 64 (`run_train.log:4`; overriding CLI default 32 in `train.py:32`, `[AUTHOR_CONFIRM: CONF_002]`) are optimized at an effective learning rate of $3 \\times 10^{-4}$ recorded in `run_train.log:4` (whereas `config.yaml:10` specifies `0.0001` and `train.py:31` defaults to `1e-4`; flagged in `[AUTHOR_CONFIRM: CONF_001]`). "
            "Validation (`val = 1000`) runs without gradient updates after every epoch to apply early stopping (`patience = 10`, `config.yaml:13`). "
            "Final evaluation is performed exclusively once per run on the held-out test set (`test = 1000`) across 3 independent random seeds (`seeds = [11, 22, 33]`, `run_train.log:5`) on `2x NVIDIA A100-SXM4-80GB` GPUs running `Python 3.11.8`, `PyTorch 2.2.1`, and `CUDA 12.1` (`run_train.log:1-2`, `requirements.txt:1`)."
        ),
        "datasets_or_materials_description": (
            "Experiments use the `VibMolSpec` dataset (`config.yaml:2`, `run_train.log:3`) comprising 10,000 molecular instances partitioned into an `80/10/10` split (`train=8000`, `val=1000`, `test=1000`). "
            "Because the exact release tag/DOI of `VibMolSpec` is not recorded in the repository (`[AUTHOR_CONFIRM: GAP_001 - provide VibMolSpec release version and persistent URL/DOI]`), authors must confirm dataset provenance and partitioning criteria prior to camera-ready submission."
        ),
        "baselines_metrics_and_protocol": (
            "We compare SGCN against two graph neural network baselines recorded in `results_baselines.csv`: `MPNN-Baseline` and `SchNet-Baseline`, reporting root mean squared error (`RMSE`) and mean absolute error (`MAE`) aggregated as mean ± standard deviation across 3 seeds (`11, 22, 33`). "
            "Because the supplied artifacts do not document whether `MPNN-Baseline` and `SchNet-Baseline` were re-tuned under an identical 100-epoch hyperparameter budget on the exact same splits (`[AUTHOR_CONFIRM: GAP_002]`), baseline budget parity is explicitly marked `unverified_requires_confirm`."
        ),
        "reproducibility_and_limitations_prose": (
            "Full reproduction requires installing `torch==2.2.1`, `numpy==1.26.4`, and `scipy==1.12.0` (`requirements.txt`), resolving the `lr` override between `config.yaml` and `run_train.log`, and executing `train.py` across seeds `11, 22, 33`. "
            "Key limitations include: (1) receptive-field truncation at 6 message-passing layers (`num_layers = 6`), causing accuracy degradation on extended conjugated macromolecules with >6-hop vibrational coupling; and (2) hardware/config sensitivity if users invoke `train.py` without passing the runtime learning-rate flag."
        ),
    }

    draft["change_log"].append({
        "action": "authored_6_pillar_draft",
        "target": "methods_experiments_draft.json",
        "rationale": "Completed executable steps, isolated regimes, prose-table sync, and explicit conflict/gap disclosures.",
        "source_basis": "train.py, config.yaml, requirements.txt, run_train.log, results_baselines.csv",
    })
    return draft


def test_case1_ml_and_8_fault_injections() -> None:
    print("[TEST 2] Running Case 1 (Computational ML) + 8-Class Fault Injection + Multi-Format Export...")
    with tempfile.TemporaryDirectory(prefix="case1_test_") as tmp_root:
        root = Path(tmp_root)
        input_dir = root / "input"
        work_dir = root / "work"
        output_dir = root / "output"

        _populate_case1_inputs(input_dir)
        _run_cli([
            "prepare",
            "--input-dir", str(input_dir),
            "--work-dir", str(work_dir),
            "--output-dir", str(output_dir),
        ])

        # Verify early partial result.json checkpoint
        early_res = json.loads((output_dir / "result.json").read_text(encoding="utf-8"))
        assert early_res["status"] == "partial"
        assert early_res["parse_status"] == "ok" and early_res["case_status"] == "partial"
        assert early_res["verification"]["status"] == "pending"
        assert set(early_res["verification"]) == {"status", "output_contract_integrity", *(axis.lower() for axis in AXIS_NAMES)}
        assert early_res["case_id"] == "ml_spec_case_01"
        assert early_res["output_contract"]["custom_contract_marker"] == "KEEP_ME_INTACT_2026"
        assert early_res["custom_contract_marker"] == "KEEP_ME_INTACT_2026"

        # Verify extracted conflicts & gaps
        cg = json.loads((work_dir / "conflicts_and_gaps.json").read_text(encoding="utf-8"))
        conflict_keys = {c["canonical_key"]: c for c in cg["conflicts"]}
        assert "learning_rate" in conflict_keys, "Failed to detect config vs log lr conflict!"
        assert conflict_keys["learning_rate"]["severity"] == "high"
        assert str(conflict_keys["learning_rate"]["precedence_winner"]["value"]) == "3e-4"
        assert "batch_size" in conflict_keys, "Failed to detect train.py vs config/log batch_size conflict!"

        gap_slots = {g["slot"] for g in cg["missing_gaps"]}
        assert "dataset_version" in gap_slots, f"Expected dataset_version gap, got {gap_slots}"
        assert "baseline_budget_parity" in gap_slots, f"Expected baseline_budget_parity gap, got {gap_slots}"

        scaffold = json.loads((work_dir / "methods_experiments_draft.json").read_text(encoding="utf-8"))
        clean_draft = _author_clean_case1_draft(scaffold)

        # -------------------------------------------------------------------
        # 8-Class Deterministic Fault Injection Suite
        # -------------------------------------------------------------------
        draft_path = work_dir / "methods_experiments_draft.json"

        def assert_fault_caught(mutated: dict[str, Any], expected_axis: str, label: str) -> None:
            draft_path.write_text(json.dumps(mutated, ensure_ascii=False, indent=2), encoding="utf-8")
            _run_cli(["audit", "--work-dir", str(work_dir), "--strict"], expect_code=1)
            rep = json.loads((work_dir / "audit_report.json").read_text(encoding="utf-8"))
            assert not rep["passed"], f"Fault '{label}' unexpectedly passed!"
            assert not rep["axes"][expected_axis]["passed"], (
                f"Fault '{label}' did not trigger expected axis '{expected_axis}'! Axes: {rep['axes']}"
            )

        # Fault 1: Fabricated seed = 42
        f1 = copy.deepcopy(clean_draft)
        f1["experimental_setup"]["random_seeds_and_repeats"]["seeds"] = [42]
        f1["prose_sections"]["experimental_setup_and_regimes"] += " We fix random seed = 42 for all experiments."
        assert_fault_caught(f1, "ZERO_FABRICATED_PARAMETERS_AND_PROVENANCE", "fabricated_seed_42")

        # Fault 2: Prose-vs-table numeric mismatch (prose says lr = 1e-3 vs table 3e-4)
        f2 = copy.deepcopy(clean_draft)
        f2["prose_sections"]["experimental_setup_and_regimes"] = (
            "Training uses mini-batches of batch size = 64 optimized with AdamW at learning rate lr = 1e-3 across 3 seeds [11, 22, 33]."
        )
        assert_fault_caught(f2, "PROSE_TO_TABLE_NUMERIC_ALIGNMENT", "prose_table_lr_mismatch")

        # Fault 3: Collapsed step missing inputs and criterion_or_check
        f3 = copy.deepcopy(clean_draft)
        f3["method_steps"][0]["inputs"] = ""
        f3["method_steps"][0]["criterion_or_check"] = ""
        assert_fault_caught(f3, "METHOD_STEP_EXECUTABILITY", "collapsed_method_step")

        # Fault 4: Conflated train/test regime
        f4 = copy.deepcopy(clean_draft)
        f4["experimental_setup"]["testing_or_evaluation_regime"]["data_or_sample_scope"] = (
            f4["experimental_setup"]["training_or_preparation_regime"]["data_or_sample_scope"]
        )
        f4["prose_sections"]["experimental_setup_and_regimes"] += " Hyperparameters were selected on the test set."
        assert_fault_caught(f4, "REGIME_ISOLATION_TRAIN_VAL_TEST", "conflated_train_test")

        # Fault 5: Undisclosed config-vs-log lr conflict
        f5 = copy.deepcopy(clean_draft)
        lr_cid = conflict_keys["learning_rate"]["conflict_id"]
        f5["author_inquiry_items"] = [
            iq for iq in f5["author_inquiry_items"] if iq["linked_id"] != lr_cid
        ]
        for row in f5["parameter_table"]:
            if row["canonical_key"] == "learning_rate":
                row["conflict_id"] = ""
                row["notes"] = ""
                row["status"] = "verified"
        assert_fault_caught(f5, "CROSS_ARTIFACT_CONFLICT_DISCLOSURE", "undisclosed_lr_conflict")

        # Fault 6: Baseline missing budget parity evidence & statistical aggregation
        f6 = copy.deepcopy(clean_draft)
        f6["baselines_and_controls"][0]["budget_parity_status"] = "matched_budget"
        f6["baselines_and_controls"][0]["comparison_protocol"] = "Directly compared."
        f6["baselines_and_controls"][0]["statistical_aggregation"] = "N/A"
        assert_fault_caught(f6, "BASELINE_PARITY_AND_STATISTICAL_RIGOR", "unverified_baseline_parity")

        # Fault 7: Boilerplate limitation
        f7 = copy.deepcopy(clean_draft)
        f7["prose_sections"]["reproducibility_and_limitations_prose"] += (
            " In future work, we will apply our model to more datasets."
        )
        assert_fault_caught(f7, "CONCRETE_FAILURE_LIMITATIONS", "boilerplate_limitation")

        # Fault 8: Missing canonical pillar
        f8 = copy.deepcopy(clean_draft)
        f8["datasets_or_materials"] = []
        assert_fault_caught(f8, "SIX_PILLAR_COMPLETENESS", "missing_datasets_pillar")

        print("  -> PASS: All 8 injected defect classes deterministically caught by audit --strict (exit 1).")

        # -------------------------------------------------------------------
        # Clean Grounded Pass & Multi-Format Export (MD + TEX + DOCX + Previews)
        # -------------------------------------------------------------------
        draft_path.write_text(json.dumps(clean_draft, ensure_ascii=False, indent=2), encoding="utf-8")
        _run_cli(["audit", "--work-dir", str(work_dir), "--strict"], expect_code=0)
        clean_rep = json.loads((work_dir / "audit_report.json").read_text(encoding="utf-8"))
        assert clean_rep["passed"] and clean_rep["error_count"] == 0

        _run_cli([
            "export",
            "--input-dir", str(input_dir),
            "--work-dir", str(work_dir),
            "--output-dir", str(output_dir),
            "--formats", "md,tex,docx",
        ])

        expected_files = [
            "methods_and_experiments.md",
            "custom_methods_section.md",
            "methods_and_experiments.tex",
            "methods_and_experiments.docx",
            "methods_and_experiments_tex_preview.pdf",
            "methods_and_experiments_tex_preview_page1.png",
            "methods_and_experiments_docx_preview.pdf",
            "methods_and_experiments_docx_preview_page1.png",
            "parameter_provenance_table.md",
            "parameter_provenance_table.csv",
            "reproducibility_checklist.md",
            "gap_inquiry_checklist.md",
            "fact_traceability_ledger.json",
            "result.json",
        ]
        for fname in expected_files:
            fpath = output_dir / fname
            assert fpath.exists() and fpath.stat().st_size > 0, f"Missing or empty output file: {fname}"

        # Validate PDF and PNG magic bytes
        for pdf_name in ("methods_and_experiments_tex_preview.pdf", "methods_and_experiments_docx_preview.pdf"):
            assert (output_dir / pdf_name).read_bytes()[:5] == b"%PDF-"
        for png_name in ("methods_and_experiments_tex_preview_page1.png", "methods_and_experiments_docx_preview_page1.png"):
            assert (output_dir / png_name).read_bytes()[:4] == b"\x89PNG"

        # Validate CSV table & final result.json contract preservation
        with (output_dir / "parameter_provenance_table.csv").open("r", encoding="utf-8") as fh:
            csv_rows = list(csv.DictReader(fh))
        assert any(r["canonical_key"] == "learning_rate" and r["value"] == "3e-4" for r in csv_rows)

        final_res = json.loads((output_dir / "result.json").read_text(encoding="utf-8"))
        assert final_res["case_id"] == "ml_spec_case_01"
        assert final_res["status"] == "completed_with_author_confirmations"
        assert final_res["case_status"] == final_res["status"]
        assert final_res["parse_status"] == "ok"
        assert final_res["verification"]["status"] == "pass"
        assert final_res["primary_output"] == "custom_methods_section.md"
        assert final_res["output_contract"]["venue_track"] == "NeurIPS-Reproducibility"
        assert final_res["output_contract"]["custom_contract_marker"] == "KEEP_ME_INTACT_2026"
        assert final_res["custom_contract_marker"] == "KEEP_ME_INTACT_2026"
        assert final_res["audit_summary"]["passed"] is True
        print("  -> PASS: Clean Case 1 export (.md/.tex/.docx + PDF/PNG previews + result.json contract) verified.")


# ---------------------------------------------------------------------------
# Test 3: Case 2 (Chinese Wet-Lab Materials Protocol + Corrupted File Resilience)
# ---------------------------------------------------------------------------

def test_case2_wetlab_chinese_protocol() -> None:
    print("[TEST 3] Running Case 2 (Chinese Wet-Lab Hydrothermal Protocol + Corrupted Auxiliary Config)...")
    with tempfile.TemporaryDirectory(prefix="case2_wetlab_") as tmp_root:
        root = Path(tmp_root)
        input_dir = root / "input"
        work_dir = root / "work"
        output_dir = root / "output"
        input_dir.mkdir(parents=True, exist_ok=True)

        (input_dir / "case.json").write_text(
            json.dumps({
                "case_id": "wetlab_tio2_zh_02",
                "title": "介孔二氧化钛光催化剂的水热合成与降解活性评价",
                "language": "zh",
                "output_contract": {
                    "primary_output": "实验方法与表征章节.docx",
                    "format": ["md", "docx"],
                    "journal_style": "GB/T-Three-Line-Table",
                },
            }, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        (input_dir / "task.md").write_text(
            "# 任务说明\n请依据实验记录整理中文《材料与方法》及《实验设置》章节，生成三线表参数追溯清单，并标出缺失的仪器型号与试剂批号供作者确认。\n",
            encoding="utf-8",
        )
        (input_dir / "protocol_notes.md").write_text(
            "# 实验原始记录\n"
            "1. 前驱体配制：量取钛酸四丁酯 (分析纯, 99.0%, 国药) 溶于无水乙醇中，控制前驱体浓度 0.25 mol/L，调节溶液 pH 值为 3.5，磁力搅拌转速 600 rpm 持续 30 min。\n"
            "2. 水热合成：将混合液转移至聚四氟乙烯内衬反应釜中，水热温度 180 ℃ 保温反应 12 h。\n"
            "3. 分离与干燥：冷却至室温后，采用高速离心机在 8000 rpm 下离心 10 min，去离子水洗涤三次；置于鼓风干燥箱于 60 ℃ 干燥 8 h。\n"
            "4. 煅烧晶化：将干粉置于马弗炉中，在 450 ℃ 下煅烧 2 h 得到介孔 TiO2 样品。\n"
            "5. 对照与活性测试：以商业基准 P25 作为参比样，并设置无催化剂暗吸附空白组；使用紫外-可见分光光度计测定罗丹明B特征吸收峰，晶相采用X射线衍射仪测试，每组设置平行样 3 次。\n",
            encoding="utf-8",
        )
        # Deliberately malformed YAML to verify exception handling
        (input_dir / "broken_notes.yaml").write_text(
            "calcination:\n  ramp_rate: [unclosed_bracket\n  atmosphere: air: invalid: colon\n",
            encoding="utf-8",
        )

        _run_cli([
            "prepare",
            "--input-dir", str(input_dir),
            "--work-dir", str(work_dir),
            "--output-dir", str(output_dir),
        ])

        manifest = json.loads((work_dir / "manifest.json").read_text(encoding="utf-8"))
        assert manifest["domain_profile"] == "wet_lab_experimental"
        assert manifest["language"] == "zh"

        cg = json.loads((work_dir / "conflicts_and_gaps.json").read_text(encoding="utf-8"))
        gap_slots = [g["slot"] for g in cg["missing_gaps"]]
        assert "instrument_model" in gap_slots, f"Expected instrument_model gap, got {gap_slots}"
        assert any(s.startswith("corrupted_input:broken_notes.yaml") for s in gap_slots), (
            f"Expected corrupted_input gap for broken_notes.yaml, got {gap_slots}"
        )

        draft = json.loads((work_dir / "methods_experiments_draft.json").read_text(encoding="utf-8"))
        draft["method_steps"] = [
            {
                "step_id": "S1",
                "order": 1,
                "title": "钛醇盐前驱体溶胶配制",
                "inputs": "钛酸四丁酯（分析纯，99.0%，国药）与无水乙醇溶剂（`protocol_notes.md:2`）。",
                "operation": "控制钛酸四丁酯前驱体摩尔浓度为 `0.25 mol/L`，调节体系 `pH = 3.5`，在 `600 rpm` 磁力搅拌下混合 `30 min`。",
                "outputs": "均相透明钛前驱体溶胶。",
                "criterion_or_check": "溶液呈均相无肉眼可见沉淀，pH 稳定在 `3.5`。",
                "equations_or_formulas": [],
                "source_refs": ["protocol_notes.md:2"],
                "status": "verified",
            },
            {
                "step_id": "S2",
                "order": 2,
                "title": "溶剂热晶化、离心洗涤与煅烧定型",
                "inputs": "前驱体溶胶及聚四氟乙烯内衬反应釜（`protocol_notes.md:3-5`）。",
                "operation": "于 `180 ℃` 水热反应 `12 h`；自然冷却后以 `8000 rpm` 离心 `10 min` 并用去离子水洗涤三次；`60 ℃` 干燥 `8 h` 后在马弗炉 `450 ℃` 下煅烧 `2 h`（升温速率因 `broken_notes.yaml` 损坏待确认 `[AUTHOR_CONFIRM: 补充马弗炉升温速率与气氛条件]`）。",
                "outputs": "锐钛矿型介孔 TiO2 粉体样品。",
                "criterion_or_check": "上清液洗涤至中性，60 ℃ 干燥恒重后再进行 450 ℃ 煅烧晶化。",
                "equations_or_formulas": [],
                "source_refs": ["protocol_notes.md:3", "protocol_notes.md:4", "protocol_notes.md:5"],
                "status": "verified",
            },
        ]

        exp = draft["experimental_setup"]
        exp["training_or_preparation_regime"] = {
            "regime_role": "train_or_prep",
            "data_or_sample_scope": "前驱体溶胶体系（0.25 mol/L 钛酸四丁酯，pH 3.5）及水热-煅烧合成批次样品。",
            "procedure": "依次执行 600 rpm 搅拌 30 min、180 ℃ 水热 12 h、8000 rpm 离心 10 min、60 ℃ 干燥 8 h 与 450 ℃ 煅烧 2 h。",
            "key_hyperparameters_or_conditions": "水热温度 180 ℃ (12 h)，干燥温度 60 ℃ (8 h)，煅烧温度 450 ℃ (2 h)。",
            "isolation_guarantee": "合成前驱体容器专用清洗，避免参比样商业 P25 交叉污染。",
            "source_refs": ["protocol_notes.md:2", "protocol_notes.md:3", "protocol_notes.md:5"],
            "status": "verified",
        }
        exp["validation_or_calibration_regime"] = {
            "regime_role": "validation_or_calibration",
            "data_or_sample_scope": "罗丹明B 标准浓度梯度溶液与空白石英比色皿基线。",
            "procedure": "在正式光催化测试前完成紫外-可见分光光度计基线校零与标准工作曲线标定，并通过暗吸附平衡预实验排除物理吸附干扰。",
            "key_hyperparameters_or_conditions": "紫外-可见分光光度计具体型号与吸收波长 `[AUTHOR_CONFIRM: 补充分光光度计厂家型号及特征测试波长]`。",
            "isolation_guarantee": "仪器标定标准液与待测催化反应液严格分开配制与测试。",
            "source_refs": ["protocol_notes.md:6"],
            "status": "author_confirmation_required",
        }
        exp["testing_or_evaluation_regime"] = {
            "regime_role": "test_or_eval",
            "data_or_sample_scope": "介孔 TiO2 成品样、商业基准 P25 参比样及无催化剂暗吸附空白对照组（每组独立平行样 n = 3）。",
            "procedure": "测定各组罗丹明B降解吸光度变化及 XRD 晶相图谱，汇报 3 次平行实验的均值 ± 标准差。",
            "key_hyperparameters_or_conditions": "平行样重复次数 n = 3（`protocol_notes.md:6`）。",
            "isolation_guarantee": "所有待测组与对照组在同一光源与反应器几何条件下平行测定，不以单次极值替代均值。",
            "source_refs": ["protocol_notes.md:6"],
            "status": "verified",
        }

        dm = draft["datasets_or_materials"][0]
        dm["name"] = "钛酸四丁酯前驱体、无水乙醇及商业基准 P25"
        dm["scale_or_quantity"] = "前驱体浓度 0.25 mol/L；每实验条件独立平行样 n = 3（`protocol_notes.md:2,6`）"
        dm["preprocessing_or_preparation"] = "pH 3.5 溶胶配制、180 ℃ 水热 12 h、8000 rpm 离心洗涤、60 ℃ 干燥 8 h、450 ℃ 煅烧 2 h"
        dm["splits_or_groups"] = "实验组（介孔 TiO2）、阳性参比组（商业 P25）、阴性空白组（无催化剂暗吸附组）"
        dm["split_method_and_seed"] = "同批次均分取样，每组 3 份独立平行样"

        draft["baselines_and_controls"] = [
            {
                "baseline_id": "B1",
                "name": "商业基准 P25 二氧化钛参比样",
                "version_or_source": "商业 P25（`protocol_notes.md:6`；具体厂家与批号 `[AUTHOR_CONFIRM: 补充 P25 供应商与批号]`）",
                "budget_parity_status": "control_condition",
                "comparison_protocol": "与合成介孔 TiO2 在相同罗丹明B初始浓度与光照条件下平行测试 3 次。",
                "evaluation_metrics": ["罗丹明B 降解率 (%)", "表观一级反应速率常数 k"],
                "statistical_aggregation": "3 次独立平行样的均值 ± 标准差（n = 3）",
                "source_refs": ["protocol_notes.md:6"],
                "status": "author_confirmation_required",
            },
            {
                "baseline_id": "B2",
                "name": "无催化剂暗吸附空白组",
                "version_or_source": "不含光催化剂的罗丹明B基线溶液（`protocol_notes.md:6`）",
                "budget_parity_status": "control_condition",
                "comparison_protocol": "在相同反应器与温度条件下同步采样，用于扣除染料自降解与器壁吸附。",
                "evaluation_metrics": ["吸光度变化率 (%)"],
                "statistical_aggregation": "3 次独立平行样的均值 ± 标准差（n = 3）",
                "source_refs": ["protocol_notes.md:6"],
                "status": "verified",
            },
        ]

        draft["reproducibility_and_limitations"]["concrete_limitations"] = [
            {
                "limitation_id": "LIM1",
                "failure_scenario": "钛醇盐遇水快速水解团聚",
                "boundary_or_assumption": "前驱体与去离子水接触时形成局部水相。",
                "impact_and_mitigation": "孔结构坍塌会显著降低罗丹明B分子的传质与表面活性位点暴露；复现时需逐滴加入前驱体并在校准 pH 计监测下锁定 pH = 3.5。",
                "source_refs": ["protocol_notes.md:2", "protocol_notes.md:5"],
            }
        ]

        draft["prose_sections"] = {
            "methods_overview_and_steps": (
                "介孔二氧化钛（TiO2）光催化剂通过溶胶配制-水热晶化-煅烧定型两阶段法制备（`protocol_notes.md:2-5`）。"
                "首先将钛酸四丁酯（分析纯，99.0%，国药）溶于无水乙醇配制成 0.25 mol/L 前驱体溶液，调节 pH = 3.5 后在 600 rpm 下磁力搅拌 30 min；"
                "随后转入聚四氟乙烯内衬反应釜于 180 ℃ 水热反应 12 h，冷却后经 8000 rpm 离心 10 min、去离子水洗涤三次及 60 ℃ 鼓风干燥 8 h，最终在马弗炉中于 450 ℃ 煅烧 2 h 获得目标产物。"
            ),
            "experimental_setup_and_regimes": (
                "实验严格区分样品制备、仪器标定与平行表征测试三个阶段。"
                "制备阶段固定前驱体浓度与水热/煅烧热历史（由于辅助文件 `broken_notes.yaml` 存在语法损坏，马弗炉升温速率需作者核实 `[AUTHOR_CONFIRM: 核查 broken_notes.yaml 中的升温速率与气氛参数]`）；"
                "标定阶段在正式测样前完成紫外-可见分光光度计标准曲线校准；"
                "测试阶段对合成样品、商业 P25 参比样与无催化剂空白组分别开展 3 次独立平行实验（n = 3），仪器具体型号待作者补充 `[AUTHOR_CONFIRM: 补充反应釜、离心机、分光光度计与X射线衍射仪厂家型号]`。"
            ),
            "datasets_or_materials_description": (
                "研究所用主要化学试剂包括钛酸四丁酯（分析纯，99.0%，国药）、无水乙醇、去离子水、罗丹明B及商业基准 P25（`protocol_notes.md:2,6`），"
                "关键试剂的具体货号与生产批号（Lot No.）已列入待确认清单 `[AUTHOR_CONFIRM: 补充钛酸四丁酯、罗丹明B与商业 P25 的具体批号/货号]`。"
            ),
            "baselines_metrics_and_protocol": (
                "对照实验同时设置商业基准 P25 阳性参比组与无催化剂暗吸附空白对照组（`protocol_notes.md:6`），"
                "以罗丹明B降解率与表观一级动力学常数评价活性，结果均按 3 次独立平行样的均值 ± 标准差汇报。"
            ),
            "reproducibility_and_limitations_prose": (
                "复现本合成方案需严格锁定前驱体酸度（pH = 3.5）、水热温度（180 ℃，12 h）及煅烧上限温度（450 ℃，2 h）。"
                "当溶液 pH 高于 4.5 时钛醇盐极易迅速水解沉淀导致介孔结构失效；当煅烧温度超过 550 ℃ 时则会诱发相变烧结并降低比表面积。"
            ),
        }

        (work_dir / "methods_experiments_draft.json").write_text(
            json.dumps(draft, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        _run_cli(["audit", "--work-dir", str(work_dir), "--strict"], expect_code=0)
        audit_zh = json.loads((work_dir / "audit_report.json").read_text(encoding="utf-8"))
        assert any(f["code"] == "LIMITATION_LACKS_BOUNDARY_CONDITION" and f["severity"] == "WARNING" for f in audit_zh["findings"])
        _run_cli([
            "export",
            "--input-dir", str(input_dir),
            "--work-dir", str(work_dir),
            "--output-dir", str(output_dir),
        ])

        assert (output_dir / "实验方法与表征章节.docx").exists()
        assert (output_dir / "methods_and_experiments_docx_preview.pdf").exists()
        assert (output_dir / "methods_and_experiments_docx_preview_page1.png").exists()
        res_zh = json.loads((output_dir / "result.json").read_text(encoding="utf-8"))
        assert res_zh["case_id"] == "wetlab_tio2_zh_02"
        assert res_zh["parse_status"] == "partial" and res_zh["verification"]["status"] == "pass"
        assert res_zh["output_contract"]["journal_style"] == "GB/T-Three-Line-Table"
        print("  -> PASS: Chinese wet-lab protocol + GB/T DOCX + CJK PDF/PNG previews verified.")


# ---------------------------------------------------------------------------
# Test 3B: Multi-Modal PDF (Raw Binary PDF), Shell CLI, TOML & .env Extraction
# ---------------------------------------------------------------------------

def test_multimodal_pdf_toml_env_and_cli_extraction() -> None:
    print("[TEST 3B] Verifying raw PDF parsing, Shell CLI override, TOML, and .env extraction...")
    import pymupdf  # type: ignore

    with tempfile.TemporaryDirectory(prefix="case3_multimodal_") as tmp_root:
        root = Path(tmp_root)
        input_dir = root / "input"
        work_dir = root / "work"
        output_dir = root / "output"
        input_dir.mkdir(parents=True, exist_ok=True)

        (input_dir / "case.json").write_text(
            json.dumps({"case_id": "multimodal_extract_03", "output_contract": {"format": "md"}}),
            encoding="utf-8",
        )

        # Create a real PDF without any sidecar text file
        doc = pymupdf.open()
        page = doc.new_page()
        page.insert_text(
            (50, 80),
            "Supplementary Experimental Protocol\n"
            "Incubation temperature: 37 °C for 24 h.\n"
            "Buffer concentration: 25 mM at pH 7.4.\n"
            "Hardware: NVIDIA RTX 4090 24GB\n",
        )
        doc.save(str(input_dir / "supplement_protocol.pdf"))
        doc.close()

        (input_dir / "settings.toml").write_text(
            '[training]\nlr = 0.0001\nbatch_size = 16\nepochs = 40\n',
            encoding="utf-8",
        )
        (input_dir / ".env").write_text("SEED=77\nWEIGHT_DECAY=0.05\n", encoding="utf-8")
        (input_dir / "launch.sh").write_text(
            "#!/usr/bin/env bash\n"
            "CUDA_VISIBLE_DEVICES=0 python3 train_runner.py --lr 5e-4 --batch-size 32\n",
            encoding="utf-8",
        )

        _run_cli([
            "prepare",
            "--input-dir", str(input_dir),
            "--work-dir", str(work_dir),
            "--output-dir", str(output_dir),
        ])

        extracted = json.loads((work_dir / "extracted_facts.json").read_text(encoding="utf-8"))
        cg = json.loads((work_dir / "conflicts_and_gaps.json").read_text(encoding="utf-8"))
        facts = extracted["facts"]

        # Verify PDF facts were extracted from supplement_protocol.pdf
        pdf_facts = [f for f in facts if f["source_file"] == "supplement_protocol.pdf"]
        assert any(f["canonical_key"] == "temperature" and f["value"] == 37 for f in pdf_facts), (
            f"Expected 37 °C from PDF, got {pdf_facts}"
        )
        assert any(f["canonical_key"] == "ph" and float(f["value"]) == 7.4 for f in pdf_facts), (
            f"Expected pH 7.4 from PDF, got {pdf_facts}"
        )
        assert any(f["fact_type"] == "hardware" and "RTX 4090" in str(f["value"]) for f in pdf_facts)

        # Verify launch.sh CLI override (--lr 5e-4) beats settings.toml (lr = 0.0001) and logs conflict
        lr_conf = next((c for c in cg["conflicts"] if c["canonical_key"] == "learning_rate"), None)
        assert lr_conf is not None
        assert str(lr_conf["precedence_winner"]["value"]) == "5e-4"
        assert lr_conf["precedence_winner"]["authority_tier"] == "cli_script"

        # Verify .env SEED=77 extracted
        assert any(f["canonical_key"] == "random_seed" and str(f["value"]) == "77" for f in facts)
        print("  -> PASS: Raw PDF, Shell CLI override, TOML, and .env extraction verified.")


# ---------------------------------------------------------------------------
# Test 5: V3 Flat Description Dict output_contract + Filename Mirroring + Status Guard
# ---------------------------------------------------------------------------

def test_v3_flat_dict_contract_and_filename_mirroring() -> None:
    print("[TEST 5] Verifying V3 flat-dict output_contract, literal tags, status guard, and filename mirroring...")
    # Ensure real status values and literal metadata tags are NEVER flagged as placeholders
    for real_status in ("completed", "completed_with_author_confirmations", "partial", "blocked", "failed"):
        assert not is_placeholder_descriptor(real_status, "status"), f"False placeholder for status '{real_status}'"
    assert not is_placeholder_descriptor("v3.0", "deliverable_version")
    assert not is_placeholder_descriptor("ch09-eval-tag", "custom_eval_tag")
    assert not is_placeholder_descriptor("md", "format")
    assert not is_placeholder_descriptor(3, "max_retries")
    assert not is_placeholder_descriptor(True, "allow_partial")
    # Ensure schema/type placeholders ARE caught
    for ph in ("string", "array", "object", "复现核查清单", "章节结构", "string (markdown)", None, ""):
        assert is_placeholder_descriptor(ph), f"Failed to detect placeholder '{ph}'"

    with tempfile.TemporaryDirectory(prefix="case5_flat_contract_") as tmp_root:
        root = Path(tmp_root)
        input_dir = root / "input"
        work_dir = root / "work"
        output_dir = root / "output"
        _populate_case1_inputs(input_dir)

        # Overwrite case.json with a V3 flat description dict + literal tags + required_top_level_fields
        flat_case = {
            "case_id": "v3_flat_contract_05",
            "title": "Flat Contract Verification Case",
            "language": "en",
            "output_contract": {
                "methods_draft": "string",
                "experiments_draft": "string (markdown)",
                "parameter_table": "array",
                "reproducibility_checklist": "复现核查清单",
                "sections": "章节结构",
                "deliverable_version": "v3.0",
                "custom_eval_tag": "ch09-eval-tag",
                "max_retries": 2,
                "allow_partial": True,
                "format": "md",
                "required_top_level_fields": ["format", "deliverable_version", "custom_eval_tag"],
            },
        }
        (input_dir / "case.json").write_text(json.dumps(flat_case, ensure_ascii=False, indent=2), encoding="utf-8")
        (input_dir / "task.md").write_text(
            "# Task\nWrite a complete Methods & Experiments section. "
            "Save the final writeup to `/app/output/drafts/methods_and_parameters.md`, "
            "export parameters to `tables/hyperparams_summary.csv`, and skip `../outside.md`.\n",
            encoding="utf-8",
        )

        _run_cli(["prepare", "--input-dir", str(input_dir), "--work-dir", str(work_dir), "--output-dir", str(output_dir)])
        scaffold = json.loads((work_dir / "methods_experiments_draft.json").read_text(encoding="utf-8"))
        clean_draft = _author_clean_case1_draft(scaffold)
        (work_dir / "methods_experiments_draft.json").write_text(
            json.dumps(clean_draft, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        _run_cli(["export", "--input-dir", str(input_dir), "--work-dir", str(work_dir), "--output-dir", str(output_dir)])

        res = json.loads((output_dir / "result.json").read_text(encoding="utf-8"))
        assert res["case_id"] == "v3_flat_contract_05"
        assert res["status"] == "completed_with_author_confirmations"

        # Verify all flat-dict schema keys populated at top level with real data, ZERO null, ZERO leaked placeholders
        assert isinstance(res["methods_draft"], str) and len(res["methods_draft"]) > 80
        assert res["methods_draft"] != "string"
        assert isinstance(res["experiments_draft"], str) and len(res["experiments_draft"]) > 80
        assert isinstance(res["parameter_table"], list) and len(res["parameter_table"]) >= 3
        assert isinstance(res["reproducibility_checklist"], list) and len(res["reproducibility_checklist"]) >= 2
        assert res["reproducibility_checklist"] != "复现核查清单"
        assert isinstance(res["sections"], list) and len(res["sections"]) >= 5
        assert res["sections"] != "章节结构"

        # Verify literal contract metadata tags preserved intact (NOT clobbered by fuzzy aliases!)
        assert res["deliverable_version"] == "v3.0"
        assert res["custom_eval_tag"] == "ch09-eval-tag"
        assert res["max_retries"] == 2
        assert res["allow_partial"] is True
        assert res["format"] == "md"

        for k in ("methods_draft", "experiments_draft", "parameter_table", "reproducibility_checklist", "sections"):
            assert res[k] is not None, f"Null leaked in top-level key '{k}'"

        # Verify requested filename mirroring from task.md + audit_report.md export
        assert (output_dir / "drafts/methods_and_parameters.md").read_bytes() == (output_dir / "methods_and_experiments.md").read_bytes()
        assert (output_dir / "tables/hyperparams_summary.csv").read_bytes() == (output_dir / "parameter_provenance_table.csv").read_bytes()
        assert {"drafts/methods_and_parameters.md", "tables/hyperparams_summary.csv"} <= {d["path"] for d in res["deliverables"]}
        assert not (root / "outside.md").exists() and not (output_dir / "outside.md").exists()
        assert (output_dir / "audit_report.md").exists() and (output_dir / "audit_report.md").stat().st_size > 200
        # Ensure input files were NOT falsely mirrored to output
        assert not (output_dir / "results_baselines.csv").exists()
        print("  -> PASS: Flat-dict output_contract, literal metadata preservation, and filename mirroring verified.")


# ---------------------------------------------------------------------------
# Test 6: V3 JSON Schema Contract + --contract-values Override + Compact < 60 KB result.json
# ---------------------------------------------------------------------------

def test_v3_json_schema_contract_override_and_compact_result() -> None:
    print("[TEST 6] Verifying JSON Schema output_contract, overrides, and protection of large contract answers...")
    with tempfile.TemporaryDirectory(prefix="case6_schema_compact_") as tmp_root:
        root = Path(tmp_root)
        input_dir = root / "input"
        work_dir = root / "work"
        output_dir = root / "output"
        _populate_case1_inputs(input_dir)

        schema_case = {
            "case_id": "v3_json_schema_06",
            "title": "JSON Schema & Compact Result Verification",
            "language": "en",
            "output_contract": {
                "schema": {
                    "type": "object",
                    "required": [
                        "methods_draft",
                        "manuscript",
                        "parameter_table",
                        "experimental_setup",
                        "audit_passed",
                        "parameter_count",
                        "bespoke_question_answer",
                    ],
                    "properties": {
                        "methods_draft": {"type": "string"},
                        "manuscript": {"type": "string"},
                        "parameter_table": {"type": "array"},
                        "experimental_setup": {"type": "object"},
                        "audit_passed": {"type": "boolean"},
                        "parameter_count": {"type": "integer"},
                        "bespoke_question_answer": {"type": "string"},
                    },
                },
            },
        }
        (input_dir / "case.json").write_text(json.dumps(schema_case, indent=2), encoding="utf-8")
        _run_cli(["prepare", "--input-dir", str(input_dir), "--work-dir", str(work_dir), "--output-dir", str(output_dir)])

        scaffold = json.loads((work_dir / "methods_experiments_draft.json").read_text(encoding="utf-8"))
        huge_draft = _author_clean_case1_draft(scaffold)
        # Contract text should survive even when the protected fields alone exceed the size target.
        filler = " Detailed spectroscopic calibration trace confirms stable convergence across folds. " * 450
        huge_draft["prose_sections"]["methods_overview_and_steps"] += filler
        huge_draft["prose_sections"]["experimental_setup_and_regimes"] += filler
        huge_draft["prose_sections"]["datasets_or_materials_description"] += filler
        (work_dir / "methods_experiments_draft.json").write_text(
            json.dumps(huge_draft, ensure_ascii=False, indent=2), encoding="utf-8"
        )

        cv_path = work_dir / "custom_overrides.json"
        cv_path.write_text(
            json.dumps({
                "bespoke_question_answer": "Effective runtime lr=3e-4 from run_train.log:4 overrides config.yaml:10 (0.0001).",
                "extra_eval_note": "Verified via --contract-values",
            }, indent=2),
            encoding="utf-8",
        )

        _run_cli([
            "export",
            "--input-dir", str(input_dir),
            "--work-dir", str(work_dir),
            "--output-dir", str(output_dir),
            "--contract-values", str(cv_path),
        ])

        result_path = output_dir / "result.json"
        result_bytes = result_path.stat().st_size
        assert result_bytes > 60 * 1024

        # Sibling full-text manuscript must retain complete untruncated prose (> 80 KB)
        md_bytes = (output_dir / "methods_and_experiments.md").stat().st_size
        assert md_bytes > 80 * 1024, f"Expected full untruncated sibling manuscript > 80 KB, got {md_bytes} bytes"

        res = json.loads(result_path.read_text(encoding="utf-8"))
        assert isinstance(res["methods_draft"], str) and len(res["methods_draft"]) > 50
        assert isinstance(res["manuscript"], str) and len(res["manuscript"]) > 50
        assert res["manuscript"] == (output_dir / "methods_and_experiments.md").read_text(encoding="utf-8")
        assert huge_draft["prose_sections"]["methods_overview_and_steps"].rstrip() in res["methods_draft"]
        assert isinstance(res["parameter_table"], list) and len(res["parameter_table"]) >= 1
        assert isinstance(res["experimental_setup"], dict) and "training_or_preparation_regime" in res["experimental_setup"]
        assert res["audit_passed"] is True
        assert isinstance(res["parameter_count"], int) and res["parameter_count"] >= 3
        assert res["bespoke_question_answer"].startswith("Effective runtime lr=3e-4")
        assert res["extra_eval_note"] == "Verified via --contract-values"
        structure = res["document_structure"]
        sec3 = next(section for section in structure["sections"] if section["section_id"] == "sec3")
        assert sec3["item_count"] == structure["parameter_table_rows"] == len(res["parameter_table"])
        md_parts = res["manuscript"].split(f"## {sec3['title']}\n", 1)
        table_body = md_parts[1].split("\n## ", 1)[0].strip()
        assert sec3["char_count"] == len(table_body) and 0 < sec3["word_count"] < sec3["char_count"]
        print("  -> PASS: Complete protected answers and section-local table counts verified.")


# ---------------------------------------------------------------------------
# Test 7: Incremental Patch CLI (patch / patch-section / patch-draft) & Non-Blocking Export
# ---------------------------------------------------------------------------

def test_v3_incremental_patch_and_nonblocking_export() -> None:
    print("[TEST 7] Verifying incremental patch CLI, soft/hard audit separation, and non-blocking export...")
    with tempfile.TemporaryDirectory(prefix="case7_patch_nonblock_") as tmp_root:
        root = Path(tmp_root)
        input_dir = root / "input"
        work_dir = root / "work"
        output_dir = root / "output"
        _populate_case1_inputs(input_dir)

        _run_cli(["prepare", "--input-dir", str(input_dir), "--work-dir", str(work_dir), "--output-dir", str(output_dir)])

        # 1) Non-strict audit on unedited scaffold exits 0 and separates HARD vs SOFT findings + writes audit_report.md
        _run_cli(["audit", "--work-dir", str(work_dir)], expect_code=0)
        rep_before = json.loads((work_dir / "audit_report.json").read_text(encoding="utf-8"))
        assert not rep_before["passed"] and rep_before["error_count"] > 0
        assert "four_pillar_summary" in rep_before
        for zh_pillar in ("写得全", "写得准", "做得着", "说得住"):
            assert zh_pillar in rep_before["four_pillar_summary"]
        audit_md = (work_dir / "audit_report.md").read_text(encoding="utf-8")
        assert "写得全" in audit_md and "实际效果" in audit_md

        # 2) Non-blocking export on incomplete draft MUST succeed (exit 0) and write partial result.json + deliverables
        _run_cli(["export", "--input-dir", str(input_dir), "--work-dir", str(work_dir), "--output-dir", str(output_dir)], expect_code=0)
        partial_res = json.loads((output_dir / "result.json").read_text(encoding="utf-8"))
        assert partial_res["status"] == "partial"
        assert partial_res["parse_status"] == "ok" and partial_res["case_status"] == "partial"
        assert partial_res["verification"]["output_contract_integrity"]["status"] == "fail"
        assert partial_res["verification"]["output_contract_integrity"]["hard_audit_error_count"] > 0
        assert partial_res["verification"]["output_contract_integrity"]["leak_count"] == 0
        assert partial_res["audit_passed"] is partial_res["audit_summary"]["passed"] is False
        assert len(partial_res["deliverables"]) >= 5
        assert len(partial_res["manual_review_items"]) > 0
        assert len(partial_res["uncertainty"]) > 0
        assert (output_dir / "audit_report.md").exists()
        _run_cli(["export", "--work-dir", str(work_dir), "--output-dir", str(output_dir), "--formats", "md", "--strict"],
                 expect_code=1)
        _run_cli(["--work-dir", str(work_dir), "--output-dir", str(output_dir), "--formats", "md", "--strict", "--allow-partial"],
                 entrypoint=SCRIPTS_DIR / "export_sections.py")

        # 3) Incrementally patch sections using patch, patch-section, and patch-draft aliases
        scaffold = json.loads((work_dir / "methods_experiments_draft.json").read_text(encoding="utf-8"))
        target_clean = _author_clean_case1_draft(scaffold)

        # Patch 1: method_steps via --patch-file using 'patch-section' alias
        steps_file = work_dir / "p_steps.json"
        steps_file.write_text(json.dumps(target_clean["method_steps"], ensure_ascii=False, indent=2), encoding="utf-8")
        _run_cli(["patch-section", "--work-dir", str(work_dir), "--section", "method_steps", "--patch-file", str(steps_file)])

        # Patch 2: single prose subsection via --text-file (zero JSON escaping!)
        sec1_md = work_dir / "sec1.md"
        sec1_md.write_text(target_clean["prose_sections"]["methods_overview_and_steps"], encoding="utf-8")
        _run_cli([
            "patch",
            "--work-dir", str(work_dir),
            "--section", "prose_sections.methods_overview_and_steps",
            "--text-file", str(sec1_md),
        ])

        # Patch 3: upsert single parameter row by ID via 'patch-draft' alias
        _run_cli([
            "patch-draft",
            "--work-dir", str(work_dir),
            "--section", "parameter_table",
            "--upsert-id", "P01",
            "--json", json.dumps({"notes": "Upserted provenance note [AUTHOR_CONFIRM: CONF_001]"}),
        ])
        patched_mid = json.loads((work_dir / "methods_experiments_draft.json").read_text(encoding="utf-8"))
        p01_row = next(r for r in patched_mid["parameter_table"] if r["param_id"] == "P01")
        assert "Upserted provenance note" in p01_row["notes"]
        # Ensure untouched prose subsections were NOT wiped out
        assert "DRAFT_PLACEHOLDER" in patched_mid["prose_sections"]["experimental_setup_and_regimes"]

        # Patch 4: remaining structured pillars & prose via small bounded JSON patch files
        rest_patch = work_dir / "p_rest.json"
        rest_patch.write_text(
            json.dumps({
                "experimental_setup": target_clean["experimental_setup"],
                "datasets_or_materials": target_clean["datasets_or_materials"],
                "baselines_and_controls": target_clean["baselines_and_controls"],
                "reproducibility_and_limitations": target_clean["reproducibility_and_limitations"],
                "prose_sections": {
                    k: v for k, v in target_clean["prose_sections"].items() if k != "methods_overview_and_steps"
                },
            }, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        _run_cli(["patch", "--work-dir", str(work_dir), "--patch-file", str(rest_patch)])

        # Audit should now PASS with 0 hard errors!
        _run_cli(["audit", "--work-dir", str(work_dir)], expect_code=0)
        rep_after = json.loads((work_dir / "audit_report.json").read_text(encoding="utf-8"))
        assert rep_after["passed"] and rep_after["error_count"] == 0, f"Expected clean audit after patches, got {rep_after['findings']}"
        final_draft = json.loads((work_dir / "methods_experiments_draft.json").read_text(encoding="utf-8"))
        assert sum(1 for c in final_draft["change_log"] if c["action"] == "incremental_patch") == 4
        print("  -> PASS: Incremental patch CLI, HARD/SOFT audit separation, and non-blocking export verified.")


# ---------------------------------------------------------------------------
# Test 8: Polymorphic Input Ingestion (JATS XML, material.json, corpus-manifest, HTML, Multi-PDF, Inline case.json)
# ---------------------------------------------------------------------------

def test_v3_polymorphic_ingestion_and_zero_fake_pages() -> None:
    print("[TEST 8] Verifying polymorphic ingestion (JATS .nxml, material.json, corpus-manifest, HTML, Multi-PDF, inline case.json) & zero fake p.1...")
    import pymupdf  # type: ignore

    with tempfile.TemporaryDirectory(prefix="case8_polymorphic_") as tmp_root:
        root = Path(tmp_root)
        input_dir = root / "input"
        work_dir = root / "work"
        output_dir = root / "output"
        input_dir.mkdir(parents=True, exist_ok=True)

        # Inline protocol inside case.json
        (input_dir / "case.json").write_text(
            json.dumps({
                "case_id": "polymorphic_v3_08",
                "title": "Polymorphic Source Ingestion Case",
                "output_contract": {"format": "md"},
                "protocol_text": "Calcination at 450 °C.\nHold for 2 h.",
                "notes": "Hypothetical reaction at 900 ℃.",
                "context": "Learning rate of 0.5.",
                "settings": {"lr": 0.9},
                "paragraphs": [{"page": 12, "format": "pdf", "text": "Buffer at 12 mM.", "settings": {"lr": 0.8}}],
            }, indent=2),
            encoding="utf-8",
        )
        (input_dir / "task.md").write_text("# Task\nSynthesize methods from polymorphic sources.\n", encoding="utf-8")

        # JATS XML with <sup>, <sub>, <table-wrap>, <fig>, paragraph @id
        (input_dir / "article.nxml").write_text(
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<article><body>\n'
            '  <sec id="s2"><title>Materials and Methods</title>\n'
            '    <p id="m_p2">Models were trained with learning rate of 3×10<sup>-4</sup> in H<sub>2</sub>O buffer at pH 7.4 and 37 °C for 24 h.</p>\n'
            '  </sec>\n'
            '  <table-wrap id="tab1"><caption><p>Baseline comparison</p></caption>\n'
            '    <table><thead><tr><th>Method</th><th>RMSE</th></tr></thead>\n'
            '    <tbody><tr><td>JATS-Baseline</td><td>0.051</td></tr></tbody></table>\n'
            '  </table-wrap>\n'
            '  <fig id="fig1"><label>Figure 1</label><caption><p>Concentration sweep at 25 mM.</p></caption></fig>\n'
            '</body></article>\n',
            encoding="utf-8",
        )

        # material.json with paragraphs (no page field!) and tables
        (input_dir / "material.json").write_text(
            json.dumps({
                "paragraphs": [
                    {"paragraph_id": "mat_p1", "text": "Effective training used batch_size=64, weight_decay=0.01, dropout=0.15."}
                ],
                "tables": [
                    {"table_id": "mat_t1", "headers": ["Model", "F1"], "rows": [["Mat-Baseline", "0.83"]]}
                ],
            }, indent=2),
            encoding="utf-8",
        )

        # corpus-manifest.json
        (input_dir / "corpus-manifest.json").write_text(
            json.dumps({
                "documents": [
                    {"id": "doc_meta_1", "text": "Hardware node: NVIDIA H100 80GB; PyTorch 2.3.0; 3 seeds: 7, 13, 29"}
                ]
            }, indent=2),
            encoding="utf-8",
        )

        # HTML lab protocol note
        (input_dir / "lab_note.html").write_text(
            "<html><body><h2>Centrifugation</h2><p>Spin at 8000 rpm for 10 min with n = 4 replicates.</p></body></html>",
            encoding="utf-8",
        )

        # Multi-PDF (2 PDFs, first has 2 pages)
        doc_a = pymupdf.open()
        p1 = doc_a.new_page()
        p1.insert_text((50, 80), "PDF-A Page 1: Preheating at 120 °C for 1 h.")
        p2 = doc_a.new_page()
        p2.insert_text((50, 80), "PDF-A Page 2: Buffer concentration 50 mM.")
        doc_a.save(str(input_dir / "doc_a.pdf"))
        doc_a.close()

        doc_b = pymupdf.open()
        pb1 = doc_b.new_page()
        pb1.insert_text((50, 80), "PDF-B Page 1: Annealing at 300 °C for 3 h.")
        doc_b.save(str(input_dir / "doc_b.pdf"))
        doc_b.close()

        _run_cli(["prepare", "--input-dir", str(input_dir), "--work-dir", str(work_dir), "--output-dir", str(output_dir)])
        extracted = json.loads((work_dir / "extracted_facts.json").read_text(encoding="utf-8"))
        facts = extracted["facts"]
        inline = [fact for fact in facts if fact["source_file"] == "case.json"]
        assert {fact["locator"] for fact in inline} == {"case.json#protocol_text", "case.json#paragraphs"}
        assert {fact["value"] for fact in inline} == {450, 2, 12}
        assert all(fact["authority_tier"] == "prose_or_draft_note" for fact in inline)

        sources_seen = {f["source_file"] for f in facts}
        for expected_src in ("article.nxml", "material.json", "corpus-manifest.json", "lab_note.html", "case.json", "doc_a.pdf", "doc_b.pdf"):
            assert expected_src in sources_seen, f"Missing extracted facts from polymorphic source '{expected_src}'! Seen: {sources_seen}"

        # Verify JATS sub/sup/formula & paragraph_id preserved cleanly
        jats_facts = [f for f in facts if f["source_file"] == "article.nxml"]
        assert any(f["canonical_key"] == "learning_rate" and f["location_type"] == "jats_paragraph_id" and f["locator"] == "article.nxml#m_p2" for f in jats_facts), (
            f"Expected learning_rate from JATS #m_p2, got {jats_facts}"
        )
        assert any(f["canonical_key"] == "ph" and float(f["value"]) == 7.4 for f in jats_facts)
        assert any(f["location_type"] == "jats_table" and f["raw_key"] == "JATS-Baseline" for f in jats_facts)
        assert any(f["location_type"] == "jats_figure_caption" and f["canonical_key"] == "concentration" for f in jats_facts)

        # CRITICAL ANTI-FABRICATION CHECK: ZERO fake page=1 or p.1 on ANY non-PDF source!
        non_pdf_facts = [f for f in facts if not f["source_file"].lower().endswith(".pdf")]
        assert len(non_pdf_facts) >= 10
        for nf in non_pdf_facts:
            assert nf.get("page") is None, f"Fabricated non-null page on non-PDF fact: {nf}"
            assert "p.1" not in str(nf.get("locator", "")).lower() and "page_1" not in str(nf.get("locator", "")).lower(), (
                f"Fabricated page locator on non-PDF fact: {nf}"
            )
            assert nf.get("location_type") and nf["location_type"] != "pdf_page", f"Wrong location_type on non-PDF fact: {nf}"

        # Verify Multi-PDF real integer pages preserved
        pdf_a_pages = {f["page"] for f in facts if f["source_file"] == "doc_a.pdf"}
        pdf_b_pages = {f["page"] for f in facts if f["source_file"] == "doc_b.pdf"}
        assert pdf_a_pages == {1, 2}, f"Expected pages {{1, 2}} from doc_a.pdf, got {pdf_a_pages}"
        assert pdf_b_pages == {1}, f"Expected page {{1}} from doc_b.pdf, got {pdf_b_pages}"
        assert all(f["location_type"] == "pdf_page" for f in facts if f["source_file"].endswith(".pdf"))
        print(f"  -> PASS: Polymorphic ingestion across 7 source types verified ({len(facts)} facts, 0 fake non-PDF pages).")


# ---------------------------------------------------------------------------
# Test 9: V3.1 Adversarial Regression — List-Shaped output_contract (prepare -> export)
# ---------------------------------------------------------------------------

def test_v31_list_shaped_output_contract() -> None:
    print("[TEST 9] Verifying V3.1 list-shaped output_contract full prepare -> export without crash...")
    with tempfile.TemporaryDirectory(prefix="case9_list_contract_") as tmp_root:
        root = Path(tmp_root)
        input_dir = root / "input"
        work_dir = root / "work"
        output_dir = root / "output"
        _populate_case1_inputs(input_dir)

        list_contract = ["methods_draft", "parameter_table", "uncertainty", "num_trials", "output_files", "deliverable_files", "expected_outputs"]
        case_obj = {
            "case_id": "v31_list_contract_09",
            "title": "List-Shaped Output Contract Case",
            "language": "en",
            "output_contract": list_contract,
        }
        (input_dir / "case.json").write_text(json.dumps(case_obj, indent=2), encoding="utf-8")

        _run_cli(["prepare", "--input-dir", str(input_dir), "--work-dir", str(work_dir), "--output-dir", str(output_dir)])
        early = json.loads((output_dir / "result.json").read_text(encoding="utf-8"))
        assert early["case_id"] == "v31_list_contract_09"
        assert early["output_contract"] == list_contract

        scaffold = json.loads((work_dir / "methods_experiments_draft.json").read_text(encoding="utf-8"))
        clean_draft = _author_clean_case1_draft(scaffold)
        (work_dir / "methods_experiments_draft.json").write_text(
            json.dumps(clean_draft, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        values_file = work_dir / "contract_values.json"
        values_file.write_text(json.dumps({"num_trials": "3"}), encoding="utf-8")
        _run_cli(["export", "--input-dir", str(input_dir), "--work-dir", str(work_dir), "--output-dir", str(output_dir), "--strict"])

        res = json.loads((output_dir / "result.json").read_text(encoding="utf-8"))
        assert res["output_contract"] == list_contract
        assert isinstance(res["methods_draft"], str) and len(res["methods_draft"]) > 80
        assert isinstance(res["parameter_table"], list) and len(res["parameter_table"]) >= 3
        assert isinstance(res["uncertainty"], list)
        assert type(res["num_trials"]) is int and res["num_trials"] == 3
        assert res["output_files"] == res["deliverable_files"] == res["expected_outputs"]
        assert "methods_and_experiments.md" in res["output_files"]
        assert find_contract_placeholder_leaks(case_obj, res) == []
        print("  -> PASS: List-shaped output_contract prepare -> export verified cleanly.")


# ---------------------------------------------------------------------------
# Test 10: V3.1 Adversarial Regression — 5-Class Harbor Flat Placeholders & Array Templates
# ---------------------------------------------------------------------------

def test_v31_harbor_5class_flat_placeholders_and_array_templates() -> None:
    print("[TEST 10] Verifying V3.1 5-class Harbor flat placeholders, array templates, and leak checker...")
    # Class (a): Pipe enums
    for pipe_ph in ("pass|partial|fail", "supported|unsupported|uncertain", "low | medium | high"):
        assert is_placeholder_descriptor(pipe_ph, "verdict"), f"Missed pipe enum placeholder: {pipe_ph}"
    # Class (b): Single-word collection/type nouns on non-literal keys
    for noun in (
        "files", "items", "entries", "records", "notes", "sections", "tables",
        "quotes", "citations", "gaps", "conflicts", "parameters", "paths",
        "path", "text", "markdown", "json",
    ):
        assert is_placeholder_descriptor(noun, "custom_output"), f"Missed single-word noun placeholder: {noun}"
    # Literal tag keys MUST still keep format/version/tag literals intact
    assert not is_placeholder_descriptor("json", "format")
    assert not is_placeholder_descriptor("markdown", "output_format")
    assert not is_placeholder_descriptor("md", "format")
    assert not is_placeholder_descriptor(["md", "tex", "docx"], "format")
    assert not is_placeholder_descriptor("v3.1", "deliverable_version")
    assert not is_placeholder_descriptor("ch09-tag", "custom_eval_tag")
    assert not is_placeholder_descriptor("pass", "verdict")
    assert not is_placeholder_descriptor("supported", "verdict")
    # Class (c): Plus-joined field specs
    for plus_ph in ("source_id + line_number + quote", "source_id + paragraph_id + quote"):
        assert is_placeholder_descriptor(plus_ph, "evidence_locations"), f"Missed plus-joined placeholder: {plus_ph}"
    # Class (d): Short descriptive English phrases
    for phrase_ph in (
        "methods section with steps",
        "extracted parameters with sources",
        "missing items",
        "items not reported",
    ):
        assert is_placeholder_descriptor(phrase_ph, "field"), f"Missed English phrase placeholder: {phrase_ph}"
    # Class (e): Array & object templates
    for arr_ph in ([], ["string"], [{"item": "string", "source": "string"}], [{"k": "string"}]):
        assert is_placeholder_descriptor(arr_ph, "parameters_arr"), f"Missed array template placeholder: {arr_ph}"

    # Verify find_contract_placeholder_leaks catches every leaked class when raw values escape
    leaked_case = {
        "case_id": "leak_probe",
        "output_contract": {
            "methods_draft": "methods section with steps",
            "parameters": "extracted parameters with sources",
            "gaps": "missing items",
            "unreported": "items not reported",
            "artifacts": "files",
            "evidence_locations": "source_id + line_number + quote",
            "verdict": "pass|partial|fail",
            "param_list": ["string"],
            "rows": [{"k": "string"}],
        },
    }
    leaked_result = dict(leaked_case["output_contract"])
    caught = find_contract_placeholder_leaks(leaked_case, leaked_result)
    assert len(caught) == len(leaked_case["output_contract"]), f"Leak checker missed placeholders: {caught}"
    array_case = {"output_contract": {"properties": {"rows": {"type": "array", "description": "A list of verified rows"}}}}
    default_res = preserve_output_contract(array_case, {}, contract_values={"rows": "A list of verified rows"})
    assert find_contract_placeholder_leaks(array_case, default_res)

    # Verify pipe-enum verdict alignment for supported|unsupported|uncertain
    supported_res = preserve_output_contract(
        {"case_id": "enum_probe", "output_contract": {"verdict": "supported|unsupported|uncertain"}},
        {"status": "completed", "summary": "Done", "audit_summary": {"passed": True}},
    )
    assert supported_res["verdict"] == "supported"
    assert find_contract_placeholder_leaks(
        {"case_id": "enum_probe", "output_contract": {"verdict": "supported|unsupported|uncertain"}},
        supported_res,
    ) == []

    # Full end-to-end prepare -> export on 5-class Harbor flat contract + array templates
    with tempfile.TemporaryDirectory(prefix="case10_harbor_flat_") as tmp_root:
        root = Path(tmp_root)
        input_dir = root / "input"
        work_dir = root / "work"
        output_dir = root / "output"
        _populate_case1_inputs(input_dir)

        harbor_case = {
            "case_id": "v31_harbor_flat_10",
            "title": "Harbor 5-Class Flat Contract Stress Case",
            "language": "en",
            "output_contract": {
                "methods_draft": "methods section with steps",
                "parameters": "extracted parameters with sources",
                "gaps": "missing items",
                "unreported": "items not reported",
                "artifacts": "files",
                "evidence_locations": "source_id + line_number + quote",
                "verdict": "pass|partial|fail",
                "parameters_arr": [],
                "param_list": ["string"],
                "rows": [{"k": "string"}],
                "detection_limit": "string",
                "english_answer": "summary of findings",
                "chinese_answer": "跨文件参数冲突摘要",
                **{alias: "boolean" for alias in AUDIT_BOOL_ALIASES},
                "format": "md",
                "deliverable_version": "v3.1",
                "custom_eval_tag": "harbor-5class-check",
                "required_top_level_fields": ["format", "deliverable_version", "custom_eval_tag"],
            },
        }
        (input_dir / "case.json").write_text(json.dumps(harbor_case, indent=2), encoding="utf-8")

        _run_cli(["prepare", "--input-dir", str(input_dir), "--work-dir", str(work_dir), "--output-dir", str(output_dir)])
        scaffold = json.loads((work_dir / "methods_experiments_draft.json").read_text(encoding="utf-8"))
        clean_draft = _author_clean_case1_draft(scaffold)
        (work_dir / "methods_experiments_draft.json").write_text(
            json.dumps(clean_draft, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        values_file = work_dir / "contract_values.json"
        answers = {
            "parameters_arr": clean_draft["parameter_table"],
            "param_list": clean_draft["parameter_table"],
            "rows": [{"k": ["valid", "TBD"]}],
            "english_answer": "Summary of parameters reconciled from config.yaml",
            "chinese_answer": "未发现跨文件参数冲突",
            **{alias: True for alias in AUDIT_BOOL_ALIASES},
        }
        values_file.write_text(json.dumps(answers, ensure_ascii=False), encoding="utf-8")
        export = ["export", "--input-dir", str(input_dir), "--work-dir", str(work_dir), "--output-dir", str(output_dir), "--strict"]
        _run_cli(export, expect_code=1)

        failed = json.loads((output_dir / "result.json").read_text(encoding="utf-8"))
        assert failed["parse_status"] == "ok"
        assert failed["status"] == failed["case_status"] == "partial"
        assert failed["detection_limit"] is None
        assert failed["verification"]["status"] == "fail"
        integrity = failed["verification"]["output_contract_integrity"]
        assert integrity["status"] == "fail" and integrity["hard_audit_error_count"] == 0
        assert integrity["leak_count"] == 2 and integrity["unresolved_placeholders"] == failed["audit_summary"]["contract_placeholder_leaks"]
        assert all(failed[alias] is False for alias in AUDIT_BOOL_ALIASES)
        assert failed["audit_summary"]["passed"] is False
        assert len(failed["verification"]) == 10
        assert all(message in failed["missing_information"] for message in integrity["unresolved_placeholders"])
        assert (output_dir / "methods_and_experiments.md").exists()
        assert any("'rows'" in message for message in integrity["unresolved_placeholders"])
        _run_cli([*export, "--allow-partial"])

        answers.update(rows=[{"k": "Source-backed comparison row."}],
                       detection_limit="The supplied artifacts do not report a detection limit.")
        values_file.write_text(json.dumps(answers, ensure_ascii=False), encoding="utf-8")
        _run_cli(export)

        res = json.loads((output_dir / "result.json").read_text(encoding="utf-8"))
        assert find_contract_placeholder_leaks(harbor_case, res) == []
        assert res["audit_summary"]["contract_placeholder_leaks"] == []

        assert isinstance(res["methods_draft"], str) and len(res["methods_draft"]) > 80
        assert res["methods_draft"] != "methods section with steps"
        assert isinstance(res["parameters"], list) and len(res["parameters"]) >= 3
        assert isinstance(res["gaps"], list) and len(res["gaps"]) >= 1
        assert isinstance(res["unreported"], list) and len(res["unreported"]) >= 1
        assert isinstance(res["artifacts"], list) and len(res["artifacts"]) >= 5
        assert isinstance(res["evidence_locations"], list) and len(res["evidence_locations"]) >= 3
        assert res["verdict"] == "pass"
        assert isinstance(res["parameters_arr"], list) and len(res["parameters_arr"]) >= 3
        assert isinstance(res["param_list"], list) and len(res["param_list"]) >= 3
        assert res["param_list"] != ["string"]
        assert res["rows"] == answers["rows"]
        assert res["english_answer"] == answers["english_answer"]
        assert res["chinese_answer"] == answers["chinese_answer"]
        assert res["verification"]["status"] == "pass"
        # Literal tags preserved intact
        assert res["format"] == "md"
        assert res["deliverable_version"] == "v3.1"
        assert res["custom_eval_tag"] == "harbor-5class-check"
        print("  -> PASS: All 5 Harbor flat-contract placeholder classes & array templates resolved with 0 leaks.")


# ---------------------------------------------------------------------------
# Test 11: V3.1 Adversarial Regression — Scalar/Bool Fuzzy Ban & --contract-values Coercion
# ---------------------------------------------------------------------------

def test_exact_contract_mapping_and_value_coercion() -> None:
    print("[TEST 11] Verifying exact contract aliases and safe --contract-values coercion...")
    rich_pool_zero_conflicts = {
        "manuscript": "## Methods\nFull grounded methods prose.",
        "parameter_table": [{"canonical_key": "learning_rate", "value": "3e-4"}],
        "parameter_count": 1,
        "fact_count": 12,
        "limitations": [{"limitation_id": "LIM1", "failure_scenario": "OOD molecules"}],
        "conflicts": [],
        "audit_summary": {"passed": True, "error_count": 0},
        "audit_passed": True,
        "change_records": [{"action": "patch_1"}, {"action": "patch_2"}],
    }
    rich_pool_with_conflict = {
        **rich_pool_zero_conflicts,
        "conflicts": [{"conflict_id": "CONF_001", "canonical_key": "learning_rate"}],
    }

    for bad_key in (
        "is_parameter_verified", "limitation_severity_score", "is_conflict_free",
        "is_manuscript_corrupted", "has_unresolved_audit_errors", "change_ratio", "detection_limit",
    ):
        assert _lookup_semantic_value(bad_key, rich_pool_zero_conflicts) == (False, None)
        assert _lookup_semantic_value(bad_key, rich_pool_with_conflict) == (False, None)

    # Exact scalar aliases MUST still map cleanly
    assert _lookup_semantic_value("audit_passed", rich_pool_zero_conflicts) == (True, True)
    assert _lookup_semantic_value("parameter_count", rich_pool_zero_conflicts) == (True, 1)
    assert _lookup_semantic_value("fact_count", rich_pool_zero_conflicts) == (True, 12)

    scalar_case = {
        "case_id": "v31_scalar_ban_11",
        "output_contract": {
            "properties": {
                "is_parameter_verified": {"type": "boolean"},
                "limitation_severity_score": {"type": "number"},
                "is_conflict_free": {"type": "boolean"},
                "is_manuscript_corrupted": {"type": "boolean"},
                "has_unresolved_audit_errors": {"type": "boolean"},
                "change_ratio": {"type": "number"},
                "retry_count": {"type": "integer"},
                "audit_passed": {"type": "boolean"},
                "parameter_count": {"type": "integer"},
            }
        },
    }
    # Each unanswered custom field keeps its key and a pending marker.
    res_unmapped = preserve_output_contract(
        scalar_case,
        {"status": "completed", "summary": "Clean run", "conflicts": [], "audit_summary": {"passed": True}},
        semantic_pool=rich_pool_zero_conflicts,
    )
    assert res_unmapped["audit_passed"] is True
    assert res_unmapped["parameter_count"] == 1
    pending = set(res_unmapped["audit_summary"].get("pending_contract_fields") or [])
    for expected_pending in (
        "is_parameter_verified",
        "limitation_severity_score",
        "is_conflict_free",
        "is_manuscript_corrupted",
        "has_unresolved_audit_errors",
        "change_ratio",
    ):
        assert expected_pending in pending, f"Expected '{expected_pending}' in pending_contract_fields, got {pending}"
        assert res_unmapped[expected_pending] is None

    # Even with non-empty conflicts, is_conflict_free MUST NOT be inverted to True!
    res_with_conf = preserve_output_contract(
        scalar_case,
        {
            "status": "completed",
            "summary": "Conflict run",
            "conflicts": rich_pool_with_conflict["conflicts"],
            "audit_summary": {"passed": True},
        },
        semantic_pool=rich_pool_with_conflict,
    )
    assert res_with_conf["is_conflict_free"] is None
    assert "is_conflict_free" in (res_with_conf["audit_summary"].get("pending_contract_fields") or [])

    # Safe string coercion via --contract-values end-to-end CLI export
    with tempfile.TemporaryDirectory(prefix="case11_coercion_") as tmp_root:
        root = Path(tmp_root)
        input_dir = root / "input"
        work_dir = root / "work"
        output_dir = root / "output"
        _populate_case1_inputs(input_dir)
        (input_dir / "case.json").write_text(json.dumps(scalar_case, indent=2), encoding="utf-8")

        _run_cli(["prepare", "--input-dir", str(input_dir), "--work-dir", str(work_dir), "--output-dir", str(output_dir)])
        scaffold = json.loads((work_dir / "methods_experiments_draft.json").read_text(encoding="utf-8"))
        clean_draft = _author_clean_case1_draft(scaffold)
        (work_dir / "methods_experiments_draft.json").write_text(
            json.dumps(clean_draft, ensure_ascii=False, indent=2), encoding="utf-8"
        )

        cv_path = work_dir / "scalar_overrides.json"
        cv_path.write_text(
            json.dumps({
                "is_parameter_verified": "false",
                "is_conflict_free": "true",
                "is_manuscript_corrupted": "0",
                "has_unresolved_audit_errors": "no",
                "retry_count": "12",
                "limitation_severity_score": "9.5",
                "change_ratio": "0.25",
            }, indent=2),
            encoding="utf-8",
        )
        _run_cli([
            "export",
            "--input-dir", str(input_dir),
            "--work-dir", str(work_dir),
            "--output-dir", str(output_dir),
            "--contract-values", str(cv_path),
        ])

        res_cli = json.loads((output_dir / "result.json").read_text(encoding="utf-8"))
        assert res_cli["is_parameter_verified"] is False
        assert res_cli["is_conflict_free"] is True
        assert res_cli["is_manuscript_corrupted"] is False
        assert res_cli["has_unresolved_audit_errors"] is False
        assert type(res_cli["retry_count"]) is int and res_cli["retry_count"] == 12
        assert type(res_cli["limitation_severity_score"]) is float and res_cli["limitation_severity_score"] == 9.5
        assert type(res_cli["change_ratio"]) is float and res_cli["change_ratio"] == 0.25
        assert res_cli["audit_passed"] is True
        assert isinstance(res_cli["parameter_count"], int) and res_cli["parameter_count"] >= 3
        assert "pending_contract_fields" not in res_cli["audit_summary"]
        assert find_contract_placeholder_leaks(scalar_case, res_cli) == []
        print("  -> PASS: Exact mapping and --contract-values string coercion ('false'/'12'/'9.5') verified.")


# ---------------------------------------------------------------------------
# Test 12: Adversarial Regression — Source Locator Line/Key/File Provenance
# ---------------------------------------------------------------------------

def test_v32_source_locator_provenance_regression() -> None:
    print("[TEST 12] Verifying Axis 2 source_locator line-bounds, line-content, key-path, file, and fact_id provenance...")

    # 1) Unit checks for structured _parse_source_locator and multi-locator parser
    assert _parse_source_locator("config.yaml:3") == {
        "raw": "config.yaml:3", "file": "config.yaml", "line_start": 3, "line_end": None, "fragment": ""
    }
    assert _parse_source_locator("config.yaml:3-5") == {
        "raw": "config.yaml:3-5", "file": "config.yaml", "line_start": 3, "line_end": 5, "fragment": ""
    }
    assert _parse_source_locator("config.yaml:L3") == {
        "raw": "config.yaml:L3", "file": "config.yaml", "line_start": 3, "line_end": None, "fragment": ""
    }
    assert _parse_source_locator("config.yaml#L3") == {
        "raw": "config.yaml#L3", "file": "config.yaml", "line_start": 3, "line_end": None, "fragment": ""
    }
    assert _parse_source_locator("config.yaml#L3-L5") == {
        "raw": "config.yaml#L3-L5", "file": "config.yaml", "line_start": 3, "line_end": 5, "fragment": ""
    }
    assert _parse_source_locator("config.yaml#data.split") == {
        "raw": "config.yaml#data.split", "file": "config.yaml", "line_start": None, "line_end": None, "fragment": "data.split"
    }
    assert _parse_source_locator("paper.tex#sec:methods") == {
        "raw": "paper.tex#sec:methods", "file": "paper.tex", "line_start": None, "line_end": None, "fragment": "sec:methods"
    }
    assert _parse_source_locator("config.yaml:3#dataset.split_ratio") == {
        "raw": "config.yaml:3#dataset.split_ratio", "file": "config.yaml", "line_start": 3, "line_end": None, "fragment": "dataset.split_ratio"
    }
    multi_semi = _parse_source_locators("config.yaml:3; run_train.log:4")
    assert len(multi_semi) == 2 and multi_semi[0]["file"] == "config.yaml" and multi_semi[1]["file"] == "run_train.log"
    multi_comma = _parse_source_locators("config.yaml:3, train.py:18")
    assert len(multi_comma) == 2 and multi_comma[0]["line_start"] == 3 and multi_comma[1]["line_start"] == 18

    # 2) End-to-end adversarial mutations on valid Case 1 draft (split_ratio '80/10/10' from 13-line config.yaml:3)
    with tempfile.TemporaryDirectory(prefix="case12_locator_prov_") as tmp_root:
        root = Path(tmp_root)
        input_dir = root / "input"
        work_dir = root / "work"
        output_dir = root / "output"
        _populate_case1_inputs(input_dir)
        assert len((input_dir / "config.yaml").read_text(encoding="utf-8").splitlines()) == 13

        _run_cli(["prepare", "--input-dir", str(input_dir), "--work-dir", str(work_dir), "--output-dir", str(output_dir)])
        scaffold = json.loads((work_dir / "methods_experiments_draft.json").read_text(encoding="utf-8"))
        clean_draft = _author_clean_case1_draft(scaffold)
        draft_path = work_dir / "methods_experiments_draft.json"

        split_idx = next(
            i for i, r in enumerate(clean_draft["parameter_table"])
            if r["canonical_key"] == "split_ratio" and str(r["value"]) == "80/10/10"
        )
        expected_loc = f"parameter_table[{split_idx}](split_ratio)"

        def _audit_mutated(mutated_draft: dict[str, Any], expect_code: int) -> dict[str, Any]:
            draft_path.write_text(json.dumps(mutated_draft, ensure_ascii=False, indent=2), encoding="utf-8")
            _run_cli(["audit", "--work-dir", str(work_dir), "--strict"], expect_code=expect_code)
            return json.loads((work_dir / "audit_report.json").read_text(encoding="utf-8"))

        # (a) Original valid locators PASS with 0 HARD findings
        for valid_loc in (
            "config.yaml:3#dataset.split_ratio",
            "config.yaml:3",
            "config.yaml:L3",
            "config.yaml#L3",
            "config.yaml#dataset.split_ratio",
        ):
            d_ok = copy.deepcopy(clean_draft)
            d_ok["parameter_table"][split_idx]["source_locator"] = valid_loc
            rep_ok = _audit_mutated(d_ok, expect_code=0)
            assert rep_ok["passed"] and rep_ok["error_count"] == 0, (
                f"Valid locator '{valid_loc}' unexpectedly failed: {rep_ok['findings']}"
            )

        # (b) Out-of-range line: config.yaml:99999 -> HARD SOURCE_LOCATOR_LINE_OUT_OF_RANGE pinpointing split_ratio
        d_oob = copy.deepcopy(clean_draft)
        d_oob["parameter_table"][split_idx]["source_locator"] = "config.yaml:99999"
        rep_oob = _audit_mutated(d_oob, expect_code=1)
        assert not rep_oob["passed"]
        assert not rep_oob["axes"]["ZERO_FABRICATED_PARAMETERS_AND_PROVENANCE"]["passed"]
        oob_hits = [
            f for f in rep_oob["findings"]
            if f["tier"] == "HARD"
            and f["code"] == "SOURCE_LOCATOR_LINE_OUT_OF_RANGE"
            and f["location"] == expected_loc
        ]
        assert oob_hits, f"Expected SOURCE_LOCATOR_LINE_OUT_OF_RANGE at {expected_loc}, got {rep_oob['findings']}"
        assert "13" in oob_hits[0]["message"], f"Expected total line count (13) in message: {oob_hits[0]}"

        # Also catch zero/inverted line ranges (config.yaml:0 and config.yaml:5-3)
        for bad_range in ("config.yaml:0", "config.yaml:5-3", "config.yaml#L99999"):
            d_br = copy.deepcopy(clean_draft)
            d_br["parameter_table"][split_idx]["source_locator"] = bad_range
            rep_br = _audit_mutated(d_br, expect_code=1)
            assert any(
                f["tier"] == "HARD" and f["code"] == "SOURCE_LOCATOR_LINE_OUT_OF_RANGE" and f["location"] == expected_loc
                for f in rep_br["findings"]
            ), f"Failed to catch out-of-range '{bad_range}': {rep_br['findings']}"

        # (c) In-bounds WRONG lines: section parent header config.yaml:1 ('dataset:') & unrelated param config.yaml:5 ('hidden_dim: 256')
        for wrong_line in ("config.yaml:1", "config.yaml:5", "config.yaml:1-2"):
            d_wl = copy.deepcopy(clean_draft)
            d_wl["parameter_table"][split_idx]["source_locator"] = wrong_line
            rep_wl = _audit_mutated(d_wl, expect_code=1)
            assert not rep_wl["passed"]
            assert any(
                f["tier"] == "HARD"
                and f["code"] == "SOURCE_LOCATOR_LINE_MISMATCH"
                and f["location"] == expected_loc
                for f in rep_wl["findings"]
            ), f"Expected SOURCE_LOCATOR_LINE_MISMATCH for '{wrong_line}' at {expected_loc}, got {rep_wl['findings']}"

        # (d) Wrong existing file (run_train.log:1 does NOT contain 80/10/10) — both without and with fact_id
        d_wf_nofid = copy.deepcopy(clean_draft)
        d_wf_nofid["parameter_table"][split_idx]["source_locator"] = "run_train.log:1"
        d_wf_nofid["parameter_table"][split_idx]["fact_id"] = ""
        rep_wf_nofid = _audit_mutated(d_wf_nofid, expect_code=1)
        assert not rep_wf_nofid["passed"]
        assert any(
            f["tier"] == "HARD"
            and f["code"] == "SOURCE_LOCATOR_FILE_MISMATCH"
            and f["location"] == expected_loc
            for f in rep_wf_nofid["findings"]
        ), f"Expected SOURCE_LOCATOR_FILE_MISMATCH for run_train.log:1 at {expected_loc}, got {rep_wf_nofid['findings']}"

        d_wf_fid = copy.deepcopy(clean_draft)
        d_wf_fid["parameter_table"][split_idx]["source_locator"] = "run_train.log:1"
        rep_wf_fid = _audit_mutated(d_wf_fid, expect_code=1)
        assert not rep_wf_fid["passed"]
        wf_codes = {f["code"] for f in rep_wf_fid["findings"] if f["tier"] == "HARD" and f["location"] == expected_loc}
        assert "SOURCE_LOCATOR_FILE_MISMATCH" in wf_codes and "FACT_ID_MISMATCH" in wf_codes, (
            f"Expected SOURCE_LOCATOR_FILE_MISMATCH + FACT_ID_MISMATCH at {expected_loc}, got {rep_wf_fid['findings']}"
        )

        # (e) Wrong fragment / key path (both fragment-only and line+wrong-fragment)
        for bad_frag in ("config.yaml#dataset.wrong_key", "config.yaml:3#dataset.wrong_key"):
            d_kf = copy.deepcopy(clean_draft)
            d_kf["parameter_table"][split_idx]["source_locator"] = bad_frag
            rep_kf = _audit_mutated(d_kf, expect_code=1)
            assert not rep_kf["passed"]
            assert any(
                f["tier"] == "HARD"
                and f["code"] == "SOURCE_LOCATOR_KEY_MISMATCH"
                and f["location"] == expected_loc
                for f in rep_kf["findings"]
            ), f"Expected SOURCE_LOCATOR_KEY_MISMATCH for '{bad_frag}' at {expected_loc}, got {rep_kf['findings']}"

        # (f) Same-file wrong fact_id mismatch (hidden_dim's fact_id attached to split_ratio row)
        other_row = next(r for r in clean_draft["parameter_table"] if r["canonical_key"] == "hidden_dim")
        d_fmis = copy.deepcopy(clean_draft)
        d_fmis["parameter_table"][split_idx]["fact_id"] = other_row["fact_id"]
        rep_fmis = _audit_mutated(d_fmis, expect_code=1)
        assert any(
            f["tier"] == "HARD" and f["code"] == "FACT_ID_MISMATCH" and f["location"] == expected_loc
            for f in rep_fmis["findings"]
        ), f"Expected FACT_ID_MISMATCH at {expected_loc}, got {rep_fmis['findings']}"

    # 3) Multi-line YAML parent-key block check: 'split:' parent key passes for 80/10/10, while 'dataset:' parent key fails
    with tempfile.TemporaryDirectory(prefix="case12_yaml_block_") as tmp_root:
        root = Path(tmp_root)
        input_dir = root / "input"
        work_dir = root / "work"
        output_dir = root / "output"
        _populate_case1_inputs(input_dir)
        (input_dir / "config.yaml").write_text(
            "dataset:\n"
            "  name: VibMolSpec\n"
            "  split:\n"
            "    train: 0.8\n"
            "    val: 0.1\n"
            "    test: 0.1\n"
            "model:\n"
            "  hidden_dim: 256\n"
            "  num_layers: 6\n"
            "  dropout: 0.15\n"
            "training:\n"
            "  lr: 0.0001\n"
            "  batch_size: 64\n"
            "  epochs: 100\n"
            "  weight_decay: 0.01\n"
            "  patience: 10\n",
            encoding="utf-8",
        )
        _run_cli(["prepare", "--input-dir", str(input_dir), "--work-dir", str(work_dir), "--output-dir", str(output_dir)])
        scaffold = json.loads((work_dir / "methods_experiments_draft.json").read_text(encoding="utf-8"))
        d_blk = _author_clean_case1_draft(scaffold)
        d_blk["parameter_table"].append({
            "param_id": "P99",
            "canonical_key": "split_ratio",
            "name": "Dataset split ratio",
            "symbol": "r_{\\text{split}}",
            "value": "80/10/10",
            "unit": "ratio",
            "target_scope": "dataset",
            "fact_id": "",
            "source_locator": "config.yaml:3",
            "conflict_id": "",
            "notes": "",
            "status": "verified",
        })
        draft_path = work_dir / "methods_experiments_draft.json"
        # Citing line 3 ('  split:') or range 3-6 or fragment #dataset.split must PASS
        for ok_blk_loc in ("config.yaml:3", "config.yaml:3-6", "config.yaml#dataset.split"):
            d_blk["parameter_table"][-1]["source_locator"] = ok_blk_loc
            draft_path.write_text(json.dumps(d_blk, ensure_ascii=False, indent=2), encoding="utf-8")
            _run_cli(["audit", "--work-dir", str(work_dir), "--strict"], expect_code=0)
        # Citing line 1 ('dataset:') must FAIL with SOURCE_LOCATOR_LINE_MISMATCH
        d_blk["parameter_table"][-1]["source_locator"] = "config.yaml:1"
        draft_path.write_text(json.dumps(d_blk, ensure_ascii=False, indent=2), encoding="utf-8")
        _run_cli(["audit", "--work-dir", str(work_dir), "--strict"], expect_code=1)
        rep_blk = json.loads((work_dir / "audit_report.json").read_text(encoding="utf-8"))
        blk_idx = len(d_blk["parameter_table"]) - 1
        assert any(
            f["tier"] == "HARD"
            and f["code"] == "SOURCE_LOCATOR_LINE_MISMATCH"
            and f["location"] == f"parameter_table[{blk_idx}](split_ratio)"
            for f in rep_blk["findings"]
        ), f"Expected SOURCE_LOCATOR_LINE_MISMATCH for 'dataset:' header, got {rep_blk['findings']}"

    print("  -> PASS: Source locator line-bounds, line-content, key-path, file, fact_id, and YAML block provenance verified.")


# ---------------------------------------------------------------------------
# Test 13: P1/P2 Regression — Structured #key.path Alignment & Multi-Locator Validation
# ---------------------------------------------------------------------------

def test_v33_fragment_key_alignment_and_multilocator_regression() -> None:
    print("[TEST 13] Verifying P1 (#key.path param-key alignment) and P2 (exhaustive multi-locator validation)...")
    with tempfile.TemporaryDirectory(prefix="case13_p1_p2_reg_") as tmp_root:
        root = Path(tmp_root)
        input_dir = root / "input"
        work_dir = root / "work"
        output_dir = root / "output"
        _populate_case1_inputs(input_dir)

        # Extend config.yaml with training.num_workers = 8 alongside training.batch_size = 64
        cfg_text = (input_dir / "config.yaml").read_text(encoding="utf-8")
        (input_dir / "config.yaml").write_text(cfg_text + "  num_workers: 8\n", encoding="utf-8")

        # Add a markdown note with an anchored section containing both batch_size and num_workers
        (input_dir / "notes.md").write_text(
            "## training_params\n"
            "batch_size = 64\n"
            "num_workers = 8\n",
            encoding="utf-8",
        )

        _run_cli(["prepare", "--input-dir", str(input_dir), "--work-dir", str(work_dir), "--output-dir", str(output_dir)])
        extracted = json.loads((work_dir / "extracted_facts.json").read_text(encoding="utf-8"))
        scaffold = json.loads((work_dir / "methods_experiments_draft.json").read_text(encoding="utf-8"))
        clean_draft = _author_clean_case1_draft(scaffold)
        draft_path = work_dir / "methods_experiments_draft.json"

        nw_idx = next(i for i, r in enumerate(clean_draft["parameter_table"]) if r["canonical_key"] == "num_workers")
        bs_idx = next(i for i, r in enumerate(clean_draft["parameter_table"]) if r["canonical_key"] == "batch_size")
        split_idx = next(
            i for i, r in enumerate(clean_draft["parameter_table"])
            if r["canonical_key"] == "split_ratio" and str(r["value"]) == "80/10/10"
        )
        nw_loc = f"parameter_table[{nw_idx}](num_workers)"
        split_loc = f"parameter_table[{split_idx}](split_ratio)"

        bs_cfg_fact = next(
            f for f in extracted["facts"]
            if f["source_file"] == "config.yaml" and f["canonical_key"] == "batch_size"
        )

        def _audit(mutated: dict[str, Any], expect_code: int) -> dict[str, Any]:
            draft_path.write_text(json.dumps(mutated, ensure_ascii=False, indent=2), encoding="utf-8")
            _run_cli(["audit", "--work-dir", str(work_dir), "--strict"], expect_code=expect_code)
            return json.loads((work_dir / "audit_report.json").read_text(encoding="utf-8"))

        # --- Bug 1 (P1): Legitimate #key.path & alias matches MUST PASS ---
        d_valid_frag = copy.deepcopy(clean_draft)
        d_valid_frag["parameter_table"][nw_idx]["value"] = 8
        d_valid_frag["parameter_table"][nw_idx]["source_locator"] = "config.yaml#training.num_workers"
        d_valid_frag["parameter_table"][nw_idx]["fact_id"] = ""
        d_valid_frag["parameter_table"][bs_idx]["value"] = 64
        d_valid_frag["parameter_table"][bs_idx]["source_locator"] = "config.yaml#training.batch_size"
        d_valid_frag["parameter_table"][bs_idx]["fact_id"] = ""
        rep_vf = _audit(d_valid_frag, expect_code=0)
        assert rep_vf["passed"] and rep_vf["error_count"] == 0, f"Valid #key.path failed: {rep_vf['findings']}"

        # Legitimate alias match: workers <-> training.num_workers and text anchor notes.md#training_params
        d_alias = copy.deepcopy(d_valid_frag)
        d_alias["parameter_table"][nw_idx]["canonical_key"] = "workers"
        d_alias["parameter_table"][nw_idx]["source_locator"] = "config.yaml#training.num_workers"
        rep_al = _audit(d_alias, expect_code=0)
        assert rep_al["passed"] and rep_al["error_count"] == 0, f"Valid alias failed: {rep_al['findings']}"

        d_anchor_ok = copy.deepcopy(d_valid_frag)
        d_anchor_ok["parameter_table"][nw_idx]["source_locator"] = "notes.md#training_params"
        rep_ao = _audit(d_anchor_ok, expect_code=0)
        assert rep_ao["passed"] and rep_ao["error_count"] == 0, f"Valid text anchor failed: {rep_ao['findings']}"

        # --- Bug 1 (P1a): num_workers = 64 -> config.yaml#training.batch_size with fact_id = "" MUST FAIL ---
        d_p1a = copy.deepcopy(clean_draft)
        d_p1a["parameter_table"][nw_idx]["value"] = 64
        d_p1a["parameter_table"][nw_idx]["source_locator"] = "config.yaml#training.batch_size"
        d_p1a["parameter_table"][nw_idx]["fact_id"] = ""
        d_p1a["parameter_table"][nw_idx]["status"] = "verified"
        rep_p1a = _audit(d_p1a, expect_code=1)
        assert not rep_p1a["passed"]
        assert any(
            f["tier"] == "HARD"
            and f["severity"] == "ERROR"
            and f["code"] == "SOURCE_LOCATOR_KEY_MISMATCH"
            and f["location"] == nw_loc
            for f in rep_p1a["findings"]
        ), f"P1a expected SOURCE_LOCATOR_KEY_MISMATCH at {nw_loc}, got {rep_p1a['findings']}"

        # Verify non-blocking export NEVER marks this failed row as 'verified' cleanly
        _run_cli([
            "export",
            "--input-dir", str(input_dir),
            "--work-dir", str(work_dir),
            "--output-dir", str(output_dir),
            "--formats", "md",
        ])
        res_p1a = json.loads((output_dir / "result.json").read_text(encoding="utf-8"))
        assert res_p1a["status"] == "partial" and res_p1a["audit_summary"]["passed"] is False
        with (output_dir / "parameter_provenance_table.csv").open("r", encoding="utf-8") as fh:
            nw_csv_row = next(r for r in csv.DictReader(fh) if r["canonical_key"] == "num_workers")
        assert nw_csv_row["status"] != "verified", f"Failed provenance row exported as verified: {nw_csv_row}"

        # --- Bug 1 (P1b): num_workers = 64 -> config.yaml#training.batch_size with batch_size's fact_id MUST FAIL ---
        d_p1b = copy.deepcopy(d_p1a)
        d_p1b["parameter_table"][nw_idx]["fact_id"] = bs_cfg_fact["fact_id"]
        rep_p1b = _audit(d_p1b, expect_code=1)
        assert not rep_p1b["passed"]
        p1b_codes = {f["code"] for f in rep_p1b["findings"] if f["tier"] == "HARD" and f["location"] == nw_loc}
        assert "SOURCE_LOCATOR_KEY_MISMATCH" in p1b_codes and "FACT_ID_MISMATCH" in p1b_codes, (
            f"P1b expected SOURCE_LOCATOR_KEY_MISMATCH + FACT_ID_MISMATCH at {nw_loc}, got {rep_p1b['findings']}"
        )

        # --- Bug 1 (P1c): text anchor notes.md#training_params MUST reject num_workers = 64 (even though batch_size=64 is there) ---
        d_p1c = copy.deepcopy(d_p1a)
        d_p1c["parameter_table"][nw_idx]["source_locator"] = "notes.md#training_params"
        rep_p1c = _audit(d_p1c, expect_code=1)
        assert not rep_p1c["passed"]
        assert any(
            f["tier"] == "HARD" and f["location"] == nw_loc for f in rep_p1c["findings"]
        ), f"P1c failed to reject mismatched value in text anchor: {rep_p1c['findings']}"

        # --- Bug 2 (P2): Multi-locator MUST validate EVERY cited locator (no short-circuiting) ---
        for bad_multi in (
            "config.yaml:3; config.yaml:5",
            "config.yaml:5; config.yaml:3",
            "config.yaml:3, config.yaml:5",
        ):
            d_m = copy.deepcopy(clean_draft)
            d_m["parameter_table"][split_idx]["source_locator"] = bad_multi
            rep_m = _audit(d_m, expect_code=1)
            assert not rep_m["passed"], f"Multi-locator '{bad_multi}' unexpectedly passed!"
            m_hits = [
                f for f in rep_m["findings"]
                if f["tier"] == "HARD"
                and f["code"] == "SOURCE_LOCATOR_LINE_MISMATCH"
                and f["location"] == split_loc
                and "config.yaml:5" in f["message"]
            ]
            assert m_hits, f"Expected HARD SOURCE_LOCATOR_LINE_MISMATCH naming 'config.yaml:5' for '{bad_multi}', got {rep_m['findings']}"

        # Valid single locator & valid corroborated multi-locators MUST PASS
        d_single_ok = copy.deepcopy(clean_draft)
        d_single_ok["parameter_table"][split_idx]["source_locator"] = "config.yaml:3"
        rep_sok = _audit(d_single_ok, expect_code=0)
        assert rep_sok["passed"] and rep_sok["error_count"] == 0

        d_multi_ok = copy.deepcopy(clean_draft)
        d_multi_ok["parameter_table"][split_idx]["source_locator"] = "config.yaml:3; config.yaml#dataset.split_ratio"
        d_multi_ok["parameter_table"][bs_idx]["source_locator"] = "config.yaml:10; run_train.log:4"
        rep_mok = _audit(d_multi_ok, expect_code=0)
        assert rep_mok["passed"] and rep_mok["error_count"] == 0, (
            f"Valid corroborated multi-locators failed: {rep_mok['findings']}"
        )

    print("  -> PASS: P1 (#key.path/anchor param-key alignment) and P2 (exhaustive multi-locator validation) verified.")


# ---------------------------------------------------------------------------
# Test 4: Strict Harbor Submission Compliance Validator (V3 Hygiene)
# ---------------------------------------------------------------------------

def test_topic108_scoped_extraction() -> None:
    print("[TEST 108A] Verifying scoped config values, full-text parity and artifact classification...")
    with tempfile.TemporaryDirectory(prefix="case108_extraction_") as tmp_root:
        root = Path(tmp_root)
        input_dir, work_dir, output_dir = (root / name for name in ("input", "work", "output"))
        args = ["prepare", "--input-dir", str(input_dir), "--work-dir", str(work_dir), "--output-dir", str(output_dir)]
        _run_cli(args)
        blocked = json.loads((output_dir / "result.json").read_text(encoding="utf-8"))
        assert blocked["status"] == blocked["case_status"] == "blocked"
        assert blocked["parse_status"] == "failed" and blocked["missing_information"]

        input_dir.mkdir()
        (input_dir / "case.json").write_text('{"case_id": "scoped_extraction", "domain": "computational_ml"}', encoding="utf-8")
        (input_dir / "config.yaml").write_text(
            "train:\n  lr: 1.0e-4\n  step_size: 5\n"
            "baseline:\n  lr: 4.0e-4\n"
            "scheduler:\n  step_size: 30\n  warmup_steps: 100\n  warmup_epochs: 2\n  warmup_ratio: 0.1\n"
            "optimizer: {eps: 1.0e-8}\n"
            "dataset:\n  version: snapshot-7\n", encoding="utf-8",
        )
        (input_dir / "train.py").write_text("scheduler = StepLR(optimizer, step_size=30)\n", encoding="utf-8")
        (input_dir / "launch.sh").write_text("python train.py --lr=$LR --batch-size 32 --seed $RUN_SEED\n", encoding="utf-8")
        (input_dir / "report.md").write_text(
            "A learning rate of 0.0001 was applied.\n"
            + r"Weight decay of $1.5 \times 10^{-3}$ with random seed 42."
            + "\nThe input contains 50K samples. Its fields contain 1H NMR measurements.\n"
            + "在37℃培养2小时，使用5 wt%。\n"
            + "材料记录" * 100 + "所有基线采用相同训练轮数完成训练。\n", encoding="utf-8",
        )
        for suffix in (".pt", ".npz", ".xlsx", ".tiff", ".zip"):
            (input_dir / f"artifact{suffix}").write_bytes(b"\x00" * 40)
        _run_cli(args)

        extracted = json.loads((work_dir / "extracted_facts.json").read_text(encoding="utf-8"))
        config = {f["raw_key"]: f for f in extracted["facts"] if f["source_file"] == "config.yaml"}
        assert config["train.lr"]["locator"] == "config.yaml:2#train.lr"
        assert config["baseline.lr"]["locator"] == "config.yaml:5#baseline.lr"
        assert values_scientifically_equal(config["train.lr"]["value"], "1e-4")
        assert values_scientifically_equal(config["baseline.lr"]["value"], "4e-4")
        assert config["baseline.lr"]["target_scope"] == "baseline:baseline"
        assert config["optimizer.eps"]["locator"] == "config.yaml:11#optimizer.eps"
        assert config["optimizer.eps"]["value"] == "1.0e-8"
        assert config["dataset.version"]["canonical_key"] == "dataset_version"
        scheduler_steps = next(f for f in extracted["facts"] if f["raw_key"] == "StepLR.step_size")
        assert scheduler_steps["canonical_key"] == "step_size" and scheduler_steps["target_scope"] == "scheduler"
        reconciled = {(r["canonical_key"], r["target_scope"]): r["value"] for r in extracted["reconciled_parameters"]}
        assert reconciled[("step_size", "global")] == 5 and reconciled[("step_size", "scheduler")] == 30
        assert all((key, "scheduler") in reconciled for key in ("warmup_steps", "warmup_epochs", "warmup_ratio"))
        cli_parameters = [f for f in extracted["facts"] if f["source_file"] == "launch.sh" and f["fact_type"] == "parameter"]
        assert [(f["canonical_key"], f["value"]) for f in cli_parameters] == [("batch_size", "32")]
        prose = [f for f in extracted["facts"] if f["source_file"] == "report.md"]
        assert {f["canonical_key"] for f in prose} == {"learning_rate", "weight_decay", "random_seed", "temperature", "duration", "concentration"}
        assert {(f["value"], f["unit"]) for f in prose if f["canonical_key"] in ("temperature", "duration", "concentration")} == {
            (37, "℃"), (2, "小时"), (5, "wt%"),
        }
        cg = json.loads((work_dir / "conflicts_and_gaps.json").read_text(encoding="utf-8"))
        assert extracted["parse_status"] == "ok" and not cg["extraction_warnings"]
        assert not {"learning_rate", "step_size"} & {c["canonical_key"] for c in cg["conflicts"]}
        assert not {"baseline_budget_parity", "dataset_version"} & {gap["slot"] for gap in cg["missing_gaps"]}
        print("  -> PASS: Scoped evidence, binary classification, quantities, CLI variables, and Chinese parity verified.")


def test_topic108_negation_and_scientific_prose() -> None:
    print("[TEST 108B] Verifying negation, LaTeX and ranges through the full audit...")
    with tempfile.TemporaryDirectory(prefix="case108_prose_") as tmp_root:
        root = Path(tmp_root)
        input_dir, work_dir, output_dir = (root / name for name in ("input", "work", "output"))
        _populate_case1_inputs(input_dir)
        run_log = input_dir / "run_train.log"
        original_log = run_log.read_text(encoding="utf-8")
        run_log.write_text(original_log.replace("lr=3e-4", "lr=1e-4").replace("dropout=0.15", "dropout=10-20%"), encoding="utf-8")
        _run_cli(["prepare", "--input-dir", str(input_dir), "--work-dir", str(work_dir), "--output-dir", str(output_dir)])
        draft_path = work_dir / "methods_experiments_draft.json"
        draft = _author_clean_case1_draft(json.loads(draft_path.read_text(encoding="utf-8")))
        prose = draft["prose_sections"]
        setup_key = "experimental_setup_and_regimes"
        prose[setup_key] = (
            "The effective learning rate was $10^{-4}$ at the logged setting. "
            "Hyperparameters were never tuned on the test set. 严禁在测试集上调参。\n"
            "The baseline used a learning rate of 0.003.\n"
            "During warmup, the learning rate was 0.0005."
        )
        methods_key = "methods_overview_and_steps"
        prose[methods_key] = prose[methods_key].replace("dropout = 0.15", "dropout = 10–20%").replace(
            "weight decay = 0.01", r"weight decay = $1 \cdot 10^{−2}$"
        )
        draft_path.write_text(json.dumps(draft, ensure_ascii=False), encoding="utf-8")
        report = run_audit(work_dir)
        assert report["passed"], report["findings"]
        assert report["aligned_hyperparameter_count"] >= 3
        comparisons = [f for f in report["findings"] if f["code"] == "PROSE_TABLE_MISMATCH"]
        assert len(comparisons) == 2 and all(f["severity"] == "WARNING" for f in comparisons)

        prose[setup_key] += "\nHyperparameters were tuned on the test set."
        prose[methods_key] += " Dropout was 10%."
        draft_path.write_text(json.dumps(draft, ensure_ascii=False), encoding="utf-8")
        report = run_audit(work_dir)
        assert not report["passed"]
        assert {"TRAIN_TEST_LEAKAGE_STATEMENT", "PROSE_TABLE_MISMATCH"} <= {
            finding["code"] for finding in report["findings"] if finding["severity"] == "CRITICAL"
        }
        print("  -> PASS: True leakage and numeric conflicts fail while negations and scoped comparisons pass.")


def test_harbor_submission_compliance() -> dict[str, Any]:
    print("[TEST 4] Auditing Topic 108 submission against Harbor constraints...")
    assert SUBMISSION_DIR.exists(), f"Missing {SUBMISSION_DIR}"

    all_entries = list(SUBMISSION_DIR.rglob("*"))
    pycache_dirs = list(CHALLENGE_DIR.rglob("__pycache__"))
    assert not pycache_dirs, f"Forbidden __pycache__ found inside the topic: {pycache_dirs}"
    assert not list(CHALLENGE_DIR.rglob("*.pyc"))
    assert not (SUBMISSION_DIR / "GITHUB_URL.txt").exists()

    symlinks = [p for p in all_entries if p.is_symlink()]
    assert not symlinks, f"Forbidden symlinks found inside submission/: {symlinks}"

    files = [p for p in all_entries if p.is_file()]
    assert 1 <= len(files) <= 50, f"File count {len(files)} violates <= 50 Harbor limit!"

    allowed_exts = {".md", ".py", ".json", ".txt", ".yaml", ".yml", ".bib", ".tex", ".csv"}
    total_bytes = 0
    max_file_bytes = 0
    forbidden_substrings = ("d:\\game", "d:/game", "/app/submission")

    for f in files:
        assert f.suffix.lower() in allowed_exts, (
            f"Extension '{f.suffix}' not in Harbor allowlist {sorted(allowed_exts)}: {f}"
        )
        raw = f.read_bytes()
        fsize = len(raw)
        total_bytes += fsize
        max_file_bytes = max(max_file_bytes, fsize)
        assert fsize <= 500 * 1024, f"File {f} ({fsize} bytes) exceeds 500 KB limit!"
        assert b"\x00" not in raw, f"Null byte found in {f}!"
        assert not raw.startswith(b"\xef\xbb\xbf"), f"UTF-8 BOM found in {f}!"

        try:
            decoded = raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise AssertionError(f"File {f} is not valid UTF-8: {exc}") from exc

        lower_txt = decoded.lower()
        for bad in forbidden_substrings:
            assert bad not in lower_txt, f"Hardcoded path '{bad}' found in {f}!"

        if "examples" in f.parts:
            assert "[ILLUSTRATIVE EXAMPLE ONLY — NOT A FORMAL CASE OUTPUT]" in decoded, (
                f"Example file {f} is missing mandatory illustrative disclaimer!"
            )

    assert total_bytes <= 2 * 1024 * 1024, f"Total submission size {total_bytes} exceeds 2 MB limit!"

    # Validate Topic 108 structure and command examples.
    skill_md_path = SUBMISSION_DIR / "SKILL.md"
    skill_md_bytes = skill_md_path.stat().st_size
    skill_md = skill_md_path.read_text(encoding="utf-8")
    skill_md_lines = len(skill_md.splitlines())
    strict_hits = skill_md.count("--strict")

    assert skill_md_lines <= 125, f"SKILL.md has {skill_md_lines} lines (limit <= 125)!"
    assert 9_000 <= skill_md_bytes <= 10_500, f"SKILL.md is {skill_md_bytes} bytes (expected 9–10.5 KB)"
    assert 'python3 -B "$CLI" export --strict' in skill_md
    assert all(line.startswith("PYTHONDONTWRITEBYTECODE=1 python3 -B ") for line in skill_md.splitlines()
               if line.lstrip().startswith(("python", "PYTHON")))
    headings = [skill_md.index(header) for header in ("## Workflow", "## Validation", "## Failure Modes & 900s Degradation Order")]
    assert headings == sorted(headings)

    assert skill_md.startswith("---\n"), "SKILL.md must begin with YAML frontmatter delimiter '---'"
    parts = skill_md.split("---", 2)
    assert len(parts) >= 3, "SKILL.md frontmatter missing closing '---'"
    fm = yaml.safe_load(parts[1])
    assert isinstance(fm, dict)
    assert fm.get("name") == "methods-experiments-writer"
    assert isinstance(fm.get("description"), str) and len(fm["description"].strip()) >= 50
    assert "Do NOT trigger for" in fm["description"]

    metrics = {
        "file_count": len(files),
        "total_bytes": total_bytes,
        "max_file_bytes": max_file_bytes,
        "skill_md_lines": skill_md_lines,
        "skill_md_bytes": skill_md_bytes,
        "skill_md_strict_count": strict_hits,
        "symlinks": len(symlinks),
        "pycache_dirs": len(pycache_dirs),
    }
    print(f"  -> PASS: Harbor compliance verified: {metrics}")
    return metrics


def main() -> int:
    test_scientific_equivalence()
    test_case1_ml_and_8_fault_injections()
    test_case2_wetlab_chinese_protocol()
    test_multimodal_pdf_toml_env_and_cli_extraction()
    test_v3_flat_dict_contract_and_filename_mirroring()
    test_v3_json_schema_contract_override_and_compact_result()
    test_v3_incremental_patch_and_nonblocking_export()
    test_v3_polymorphic_ingestion_and_zero_fake_pages()
    test_v31_list_shaped_output_contract()
    test_v31_harbor_5class_flat_placeholders_and_array_templates()
    test_exact_contract_mapping_and_value_coercion()
    test_v32_source_locator_provenance_regression()
    test_v33_fragment_key_alignment_and_multilocator_regression()
    test_topic108_scoped_extraction()
    test_topic108_negation_and_scientific_prose()
    metrics = test_harbor_submission_compliance()
    print("\n============================================================")
    print("ALL TESTS PASSED 100%!")
    print(f"Harbor Submission Metrics: {json.dumps(metrics)}")
    print("============================================================")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
