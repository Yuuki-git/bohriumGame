> **[ILLUSTRATIVE EXAMPLE ONLY — NOT A FORMAL CASE OUTPUT]**

# FreqCalib-GNN: Frequency-Calibrated Spatio-Temporal Graph Forecasting Under Sensor Drift

## 1. Introduction

Continuous multi-horizon forecasting in industrial sensor networks requires stable accuracy over multi-month maintenance cycles where offline recalibration is infeasible. In field deployments, piezoresistive and electrochemical sensors simultaneously exhibit slow low-frequency baseline drift and abrupt high-frequency switching transients. When spatial message passing operates directly on raw drifted telemetry, localized calibration offsets propagate across neighboring nodes [1], while naive channel-wise normalization erases physically meaningful cross-sensor amplitude gradients [3].

Existing research addresses spatio-temporal coupling and non-stationarity along two largely decoupled directions. Graph-based spatio-temporal predictors model inter-sensor dependencies through static [1] or learned dense adjacency matrices [2], yet assume stationary node calibration and consequently amplify drift across multi-hop neighborhoods. Conversely, normalization and spectral-mixing forecasters mitigate temporal shift via per-channel instance normalization [3] or global Fourier filtering [4], but ignore graph topology and fail to isolate single-node drift from genuine network-wide regime transitions.

This tension exposes a clear research gap: existing frameworks lack a topology-aware mechanism that disentangles low-frequency sensor calibration drift from physical coupling dynamics before spatial aggregation [1-4]. To bridge this gap, we propose **FreqCalib-GNN**, which couples linear-time spectral band-stop decomposition with drift-aware spatial gating.

Specifically, our main contributions are summarized as follows:
- **Spectral Drift Decomposition Module (SDDM)**: We formulate a learnable Chebyshev band-stop decomposition (`Section 3.1`, `Fig. 1`, `Eq. (2)`) that separates low-frequency baseline drift from physical coupling signals in $O(E)$ edge-linear complexity.
- **Drift-Aware Dynamic Graph Gate (DADG) & Empirical Validation**: We design a drift-conditioned edge gate (`Section 3.2`, `Eq. (4)`) that suppresses corrupted neighbor messages prior to aggregation; on synchronous industrial benchmarks (`HydroGrid-120` and `ChemPlant-64`, `Table 1`), FreqCalib-GNN reduces 90-day Drift MAE from 4.85 to 2.63 (2.18 Clean MAE) at 11.4 ms inference latency.

## 2. Related Work

We organize prior literature along five analytical dimensions: problem setting, methodological route, evaluation regime, operating assumptions, and documented limitations under sensor drift.

### 2.1 Route 1: Spatial-Temporal Graph Message Passing

Graph convolution forecasters explicitly encode sensor network topology to capture physical propagation delays [1, 2]. While Lin and Mercer [1] employ static adjacency weights for efficient $O(E)$ message passing on clean telemetry (2.41 MAE), fixed spatial weights propagate single-sensor baseline bias across multi-hop neighborhoods once drift emerges. Romero and Park [2] relax fixed topology via self-adaptive dense node embeddings; however, dense pairwise learning incurs $O(N^2)$ memory overhead and conflates correlated baseline drift with true physical coupling.

### 2.2 Route 2: Non-Stationary Normalization and Spectral Mixing

A second line of work targets temporal distribution shift through statistical normalization or frequency-domain filtering [3, 4]. Keller and Zhao [3] remove window-level mean and variance per channel, whereas Sato and Alvarez [4] apply global Fourier token mixing to capture long-horizon periodicities. Although both approaches mitigate uniform temporal shift, channel-independent normalization [3] destroys informative cross-sensor amplitude ratios, and topology-agnostic Fourier mixing [4] allows localized drift on a single channel to corrupt shared spectral modes.

In summary, unlike spatial graph models [1, 2] that propagate uncalibrated drift across edges and spectral/normalization methods [3, 4] that discard spatial structure, our FreqCalib-GNN integrates frequency-selective drift separation directly into topology-gated message passing.

## References

[1] H. Lin and C. Mercer, "Spatial-Temporal Graph Convolutions for Telemetry Forecasting," Proc. ICML, pp. 4110-4120, 2021.
[2] D. Romero and J. Park, "Self-Adaptive Adjacency Learning for Multivariate Time Series," IEEE Trans. Knowl. Data Eng., vol. 35, no. 8, pp. 7890-7903, 2023. doi: 10.1109/TKDE.2023.000111.
[3] M. Keller and Y. Zhao, "Instance-Level Reversible Normalization for Non-Stationary Series," Proc. NeurIPS, pp. 11200-11212, 2022.
[4] K. Sato and E. Alvarez, "Global Fourier Mixing for Long-Horizon Sensor Prediction," Pattern Recognition, vol. 148, pp. 110155, 2024. doi: 10.1016/j.patcog.2024.110155.
