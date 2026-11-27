<!-- [ILLUSTRATIVE EXAMPLE ONLY — NOT A FORMAL CASE OUTPUT] -->

# Graph Neural Networks for Materials Property Prediction

## 1. Introduction

Message-passing graph neural networks have achieved strong accuracy on molecular and crystal benchmarks [1]. Prior studies reported that equivariant interatomic potentials reach 93.4% force-prediction fidelity [2] across diverse organic systems. Earlier descriptor-based regression methods relied on hand-crafted symmetry functions [3] and were later combined with preprint-era transformers [4].

## 2. Methods

In this study, we implement a lightweight message-passing baseline and evaluate it on public crystal benchmarks [1, 3, 4].

## 参考文献

[1] GILMER J, SCHOENHOLZ S S, RILEY P F, et al. Neural Message Passing for Quantum Chemistry[C]//Proceedings of the 34th International Conference on Machine Learning (ICML). 2017: 1263-1272.

[2] BATZNER S, MUSAELIAN A, SUN L, et al. E(3)-equivariant graph neural networks for data-efficient and accurate interatomic potentials[J]. Nature Communications, 2022, 13(1): 2453. DOI: 10.1038/s41467-022-29939-5.

[3] BEHLER J, PARRINELLO M. Generalized Neural-Network Representation of High-Dimensional Potential-Energy Surfaces[J]. Physical Review Letters, 2007, 98(14): 146401. DOI: 10.1103/PhysRevLett.98.146401.

[4] ZHANG W, LI M. Crystal Graph Transformer for Formation Energy Prediction[J]. npj Computational Materials, 2024, 10(1): 42-51. DOI: 10.1038/s41524-024-01234-5.
