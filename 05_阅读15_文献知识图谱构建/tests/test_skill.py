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


def _write_minimal_single_page_pdf(pdf_path: Path, text: str) -> None:
    """Create a tiny valid 1-page PDF 1.4 file with real extractable text (pure stdlib)."""
    esc = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream = f"BT\n/F1 12 Tf\n72 720 Td\n({esc}) Tj\nET\n".encode("latin-1")
    objs = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>\nendobj\n",
        b"4 0 obj\n<< /Length " + str(len(stream)).encode("ascii") + b" >>\nstream\n" + stream + b"endstream\nendobj\n",
        b"5 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objs:
        offsets.append(len(out))
        out.extend(obj)
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode("ascii"))
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    out.extend(f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii"))
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    pdf_path.write_bytes(bytes(out))


def test_ingestion_regressions(tmp_root: Path) -> None:
    """Regression suite 1: cross-section ID-less paragraphs, no primary->secondary metadata leak,
    independent per-paper location_type/page_count, JATS XML-only (.nxml), dict-keyed JSON,
    Chinese source_id reading packs, and inline case.json non-corpus exclusion.
    """
    # 1a. Cross-section ID-less paragraphs + nested subsections + Chinese source_ids + dict-keyed material.json
    in_a = tmp_root / "reg_ingest_a_in"
    work_a = tmp_root / "reg_ingest_a_work"
    out_a = tmp_root / "reg_ingest_a_out"
    in_a.mkdir(parents=True, exist_ok=True)
    write_json(in_a / "case.json", {"case_id": "REG-INGEST-1A", "output_contract": {"case_id": "REG-INGEST-1A"}})
    (in_a / "task.md").write_text("Test cross-section ID-less paragraphs and dict-keyed JSON.\n", encoding="utf-8")
    write_json(
        in_a / "material.json",
        {
            "论文甲": {
                "title": "Chinese Paper Alpha",
                "sections": [
                    {"title": "Introduction", "paragraphs": ["Alpha intro paragraph one.", "Alpha intro paragraph two."]},
                    {
                        "title": "Methods",
                        "paragraphs": ["Alpha methods paragraph three.", "Alpha methods paragraph four."],
                        "subsections": [{"title": "Catalyst", "paragraphs": ["Alpha subsection paragraph five."]}],
                    },
                ],
            },
            "论文乙": [
                {"text": "Beta dict-keyed paragraph one."},
                {"text": "Beta dict-keyed paragraph two."},
            ],
        },
    )
    run_cli(["prepare", "--input-dir", str(in_a), "--work-dir", str(work_a), "--output-dir", str(out_a)])
    cidx_a = read_json(work_a / "corpus_index.json")
    assert cidx_a["independent_paper_count"] == 2, f"Expected 2 dict-keyed papers, got {cidx_a['independent_paper_count']}"
    assert cidx_a["papers"]["论文甲"]["paragraph_count"] == 5, f"Dropped cross-section/subsection paragraphs: {cidx_a['papers']['论文甲']['paragraph_count']}"
    assert cidx_a["papers"]["论文乙"]["paragraph_count"] == 2
    assert len(set(cidx_a["reading_pack_files"])) == 2, "Chinese source_id reading packs collided!"

    # 1b. Missing primary paper MUST NOT leak primary_root_meta onto secondary paper!
    in_b = tmp_root / "reg_ingest_b_in"
    work_b = tmp_root / "reg_ingest_b_work"
    out_b = tmp_root / "reg_ingest_b_out"
    in_b.mkdir(parents=True, exist_ok=True)
    write_json(
        in_b / "case.json",
        {
            "case_id": "REG-INGEST-1B",
            "doi": "10.1000/primary.only.doi",
            "title": "Primary Paper Exclusive Title",
            "authors": ["Primary Author"],
            "output_contract": {"case_id": "REG-INGEST-1B"},
        },
    )
    (in_b / "task.md").write_text("Secondary only test.\n", encoding="utf-8")
    write_json(
        in_b / "secondary-material.json",
        {"paragraphs": [{"paragraph_id": "s1-p1", "text": "Secondary paper text without primary file."}]},
    )
    run_cli(["prepare", "--input-dir", str(in_b), "--work-dir", str(work_b), "--output-dir", str(out_b)])
    cidx_b = read_json(work_b / "corpus_index.json")
    sec_meta = cidx_b["papers"]["secondary"]
    assert sec_meta["doi"] is None, f"Primary DOI leaked to secondary paper: {sec_meta}"
    assert sec_meta["title"] is None, f"Primary title leaked to secondary paper: {sec_meta}"
    assert sec_meta["authors"] == [], f"Primary authors leaked to secondary paper: {sec_meta}"

    # 1c. Mixed JSON + PDF bundle: independent per-paper location_type & page_count
    in_c = tmp_root / "reg_ingest_c_in"
    work_c = tmp_root / "reg_ingest_c_work"
    out_c = tmp_root / "reg_ingest_c_out"
    in_c.mkdir(parents=True, exist_ok=True)
    write_json(in_c / "case.json", {"case_id": "REG-INGEST-1C", "output_contract": {"case_id": "REG-INGEST-1C"}})
    (in_c / "task.md").write_text("Mixed JSON and PDF bundle.\n", encoding="utf-8")
    write_json(
        in_c / "primary-material.json",
        {"source_id": "json_paper", "paragraphs": [{"paragraph_id": "j-p1", "text": "JSON paper paragraph with no PDF pages."}]},
    )
    _write_minimal_single_page_pdf(in_c / "companion_pdf.pdf", "Companion PDF paper content measured at 300 K.")
    run_cli(["prepare", "--input-dir", str(in_c), "--work-dir", str(work_c), "--output-dir", str(out_c)])
    cidx_c = read_json(work_c / "corpus_index.json")
    json_p = cidx_c["papers"]["json_paper"]
    assert json_p["location_type"] == "jats_paragraph_id", f"JSON paper wrongly tagged: {json_p['location_type']}"
    assert json_p["page_count"] is None, f"JSON paper must have page_count=None, got {json_p['page_count']}"
    if "companion_pdf" in cidx_c["papers"]:
        pdf_p = cidx_c["papers"]["companion_pdf"]
        assert pdf_p["location_type"] == "pdf_page"
        assert pdf_p["page_count"] == 1

    # 1d. JATS XML-only (.nxml) direct ingestion, <article-meta> scoping, <pub-date><year>, no <tex-math>+<mml:math> double text
    in_d = tmp_root / "reg_ingest_d_in"
    work_d = tmp_root / "reg_ingest_d_work"
    out_d = tmp_root / "reg_ingest_d_out"
    in_d.mkdir(parents=True, exist_ok=True)
    write_json(in_d / "case.json", {"case_id": "REG-INGEST-1D", "output_contract": {"case_id": "REG-INGEST-1D"}})
    (in_d / "task.md").write_text("JATS XML-only NXML test.\n", encoding="utf-8")
    nxml_text = """<?xml version="1.0" encoding="UTF-8"?>
<article xmlns:mml="http://www.w3.org/1998/Math/MathML">
  <front>
    <article-meta>
      <article-id pub-id-type="doi">10.7777/nxml.only.2024</article-id>
      <title-group><article-title>Standalone JATS NXML Paper</article-title></title-group>
      <contrib-group><contrib contrib-type="author"><name><surname>Chen</surname><given-names>Mei</given-names></name></contrib></contrib-group>
      <pub-date pub-type="epub"><year>2024</year></pub-date>
    </article-meta>
  </front>
  <body>
    <sec id="s1">
      <title>Results</title>
      <p id="nxml-p1">Efficiency reached <inline-formula><alternatives><tex-math>FE_{CO} = 91\\%</tex-math><mml:math>FECO = 91%</mml:math></alternatives></inline-formula> in solution.</p>
    </sec>
  </body>
  <back>
    <ref-list>
      <ref id="r1">
        <element-citation>
          <article-title>Cited Reference Title Must Not Leak</article-title>
          <pub-id pub-id-type="doi">10.9999/cited.ref.leak</pub-id>
        </element-citation>
      </ref>
    </ref-list>
  </back>
</article>
"""
    (in_d / "standalone_paper.nxml").write_text(nxml_text, encoding="utf-8")
    run_cli(["prepare", "--input-dir", str(in_d), "--work-dir", str(work_d), "--output-dir", str(out_d)])
    cidx_d = read_json(work_d / "corpus_index.json")
    assert cidx_d["independent_paper_count"] == 1
    np = cidx_d["papers"]["standalone_paper"]
    assert np["doi"] == "10.7777/nxml.only.2024"
    assert np["year"] == 2024
    assert np["location_type"] == "jats_paragraph_id" and np["page_count"] is None
    p_entry = cidx_d["paragraphs_by_key"]["standalone_paper::nxml-p1"]
    assert p_entry["xml_plain_text"].count("91%") == 1, f"Doubled <tex-math>+<mml:math> text: {p_entry['xml_plain_text']}"

    # 1e. Inline case.json excludes description/task/question/prompt/output_contract
    in_e = tmp_root / "reg_ingest_e_in"
    work_e = tmp_root / "reg_ingest_e_work"
    out_e = tmp_root / "reg_ingest_e_out"
    in_e.mkdir(parents=True, exist_ok=True)
    write_json(
        in_e / "case.json",
        {
            "case_id": "REG-INGEST-1E",
            "description": "Long task description that must never become a hallucinated scientific paper.",
            "task": "Extract knowledge graph entities.",
            "question": "What catalyst performs best?",
            "prompt": "Build a knowledge graph.",
            "output_contract": {"case_id": "REG-INGEST-1E", "summary": "TBD"},
        },
    )
    run_cli(["prepare", "--input-dir", str(in_e), "--work-dir", str(work_e), "--output-dir", str(out_e)])
    cidx_e = read_json(work_e / "corpus_index.json")
    assert cidx_e["total_paragraphs"] == 0, f"Hallucinated inline paragraphs from non-corpus case.json fields: {cidx_e['total_paragraphs']}"
    print("[PASS] Regression 1: ingestion (cross-section IDs, no primary->secondary leak, per-paper location_type, NXML, dict JSON, inline exclusion) verified.")


def test_audit_query_and_incremental_regressions(tmp_root: Path, base_work_dir: Path, clean_kg: Dict[str, Any]) -> None:
    """Regression suite 2: declared_conflicts no audit blow-up, MISSING_NON_MERGE_DECISION precision,
    DUPLICATE_EDGE, PDF marker negation/ranges, numeric traceability, BFS shortest path, and incremental update.
    """
    scripts_dir = SUBMISSION_DIR / "scripts"
    if str(scripts_dir) not in sys.path:
        sys.path.insert(0, str(scripts_dir))
    from audit_kg import run_audit
    from common import detect_fabricated_pdf_page_markers, normalize_formula_flat, quote_matches_paragraph, verify_quantitative_value_traceability
    from query_kg import GraphIndex, query_conflicts_and_conditions, query_gap_honesty, query_paths, render_queries_markdown, run_default_suite

    # 2a. query_conflicts_and_conditions with ONLY declared_conflicts (no contradicts edge, no shared metric)
    kg_dc = copy.deepcopy(clean_kg)
    # Remove shared metric edges so metric_divergences is empty
    kg_dc["edges"] = [e for e in kg_dc["edges"] if e["target_node_id"] != "metric_fe_co"]
    kg_dc["conflicts_and_uncertainties"] = [
        {"conflict_id": "unlinked_prose_conf", "summary": "General methodological note with no node/edge refs."}
    ]
    dc_path = tmp_root / "kg_declared_only.json"
    write_json(dc_path, kg_dc)
    dc_work = tmp_root / "work_dc"
    dc_work.mkdir(parents=True, exist_ok=True)
    shutil.copy(base_work_dir / "corpus_index.json", dc_work / "corpus_index.json")
    run_default_suite(dc_path, dc_work)
    qres_dc = read_json(dc_work / "query_results.json")
    q3_dc = [q for q in qres_dc["queries"] if q["query_type"] == "conflict_and_condition_audit"][0]
    assert q3_dc["answer_status"] == "undetermined_or_unreported", f"Expected downgrade when unlinked declared_conflicts has no evidence, got {q3_dc['answer_status']}"
    aud_dc = run_audit(dc_path, dc_work / "corpus_index.json", dc_work, query_results_path=dc_work / "query_results.json", require_queries=True)
    assert aud_dc["passed"], f"Unlinked declared_conflicts blew up strict audit: {aud_dc['errors']}"

    # Linked declared_conflicts extracts evidence -> conflicting_evidence AND passes strict audit!
    kg_dc["conflicts_and_uncertainties"] = [
        {"conflict_id": "linked_conf", "edge_ids": ["e_alpha_3"], "summary": "Linked performance condition contrast."}
    ]
    write_json(dc_path, kg_dc)
    run_default_suite(dc_path, dc_work)
    qres_dc2 = read_json(dc_work / "query_results.json")
    q3_dc2 = [q for q in qres_dc2["queries"] if q["query_type"] == "conflict_and_condition_audit"][0]
    assert q3_dc2["answer_status"] == "conflicting_evidence" and len(q3_dc2["supporting_evidence"]) >= 1
    aud_dc2 = run_audit(dc_path, dc_work / "corpus_index.json", dc_work, query_results_path=dc_work / "query_results.json", require_queries=True)
    assert aud_dc2["passed"], f"Linked declared_conflicts failed audit: {aud_dc2['errors']}"

    # 2b. MISSING_NON_MERGE_DECISION: tokenized guarded term (no M*N boilerplate), generic stopwords ignored,
    #     Condition loose overlap -> WARNING, Dataset_Cohort collision -> hard ERROR!
    kg_nm = copy.deepcopy(clean_kg)
    # Keep ONLY ONE non_merge_decision guarding "TiO2 catalyst" -> must guard all 4 TiO2 pairs!
    kg_nm["non_merge_decisions"] = [kg_nm["non_merge_decisions"][0]]
    # Rename conditions to share generic stopwords ("buffer", "days") AND loose token ("electrolyte")
    kg_nm["nodes"][6]["canonical_name"] = "365 nm UV in aqueous buffer after 7 days"
    kg_nm["nodes"][7]["canonical_name"] = "-0.9 V in KHCO3 buffer after 7 days"
    nm_path = tmp_root / "kg_nm.json"
    write_json(nm_path, kg_nm)
    aud_nm = run_audit(nm_path, dc_work / "corpus_index.json", dc_work)
    nm_errs = [e for e in aud_nm["errors"] if e["code"] == "MISSING_NON_MERGE_DECISION"]
    assert not nm_errs, f"Single TiO2 non_merge + generic stopwords caused false MISSING_NON_MERGE_DECISION: {nm_errs}"

    # Loose Condition single-word overlap ("alkaline") -> WARNING, not ERROR
    kg_nm["nodes"][6]["canonical_name"] = "365 nm UV in alkaline vapor"
    kg_nm["nodes"][7]["canonical_name"] = "-0.9 V in alkaline electrolyte"
    write_json(nm_path, kg_nm)
    aud_nm_cond = run_audit(nm_path, dc_work / "corpus_index.json", dc_work)
    assert not [e for e in aud_nm_cond["errors"] if e["code"] == "MISSING_NON_MERGE_DECISION"]
    assert any(w["code"] == "MISSING_NON_MERGE_DECISION" for w in aud_nm_cond["warnings"])

    # Unguarded Dataset_Cohort sharing "ImageNet" -> hard ERROR!
    kg_ds = copy.deepcopy(kg_nm)
    kg_ds["nodes"].extend([
        {
            "node_id": "ds_alpha",
            "canonical_name": "ImageNet-1K subset alpha",
            "entity_type": "Dataset_Cohort",
            "attribution": "author_direct",
            "evidence_refs": [{"source_id": "paper_alpha", "paragraph_id": "sec1-p1", "location_type": "jats_paragraph_id", "evidence_quote": "Nitrogen-doped TiO2 nanotubes"}],
        },
        {
            "node_id": "ds_beta",
            "canonical_name": "ImageNet-1K subset beta",
            "entity_type": "Dataset_Cohort",
            "attribution": "author_direct",
            "evidence_refs": [{"source_id": "paper_beta", "paragraph_id": "sec2-p1", "location_type": "jats_paragraph_id", "evidence_quote": "Copper-modified TiO2 nanoparticles"}],
        },
    ])
    write_json(nm_path, kg_ds)
    aud_ds = run_audit(nm_path, dc_work / "corpus_index.json", dc_work)
    assert any(e["code"] == "MISSING_NON_MERGE_DECISION" and "ds_alpha" in (e.get("target_id") or "") for e in aud_ds["errors"])

    # 2c. DUPLICATE_EDGE allows distinct quantitative_value or attribution; PDF marker negation/ranges; numeric traceability; formula & ellipsis
    kg_dup = copy.deepcopy(clean_kg)
    e_prior = copy.deepcopy(kg_dup["edges"][1])
    e_prior["edge_id"] = "e_alpha_2_prior"
    e_prior["attribution"] = "cited_prior_work"
    e_prior["quantitative_value"] = "39%"
    kg_dup["edges"].append(e_prior)
    dup_path = tmp_root / "kg_dup_ok.json"
    write_json(dup_path, kg_dup)
    aud_dup = run_audit(dup_path, dc_work / "corpus_index.json", dc_work)
    assert not [e for e in aud_dup["errors"] if e["code"] == "DUPLICATE_EDGE"]

    assert detect_fabricated_pdf_page_markers("no pdf_page=1 and never output page: 1") == []
    assert detect_fabricated_pdf_page_markers("See Reference 4, p. 1-5 for background.") == []
    assert detect_fabricated_pdf_page_markers("Extracted from 原PDF页 page: 1") != []

    assert "FECO = 82%" in normalize_formula_flat(r"FE_{CO} = 82\%")
    assert "1.5 × 10-3 M" in normalize_formula_flat(r"1.5 \times 10^{-3}\,\mathrm{M}")
    ok_ell, _ = quote_matches_paragraph("Copper-modified TiO2 ... FECO = 82%", "unrelated", xml_plain_text="Copper-modified TiO2 nanoparticles where FECO = 82% in solution.")
    assert ok_ell

    ok_sci, unm_sci, _ = verify_quantitative_value_traceability("1.0e-3 mol L-1", ["evaluated in 10^-3 mol L^-1 KHCO3"])
    assert ok_sci and not unm_sci
    ok_neg, unm_neg, _ = verify_quantitative_value_traceability("−0.9 V, 0.82", ["at -0.9 V with 0.823 efficiency"])
    assert ok_neg and not unm_neg
    ok_bad, unm_bad, _ = verify_quantitative_value_traceability("99.5%", ["achieved a CO Faradaic efficiency of 68%"])
    assert not ok_bad and "99.5%" in unm_bad

    # 2d. BFS shortest path, src == tgt no duplicate, gap_honesty no dangling edge, incoming <-[rel]- rendering,
    #     custom_spec all query types, --directed CLI passthrough, and incremental_update dedup / single-paper merge guard
    g = GraphIndex(clean_kg)
    p_self = query_paths(g, "meth_eis", "meth_eis")
    assert p_self["result_subgraph"]["node_ids"] == ["meth_eis"]
    p_cross = query_paths(g, "mat_ntio2_alpha", "mat_cutio2_beta")
    assert p_cross["paths"][0]["hop_count"] == 2
    # Directed path mat_ntio2_alpha -> mat_cutio2_beta has no directed path (both point into meth_eis/metric_fe_co)
    p_dir = query_paths(g, "mat_ntio2_alpha", "mat_cutio2_beta", directed=True)
    assert p_dir["answer_status"] == "undetermined_or_unreported"
    run_cli(["query", "--kg", str(dc_path), "--work-dir", str(dc_work), "--mode", "path", "--source", "mat_ntio2_alpha", "--target", "mat_cutio2_beta", "--directed"])

    md_out = render_queries_markdown({"executed_at_utc": "now", "total_queries_executed": 1, "queries": [p_cross]})
    assert "<-[uses]-" in md_out or "<-[measured_by]-" in md_out, f"Expected incoming edge arrow in markdown: {md_out}"
    gap_out = query_gap_honesty(g)
    if gap_out["result_subgraph"]["edge_ids"]:
        assert set(gap_out["result_subgraph"]["node_ids"]) >= {
            g.edges[eid]["source_node_id"] for eid in gap_out["result_subgraph"]["edge_ids"]
        }

    # custom_spec supporting cross_paper_compare, conflicts, and gap_honesty_check
    cspec_path = dc_work / "custom_queries.json"
    write_json(cspec_path, [
        {"query_id": "QC1", "query_type": "cross_paper_compare"},
        {"query_id": "QC2", "query_type": "conflicts"},
        {"query_id": "QC3", "query_type": "gap_honesty_check"},
    ])
    res_cs = run_default_suite(dc_path, dc_work, custom_spec_path=cspec_path)
    qids_cs = {q["query_id"] for q in res_cs["queries"]}
    assert {"QC1", "QC2", "QC3"}.issubset(qids_cs), f"custom_spec missed query types: {qids_cs}"

    # incremental_update: same-paper merge must NOT emit merge_decisions with <2 papers, and duplicate edges skipped
    from incremental_update import run_incremental_update
    same_paper_delta = {
        "papers": [],
        "nodes": [copy.deepcopy(clean_kg["nodes"][4])],  # meth_eis (override evidence to paper_alpha only)
        "edges": [copy.deepcopy(clean_kg["edges"][0])],  # exact duplicate of e_alpha_1
    }
    same_paper_delta["nodes"][0]["node_id"] = "dup_eis_alpha"
    same_paper_delta["nodes"][0]["evidence_refs"] = [clean_kg["nodes"][4]["evidence_refs"][0]]
    same_paper_delta["edges"][0]["edge_id"] = "e_alpha_1_dup"
    same_paper_delta["edges"][0]["target_node_id"] = "dup_eis_alpha"
    base_single = copy.deepcopy(clean_kg)
    base_single["nodes"] = [copy.deepcopy(clean_kg["nodes"][0]), copy.deepcopy(clean_kg["nodes"][4])]
    base_single["nodes"][1]["evidence_refs"] = [clean_kg["nodes"][4]["evidence_refs"][0]]
    base_single["nodes"][1]["cross_paper"] = False
    base_single["edges"] = [copy.deepcopy(clean_kg["edges"][0])]
    base_single["merge_decisions"] = []
    bs_path = dc_work / "base_single.json"
    sd_path = dc_work / "delta_single.json"
    su_path = dc_work / "upd_single.json"
    write_json(bs_path, base_single)
    write_json(sd_path, same_paper_delta)
    inc_single_log = run_incremental_update(bs_path, sd_path, su_path, dc_work)
    upd_single = read_json(su_path)
    assert len(upd_single["merge_decisions"]) == 0, f"Single-paper merge emitted illegal merge_decision: {upd_single['merge_decisions']}"
    assert len(upd_single["edges"]) == 1, f"Duplicate edge was not deduplicated: {upd_single['edges']}"
    assert "e_alpha_1_dup" in inc_single_log.get("skipped_duplicate_edges", [])
    print("[PASS] Regression 2: audit, query (declared_conflicts, non-merge precision, BFS, arrows, numeric traceability, custom_spec) & incremental dedup verified.")


def test_export_hardening_and_stale_audit(tmp_root: Path, base_work_dir: Path, clean_kg: Dict[str, Any]) -> None:
    """Regression suite 3: GraphML \\x0c control char sanitization, scaffold key stripping,
    nested subdir case.json discovery, and stale audit auto-rerun.
    """
    in_dir = tmp_root / "reg_exp_in"
    nested_dir = in_dir / "nested" / "sub"
    work_dir = tmp_root / "reg_exp_work"
    out_dir = tmp_root / "reg_exp_out"
    nested_dir.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy(base_work_dir / "corpus_index.json", work_dir / "corpus_index.json")
    shutil.copy(base_work_dir / "query_results.json", work_dir / "query_results.json")
    shutil.copy(base_work_dir / "query_results.md", work_dir / "query_results.md")

    write_json(
        nested_dir / "case.json",
        {
            "case_id": "NESTED-CASE-05",
            "output_contract": {
                "case_id": "NESTED-CASE-05",
                "nested_contract_token": "subdir-preserved-v3",
            },
        },
    )

    kg_ctrl = copy.deepcopy(clean_kg)
    kg_ctrl["case_id"] = "NESTED-CASE-05"
    kg_ctrl["nodes"][0]["notes"] = "Contains PDF form-feed \x0c control char and pipe | newline\nline2"
    kg_ctrl["edges"][0]["conditions"] = "365 nm UV \x0c test"
    kg_path = work_dir / "kg_draft.json"
    write_json(kg_path, kg_ctrl)

    # Run export WITHOUT pre-running audit -> must auto-run audit, strip scaffold, sanitize GraphML, resolve nested case.json!
    run_cli([
        "export", "--kg", str(kg_path), "--input-dir", str(in_dir),
        "--work-dir", str(work_dir), "--output-dir", str(out_dir), "--strict", "--no-preview",
    ], expect_code=0)

    gml_text = (out_dir / "knowledge_graph.graphml").read_text(encoding="utf-8")
    assert "\x0c" not in gml_text
    ET.fromstring(gml_text)

    exported_kg = read_json(out_dir / "knowledge_graph.json")
    for sk in ("controlled_vocabulary_reference", "alignment_review_queue", "planned_queries"):
        assert sk not in exported_kg, f"Draft scaffold key '{sk}' leaked into exported knowledge_graph.json!"
    assert "notes" not in (exported_kg.get("graph_metadata") or {}), "Template graph_metadata.notes leaked!"

    res = read_json(out_dir / "result.json")
    assert res["case_id"] == "NESTED-CASE-05"
    assert res["nested_contract_token"] == "subdir-preserved-v3"
    assert res["audit_summary"]["auto_rerun"] is True
    assert res["case_status"] == "completed"

    # Now tamper with kg_draft.json WITHOUT re-running audit -> stale kg_sha256 must force auto-rerun and fail --strict!
    kg_tampered = copy.deepcopy(kg_ctrl)
    kg_tampered["nodes"][2]["evidence_refs"][0]["evidence_quote"] = "Tampered fake quote after previous audit passed!"
    write_json(kg_path, kg_tampered)
    run_cli([
        "export", "--kg", str(kg_path), "--input-dir", str(in_dir),
        "--work-dir", str(work_dir), "--output-dir", str(out_dir), "--strict", "--no-preview",
    ], expect_code=1)
    res_stale = read_json(out_dir / "result.json")
    assert res_stale["audit_summary"]["auto_rerun"] is True
    assert res_stale["audit_summary"]["passed"] is False
    assert res_stale["verification"]["status"] == "fail"
    assert res_stale["case_status"] == "partial" and res_stale["status"] == "partial"
    print("[PASS] Regression 3: GraphML \\x0c sanitization, scaffold stripping, nested case.json, and stale audit auto-rerun verified.")


def test_two_tier_placeholder_gate_and_topic108(tmp_root: Path, base_work_dir: Path, clean_kg: Dict[str, Any]) -> None:
    """Regression suite 4: Two-tier placeholder leak gate (0 false positives on EN/ZH prose,
    100% detection of templates & nested TBD, --strict exits 1 / --allow-partial exits 0)
    plus Topic #108 decoupled states, verification ledger, and document_structure.
    """
    in_dir = tmp_root / "reg_t108_in"
    work_dir = tmp_root / "reg_t108_work"
    out_dir = tmp_root / "reg_t108_out"
    in_dir.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy(base_work_dir / "corpus_index.json", work_dir / "corpus_index.json")
    shutil.copy(base_work_dir / "query_results.json", work_dir / "query_results.json")
    shutil.copy(base_work_dir / "query_results.md", work_dir / "query_results.md")

    write_json(
        in_dir / "case.json",
        {
            "case_id": "TOPIC108-GATE-05",
            "output_contract": {
                "case_id": "TOPIC108-GATE-05",
                "fixed_eval_tag": "harbor-reading15-v3",
                "executive_summary": "Brief summary of findings",
                "nested_checks": {"primary": "verified", "secondary": "TBD"},
                "required_keys": ["zh_analysis", "preserved_prior_answer"],
            },
        },
    )
    (in_dir / "task.md").write_text("Topic 108 placeholder gate test.\n", encoding="utf-8")

    # Bootstrap must NEVER output completed and must decouple parse_status / case_status / missing_information
    run_cli(["bootstrap", "--input-dir", str(in_dir), "--work-dir", str(work_dir), "--output-dir", str(out_dir)])
    boot_res = read_json(out_dir / "result.json")
    assert boot_res["parse_status"] in ("ok", "partial")
    assert boot_res["case_status"] != "completed" and boot_res["status"] != "completed"
    assert isinstance(boot_res["missing_information"], list) and len(boot_res["missing_information"]) >= 1

    # Seed an existing real answer in result.json to ensure preserve_output_contract does NOT overwrite it!
    boot_res["preserved_prior_answer"] = "Previously verified conclusion preserved across export."
    write_json(out_dir / "result.json", boot_res)

    kg_path = work_dir / "kg_draft.json"
    kg_copy = copy.deepcopy(clean_kg)
    kg_copy["case_id"] = "TOPIC108-GATE-05"
    write_json(kg_path, kg_copy)

    # 4a. Export --strict WITHOUT filling placeholders -> MUST exit 1 and fail verification!
    run_cli([
        "export", "--kg", str(kg_path), "--input-dir", str(in_dir),
        "--work-dir", str(work_dir), "--output-dir", str(out_dir), "--strict", "--no-preview",
    ], expect_code=1)
    leak_res = read_json(out_dir / "result.json")
    assert leak_res["case_status"] == "partial" and leak_res["status"] == "partial"
    assert leak_res["verification"]["status"] == "fail"
    assert leak_res["verification"]["output_contract_integrity"]["status"] == "fail"
    assert leak_res["verification"]["placeholder_leak_gate"]["status"] == "fail"
    assert leak_res["audit_summary"]["passed"] is False
    leaked_fields = set(leak_res["verification"]["placeholder_leak_gate"]["leaked_fields"])
    assert "executive_summary" in leaked_fields, f"Missed unchanged template leak: {leaked_fields}"
    assert "nested_checks.secondary" in leaked_fields, f"Missed nested TBD leak: {leaked_fields}"
    assert "zh_analysis" in leaked_fields, f"Missed None/unfilled required_keys field: {leaked_fields}"
    assert leak_res["preserved_prior_answer"] == "Previously verified conclusion preserved across export."
    assert leak_res["fixed_eval_tag"] == "harbor-reading15-v3"

    # 4b. Export --allow-partial on the same leaked state -> MUST exit 0 honestly with status=partial!
    run_cli([
        "export", "--kg", str(kg_path), "--input-dir", str(in_dir),
        "--work-dir", str(work_dir), "--output-dir", str(out_dir), "--allow-partial", "--no-preview",
    ], expect_code=0)
    partial_res = read_json(out_dir / "result.json")
    assert partial_res["case_status"] == "partial" and partial_res["verification"]["status"] == "fail"

    # Also verify recursive any(...) catches nested "TBD" inside a list value supplied via --contract-answers!
    bad_list_answers_path = work_dir / "contract_answers_nested_tbd.json"
    write_json(
        bad_list_answers_path,
        {
            "executive_summary": "Summary of photocatalytic and electrocatalytic CO2 reduction results.",
            "nested_checks": {"primary": "verified", "secondary": "verified"},
            "zh_analysis": ["有效分析第一条", "TBD"],
        },
    )
    run_cli([
        "export", "--kg", str(kg_path), "--input-dir", str(in_dir),
        "--work-dir", str(work_dir), "--output-dir", str(out_dir),
        "--contract-answers", str(bad_list_answers_path), "--strict", "--no-preview",
    ], expect_code=1)
    list_leak_res = read_json(out_dir / "result.json")
    assert "zh_analysis" in list_leak_res["verification"]["placeholder_leak_gate"]["leaked_fields"]

    # 4c. Supply real EN & ZH prose via --contract-answers (including EN starting with "Summary of..."!) -> 0 false positives, exit 0!
    answers_path = work_dir / "contract_answers.json"
    write_json(
        answers_path,
        {
            "executive_summary": "Summary of photocatalytic and electrocatalytic CO2 reduction results: N-TiO2 achieved 68% FE while Cu-TiO2 achieved 82% FE.",
            "nested_checks": {"primary": "verified", "secondary": "verified"},
            "zh_analysis": "本文系统对比了两篇独立文献中的二氧化钛催化剂实验结果，严格保留了不同物理样品的非合并边界与实验条件差异。",
        },
    )
    run_cli([
        "export", "--kg", str(kg_path), "--input-dir", str(in_dir),
        "--work-dir", str(work_dir), "--output-dir", str(out_dir),
        "--contract-answers", str(answers_path), "--strict", "--no-preview",
    ], expect_code=0)
    ok_res = read_json(out_dir / "result.json")
    assert ok_res["parse_status"] == "ok"
    assert ok_res["case_status"] == "completed" and ok_res["status"] == "completed"
    assert ok_res["fixed_eval_tag"] == "harbor-reading15-v3"
    assert ok_res["preserved_prior_answer"] == "Previously verified conclusion preserved across export."
    assert ok_res["verification"]["status"] == "pass"
    assert ok_res["verification"]["output_contract_integrity"]["status"] == "pass"
    assert ok_res["verification"]["placeholder_leak_gate"]["status"] == "pass"
    assert ok_res["verification"]["numeric_traceability"]["status"] == "pass"
    assert ok_res["audit_summary"]["passed"] is True

    # Verify compact traceable document_structure
    ds = ok_res["document_structure"]
    assert ds["paper_count"] == 2 and ds["total_paragraphs"] >= 8
    for ps in ds["papers"]:
        assert ps["page_count"] is None, f"Non-PDF paper must have page_count=None: {ps}"
        assert ps["location_type"] == "jats_paragraph_id"
        assert len(ps["sections"]) >= 1
        assert ps["kg_counts"]["nodes"] >= 1 and ps["kg_counts"]["edges"] >= 1
    assert any(ps["xml_verified_paragraphs"] >= 1 for ps in ds["papers"])
    print("[PASS] Regression 4: two-tier placeholder leak gate (0 FP EN/ZH, nested TBD, --strict/--allow-partial) & Topic #108 states/verification/document_structure verified.")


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
        assert upd_log["conflicting_edges"][0]["existing_edge_id"] == "e_alpha_5", (
            f"Expected contradicts conflict to match incident edge e_alpha_5, got {upd_log['conflicting_edges'][0]}"
        )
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

        # 8. V3 Surgical Regression Tests
        test_ingestion_regressions(tmp)
        test_audit_query_and_incremental_regressions(tmp, work_dir, clean_kg)
        test_export_hardening_and_stale_audit(tmp, work_dir, clean_kg)
        test_two_tier_placeholder_gate_and_topic108(tmp, work_dir, clean_kg)

    # 9. Strict Harbor submission compliance check
    test_harbor_compliance()
    print("\nALL TESTS PASSED 100%!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
