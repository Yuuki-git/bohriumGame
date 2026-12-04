#!/usr/bin/env python3
"""Comprehensive end-to-end test suite for Challenge 08: Writing the Introduction and Related Work."""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import Any, Dict, List

CHALLENGE_DIR = Path(__file__).resolve().parent.parent
SUBMISSION_DIR = CHALLENGE_DIR / "submission"
WORKFLOW_SCRIPT = SUBMISSION_DIR / "scripts" / "intro_workflow.py"


def run_cli(args: List[str], expect_code: int = 0) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    cmd = [sys.executable, "-B", str(WORKFLOW_SCRIPT), *args]
    proc = subprocess.run(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        env=env,
        timeout=120,
    )
    if proc.returncode != expect_code:
        raise AssertionError(
            f"CLI command {cmd} exited with {proc.returncode}, expected {expect_code}.\n"
            f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
        )
    return proc


class TestIntroRelatedWorkSkill(unittest.TestCase):
    def _create_en_case_bundle(self, input_dir: Path) -> None:
        input_dir.mkdir(parents=True, exist_ok=True)
        case_json = {
            "case_id": "case_en_fusion_001",
            "language": "en",
            "task_mode": "draft_both",
            "citation_style": "ieee",
            "output_format": "md",
            "manuscript_title": "RainGate-3D: Attenuation-Aware LiDAR-Radar Fusion for Adverse-Weather 3D Detection",
            "output_contract": {
                "deliverable_type": "introduction_and_related_work",
                "custom_benchmark_slot": "zzu_p1_w08",
                "required_fields": ["case_id", "status", "audit_overall_status", "primary_manuscript_output"],
            },
        }
        (input_dir / "case.json").write_text(json.dumps(case_json, indent=2), encoding="utf-8")
        (input_dir / "task.md").write_text(
            "Write a publication-ready Introduction and Related Work in IEEE citation style for RainGate-3D "
            "using our method/experiment notes and the provided BibTeX + RIS reference files.",
            encoding="utf-8",
        )
        own_md = """# RainGate-3D Method and Experiments Notes

## 1. Problem Context
Autonomous 3D object detection under heavy rain and dense fog suffers severe asymmetric sensor degradation: near-infrared 905 nm LiDAR experiences Mie scattering backscatter spikes and range dropouts, whereas 77 GHz millimeter-wave radar preserves radial range and Doppler velocity but exhibits coarse azimuth resolution and multipath ghost targets.

## 3. Proposed Method
- **Attenuation-Aware Cross-Modal Gate (AACG, Section 3.1, Fig. 1, Eq. (2))**: Estimates local laser atmospheric transmittance from echo pulse-width ratios to dynamically downweight fog-corrupted LiDAR voxels before cross-modal fusion.
- **Doppler-Guided Sparse Voxel Memory (DGSVM, Section 3.2, Eq. (3))**: Aligns multi-sweep radar radial velocity vectors across 4 consecutive frames in sparse pillar space, suppressing static multipath ghosts while keeping latency under 20 ms.

## 4. Experimental Results
We evaluate RainGate-3D on `SeeingThroughFog-3D` and `nuScenes-Rain` benchmarks on an embedded Orin-NX compute module.

Table 1: 3D vehicle detection mAP (%) and end-to-end latency on SeeingThroughFog-3D (Heavy Fog split).
| Method | Moderate Fog mAP | Heavy Fog mAP | Latency (ms) |
| --- | --- | --- | --- |
| PointConcat-Base | 88.5% | 82.1% | 14.2 ms |
| BEVFusion-Strong | 92.6% | 90.4% | 29.5 ms |
| RainGate-3D (Ours) | 95.1% | 94.2% | 16.5 ms |

Table 2: Component ablation on SeeingThroughFog-3D Heavy Fog split.
| Variant | Heavy Fog mAP |
| --- | --- |
| w/o AACG | 91.0% |
| w/o DGSVM | 91.8% |
| Full RainGate-3D (Ours) | 94.2% |

## 5. Scope and Limitations
RainGate-3D assumes rigid extrinsic LiDAR-radar calibration; online self-calibration under mechanical bracket vibration is left to future work.
"""
        (input_dir / "own_method_experiments.md").write_text(own_md, encoding="utf-8")

        bib_text = """
@inproceedings{miller2020point,
  author = {Miller, Lucas and Chen, Wei},
  title = {Early Point-Level LiDAR-Radar Concatenation for Urban 3D Detection},
  booktitle = {Proc. IEEE ICRA},
  year = {2020},
  pages = {1201--1208},
  abstract = {Projects radar targets onto raw LiDAR point clouds using deterministic k-NN association. Achieves 86.4% mAP in clear weather, but directly injects Mie fog backscatter clutter into fused point features when visibility drops.}
}

@article{novak2021voxel,
  author = {Novak, Petra and Singh, Arjun},
  title = {Pillar-Level Early Feature Painting for Multi-Modal 3D Perception},
  journal = {IEEE Robotics and Automation Letters},
  volume = {6},
  number = {3},
  pages = {4510--4517},
  year = {2021},
  doi = {10.1109/LRA.2021.000222},
  abstract = {Augments LiDAR pillars with radar cross-section channels prior to backbone encoding. Runs in 15.0 ms, however assumes spatially accurate radar azimuths and suffers false positives from guardrail multipath reflections.}
}

@inproceedings{park2022calibration,
  author = {Park, Minjun and Gomez, Sofia},
  title = {Probabilistic Point Association for Radar-LiDAR Early Fusion},
  booktitle = {Proc. ECCV},
  year = {2022},
  pages = {330--346},
  abstract = {Introduces Gaussian azimuth uncertainty kernels during early point association. Reduces azimuth mismatch, yet treats LiDAR returns as reliable anchors and fails when heavy fog erases distant LiDAR surfaces.}
}

@inproceedings{huang2023bevfusion,
  author = {Huang, Zihan and Laurent, Marc},
  title = {Dense Bird's-Eye-View Cross-Attention for Multi-Sensor 3D Detection},
  booktitle = {Proc. CVPR},
  year = {2023},
  pages = {8812--8822},
  abstract = {Transforms each sensor stream into dense BEV grids and applies global deformable cross-attention. Reaches 90.4% mAP on SeeingThroughFog, but dense BEV queries incur 29.5 ms latency and uniform attention weights still blend severe fog noise.}
}

@article{kim2024weatherbev,
  author = {Kim, Seo-Jun and Rossi, Matteo},
  title = {Weather-Prompted Global Transformer Fusion for Autonomous Driving},
  journal = {IEEE Trans. Intell. Transp. Syst.},
  volume = {25},
  number = {4},
  pages = {3100--3113},
  year = {2024},
  doi = {10.1109/TITS.2024.000999},
  abstract = {Conditions dense BEV transformer layers on scene-level weather classification tokens. Improves rainy-day robustness, however global scene tokens cannot localize spatially heterogeneous fog banks or suppress transient radar multipath ghosts.}
}
"""
        (input_dir / "literature.bib").write_text(bib_text.strip() + "\n", encoding="utf-8")

        ris_text = """TY  - CONF
ID  - zhao2024temporalradar
AU  - Zhao, Heng
AU  - Becker, Hannah
TI  - Multi-Sweep BEV Memory Banks for Adverse Weather Detection
T2  - Proc. NeurIPS
PY  - 2024
SP  - 15400
EP  - 15412
AB  - Aggregates dense BEV feature maps across temporal windows to stabilize occluded objects. Boosts recall under rain, but storing dense multi-frame BEV tensors requires high GPU memory bandwidth and ignores physical laser pulse-width attenuation cues.
ER  - 
"""
        (input_dir / "extra_recent.ris").write_text(ris_text, encoding="utf-8")

    def test_01_full_pipeline_8_fault_injections_and_multiformat_export(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            in_dir = root / "input"
            work_dir = root / "work"
            out_dir = root / "output"
            self._create_en_case_bundle(in_dir)

            # Stage 1: prepare
            run_cli(["prepare", "--input-dir", str(in_dir), "--work-dir", str(work_dir), "--output-dir", str(out_dir)])

            # Verify early partial result.json checkpoint & output_contract preservation
            early_res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
            self.assertEqual(early_res["status"], "partial")
            self.assertEqual(early_res["case_id"], "case_en_fusion_001")
            self.assertEqual(early_res["custom_benchmark_slot"], "zzu_p1_w08")

            own_facts = json.loads((work_dir / "own_work_facts.json").read_text(encoding="utf-8"))
            lit_cat = json.loads((work_dir / "literature_catalog.json").read_text(encoding="utf-8"))
            self.assertEqual(lit_cat["total_works"], 6)
            self.assertGreaterEqual(lit_cat["recent_works_count"], 3)

            # Verify derived table delta (94.2 - 90.4 = 3.8%) was extracted automatically
            metric_vals = [round(float(m["numeric_value"]), 2) for m in own_facts["verified_metrics"]]
            self.assertIn(94.2, metric_vals)
            self.assertIn(3.8, metric_vals)

            # Scaffold blueprint must fail strict audit before authoring
            run_cli(["audit", "--work-dir", str(work_dir), "--strict"], expect_code=1)

            # -----------------------------------------------------------------
            # 8-CLASS FAULT INJECTION TEST
            # -----------------------------------------------------------------
            flawed_bp: Dict[str, Any] = {
                "schema_version": "1.0",
                "case_id": "case_en_fusion_001",
                "language": "en",
                "task_mode": "draft_both",
                "section_layout": "separate_sections",
                "citation_style": "ieee",
                "citation_style_explicit": True,
                "output_format": "md",
                "target_filename": "introduction_and_related_work.md",
                "manuscript_title": "RainGate-3D",
                "background_framing": {
                    # Fault 1: Cliché opener
                    "domain_context": "In recent years, autonomous driving perception has attracted widespread attention across academia and industry.",
                    "concrete_technical_bottleneck": "Mie scattering backscatter in LiDAR and radar multipath clutter under fog.",
                    "why_now_driver": "Safety-critical urban L4 deployment under adverse weather.",
                    "supporting_work_ids": ["miller2020point"],
                    "internal_context_anchor": "SEC_01",
                },
                "comparison_dimensions": ["problem_setting", "method_route", "applicable_conditions", "explicit_limitations"],
                "related_work_groups": [
                    {
                        "group_id": "G1",
                        "route_title": "Route 1: Early Point Fusion",
                        "grouping_rationale": "Combines raw points prior to voxelization.",
                        "shared_comparison_axis": "Noise propagation vs latency.",
                        "works": [
                            {
                                "work_id": "miller2020point",
                                "problem_setting": "Urban 3D detection",
                                "method_route": "k-NN point concatenation",
                                "data_and_eval_regime": "Clear and foggy splits",
                                "applicable_conditions": "Clear weather",
                                "verified_limitation": "Injects fog backscatter clutter into fused point features.",
                            },
                            {
                                "work_id": "novak2021voxel",
                                "problem_setting": "Multi-modal pillar detection",
                                "method_route": "Pillar feature painting",
                                "data_and_eval_regime": "Urban driving",
                                "applicable_conditions": "Accurate azimuth",
                                "verified_limitation": "Suffers false positives from guardrail multipath reflections.",
                            },
                            {
                                # Fault 8b: Listed in blueprint group, but omitted in prose (dangling!)
                                "work_id": "huang2023bevfusion",
                                "problem_setting": "BEV detection",
                                "method_route": "Dense BEV cross-attention",
                                "data_and_eval_regime": "SeeingThroughFog",
                                "applicable_conditions": "High GPU compute",
                                "verified_limitation": "29.5 ms latency and blends severe fog noise.",
                            },
                        ],
                        "cross_work_synthesis": "Early fusion methods are fast but propagate uncalibrated fog clutter.",
                    },
                    {
                        "group_id": "G2",
                        "route_title": "Route 2: Late BEV Fusion",
                        "grouping_rationale": "Fuses dense BEV representations.",
                        "shared_comparison_axis": "Global context vs compute cost.",
                        "works": [
                            {
                                "work_id": "park2022calibration",
                                "problem_setting": "Uncertain radar association",
                                "method_route": "Gaussian kernel association",
                                "data_and_eval_regime": "ECCV benchmark",
                                "applicable_conditions": "Visible LiDAR surfaces",
                                "verified_limitation": "Fails when heavy fog erases distant LiDAR surfaces.",
                            }
                        ],
                        "cross_work_synthesis": "Probabilistic kernels still rely on intact LiDAR anchors.",
                    },
                ],
                "excluded_work_ids": [],
                "research_gaps": [
                    {
                        # Fault 5: Ungrounded research gap (0 derived_from_work_ids, not marked author_judgment)
                        "gap_id": "GAP1",
                        "gap_statement": "No method jointly handles pulse-width transmittance and sparse Doppler memory.",
                        "derivation_type": "literature_limitation",
                        "derived_from_work_ids": [],
                        "limitation_evidence_summary": "Existing methods struggle under fog.",
                        "addressed_by_our_mechanism": "We introduce AACG and DGSVM to filter fog spikes in sparse space.",
                        "internal_mechanism_anchors": ["MC1"],
                    }
                ],
                "contributions": [
                    {
                        "contrib_id": "C1",
                        "claim_type": "empirical",
                        # Fault 6 & 7: Exaggerated 98.5% (actual 94.2%), nonexistent Table 9, and absolutist hype!
                        "claim_text": "Our RainGate-3D completely solves all challenges in perception and achieves 98.5% Heavy Fog mAP in Table 9.",
                        "addresses_gap_ids": ["GAP1"],
                        "internal_artifact_anchors": ["Table 9"],
                        "verified_numbers": ["98.5%"],
                        "scope_and_boundary": "Evaluated on SeeingThroughFog-3D.",
                    }
                ],
                "epistemic_disclosures": [],
                "section_prose": {
                    "introduction_heading": "1. Introduction",
                    "introduction_paragraphs": [
                        {
                            "para_id": "P1",
                            "role": "grounded_background",
                            # Fault 1 + Fault 3 (ghost2025magic)
                            "text": "In recent years, autonomous driving perception has attracted widespread attention. Prior systems [cite:ghost2025magic] struggle in bad weather.",
                        },
                        {
                            "para_id": "P2",
                            "role": "prior_routes_tension",
                            # Fault 4: Misattributed year (2024 vs 2020) and misattributed number (99.1% vs 86.4%)
                            "text": "Miller et al. (2024) [cite:miller2020point] achieved 99.1% mAP on urban scenes.",
                        },
                        {
                            "para_id": "P3",
                            "role": "contributions_block",
                            "text": "We propose RainGate-3D, which completely solves all challenges and reaches 98.5% mAP in Table 9.",
                        },
                    ],
                    "related_work_heading": "2. Related Work",
                    "related_work_intro": "We review related studies below.",
                    "related_work_subsections": [
                        {
                            "group_id": "G1",
                            "subheading": "2.1 Related Studies",
                            "paragraphs": [
                                # Fault 2: Chronological single-paper laundry list + Fault 8a: Low coverage (no recent 2024 papers cited!)
                                "In 2020, Miller et al. [cite:miller2020point] proposed point concatenation for urban detection. "
                                "In 2021, Novak et al. [cite:novak2021voxel] developed pillar feature painting for radar channels. "
                                "In 2022, Park et al. [cite:park2022calibration] introduced probabilistic point association kernels."
                            ],
                        }
                    ],
                    "related_work_closing_synthesis": "In summary, unlike prior methods, our RainGate-3D improves fog robustness.",
                },
                "change_log": ["Drafted initial blueprint."],
            }
            (work_dir / "argument_blueprint.json").write_text(json.dumps(flawed_bp, indent=2), encoding="utf-8")

            run_cli(["audit", "--work-dir", str(work_dir), "--strict"], expect_code=1)
            flawed_audit = json.loads((work_dir / "audit_report.json").read_text(encoding="utf-8"))
            codes = {iss["code"] for iss in flawed_audit["issues"]}

            expected_fault_codes = {
                "EN_CLICHE_WIDESPREAD_ATTENTION",        # 1. Cliché opener
                "CHRONOLOGICAL_LAUNDRY_LIST",            # 2a. Chronological listing
                "LAUNDRY_LIST_PROSE_DETECTED",           # 2b. Single-paper laundry list
                "HALLUCINATED_CITATION_ID",              # 3. Ghost citation
                "PRIOR_WORK_YEAR_MISMATCH",              # 4a. Wrong year (2024 vs 2020)
                "PRIOR_WORK_NUMBER_MISMATCH",            # 4b. Wrong prior number (99.1% vs 86.4%)
                "UNGROUNDED_RESEARCH_GAP",               # 5. Gap with zero cited works
                "EXAGGERATED_OR_UNVERIFIED_OWN_METRIC",  # 6a. Exaggerated 98.5% vs 94.2%
                "NONEXISTENT_INTERNAL_ARTIFACT",         # 6b. Nonexistent Table 9
                "EN_HYPE_SOLVES_ALL",                    # 7. Absolutist hype
                "LOW_LITERATURE_COVERAGE",               # 8a. Low coverage (3/6 < 5/6)
                "MISSING_RECENT_LITERATURE_COVERAGE",    # 8b. 0 recent 2024 works cited
                "DANGLING_BLUEPRINT_CITATION",           # 8c. huang2023bevfusion in group but uncited
            }
            missing_detections = expected_fault_codes - codes
            self.assertEqual(
                missing_detections,
                set(),
                f"Auditor missed expected fault codes: {missing_detections}. Actual codes: {codes}",
            )

            # -----------------------------------------------------------------
            # CLEAN AUTHORED BLUEPRINT -> STRICT PASS -> MULTIFORMAT EXPORT
            # -----------------------------------------------------------------
            clean_bp: Dict[str, Any] = {
                "schema_version": "1.0",
                "case_id": "case_en_fusion_001",
                "language": "en",
                "task_mode": "draft_both",
                "section_layout": "separate_sections",
                "citation_style": "ieee",
                "citation_style_explicit": True,
                "output_format": "md",
                "target_filename": "introduction_and_related_work.md",
                "manuscript_title": "RainGate-3D: Attenuation-Aware LiDAR-Radar Fusion for Adverse-Weather 3D Detection",
                "background_framing": {
                    "domain_context": "Safety-critical 3D object detection on embedded autonomous vehicles must maintain reliable localization under heavy rain and dense fog where sensor modalities degrade asymmetrically.",
                    "concrete_technical_bottleneck": "905 nm LiDAR suffers Mie scattering backscatter spikes and range dropouts, whereas 77 GHz radar retains radial velocity and range but introduces coarse azimuth ambiguity and multipath ghost targets.",
                    "why_now_driver": "Deploying multi-modal perception on edge modules under sub-20 ms latency budgets requires filtering weather-corrupted features without dense 3D attention overhead.",
                    "supporting_work_ids": ["miller2020point", "huang2023bevfusion"],
                    "internal_context_anchor": "SEC_01",
                },
                "comparison_dimensions": [
                    "problem_setting",
                    "method_route",
                    "data_and_eval_regime",
                    "applicable_conditions",
                    "explicit_limitations",
                ],
                "related_work_groups": [
                    {
                        "group_id": "G1",
                        "route_title": "Early Point- and Pillar-Level LiDAR-Radar Fusion",
                        "grouping_rationale": "Associates radar returns directly with raw LiDAR points or pillars prior to deep backbone encoding to preserve low latency.",
                        "shared_comparison_axis": "Trade-off between sub-20 ms spatial efficiency and vulnerability to fog backscatter / multipath clutter.",
                        "works": [
                            {
                                "work_id": "miller2020point",
                                "problem_setting": "Urban multi-modal 3D detection",
                                "method_route": "Deterministic k-NN radar-to-LiDAR point concatenation",
                                "data_and_eval_regime": "Urban clear and adverse weather splits (86.4% clear mAP)",
                                "applicable_conditions": "Clean LiDAR returns without atmospheric backscatter",
                                "verified_limitation": "Directly injects Mie fog backscatter clutter into fused point features when visibility drops.",
                            },
                            {
                                "work_id": "novak2021voxel",
                                "problem_setting": "Real-time pillar-based 3D perception",
                                "method_route": "Pillar-level radar cross-section channel painting",
                                "data_and_eval_regime": "Urban driving at 15.0 ms runtime",
                                "applicable_conditions": "Spatially accurate radar azimuth angles",
                                "verified_limitation": "Assumes accurate radar azimuths and suffers false positives from guardrail multipath reflections.",
                            },
                            {
                                "work_id": "park2022calibration",
                                "problem_setting": "Early association under radar angular uncertainty",
                                "method_route": "Gaussian azimuth uncertainty kernels for point association",
                                "data_and_eval_regime": "ECCV multi-modal 3D detection benchmark",
                                "applicable_conditions": "Intact distant LiDAR surface anchors",
                                "verified_limitation": "Treats LiDAR returns as reliable anchors and fails when heavy fog erases distant LiDAR surfaces.",
                            },
                        ],
                        "cross_work_synthesis": "While early fusion methods [cite:miller2020point, novak2021voxel, park2022calibration] maintain low latency, all three lack physical laser attenuation modeling and propagate fog clutter or radar multipath ghosts.",
                    },
                    {
                        "group_id": "G2",
                        "route_title": "Dense Bird's-Eye-View Cross-Attention and Temporal Fusion",
                        "grouping_rationale": "Projects sensor modalities into dense BEV grids to model global cross-modal context and multi-sweep persistence.",
                        "shared_comparison_axis": "Trade-off between global weather context and embedded latency / localized fog bank isolation.",
                        "works": [
                            {
                                "work_id": "huang2023bevfusion",
                                "problem_setting": "Adverse-weather BEV 3D detection",
                                "method_route": "Dense BEV grid projection with deformable cross-attention",
                                "data_and_eval_regime": "SeeingThroughFog benchmark (90.4% mAP, 29.5 ms)",
                                "applicable_conditions": "High-power GPU compute budgets",
                                "verified_limitation": "Dense BEV queries incur 29.5 ms latency and uniform attention weights still blend severe fog noise.",
                            },
                            {
                                "work_id": "kim2024weatherbev",
                                "problem_setting": "Weather-adaptive multi-sensor fusion",
                                "method_route": "Scene-level weather-token-conditioned BEV transformer",
                                "data_and_eval_regime": "Rainy and foggy driving datasets",
                                "applicable_conditions": "Spatially uniform scene weather",
                                "verified_limitation": "Global scene tokens cannot localize spatially heterogeneous fog banks or suppress transient radar multipath ghosts.",
                            },
                            {
                                "work_id": "zhao2024temporalradar",
                                "problem_setting": "Temporal multi-sweep adverse weather detection",
                                "method_route": "Dense multi-frame BEV feature memory bank",
                                "data_and_eval_regime": "Multi-sweep rain/fog benchmarks",
                                "applicable_conditions": "High GPU memory bandwidth",
                                "verified_limitation": "Requires high GPU memory bandwidth for dense BEV tensors and ignores physical laser pulse-width attenuation cues.",
                            },
                        ],
                        "cross_work_synthesis": "Although dense BEV transformers and memory banks [cite:huang2023bevfusion, kim2024weatherbev, zhao2024temporalradar] improve occlusion recall, their dense grid operations exceed embedded 20 ms budgets and ignore voxel-level laser transmittance physics.",
                    },
                ],
                "excluded_work_ids": [],
                "research_gaps": [
                    {
                        "gap_id": "GAP1",
                        "gap_statement": "Existing fusion pipelines either run fast in sparse space while blindly propagating Mie fog backscatter and multipath ghosts, or apply dense BEV attention/memory that exceeds embedded latency budgets without localizing voxel-level laser attenuation.",
                        "derivation_type": "uncovered_regime",
                        "derived_from_work_ids": [
                            "miller2020point", "novak2021voxel", "park2022calibration",
                            "huang2023bevfusion", "kim2024weatherbev", "zhao2024temporalradar",
                        ],
                        "limitation_evidence_summary": "Early sparse methods [miller2020point, novak2021voxel, park2022calibration] lack attenuation gating and multipath filtering, whereas dense BEV methods [huang2023bevfusion, kim2024weatherbev, zhao2024temporalradar] incur 29.5 ms / high memory overhead and use only scene-wide or uncalibrated weights.",
                        "addressed_by_our_mechanism": "RainGate-3D introduces pulse-width Attenuation-Aware Cross-Modal Gating (AACG) and Doppler-Guided Sparse Voxel Memory (DGSVM) directly in sparse pillar space.",
                        "internal_mechanism_anchors": ["MC1", "MC2", "Fig. 1", "Eq. (2)", "Eq. (3)"],
                    }
                ],
                "contributions": [
                    {
                        "contrib_id": "C1",
                        "claim_type": "method",
                        "claim_text": "We propose the Attenuation-Aware Cross-Modal Gate (AACG, Section 3.1, Fig. 1, Eq. (2)), which estimates local laser transmittance from echo pulse-width ratios to suppress Mie fog backscatter prior to cross-modal fusion.",
                        "addresses_gap_ids": ["GAP1"],
                        "internal_artifact_anchors": ["MC1", "Section 3.1", "Fig. 1", "Eq. (2)"],
                        "verified_numbers": [],
                        "scope_and_boundary": "Validated under rigid extrinsic calibration on 905 nm LiDAR and 77 GHz radar.",
                    },
                    {
                        "contrib_id": "C2",
                        "claim_type": "empirical",
                        "claim_text": "We develop Doppler-Guided Sparse Voxel Memory (DGSVM, Section 3.2, Eq. (3)) and demonstrate on SeeingThroughFog-3D and nuScenes-Rain (Table 1, Table 2) that RainGate-3D achieves 94.2% Heavy Fog mAP (+3.8% over the 90.4% BEV baseline) at 16.5 ms embedded Orin-NX latency.",
                        "addresses_gap_ids": ["GAP1"],
                        "internal_artifact_anchors": ["MC2", "Section 3.2", "Eq. (3)", "Table 1", "Table 2"],
                        "verified_numbers": ["94.2%", "3.8%", "90.4%", "16.5 ms"],
                        "scope_and_boundary": "Evaluated on SeeingThroughFog-3D and nuScenes-Rain benchmarks on Orin-NX.",
                    },
                ],
                "epistemic_disclosures": [],
                "section_prose": {
                    "introduction_heading": "1. Introduction",
                    "introduction_paragraphs": [
                        {
                            "para_id": "P_INTRO_1",
                            "role": "grounded_background",
                            "text": "Outdoor 3D object detection for autonomous driving must maintain low-latency localization under heavy rain and dense fog, where sensing modalities experience asymmetric physical degradation. Near-infrared 905 nm LiDAR suffers severe Mie scattering backscatter spikes and range dropouts, whereas 77 GHz millimeter-wave radar preserves radial range and Doppler velocity but introduces coarse azimuth ambiguity and multipath ghost reflections [cite:miller2020point, novak2021voxel].",
                        },
                        {
                            "para_id": "P_INTRO_2",
                            "role": "prior_routes_tension",
                            "text": "Current multi-modal architectures navigate an unresolved trade-off between sparse runtime efficiency and adverse-weather robustness. Early point- and pillar-level fusion pipelines [cite:miller2020point, novak2021voxel, park2022calibration] preserve sub-20 ms inference, yet treat LiDAR returns as uncorrupted geometric anchors or inject uncalibrated radar multipath clutter. Conversely, dense bird's-eye-view (BEV) cross-attention and temporal memory frameworks [cite:huang2023bevfusion, kim2024weatherbev, zhao2024temporalradar] improve occlusion recovery, but incur high memory and latency overhead (29.5 ms in [cite:huang2023bevfusion]) while relying on uniform or scene-level weather tokens that fail to isolate localized fog banks.",
                        },
                        {
                            "para_id": "P_INTRO_3",
                            "role": "gap_and_our_approach",
                            "text": "Consequently, an important operational regime remains unaddressed: filtering localized laser backscatter and transient radar multipath ghosts directly in sparse pillar space within a sub-20 ms embedded compute budget. To bridge this gap, we propose **RainGate-3D**, which couples physical echo pulse-width transmittance estimation with multi-sweep Doppler velocity alignment.",
                        },
                        {
                            "para_id": "P_INTRO_4",
                            "role": "contributions_block",
                            "text": "Our main contributions are summarized as follows:\n- **Physics-Informed Attenuation Gating**: We design the Attenuation-Aware Cross-Modal Gate (AACG, Section 3.1, Fig. 1, Eq. (2)) to estimate voxel-wise laser atmospheric transmittance from echo pulse-width ratios and downweight fog backscatter before fusion.\n- **Sparse Doppler Temporal Memory & Embedded Validation**: We formulate Doppler-Guided Sparse Voxel Memory (DGSVM, Section 3.2, Eq. (3)) to suppress static multipath ghosts across 4 sweeps; on SeeingThroughFog-3D and nuScenes-Rain (Table 1, Table 2), RainGate-3D reaches 94.2% Heavy Fog mAP (+3.8% over the 90.4% BEVFusion baseline) and 95.1% Moderate Fog mAP at 16.5 ms latency on Orin-NX.",
                        },
                    ],
                    "related_work_heading": "2. Related Work",
                    "related_work_intro": "We categorize prior LiDAR-radar 3D detection studies along two methodological routes and compare them across problem setting, fusion granularity, evaluation regime, operating assumptions, and adverse-weather limitations.",
                    "related_work_subsections": [
                        {
                            "group_id": "G1",
                            "subheading": "2.1 Early Point- and Pillar-Level Fusion",
                            "paragraphs": [
                                "Early fusion methods combine radar measurements with raw LiDAR geometry before backbone encoding to minimize computational overhead [cite:miller2020point, novak2021voxel, park2022calibration]. While Miller and Chen (2020) [cite:miller2020point] achieve 86.4% clear-weather mAP via deterministic k-NN point concatenation and Novak and Singh (2021) [cite:novak2021voxel] maintain 15.0 ms runtime through pillar channel painting, both approaches assume clean geometric correspondence: the former injects Mie fog backscatter into point features, whereas the latter suffers false positives from guardrail multipath reflections. Although Park and Gomez (2022) [cite:park2022calibration] relax rigid azimuth matching via Gaussian uncertainty kernels, their formulation still relies on intact LiDAR surface anchors and degrades when dense fog erases distant returns."
                            ],
                        },
                        {
                            "group_id": "G2",
                            "subheading": "2.2 Dense BEV Cross-Attention and Temporal Memory",
                            "paragraphs": [
                                "To overcome sparse association errors, dense BEV fusion frameworks project multi-sensor streams into unified bird's-eye-view grids [cite:huang2023bevfusion, kim2024weatherbev, zhao2024temporalradar]. Huang and Laurent (2023) [cite:huang2023bevfusion] reach 90.4% mAP on SeeingThroughFog via deformable cross-attention, yet incur 29.5 ms latency and blend severe fog clutter across dense queries. Kim and Rossi (2024) [cite:kim2024weatherbev] and Zhao and Becker (2024) [cite:zhao2024temporalradar] extend BEV fusion with scene-level weather tokens and multi-sweep dense memory banks, respectively; however, global weather tokens cannot localize heterogeneous fog patches, and dense multi-frame BEV tensors demand prohibitive memory bandwidth while ignoring physical laser pulse-width cues."
                            ],
                        },
                    ],
                    "related_work_closing_synthesis": "In summary, whereas early sparse fusion [cite:miller2020point, novak2021voxel, park2022calibration] lacks physical clutter gating and dense BEV transformers [cite:huang2023bevfusion, kim2024weatherbev, zhao2024temporalradar] exceed embedded latency budgets, our RainGate-3D embeds pulse-width attenuation gating and Doppler memory directly in sparse pillar space.",
                },
                "change_log": [
                    "Replaced scaffold placeholders with grounded adverse-weather LiDAR-radar background framing.",
                    "Grouped all 6 catalog papers into 2 methodological routes and verified exact numbers against own_work_facts.json and literature_catalog.json.",
                ],
            }
            (work_dir / "argument_blueprint.json").write_text(json.dumps(clean_bp, indent=2), encoding="utf-8")

            # Strict audit with --fail-on-warn must exit 0!
            run_cli(["audit", "--work-dir", str(work_dir), "--strict", "--fail-on-warn"], expect_code=0)
            clean_audit = json.loads((work_dir / "audit_report.json").read_text(encoding="utf-8"))
            self.assertEqual(clean_audit["overall_status"], "PASS")
            self.assertEqual(clean_audit["total_errors"], 0)
            self.assertEqual(clean_audit["total_warnings"], 0)

            # Export in md, tex, docx, txt + real PDF/PNG previews
            run_cli(["export", "--work-dir", str(work_dir), "--output-dir", str(out_dir), "--formats", "md,tex,docx,txt"], expect_code=0)

            md_text = (out_dir / "introduction_and_related_work.md").read_text(encoding="utf-8")
            self.assertNotIn("[cite:", md_text)
            self.assertIn("[1, 2]", md_text)
            self.assertIn("[1-3]", md_text)
            self.assertIn("## References", md_text)
            self.assertIn("[6]", md_text)

            tex_text = (out_dir / "introduction_and_related_work.tex").read_text(encoding="utf-8")
            self.assertIn("\\cite{miller2020point,novak2021voxel}", tex_text)
            self.assertTrue((out_dir / "references.bib").exists())
            self.assertTrue((out_dir / "introduction_and_related_work.docx").exists())
            self.assertTrue((out_dir / "introduction_and_related_work.txt").exists())

            # Verify real PDF + PNG preview files exist and have valid magic bytes
            pdf_preview = out_dir / "introduction_and_related_work_preview.pdf"
            png_preview = out_dir / "preview_page_1.png"
            self.assertTrue(pdf_preview.exists(), "Expected real rendered PDF preview for .docx/.tex export")
            self.assertTrue(png_preview.exists(), "Expected real rendered PNG preview page for .docx/.tex export")
            self.assertTrue(pdf_preview.read_bytes().startswith(b"%PDF-"))
            self.assertTrue(png_preview.read_bytes().startswith(b"\x89PNG"))

            # Verify matrices, traceability ledgers, and result.json contract
            self.assertTrue((out_dir / "related_work_comparison_matrix.md").exists())
            self.assertTrue((out_dir / "related_work_comparison_matrix.csv").exists())
            self.assertTrue((out_dir / "gap_and_contribution_traceability.md").exists())
            self.assertTrue((out_dir / "citation_mapping_ledger.json").exists())
            self.assertTrue((out_dir / "author_confirmation_checklist.md").exists())

            final_res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
            self.assertEqual(final_res["status"], "completed")
            self.assertEqual(final_res["case_id"], "case_en_fusion_001")
            self.assertEqual(final_res["custom_benchmark_slot"], "zzu_p1_w08")
            self.assertEqual(final_res["audit_overall_status"], "PASS")
            self.assertGreaterEqual(len(final_res["artifacts"]), 9)

    def test_02_chinese_cnki_gbt7714_and_cliche_gate(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            in_dir = root / "input"
            work_dir = root / "work"
            out_dir = root / "output"
            in_dir.mkdir(parents=True)

            (in_dir / "case.json").write_text(json.dumps({
                "case_id": "case_zh_bearing_002",
                "language": "zh",
                "citation_style": "gbt7714_numeric",
                "manuscript_title": "变工况下基于物理引导稀疏时频网络的轴承早期故障诊断",
            }, ensure_ascii=False), encoding="utf-8")
            (in_dir / "task.md").write_text("请基于本文方法实验底稿与CNKI文献导出记录撰写中文引言与相关工作（GB/T 7714顺序编码制）。", encoding="utf-8")
            (in_dir / "own_notes.md").write_text(
                "# 方法与实验记录\n\n"
                "## 1 问题背景\n"
                "风电主轴轴承在宽转速波动与强背景冲击噪声下运行，早期微弱裂纹冲击特征极易被转速调制谐波淹没。\n\n"
                "## 2 本文方法\n"
                "- **转速同步阶次解调模块（OSDM，图1，式(1)）**：利用瞬时转频先验消除非平稳相位畸变。\n"
                "- **物理包络稀疏注意力层（PESA，式(2)）**：抑制非周期性随机电磁干扰。\n\n"
                "## 3 实验结果\n"
                "表1：CWRU-VarSpeed变转速基准准确率对比\n"
                "| 方法 | 强噪准确率 |\n"
                "| --- | --- |\n"
                "| ResNet-STFT | 86.2% |\n"
                "| 本文方法 (Ours) | 93.6% |\n",
                encoding="utf-8",
            )
            cnki_txt = (
                "SrcDatabase-来源库: 期刊\n"
                "Title-题名: 基于短时傅里叶卷积网络的旋转机械故障识别\n"
                "Author-作者: 张伟; 李娜\n"
                "Source-文献来源: 机械工程学报\n"
                "PubTime-发表时间: 2021-06-15\n"
                "Summary-摘要: 采用固定窗长STFT提取时频图并在恒定转速下取得86.2%准确率；然而固定时频分辨率难以适应宽范围转速急剧波动。\n\n"
                "SrcDatabase-来源库: 期刊\n"
                "Title-题名: 面向变转速轴承诊断的深度域对抗迁移网络\n"
                "Author-作者: 王磊; 赵敏\n"
                "Source-文献来源: 自动化学报\n"
                "PubTime-发表时间: 2023-09-10\n"
                "Summary-摘要: 通过全局特征分布对齐缓解工况偏移，然而训练阶段依赖目标转速无标签样本且忽略了故障冲击特征的物理阶次谐波结构。\n\n"
                "SrcDatabase-来源库: 期刊\n"
                "Title-题名: 小波脊线提取与稀疏字典学习的微弱故障检测\n"
                "Author-作者: 陈浩; 刘洋\n"
                "Source-文献来源: 振动工程学报\n"
                "PubTime-发表时间: 2024-03-20\n"
                "Summary-摘要: 利用迭代小波脊线追踪瞬时频率，在低噪条件下可解释性强，然而交替凸优化求解耗时高且对强非高斯脉冲噪声敏感。\n"
            )
            (in_dir / "cnki_refs.txt").write_text(cnki_txt, encoding="utf-8")

            run_cli(["prepare", "--input-dir", str(in_dir), "--work-dir", str(work_dir), "--output-dir", str(out_dir)])
            lit_cat = json.loads((work_dir / "literature_catalog.json").read_text(encoding="utf-8"))
            self.assertEqual(lit_cat["total_works"], 3)
            wids = [w["work_id"] for w in lit_cat["works"]]

            # First verify Chinese cliché opener is blocked
            zh_bp = {
                "schema_version": "1.0",
                "case_id": "case_zh_bearing_002",
                "language": "zh",
                "task_mode": "draft_both",
                "section_layout": "separate_sections",
                "citation_style": "gbt7714_numeric",
                "citation_style_explicit": True,
                "output_format": "md",
                "target_filename": "introduction_and_related_work.md",
                "manuscript_title": "变工况下基于物理引导稀疏时频网络的轴承早期故障诊断",
                "background_framing": {
                    "domain_context": "风电主轴轴承在宽转速波动与强背景噪声下运行，微弱裂纹冲击极易被转速谐波掩盖。",
                    "concrete_technical_bottleneck": "非平稳转速导致故障特征频率发生非线性时变漂移，同时强电磁脉冲破坏纯数据驱动特征稳健性。",
                    "why_now_driver": "在线边缘监测要求在不获取目标工况样本的前提下实现高可靠早期预警。",
                    "supporting_work_ids": [wids[0], wids[1]],
                    "internal_context_anchor": "SEC_01",
                },
                "comparison_dimensions": ["problem_setting", "method_route", "applicable_conditions", "explicit_limitations"],
                "related_work_groups": [
                    {
                        "group_id": "G1",
                        "route_title": "数据驱动时频表征与域迁移路线",
                        "grouping_rationale": "利用深度卷积与分布对齐学习工况不变特征。",
                        "shared_comparison_axis": "端到端表征能力与变转速泛化边界。",
                        "works": [
                            {
                                "work_id": wids[0],
                                "problem_setting": "恒定转速故障识别",
                                "method_route": "固定窗长STFT卷积网络",
                                "data_and_eval_regime": "恒定工况（86.2%准确率）",
                                "applicable_conditions": "转速平稳场景",
                                "verified_limitation": "固定时频分辨率难以适应宽范围转速急剧波动。",
                            },
                            {
                                "work_id": wids[1],
                                "problem_setting": "跨转速无监督域适应",
                                "method_route": "全局特征分布对抗对齐",
                                "data_and_eval_regime": "变转速迁移任务",
                                "applicable_conditions": "预先采集目标转速无标签样本",
                                "verified_limitation": "依赖目标转速样本且忽略了故障冲击的物理阶次谐波结构。",
                            },
                        ],
                        "cross_work_synthesis": f"尽管深度时频与迁移网络 [cite:{wids[0]}, {wids[1]}] 提升了特征拟合能力，但仍受限于固定窗分辨率或对目标域样本的依赖。",
                    },
                    {
                        "group_id": "G2",
                        "route_title": "信号物理分解与稀疏字典路线",
                        "grouping_rationale": "利用瞬时频率追踪与稀疏优化提取物理冲击分量。",
                        "shared_comparison_axis": "物理可解释性与强脉冲噪声鲁棒性。",
                        "works": [
                            {
                                "work_id": wids[2],
                                "problem_setting": "非平稳微弱故障检测",
                                "method_route": "迭代小波脊线追踪与稀疏字典学习",
                                "data_and_eval_regime": "变转速振动信号",
                                "applicable_conditions": "信噪比较高且允许离线迭代求解",
                                "verified_limitation": "交替凸优化耗时高且对强非高斯脉冲噪声敏感。",
                            }
                        ],
                        "cross_work_synthesis": f"稀疏脊线方法 [cite:{wids[2]}] 具备明确物理意义，然而难以兼顾强非高斯脉冲抑制与实时前向推理。",
                    },
                ],
                "excluded_work_ids": [],
                "research_gaps": [
                    {
                        "gap_id": "GAP1",
                        "gap_statement": "现有方法尚未在不依赖目标工况样本的前提下将瞬时转频阶次解调与强脉冲稀疏注意力融合。",
                        "derivation_type": "literature_limitation",
                        "derived_from_work_ids": wids,
                        "limitation_evidence_summary": "纯深度学习方法忽略物理阶次结构或依赖目标域样本，而传统稀疏脊线优化抗强脉冲干扰弱且耗时长。",
                        "addressed_by_our_mechanism": "本文构建OSDM阶次解调与PESA物理包络稀疏注意力层实现端到端抗噪解调。",
                        "internal_mechanism_anchors": ["MC1", "MC2", "图1", "式(1)", "式(2)"],
                    }
                ],
                "contributions": [
                    {
                        "contrib_id": "C1",
                        "claim_type": "method_and_empirical",
                        "claim_text": "提出结合转速同步阶次解调模块（OSDM，图1，式(1)）与物理包络稀疏注意力层（PESA，式(2)）的诊断框架，在CWRU-VarSpeed强噪基准（表1）上取得93.6%的准确率（较86.2%基线提升7.4%）。",
                        "addresses_gap_ids": ["GAP1"],
                        "internal_artifact_anchors": ["MC1", "MC2", "图1", "式(1)", "式(2)", "表1"],
                        "verified_numbers": ["93.6%", "86.2%", "7.4%"],
                        "scope_and_boundary": "适用于具备转速脉冲或瞬时转频估计的风电旋转机械故障监测。",
                    }
                ],
                "epistemic_disclosures": [],
                "section_prose": {
                    "introduction_heading": "1 引言",
                    "introduction_paragraphs": [
                        {
                            "para_id": "P1",
                            "role": "grounded_background",
                            # Inject ZH cliché first to assert detection!
                            "text": f"近年来，随着深度学习技术的快速发展，旋转机械故障诊断受到了学术界和工业界的广泛关注 [cite:{wids[0]}]。",
                        },
                        {
                            "para_id": "P2",
                            "role": "prior_routes_tension",
                            "text": f"现有研究主要沿数据驱动特征迁移 [cite:{wids[0]}, {wids[1]}] 与物理信号稀疏分解 [cite:{wids[2]}] 两条路径展开，然而前者忽略阶次物理结构，后者对强电磁脉冲敏感。",
                        },
                        {
                            "para_id": "P3",
                            "role": "contributions_block",
                            "text": "针对上述空白，本文提出物理引导稀疏时频网络：\n- **物理阶次解调与抗噪注意力**：设计OSDM模块（图1，式(1)）与PESA层（式(2)），在CWRU-VarSpeed变转速实验（表1）中达到93.6%准确率（较86.2%基线提升7.4%）。",
                        },
                    ],
                    "related_work_heading": "2 相关工作",
                    "related_work_intro": "本文从问题设定、技术路线、适用条件与核心局限四个维度对相关文献进行比较。",
                    "related_work_subsections": [
                        {
                            "group_id": "G1",
                            "subheading": "2.1 数据驱动时频表征与域迁移方法",
                            "paragraphs": [
                                f"数据驱动方法旨在从二维时频谱或跨域特征中自动学习判别模式 [cite:{wids[0]}, {wids[1]}]。张伟等（2021）[cite:{wids[0]}] 在恒定工况下利用固定窗STFT取得86.2%准确率，然而固定分辨率难以匹配急剧转速波动；相比之下，王磊等（2023）[cite:{wids[1]}] 引入深度域对抗网络缓解分布偏移，但训练过程依赖目标转速样本且忽略了故障冲击的物理阶次谐波结构。"
                            ],
                        },
                        {
                            "group_id": "G2",
                            "subheading": "2.2 物理信号分解与稀疏字典学习",
                            "paragraphs": [
                                f"不同于黑箱深度网络，陈浩等（2024）[cite:{wids[2]}] 基于小波脊线追踪与稀疏字典学习直接提取瞬时故障频率，在低噪条件下物理可解释性强；然而其交替凸优化求解开销较高，且在强非高斯电磁脉冲干扰下易发生脊线追踪偏离。"
                            ],
                        },
                    ],
                    "related_work_closing_synthesis": f"综上所述，不同于忽略阶次先验的深度迁移网络 [cite:{wids[0]}, {wids[1]}] 与抗脉冲较弱的离线稀疏字典方法 [cite:{wids[2]}]，本文将同步阶次解调直接嵌入端到端稀疏注意力网络。",
                },
                "change_log": ["完成中文引言与相关工作结构化起草。"],
            }
            (work_dir / "argument_blueprint.json").write_text(json.dumps(zh_bp, ensure_ascii=False, indent=2), encoding="utf-8")
            run_cli(["audit", "--work-dir", str(work_dir), "--strict"], expect_code=1)
            rep_cliche = json.loads((work_dir / "audit_report.json").read_text(encoding="utf-8"))
            self.assertIn("ZH_CLICHE_RAPID_DEV_ATTENTION", {i["code"] for i in rep_cliche["issues"]})

            # Fix opening sentence to concrete technical framing -> PASS & Export GB/T 7714
            zh_bp["section_prose"]["introduction_paragraphs"][0]["text"] = (
                f"风电主轴轴承长期服役于宽范围转速波动与强电磁冲击共存的非平稳工况，早期微弱裂纹包络特征极易发生时变频率畸变并被背景谐波淹没 [cite:{wids[0]}, {wids[2]}]。"
            )
            (work_dir / "argument_blueprint.json").write_text(json.dumps(zh_bp, ensure_ascii=False, indent=2), encoding="utf-8")
            run_cli(["audit", "--work-dir", str(work_dir), "--strict", "--fail-on-warn"], expect_code=0)
            run_cli(["export", "--work-dir", str(work_dir), "--output-dir", str(out_dir)], expect_code=0)

            zh_md = (out_dir / "introduction_and_related_work.md").read_text(encoding="utf-8")
            self.assertIn("## 参考文献", zh_md)
            self.assertIn("[J]. 机械工程学报", zh_md)

    def test_03_empty_bibliography_honest_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            in_dir = root / "input"
            work_dir = root / "work"
            out_dir = root / "output"
            in_dir.mkdir(parents=True)

            (in_dir / "case.json").write_text(json.dumps({"case_id": "case_empty_bib_003"}), encoding="utf-8")
            (in_dir / "task.md").write_text("Draft Introduction and Related Work when only our method outline is available (no .bib provided yet).", encoding="utf-8")
            (in_dir / "own_outline.md").write_text(
                "# Method Outline\n- **Adaptive Flux Limiter (AFL, Eq. (1))**: Preserves positivity in stiff reacting flows.\n",
                encoding="utf-8",
            )

            run_cli(["prepare", "--input-dir", str(in_dir), "--work-dir", str(work_dir), "--output-dir", str(out_dir)])
            bp = json.loads((work_dir / "argument_blueprint.json").read_text(encoding="utf-8"))
            bp["background_framing"]["domain_context"] = "High-speed reacting flow simulations encounter severe numerical oscillations across steep shock-flame discontinuities."
            bp["background_framing"]["concrete_technical_bottleneck"] = "Classical high-order schemes violate species mass-fraction positivity near stiff source terms."
            bp["background_framing"]["why_now_driver"] = "Detonation propulsion design demands positivity-preserving schemes without excessive numerical dissipation."
            bp["research_gaps"][0]["gap_statement"] = "In our assessment, decoupling shock limiting from stiff chemical source stiffness leaves positivity unguaranteed."
            bp["research_gaps"][0]["addressed_by_our_mechanism"] = "Our Adaptive Flux Limiter (AFL, Eq. (1)) bounds flux updates locally."
            bp["contributions"] = [
                {
                    "contrib_id": "C1",
                    "claim_type": "method",
                    "claim_text": "We formulate the Adaptive Flux Limiter (AFL, Eq. (1)) for positivity-preserving reacting flow integration [AUTHOR_CONFIRM: insert benchmark shock-tube error metrics once runs complete].",
                    "addresses_gap_ids": ["GAP1"],
                    "internal_artifact_anchors": ["MC1", "Eq. (1)"],
                    "verified_numbers": [],
                    "scope_and_boundary": "Scoped to compressible reacting Euler equations.",
                }
            ]
            bp["section_prose"]["introduction_paragraphs"] = [
                {
                    "para_id": "P1",
                    "role": "grounded_background",
                    "text": "Numerical simulation of compressible reacting flows must resolve sharp shock-flame interfaces without generating negative species concentrations [CITATION_NEEDED: classical high-order shock-capturing schemes].",
                },
                {
                    "para_id": "P2",
                    "role": "prior_routes_tension",
                    "text": "Existing flux-limiting and operator-splitting strategies [CITATION_NEEDED: positivity-preserving CFD limiters] face a trade-off between sharp interface resolution and stiff source stability.",
                },
                {
                    "para_id": "P3",
                    "role": "contributions_block",
                    "text": "In our assessment (working hypothesis pending external benchmark literature), coupling local source stiffness into flux bounds closes this stability gap:\n- **Adaptive Flux Limiter**: We introduce AFL (Eq. (1)) to preserve positivity [AUTHOR_CONFIRM: add quantitative shock-tube L1 error].",
                },
            ]
            bp["section_prose"]["related_work_intro"] = "External bibliography was not supplied; key prior routes are marked with citation placeholders for author completion."
            bp["section_prose"]["related_work_subsections"] = []
            bp["section_prose"]["related_work_closing_synthesis"] = ""
            (work_dir / "argument_blueprint.json").write_text(json.dumps(bp, indent=2), encoding="utf-8")

            run_cli(["audit", "--work-dir", str(work_dir), "--strict"], expect_code=0)
            run_cli(["export", "--work-dir", str(work_dir), "--output-dir", str(out_dir)], expect_code=0)

            res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
            self.assertEqual(res["status"], "partial")
            self.assertGreaterEqual(len(res["uncertainty"]), 2)
            md_out = (out_dir / "introduction_and_related_work.md").read_text(encoding="utf-8")
            self.assertIn("[CITATION_NEEDED:", md_out)
            self.assertNotIn("## References", md_out)

    def test_04_related_work_only_apa7_narrative_compilation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            in_dir = root / "input"
            work_dir = root / "work"
            out_dir = root / "output"
            in_dir.mkdir(parents=True)

            (in_dir / "case.json").write_text(json.dumps({
                "case_id": "case_apa_rw_004",
                "task_mode": "related_work_only",
                "citation_style": "apa7",
            }), encoding="utf-8")
            (in_dir / "task.md").write_text("Write ONLY the Related Work section in APA 7 author-year format.", encoding="utf-8")
            (in_dir / "own.md").write_text("# Method\n- **Dual-Graph Adapter (DGA)**: Bridges local and spectral views.\n", encoding="utf-8")
            (in_dir / "refs.json").write_text(json.dumps([
                {
                    "work_id": "zhao2023spec",
                    "authors": "Zhao, Mei and Lin, Kai",
                    "year": "2023",
                    "title": "Spectral Filtering on Heterophilic Graphs",
                    "venue": "Journal of Graph Learning",
                    "abstract": "Uses global polynomial filters; however requires expensive full-graph eigen-bounds.",
                },
                {
                    "work_id": "adams2022local",
                    "authors": "Adams, Claire and Bell, Noah and Carter, Sam",
                    "year": "2022",
                    "title": "Local Ego-Graph Message Passing",
                    "venue": "Proc. ICML",
                    "abstract": "Aggregates 1-hop ego neighborhoods rapidly, yet misses long-range structural heterophily.",
                },
            ]), encoding="utf-8")

            run_cli(["prepare", "--input-dir", str(in_dir), "--work-dir", str(work_dir), "--output-dir", str(out_dir)])
            bp = json.loads((work_dir / "argument_blueprint.json").read_text(encoding="utf-8"))
            bp["related_work_groups"] = [
                {
                    "group_id": "G1",
                    "route_title": "Spectral vs Local Graph Filtering",
                    "grouping_rationale": "Contrasts global spectral polynomials with local spatial ego-aggregation.",
                    "shared_comparison_axis": "Receptive field vs computational complexity.",
                    "works": [
                        {
                            "work_id": "zhao2023spec",
                            "problem_setting": "Heterophilic node classification",
                            "method_route": "Global polynomial spectral filtering",
                            "data_and_eval_regime": "Benchmark heterophilic graphs",
                            "applicable_conditions": "Medium-scale static graphs",
                            "verified_limitation": "Requires expensive full-graph eigen-bounds.",
                        },
                        {
                            "work_id": "adams2022local",
                            "problem_setting": "Scalable node representation",
                            "method_route": "1-hop ego-graph spatial aggregation",
                            "data_and_eval_regime": "Large graphs",
                            "applicable_conditions": "Locally informative neighborhoods",
                            "verified_limitation": "Misses long-range structural heterophily.",
                        },
                    ],
                    "cross_work_synthesis": "Whereas [cite:zhao2023spec] captures global heterophily at high spectral cost, [cite:adams2022local] scales linearly but loses distant signals.",
                }
            ]
            bp["research_gaps"] = [
                {
                    "gap_id": "GAP1",
                    "gap_statement": "Prior methods trade off global heterophily capture against linear local scalability.",
                    "derivation_type": "inter_study_conflict",
                    "derived_from_work_ids": ["zhao2023spec", "adams2022local"],
                    "limitation_evidence_summary": "Spectral filters require global bounds while local ego-nets miss long-range links.",
                    "addressed_by_our_mechanism": "Our Dual-Graph Adapter (DGA) couples sparse spectral sketches with local message passing.",
                    "internal_mechanism_anchors": ["MC1"],
                }
            ]
            bp["section_prose"]["related_work_intro"] = "We compare spectral and spatial graph formulations [cite:zhao2023spec, adams2022local]."
            bp["section_prose"]["related_work_subsections"] = [
                {
                    "group_id": "G1",
                    "subheading": "2.1 Spectral and Local Graph Formulations",
                    "paragraphs": [
                        "Adams et al. [cite:adams2022local] aggregate 1-hop ego-graphs efficiently, whereas Zhao and Lin [cite:zhao2023spec] model global heterophily via polynomial filters; however, local aggregation misses long-range dependencies while global spectral filtering requires expensive eigen-bounds."
                    ],
                }
            ]
            bp["section_prose"]["related_work_closing_synthesis"] = "Unlike purely local [cite:adams2022local] or purely global spectral designs [cite:zhao2023spec], our Dual-Graph Adapter unifies both regimes."
            (work_dir / "argument_blueprint.json").write_text(json.dumps(bp, indent=2), encoding="utf-8")

            run_cli(["audit", "--work-dir", str(work_dir), "--strict", "--fail-on-warn"], expect_code=0)
            run_cli(["export", "--work-dir", str(work_dir), "--output-dir", str(out_dir)], expect_code=0)

            apa_md = (out_dir / "introduction_and_related_work.md").read_text(encoding="utf-8")
            # Check parenthetical alphabetical multi-citation AND smart narrative year-only compilation!
            self.assertIn("(Zhao & Lin, 2023; Adams et al., 2022)", apa_md)
            self.assertIn("Adams et al. (2022)", apa_md)
            self.assertIn("Zhao and Lin (2023)", apa_md)
            # Check alphabetical reference order (Adams before Zhao)
            self.assertLess(apa_md.index("Adams, C."), apa_md.index("Zhao, M."))

    def test_05_strict_harbor_submission_compliance(self) -> None:
        self.assertTrue(SUBMISSION_DIR.exists())
        all_items = list(SUBMISSION_DIR.rglob("*"))
        files = [p for p in all_items if p.is_file()]

        # 1. No symlinks
        for p in all_items:
            self.assertFalse(p.is_symlink(), f"Forbidden symlink in submission/: {p}")

        # 2. Zero __pycache__ or .pyc
        for p in all_items:
            self.assertNotEqual(p.name, "__pycache__", f"Forbidden __pycache__ in submission/: {p}")
            self.assertNotEqual(p.suffix.lower(), ".pyc", f"Forbidden .pyc file in submission/: {p}")

        # 3. File count <= 50
        self.assertLessEqual(len(files), 50, f"Too many files in submission/: {len(files)} > 50")
        self.assertGreaterEqual(len(files), 15)

        # 4. Every file UTF-8 text, <= 500 KB, total <= 2 MB, zero hardcoded workspace paths
        total_bytes = 0
        forbidden_substrings = ["d:\\game", "d:/game", "/app/submission"]
        for f in files:
            raw = f.read_bytes()
            sz = len(raw)
            total_bytes += sz
            self.assertLessEqual(sz, 500 * 1024, f"File exceeds 500KB limit: {f} ({sz} bytes)")
            self.assertNotIn(b"\x00", raw, f"Binary NUL byte found in submission file: {f}")
            text = raw.decode("utf-8")  # Strict UTF-8 check
            low = text.lower()
            for bad in forbidden_substrings:
                self.assertNotIn(bad, low, f"Forbidden hardcoded path '{bad}' found in {f}")

        self.assertLessEqual(total_bytes, 2 * 1024 * 1024, f"Total submission size {total_bytes} > 2MB")

        # 5. Valid SKILL.md YAML frontmatter
        skill_md = (SUBMISSION_DIR / "SKILL.md").read_text(encoding="utf-8")
        self.assertTrue(skill_md.startswith("---\n"), "SKILL.md must begin with YAML frontmatter ---")
        fm_end = skill_md.find("\n---\n", 4)
        self.assertGreater(fm_end, 10, "SKILL.md missing closing --- frontmatter delimiter")
        fm_block = skill_md[4:fm_end]
        self.assertIn("name: intro-related-work-writer", fm_block)
        self.assertIn("description:", fm_block)

        # 6. Every file in examples/ must carry illustrative example notice
        for ex_f in (SUBMISSION_DIR / "examples").iterdir():
            if ex_f.is_file():
                txt = ex_f.read_text(encoding="utf-8")
                self.assertIn("ILLUSTRATIVE EXAMPLE ONLY", txt, f"Example file {ex_f.name} missing illustrative disclaimer")

    def test_06_pdf_and_docx_ingestion_and_revise_mode(self) -> None:
        import docx  # type: ignore
        try:
            import pymupdf as mupdf  # type: ignore
        except ImportError:
            import fitz as mupdf  # type: ignore

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            in_dir = root / "input"
            work_dir = root / "work"
            out_dir = root / "output"
            (in_dir / "papers").mkdir(parents=True)

            # Create a real PDF paper in papers/
            pdf_path = in_dir / "papers" / "chen2023_catalyst.pdf"
            doc_pdf = mupdf.open()
            page = doc_pdf.new_page()
            page.insert_text(
                (50, 72),
                "Bimetallic Core-Shell Electrocatalysts for Acidic OER\n"
                "Chen, Lin and Alvarez, Marco (2023)\n"
                "Abstract: Achieves 240 mV overpotential at 10 mA/cm2; however rapid iridium dissolution occurs after 12 hours under high current density.",
                fontsize=11,
            )
            doc_pdf.save(str(pdf_path))
            doc_pdf.close()

            # Create a real DOCX own method + table file
            docx_path = in_dir / "own_experiment_results.docx"
            wdoc = docx.Document()
            wdoc.add_heading("OxideLattice-Stabilized OER Catalyst", level=1)
            wdoc.add_heading("Method", level=2)
            wdoc.add_paragraph("- Lattice-Oxygen Anchoring Layer (LOAL, Fig. 1, Eq. (1)): Suppresses Ir leaching in 0.5 M H2SO4.")
            wdoc.add_heading("Experiments", level=2)
            tbl = wdoc.add_table(rows=3, cols=2)
            tbl.rows[0].cells[0].text = "Catalyst"
            tbl.rows[0].cells[1].text = "Stability Hours"
            tbl.rows[1].cells[0].text = "IrO2-Baseline"
            tbl.rows[1].cells[1].text = "12.0"
            tbl.rows[2].cells[0].text = "LOAL-IrO2 (Ours)"
            tbl.rows[2].cells[1].text = "180.0"
            wdoc.save(str(docx_path))

            # Create an existing rough draft to trigger revise_and_verify + unspecified citation style fallback
            (in_dir / "rough_draft_intro.md").write_text(
                "# Introduction\nIn recent years, green hydrogen has attracted widespread attention.\n",
                encoding="utf-8",
            )
            (in_dir / "case.json").write_text(json.dumps({"case_id": "case_pdf_docx_006"}), encoding="utf-8")
            (in_dir / "task.md").write_text("Revise the rough draft using our DOCX experimental results and the related PDF paper.", encoding="utf-8")

            run_cli(["prepare", "--input-dir", str(in_dir), "--work-dir", str(work_dir), "--output-dir", str(out_dir)])
            manifest = json.loads((work_dir / "manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["configuration"]["task_mode"], "revise_and_verify")
            self.assertFalse(manifest["configuration"]["citation_style_explicit"])

            own_facts = json.loads((work_dir / "own_work_facts.json").read_text(encoding="utf-8"))
            lit_cat = json.loads((work_dir / "literature_catalog.json").read_text(encoding="utf-8"))
            self.assertEqual(lit_cat["total_works"], 1)
            self.assertEqual(lit_cat["works"][0]["evidence_level"], "full_text")
            wid = lit_cat["works"][0]["work_id"]

            vals = [round(float(m["numeric_value"]), 1) for m in own_facts["verified_metrics"]]
            self.assertIn(180.0, vals)

            bp = json.loads((work_dir / "argument_blueprint.json").read_text(encoding="utf-8"))
            bp["background_framing"]["domain_context"] = "Proton-exchange-membrane water electrolyzers require acidic oxygen evolution reaction (OER) anodes that resist noble-metal dissolution."
            bp["background_framing"]["concrete_technical_bottleneck"] = "High anodic potentials trigger lattice oxygen oxidation and rapid iridium leaching within tens of hours."
            bp["background_framing"]["why_now_driver"] = "Gigawatt-scale intermittent electrolysis demands durable low-iridium anodes under dynamic current loads."
            bp["related_work_groups"][0]["route_title"] = "Core-Shell Bimetallic OER Catalysts"
            bp["related_work_groups"][0]["grouping_rationale"] = "Modulates surface d-band centers via core-shell alloying."
            bp["related_work_groups"][0]["shared_comparison_axis"] = "Initial overpotential vs acidic dissolution durability."
            bp["related_work_groups"][0]["works"][0]["method_route"] = "Bimetallic core-shell electrocatalyst"
            bp["related_work_groups"][0]["works"][0]["data_and_eval_regime"] = "Acidic OER at 10 mA/cm2"
            bp["related_work_groups"][0]["works"][0]["applicable_conditions"] = "Short-duration low current density"
            bp["related_work_groups"][0]["works"][0]["verified_limitation"] = "Rapid iridium dissolution occurs after 12 hours under high current density."
            bp["related_work_groups"][0]["cross_work_synthesis"] = f"Although core-shell alloying [cite:{wid}] lowers initial overpotential, unanchored surface sites dissolve rapidly."
            bp["research_gaps"] = [{
                "gap_id": "GAP1",
                "gap_statement": "Core-shell electrocatalysts achieve low initial overpotential yet suffer rapid iridium dissolution after 12 hours.",
                "derivation_type": "literature_limitation",
                "derived_from_work_ids": [wid],
                "limitation_evidence_summary": "Documented rapid iridium dissolution after 12 hours in acidic OER.",
                "addressed_by_our_mechanism": "Our Lattice-Oxygen Anchoring Layer (LOAL) stabilizes interfacial oxygen coordination.",
                "internal_mechanism_anchors": ["Fig. 1", "Eq. (1)", "Table 1"],
            }]
            bp["contributions"] = [{
                "contrib_id": "C1",
                "claim_type": "empirical",
                "claim_text": "We introduce the Lattice-Oxygen Anchoring Layer (LOAL, Fig. 1, Eq. (1)), extending acidic OER stability from 12.0 hours to 180.0 hours (15x improvement, Table 1).",
                "addresses_gap_ids": ["GAP1"],
                "internal_artifact_anchors": ["Fig. 1", "Eq. (1)", "Table 1"],
                "verified_numbers": ["12.0", "180.0", "15x"],
                "scope_and_boundary": "Tested in 0.5 M H2SO4 acidic electrolyte.",
            }]
            bp["section_prose"]["introduction_paragraphs"] = [
                {"para_id": "P1", "role": "grounded_background", "text": f"Acidic oxygen evolution reaction (OER) anodes in proton-exchange-membrane electrolyzers face severe iridium dissolution under high anodic potentials [cite:{wid}]."},
                {"para_id": "P2", "role": "prior_routes_tension", "text": f"While bimetallic core-shell catalysts [cite:{wid}] reduce initial overpotential to 240 mV, rapid iridium leaching degrades stability within 12 hours."},
                {"para_id": "P3", "role": "contributions_block", "text": "To stabilize active sites without sacrificing activity, we propose LOAL-IrO2:\n- **Lattice-Oxygen Anchoring**: We design LOAL (Fig. 1, Eq. (1)) to suppress Ir leaching, extending stability from 12.0 to 180.0 hours (15x, Table 1)."},
            ]
            bp["section_prose"]["related_work_intro"] = "We examine prior acidic OER catalyst designs along activity and dissolution durability."
            bp["section_prose"]["related_work_subsections"] = [{
                "group_id": "G1",
                "subheading": "2.1 Core-Shell Acidic OER Electrocatalysts",
                "paragraphs": [f"Core-shell architectures tune surface electronic structure for acidic OER [cite:{wid}]; however, despite reaching 240 mV overpotential, rapid iridium dissolution occurs after 12 hours under high current density."],
            }]
            bp["section_prose"]["related_work_closing_synthesis"] = f"Unlike unanchored core-shell catalysts [cite:{wid}] that dissolve after 12 hours, our LOAL-IrO2 anchors interfacial lattice oxygen for 180.0-hour durability."
            bp["change_log"].append("Eliminated cliché opener from rough_draft_intro.md and anchored stability claims to DOCX Table 1 and PDF paper evidence.")
            (work_dir / "argument_blueprint.json").write_text(json.dumps(bp, indent=2), encoding="utf-8")

            run_cli(["audit", "--work-dir", str(work_dir), "--strict", "--fail-on-warn"], expect_code=0)
            run_cli(["export", "--work-dir", str(work_dir), "--output-dir", str(out_dir)], expect_code=0)
            res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
            self.assertEqual(res["status"], "completed")
            # Verify style_assumption uncertainty was preserved cleanly
            self.assertTrue(any(u["type"] == "style_assumption" for u in res["uncertainty"]))

    def test_07_inline_case_json_equivalence_and_provenance(self) -> None:
        own_prose = (
            "# SparseGate-Edge: Low-Latency Fog-Resilient 3D Detection\n\n"
            "## 1. Problem Context\n"
            "Embedded LiDAR-radar detectors must suppress fog backscatter without exceeding strict edge latency budgets.\n\n"
            "## 2. Proposed Method\n"
            "- **Attenuation Sparse Gate (ASG, Section 2.1, Eq. (1))**: Filters fog-corrupted LiDAR voxels prior to pillar fusion.\n\n"
            "## 3. Experiments\n"
            "Evaluated on SeeingThroughFog-3D (Table 1), SparseGate-Edge achieves 93.4% mAP at 12 ms end-to-end latency on Jetson Orin.\n"
        )
        bib_entry = (
            "@inproceedings{miller2020point,\n"
            "  author = {Miller, Lucas and Chen, Wei},\n"
            "  title = {Early Point-Level LiDAR-Radar Concatenation for Urban 3D Detection},\n"
            "  booktitle = {Proc. IEEE ICRA},\n"
            "  year = {2020},\n"
            "  pages = {1201--1208},\n"
            "  abstract = {Projects radar returns onto raw LiDAR points via k-NN association, achieving 86.4% mAP in clear weather, however directly injects Mie fog backscatter clutter under dense fog.}\n"
            "}\n"
        )
        inline_ref_dict = {
            "citekey": "miller2020point",
            "authors": "Miller, Lucas and Chen, Wei",
            "title": "Early Point-Level LiDAR-Radar Concatenation for Urban 3D Detection",
            "booktitle": "Proc. IEEE ICRA",
            "year": 2020,
            "pages": "1201-1208",
            "abstract": "Projects radar returns onto raw LiDAR points via k-NN association, achieving 86.4% mAP in clear weather, however directly injects Mie fog backscatter clutter under dense fog.",
        }

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            # Case A: Inline case.json ONLY (no standalone .md or .bib files)
            in_a, work_a, out_a = root / "in_a", root / "work_a", root / "out_a"
            in_a.mkdir(parents=True)
            (in_a / "case.json").write_text(json.dumps({
                "case_id": "case_inline_eq_007",
                "language": "en",
                "citation_style": "ieee",
                "task": "Write an IEEE Introduction and Related Work for SparseGate-Edge.",
                "own_materials": own_prose,
                "references": [inline_ref_dict],
            }, ensure_ascii=False, indent=2), encoding="utf-8")

            # Case B: Exact same content in standalone own_notes.md and refs.bib
            in_b, work_b, out_b = root / "in_b", root / "work_b", root / "out_b"
            in_b.mkdir(parents=True)
            (in_b / "case.json").write_text(json.dumps({
                "case_id": "case_inline_eq_007",
                "language": "en",
                "citation_style": "ieee",
                "task": "Write an IEEE Introduction and Related Work for SparseGate-Edge.",
            }, ensure_ascii=False, indent=2), encoding="utf-8")
            (in_b / "own_notes.md").write_text(own_prose, encoding="utf-8")
            (in_b / "refs.bib").write_text(bib_entry, encoding="utf-8")

            run_cli(["prepare", "--input-dir", str(in_a), "--work-dir", str(work_a), "--output-dir", str(out_a)])
            run_cli(["prepare", "--input-dir", str(in_b), "--work-dir", str(work_b), "--output-dir", str(out_b)])

            man_a = json.loads((work_a / "manifest.json").read_text(encoding="utf-8"))
            man_b = json.loads((work_b / "manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(man_a["configuration"], man_b["configuration"])
            self.assertEqual(len(man_a["inline_own_materials"]), 1)
            self.assertEqual(len(man_a["inline_literature_sources"]), 1)

            lit_a = json.loads((work_a / "literature_catalog.json").read_text(encoding="utf-8"))
            lit_b = json.loads((work_b / "literature_catalog.json").read_text(encoding="utf-8"))
            self.assertEqual(lit_a["total_works"], 1)
            self.assertEqual(lit_b["total_works"], 1)
            wa, wb = lit_a["works"][0], lit_b["works"][0]
            self.assertEqual(wa["title"], wb["title"])
            self.assertEqual(wa["first_author_surname"], wb["first_author_surname"])
            self.assertEqual(wa["year"], wb["year"])
            self.assertEqual(wa["venue"], wb["venue"])
            self.assertTrue(
                any(sf.startswith("case.json#references") for sf in wa["source_files"]),
                f"Expected case.json#references provenance, got {wa['source_files']}",
            )

            own_a = json.loads((work_a / "own_work_facts.json").read_text(encoding="utf-8"))
            own_b = json.loads((work_b / "own_work_facts.json").read_text(encoding="utf-8"))
            self.assertEqual(own_a["study_title"], own_b["study_title"])
            self.assertEqual(own_a["missing_evidence_flags"], [])
            self.assertEqual(own_b["missing_evidence_flags"], [])

            ms_metrics_a = [
                m for m in own_a["verified_metrics"]
                if round(float(m["numeric_value"]), 2) == 12.0 and m.get("unit") == "ms"
            ]
            ms_metrics_b = [
                m for m in own_b["verified_metrics"]
                if round(float(m["numeric_value"]), 2) == 12.0 and m.get("unit") == "ms"
            ]
            self.assertTrue(ms_metrics_a, f"Case A missing 12 ms metric: {own_a['verified_metrics']}")
            self.assertTrue(ms_metrics_b, f"Case B missing 12 ms metric: {own_b['verified_metrics']}")
            self.assertTrue(
                all(str(m.get("source_file", "")).startswith("case.json#own_materials") for m in ms_metrics_a),
                f"Expected case.json#own_materials provenance on 12 ms metric: {ms_metrics_a}",
            )
            self.assertTrue(
                all(str(mc.get("source_file", "")).startswith("case.json#own_materials") for mc in own_a["method_components"]),
                f"Expected case.json#own_materials provenance on method_components: {own_a['method_components']}",
            )

            # Verify Case A does NOT emit false missing_own_materials / empty_literature_sources uncertainties
            early_res_a = json.loads((out_a / "result.json").read_text(encoding="utf-8"))
            unc_types_a = {u.get("type") for u in early_res_a.get("uncertainty") or []}
            self.assertNotIn("missing_own_materials", unc_types_a)
            self.assertNotIn("empty_literature_sources", unc_types_a)
            self.assertNotIn("missing_literature_sources", unc_types_a)
            self.assertTrue(any(s["path"].startswith("case.json#own_materials") for s in early_res_a["sources"]))
            self.assertTrue(any(s["path"].startswith("case.json#references") for s in early_res_a["sources"]))

            # Verify audit + export accept case.json#... provenance cleanly with 0 errors and 0 warnings
            wid = wa["work_id"]
            bp = json.loads((work_a / "argument_blueprint.json").read_text(encoding="utf-8"))
            bp["background_framing"]["domain_context"] = "Embedded autonomous perception must sustain reliable 3D detection in dense fog under tight compute budgets."
            bp["background_framing"]["concrete_technical_bottleneck"] = "Mie fog backscatter corrupts raw LiDAR points while radar exhibits coarse angular resolution."
            bp["background_framing"]["why_now_driver"] = "Edge deployment on Jetson Orin requires sub-15 ms adverse-weather multi-sensor filtering."
            bp["related_work_groups"][0]["route_title"] = "Early Point-Level LiDAR-Radar Fusion"
            bp["related_work_groups"][0]["grouping_rationale"] = "Associates raw radar returns with LiDAR points before encoding."
            bp["related_work_groups"][0]["shared_comparison_axis"] = "Clear-weather accuracy vs dense-fog backscatter propagation."
            bp["related_work_groups"][0]["works"][0]["method_route"] = "Deterministic k-NN point concatenation"
            bp["related_work_groups"][0]["works"][0]["data_and_eval_regime"] = "Urban clear weather (86.4% mAP) and fog"
            bp["related_work_groups"][0]["works"][0]["applicable_conditions"] = "Clear visibility without fog backscatter"
            bp["related_work_groups"][0]["works"][0]["verified_limitation"] = "Directly injects Mie fog backscatter clutter under dense fog."
            bp["related_work_groups"][0]["cross_work_synthesis"] = f"Although early point concatenation [cite:{wid}] achieves 86.4% clear-weather mAP, it lacks attenuation filtering under fog."
            bp["research_gaps"] = [{
                "gap_id": "GAP1",
                "gap_statement": "Early point-level concatenation injects Mie fog backscatter clutter into fused representations under dense fog.",
                "derivation_type": "literature_limitation",
                "derived_from_work_ids": [wid],
                "limitation_evidence_summary": "Miller and Chen (2020) directly inject Mie fog backscatter clutter under dense fog.",
                "addressed_by_our_mechanism": "Our Attenuation Sparse Gate (ASG, Section 2.1, Eq. (1)) filters fog-corrupted voxels prior to pillar fusion.",
                "internal_mechanism_anchors": ["MC1", "Section 2.1", "Eq. (1)"],
            }]
            bp["contributions"] = [{
                "contrib_id": "C1",
                "claim_type": "empirical",
                "claim_text": "We introduce the Attenuation Sparse Gate (ASG, Section 2.1, Eq. (1)), achieving 93.4% mAP at 12 ms latency on Jetson Orin in SeeingThroughFog-3D (Table 1).",
                "addresses_gap_ids": ["GAP1"],
                "internal_artifact_anchors": ["MC1", "Section 2.1", "Eq. (1)", "Table 1"],
                "verified_numbers": ["93.4%", "12 ms"],
                "scope_and_boundary": "Evaluated on SeeingThroughFog-3D using Jetson Orin hardware.",
            }]
            bp["section_prose"]["introduction_paragraphs"] = [
                {"para_id": "P1", "role": "grounded_background", "text": f"Embedded LiDAR-radar 3D detectors must suppress atmospheric fog backscatter while meeting real-time edge latency constraints [cite:{wid}]."},
                {"para_id": "P2", "role": "prior_routes_tension", "text": f"While early point concatenation [cite:{wid}] reaches 86.4% clear-weather mAP, it directly injects Mie fog backscatter clutter when visibility degrades."},
                {"para_id": "P3", "role": "contributions_block", "text": "To resolve this bottleneck, we propose SparseGate-Edge:\n- **Attenuation Sparse Gate**: We design ASG (Section 2.1, Eq. (1)) to filter fog-corrupted LiDAR voxels before fusion, reaching 93.4% mAP at 12 ms latency on Jetson Orin (Table 1)."},
            ]
            bp["section_prose"]["related_work_intro"] = "We examine early LiDAR-radar fusion along accuracy and dense-fog robustness."
            bp["section_prose"]["related_work_subsections"] = [{
                "group_id": "G1",
                "subheading": "2.1 Early Point-Level LiDAR-Radar Fusion",
                "paragraphs": [f"Early point-level pipelines fuse raw radar targets directly onto LiDAR geometry [cite:{wid}]; however, although Miller and Chen (2020) [cite:{wid}] achieve 86.4% mAP in clear weather, their k-NN association injects Mie fog backscatter clutter under dense fog."],
            }]
            bp["section_prose"]["related_work_closing_synthesis"] = f"Unlike uncalibrated point concatenation [cite:{wid}], our SparseGate-Edge filters fog backscatter prior to fusion within 12 ms."
            (work_a / "argument_blueprint.json").write_text(json.dumps(bp, indent=2), encoding="utf-8")

            run_cli(["audit", "--work-dir", str(work_a), "--strict", "--fail-on-warn"], expect_code=0)
            run_cli(["export", "--work-dir", str(work_a), "--output-dir", str(out_a)], expect_code=0)
            final_res_a = json.loads((out_a / "result.json").read_text(encoding="utf-8"))
            self.assertEqual(final_res_a["status"], "completed")
            self.assertEqual(final_res_a["audit_overall_status"], "PASS")
            self.assertTrue(any(s["path"].startswith("case.json#own_materials") for s in final_res_a["sources"]))
            self.assertTrue(any(s["path"].startswith("case.json#references") for s in final_res_a["sources"]))

            # Additional inline shapes: dict own_materials + raw BibTeX string & formatted string + file-path guard
            in_c, work_c, out_c = root / "in_c", root / "work_c", root / "out_c"
            in_c.mkdir(parents=True)
            (in_c / "case.json").write_text(json.dumps({
                "case_id": "case_inline_dict_bib",
                "own_materials": {
                    "title": "SparseGate-Edge",
                    "method_notes": "- **Attenuation Sparse Gate**: Filters fog noise.",
                    "results": {"latency_ms": 12, "mAP": "93.4%"},
                },
                "references": bib_entry,
            }, ensure_ascii=False, indent=2), encoding="utf-8")
            run_cli(["prepare", "--input-dir", str(in_c), "--work-dir", str(work_c), "--output-dir", str(out_c)])
            man_c = json.loads((work_c / "manifest.json").read_text(encoding="utf-8"))
            # Verify venue "IEEE" inside inline BibTeX did NOT falsely set citation_style_explicit=True
            self.assertFalse(man_c["configuration"]["citation_style_explicit"])
            lit_c = json.loads((work_c / "literature_catalog.json").read_text(encoding="utf-8"))
            own_c = json.loads((work_c / "own_work_facts.json").read_text(encoding="utf-8"))
            self.assertEqual(lit_c["total_works"], 1)
            self.assertEqual(lit_c["works"][0]["first_author_surname"], "Miller")
            self.assertEqual(lit_c["works"][0]["source_files"], ["case.json#references"])
            self.assertTrue(
                any(round(float(m["numeric_value"]), 2) == 12.0 and m.get("unit") == "ms" for m in own_c["verified_metrics"]),
                f"Expected 12 ms extracted from dict latency_ms: {own_c['verified_metrics']}",
            )

            # Formatted reference string list + file-path guard test
            in_d, work_d, out_d = root / "in_d", root / "work_d", root / "out_d"
            in_d.mkdir(parents=True)
            (in_d / "own_notes.md").write_text(own_prose, encoding="utf-8")
            (in_d / "refs.bib").write_text(bib_entry, encoding="utf-8")
            (in_d / "case.json").write_text(json.dumps({
                "case_id": "case_file_guard",
                "own_materials": ["own_notes.md"],
                "references": ["refs.bib"],
            }, ensure_ascii=False, indent=2), encoding="utf-8")
            run_cli(["prepare", "--input-dir", str(in_d), "--work-dir", str(work_d), "--output-dir", str(out_d)])
            man_d = json.loads((work_d / "manifest.json").read_text(encoding="utf-8"))
            lit_d = json.loads((work_d / "literature_catalog.json").read_text(encoding="utf-8"))
            self.assertEqual(man_d["inline_own_materials"], [])
            self.assertEqual(man_d["inline_literature_sources"], [])
            self.assertEqual(lit_d["total_works"], 1)
            self.assertEqual(lit_d["works"][0]["source_files"], ["refs.bib"])

            # Unnumbered formatted citation string inside case.json["references"]
            in_e, work_e, out_e = root / "in_e", root / "work_e", root / "out_e"
            in_e.mkdir(parents=True)
            (in_e / "case.json").write_text(json.dumps({
                "case_id": "case_inline_formatted_str",
                "own_materials": "SparseGate runs at 12 ms latency on edge hardware.",
                "references": [
                    "Miller, L., & Chen, W. (2020). Early Point-Level LiDAR-Radar Concatenation for Urban 3D Detection. Proc. IEEE ICRA."
                ],
            }, ensure_ascii=False, indent=2), encoding="utf-8")
            run_cli(["prepare", "--input-dir", str(in_e), "--work-dir", str(work_e), "--output-dir", str(out_e)])
            lit_e = json.loads((work_e / "literature_catalog.json").read_text(encoding="utf-8"))
            own_e = json.loads((work_e / "own_work_facts.json").read_text(encoding="utf-8"))
            self.assertEqual(lit_e["total_works"], 1)
            self.assertEqual(lit_e["works"][0]["first_author_surname"], "Miller")
            self.assertEqual(lit_e["works"][0]["year"], "2020")
            self.assertEqual(lit_e["works"][0]["title"], "Early Point-Level LiDAR-Radar Concatenation for Urban 3D Detection")
            self.assertEqual(lit_e["works"][0]["source_files"], ["case.json#references[0]"])
            self.assertTrue(
                any(round(float(m["numeric_value"]), 2) == 12.0 and m.get("unit") == "ms" for m in own_e["verified_metrics"])
            )

    def test_08_csl_json_in_materials_vs_references_strict_isolation(self) -> None:
        csl_record = {
            "id": "chen2023spectral",
            "type": "article-journal",
            "title": "Spectral Norm Regularization for Sensor-Fault Forecasting",
            "author": [
                {"family": "Chen", "given": "Wei"},
                {"family": "Patel", "given": "Asha"},
            ],
            "issued": {"date-parts": [[2023, 5]]},
            "container-title": "Journal of Machine Learning Research",
            "volume": "24",
            "issue": "2",
            "page": "101-125",
            "DOI": "10.1234/jmlr.2023.001",
            "URL": "https://example.org/chen2023spectral",
            "abstract": "Applies spectral norm penalties across temporal blocks and achieves 91.2% accuracy on clean splits, however degrades sharply under prolonged sensor bursts.",
        }
        own_text = (
            "# BurstGuard-Net\n\n"
            "## Proposed Method\n"
            "- **Burst-Aware Gated Estimator (BAGE, Eq. (1))**: Masks corrupted burst windows before temporal aggregation.\n\n"
            "## Experiments\n"
            "On the severe-burst benchmark (Table 1), BurstGuard-Net achieves 73.1% accuracy.\n"
        )

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            # Entry point 1: CSL-JSON record placed inside case.json["materials"] alongside own work
            in_mat, work_mat, out_mat = root / "in_mat", root / "work_mat", root / "out_mat"
            in_mat.mkdir(parents=True)
            (in_mat / "case.json").write_text(json.dumps({
                "case_id": "case_csl_materials_008",
                "language": "en",
                "citation_style": "ieee",
                "materials": [
                    {"role": "own_work", "content": own_text},
                    csl_record,
                ],
            }, ensure_ascii=False, indent=2), encoding="utf-8")

            # Entry point 2: Exact same CSL-JSON record placed inside case.json["references"]
            in_ref, work_ref, out_ref = root / "in_ref", root / "work_ref", root / "out_ref"
            in_ref.mkdir(parents=True)
            (in_ref / "case.json").write_text(json.dumps({
                "case_id": "case_csl_materials_008",
                "language": "en",
                "citation_style": "ieee",
                "own_materials": own_text,
                "references": [csl_record],
            }, ensure_ascii=False, indent=2), encoding="utf-8")

            run_cli(["prepare", "--input-dir", str(in_mat), "--work-dir", str(work_mat), "--output-dir", str(out_mat)])
            run_cli(["prepare", "--input-dir", str(in_ref), "--work-dir", str(work_ref), "--output-dir", str(out_ref)])

            lit_mat = json.loads((work_mat / "literature_catalog.json").read_text(encoding="utf-8"))
            lit_ref = json.loads((work_ref / "literature_catalog.json").read_text(encoding="utf-8"))
            own_mat = json.loads((work_mat / "own_work_facts.json").read_text(encoding="utf-8"))
            own_ref = json.loads((work_ref / "own_work_facts.json").read_text(encoding="utf-8"))

            self.assertEqual(lit_mat["total_works"], 1)
            self.assertEqual(lit_ref["total_works"], 1)
            wm, wr = lit_mat["works"][0], lit_ref["works"][0]
            for fld in (
                "work_id", "citekey", "entry_type", "authors", "first_author_surname",
                "year", "title", "venue", "volume", "issue", "pages", "doi", "url",
                "abstract_or_notes", "evidence_level", "missing_fields",
            ):
                self.assertEqual(wm[fld], wr[fld], f"Mismatch on CSL-JSON field '{fld}': {wm[fld]} != {wr[fld]}")
            self.assertEqual(wm["entry_type"], "journal_article")
            self.assertEqual(wm["first_author_surname"], "Chen")
            self.assertEqual(wm["year"], "2023")
            self.assertEqual(wm["venue"], "Journal of Machine Learning Research")
            self.assertEqual(wm["pages"], "101-125")
            self.assertEqual(wm["doi"], "10.1234/jmlr.2023.001")
            self.assertEqual(wm["source_files"], ["case.json#materials[1]"])
            self.assertEqual(wr["source_files"], ["case.json#references[0]"])

            # Strict metric isolation: 91.2% ONLY in literature work, 73.1% ONLY in own_work_facts
            own_vals_mat = {round(float(m["numeric_value"]), 1) for m in own_mat["verified_metrics"]}
            own_vals_ref = {round(float(m["numeric_value"]), 1) for m in own_ref["verified_metrics"]}
            lit_vals_mat = {round(float(m["numeric_value"]), 1) for m in wm["reported_numbers"]}
            lit_vals_ref = {round(float(m["numeric_value"]), 1) for m in wr["reported_numbers"]}

            self.assertIn(73.1, own_vals_mat)
            self.assertNotIn(91.2, own_vals_mat, f"Literature metric 91.2% leaked into own_work_facts: {own_mat['verified_metrics']}")
            self.assertIn(73.1, own_vals_ref)
            self.assertNotIn(91.2, own_vals_ref)

            self.assertIn(91.2, lit_vals_mat)
            self.assertNotIn(73.1, lit_vals_mat)
            self.assertIn(91.2, lit_vals_ref)
            self.assertNotIn(73.1, lit_vals_ref)

            # Precedence checks:
            # (a) Explicit own-work role overrides bibliographic 'type'
            # (b) Unknown non-empty 'type' does NOT skip bib_keys heuristic
            in_ov, work_ov, out_ov = root / "in_ov", root / "work_ov", root / "out_ov"
            in_ov.mkdir(parents=True)
            custom_bib = dict(csl_record, id="chen2023custom", type="custom-external-study")
            (in_ov / "case.json").write_text(json.dumps({
                "case_id": "case_csl_override_008",
                "materials": [
                    {
                        "role": "own_work",
                        "type": "article-journal",
                        "title": "BurstGuard-Net",
                        "content": own_text,
                    },
                    custom_bib,
                ],
            }, ensure_ascii=False, indent=2), encoding="utf-8")
            run_cli(["prepare", "--input-dir", str(in_ov), "--work-dir", str(work_ov), "--output-dir", str(out_ov)])
            lit_ov = json.loads((work_ov / "literature_catalog.json").read_text(encoding="utf-8"))
            own_ov = json.loads((work_ov / "own_work_facts.json").read_text(encoding="utf-8"))
            self.assertEqual(lit_ov["total_works"], 1)
            self.assertEqual(lit_ov["works"][0]["work_id"], "chen2023custom")
            own_vals_ov = {round(float(m["numeric_value"]), 1) for m in own_ov["verified_metrics"]}
            self.assertIn(73.1, own_vals_ov)
            self.assertNotIn(91.2, own_vals_ov)

    def test_09_hard_gate_export_and_v31_output_contract(self) -> None:
        sys.path.insert(0, str(SUBMISSION_DIR / "scripts"))
        from common import find_contract_placeholder_leaks  # type: ignore

        own_prose = (
            "# AeroFilter-Net: Low-Latency Sparse Fusion\n\n"
            "## 1. Problem Context\n"
            "Autonomous UAV obstacle avoidance under dusty wind requires sub-15 ms sensor filtering.\n\n"
            "## 2. Proposed Method\n"
            "- **Dust-Aware Sparse Gate (DASG, Section 2.1, Eq. (1))**: Removes dust backscatter before fusion.\n\n"
            "## 3. Experiments\n"
            "On DustBench-3D (Table 1), AeroFilter-Net achieves 94.2% precision at 11.4 ms latency.\n"
        )
        bib_entry = (
            "@inproceedings{park2023dust,\n"
            "  author = {Park, Minjun and Lopez, Elena},\n"
            "  title = {Early Radar-LiDAR Fusion Under Airborne Dust},\n"
            "  booktitle = {Proc. IEEE IROS},\n"
            "  year = {2023},\n"
            "  abstract = {Combines raw radar returns with LiDAR points and achieves 85.0% precision in clear air, however injects severe dust backscatter clutter during gusts.}\n"
            "}\n"
        )

        def _make_clean_bp(work_dir: Path, case_id: str, wid: str, intro_pad: str = "") -> Dict[str, Any]:
            bp = json.loads((work_dir / "argument_blueprint.json").read_text(encoding="utf-8"))
            bp["case_id"] = case_id
            bp["background_framing"]["domain_context"] = "Autonomous UAV perception under airborne dust requires reliable obstacle localization under tight compute budgets."
            bp["background_framing"]["concrete_technical_bottleneck"] = "Airborne dust triggers dense LiDAR backscatter while millimeter-wave radar has coarse azimuth resolution."
            bp["background_framing"]["why_now_driver"] = "High-speed UAV flights demand sub-15 ms clutter suppression onboard."
            bp["related_work_groups"][0]["route_title"] = "Early Radar-LiDAR Point Fusion"
            bp["related_work_groups"][0]["grouping_rationale"] = "Fuses raw radar returns with LiDAR points prior to encoding."
            bp["related_work_groups"][0]["shared_comparison_axis"] = "Clear-air accuracy vs airborne dust clutter immunity."
            bp["related_work_groups"][0]["works"][0]["method_route"] = "Raw radar-LiDAR point combination"
            bp["related_work_groups"][0]["works"][0]["data_and_eval_regime"] = "Clear-air and dusty UAV flights (85.0% precision)"
            bp["related_work_groups"][0]["works"][0]["applicable_conditions"] = "Low airborne particulate concentration"
            bp["related_work_groups"][0]["works"][0]["verified_limitation"] = "Injects severe dust backscatter clutter during gusts."
            bp["related_work_groups"][0]["cross_work_synthesis"] = f"While early point fusion [cite:{wid}] reaches 85.0% clear-air precision, it propagates dust clutter."
            bp["research_gaps"] = [{
                "gap_id": "GAP1",
                "gap_statement": "Early radar-LiDAR fusion injects airborne dust backscatter clutter during gusts.",
                "derivation_type": "literature_limitation",
                "derived_from_work_ids": [wid],
                "limitation_evidence_summary": "Park and Lopez (2023) inject severe dust backscatter clutter during gusts.",
                "addressed_by_our_mechanism": "Our Dust-Aware Sparse Gate (DASG, Section 2.1, Eq. (1)) filters dust clutter before fusion.",
                "internal_mechanism_anchors": ["MC1", "Section 2.1", "Eq. (1)"],
            }]
            bp["contributions"] = [{
                "contrib_id": "C1",
                "claim_type": "empirical",
                "claim_text": "We design the Dust-Aware Sparse Gate (DASG, Section 2.1, Eq. (1)), achieving 94.2% precision at 11.4 ms latency on DustBench-3D (Table 1).",
                "addresses_gap_ids": ["GAP1"],
                "internal_artifact_anchors": ["MC1", "Section 2.1", "Eq. (1)", "Table 1"],
                "verified_numbers": ["94.2%", "11.4 ms"],
                "scope_and_boundary": "Validated on DustBench-3D UAV flights.",
            }]
            bp["section_prose"]["introduction_paragraphs"] = [
                {"para_id": "P1", "role": "grounded_background", "text": f"Autonomous UAV obstacle avoidance under airborne dust must suppress backscatter spikes while maintaining real-time flight latency [cite:{wid}]. {intro_pad}".strip()},
                {"para_id": "P2", "role": "prior_routes_tension", "text": f"Although early point fusion [cite:{wid}] reaches 85.0% precision in clear air, gusts introduce severe dust backscatter clutter into fused point features."},
                {"para_id": "P3", "role": "contributions_block", "text": "To address this bottleneck, we propose AeroFilter-Net:\n- **Dust-Aware Sparse Gate**: We introduce DASG (Section 2.1, Eq. (1)) to remove dust backscatter prior to fusion, reaching 94.2% precision at 11.4 ms latency on DustBench-3D (Table 1)."},
            ]
            bp["section_prose"]["related_work_intro"] = "We compare existing radar-LiDAR UAV perception pipelines along clear-air accuracy and dust-gust robustness."
            bp["section_prose"]["related_work_subsections"] = [{
                "group_id": "G1",
                "subheading": "2.1 Early Radar-LiDAR Point Fusion",
                "paragraphs": [f"Early multi-sensor fusion pipelines project radar targets onto raw LiDAR geometry [cite:{wid}]; however, whereas Park and Lopez (2023) [cite:{wid}] achieve 85.0% precision in clear air, their formulation injects severe dust backscatter clutter during gusts."],
            }]
            bp["section_prose"]["related_work_closing_synthesis"] = f"Unlike uncalibrated point fusion [cite:{wid}], our AeroFilter-Net suppresses airborne dust clutter prior to encoding within 11.4 ms."
            return bp

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            # -----------------------------------------------------------------
            # 9A: Default export hard-gates audit errors (exit 1); --allow-partial escape hatch exits 0
            # -----------------------------------------------------------------
            in_a, work_a, out_a = root / "in_9a", root / "work_9a", root / "out_9a"
            in_a.mkdir(parents=True)
            (in_a / "case.json").write_text(json.dumps({
                "case_id": "case_9a_hard_gate",
                "language": "en",
                "citation_style": "ieee",
                "own_materials": own_prose,
                "references": bib_entry,
            }), encoding="utf-8")
            run_cli(["prepare", "--input-dir", str(in_a), "--work-dir", str(work_a), "--output-dir", str(out_a)])

            # Flawed scaffold blueprint -> default export MUST exit 1 and name offending audit codes + escape hatch
            proc_blocked = run_cli(["export", "--work-dir", str(work_a), "--output-dir", str(out_a)], expect_code=1)
            self.assertIn("UNFILLED_SCAFFOLD_PLACEHOLDER", proc_blocked.stderr)
            self.assertIn("--allow-partial", proc_blocked.stderr)
            run_cli(["export", "--work-dir", str(work_a), "--output-dir", str(out_a), "--strict"], expect_code=1)

            # Explicit --allow-partial escape hatch -> exits 0, writes all deliverables + honest partial result.json
            run_cli(["export", "--work-dir", str(work_a), "--output-dir", str(out_a), "--allow-partial"], expect_code=0)
            self.assertTrue((out_a / "introduction_and_related_work.md").exists())
            self.assertTrue((out_a / "related_work_comparison_matrix.md").exists())
            self.assertTrue((out_a / "related_work_comparison_matrix.csv").exists())
            self.assertTrue((out_a / "gap_and_contribution_traceability.md").exists())
            self.assertTrue((out_a / "citation_mapping_ledger.json").exists())
            self.assertTrue((out_a / "author_confirmation_checklist.md").exists())

            res_9a = json.loads((out_a / "result.json").read_text(encoding="utf-8"))
            self.assertEqual(res_9a["status"], "partial")
            self.assertEqual(res_9a["audit_overall_status"], "FAIL")
            self.assertIsInstance(res_9a["audit_summary"], dict)
            self.assertTrue(any(u.get("type") == "unresolved_audit_errors" for u in res_9a["uncertainty"]))

            # Clean blueprint -> default export exits 0 with status == "completed"
            lit_a = json.loads((work_a / "literature_catalog.json").read_text(encoding="utf-8"))
            bp_a = _make_clean_bp(work_a, "case_9a_hard_gate", lit_a["works"][0]["work_id"])
            (work_a / "argument_blueprint.json").write_text(json.dumps(bp_a, indent=2), encoding="utf-8")
            run_cli(["export", "--work-dir", str(work_a), "--output-dir", str(out_a)], expect_code=0)
            res_9a_clean = json.loads((out_a / "result.json").read_text(encoding="utf-8"))
            self.assertEqual(res_9a_clean["status"], "completed")
            self.assertEqual(res_9a_clean["audit_overall_status"], "PASS")

            # -----------------------------------------------------------------
            # 9B: Flat description-map + ['string'] array-template placeholders + real literals
            #     + --contract-values -> ZERO placeholder leaks (plus synthetic leak detection)
            # -----------------------------------------------------------------
            in_b, work_b, out_b = root / "in_9b", root / "work_9b", root / "out_9b"
            in_b.mkdir(parents=True)
            flat_contract = {
                "introduction_draft": "完整的引言文本",
                "related_work_draft": "分组综述正文",
                "research_gaps": ["string"],
                "contributions": ["string"],
                "artifacts": ["file"],
                "uncertainties": ["待补充"],
                "gap_records": [{"work_id": "string", "limitation": "string"}],
                "custom_empty_arr": ["string"],
                "references": "list of verified references",
                "verdict": "pass|partial|fail",
                "output_files": "files",
                "unreported": "items not reported",
                "custom_note": "string",
                "empty_placeholder_text": "string",
                "custom_tag": "v2-literal",
                "static_tags": ["zzu_p1", "ieee_track"],
            }
            (in_b / "case.json").write_text(json.dumps({
                "case_id": "case_9b_flat_contract",
                "language": "en",
                "citation_style": "ieee",
                "own_materials": own_prose,
                "references": bib_entry,
                "output_contract": flat_contract,
            }, ensure_ascii=False, indent=2), encoding="utf-8")
            run_cli(["prepare", "--input-dir", str(in_b), "--work-dir", str(work_b), "--output-dir", str(out_b)])

            # Even early Turn-1 partial checkpoint must have ZERO placeholder leaks (including ['string'])!
            early_9b = json.loads((out_b / "result.json").read_text(encoding="utf-8"))
            self.assertEqual(find_contract_placeholder_leaks(early_9b), [], f"Early checkpoint leaked placeholders: {find_contract_placeholder_leaks(early_9b)}")
            self.assertEqual(early_9b["custom_empty_arr"], [])
            self.assertEqual(early_9b["gap_records"], [])
            self.assertEqual(early_9b["static_tags"], ["zzu_p1", "ieee_track"])

            lit_b = json.loads((work_b / "literature_catalog.json").read_text(encoding="utf-8"))
            bp_b = _make_clean_bp(work_b, "case_9b_flat_contract", lit_b["works"][0]["work_id"])
            (work_b / "argument_blueprint.json").write_text(json.dumps(bp_b, indent=2), encoding="utf-8")

            cv_b_path = work_b / "contract_values_9b.json"
            cv_b_path.write_text(json.dumps({"custom_note": "Verified against DustBench-3D table."}), encoding="utf-8")

            run_cli(["export", "--work-dir", str(work_b), "--output-dir", str(out_b), "--contract-values", str(cv_b_path)], expect_code=0)
            res_9b = json.loads((out_b / "result.json").read_text(encoding="utf-8"))

            leaks_9b = find_contract_placeholder_leaks(res_9b)
            self.assertEqual(leaks_9b, [], f"Unexpected placeholder leaks in 9B: {leaks_9b}")
            self.assertIn("AeroFilter-Net", res_9b["introduction_draft"])
            self.assertIn("Early Radar-LiDAR Point Fusion", res_9b["related_work_draft"])
            self.assertIsInstance(res_9b["research_gaps"], list)
            self.assertEqual(len(res_9b["research_gaps"]), 1)
            self.assertEqual(res_9b["research_gaps"][0]["gap_id"], "GAP1")
            self.assertIsInstance(res_9b["contributions"], list)
            self.assertEqual(len(res_9b["contributions"]), 1)
            self.assertEqual(res_9b["contributions"][0]["contrib_id"], "C1")
            self.assertIsInstance(res_9b["artifacts"], list)
            self.assertTrue(all(isinstance(a, dict) and a.get("path") for a in res_9b["artifacts"]))
            self.assertIsInstance(res_9b["uncertainties"], list)
            self.assertEqual(res_9b["gap_records"], [])
            self.assertEqual(res_9b["custom_empty_arr"], [])
            self.assertIsInstance(res_9b["references"], list)
            self.assertEqual(len(res_9b["references"]), 1)
            self.assertEqual(res_9b["verdict"], "pass")
            self.assertIsInstance(res_9b["output_files"], list)
            self.assertIn("introduction_and_related_work.md", res_9b["output_files"])
            self.assertIsInstance(res_9b["unreported"], list)
            self.assertEqual(res_9b["custom_note"], "Verified against DustBench-3D table.")
            self.assertEqual(res_9b["empty_placeholder_text"], "")
            self.assertEqual(res_9b["custom_tag"], "v2-literal")
            self.assertEqual(res_9b["static_tags"], ["zzu_p1", "ieee_track"])
            self.assertFalse(any(v is None for v in res_9b.values()), f"Found top-level None in result.json: {res_9b}")

            # Verify find_contract_placeholder_leaks() catches synthetic leaked ['string'] and [{'k': 'string'}]
            synthetic_leaked = {
                "output_contract": {"a": ["string"], "b": [{"k": "string"}], "c": ["file"]},
                "a": ["string"],
                "b": [{"k": "string"}],
                "c": ["file"],
            }
            syn_leaks = find_contract_placeholder_leaks(synthetic_leaked)
            self.assertEqual({lk["field"] for lk in syn_leaks}, {"a", "b", "c"})

            # -----------------------------------------------------------------
            # 9C: JSON Schema coercion + list-shaped contract + filename mirroring
            #     + strict protection of output_contract & contract-declared / --contract-values fields
            #       from truncation while compacting non-contract internal telemetry
            # -----------------------------------------------------------------
            in_c, work_c, out_c = root / "in_9c", root / "work_9c", root / "out_9c"
            in_c.mkdir(parents=True)
            schema_contract = {
                "type": "object",
                "properties": {
                    "case_id": {"type": "string"},
                    "status": {"type": "string", "enum": ["completed", "partial", "failed"]},
                    "passed_flag": {"type": "boolean"},
                    "retry_count": {"type": "integer"},
                    "precision_score": {"type": "number"},
                    "tag_list": {"type": "array", "items": {"type": "string"}},
                    "uncoercible_num": {"type": "number"},
                    "introduction_draft": {"type": "string"},
                    "related_work_draft": {"type": "string"},
                    "research_gaps": {"type": "array"},
                    "contributions": {"type": "array"},
                },
                "required": [
                    "case_id", "status", "passed_flag", "retry_count", "precision_score",
                    "tag_list", "introduction_draft", "related_work_draft", "research_gaps", "contributions",
                ],
            }
            (in_c / "case.json").write_text(json.dumps({
                "case_id": "case_9c_schema_protect",
                "language": "en",
                "citation_style": "ieee",
                "own_materials": own_prose,
                "references": bib_entry,
                "requested_outputs": ["/app/output/custom_intro.md"],
                "output_contract": schema_contract,
            }, indent=2), encoding="utf-8")
            (in_c / "task.md").write_text(
                "Export the compiled draft to /app/output/custom_intro.md and matrix to /app/output/custom_matrix.csv.",
                encoding="utf-8",
            )
            run_cli(["prepare", "--input-dir", str(in_c), "--work-dir", str(work_c), "--output-dir", str(out_c)])
            lit_c = json.loads((work_c / "literature_catalog.json").read_text(encoding="utf-8"))
            # Large ~16 KB introduction prose + >55 KB verbose non-contract change_log telemetry -> raw payload > 70 KB
            intro_pad = ("Airborne dust attenuation modeling preserves sparse pillar geometry across gusts. " * 200)
            bp_c = _make_clean_bp(work_c, "case_9c_schema_protect", lit_c["works"][0]["work_id"], intro_pad=intro_pad)
            bp_c["change_log"] = [
                f"Telemetry revision entry #{idx:02d}: " + ("verified internal anchor alignment and cross-checked citations. " * 15)
                for idx in range(60)
            ]
            (work_c / "argument_blueprint.json").write_text(json.dumps(bp_c, indent=2), encoding="utf-8")

            custom_memo_full = "Reviewer verification memo: " + ("Confirmed exact 94.2% precision and 11.4 ms latency on DustBench-3D. " * 60)
            cv_c_path = work_c / "contract_values_9c.json"
            cv_c_path.write_text(json.dumps({
                "passed_flag": "true",
                "retry_count": "4",
                "precision_score": "94.2",
                "tag_list": "single_tag_scalar",
                "uncoercible_num": "not_a_number",
                "reviewer_memo": custom_memo_full,
            }), encoding="utf-8")

            run_cli(["export", "--work-dir", str(work_c), "--output-dir", str(out_c), "--contract-values", str(cv_c_path)], expect_code=0)

            # Verify requested output mirrors exist and match primary deliverables
            self.assertTrue((out_c / "custom_intro.md").exists())
            self.assertTrue((out_c / "custom_matrix.csv").exists())
            self.assertEqual(
                (out_c / "custom_intro.md").read_text(encoding="utf-8"),
                (out_c / "introduction_and_related_work.md").read_text(encoding="utf-8"),
            )
            self.assertEqual(
                (out_c / "custom_matrix.csv").read_text(encoding="utf-8"),
                (out_c / "related_work_comparison_matrix.csv").read_text(encoding="utf-8"),
            )

            # Verify non-contract telemetry was compacted to bring result.json <= 58 KB
            # WHILE output_contract, ALL contract-declared fields, and --contract-values fields remain 100% UNTRUNCATED!
            res_c_bytes = (out_c / "result.json").stat().st_size
            self.assertLessEqual(res_c_bytes, 58000, f"result.json exceeded 58 KB cap after compacting telemetry: {res_c_bytes} bytes")
            res_c = json.loads((out_c / "result.json").read_text(encoding="utf-8"))
            self.assertEqual(res_c["case_id"], "case_9c_schema_protect")
            self.assertEqual(res_c["status"], "completed")
            self.assertEqual(res_c["audit_overall_status"], "PASS")
            self.assertEqual(res_c["output_contract"], schema_contract)
            self.assertIs(res_c["passed_flag"], True)
            self.assertEqual(res_c["retry_count"], 4)
            self.assertIsInstance(res_c["retry_count"], int)
            self.assertAlmostEqual(res_c["precision_score"], 94.2, places=2)
            self.assertEqual(res_c["tag_list"], ["single_tag_scalar"])
            self.assertEqual(res_c["uncoercible_num"], "not_a_number")

            # Strict non-truncation assertions on every contract-declared field + --contract-values field
            self.assertNotIn("[truncated", res_c["introduction_draft"])
            self.assertGreater(len(res_c["introduction_draft"]), 15000)
            self.assertNotIn("[truncated", res_c["related_work_draft"])
            self.assertEqual(res_c["reviewer_memo"], custom_memo_full)
            self.assertNotIn("[truncated", json.dumps(res_c["research_gaps"], ensure_ascii=False))
            self.assertNotIn("[truncated", json.dumps(res_c["contributions"], ensure_ascii=False))

            # Verify non-contract internal telemetry WAS compacted
            self.assertTrue(res_c["artifacts"])
            self.assertNotIn("abs_path", res_c["artifacts"][0])
            self.assertNotIn("sha256", res_c["artifacts"][0])
            self.assertIn("citation_ledger_file", res_c["fact_and_source_mapping"])
            self.assertLess(len(res_c["change_records"]), 60)

            # Verify list-shaped output_contract works cleanly without crashing
            in_d, work_d, out_d = root / "in_9d", root / "work_9d", root / "out_9d"
            in_d.mkdir(parents=True)
            (in_d / "case.json").write_text(json.dumps({
                "case_id": "case_9d_list_contract",
                "language": "en",
                "citation_style": "ieee",
                "own_materials": own_prose,
                "references": bib_entry,
                "output_contract": ["introduction_draft", "related_work_draft", "references", "research_gaps"],
            }), encoding="utf-8")
            run_cli(["prepare", "--input-dir", str(in_d), "--work-dir", str(work_d), "--output-dir", str(out_d)])
            lit_d = json.loads((work_d / "literature_catalog.json").read_text(encoding="utf-8"))
            bp_d = _make_clean_bp(work_d, "case_9d_list_contract", lit_d["works"][0]["work_id"])
            (work_d / "argument_blueprint.json").write_text(json.dumps(bp_d, indent=2), encoding="utf-8")
            run_cli(["export", "--work-dir", str(work_d), "--output-dir", str(out_d)], expect_code=0)
            res_d = json.loads((out_d / "result.json").read_text(encoding="utf-8"))
            self.assertEqual(find_contract_placeholder_leaks(res_d), [])
            self.assertIn("AeroFilter-Net", res_d["introduction_draft"])
            self.assertIn("Early Radar-LiDAR Point Fusion", res_d["related_work_draft"])
            self.assertEqual(len(res_d["references"]), 1)
            self.assertEqual(len(res_d["research_gaps"]), 1)

            # Verify empty-container flat contract templates ([] / {}) populate from semantic_context
            # and >58 KB contract-protected prose never crushes summary/uncertainty/sources/fact_and_source_mapping
            from common import compact_result_payload, preserve_output_contract

            empty_tpl_case = {
                "case_id": "case_9e_empty_containers",
                "output_contract": {
                    "introduction": "string",
                    "research_gaps": [],
                    "citation_map": {},
                    "deliverables": ["string"],
                },
            }
            sem_9e = {
                "introduction": "Grounded intro text.",
                "research_gaps": [{"gap_id": "GAP1", "gap_statement": "Real gap."}],
                "citation_map": {"total_unique_cited": 2},
                "deliverables": ["introduction_and_related_work.md"],
            }
            res_9e = preserve_output_contract(
                empty_tpl_case,
                {"case_id": "case_9e_empty_containers", "status": "completed", "summary": "OK"},
                semantic_context=sem_9e,
            )
            self.assertEqual(res_9e["research_gaps"], sem_9e["research_gaps"])
            self.assertEqual(res_9e["citation_map"], sem_9e["citation_map"])
            self.assertEqual(res_9e["deliverables"], sem_9e["deliverables"])
            self.assertEqual(find_contract_placeholder_leaks(res_9e), [])

            # Even when an empty-container field legitimately has 0 items, leak detector must not false-positive
            res_9e_empty_actual = preserve_output_contract(
                empty_tpl_case,
                {"case_id": "case_9e_empty_containers", "status": "partial", "summary": "Empty"},
                semantic_context={"introduction": "", "research_gaps": [], "citation_map": {}, "deliverables": []},
            )
            self.assertEqual(find_contract_placeholder_leaks(res_9e_empty_actual), [])

            big_case = {
                "case_id": "case_9f_big_contract",
                "output_contract": {"introduction": "string", "related_work": "string"},
            }
            full_summary = "Generated introduction_and_related_work.md with 3 routes, 2 gaps, 3 contributions, and 12 verified citations."
            full_unc = [{"type": "metadata_only", "detail": "Paper w3 provided only title and venue metadata; no quantitative metrics extracted."}]
            res_9f = preserve_output_contract(
                big_case,
                {
                    "case_id": "case_9f_big_contract",
                    "status": "completed",
                    "stage": "exported",
                    "summary": full_summary,
                    "sources": [{"role": "own_material", "path": f"doc_{i}.md", "sha256": "a" * 64} for i in range(6)],
                    "fact_and_source_mapping": {
                        "citation_ledger_file": "citation_mapping_ledger.json",
                        "research_gaps_map": [{"gap_id": "GAP1", "derived_from_work_ids": ["w1"]}],
                    },
                    "uncertainty": full_unc,
                    "change_records": [{"stage": "edit", "detail": "Verified GAP1 anchor."}],
                    "artifacts": [{"role": "manuscript_markdown", "path": "introduction_and_related_work.md", "size_bytes": 70000}],
                },
                semantic_context={
                    "introduction": "Intro sentence with verified metric 93.4%. " * 850,
                    "related_work": "Related work comparative synthesis [1, 2]. " * 850,
                },
            )
            comp_9f = compact_result_payload(res_9f, max_bytes=58000, primary_file_hint="introduction_and_related_work.md")
            self.assertNotIn("[truncated", comp_9f["introduction"])
            self.assertNotIn("[truncated", comp_9f["related_work"])
            self.assertEqual(comp_9f["summary"], full_summary)
            self.assertEqual(comp_9f["uncertainty"], full_unc)
            self.assertIn("research_gaps_map", comp_9f["fact_and_source_mapping"])
            self.assertEqual(len(comp_9f["sources"]), 6)


if __name__ == "__main__":
    unittest.main(verbosity=2)
