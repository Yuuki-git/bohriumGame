# Manuscript Factual Notes [ILLUSTRATIVE EXAMPLE ONLY — NOT A FORMAL CASE OUTPUT]

## 1. Problem & Operational Constraint
Multi-horizon forecasting on industrial sensor networks must operate continuously over months without offline recalibration. Low-cost piezoresistive and electrochemical nodes suffer slow low-frequency baseline drift alongside abrupt high-frequency switching transients, violating the stationarity assumption of standard spatio-temporal predictors.

## 3. Proposed Method (`FreqCalib-GNN`)
- **Spectral Drift Decomposition Module (SDDM, Section 3.1, Fig. 1, Eq. (2))**: Separates non-stationary low-frequency sensor drift from physical coupling signals via learnable Chebyshev band-stop filters in $O(E)$ linear edge time.
- **Drift-Aware Dynamic Graph Gate (DADG, Section 3.2, Eq. (4))**: Downweights drifted node messages before spatial aggregation so single-node calibration drift does not propagate across neighbor hops.

## 4. Experimental Results
Evaluated on two public industrial telemetry benchmarks (`HydroGrid-120` and `ChemPlant-64`) under 90-day uncalibrated deployment splits.

Table 1: 24-hour horizon forecasting MAE and inference latency on HydroGrid-120.
| Method | Clean MAE | Drift MAE | Latency (ms) |
| --- | --- | --- | --- |
| STGCN-Base | 2.41 | 4.85 | 9.2 ms |
| FreqCalib-GNN (Ours) | 2.18 | 2.63 | 11.4 ms |

## 5. Scope & Boundary
Currently assumes known physical topology connectivity and synchronous sampling rates; asynchronous event-triggered sensors remain future work.
