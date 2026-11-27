# [ILLUSTRATIVE EXAMPLE ONLY — NOT A FORMAL CASE OUTPUT]

## Executed Knowledge Graph Queries (Illustrative Output)

### `Q1_cross_paper_alignment` (`cross_paper_compare`)
- **Answer Status**: `answered`
- **Aligned Canonical Nodes**:
  - `meth_eis` (**Electrochemical Impedance Spectroscopy**, alias `EIS`, papers `paper_primary`, `paper_secondary`)
  - `metric_fe_co` (**CO Faradaic Efficiency**, alias `FE_CO`, papers `paper_primary`, `paper_secondary`)
- **Guarded Non-Merge Decisions**:
  - `non_merge_1` (`different_physical_sample`): `mat_ntio2_p1` vs `mat_cutio2_p2` sharing generic term `TiO2 catalyst` — kept separate due to distinct doping, morphology, synthesis temperature, and reaction regime.
- **Evidence**:
  - `[paper_primary | p1-sec2-p2]` (`jats_paragraph_id`): "Electrochemical Impedance Spectroscopy (EIS) revealed reduced charge-transfer resistance."
  - `[paper_secondary | p2-sec2-p2]` (`jats_paragraph_id`): "EIS Nyquist plots confirmed lower interfacial resistance on Cu-modified TiO2."

### `Q2_multi_hop_evidence_chain` (`multi_hop_path`)
- **Answer Status**: `answered`
- **Path (2 hops, cross-paper bridge)**:
  - `N-doped TiO2 nanotubes` `-[measured_by (68%, UV 365 nm)]->` `CO Faradaic Efficiency` `<-[measured_by (82%, -0.9 V vs RHE in 0.1 M KHCO3)]-` `Cu-modified TiO2 nanoparticles`
- **Boundary**: Structural bridge through a canonical Metric does NOT imply experimental comparability or superiority across distinct reaction modes.

### `Q3_conflicts_and_conditions` (`conflict_and_condition_audit`)
- **Answer Status**: `conflicting_evidence`
- **Preserved Measurements on `CO Faradaic Efficiency`**:
  - `paper_primary`: `68%` under `Photocatalytic UV 365 nm, 450 C annealed N-TiO2 nanotubes`
  - `paper_secondary`: `82%` under `Electrocatalytic -0.9 V vs RHE in 0.1 M KHCO3, 300 C Cu-TiO2 nanoparticles`

### `Q4_unreported_and_gap_boundary` (`gap_honesty_check`)
- **Answer Status**: `undetermined_or_unreported`
- **Undetermined / Unreported**:
  - No direct controlled head-to-head `outperforms` comparison links `mat_ntio2_p1` and `mat_cutio2_p2` under identical operating conditions.
  - Raw EIS spectra CSV files, SEM image pixels, and supplementary tables are not included in the bundle.
