# [ILLUSTRATIVE EXAMPLE ONLY — NOT A FORMAL CASE OUTPUT]

# Author Gap & Conflict Inquiry Checklist (Illustrative Demo)

| Inquiry ID | Category | Linked ID | Severity | Evidence Observed | Question for Author |
| --- | --- | --- | --- | --- | --- |
| `INQ_001` | `cross_artifact_conflict` | `CONF_001` | `medium` | `0.0003` (`example_config.yaml:6`) vs `1e-4` (`example_train.py:17`) | Confirm whether `0.0003` in `example_config.yaml` was used for final runs rather than CLI default `1e-4`. |
| `INQ_002` | `missing_reproducibility_slot` | `GAP_001` | `critical` | Not present in supplied input artifacts | Specify exact random seed(s) used for splitting `ToyMolSolubility` (`80/10/10`) and model initialization. |
| `INQ_003` | `missing_reproducibility_slot` | `GAP_003` | `high` | Not present in supplied input artifacts | Provide exact release version / DOI of `ToyMolSolubility` and total molecule count per split. |
