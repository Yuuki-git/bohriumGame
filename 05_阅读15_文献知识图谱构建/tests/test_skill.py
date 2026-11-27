#!/usr/bin/env python3
"""End-to-end automated verification & fault-injection test suite for Challenge 05
(Literature Knowledge Graph Construction).

Lives strictly OUTSIDE submission/. Run with:
  PYTHONDONTWRITEBYTECODE=1 python -B tests/test_skill.py
"""

import sys

sys.dont_write_bytecode = True

import copy
import csv
import json
import os
import re
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List

CHALLENGE_DIR = Path(__file__).resolve().parent.parent
SUBMISSION_DIR = CHALLENGE_DIR / "submission"
WORKFLOW_SCRIPT = SUBMISSION_DIR / "scripts" / "kg_workflow.py"


def run_cli(args: List[str], expect_code: int = 0) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    cmd = [sys.executable, "-B", str(WORKFLOW_SCRIPT)] + args
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
    if proc.returncode != expect_code:
        raise AssertionError(
            f"CLI command failed (expected rc={expect_code}, got rc={proc.returncode}): {' '.join(cmd)}\n"
            f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
        )
    return proc


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def build_synthetic_revised_bundle(input_dir: Path) -> None:
    """Create a realistic Harbor revised two-paper input bundle with JATS XML formulas."""
    input_dir.mkdir(parents=True, exist_ok=True)

    # case.json: root DOI/title/authors belong ONLY to paper_alpha + custom output_contract fields
    case_json = {
        "case_id": "SYNTH-TEST-KG-2026-05",
        "doi": "10.1234/synth.alpha.2025.101",
        "title": "Nitrogen-Doped TiO2 Nanotubes for UV Photocatalytic CO2 Reduction",
        "authors": ["Lin Wei", "Sarah Patel"],
        "year": 2025,
        "license": "CC-BY-4.0",
        "output_contract": {
            "case_id": "SYNTH-TEST-KG-2026-05",
            "required_deliverable_tag": "harbor-reading15-v2",
            "reviewer_checklist_version": "2026.11",
            "status": None,
            "sources": [],
            "uncertainty": [],
            "change_records": [],
        },
    }
    write_json(input_dir / "case.json", case_json)

    (input_dir / "task.md").write_text(
        "# Task: Build Unified Evidence-Grounded Multi-Paper Knowledge Graph\n"
        "Extract entities, relations, cross-paper alignments, and explicit non-merge guards across both papers.\n"
        "Use JATS paragraph_id anchors only (no fabricated PDF pages), cross-check secondary-publisher.xml, and execute >=3 graph queries.\n",
        encoding="utf-8",
    )

    manifest = {
        "papers": [
            {
                "source_id": "paper_alpha",
                "role": "primary",
                "doi": "10.1234/synth.alpha.2025.101",
                "title": "Nitrogen-Doped TiO2 Nanotubes for UV Photocatalytic CO2 Reduction",
                "authors": ["Lin Wei", "Sarah Patel"],
                "year": 2025,
                "license": "CC-BY-4.0",
                "source_hash": "alpha_hash_aaa111",
                "material_file": "primary-material.json",
            },
            {
                "source_id": "paper_beta",
                "role": "secondary",
                "doi": "10.5678/synth.beta.2025.202",
                "title": "Copper-Modified TiO2 Nanoparticles for Electrocatalytic CO2 Reduction in KHCO3",
                "authors": ["Diego Morales", "Hana Sato"],
                "year": 2025,
                "license": "CC-BY-4.0",
                "source_hash": "beta_hash_bbb222",
                "material_file": "secondary-material.json",
                "xml_file": "secondary-publisher.xml",
            },
        ]
    }
    write_json(input_dir / "corpus-manifest.json", manifest)

    primary_paras = [
        {
            "source_id": "paper_alpha",
            "paragraph_id": "sec1-p1",
            "section": "Introduction",
            "text": "Nitrogen-doped TiO2 nanotubes (N-TiO2 catalyst) were synthesized via anodization and annealed at 450 C under N2 atmosphere for photocatalytic CO2 reduction.",
        },
        {
            "source_id": "paper_alpha",
            "paragraph_id": "sec2-p1",
            "section": "Characterization",
            "text": "Electrochemical Impedance Spectroscopy (EIS) demonstrated smaller semicircular arc radius for N-TiO2 nanotubes compared with undoped TiO2 under 365 nm UV irradiation.",
        },
        {
            "source_id": "paper_alpha",
            "paragraph_id": "sec3-p1",
            "section": "Results",
            "text": "Under 365 nm UV irradiation at 25 C in aqueous vapor phase, N-TiO2 nanotubes achieved a CO Faradaic efficiency of 68%, outperforming undoped TiO2 (39%).",
        },
        {
            "source_id": "paper_alpha",
            "paragraph_id": "sec4-p1",
            "section": "Discussion",
            "text": "We hypothesize that subsurface oxygen vacancies may prolong carrier lifetime, though direct transient absorption spectroscopy was not performed.",
        },
    ]
    write_json(input_dir / "primary-material.json", {"source_id": "paper_alpha", "paragraphs": primary_paras})

    secondary_paras = [
        {
            "source_id": "paper_beta",
            "paragraph_id": "sec2-p1",
            "section": "Materials and Methods",
            "text": "Copper-modified TiO2 nanoparticles (Cu-TiO2 catalyst) calcined at 300 C in air were evaluated in 10-3 mol L-1 KHCO3 electrolyte for electrocatalytic CO2 reduction where FECO = 82%.",
        },
        {
            "source_id": "paper_beta",
            "paragraph_id": "sec2-p2",
            "section": "Characterization",
            "text": "EIS Nyquist analysis confirmed decreased interfacial charge-transfer resistance on Cu-TiO2 nanoparticles at -0.9 V vs RHE.",
        },
        {
            "source_id": "paper_beta",
            "paragraph_id": "sec3-p1",
            "section": "Results",
            "text": "At -0.9 V vs RHE in 0.1 M KHCO3, Cu-TiO2 nanoparticles delivered a CO Faradaic efficiency of 82%, whereas bare TiO2 nanoparticles yielded only 24%.",
        },
        {
            "source_id": "paper_beta",
            "paragraph_id": "sec4-p1",
            "section": "Discussion",
            "text": "Unlike high-temperature N2-annealed nanotubes, prolonged polarization at -0.9 V induced partial surface copper leaching after 12 h, indicating lower long-term stability under alkaline local pH.",
        },
    ]
    write_json(input_dir / "secondary-material.json", {"source_id": "paper_beta", "paragraphs": secondary_paras})

    # Combined material.json containing BOTH papers' paragraphs (must deduplicate cleanly!)
    write_json(input_dir / "material.json", {"paragraphs": primary_paras + secondary_paras})

    # Original JATS XML for paper_beta preserving <sub>, <sup>, <inline-formula><tex-math>, and <table-wrap>
    jats_xml = """<?xml version="1.0" encoding="UTF-8"?>
<article>
  <front>
    <article-meta>
      <article-id pub-id-type="doi">10.5678/synth.beta.2025.202</article-id>
      <title-group>
        <article-title>Copper-Modified TiO2 Nanoparticles for Electrocatalytic CO2 Reduction in KHCO3</article-title>
      </title-group>
      <contrib-group>
        <contrib contrib-type="author"><name><surname>Morales</surname><given-names>Diego</given-names></name></contrib>
        <contrib contrib-type="author"><name><surname>Sato</surname><given-names>Hana</given-names></name></contrib>
      </contrib-group>
    </article-meta>
  </front>
  <body>
    <sec id="sec2">
      <title>Materials and Methods</title>
      <p id="sec2-p1">Copper-modified TiO<sub>2</sub> nanoparticles (Cu-TiO<sub>2</sub> catalyst) calcined at 300 °C in air were evaluated in 10<sup>-3</sup> mol L<sup>-1</sup> KHCO<sub>3</sub> electrolyte for electrocatalytic CO<sub>2</sub> reduction where <inline-formula><tex-math>FE_{CO} = 82\\%</tex-math></inline-formula>.</p>
      <p id="sec2-p2">EIS Nyquist analysis confirmed decreased interfacial charge-transfer resistance on Cu-TiO<sub>2</sub> nanoparticles at -0.9 V vs RHE.</p>
    </sec>
    <sec id="sec3">
      <title>Results</title>
      <p id="sec3-p1">At -0.9 V vs RHE in 0.1 M KHCO<sub>3</sub>, Cu-TiO<sub>2</sub> nanoparticles delivered a CO Faradaic efficiency of 82%, whereas bare TiO<sub>2</sub> nanoparticles yielded only 24%.</p>
      <table-wrap id="tbl1">
        <label>Table 1</label>
        <caption><p>Electrocatalytic performance comparison in 0.1 M KHCO<sub>3</sub>.</p></caption>
        <table><tr><td>Cu-TiO<sub>2</sub></td><td>82%</td></tr><tr><td>Bare TiO<sub>2</sub></td><td>24%</td></tr></table>
      </table-wrap>
    </sec>
  </body>
</article>
"""
    (input_dir / "secondary-publisher.xml").write_text(jats_xml, encoding="utf-8")


def build_clean_kg(scaffold: Dict[str, Any]) -> Dict[str, Any]:
    """Populate a clean, fully grounded, conflict-honest two-paper KG from the scaffold."""
    kg = copy.deepcopy(scaffold)
    kg["graph_metadata"]["topic"] = "TiO2-Based Catalysts for Photocatalytic and Electrocatalytic CO2 Reduction"

    kg["nodes"] = [
        {
            "node_id": "mat_ntio2_alpha",
            "canonical_name": "N-doped TiO2 nanotubes (450 C annealed)",
            "entity_type": "Material",
            "aliases": ["N-TiO2 catalyst", "N-TiO2 nanotubes"],
            "attribution": "author_direct",
            "cross_paper": False,
            "scope_level": "paper_instance",
            "experimental_condition": "450 C N2 annealing; 365 nm UV irradiation at 25 C",
            "evidence_refs": [
                {
                    "source_id": "paper_alpha",
                    "paragraph_id": "sec1-p1",
                    "location_type": "jats_paragraph_id",
                    "evidence_quote": "Nitrogen-doped TiO2 nanotubes (N-TiO2 catalyst) were synthesized via anodization and annealed at 450 C under N2 atmosphere",
                }
            ],
        },
        {
            "node_id": "mat_undoped_tio2_alpha",
            "canonical_name": "Undoped TiO2 control (paper_alpha)",
            "entity_type": "Material",
            "aliases": ["undoped TiO2"],
            "attribution": "author_direct",
            "cross_paper": False,
            "scope_level": "paper_instance",
            "experimental_condition": "365 nm UV irradiation at 25 C",
            "evidence_refs": [
                {
                    "source_id": "paper_alpha",
                    "paragraph_id": "sec3-p1",
                    "location_type": "jats_paragraph_id",
                    "evidence_quote": "outperforming undoped TiO2 (39%)",
                }
            ],
        },
        {
            "node_id": "mat_cutio2_beta",
            "canonical_name": "Cu-modified TiO2 nanoparticles (300 C air calcined)",
            "entity_type": "Material",
            "aliases": ["Cu-TiO2 catalyst", "Cu-TiO2 nanoparticles"],
            "attribution": "author_direct",
            "cross_paper": False,
            "scope_level": "paper_instance",
            "experimental_condition": "300 C air calcination; -0.9 V vs RHE in KHCO3 electrolyte",
            "evidence_refs": [
                {
                    "source_id": "paper_beta",
                    "paragraph_id": "sec2-p1",
                    "location_type": "jats_paragraph_id",
                    "evidence_quote": "Copper-modified TiO2 nanoparticles (Cu-TiO2 catalyst) calcined at 300 C in air were evaluated in 10-3 mol L-1 KHCO3 electrolyte",
                    "xml_verified": True,
                }
            ],
        },
        {
            "node_id": "mat_bare_tio2_beta",
            "canonical_name": "Bare TiO2 nanoparticles control (paper_beta)",
            "entity_type": "Material",
            "aliases": ["bare TiO2 nanoparticles"],
            "attribution": "author_direct",
            "cross_paper": False,
            "scope_level": "paper_instance",
            "experimental_condition": "-0.9 V vs RHE in 0.1 M KHCO3",
            "evidence_refs": [
                {
                    "source_id": "paper_beta",
                    "paragraph_id": "sec3-p1",
                    "location_type": "jats_paragraph_id",
                    "evidence_quote": "whereas bare TiO2 nanoparticles yielded only 24%",
                }
            ],
        },
        {
            "node_id": "meth_eis",
            "canonical_name": "Electrochemical Impedance Spectroscopy",
            "entity_type": "Method",
            "aliases": ["EIS"],
            "attribution": "author_direct",
            "cross_paper": True,
            "scope_level": "canonical_concept",
            "evidence_refs": [
                {
                    "source_id": "paper_alpha",
                    "paragraph_id": "sec2-p1",
                    "location_type": "jats_paragraph_id",
                    "evidence_quote": "Electrochemical Impedance Spectroscopy (EIS) demonstrated smaller semicircular arc radius for N-TiO2 nanotubes",
                },
                {
                    "source_id": "paper_beta",
                    "paragraph_id": "sec2-p2",
                    "location_type": "jats_paragraph_id",
                    "evidence_quote": "EIS Nyquist analysis confirmed decreased interfacial charge-transfer resistance on Cu-TiO2 nanoparticles",
                },
            ],
        },
        {
            "node_id": "metric_fe_co",
            "canonical_name": "CO Faradaic efficiency",
            "entity_type": "Metric",
            "aliases": ["FECO"],
            "attribution": "author_direct",
            "cross_paper": True,
            "scope_level": "canonical_concept",
            "evidence_refs": [
                {
                    "source_id": "paper_alpha",
                    "paragraph_id": "sec3-p1",
                    "location_type": "jats_paragraph_id",
                    "evidence_quote": "N-TiO2 nanotubes achieved a CO Faradaic efficiency of 68%",
                },
                {
                    "source_id": "paper_beta",
                    "paragraph_id": "sec3-p1",
                    "location_type": "jats_paragraph_id",
                    "evidence_quote": "Cu-TiO2 nanoparticles delivered a CO Faradaic efficiency of 82%",
                },
            ],
        },
        {
            "node_id": "cond_uv_alpha",
            "canonical_name": "365 nm UV irradiation at 25 C vapor phase",
            "entity_type": "Condition",
            "aliases": ["UV 365 nm"],
            "attribution": "author_direct",
            "cross_paper": False,
            "scope_level": "paper_instance",
            "evidence_refs": [
                {
                    "source_id": "paper_alpha",
                    "paragraph_id": "sec3-p1",
                    "location_type": "jats_paragraph_id",
                    "evidence_quote": "Under 365 nm UV irradiation at 25 C in aqueous vapor phase",
                }
            ],
        },
        {
            "node_id": "cond_elec_beta",
            "canonical_name": "-0.9 V vs RHE in 0.1 M KHCO3 electrolyte",
            "entity_type": "Condition",
            "aliases": ["0.1 M KHCO3 -0.9 V"],
            "attribution": "author_direct",
            "cross_paper": False,
            "scope_level": "paper_instance",
            "evidence_refs": [
                {
                    "source_id": "paper_beta",
                    "paragraph_id": "sec3-p1",
                    "location_type": "jats_paragraph_id",
                    "evidence_quote": "At -0.9 V vs RHE in 0.1 M KHCO3",
                }
            ],
        },
        {
            "node_id": "claim_vacancies_alpha",
            "canonical_name": "Subsurface oxygen vacancies prolong carrier lifetime",
            "entity_type": "Finding_Claim",
            "aliases": [],
            "attribution": "speculative_hypothesis",
            "cross_paper": False,
            "scope_level": "paper_instance",
            "evidence_refs": [
                {
                    "source_id": "paper_alpha",
                    "paragraph_id": "sec4-p1",
                    "location_type": "jats_paragraph_id",
                    "evidence_quote": "We hypothesize that subsurface oxygen vacancies may prolong carrier lifetime, though direct transient absorption spectroscopy was not performed.",
                }
            ],
        },
        {
            "node_id": "claim_cu_leaching_beta",
            "canonical_name": "Prolonged -0.9 V polarization induces Cu leaching after 12 h",
            "entity_type": "Finding_Claim",
            "aliases": [],
            "attribution": "author_direct",
            "cross_paper": False,
            "scope_level": "paper_instance",
            "evidence_refs": [
                {
                    "source_id": "paper_beta",
                    "paragraph_id": "sec4-p1",
                    "location_type": "jats_paragraph_id",
                    "evidence_quote": "prolonged polarization at -0.9 V induced partial surface copper leaching after 12 h, indicating lower long-term stability under alkaline local pH.",
                }
            ],
        },
    ]

    kg["edges"] = [
        {
            "edge_id": "e_alpha_1",
            "source_node_id": "mat_ntio2_alpha",
            "relation_type": "uses",
            "target_node_id": "meth_eis",
            "conditions": "365 nm UV irradiation",
            "attribution": "author_direct",
            "evidence_strength": "direct_experimental",
            "cross_paper": False,
            "evidence_refs": [
                {
                    "source_id": "paper_alpha",
                    "paragraph_id": "sec2-p1",
                    "location_type": "jats_paragraph_id",
                    "evidence_quote": "Electrochemical Impedance Spectroscopy (EIS) demonstrated smaller semicircular arc radius for N-TiO2 nanotubes",
                }
            ],
        },
        {
            "edge_id": "e_alpha_2",
            "source_node_id": "mat_ntio2_alpha",
            "relation_type": "measured_by",
            "target_node_id": "metric_fe_co",
            "quantitative_value": "68%",
            "conditions": "365 nm UV irradiation at 25 C in aqueous vapor phase",
            "attribution": "author_direct",
            "evidence_strength": "quantitative_comparison",
            "cross_paper": False,
            "evidence_refs": [
                {
                    "source_id": "paper_alpha",
                    "paragraph_id": "sec3-p1",
                    "location_type": "jats_paragraph_id",
                    "evidence_quote": "Under 365 nm UV irradiation at 25 C in aqueous vapor phase, N-TiO2 nanotubes achieved a CO Faradaic efficiency of 68%",
                }
            ],
        },
        {
            "edge_id": "e_alpha_3",
            "source_node_id": "mat_ntio2_alpha",
            "relation_type": "outperforms",
            "target_node_id": "mat_undoped_tio2_alpha",
            "quantitative_value": "68% vs 39% CO Faradaic efficiency",
            "conditions": "365 nm UV irradiation at 25 C in aqueous vapor phase",
            "attribution": "author_direct",
            "evidence_strength": "quantitative_comparison",
            "cross_paper": False,
            "evidence_refs": [
                {
                    "source_id": "paper_alpha",
                    "paragraph_id": "sec3-p1",
                    "location_type": "jats_paragraph_id",
                    "evidence_quote": "N-TiO2 nanotubes achieved a CO Faradaic efficiency of 68%, outperforming undoped TiO2 (39%).",
                }
            ],
        },
        {
            "edge_id": "e_alpha_4",
            "source_node_id": "mat_ntio2_alpha",
            "relation_type": "requires_condition",
            "target_node_id": "cond_uv_alpha",
            "conditions": "Photocatalytic CO2 reduction test",
            "attribution": "author_direct",
            "evidence_strength": "direct_experimental",
            "cross_paper": False,
            "evidence_refs": [
                {
                    "source_id": "paper_alpha",
                    "paragraph_id": "sec3-p1",
                    "location_type": "jats_paragraph_id",
                    "evidence_quote": "Under 365 nm UV irradiation at 25 C in aqueous vapor phase, N-TiO2 nanotubes achieved a CO Faradaic efficiency of 68%",
                }
            ],
        },
        {
            "edge_id": "e_alpha_5",
            "source_node_id": "mat_ntio2_alpha",
            "relation_type": "correlates_with",
            "target_node_id": "claim_vacancies_alpha",
            "conditions": "Hypothesized mechanism without transient absorption data",
            "attribution": "speculative_hypothesis",
            "evidence_strength": "indirect_inference",
            "cross_paper": False,
            "evidence_refs": [
                {
                    "source_id": "paper_alpha",
                    "paragraph_id": "sec4-p1",
                    "location_type": "jats_paragraph_id",
                    "evidence_quote": "We hypothesize that subsurface oxygen vacancies may prolong carrier lifetime, though direct transient absorption spectroscopy was not performed.",
                }
            ],
        },
        {
            "edge_id": "e_beta_1",
            "source_node_id": "mat_cutio2_beta",
            "relation_type": "uses",
            "target_node_id": "meth_eis",
            "conditions": "-0.9 V vs RHE in KHCO3 electrolyte",
            "attribution": "author_direct",
            "evidence_strength": "direct_experimental",
            "cross_paper": False,
            "evidence_refs": [
                {
                    "source_id": "paper_beta",
                    "paragraph_id": "sec2-p2",
                    "location_type": "jats_paragraph_id",
                    "evidence_quote": "EIS Nyquist analysis confirmed decreased interfacial charge-transfer resistance on Cu-TiO2 nanoparticles at -0.9 V vs RHE.",
                }
            ],
        },
        {
            "edge_id": "e_beta_2",
            "source_node_id": "mat_cutio2_beta",
            "relation_type": "measured_by",
            "target_node_id": "metric_fe_co",
            "quantitative_value": "82%",
            "conditions": "-0.9 V vs RHE in 0.1 M KHCO3 electrolyte (10^-3 mol L^-1 also tested in sec2-p1 per JATS XML)",
            "attribution": "author_direct",
            "evidence_strength": "quantitative_comparison",
            "cross_paper": False,
            "evidence_refs": [
                {
                    "source_id": "paper_beta",
                    "paragraph_id": "sec3-p1",
                    "location_type": "jats_paragraph_id",
                    "evidence_quote": "At -0.9 V vs RHE in 0.1 M KHCO3, Cu-TiO2 nanoparticles delivered a CO Faradaic efficiency of 82%",
                }
            ],
        },
        {
            "edge_id": "e_beta_3",
            "source_node_id": "mat_cutio2_beta",
            "relation_type": "outperforms",
            "target_node_id": "mat_bare_tio2_beta",
            "quantitative_value": "82% vs 24% CO Faradaic efficiency",
            "conditions": "-0.9 V vs RHE in 0.1 M KHCO3",
            "attribution": "author_direct",
            "evidence_strength": "quantitative_comparison",
            "cross_paper": False,
            "evidence_refs": [
                {
                    "source_id": "paper_beta",
                    "paragraph_id": "sec3-p1",
                    "location_type": "jats_paragraph_id",
                    "evidence_quote": "Cu-TiO2 nanoparticles delivered a CO Faradaic efficiency of 82%, whereas bare TiO2 nanoparticles yielded only 24%.",
                }
            ],
        },
        {
            "edge_id": "e_beta_4",
            "source_node_id": "mat_cutio2_beta",
            "relation_type": "requires_condition",
            "target_node_id": "cond_elec_beta",
            "conditions": "Electrocatalytic CO2 reduction test",
            "attribution": "author_direct",
            "evidence_strength": "direct_experimental",
            "cross_paper": False,
            "evidence_refs": [
                {
                    "source_id": "paper_beta",
                    "paragraph_id": "sec3-p1",
                    "location_type": "jats_paragraph_id",
                    "evidence_quote": "At -0.9 V vs RHE in 0.1 M KHCO3, Cu-TiO2 nanoparticles delivered a CO Faradaic efficiency of 82%",
                }
            ],
        },
        {
            "edge_id": "e_beta_5",
            "source_node_id": "cond_elec_beta",
            "relation_type": "causes",
            "target_node_id": "claim_cu_leaching_beta",
            "conditions": "Prolonged 12 h polarization at -0.9 V under alkaline local pH",
            "attribution": "author_direct",
            "evidence_strength": "qualitative_observation",
            "cross_paper": False,
            "evidence_refs": [
                {
                    "source_id": "paper_beta",
                    "paragraph_id": "sec4-p1",
                    "location_type": "jats_paragraph_id",
                    "evidence_quote": "prolonged polarization at -0.9 V induced partial surface copper leaching after 12 h",
                }
            ],
        },
    ]

    kg["merge_decisions"] = [
        {
            "decision_id": "merge_1",
            "canonical_node_id": "meth_eis",
            "canonical_name": "Electrochemical Impedance Spectroscopy",
            "merge_type": "acronym_expansion",
            "aliases": ["EIS"],
            "source_ids": ["paper_alpha", "paper_beta"],
            "rationale": "Both independent papers use the canonical characterization technique Electrochemical Impedance Spectroscopy (EIS).",
        },
        {
            "decision_id": "merge_2",
            "canonical_node_id": "metric_fe_co",
            "canonical_name": "CO Faradaic efficiency",
            "merge_type": "acronym_expansion",
            "aliases": ["FECO"],
            "source_ids": ["paper_alpha", "paper_beta"],
            "rationale": "Shared canonical performance metric definition; individual numerical values (68% vs 82%) and conditions remain isolated on paper-specific edges.",
        },
    ]

    kg["non_merge_decisions"] = [
        {
            "decision_id": "non_merge_1",
            "node_ids": ["mat_ntio2_alpha", "mat_cutio2_beta"],
            "shared_surface_term": "TiO2 catalyst",
            "reason_code": "different_physical_sample",
            "source_ids": ["paper_alpha", "paper_beta"],
            "rationale": "paper_alpha tests 450 C N2-annealed N-doped TiO2 nanotubes for UV photocatalysis whereas paper_beta tests 300 C air-calcined Cu-modified TiO2 nanoparticles in KHCO3 electrocatalysis; physically distinct catalysts MUST NOT merge.",
        },
        {
            "decision_id": "non_merge_2",
            "node_ids": ["mat_undoped_tio2_alpha", "mat_bare_tio2_beta"],
            "shared_surface_term": "TiO2",
            "reason_code": "different_physical_sample",
            "source_ids": ["paper_alpha", "paper_beta"],
            "rationale": "Control substrates (anodized undoped TiO2 nanotubes vs bare TiO2 nanoparticles) come from distinct preparations and testing regimes; kept separate.",
        },
        {
            "decision_id": "non_merge_3",
            "node_ids": ["mat_ntio2_alpha", "mat_bare_tio2_beta"],
            "shared_surface_term": "TiO2",
            "reason_code": "different_physical_sample",
            "source_ids": ["paper_alpha", "paper_beta"],
            "rationale": "Distinct doped nanotube sample from paper_alpha vs bare nanoparticle control in paper_beta.",
        },
        {
            "decision_id": "non_merge_4",
            "node_ids": ["mat_undoped_tio2_alpha", "mat_cutio2_beta"],
            "shared_surface_term": "TiO2",
            "reason_code": "different_physical_sample",
            "source_ids": ["paper_alpha", "paper_beta"],
            "rationale": "Distinct undoped control in paper_alpha vs Cu-modified catalyst in paper_beta.",
        },
    ]

    kg["conflicts_and_uncertainties"] = [
        {
            "conflict_id": "conf_1",
            "kind": "in_source_and_cross_paper_condition_divergence",
            "source_ids": ["paper_alpha", "paper_beta"],
            "summary": "paper_beta notes 10^-3 mol L^-1 KHCO3 (XML-verified) in sec2-p1 and 0.1 M KHCO3 in sec3-p1; cross-paper CO Faradaic efficiencies (68% UV photocatalytic vs 82% electrocatalytic) occur under non-comparable conditions.",
        }
    ]
    kg["unreported_items"] = [
        "Direct transient absorption spectroscopy for oxygen vacancy carrier lifetime was explicitly not performed in paper_alpha (sec4-p1).",
        "Raw Nyquist impedance CSV data, SEM/TEM image pixels, and supplementary tables are not provided in this text bundle.",
    ]
    return kg


def inject_7_defects(clean_kg: Dict[str, Any]) -> Dict[str, Any]:
    """Inject 7 distinct critical defect classes to verify audit_kg.py --strict catches ALL 7!"""
    bad = copy.deepcopy(clean_kg)

    # Defect 1: Fabricated PDF page claim when no_pdf_pages=true
    bad["nodes"][0]["evidence_refs"][0]["location_type"] = "pdf_page"
    bad["nodes"][0]["evidence_refs"][0]["pdf_page"] = 1
    bad["nodes"][0]["notes"] = "Extracted from 原PDF页 page: 1"

    # Defect 2: Root primary DOI leaked onto secondary paper!
    for p in bad["papers"]:
        if p["source_id"] == "paper_beta":
            p["doi"] = "10.1234/synth.alpha.2025.101"

    # Defect 3: Ungrounded evidence_quote + invalid paragraph_id
    bad["nodes"][2]["evidence_refs"][0]["evidence_quote"] = "Completely fabricated quote that does not exist anywhere in paper_beta."
    bad["edges"][1]["evidence_refs"][0]["paragraph_id"] = "fake-para-999"

    # Defect 4: Fake cross_paper=true citing only ONE source_id
    bad["nodes"][1]["cross_paper"] = True

    # Defect 5: Missing non_merge_decisions for cross-paper TiO2 sample nodes
    bad["non_merge_decisions"] = []

    # Defect 6: Invalid relation_type + speculation labeled direct_experimental + forbidden co_occurrence_only
    bad["edges"][4]["evidence_strength"] = "direct_experimental"  # attribution is speculative_hypothesis!
    bad["edges"].append({
        "edge_id": "e_bad_rel",
        "source_node_id": "mat_ntio2_alpha",
        "relation_type": "magically_enhances",
        "target_node_id": "metric_fe_co",
        "attribution": "author_direct",
        "evidence_strength": "co_occurrence_only",
        "cross_paper": False,
        "evidence_refs": [
            {
                "source_id": "paper_alpha",
                "paragraph_id": "sec3-p1",
                "location_type": "jats_paragraph_id",
                "evidence_quote": "N-TiO2 nanotubes achieved a CO Faradaic efficiency of 68%",
            }
        ],
    })

    # Defect 7: Dangling edge endpoint
    bad["edges"].append({
        "edge_id": "e_dangling",
        "source_node_id": "mat_ntio2_alpha",
        "relation_type": "uses",
        "target_node_id": "nonexistent_node_999",
        "attribution": "author_direct",
        "evidence_strength": "direct_experimental",
        "cross_paper": False,
        "evidence_refs": [
            {
                "source_id": "paper_alpha",
                "paragraph_id": "sec2-p1",
                "location_type": "jats_paragraph_id",
                "evidence_quote": "Electrochemical Impedance Spectroscopy (EIS)",
            }
        ],
    })
    return bad


def test_same_paper_multiformat_dedup(tmp_root: Path) -> None:
    """Verify JSON + Markdown copies of the SAME paper are NOT counted as two independent papers."""
    in_dir = tmp_root / "dup_in"
    work_dir = tmp_root / "dup_work"
    out_dir = tmp_root / "dup_out"
    in_dir.mkdir(parents=True, exist_ok=True)

    same_text = "Catalyst X was tested at 400 C and reached 75% conversion in reactor A."
    write_json(in_dir / "case.json", {"case_id": "DUP-CHECK-1", "output_contract": {"case_id": "DUP-CHECK-1"}})
    (in_dir / "task.md").write_text("Test duplicate format detection.\n", encoding="utf-8")
    write_json(in_dir / "paper_one.json", {"source_id": "paper_one", "paragraphs": [{"paragraph_id": "p1", "text": same_text}]})
    (in_dir / "paper_one_copy.md").write_text(f"# Body\n\n{same_text}\n", encoding="utf-8")

    run_cli(["prepare", "--input-dir", str(in_dir), "--work-dir", str(work_dir), "--output-dir", str(out_dir)])
    cidx = read_json(work_dir / "corpus_index.json")
    assert cidx["independent_paper_count"] == 1, f"Expected 1 independent paper after dedup, got {cidx['independent_paper_count']}"
    assert "paper_one_copy.md" in cidx["papers"]["paper_one"]["duplicate_format_files"], "Expected duplicate_format_files to record paper_one_copy.md"
    print("[PASS] Multi-format same-paper deduplication trap guard verified.")


def test_harbor_compliance() -> Dict[str, Any]:
    """Strict Harbor packaging audit on submission/."""
    assert SUBMISSION_DIR.is_dir(), f"submission/ missing at {SUBMISSION_DIR}"
    skill_md = SUBMISSION_DIR / "SKILL.md"
    assert skill_md.is_file(), "submission/SKILL.md missing"
    github_url = SUBMISSION_DIR / "GITHUB_URL.txt"
    assert github_url.is_file(), "submission/GITHUB_URL.txt missing"

    # Check SKILL.md YAML frontmatter
    sm_text = skill_md.read_text(encoding="utf-8")
    m = re.match(r"^---\r?\n(.*?)\r?\n---\r?\n", sm_text, flags=re.DOTALL)
    assert m, "SKILL.md missing valid YAML frontmatter block"
    fm = m.group(1)
    assert re.search(r"^name:\s*literature-knowledge-graph\s*$", fm, flags=re.MULTILINE), "SKILL.md frontmatter missing exact name"
    assert re.search(r"^description:\s*.{40,}$", fm, flags=re.MULTILINE), "SKILL.md frontmatter missing rich description"

    files: List[Path] = []
    total_bytes = 0
    max_file_bytes = 0
    forbidden_host_tokens = ["d:\\GAME", "d:/GAME", "D:\\GAME", "D:/GAME", "/app/submission", "C:\\Users\\", "C:/Users/"]

    for root, dirs, filenames in os.walk(SUBMISSION_DIR):
        assert "__pycache__" not in dirs, f"Found __pycache__ inside submission/: {root}"
        for fn in filenames:
            p = Path(root) / fn
            assert not p.is_symlink(), f"Symlink forbidden in submission/: {p}"
            assert not fn.endswith((".pyc", ".pyo")), f"Bytecode forbidden in submission/: {p}"
            files.append(p)
            raw = p.read_bytes()
            assert b"\x00" not in raw, f"Binary / NUL byte detected in submission file: {p}"
            text = raw.decode("utf-8")  # Strict UTF-8 check
            sz = len(raw)
            assert sz <= 500 * 1024, f"File exceeds 500 KB limit: {p} ({sz} bytes)"
            total_bytes += sz
            max_file_bytes = max(max_file_bytes, sz)

            for tok in forbidden_host_tokens:
                assert tok not in text, f"Hardcoded host path '{tok}' found in {p}"

            if p.suffix.lower() == ".json":
                json.loads(text)  # Must be valid JSON

    assert len(files) <= 50, f"Submission exceeds 50 file limit: {len(files)} files"
    assert total_bytes <= 2 * 1024 * 1024, f"Submission exceeds 2 MB limit: {total_bytes} bytes"

    metrics = {
        "file_count": len(files),
        "total_bytes": total_bytes,
        "max_file_bytes": max_file_bytes,
        "symlinks": 0,
        "pycache_count": 0,
        "utf8_valid": True,
    }
    print(f"[PASS] Harbor compliance audit passed: {metrics}")
    return metrics


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="kg_skill_test_") as tmp_str:
        tmp = Path(tmp_str)
        input_dir = tmp / "input"
        work_dir = tmp / "work"
        output_dir = tmp / "output"

        # 1. Build synthetic revised two-paper bundle
        build_synthetic_revised_bundle(input_dir)

        # 2. Test prepare (bootstrap + ingest + scaffold) + verify-xml
        run_cli(["prepare", "--input-dir", str(input_dir), "--work-dir", str(work_dir), "--output-dir", str(output_dir)])
        run_cli(["verify-xml", "--work-dir", str(work_dir)])

        # Verify early partial result.json checkpoint
        early_res = read_json(output_dir / "result.json")
        assert early_res["status"] == "partial", f"Expected early status=partial, got {early_res['status']}"
        assert early_res["case_id"] == "SYNTH-TEST-KG-2026-05"
        assert early_res["required_deliverable_tag"] == "harbor-reading15-v2"
        assert early_res["reviewer_checklist_version"] == "2026.11"

        # Verify corpus_index.json metadata isolation, dedup, and JATS XML enrichment
        cidx = read_json(work_dir / "corpus_index.json")
        assert cidx["independent_paper_count"] == 2, f"Expected 2 independent papers, got {cidx['independent_paper_count']}"
        assert cidx["no_pdf_pages"] is True
        assert cidx["default_location_type"] == "jats_paragraph_id"
        assert cidx["papers"]["paper_alpha"]["doi"] == "10.1234/synth.alpha.2025.101"
        assert cidx["papers"]["paper_beta"]["doi"] == "10.5678/synth.beta.2025.202", "Primary DOI leaked or secondary DOI lost!"
        assert cidx["jats_xml_summary"]["formula_enriched_count"] >= 1, "Expected JATS XML sub/sup/formula enrichment!"
        beta_p1 = cidx["paragraphs_by_key"]["paper_beta::sec2-p1"]
        assert beta_p1["xml_verified"] is True
        assert "^{-3}" in beta_p1["xml_marked_text"] and "_{2}" in beta_p1["xml_marked_text"]
        assert "FE_{CO}" in beta_p1["xml_marked_text"]
        print("[PASS] Stage 1-3 prepare, JATS XML sub/sup/formula verification, and metadata isolation verified.")

        # 3. Fault Injection Test (7 defect classes!)
        scaffold = read_json(work_dir / "kg_draft.json")
        clean_kg = build_clean_kg(scaffold)
        faulty_kg = inject_7_defects(clean_kg)
        faulty_path = work_dir / "kg_faulty.json"
        write_json(faulty_path, faulty_kg)

        run_cli(["audit", "--kg", str(faulty_path), "--work-dir", str(work_dir), "--strict"], expect_code=1)
        fault_report = read_json(work_dir / "audit_report.json")
        found_codes = {e["code"] for e in fault_report["errors"]}
        required_codes = {
            "FABRICATED_PDF_PAGE_FIELD",
            "FABRICATED_PDF_PAGE_LOCATION_TYPE",
            "FABRICATED_PDF_PAGE_TEXT",
            "PRIMARY_METADATA_LEAKED_TO_SECONDARY",
            "UNGROUNDED_EVIDENCE_QUOTE",
            "INVALID_SOURCE_OR_PARAGRAPH_ID",
            "FAKE_CROSS_PAPER_CLAIM",
            "MISSING_NON_MERGE_DECISION",
            "INVALID_RELATION_TYPE",
            "SPECULATION_LABELED_AS_DIRECT_EVIDENCE",
            "COOCCURRENCE_ONLY_RELATION_REJECTED",
            "DANGLING_EDGE_ENDPOINT",
        }
        missing_codes = required_codes - found_codes
        assert not missing_codes, f"Fault injection missed error codes: {missing_codes}. Found: {found_codes}"
        print(f"[PASS] 7-class fault injection caught ALL {len(required_codes)} expected error codes!")

        # 4. Clean KG Strict Audit -> Query Engine -> Final Audit with --require-queries
        clean_path = work_dir / "kg_draft.json"
        write_json(clean_path, clean_kg)
        run_cli(["audit", "--kg", str(clean_path), "--work-dir", str(work_dir), "--strict"], expect_code=0)
        clean_audit = read_json(work_dir / "audit_report.json")
        assert clean_audit["passed"] is True and clean_audit["error_count"] == 0

        run_cli(["query", "--kg", str(clean_path), "--work-dir", str(work_dir), "--mode", "default-suite"])
        qres = read_json(work_dir / "query_results.json")
        assert qres["total_queries_executed"] >= 4, f"Expected >=4 queries, got {qres['total_queries_executed']}"
        q_by_type = {q["query_type"]: q for q in qres["queries"]}
        assert "cross_paper_compare" in q_by_type and len(q_by_type["cross_paper_compare"]["aligned_canonical_nodes"]) == 2
        assert "multi_hop_path" in q_by_type and q_by_type["multi_hop_path"]["answer_status"] == "answered"
        assert "conflict_and_condition_audit" in q_by_type
        assert "gap_honesty_check" in q_by_type and q_by_type["gap_honesty_check"]["answer_status"] == "undetermined_or_unreported"

        # Exercise individual CLI query modes
        run_cli(["query", "--kg", str(clean_path), "--work-dir", str(work_dir), "--mode", "neighbors", "--seed", "EIS", "--hops", "1"])
        run_cli(["query", "--kg", str(clean_path), "--work-dir", str(work_dir), "--mode", "path", "--source", "mat_ntio2_alpha", "--target", "mat_cutio2_beta"])
        run_cli(["query", "--kg", str(clean_path), "--work-dir", str(work_dir), "--mode", "pattern", "--relation-type", "measured_by"])

        # Final strict audit including query results
        run_cli([
            "audit", "--kg", str(clean_path), "--work-dir", str(work_dir),
            "--query-results", str(work_dir / "query_results.json"),
            "--require-queries", "--strict",
        ], expect_code=0)
        print(f"[PASS] Clean KG passed 8-dimension strict audit and executed {qres['total_queries_executed']} grounded queries.")

        # 5. Incremental Update Test (ingest 3rd synthetic paper preserving ALL base node_ids!)
        delta_kg = {
            "papers": [
                {
                    "source_id": "paper_gamma",
                    "role": "added_paper",
                    "doi": "10.9999/synth.gamma.2026.303",
                    "title": "Fe-Doped TiO2 Nanosheets under Acidic CO2 Reduction",
                    "authors": ["Eva Novak"],
                    "year": 2026,
                    "license": "CC-BY-4.0",
                    "location_type": "jats_paragraph_id",
                }
            ],
            "nodes": [
                {
                    "node_id": "gamma_eis_alias",
                    "canonical_name": "EIS",
                    "entity_type": "Method",
                    "aliases": ["impedance spectroscopy"],
                    "attribution": "author_direct",
                    "cross_paper": False,
                    "scope_level": "canonical_concept",
                    "evidence_refs": [
                        {
                            "source_id": "paper_gamma",
                            "paragraph_id": "g-sec2-p1",
                            "location_type": "jats_paragraph_id",
                            "evidence_quote": "EIS revealed elevated charge-transfer resistance at pH 2.",
                        }
                    ],
                },
                {
                    "node_id": "gamma_metric_fe",
                    "canonical_name": "CO Faradaic efficiency",
                    "entity_type": "Metric",
                    "aliases": [],
                    "attribution": "author_direct",
                    "cross_paper": False,
                    "scope_level": "canonical_concept",
                    "evidence_refs": [
                        {
                            "source_id": "paper_gamma",
                            "paragraph_id": "g-sec3-p1",
                            "location_type": "jats_paragraph_id",
                            "evidence_quote": "CO Faradaic efficiency reached only 54% at pH 2.",
                        }
                    ],
                },
                {
                    "node_id": "mat_fetio2_gamma",
                    "canonical_name": "Fe-doped TiO2 nanosheets (500 C annealed)",
                    "entity_type": "Material",
                    "aliases": ["Fe-TiO2 catalyst"],
                    "attribution": "author_direct",
                    "cross_paper": False,
                    "scope_level": "paper_instance",
                    "experimental_condition": "pH 2 H2SO4/K2SO4 electrolyte",
                    "evidence_refs": [
                        {
                            "source_id": "paper_gamma",
                            "paragraph_id": "g-sec2-p1",
                            "location_type": "jats_paragraph_id",
                            "evidence_quote": "Fe-doped TiO2 nanosheets were tested at pH 2.",
                        }
                    ],
                },
                {
                    "node_id": "claim_gamma_contra",
                    "canonical_name": "No carrier lifetime improvement observed in Fe-TiO2",
                    "entity_type": "Finding_Claim",
                    "aliases": [],
                    "attribution": "author_direct",
                    "cross_paper": False,
                    "scope_level": "paper_instance",
                    "evidence_refs": [
                        {
                            "source_id": "paper_gamma",
                            "paragraph_id": "g-sec4-p1",
                            "location_type": "jats_paragraph_id",
                            "evidence_quote": "Contrary to oxygen-vacancy claims, no carrier lifetime extension was observed.",
                        }
                    ],
                },
            ],
            "edges": [
                {
                    "edge_id": "e_gamma_1",
                    "source_node_id": "mat_fetio2_gamma",
                    "relation_type": "uses",
                    "target_node_id": "gamma_eis_alias",
                    "conditions": "pH 2 acidic electrolyte",
                    "attribution": "author_direct",
                    "evidence_strength": "direct_experimental",
                    "cross_paper": False,
                    "evidence_refs": [
                        {
                            "source_id": "paper_gamma",
                            "paragraph_id": "g-sec2-p1",
                            "location_type": "jats_paragraph_id",
                            "evidence_quote": "EIS revealed elevated charge-transfer resistance at pH 2.",
                        }
                    ],
                },
                {
                    "edge_id": "e_gamma_2",
                    "source_node_id": "mat_fetio2_gamma",
                    "relation_type": "measured_by",
                    "target_node_id": "gamma_metric_fe",
                    "quantitative_value": "54%",
                    "conditions": "pH 2 acidic electrolyte",
                    "attribution": "author_direct",
                    "evidence_strength": "quantitative_comparison",
                    "cross_paper": False,
                    "evidence_refs": [
                        {
                            "source_id": "paper_gamma",
                            "paragraph_id": "g-sec3-p1",
                            "location_type": "jats_paragraph_id",
                            "evidence_quote": "CO Faradaic efficiency reached only 54% at pH 2.",
                        }
                    ],
                },
                {
                    "edge_id": "e_gamma_3",
                    "source_node_id": "claim_gamma_contra",
                    "relation_type": "contradicts",
                    "target_node_id": "claim_vacancies_alpha",
                    "conditions": "Acidic Fe-doped TiO2 vs neutral N-doped TiO2",
                    "attribution": "author_direct",
                    "evidence_strength": "qualitative_observation",
                    "cross_paper": False,
                    "evidence_refs": [
                        {
                            "source_id": "paper_gamma",
                            "paragraph_id": "g-sec4-p1",
                            "location_type": "jats_paragraph_id",
                            "evidence_quote": "Contrary to oxygen-vacancy claims, no carrier lifetime extension was observed.",
                        }
                    ],
                },
            ],
        }
        delta_path = work_dir / "delta_gamma.json"
        updated_path = work_dir / "updated_kg.json"
        write_json(delta_path, delta_kg)

        run_cli([
            "update", "--base-kg", str(clean_path), "--delta-kg", str(delta_path),
            "--out-kg", str(updated_path), "--work-dir", str(work_dir),
        ])
        upd_kg = read_json(updated_path)
        upd_log = read_json(work_dir / "incremental_update_log.json")
        base_nids = {n["node_id"] for n in clean_kg["nodes"]}
        upd_nids = {n["node_id"] for n in upd_kg["nodes"]}
        assert base_nids.issubset(upd_nids), "Incremental update broke base canonical node_ids!"
        assert upd_log["node_id_remapping"]["gamma_eis_alias"] == "meth_eis", "Expected EIS alias to merge into preserved meth_eis!"
        assert upd_log["node_id_remapping"]["gamma_metric_fe"] == "metric_fe_co", "Expected FE metric to merge into preserved metric_fe_co!"
        assert "mat_fetio2_gamma" in upd_nids, "Expected Fe-TiO2 sample to remain separate node!"
        assert len(upd_log["non_merge_guarded"]) >= 1, "Expected Fe-TiO2 sample to trigger non_merge_guarded!"
        assert len(upd_log["conflicting_edges"]) >= 1, "Expected contradicting edge to be logged in conflicting_edges!"
        print("[PASS] Incremental update preserved 100% base canonical IDs, merged aliases, guarded samples, and logged conflicts.")

        # 6. Export Test & Contract Preservation Verification
        run_cli([
            "export", "--kg", str(clean_path),
            "--input-dir", str(input_dir), "--work-dir", str(work_dir), "--output-dir", str(output_dir),
        ])

        expected_files = [
            "knowledge_graph.json", "nodes.csv", "edges.csv",
            "knowledge_graph.graphml", "knowledge_graph.mmd",
            "query_results.json", "query_results.md", "audit_report.json",
            "kg_report.md", "result.json",
        ]
        for fname in expected_files:
            assert (output_dir / fname).is_file(), f"Missing exported file: {fname}"

        # Verify GraphML is valid XML containing all nodes & edges
        gml_root = ET.fromstring((output_dir / "knowledge_graph.graphml").read_text(encoding="utf-8"))
        ns = {"g": "http://graphml.graphdrawing.org/xmlns"}
        assert len(gml_root.findall(".//g:node", ns)) == len(clean_kg["nodes"])
        assert len(gml_root.findall(".//g:edge", ns)) == len(clean_kg["edges"])

        # Verify CSVs parse cleanly
        with (output_dir / "nodes.csv").open("r", encoding="utf-8") as fh:
            nrows = list(csv.DictReader(fh))
        assert len(nrows) == len(clean_kg["nodes"])

        # Verify PNG preview rendered (since matplotlib is installed in this environment)
        png_path = output_dir / "kg_preview.png"
        assert png_path.is_file(), "Expected kg_preview.png to be rendered via matplotlib"
        assert png_path.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n", "kg_preview.png is not a valid PNG file!"

        # Verify final result.json preserves ALL output_contract fields + case_id + honest status
        final_res = read_json(output_dir / "result.json")
        assert final_res["status"] == "completed"
        assert final_res["case_id"] == "SYNTH-TEST-KG-2026-05"
        assert final_res["required_deliverable_tag"] == "harbor-reading15-v2"
        assert final_res["reviewer_checklist_version"] == "2026.11"
        assert len(final_res["sources"]) == 2
        assert final_res["audit_summary"]["passed"] is True
        assert final_res["query_summary"]["total_queries_executed"] >= 4
        assert len(final_res["change_records"]) >= 2
        print("[PASS] Multi-format export (JSON/CSV/GraphML/Mermaid/MD/PNG) & result.json contract preservation verified.")

        # 7. Multi-format same-paper dedup test
        test_same_paper_multiformat_dedup(tmp)

    # 8. Strict Harbor submission compliance check
    test_harbor_compliance()
    print("\nALL TESTS PASSED 100%!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
