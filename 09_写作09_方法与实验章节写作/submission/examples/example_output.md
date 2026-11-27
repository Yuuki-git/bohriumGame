# [ILLUSTRATIVE EXAMPLE ONLY — NOT A FORMAL CASE OUTPUT]

# Methods and Experimental Setup (Illustrative Demo)

> **Note**: This file demonstrates the output structure of `methods-experiments-writer` on the synthetic toy inputs in `examples/`. It is NOT a formal evaluation case answer.

## 1. Method Pipeline & Executable Steps
We process molecular graphs through a two-stage pipeline grounded in `example_train.py`:
- **Step S1 — SMILES Canonicalization & Atom-Count Filtering** (`example_train.py:6`):
  - *Inputs*: Raw SMILES strings (`raw_smiles`).
  - *Operation*: Canonicalize molecular representations and filter structures with length up to `max_atoms = 128`.
  - *Outputs*: Filtered molecular graph batch.
  - *Criterion / Check*: Retain only valid structures satisfying atom-count threshold `<= 128`.
- **Step S2 — Supervised Parameter Optimization** (`example_train.py:11`, `example_config.yaml:5`):
  - *Inputs*: Filtered training mini-batches of size `B = 64`.
  - *Operation*: Optimize network parameters with `AdamW` at learning rate `3e-4` (`0.0003` in `example_config.yaml:6`, overriding CLI default `1e-4` in `example_train.py:17`; `[AUTHOR_CONFIRM: CONF_001]`) and weight decay `0.01`.
  - *Outputs*: Validation-selected model checkpoint.
  - *Criterion / Check*: Terminate after `50` epochs (`example_config.yaml:8`).

## 2. Parameter & Provenance Summary

| ID | Parameter | Symbol | Value | Unit | Scope | Source Locator | Notes |
| --- | --- | --- | --- | --- | --- | --- | --- |
| P01 | Learning rate | `\eta` | `0.0003` | dimensionless | global | `example_config.yaml:6#training.lr` | Overrides `1e-4` in `example_train.py:17` `[AUTHOR_CONFIRM: CONF_001]` |
| P02 | Batch size | `B` | `64` | samples | global | `example_config.yaml:7#training.batch_size` | Overrides `32` in `example_train.py:18` `[AUTHOR_CONFIRM: CONF_002]` |
| P03 | Training epochs | `E` | `50` | epochs | global | `example_config.yaml:8#training.epochs` | Verified across config and script |
| P04 | Weight decay | `\lambda` | `0.01` | dimensionless | global | `example_config.yaml:9#training.weight_decay` | Verified |
| P05 | Dropout probability | `p_{\text{drop}}` | `0.1` | dimensionless | global | `example_train.py:20` | Verified |
| P06 | Random seed(s) | `s` | `[AUTHOR_CONFIRM: GAP_001]` | - | global | `[AUTHOR_CONFIRM: missing seed]` | Absent from toy config & script |
