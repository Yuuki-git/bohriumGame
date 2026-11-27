<!-- [ILLUSTRATIVE EXAMPLE ONLY — NOT A FORMAL CASE OUTPUT] -->

# Graph Neural Networks for Materials Property Prediction

## 1. Introduction

Message-passing graph neural networks have achieved strong accuracy on molecular and crystal benchmarks [2]. Prior studies reported that equivariant interatomic potentials reach 93.4% force-prediction fidelity across diverse organic systems. Earlier descriptor-based regression methods relied on hand-crafted symmetry functions [1] and were later combined with preprint-era transformers [3] as well as an unverified note [99].

## 2. Methods

In this study, we implement a lightweight message-passing baseline and evaluate it on public crystal benchmarks [1, 2, 3].

## 参考文献

[1] Behler J, Parrinello M. Generalized neural-network representation of high-dimensional potential-energy surfaces[J]. Physical Review Letters, 2007, 98(14): 146401. DOI: 10.1103/PhysRevLett.98.146401.

[2] Gilmer J, Schoenholz S S, Riley P F, et al. Neural message passing for quantum chemistry[C]//ICML. 2017: 1263-1272.

[3] Zhang W, Li M. Crystal Graph Transformer for Formation Energy Prediction[EB/OL]. arXiv:2301.04567. (2023).
