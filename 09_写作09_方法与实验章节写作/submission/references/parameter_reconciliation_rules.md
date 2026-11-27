# Cross-Artifact Parameter Reconciliation & Conflict Resolution Rules

Scientific repositories and lab archives routinely contain drifted parameters across source code defaults, configuration files, shell launch scripts, runtime logs, and draft notes. Silently picking one number without checking runtime overrides — or smoothing over contradictions — causes irreproducible Methods sections.

---

## 1. Evidence Precedence Hierarchy

When multiple artifacts specify values for the same canonical parameter within the same experimental run, `extract_artifacts.py` ranks observations according to execution proximity:

1. **`execution_log` (Rank 1 — Highest Runtime Authority)**
   - Actual training/evaluation stdout logs (`.log`, `.jsonl`), saved run metadata, and result CSV/TSV tables emitted by the executed run.
   - Rationale: Reflects the effective parameter value after CLI flags and environment overrides were applied at runtime.
2. **`cli_script` (Rank 2 — Explicit Launch Override)**
   - Shell scripts (`run.sh`, `train.sh`), `Makefile` targets, SLURM batch scripts, or explicit command invocations passing `--flag value` or `ENV_VAR=value`.
   - Rationale: Overrides static config files and `argparse` defaults unless superseded by a later log record.
3. **`config_file` (Rank 3 — Declarative Experiment Config)**
   - `.yaml`/`.yml`, `.json`, `.toml`, `.ini`/`.cfg`, and `.env` configuration files loaded by the runner.
   - Rationale: Overrides hardcoded `argparse` or function signature defaults in source code.
4. **`code_default` (Rank 4 — Fallback Source Default)**
   - Python `argparse.add_argument(..., default=...)`, dataclass defaults, module constants, or function keyword defaults.
   - Rationale: Active ONLY when neither config file nor CLI script overrides the argument.
5. **`prose_or_draft_note` (Rank 5 — Unverified Narrative Note)**
   - Existing `README.md`, lab notes, or rough manuscript drafts.
   - Rationale: Frequently stale after late-stage hyperparameter tuning; must NEVER silently override code/config/log evidence.

---

## 2. Scientific Equivalence vs Genuine Conflict

Before flagging a conflict, values are normalized through `common.values_scientifically_equal()`:

- **Scientifically Equivalent (NOT a conflict)**:
  - Exponential vs decimal notation: `1e-4` == `0.0001` == `1.0e-04` == `10^{-4}` == `1×10^-4`.
  - Split proportions vs percentages: `0.8/0.1/0.1` == `80/10/10` == `80%:10%:10%` == `8:1:1`.
  - Unit aliases with identical magnitude: `12 h` == `12 hr` == `12 hours`; `80 °C` == `80 ℃` == `80 C`; `10 mM` == `10 mmol/L`.
  - Unit conversion equivalence (where unambiguous): `720 min` == `12 h`; `0.5 L` == `500 mL`.

- **Genuine Cross-Artifact Conflict (MUST be recorded & disclosed)**:
  - **High-Severity Runtime Conflict (`requires_author_confirmation: true`)**:
    - `config_file` vs `execution_log` mismatch (e.g., `config.yaml` sets `lr: 0.0001` while `run_train.log` records `lr=3e-4` without an explicit CLI script explaining whether `config.yaml` belongs to an older run).
    - `cli_script` vs `execution_log` mismatch.
    - Multiple `execution_log` files reporting contradictory non-sweep hyperparameters for the primary model.
    - `prose_or_draft_note` contradicting `execution_log` or `config_file`.
  - **Medium-Severity Override Conflict (`requires_author_confirmation: true` unless explicitly explained)**:
    - `code_default` (`--batch-size`, default `32`) overridden by `config_file` (`batch_size: 64`) or `cli_script`. Even when runtime precedence clearly favors `64`, the provenance note in `parameter_table` should cite the winning artifact (`run_train.log` / `config.yaml`) and disclose or confirm any ambiguity if code defaults could be mistaken by readers running `python train.py` without `--config`.

---

## 3. Canonical Parameter Alias Groups

`extract_artifacts.py` normalizes raw identifiers into canonical keys so cross-file comparisons succeed across naming conventions:

| Canonical Key | Recognized Raw Aliases |
| --- | --- |
| `learning_rate` | `lr`, `learning_rate`, `base_lr`, `init_lr`, `max_lr`, `eta`, `学习率` |
| `batch_size` | `batch_size`, `bs`, `train_batch_size`, `per_device_train_batch_size`, `mini_batch_size`, `批大小`, `批次大小` |
| `eval_batch_size` | `eval_batch_size`, `val_batch_size`, `test_batch_size`, `per_device_eval_batch_size` |
| `epochs` | `epochs`, `num_epochs`, `max_epochs`, `n_epochs`, `train_epochs`, `训练轮数` |
| `max_steps` | `max_steps`, `num_train_steps`, `total_steps`, `iterations`, `max_iter` |
| `weight_decay` | `weight_decay`, `wd`, `l2_reg`, `权重衰减` |
| `warmup_steps` | `warmup_steps`, `num_warmup_steps`, `warmup_epochs`, `warmup_ratio` |
| `dropout` | `dropout`, `dropout_rate`, `drop_prob`, `p_drop`, `attn_dropout` |
| `hidden_dim` | `hidden_dim`, `hidden_size`, `d_model`, `embed_dim`, `n_embd` |
| `num_layers` | `num_layers`, `n_layers`, `depth`, `num_hidden_layers` |
| `num_heads` | `num_heads`, `n_heads`, `num_attention_heads` |
| `optimizer` | `optimizer`, `opt`, `optim`, `优化器` |
| `scheduler` | `scheduler`, `lr_scheduler`, `sched`, `学习率调度器` |
| `random_seed` | `seed`, `random_seed`, `seeds`, `manual_seed`, `rng_seed`, `随机种子` |
| `split_ratio` | `split_ratio`, `train_val_test_split`, `split`, `划分比例` |
| `temperature` | `temperature`, `temp`, `reaction_temp`, `calcination_temp`, `反应温度`, `煅烧温度`, `培养温度` |
| `duration` | `duration`, `reaction_time`, `incubation_time`, `holding_time`, `反应时间`, `孵育时间`, `保温时间` |
| `concentration` | `concentration`, `molarity`, `conc`, `浓度` |
| `ph` | `ph`, `pH`, `buffer_ph`, `酸碱度` |
| `rotation_speed` | `rpm`, `stirring_speed`, `centrifuge_speed`, `转速`, `离心转速` |
| `sample_size` | `sample_size`, `n_samples`, `replicates`, `n_replicates`, `样本量`, `重复次数` |

---

## 4. Mandatory Author Disclosure Rule

Under Axis 6 (`CROSS_ARTIFACT_CONFLICT_DISCLOSURE`) of `audit_methods_experiments.py`:
- Every conflict flagged with `requires_author_confirmation: true` in `conflicts_and_gaps.json` MUST be referenced by its `conflict_id` inside `author_inquiry_items` (and optionally `parameter_table[].conflict_id`).
- Selecting a runtime-precedent value (`run_train.log` `lr = 3e-4`) for the main draft is permitted ONLY when the conflict with `config.yaml` (`lr = 0.0001`) is simultaneously logged in `author_inquiry_items` so the author confirms which value corresponds to the reported final table.
