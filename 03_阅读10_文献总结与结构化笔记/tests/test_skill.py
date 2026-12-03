#!/usr/bin/env python3
"""Comprehensive end-to-end test suite and Harbor compliance auditor for
Challenge 03: Literature Summarization and Structured Note-taking.

Tests:
1. Realistic 3-page 2-column scientific PDF synthesis (with running headers/footers,
   multi-level native headings, acronyms, figure/table captions, validity conditions,
   omitted code/DOI fields, and References) + full prepare pipeline.
2. Defect-injection test on verify_notes.py asserting 7 injected errors are ALL caught:
   - Missing native section
   - Fabricated paragraph_id
   - Wrong page number
   - Mismatched/fabricated verbatim quote
   - Hallucinated quantitative number (99.9%)
   - Duplicate acronym/synonym split (SSE vs Solid-State Electrolyte)
   - Blank reported field & not_reported field missing reason_if_unreported
3. Clean grounded notes verification (0 errors, 100% pass rates) + multi-format export
   (Markdown, JSON, JSONL, CSV, and Harbor result.json preserving ALL output_contract fields).
4. Edge cases: scanned/image-only PDF, AES-256 encrypted PDF, empty text, malformed JSON,
   HTML, DOCX, and illustrative Markdown example.
5. Strict Harbor compliance audit on submission/.
"""

from __future__ import annotations

import csv
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
from copy import deepcopy
from pathlib import Path
from typing import Any, Dict, List

CHALLENGE_DIR = Path(__file__).resolve().parent.parent
SUBMISSION_DIR = CHALLENGE_DIR / "submission"
WORKFLOW_SCRIPT = SUBMISSION_DIR / "scripts" / "notes_workflow.py"


def run_cli(args: List[str], expect_rc: int = 0) -> Dict[str, Any]:
    """Run notes_workflow.py as a clean subprocess without writing .pyc files."""
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONUTF8"] = "1"
    cmd = [sys.executable, "-B", str(WORKFLOW_SCRIPT)] + args
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", env=env)
    if proc.returncode != expect_rc:
        raise AssertionError(
            f"CLI exited with {proc.returncode} (expected {expect_rc}).\n"
            f"CMD: {' '.join(cmd)}\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
        )
    return json.loads(proc.stdout)


def create_two_column_scientific_pdf(pdf_path: Path) -> None:
    """Synthesize a realistic 3-page 2-column scientific PDF using pymupdf."""
    import pymupdf  # type: ignore

    doc = pymupdf.open()
    W, H = 595.0, 842.0
    left_x0, left_x1 = 42.0, 285.0
    right_x0, right_x1 = 310.0, 553.0

    def _put(page: Any, rect: Any, text: str, **kwargs: Any) -> None:
        rc = page.insert_textbox(rect, text, **kwargs)
        assert rc >= 0, f"PDF test fixture textbox overflow ({rc:.2f}) for text: {text[:60]!r}"

    def _add_hf(page: Any, page_num: int) -> None:
        _put(
            page,
            pymupdf.Rect(42, 18, W - 42, 42),
            "Journal of Solid-State Ionics — Preprint 2025",
            fontsize=8.5,
            fontname="helv",
        )
        _put(
            page,
            pymupdf.Rect(42, H - 42, W - 42, H - 18),
            f"Page {page_num}",
            fontsize=8.5,
            fontname="helv",
            align=1,
        )

    # ---- Page 1: Full-width Title/Authors/Abstract + 2-column body ----
    p1 = doc.new_page(width=W, height=H)
    _add_hf(p1, 1)
    _put(
        p1,
        pymupdf.Rect(42, 58, W - 42, 112),
        "Bromide-Stabilized Sulfide Solid-State Electrolyte Membranes for Room-Temperature Lithium Metal Batteries",
        fontsize=14.5,
        fontname="hebo",
    )
    _put(
        p1,
        pymupdf.Rect(42, 114, W - 42, 138),
        "Alice Lin, Bo Wang, Carol Chen — Department of Materials Science, 2025",
        fontsize=10.0,
        fontname="helv",
    )
    _put(
        p1,
        pymupdf.Rect(42, 144, W - 42, 170),
        "Abstract",
        fontsize=12.0,
        fontname="hebo",
    )
    _put(
        p1,
        pymupdf.Rect(42, 172, W - 42, 260),
        "Replacing flammable liquid organic electrolytes with an inorganic Solid-State Electrolyte (SSE) improves safety in lithium metal batteries, "
        "yet interfacial resistance and moisture sensitivity remain key barriers. Here we synthesize a bromide-doped Li6PS5Cl0.8Br0.2 membrane "
        "cold-pressed at 380 MPa. Measured at 25 C under dry Ar atmosphere (H2O < 0.5 ppm) and 50 MPa stack pressure, the membrane reaches "
        "an ionic conductivity of 4.8 mS cm-1 and sustains 400 full-cell cycles with 92.4% capacity retention.",
        fontsize=9.5,
        fontname="helv",
    )

    # Page 1 Left column: 1 Introduction
    _put(p1, pymupdf.Rect(left_x0, 274, left_x1, 300), "1 Introduction", fontsize=12.0, fontname="hebo")
    _put(
        p1,
        pymupdf.Rect(left_x0, 304, left_x1, 480),
        "Conventional liquid carbonate electrolytes suffer from thermal runaway in high-energy lithium metal cells. "
        "Argyrodite sulfide Solid-State Electrolyte (SSE) membranes exhibit fast lithium transport, making them strong candidates for next-generation cells. "
        "However, chemical instability at the lithium metal interface triggers dendrite growth and rapid impedance rise during cycling.",
        fontsize=9.5,
        fontname="helv",
    )
    _put(
        p1,
        pymupdf.Rect(left_x0, 492, left_x1, 690),
        "Prior baseline studies on unmodified Li6PS5Cl achieved ionic conductivity near 2.1 mS cm-1 at 25 C and failed by short-circuiting "
        "within 120 symmetric-cell cycles at 1.0 mA cm-2. Whether controlled bromide substitution can simultaneously lower the activation barrier "
        "and suppress interfacial voiding under room-temperature cycling remains unresolved.",
        fontsize=9.5,
        fontname="helv",
    )

    # Page 1 Right column: 2 Experimental Design & 2.1 Materials and Apparatus
    _put(p1, pymupdf.Rect(right_x0, 274, right_x1, 300), "2 Experimental Design", fontsize=12.0, fontname="hebo")
    _put(
        p1,
        pymupdf.Rect(right_x0, 304, right_x1, 405),
        "To isolate the effect of halide substitution, we compared Li6PS5Cl0.8Br0.2 directly against unmodified Li6PS5Cl synthesized under identical "
        "inert-atmosphere protocols and tested across n = 6 replicate cells per condition.",
        fontsize=9.5,
        fontname="helv",
    )
    _put(
        p1,
        pymupdf.Rect(right_x0, 415, right_x1, 441),
        "2.1 Materials and Apparatus",
        fontsize=11.0,
        fontname="hebo",
    )
    _put(
        p1,
        pymupdf.Rect(right_x0, 445, right_x1, 680),
        "Stoichiometric Li2S, P2S5, LiCl, and LiBr precursors were planetary ball-milled at 500 rpm for 12 h inside a dry Ar glovebox "
        "(O2 < 0.1 ppm, H2O < 0.5 ppm) and annealed at 520 C for 6 h. Dense electrolyte pellets (10 mm diameter, 650 um thickness) were "
        "fabricated by uniaxial cold-pressing at 380 MPa for 5 min.",
        fontsize=9.5,
        fontname="helv",
    )

    # ---- Page 2: 2-column body (2.2 Electrochemical Testing + 3 Results and Discussion) ----
    p2 = doc.new_page(width=W, height=H)
    _add_hf(p2, 2)
    _put(
        p2,
        pymupdf.Rect(left_x0, 75, left_x1, 101),
        "2.2 Electrochemical Testing",
        fontsize=11.0,
        fontname="hebo",
    )
    _put(
        p2,
        pymupdf.Rect(left_x0, 106, left_x1, 320),
        "Bulk ionic conductivity was measured via Electrochemical Impedance Spectroscopy (EIS) over 1 MHz to 1 Hz between 25 C and 60 C "
        "under controlled 50 MPa external stack pressure. Full cells paired LiNi0.8Mn0.1Co0.1O2 (NMC811) cathodes at 12 mg cm-2 loading "
        "with 50 um lithium metal anodes cycled from 2.8 to 4.3 V at 0.5 C.",
        fontsize=9.5,
        fontname="helv",
    )
    _put(
        p2,
        pymupdf.Rect(left_x0, 335, left_x1, 425),
        "Fig. 1: Arrhenius ionic conductivity plots for Li6PS5Cl0.8Br0.2 and baseline Li6PS5Cl recorded from 25 C to 60 C under dry Ar and 50 MPa stack pressure.",
        fontsize=9.0,
        fontname="helv",
    )

    _put(
        p2,
        pymupdf.Rect(right_x0, 75, right_x1, 101),
        "3 Results and Discussion",
        fontsize=12.0,
        fontname="hebo",
    )
    _put(
        p2,
        pymupdf.Rect(right_x0, 106, right_x1, 290),
        "As shown in Fig. 1 and Table 1, Li6PS5Cl0.8Br0.2 achieved an ionic conductivity of 4.8 +/- 0.2 mS cm-1 at 25 C under dry Ar atmosphere "
        "and 50 MPa stack pressure, outperforming the unmodified Li6PS5Cl baseline (2.1 +/- 0.1 mS cm-1). Corresponding activation energy "
        "decreased from 0.34 eV to 0.25 eV.",
        fontsize=9.5,
        fontname="helv",
    )
    _put(
        p2,
        pymupdf.Rect(right_x0, 300, right_x1, 405),
        "Table 1: Electrochemical metrics at 25 C under dry Ar and 50 MPa stack pressure (n = 6). Baseline Li6PS5Cl: 2.1 mS cm-1, 0.34 eV, 120 cycles. "
        "Li6PS5Cl0.8Br0.2: 4.8 mS cm-1, 0.25 eV, 400 cycles, 92.4% capacity retention.",
        fontsize=9.0,
        fontname="helv",
    )
    _put(
        p2,
        pymupdf.Rect(right_x0, 418, right_x1, 625),
        "In NMC811||Li full cells cycled at 25 C and 0.5 C under 50 MPa stack pressure, Li6PS5Cl0.8Br0.2 retained 92.4% of its initial "
        "194 mAh g-1 discharge capacity over 400 cycles. Conversely, reducing stack pressure to 5 MPa degraded cycle life sharply to 65 cycles "
        "due to contact loss and interfacial lithium voids.",
        fontsize=9.5,
        fontname="helv",
    )

    # ---- Page 3: 4 Limitations and Conclusion + References ----
    p3 = doc.new_page(width=W, height=H)
    _add_hf(p3, 3)
    _put(
        p3,
        pymupdf.Rect(left_x0, 75, left_x1, 101),
        "4 Limitations and Conclusion",
        fontsize=12.0,
        fontname="hebo",
    )
    _put(
        p3,
        pymupdf.Rect(left_x0, 106, left_x1, 315),
        "Two engineering limitations constrain immediate commercialization. First, exposure to ambient air exceeding 15% relative humidity "
        "triggers rapid H2S generation and drops ionic conductivity below 0.7 mS cm-1 within 30 min. Second, maintaining 50 MPa stack pressure "
        "exceeds practical pouch-cell packaging targets below 2 MPa.",
        fontsize=9.5,
        fontname="helv",
    )
    _put(
        p3,
        pymupdf.Rect(left_x0, 326, left_x1, 480),
        "In conclusion, partial bromide substitution in Li6PS5Cl0.8Br0.2 more than doubles room-temperature ionic conductivity and extends "
        "NMC811||Li full-cell life to 400 cycles strictly under dry Ar and 50 MPa stack pressure.",
        fontsize=9.5,
        fontname="helv",
    )

    _put(
        p3,
        pymupdf.Rect(right_x0, 75, right_x1, 101),
        "References",
        fontsize=12.0,
        fontname="hebo",
    )
    _put(
        p3,
        pymupdf.Rect(right_x0, 106, right_x1, 320),
        "[1] K. Takada, Progress and prospective of solid-state lithium batteries, Acta Materialia 61 (2013) 759-770.\n\n"
        "[2] J. Janek, W. G. Zeier, A solid future for battery development, Nature Energy 1 (2016) 16141.\n\n"
        "[3] P. Adeli et al., Boosting solid-state diffusivity in lithium argyrodites, Angew. Chem. 58 (2019) 8681.",
        fontsize=9.0,
        fontname="helv",
    )

    doc.save(str(pdf_path))
    doc.close()


def create_scanned_image_pdf(pdf_path: Path) -> None:
    """Create a 2-page PDF containing only raster images and zero text layer."""
    import pymupdf  # type: ignore
    from PIL import Image, ImageDraw  # type: ignore

    doc = pymupdf.open()
    for pno in (1, 2):
        img = Image.new("RGB", (600, 800), color=(255, 255, 255))
        draw = ImageDraw.Draw(img)
        draw.rectangle([40, 40, 560, 120], outline=(0, 0, 0), width=2)
        draw.text((60, 70), f"SCANNED PAGE {pno} (RASTER ONLY)", fill=(0, 0, 0))
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        page = doc.new_page(width=595, height=842)
        page.insert_image(pymupdf.Rect(0, 0, 595, 842), stream=buf.getvalue())
    doc.save(str(pdf_path))
    doc.close()


def create_encrypted_pdf(pdf_path: Path) -> None:
    """Create an AES-256 password-locked PDF."""
    import pymupdf  # type: ignore

    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_textbox(pymupdf.Rect(50, 50, 500, 150), "Confidential locked manuscript.", fontsize=12)
    doc.save(
        str(pdf_path),
        encryption=pymupdf.PDF_ENCRYPT_AES_256,
        user_pw="locked123",
        owner_pw="owner456",
    )
    doc.close()


def find_para(paper_index: Dict[str, Any], substring: str) -> Dict[str, Any]:
    """Locate indexed paragraph containing exact substring."""
    sub_low = substring.lower()
    for p in paper_index["paragraphs"]:
        if sub_low in p["text"].lower():
            return p
    raise AssertionError(f"Could not find paragraph containing: {substring!r}")


def make_anchor(para: Dict[str, Any], quote: str, figure_id: str | None = None, table_id: str | None = None) -> Dict[str, Any]:
    return {
        "doc_id": para["doc_id"],
        "section_id": para["section_id"],
        "page": para["page"],
        "paragraph_id": para["paragraph_id"],
        "figure_id": figure_id,
        "table_id": table_id,
        "equation_id": None,
        "evidence_quote": quote,
    }


def build_clean_notes(paper_index: Dict[str, Any], scaffold: Dict[str, Any]) -> Dict[str, Any]:
    """Populate scaffold with strictly grounded notes referencing real indexed paragraphs."""
    notes = json.loads(json.dumps(scaffold, ensure_ascii=False))

    p_title = find_para(paper_index, "Bromide-Stabilized Sulfide Solid-State Electrolyte")
    p_auth = find_para(paper_index, "Alice Lin, Bo Wang, Carol Chen")
    p_abs = find_para(paper_index, "Replacing flammable liquid organic electrolytes")
    p_intro1 = find_para(paper_index, "Conventional liquid carbonate electrolytes suffer")
    p_intro2 = find_para(paper_index, "Prior baseline studies on unmodified Li6PS5Cl")
    p_exp = find_para(paper_index, "To isolate the effect of halide substitution")
    p_mat = find_para(paper_index, "Stoichiometric Li2S, P2S5, LiCl, and LiBr")
    p_eis = find_para(paper_index, "Electrochemical Impedance Spectroscopy (EIS)")
    p_fig1 = find_para(paper_index, "Fig. 1: Arrhenius ionic conductivity plots")
    p_res1 = find_para(paper_index, "As shown in Fig. 1 and Table 1")
    p_tab1 = find_para(paper_index, "Table 1: Electrochemical metrics at 25 C")
    p_res2 = find_para(paper_index, "In NMC811||Li full cells cycled at 25 C")
    p_lim = find_para(paper_index, "Two engineering limitations constrain immediate commercialization")
    p_conc = find_para(paper_index, "In conclusion, partial bromide substitution")

    notes["metadata"]["tags"] = ["solid-state-electrolyte", "lithium-metal-battery", "argyrodite"]
    notes["metadata"]["domains"] = ["materials-science", "electrochemistry"]

    pc = notes["paper_card"]

    def _set_card(
        key: str,
        val: str,
        anchors: List[Dict[str, Any]],
        rstat: str = "reported",
        reason: str = "",
        vmode: str = "machine_checkable",
    ) -> None:
        pc[key]["value"] = val
        pc[key]["reporting_status"] = rstat
        pc[key]["reason_if_unreported"] = reason
        pc[key]["verification_mode"] = vmode
        pc[key]["anchors"] = anchors

    _set_card("title", "Bromide-Stabilized Sulfide Solid-State Electrolyte Membranes for Room-Temperature Lithium Metal Batteries", [make_anchor(p_title, "Bromide-Stabilized Sulfide Solid-State Electrolyte Membranes for Room-Temperature Lithium Metal Batteries")])
    _set_card("authors", "Alice Lin, Bo Wang, Carol Chen (Department of Materials Science)", [make_anchor(p_auth, "Alice Lin, Bo Wang, Carol Chen — Department of Materials Science, 2025")])
    _set_card("year", "2025", [make_anchor(p_auth, "Department of Materials Science, 2025")])
    _set_card("venue_or_source", "not_reported", [], rstat="not_reported", reason="Checked front matter and References (pp. 1-3); main body contains no formal venue/journal citation (only stripped running header).")
    _set_card("doi_or_identifier", "not_reported", [], rstat="not_reported", reason="Checked pp. 1-3 including front matter and References; no DOI or preprint identifier printed.")
    _set_card("domain_and_study_type", "Materials science / electrochemistry; experimental synthesis and electrochemical characterization study.", [make_anchor(p_exp, "compared Li6PS5Cl0.8Br0.2 directly against unmodified Li6PS5Cl")], vmode="human_review_required")
    _set_card("research_problem_and_gap", "Liquid carbonates pose thermal runaway hazards, while baseline sulfide Li6PS5Cl suffers low room-temperature conductivity (2.1 mS cm-1) and short-circuiting within 120 cycles.", [make_anchor(p_intro1, "Conventional liquid carbonate electrolytes suffer from thermal runaway"), make_anchor(p_intro2, "failed by short-circuiting within 120 symmetric-cell cycles")], vmode="human_review_required")
    _set_card("research_questions_or_hypotheses", "Test whether controlled bromide substitution in Li6PS5Cl lowers activation energy and suppresses interfacial voiding under room-temperature cycling.", [make_anchor(p_intro2, "Whether controlled bromide substitution can simultaneously lower the activation barrier and suppress interfacial voiding")], vmode="human_review_required")
    _set_card("datasets_materials_and_samples", "Li6PS5Cl0.8Br0.2 vs Li6PS5Cl pellets (10 mm diameter, 650 um thickness, n = 6 cells/condition); NMC811 cathodes (12 mg cm-2) paired with 50 um Li anodes.", [make_anchor(p_exp, "tested across n = 6 replicate cells per condition"), make_anchor(p_mat, "10 mm diameter, 650 um thickness"), make_anchor(p_eis, "NMC811) cathodes at 12 mg cm-2 loading with 50 um lithium metal anodes")])
    _set_card("methods_and_experimental_setup", "Ball-milling at 500 rpm for 12 h in dry Ar (O2 < 0.1 ppm, H2O < 0.5 ppm), annealing at 520 C for 6 h, cold-pressing at 380 MPa for 5 min; EIS 1 MHz to 1 Hz (25-60 C, 50 MPa stack pressure); full-cell cycling 2.8-4.3 V at 0.5 C.", [make_anchor(p_mat, "ball-milled at 500 rpm for 12 h inside a dry Ar glovebox (O2 < 0.1 ppm, H2O < 0.5 ppm) and annealed at 520 C for 6 h"), make_anchor(p_mat, "uniaxial cold-pressing at 380 MPa for 5 min"), make_anchor(p_eis, "1 MHz to 1 Hz between 25 C and 60 C under controlled 50 MPa external stack pressure"), make_anchor(p_eis, "cycled from 2.8 to 4.3 V at 0.5 C")])
    _set_card("baselines_and_evaluation_metrics", "Baseline: unmodified Li6PS5Cl synthesized identically. Metrics: ionic conductivity (mS cm-1), activation energy (eV), symmetric/full-cell cycle life, capacity retention (%).", [make_anchor(p_exp, "compared Li6PS5Cl0.8Br0.2 directly against unmodified Li6PS5Cl"), make_anchor(p_tab1, "Baseline Li6PS5Cl: 2.1 mS cm-1, 0.34 eV, 120 cycles", table_id="Table 1")])
    _set_card("key_quantitative_findings", "Ionic conductivity reached 4.8 +/- 0.2 mS cm-1 vs baseline 2.1 +/- 0.1 mS cm-1; activation energy dropped from 0.34 eV to 0.25 eV; full cells retained 92.4% of 194 mAh g-1 after 400 cycles (dropping to 65 cycles at 5 MPa).", [make_anchor(p_res1, "ionic conductivity of 4.8 +/- 0.2 mS cm-1 at 25 C under dry Ar atmosphere and 50 MPa stack pressure, outperforming the unmodified Li6PS5Cl baseline (2.1 +/- 0.1 mS cm-1)", figure_id="Fig. 1", table_id="Table 1"), make_anchor(p_res1, "activation energy decreased from 0.34 eV to 0.25 eV"), make_anchor(p_res2, "retained 92.4% of its initial 194 mAh g-1 discharge capacity over 400 cycles"), make_anchor(p_res2, "reducing stack pressure to 5 MPa degraded cycle life sharply to 65 cycles")])
    _set_card("enabling_premises_and_conditions", "Results hold strictly at 25 C under dry Ar atmosphere (H2O < 0.5 ppm), 380 MPa cold-pressing, and 50 MPa external stack pressure.", [make_anchor(p_abs, "Measured at 25 C under dry Ar atmosphere (H2O < 0.5 ppm) and 50 MPa stack pressure"), make_anchor(p_mat, "cold-pressing at 380 MPa for 5 min")], vmode="human_review_required")
    _set_card("main_conclusions", "Bromide-substituted Li6PS5Cl0.8Br0.2 more than doubles room-temperature ionic conductivity and reaches 400 cycles strictly under dry Ar and 50 MPa stack pressure.", [make_anchor(p_conc, "more than doubles room-temperature ionic conductivity and extends NMC811||Li full-cell life to 400 cycles strictly under dry Ar and 50 MPa stack pressure")], vmode="human_review_required")
    _set_card("author_stated_limitations", "Ambient air > 15% RH causes H2S release and drops conductivity below 0.7 mS cm-1 within 30 min; required 50 MPa stack pressure exceeds commercial pouch-cell targets (< 2 MPa).", [make_anchor(p_lim, "ambient air exceeding 15% relative humidity triggers rapid H2S generation and drops ionic conductivity below 0.7 mS cm-1 within 30 min"), make_anchor(p_lim, "maintaining 50 MPa stack pressure exceeds practical pouch-cell packaging targets below 2 MPa")])
    _set_card("unreported_or_implicit_limitations", "No statistical significance test (p-value) or cell-to-cell cycling variance reported for the 400-cycle retention metric; long-term calendar aging not evaluated.", [make_anchor(p_res2, "retained 92.4% of its initial 194 mAh g-1 discharge capacity over 400 cycles")], vmode="human_review_required")
    _set_card("code_and_data_availability", "not_reported", [], rstat="not_reported", reason="Searched all sections (Abstract through References, pp. 1-3); no code repository or raw dataset link is provided.")
    _set_card("applicability_and_generalization_boundaries", "Applicable to inert-atmosphere laboratory pressurized cells (50 MPa, 25-60 C); not directly transferable to ambient-humidity assembly or < 2 MPa commercial pouch cells.", [make_anchor(p_lim, "exceeds practical pouch-cell packaging targets below 2 MPa"), make_anchor(p_res2, "reducing stack pressure to 5 MPa degraded cycle life sharply to 65 cycles")], vmode="human_review_required")

    # Fill every pre-seeded native section summary
    sec_payloads = {
        "abstract": (
            "Summarize motivation, halide-doping method, headline room-temperature results, and premises.",
            "Introduces Li6PS5Cl0.8Br0.2 cold-pressed at 380 MPa as an inorganic SSE.",
            "4.8 mS cm-1 at 25 C under dry Ar and 50 MPa; 400 cycles with 92.4% capacity retention.",
            "Opening section after title/authors.",
            "Leads into safety/baseline motivation in 1 Introduction.",
            "Strictly conditioned on 25 C, dry Ar (H2O < 0.5 ppm), and 50 MPa stack pressure.",
            [make_anchor(p_abs, "reaches an ionic conductivity of 4.8 mS cm-1 and sustains 400 full-cell cycles with 92.4% capacity retention")],
        ),
        "1 introduction": (
            "Motivate replacing flammable liquid electrolytes and frame baseline sulfide bottlenecks.",
            "Contrasts liquid carbonate safety risks against unmodified Li6PS5Cl interface instability and asks if Br doping improves both bulk transport and interface stability.",
            "Baseline unmodified Li6PS5Cl: 2.1 mS cm-1 at 25 C, short-circuit within 120 cycles at 1.0 mA cm-2.",
            "Expands the problem summary from Abstract.",
            "Sets the hypothesis tested in 2 Experimental Design.",
            "Prior baseline benchmarks measured at 25 C and 1.0 mA cm-2.",
            [make_anchor(p_intro1, "Argyrodite sulfide Solid-State Electrolyte (SSE) membranes exhibit fast lithium transport"), make_anchor(p_intro2, "achieved ionic conductivity near 2.1 mS cm-1 at 25 C and failed by short-circuiting within 120 symmetric-cell cycles at 1.0 mA cm-2")],
        ),
        "2 experimental design": (
            "Establish controlled head-to-head comparison structure.",
            "Pairs Li6PS5Cl0.8Br0.2 directly with unmodified Li6PS5Cl under identical inert protocols across n = 6 replicate cells.",
            "n = 6 replicate cells per condition.",
            "Operationalizes the research hypothesis from 1 Introduction.",
            "Details synthesis in 2.1 Materials and Apparatus.",
            "Identical inert-atmosphere synthesis control required for fair baseline comparison.",
            [make_anchor(p_exp, "compared Li6PS5Cl0.8Br0.2 directly against unmodified Li6PS5Cl synthesized under identical inert-atmosphere protocols and tested across n = 6 replicate cells per condition")],
        ),
        "2.1 materials and apparatus": (
            "Specify precursor synthesis and pellet fabrication parameters.",
            "Planetary ball-milling (500 rpm, 12 h) in dry Ar glovebox, annealing (520 C, 6 h), and uniaxial cold-pressing (380 MPa, 5 min).",
            "Pellets: 10 mm diameter, 650 um thickness, cold-pressed at 380 MPa.",
            "Specifies materials for the comparison introduced in 2 Experimental Design.",
            "Provides fabricated pellets evaluated in 2.2 Electrochemical Testing.",
            "Requires glovebox O2 < 0.1 ppm and H2O < 0.5 ppm.",
            [make_anchor(p_mat, "planetary ball-milled at 500 rpm for 12 h inside a dry Ar glovebox (O2 < 0.1 ppm, H2O < 0.5 ppm) and annealed at 520 C for 6 h"), make_anchor(p_mat, "10 mm diameter, 650 um thickness) were fabricated by uniaxial cold-pressing at 380 MPa for 5 min")],
        ),
        "2.2 electrochemical testing": (
            "Define impedance spectroscopy and full-cell cycling protocols.",
            "EIS across 1 MHz to 1 Hz (25-60 C, 50 MPa); NMC811 (12 mg cm-2) vs 50 um Li cycled 2.8-4.3 V at 0.5 C.",
            "Captures protocol parameters and Arrhenius plot context (Fig. 1).",
            "Follows pellet fabrication in 2.1 Materials and Apparatus.",
            "Generates quantitative metrics analyzed in 3 Results and Discussion.",
            "Requires 50 MPa external stack pressure during EIS and cycling.",
            [make_anchor(p_eis, "Electrochemical Impedance Spectroscopy (EIS) over 1 MHz to 1 Hz between 25 C and 60 C under controlled 50 MPa external stack pressure"), make_anchor(p_fig1, "Fig. 1: Arrhenius ionic conductivity plots for Li6PS5Cl0.8Br0.2", figure_id="Fig. 1")],
        ),
        "3 results and discussion": (
            "Present comparative conductivity, activation energy, cycling retention, and low-pressure sensitivity.",
            "Compares Li6PS5Cl0.8Br0.2 against Li6PS5Cl via EIS Arrhenius analysis and NMC811||Li cycling, plus stack-pressure sensitivity test at 5 MPa.",
            "4.8 +/- 0.2 vs 2.1 +/- 0.1 mS cm-1; 0.25 vs 0.34 eV; 92.4% of 194 mAh g-1 after 400 cycles at 50 MPa; 65 cycles at 5 MPa.",
            "Reports empirical results from protocols defined in Section 2.",
            "Feeds failure boundaries into 4 Limitations and Conclusion.",
            "Degrades sharply from 400 cycles to 65 cycles when stack pressure drops from 50 MPa to 5 MPa.",
            [make_anchor(p_res1, "4.8 +/- 0.2 mS cm-1 at 25 C under dry Ar atmosphere and 50 MPa stack pressure", figure_id="Fig. 1", table_id="Table 1"), make_anchor(p_res1, "activation energy decreased from 0.34 eV to 0.25 eV"), make_anchor(p_res2, "retained 92.4% of its initial 194 mAh g-1 discharge capacity over 400 cycles"), make_anchor(p_res2, "reducing stack pressure to 5 MPa degraded cycle life sharply to 65 cycles")],
        ),
        "4 limitations and conclusion": (
            "State commercialization barriers and synthesize bounded conclusions.",
            "Identifies ambient-humidity H2S degradation and high stack-pressure requirement before concluding on bromide-doping gains.",
            "> 15% RH drops conductivity below 0.7 mS cm-1 within 30 min; 50 MPa exceeds < 2 MPa commercial target; 400 cycles achieved under 50 MPa dry Ar.",
            "Translates sensitivity and performance data from 3 Results and Discussion into practical boundaries.",
            "Closing section prior to References.",
            "Valid only under dry Ar and 50 MPa stack pressure; fails under humid air (> 15% RH) or low pressure.",
            [make_anchor(p_lim, "ambient air exceeding 15% relative humidity triggers rapid H2S generation and drops ionic conductivity below 0.7 mS cm-1 within 30 min"), make_anchor(p_lim, "maintaining 50 MPa stack pressure exceeds practical pouch-cell packaging targets below 2 MPa"), make_anchor(p_conc, "extends NMC811||Li full-cell life to 400 cycles strictly under dry Ar and 50 MPa stack pressure")],
        ),
    }

    for ns in notes["section_summaries"]:
        key = ns["raw_heading"].strip().lower()
        assert key in sec_payloads, f"Unexpected section heading in scaffold: {ns['raw_heading']!r}"
        purp, arg, ev, tfp, ttn, cav, ancs = sec_payloads[key]
        ns["purpose"] = purp
        ns["core_argument_and_methods"] = arg
        ns["key_evidence_and_results"] = ev
        ns["transition_from_previous"] = tfp
        ns["transition_to_next"] = ttn
        ns["conditions_and_caveats"] = cav
        ns["verification_mode"] = "machine_checkable"
        ns["anchors"] = ancs

    notes["condition_boundaries"] = [
        {
            "boundary_id": "cb_01",
            "claim_ref": "Room-temperature ionic conductivity (4.8 mS cm-1)",
            "finding_statement": "Li6PS5Cl0.8Br0.2 reaches 4.8 +/- 0.2 mS cm-1 ionic conductivity (vs 2.1 +/- 0.1 mS cm-1 baseline).",
            "condition_type": "environmental_regime",
            "enabling_conditions": "Measured at 25 C under dry Ar atmosphere (H2O < 0.5 ppm) and 50 MPa stack pressure on 380 MPa cold-pressed pellets.",
            "failure_or_exclusion_regime": "Exposure to ambient air > 15% relative humidity triggers H2S release and drops conductivity below 0.7 mS cm-1 within 30 min.",
            "reporting_status": "reported",
            "reason_if_unreported": "",
            "verification_mode": "machine_checkable",
            "anchors": [
                make_anchor(p_res1, "4.8 +/- 0.2 mS cm-1 at 25 C under dry Ar atmosphere and 50 MPa stack pressure, outperforming the unmodified Li6PS5Cl baseline (2.1 +/- 0.1 mS cm-1)"),
                make_anchor(p_abs, "cold-pressed at 380 MPa. Measured at 25 C under dry Ar atmosphere (H2O < 0.5 ppm)"),
                make_anchor(p_lim, "exceeding 15% relative humidity triggers rapid H2S generation and drops ionic conductivity below 0.7 mS cm-1 within 30 min"),
            ],
        },
        {
            "boundary_id": "cb_02",
            "claim_ref": "Full-cell cycling longevity (400 cycles, 92.4% retention)",
            "finding_statement": "NMC811||Li full cells retain 92.4% of 194 mAh g-1 after 400 cycles.",
            "condition_type": "experimental_setup",
            "enabling_conditions": "Cycled at 25 C and 0.5 C (2.8-4.3 V) under 50 MPa stack pressure with 12 mg cm-2 NMC811 and 50 um Li.",
            "failure_or_exclusion_regime": "Lowering stack pressure to 5 MPa degrades stable cycling to 65 cycles due to contact loss and lithium voids.",
            "reporting_status": "reported",
            "reason_if_unreported": "",
            "verification_mode": "machine_checkable",
            "anchors": [
                make_anchor(p_res2, "cycled at 25 C and 0.5 C under 50 MPa stack pressure, Li6PS5Cl0.8Br0.2 retained 92.4% of its initial 194 mAh g-1 discharge capacity over 400 cycles"),
                make_anchor(p_res2, "reducing stack pressure to 5 MPa degraded cycle life sharply to 65 cycles"),
                make_anchor(p_eis, "12 mg cm-2 loading with 50 um lithium metal anodes cycled from 2.8 to 4.3 V at 0.5 C"),
            ],
        },
    ]

    # Properly merged canonical knowledge items (SSE merged into Solid-State Electrolyte!)
    notes["knowledge_items"] = [
        {
            "item_id": "ki_01",
            "item_type": "material",
            "canonical_term": "Solid-State Electrolyte",
            "aliases": ["SSE", "Li6PS5Cl0.8Br0.2", "argyrodite sulfide electrolyte"],
            "summary": "Inorganic argyrodite sulfide solid-state electrolyte class; bromide-doped Li6PS5Cl0.8Br0.2 doubles room-temperature ionic conductivity over unmodified Li6PS5Cl.",
            "quantitative_values": "4.8 +/- 0.2 mS cm-1; activation energy 0.25 eV (vs 2.1 +/- 0.1 mS cm-1 and 0.34 eV baseline).",
            "conditions_of_validity": "25 C, dry Ar atmosphere (H2O < 0.5 ppm), 50 MPa stack pressure.",
            "related_items": ["ki_02"],
            "tags": ["solid-state-electrolyte", "sulfide", "argyrodite"],
            "verification_mode": "machine_checkable",
            "anchors": [
                make_anchor(p_abs, "inorganic Solid-State Electrolyte (SSE) improves safety in lithium metal batteries"),
                make_anchor(p_res1, "4.8 +/- 0.2 mS cm-1 at 25 C under dry Ar atmosphere and 50 MPa stack pressure, outperforming the unmodified Li6PS5Cl baseline (2.1 +/- 0.1 mS cm-1)"),
                make_anchor(p_res1, "activation energy decreased from 0.34 eV to 0.25 eV"),
            ],
        },
        {
            "item_id": "ki_02",
            "item_type": "method",
            "canonical_term": "Electrochemical Impedance Spectroscopy",
            "aliases": ["EIS"],
            "summary": "Frequency-domain impedance measurement protocol used to quantify bulk ionic conductivity and Arrhenius activation energy.",
            "quantitative_values": "1 MHz to 1 Hz across 25 C to 60 C under 50 MPa stack pressure.",
            "conditions_of_validity": "Dry inert atmosphere on dense 380 MPa cold-pressed pellets.",
            "related_items": ["ki_01"],
            "tags": ["characterization", "impedance"],
            "verification_mode": "machine_checkable",
            "anchors": [
                make_anchor(p_eis, "Electrochemical Impedance Spectroscopy (EIS) over 1 MHz to 1 Hz between 25 C and 60 C under controlled 50 MPa external stack pressure"),
            ],
        },
    ]

    # Answer case questions
    for qa in notes["task_specific_answers"]:
        if "condition" in qa["question"].lower():
            qa["answer"] = "The 4.8 +/- 0.2 mS cm-1 conductivity holds at 25 C under dry Ar (H2O < 0.5 ppm) and 50 MPa stack pressure; exposure above 15% RH drops it below 0.7 mS cm-1 within 30 min."
            qa["reporting_status"] = "reported"
            qa["verification_mode"] = "machine_checkable"
            qa["anchors"] = [
                make_anchor(p_res1, "4.8 +/- 0.2 mS cm-1 at 25 C under dry Ar atmosphere and 50 MPa stack pressure"),
                make_anchor(p_abs, "dry Ar atmosphere (H2O < 0.5 ppm)"),
                make_anchor(p_lim, "ambient air exceeding 15% relative humidity triggers rapid H2S generation and drops ionic conductivity below 0.7 mS cm-1 within 30 min"),
            ]
        else:
            qa["answer"] = ""
            qa["reporting_status"] = "not_reported"
            qa["reason_if_unreported"] = "Checked all pages (pp. 1-3); no code repository or raw data availability URL is reported."
            qa["verification_mode"] = "machine_checkable"
            qa["anchors"] = []

    return notes


def test_full_pipeline_and_defect_catching() -> None:
    print("[TEST 1-3] Running 3-page 2-column PDF pipeline, defect injection audit, and multi-format export...")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        in_dir = root / "input"
        work_dir = root / "work"
        out_dir = root / "output"
        in_dir.mkdir()

        pdf_path = in_dir / "halide_sse_paper.pdf"
        create_two_column_scientific_pdf(pdf_path)

        case_json = {
            "case_id": "test-case-2col-01",
            "source_files": ["halide_sse_paper.pdf"],
            "questions": [
                "Under what exact environmental and operational conditions does the reported conductivity hold?",
                "Is open-source code or raw dataset URL provided?",
            ],
            "output_contract": {
                "case_id": "test-case-2col-01",
                "status": "",
                "summary": "",
                "custom_eval_tag": "preserve_me_v1",
                "evidence_anchors": [],
                "structured_notes": {},
                "sources": [],
                "uncertainty": [],
                "change_records": [],
            },
        }
        (in_dir / "case.json").write_text(json.dumps(case_json, indent=2), encoding="utf-8")
        (in_dir / "task.md").write_text(
            "Summarize the attached paper in English with native section alignment, validity conditions, and verifiable anchors.\n",
            encoding="utf-8",
        )

        # ---- Stage 1-3: prepare ----
        prep = run_cli(["prepare", "--input-dir", str(in_dir), "--work-dir", str(work_dir), "--output-dir", str(out_dir)])
        assert prep["status"] == "ready_for_authoring"
        assert prep["case_id"] == "test-case-2col-01"

        # Verify early honest partial checkpoint preserved ALL output_contract fields
        early_res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        assert early_res["case_id"] == "test-case-2col-01"
        assert early_res["status"] == "partial"
        assert early_res["custom_eval_tag"] == "preserve_me_v1"
        assert len(early_res["change_records"]) == 1

        # Verify paper_index.json layout reconstruction & native headings
        paper_index = json.loads((work_dir / "paper_index.json").read_text(encoding="utf-8"))
        diag = paper_index["diagnostics"]
        assert diag["two_column_pages_count"] >= 2, f"Expected 2-column detection, got {diag}"
        assert len(diag["stripped_headers_footers"]) >= 1, "Expected repeating running header/footer stripping!"

        sec_headings = [s["raw_heading"] for s in paper_index["sections"]]
        expected_subseq = [
            "Abstract",
            "1 Introduction",
            "2 Experimental Design",
            "2.1 Materials and Apparatus",
            "2.2 Electrochemical Testing",
            "3 Results and Discussion",
            "4 Limitations and Conclusion",
            "References",
        ]
        pos = -1
        for exp_h in expected_subseq:
            matches = [i for i, h in enumerate(sec_headings) if h.lower() == exp_h.lower()]
            assert matches, f"Missing native heading {exp_h!r} in extracted headings {sec_headings}"
            assert matches[0] > pos, f"Out-of-order native heading {exp_h!r} in {sec_headings}"
            pos = matches[0]
        # Verify References items did NOT spawn spurious sections
        ref_idx = next(i for i, h in enumerate(sec_headings) if h.lower() == "references")
        assert ref_idx == len(sec_headings) - 1, f"Spurious sections detected after References: {sec_headings[ref_idx:]}"

        # Verify acronyms & captions captured
        acronyms = {a["acronym"] for a in paper_index["acronyms"]}
        assert "SSE" in acronyms and "EIS" in acronyms, f"Expected SSE & EIS acronyms, got {acronyms}"
        vis_ids = {v["visual_id"] for v in paper_index["figures_and_tables"]}
        assert "Fig. 1" in vis_ids and "Table 1" in vis_ids, f"Expected Fig. 1 & Table 1 captions, got {vis_ids}"
        assert (work_dir / "reading_outline.md").exists()

        scaffold = json.loads((work_dir / "notes_draft.json").read_text(encoding="utf-8"))
        clean_notes = build_clean_notes(paper_index, scaffold)

        # ---- TEST 2: Inject 7 realistic defects and assert verify_notes.py catches EVERY ONE ----
        bad_notes = json.loads(json.dumps(clean_notes, ensure_ascii=False))
        # Defect 1: Delete native section 2.1 Materials and Apparatus
        bad_notes["section_summaries"] = [
            s for s in bad_notes["section_summaries"] if "2.1" not in s["raw_heading"]
        ]
        # Defect 2: Fabricated paragraph_id
        bad_notes["paper_card"]["title"]["anchors"][0]["paragraph_id"] = "p99_b999"
        # Defect 3: Wrong page number
        bad_notes["paper_card"]["authors"]["anchors"][0]["page"] = 9
        # Defect 4: Mismatched/fabricated quote
        bad_notes["paper_card"]["main_conclusions"]["anchors"][0]["evidence_quote"] = (
            "completely fabricated sentence that never existed anywhere in the manuscript"
        )
        # Defect 5: Hallucinated number 99.9%
        bad_notes["paper_card"]["key_quantitative_findings"]["value"] += " Also achieved 99.9% Coulombic efficiency."
        # Defect 6: Duplicate acronym split (add separate "SSE" item alongside "Solid-State Electrolyte")
        p_abs = find_para(paper_index, "Solid-State Electrolyte (SSE)")
        bad_notes["knowledge_items"].append(
            {
                "item_id": "ki_03",
                "item_type": "material",
                "canonical_term": "SSE",
                "aliases": [],
                "summary": "Duplicate split item for Solid-State Electrolyte.",
                "quantitative_values": "",
                "conditions_of_validity": "25 C",
                "related_items": [],
                "tags": ["duplicate"],
                "verification_mode": "machine_checkable",
                "anchors": [make_anchor(p_abs, "Solid-State Electrolyte (SSE) improves safety")],
            }
        )
        # Defect 7a & 7b: Blank reported field AND not_reported field without reason_if_unreported
        bad_notes["paper_card"]["code_and_data_availability"]["reporting_status"] = "reported"
        bad_notes["paper_card"]["code_and_data_availability"]["value"] = ""
        bad_notes["paper_card"]["doi_or_identifier"]["reporting_status"] = "not_reported"
        bad_notes["paper_card"]["doi_or_identifier"]["reason_if_unreported"] = ""

        bad_path = work_dir / "notes_bad.json"
        bad_path.write_text(json.dumps(bad_notes, indent=2), encoding="utf-8")

        ver_bad = run_cli(
            [
                "verify",
                "--index", str(work_dir / "paper_index.json"),
                "--notes", str(bad_path),
                "--report-json", str(work_dir / "ver_bad.json"),
                "--report-md", str(work_dir / "ver_bad.md"),
                "--strict",
            ],
            expect_rc=1,
        )
        assert ver_bad["passed"] is False
        bad_report = json.loads((work_dir / "ver_bad.json").read_text(encoding="utf-8"))
        caught_codes = {iss["code"] for iss in bad_report["issues"] if iss["severity"] == "ERROR"}
        required_caught = {
            "MISSING_NATIVE_SECTION",
            "INVALID_PARAGRAPH_ID",
            "WRONG_PAGE_NUMBER",
            "QUOTE_NOT_GROUNDED",
            "UNGROUNDED_NUMBER",
            "ACRONYM_SYNONYM_SPLIT",
            "EMPTY_REPORTED_FIELD",
            "MISSING_UNREPORTED_REASON",
        }
        missing_detections = required_caught - caught_codes
        assert not missing_detections, f"verify_notes.py missed defects: {missing_detections}; caught={caught_codes}"
        print(f"  [PASS] All {len(required_caught)} injected defect classes caught cleanly: {sorted(required_caught)}")

        # ---- TEST 3: Clean grounded notes -> 0 errors + full export ----
        clean_path = work_dir / "notes_draft.json"
        clean_path.write_text(json.dumps(clean_notes, ensure_ascii=False, indent=2), encoding="utf-8")
        ver_clean = run_cli(
            [
                "verify",
                "--index", str(work_dir / "paper_index.json"),
                "--notes", str(clean_path),
                "--report-json", str(work_dir / "verification_report.json"),
                "--report-md", str(work_dir / "verification_report.md"),
                "--strict",
            ],
            expect_rc=0,
        )
        assert ver_clean["passed"] is True
        m = ver_clean["summary_metrics"]
        assert m["errors_count"] == 0
        assert m["section_coverage_ratio"] == 1.0
        assert m["sections_in_native_order"] is True
        assert m["anchor_pass_rate"] == 1.0
        assert m["quote_pass_rate"] == 1.0
        assert m["numeric_pass_rate"] == 1.0
        assert m["duplicate_splits_found"] == 0
        print(f"  [PASS] Clean notes passed strict audit: {m['valid_anchors']} anchors, {m['numeric_claims_checked']} numeric claims, 0 errors.")

        answer_idx = next(i for i, qa in enumerate(clean_notes["task_specific_answers"]) if "50 MPa" in qa["answer"])
        item_idx = next(i for i, ki in enumerate(clean_notes["knowledge_items"]) if ki["item_id"] == "ki_02")
        answer_json_path = f"task_specific_answers[{answer_idx}].answer"
        item_json_path = f"knowledge_items[{item_idx}].quantitative_values"
        unit_notes_path = work_dir / "notes_units.json"
        unit_report_path = work_dir / "verification_units.json"
        for pressure, duration, frequency, expect_rc in (
            ("50,000 kPa", "1800 s", "1000 kHz", 0),
            ("50 kPa", "30 s", "1 kHz", 1),
        ):
            unit_notes = deepcopy(clean_notes)
            answer = unit_notes["task_specific_answers"][answer_idx]
            answer["answer"] = answer["answer"].replace("50 MPa", pressure).replace("30 min", duration)
            item = unit_notes["knowledge_items"][item_idx]
            item["quantitative_values"] = item["quantitative_values"].replace("1 MHz", frequency)
            unit_notes_path.write_text(json.dumps(unit_notes, ensure_ascii=False), encoding="utf-8")
            unit_result = run_cli(
                [
                    "verify",
                    "--index", str(work_dir / "paper_index.json"),
                    "--notes", str(unit_notes_path),
                    "--report-json", str(unit_report_path),
                    "--report-md", str(work_dir / "verification_units.md"),
                    "--snap-quotes",
                    "--strict",
                ],
                expect_rc=expect_rc,
            )
            assert unit_result["passed"] is (expect_rc == 0)
            after_verify = json.loads(unit_notes_path.read_text(encoding="utf-8"))
            assert after_verify["task_specific_answers"][answer_idx]["anchors"] == answer["anchors"]
            assert after_verify["knowledge_items"][item_idx]["anchors"] == item["anchors"]
            if expect_rc:
                issues = json.loads(unit_report_path.read_text(encoding="utf-8"))["issues"]
                for path, quantity in ((answer_json_path, pressure), (answer_json_path, duration), (item_json_path, frequency)):
                    assert any(
                        i["code"] == "UNGROUNDED_NUMBER" and i["json_path"] == path and quantity in i["message"]
                        for i in issues
                    ), f"Missing unit error for {quantity} at {path}: {issues}"
        quote_notes = deepcopy(clean_notes)
        quote_anchor = quote_notes["task_specific_answers"][answer_idx]["anchors"][0]
        quote_anchor["evidence_quote"] = quote_anchor["evidence_quote"].replace("50 MPa", "50,000 kPa")
        unit_notes_path.write_text(json.dumps(quote_notes, ensure_ascii=False), encoding="utf-8")
        run_cli(
            [
                "verify",
                "--index", str(work_dir / "paper_index.json"),
                "--notes", str(unit_notes_path),
                "--report-json", str(unit_report_path),
                "--report-md", str(work_dir / "verification_units.md"),
                "--snap-quotes",
                "--strict",
            ],
            expect_rc=1,
        )
        quote_issues = json.loads(unit_report_path.read_text(encoding="utf-8"))["issues"]
        assert any(
            i["code"] == "QUOTE_NOT_GROUNDED"
            and i["json_path"] == f"task_specific_answers[{answer_idx}].anchors[0].evidence_quote"
            for i in quote_issues
        ), quote_issues
        print("  [PASS] Unit conversions verified in claims, incorrect units and edited quotes rejected at the affected fields.")

        exp = run_cli(
            [
                "export",
                "--notes", str(clean_path),
                "--index", str(work_dir / "paper_index.json"),
                "--verification", str(work_dir / "verification_report.json"),
                "--manifest", str(work_dir / "bootstrap_manifest.json"),
                "--output-dir", str(out_dir),
            ]
        )
        assert exp["status"] == "completed"

        # Validate all 5 exported files
        md_text = (out_dir / "structured_notes.md").read_text(encoding="utf-8")
        assert md_text.startswith("---\n"), "structured_notes.md missing YAML frontmatter"
        assert "## 1. Standardized Comparable Paper Card" in md_text
        assert "## 2. Native Section-Aligned Digest" in md_text
        assert "## 3. Validity Conditions & Boundary Ledger" in md_text
        assert "## 4. Atomic Searchable Knowledge Items" in md_text
        assert "## 6. Verification Audit & Machine-vs-Human Review Checklist" in md_text

        sjson = json.loads((out_dir / "structured_notes.json").read_text(encoding="utf-8"))
        assert "_guidance" not in json.dumps(sjson)
        assert sjson["verification_summary"]["errors_count"] == 0

        jsonl_lines = [ln for ln in (out_dir / "knowledge_items.jsonl").read_text(encoding="utf-8").splitlines() if ln.strip()]
        assert len(jsonl_lines) == 2
        assert json.loads(jsonl_lines[0])["canonical_term"] == "Solid-State Electrolyte"

        with (out_dir / "paper_card_row.csv").open("r", encoding="utf-8", newline="") as fh:
            rows = list(csv.reader(fh))
        assert len(rows) == 2
        header_idx = {h: i for i, h in enumerate(rows[0])}
        assert rows[1][header_idx["code_and_data_availability__status"]] == "not_reported"

        final_res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        assert final_res["case_id"] == "test-case-2col-01"
        assert final_res["status"] == "completed"
        assert final_res["custom_eval_tag"] == "preserve_me_v1"
        assert len(final_res["change_records"]) >= 2
        assert len(final_res["evidence_anchors"]) >= 10
        assert any(u.get("field") == "paper_card.code_and_data_availability" for u in final_res["uncertainty"])
        print("  [PASS] All 5 multi-format outputs + Harbor contract preservation verified.")


def test_edge_cases() -> None:
    print("[TEST 4] Testing scanned PDF, encrypted PDF, empty/malformed files, HTML, DOCX & example_paper.md...")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)

        # 4a. Scanned / image-only PDF
        sc_in, sc_work, sc_out = root / "sc_in", root / "sc_work", root / "sc_out"
        sc_in.mkdir()
        create_scanned_image_pdf(sc_in / "scanned_only.pdf")
        (sc_in / "case.json").write_text(json.dumps({"case_id": "edge-scanned", "output_contract": {"case_id": "edge-scanned", "status": "", "custom_keep": 42}}), encoding="utf-8")
        prep_sc = run_cli(["prepare", "--input-dir", str(sc_in), "--work-dir", str(sc_work), "--output-dir", str(sc_out), "--no-ocr-fallback"])
        assert len(prep_sc["diagnostics"]["scanned_pages"]) == 2
        sc_draft = json.loads((sc_work / "notes_draft.json").read_text(encoding="utf-8"))
        assert any(u["category"] == "ocr_or_visual_gap" for u in sc_draft["uncertainty_and_conflicts"])
        exp_sc = run_cli([
            "export",
            "--notes", str(sc_work / "notes_draft.json"),
            "--index", str(sc_work / "paper_index.json"),
            "--manifest", str(sc_work / "bootstrap_manifest.json"),
            "--output-dir", str(sc_out),
        ])
        assert exp_sc["status"] in {"cannot_determine", "partial"}, f"Scanned PDF must not falsely complete: {exp_sc}"
        sc_res = json.loads((sc_out / "result.json").read_text(encoding="utf-8"))
        assert sc_res["custom_keep"] == 42

        # 4b. Encrypted PDF
        en_in, en_work, en_out = root / "en_in", root / "en_work", root / "en_out"
        en_in.mkdir()
        create_encrypted_pdf(en_in / "locked.pdf")
        (en_in / "case.json").write_text(json.dumps({"case_id": "edge-encrypted"}), encoding="utf-8")
        prep_en = run_cli(["prepare", "--input-dir", str(en_in), "--work-dir", str(en_work), "--output-dir", str(en_out)])
        assert "locked.pdf" in prep_en["diagnostics"]["encrypted_docs"]
        exp_en = run_cli([
            "export",
            "--notes", str(en_work / "notes_draft.json"),
            "--index", str(en_work / "paper_index.json"),
            "--manifest", str(en_work / "bootstrap_manifest.json"),
            "--output-dir", str(en_out),
        ])
        assert exp_en["status"] == "failed"

        # 4c. Empty text & malformed JSON
        em_in, em_work, em_out = root / "em_in", root / "em_work", root / "em_out"
        em_in.mkdir()
        (em_in / "empty.txt").write_text("   \n\n  ", encoding="utf-8")
        (em_in / "broken.json").write_text("{not valid json", encoding="utf-8")
        prep_em = run_cli(["prepare", "--input-dir", str(em_in), "--work-dir", str(em_work), "--output-dir", str(em_out)])
        em_idx = json.loads((em_work / "paper_index.json").read_text(encoding="utf-8"))
        em_statuses = {d["filename"]: d["extraction_status"] for d in em_idx["documents"]}
        assert em_statuses["empty.txt"] == "empty"
        assert em_statuses["broken.json"] == "extraction_failed"

        # 4d. HTML, DOCX & illustrative Markdown example
        fmt_in, fmt_work, fmt_out = root / "fmt_in", root / "fmt_work", root / "fmt_out"
        fmt_in.mkdir()
        (fmt_in / "sample.html").write_text(
            "<html><body><h1>1 Overview</h1><p>Graph Neural Network (GNN) achieves 88.5% F1 on Cora.</p></body></html>",
            encoding="utf-8",
        )
        shutil.copy(SUBMISSION_DIR / "examples" / "example_paper.md", fmt_in / "example_paper.md")
        try:
            import docx  # type: ignore

            d = docx.Document()
            d.add_heading("1 Study Background", level=1)
            d.add_paragraph("Catalyst turnover frequency reached 14.2 s-1 at 300 K.")
            d.save(str(fmt_in / "sample.docx"))
        except Exception:
            pass

        run_cli(["prepare", "--input-dir", str(fmt_in), "--work-dir", str(fmt_work), "--output-dir", str(fmt_out)])
        fmt_idx = json.loads((fmt_work / "paper_index.json").read_text(encoding="utf-8"))
        assert all(doc["extraction_status"] == "ok" for doc in fmt_idx["documents"])
        assert fmt_idx["diagnostics"]["total_sections"] >= 8
        print("  [PASS] All edge cases (scanned, encrypted, empty, malformed JSON, HTML, DOCX, multi-doc MD) handled cleanly.")


def test_harbor_submission_compliance() -> None:
    print("[TEST 5] Running strict Harbor compliance audit on submission/...")
    import yaml  # type: ignore

    assert SUBMISSION_DIR.exists(), "submission/ directory missing"
    skill_md = SUBMISSION_DIR / "SKILL.md"
    assert skill_md.exists(), "submission/SKILL.md missing"

    # Validate SKILL.md YAML frontmatter, lean size & zero --strict
    skill_text = skill_md.read_text(encoding="utf-8")
    assert len(skill_text.splitlines()) <= 125, f"SKILL.md exceeds 125 lines: {len(skill_text.splitlines())}"
    assert skill_md.stat().st_size <= 10 * 1024, f"SKILL.md exceeds 10 KB: {skill_md.stat().st_size}"
    assert "--strict" not in skill_text, "SKILL.md must not contain --strict!"
    allowed_exts = {".md", ".py", ".json", ".txt", ".yaml", ".yml", ".bib", ".tex", ".csv"}
    assert skill_text.startswith("---\n"), "SKILL.md must start with YAML frontmatter '---'"
    parts = skill_text.split("---\n", 2)
    assert len(parts) >= 3, "SKILL.md frontmatter not properly closed"
    fm = yaml.safe_load(parts[1])
    assert isinstance(fm, dict) and fm.get("name") == "literature-structured-notes", f"Invalid frontmatter name: {fm}"
    assert isinstance(fm.get("description"), str) and len(fm["description"]) >= 80, "Frontmatter description too short"

    files = []
    total_bytes = 0
    forbidden_patterns = ["d:\\GAME", "D:\\GAME", "d:/GAME", "C:\\Users\\", "D:\\Miniconda"]

    for p in SUBMISSION_DIR.rglob("*"):
        assert not p.is_symlink(), f"Symlink forbidden in submission/: {p}"
        assert "__pycache__" not in p.parts, f"__pycache__ forbidden in submission/: {p}"
        assert p.suffix.lower() != ".pyc", f".pyc forbidden in submission/: {p}"
        if p.is_file():
            files.append(p)
            assert p.suffix.lower() in allowed_exts, f"Disallowed file extension in submission/: {p}"
            sz = p.stat().st_size
            total_bytes += sz
            assert sz <= 500 * 1024, f"File exceeds 500 KB Harbor limit: {p} ({sz} bytes)"
            raw = p.read_bytes()
            assert b"\x00" not in raw, f"Binary NUL byte detected in submission file: {p}"
            try:
                txt = raw.decode("utf-8")
            except UnicodeDecodeError as exc:
                raise AssertionError(f"Non-UTF-8 file in submission/: {p}: {exc}") from exc
            for pat in forbidden_patterns:
                assert pat not in txt, f"Hardcoded local path '{pat}' found in {p}"
            if p.parent.name == "scripts":
                assert "/app/submission" not in txt, f"Hardcoded /app/submission found in script {p}"
            if p.suffix.lower() == ".json":
                json.loads(txt)  # Must be valid JSON
            if p.parent.name == "examples":
                assert "ILLUSTRATIVE EXAMPLE ONLY" in txt, f"Example file missing illustrative disclaimer: {p}"

    assert len(files) <= 50, f"Too many files in submission/: {len(files)} > 50"
    assert total_bytes <= 2 * 1024 * 1024, f"Total submission/ size exceeds 2 MB: {total_bytes} bytes"

    # Check SKILL.md uses python3 -B on all CLI invocations and all scripts disable bytecode
    for line in skill_text.splitlines():
        if "python3 " in line:
            assert "python3 -B " in line, f"SKILL.md invokes python3 without -B: {line!r}"
    scripts_py = sorted((SUBMISSION_DIR / "scripts").glob("*.py"))
    assert len(scripts_py) == 7, f"Expected 7 scripts in submission/scripts/, found {[p.name for p in scripts_py]}"
    for sp in scripts_py:
        stxt = sp.read_text(encoding="utf-8")
        assert "sys.dont_write_bytecode = True" in stxt, f"Script missing sys.dont_write_bytecode = True: {sp.name}"

    gh_file = SUBMISSION_DIR / "GITHUB_URL.txt"
    assert gh_file.exists(), "GITHUB_URL.txt missing"
    gh_first_line = gh_file.read_text(encoding="utf-8").splitlines()[0].strip()
    assert gh_first_line.startswith("https://github.com/"), f"Invalid GITHUB_URL.txt line 1: {gh_first_line}"

    print(
        f"  [PASS] Harbor compliance verified: {len(files)} UTF-8 files (limit 50), "
        f"{total_bytes / 1024:.1f} KB total (limit 2048 KB), 0 binaries, 0 symlinks, 0 __pycache__, 0 hardcoded paths."
    )


def test_v3_jats_material_snap_patch_and_contract() -> None:
    print("[TEST 6] V3 JATS XML, material.json, zero fake p.1, snap-quotes, incremental patch & zero-leak contract...")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)

        # 6a. JATS XML + flat description output_contract + requested filename mirroring + snap-quotes + patch
        j_in, j_work, j_out = root / "jats_in", root / "jats_work", root / "jats_out"
        j_in.mkdir()
        (j_in / "paper.xml").write_text(
            """<?xml version="1.0" encoding="UTF-8"?>
<article>
  <front>
    <article-meta>
      <title-group><article-title>Electrochemical CO<sub>2</sub> Reduction on Cu<sub>2</sub>O</article-title></title-group>
      <contrib-group><contrib contrib-type="author"><name><surname>Li</surname><given-names>Mei</given-names></name></contrib></contrib-group>
      <abstract><p id="abs-p1">Cu<sub>2</sub>O catalysts reach 86.4% Faradaic efficiency at -0.9 V vs RHE under 1 atm CO<sub>2</sub>.</p></abstract>
    </article-meta>
  </front>
  <body>
    <sec id="sec-exp">
      <title>1 Experimental Setup</title>
      <p id="exp-p1">Samples were annealed at 450 C for 2 h and tested in 0.1 M KHCO<sub>3</sub> electrolyte.</p>
    </sec>
    <sec id="sec-res">
      <title>2 Results</title>
      <p id="res-p1">Peak Faradaic efficiency reached 86.4% with stability over 24 h under continuous flow.</p>
    </sec>
  </body>
</article>
""",
            encoding="utf-8",
        )
        orig_contract = {
            "paper_card": "论文卡片",
            "section_summaries": "array",
            "custom_takeaway": "核心启示",
            "custom_eval_tag": "v3-keep",
        }
        (j_in / "case.json").write_text(
            json.dumps({"case_id": "v3-jats-case", "output_contract": orig_contract}, ensure_ascii=False),
            encoding="utf-8",
        )
        (j_in / "task.md").write_text(
            "请总结论文并输出结构化笔记到 `/app/output/paper_notes_mirror.md`。\n",
            encoding="utf-8",
        )

        run_cli(["prepare", "--input-dir", str(j_in), "--work-dir", str(j_work), "--output-dir", str(j_out)])
        idx = json.loads((j_work / "paper_index.json").read_text(encoding="utf-8"))
        assert idx["documents"][0]["backend"] == "jats_xml_parser"
        assert all(p["page"] is None and p["location_type"] == "jats_paragraph_id" for p in idx["paragraphs"]), "Fake page fabricated on JATS XML!"
        pids = {p["paragraph_id"] for p in idx["paragraphs"]}
        assert {"abs-p1", "exp-p1", "res-p1"}.issubset(pids), f"Native JATS paragraph_ids lost: {pids}"

        # Test FABRICATED_PAGE_ON_NON_PDF detection before snap-quotes
        draft = json.loads((j_work / "notes_draft.json").read_text(encoding="utf-8"))
        sec_ids = [s["section_id"] for s in draft["section_summaries"]]
        exp_sec = next(p["section_id"] for p in idx["paragraphs"] if p["paragraph_id"] == "exp-p1")
        res_sec = next(p["section_id"] for p in idx["paragraphs"] if p["paragraph_id"] == "res-p1")
        abs_sec = next(p["section_id"] for p in idx["paragraphs"] if p["paragraph_id"] == "abs-p1")

        # Populate incrementally via `patch` with slight quote spacing/dash drift & wrong page=1 on one anchor
        patch_data = {
            "paper_card": {
                k: {
                    "value": "Electrochemical CO2 Reduction" if k == "title" else "86.4% FE at -0.9 V" if k == "key_quantitative_findings" else "Grounded value",
                    "reporting_status": "reported" if k in {"title", "key_quantitative_findings", "main_conclusions"} else "not_reported",
                    "reason_if_unreported": "" if k in {"title", "key_quantitative_findings", "main_conclusions"} else "Checked all JATS sections; not reported.",
                    "verification_mode": "machine_checkable",
                    "anchors": [
                        {
                            "doc_id": "d1",
                            "section_id": abs_sec,
                            "page": 1,  # Deliberately fabricated p.1 to test detector & snap-quotes!
                            "paragraph_id": "abs-p1",
                            "evidence_quote": "Cu_{2}O catalysts reach 86.4% Faradaic efficiency at –0.9 V vs RHE under 1 atm",  # en-dash drift!
                        }
                    ] if k in {"title", "key_quantitative_findings", "main_conclusions"} else [],
                }
                for k in draft["paper_card"]
            },
            "section_summaries": [
                {
                    "section_id": sid,
                    "purpose": "Section purpose grounded in JATS.",
                    "core_argument_and_methods": "Methods and findings grounded in JATS.",
                    "key_evidence_and_results": "86.4% FE" if sid in {abs_sec, res_sec} else "450 C for 2 h",
                    "transition_from_previous": "Follows prior section.",
                    "transition_to_next": "Leads to next section.",
                    "conditions_and_caveats": "Under 1 atm CO2 and 0.1 M KHCO3.",
                    "verification_mode": "machine_checkable",
                    "anchors": [
                        {
                            "doc_id": "d1",
                            "section_id": sid,
                            "page": None,
                            "paragraph_id": "abs-p1" if sid == abs_sec else ("exp-p1" if sid == exp_sec else "res-p1"),
                            "evidence_quote": (
                                "Cu_{2}O catalysts reach 86.4% Faradaic efficiency at -0.9 V"
                                if sid == abs_sec
                                else ("Samples were annealed at 450 C for 2 h" if sid == exp_sec else "Peak Faradaic efficiency reached 86.4% with stability over 24 h")
                            ),
                        }
                    ],
                }
                for sid in sec_ids
            ],
            "condition_boundaries": [
                {
                    "boundary_id": "cb_01",
                    "claim_ref": "FE 86.4%",
                    "finding_statement": "Cu2O reaches 86.4% Faradaic efficiency.",
                    "condition_type": "experimental_setup",
                    "enabling_conditions": "Tested at -0.9 V vs RHE under 1 atm CO2.",
                    "failure_or_exclusion_regime": "not_reported in source",
                    "reporting_status": "reported",
                    "reason_if_unreported": "",
                    "verification_mode": "machine_checkable",
                    "anchors": [{"doc_id": "d1", "section_id": abs_sec, "page": None, "paragraph_id": "abs-p1", "evidence_quote": "86.4% Faradaic efficiency at -0.9 V vs RHE under 1 atm"}],
                }
            ],
            "knowledge_items": [
                {
                    "item_id": "ki_01",
                    "item_type": "finding",
                    "canonical_term": "Cu2O CO2 Reduction FE",
                    "aliases": ["Faradaic efficiency"],
                    "summary": "Cu2O reaches 86.4% FE over 24 h.",
                    "quantitative_values": "86.4%, 24 h",
                    "conditions_of_validity": "1 atm CO2, -0.9 V vs RHE",
                    "related_items": [],
                    "tags": ["catalysis"],
                    "verification_mode": "machine_checkable",
                    "anchors": [{"doc_id": "d1", "section_id": res_sec, "page": None, "paragraph_id": "res-p1", "evidence_quote": "Peak Faradaic efficiency reached 86.4% with stability over 24 h"}],
                }
            ],
        }
        patch_file = j_work / "patch_1.json"
        patch_file.write_text(json.dumps(patch_data, ensure_ascii=False, indent=2), encoding="utf-8")
        pat_res = run_cli(["patch", "--notes", str(j_work / "notes_draft.json"), "--patch-file", str(patch_file)])
        assert pat_res["stats"]["sections_updated"] == len(sec_ids)

        # Verify BEFORE snap-quotes catches FABRICATED_PAGE_ON_NON_PDF
        v_before = run_cli([
            "verify",
            "--index", str(j_work / "paper_index.json"),
            "--notes", str(j_work / "notes_draft.json"),
            "--report-json", str(j_work / "v_before.json"),
            "--report-md", str(j_work / "v_before.md"),
        ])
        assert v_before["passed"] is False
        rep_before = json.loads((j_work / "v_before.json").read_text(encoding="utf-8"))
        assert any(i["code"] == "FABRICATED_PAGE_ON_NON_PDF" for i in rep_before["issues"])

        # Now run verify --snap-quotes -> deterministically fixes page 1->null AND snaps en-dash quote!
        v_after = run_cli([
            "verify",
            "--index", str(j_work / "paper_index.json"),
            "--notes", str(j_work / "notes_draft.json"),
            "--report-json", str(j_work / "verification_report.json"),
            "--report-md", str(j_work / "verification_report.md"),
            "--snap-quotes",
        ])
        assert v_after["passed"] is True, f"verify --snap-quotes should pass: {v_after}"
        assert v_after["snap_quotes"]["metadata_aligned"] >= 1
        assert v_after["snap_quotes"]["quotes_snapped"] >= 1

        # Export with --contract-values override for bespoke field
        cv_path = j_work / "cv.json"
        cv_path.write_text(json.dumps({"custom_takeaway": "Grounded Cu2O FE=86.4% [abs-p1]."}), encoding="utf-8")
        exp = run_cli([
            "export",
            "--notes", str(j_work / "notes_draft.json"),
            "--index", str(j_work / "paper_index.json"),
            "--verification", str(j_work / "verification_report.json"),
            "--manifest", str(j_work / "bootstrap_manifest.json"),
            "--output-dir", str(j_out),
            "--contract-values", str(cv_path),
        ])
        assert exp["status"] == "completed"
        assert exp["contract_placeholder_leaks"] == []
        assert (j_out / "paper_notes_mirror.md").is_file(), "Requested output filename was not mirrored!"
        assert (j_out / "audit_report.md").is_file()
        assert (j_out / "result.json").stat().st_size <= 60 * 1024

        res_j = json.loads((j_out / "result.json").read_text(encoding="utf-8"))
        assert res_j["output_contract"] == orig_contract
        assert res_j["custom_eval_tag"] == "v3-keep"
        assert res_j["custom_takeaway"] == "Grounded Cu2O FE=86.4% [abs-p1]."
        assert isinstance(res_j["paper_card"], dict) and res_j["paper_card"] != "论文卡片"
        assert isinstance(res_j["section_summaries"], list) and len(res_j["section_summaries"]) == len(sec_ids)

        # 6b. Harbor material.json with native paragraph_id & page=null
        m_in, m_work, m_out = root / "mat_in", root / "mat_work", root / "mat_out"
        m_in.mkdir()
        (m_in / "material.json").write_text(
            json.dumps({
                "title": "Material JSON Study",
                "sections": [
                    {"id": "s1", "heading": "1 Findings", "paragraphs": [{"paragraph_id": "mat_p01", "text": "Efficiency reached 93.1% at 300 K."}]}
                ],
            }),
            encoding="utf-8",
        )
        (m_in / "case.json").write_text(json.dumps({"case_id": "v3-mat-case"}), encoding="utf-8")
        run_cli(["prepare", "--input-dir", str(m_in), "--work-dir", str(m_work), "--output-dir", str(m_out)])
        m_idx = json.loads((m_work / "paper_index.json").read_text(encoding="utf-8"))
        assert all(p["page"] is None and p["location_type"] == "material_paragraph_id" for p in m_idx["paragraphs"])
        assert any(p["paragraph_id"] == "mat_p01" for p in m_idx["paragraphs"])
        print("  [PASS] V3 JATS XML + material.json + zero fake p.1 + snap-quotes + patch + zero-leak contract verified.")


def test_v3_contract_coercion_and_compaction_hardening() -> None:
    print("[TEST 7] V3 --contract-values coercion preservation & strict < 60 KB compaction fallback...")
    scripts_dir = str(SUBMISSION_DIR / "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    from common import compact_result_payload, find_contract_placeholder_leaks, merge_contract_result  # noqa: E402

    # 7a. JSON Schema output_contract with validation keywords + --contract-values coercion MUST NOT be clobbered by Step 5
    case_schema = {
        "case_id": "v3-coercion-schema",
        "output_contract": {
            "type": "object",
            "properties": {
                "key_findings": {"type": "array", "minItems": 1, "description": "List of grounded findings"},
                "sample_count": {"type": "integer", "minimum": 0},
                "metric_score": {"type": "number"},
                "has_open_code": {"type": "boolean"},
                "summary_note": {"type": "string", "minLength": 1},
                "metadata_obj": {"type": "object"},
            },
            "required": ["key_findings", "sample_count", "metric_score", "has_open_code", "summary_note", "metadata_obj"],
        },
    }
    res = merge_contract_result(
        case_data=case_schema,
        existing_result=None,
        updates={"case_id": "v3-coercion-schema", "status": "completed"},
        contract_values={
            "key_findings": "Cu2O reaches 86.4% FE at -0.9 V",
            "sample_count": "6",
            "metric_score": "86.4",
            "has_open_code": "false",
            "summary_note": {"headline": "86.4% FE"},
            "metadata_obj": "compact text coerced to object",
            "extra_custom_field": "kept_verbatim",
        },
    )
    assert res["key_findings"] == ["Cu2O reaches 86.4% FE at -0.9 V"], f"Step 5 clobbered array coercion: {res['key_findings']!r}"
    assert res["sample_count"] == 6 and type(res["sample_count"]) is int, f"Integer coercion failed: {res['sample_count']!r}"
    assert res["metric_score"] == 86.4 and isinstance(res["metric_score"], float), f"Number coercion failed: {res['metric_score']!r}"
    assert res["has_open_code"] is False, f"Boolean coercion failed: {res['has_open_code']!r}"
    assert isinstance(res["summary_note"], str) and "86.4% FE" in res["summary_note"]
    assert isinstance(res["metadata_obj"], dict) and res["metadata_obj"].get("text") == "compact text coerced to object"
    assert res["extra_custom_field"] == "kept_verbatim"
    assert find_contract_placeholder_leaks(case_schema, res) == []

    # 7b. Flat description output_contract with --contract-values coercion
    case_flat = {
        "case_id": "v3-coercion-flat",
        "output_contract": {
            "findings_list": "array",
            "verified_flag": "boolean",
            "custom_eval_tag": "keep-tag",
        },
    }
    res_flat = merge_contract_result(
        case_data=case_flat,
        existing_result=None,
        updates={"case_id": "v3-coercion-flat", "status": "completed"},
        contract_values={"findings_list": "Single string coerced to list", "verified_flag": "true"},
    )
    assert res_flat["findings_list"] == ["Single string coerced to list"]
    assert res_flat["verified_flag"] is True
    assert res_flat["custom_eval_tag"] == "keep-tag"
    assert find_contract_placeholder_leaks(case_flat, res_flat) == []

    # 7c. Huge (>220 KB) payload compaction strictly guarantees <= 58,000 bytes (< 60 KB) while preserving types
    huge_sections = [
        {
            "section_id": f"sec_{i:03d}",
            "title": f"Section {i}",
            "purpose": ("Detailed scientific purpose text " * 25),
            "key_evidence_and_results": ("Quantitative results table row " * 25),
            "anchors": [{"paragraph_id": f"b{i:03d}", "page": None, "evidence_quote": "Verbatim quote " * 15}],
        }
        for i in range(60)
    ]
    huge_payload = {
        "case_id": "v3-huge-compact",
        "status": "completed",
        "output_contract": {"sections": "array", "notes_markdown": "string", "paper_card": "object", "bespoke_blob": "object"},
        "preserved_contract_fields": ["case_id", "sections", "notes_markdown", "paper_card", "bespoke_blob"],
        "sections": huge_sections,
        "notes_markdown": ("# Massive Notes\n" + ("Detailed paragraph content with provenance. " * 2000)),
        "paper_card": {f"field_{i:02d}": {"value": "Long field text " * 60, "anchors": []} for i in range(40)},
        "bespoke_blob": {f"k_{i:02d}": "Protected huge contract value " * 80 for i in range(30)},
        "uncertainty": [{"category": "note", "description": "Long uncertainty " * 30} for _ in range(50)],
        "sources": [{"doc_id": "d1", "filename": "huge.md"}],
        "artifacts": [{"name": "structured_notes.md", "path": "/app/output/structured_notes.md", "format": "markdown"}],
        "change_records": [{"stage": "export", "action": "exported"}],
    }
    comp, was_compacted, comp_bytes = compact_result_payload(
        huge_payload,
        max_bytes=58000,
        protected_keys=["bespoke_blob"],
    )
    assert was_compacted is True
    assert comp_bytes <= 58000, f"Compacted payload still exceeds 58 KB: {comp_bytes} bytes"
    actual_bytes = len((json.dumps(comp, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    assert actual_bytes == comp_bytes and actual_bytes < 60 * 1024
    assert isinstance(comp["sections"], list)
    assert isinstance(comp["notes_markdown"], str) and comp["notes_markdown"]
    assert isinstance(comp["paper_card"], dict)
    assert isinstance(comp["bespoke_blob"], dict)

    # 7d. End-to-end CLI export --contract-values coercion & disk result.json byte-size fidelity
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        c_in, c_work, c_out = root / "in", root / "work", root / "out"
        c_in.mkdir()
        (c_in / "paper.md").write_text("# 1 Results\n\nPeak efficiency reached 86.4% at 300 K.\n", encoding="utf-8")
        (c_in / "case.json").write_text(json.dumps(case_schema, ensure_ascii=False), encoding="utf-8")
        run_cli(["prepare", "--input-dir", str(c_in), "--work-dir", str(c_work), "--output-dir", str(c_out)])
        cv_file = c_work / "cv.json"
        cv_file.write_text(
            json.dumps({
                "key_findings": "Peak efficiency reached 86.4% at 300 K",
                "sample_count": "6",
                "metric_score": "86.4",
                "has_open_code": "false",
                "summary_note": {"headline": "86.4%"},
                "metadata_obj": "grounded metadata",
                "extra_cli_field": "cli_ok",
            }),
            encoding="utf-8",
        )
        exp_cli = run_cli([
            "export",
            "--notes", str(c_work / "notes_draft.json"),
            "--index", str(c_work / "paper_index.json"),
            "--manifest", str(c_work / "bootstrap_manifest.json"),
            "--output-dir", str(c_out),
            "--contract-values", str(cv_file),
        ])
        res_path = c_out / "result.json"
        assert res_path.stat().st_size == exp_cli["result_json_bytes"] < 60 * 1024
        assert exp_cli["contract_placeholder_leaks"] == []
        cli_res = json.loads(res_path.read_text(encoding="utf-8"))
        assert cli_res["key_findings"] == ["Peak efficiency reached 86.4% at 300 K"]
        assert cli_res["sample_count"] == 6 and type(cli_res["sample_count"]) is int
        assert cli_res["metric_score"] == 86.4
        assert cli_res["has_open_code"] is False
        assert cli_res["extra_cli_field"] == "cli_ok"
    print(f"  [PASS] --contract-values coercion preserved (unit + CLI) & huge payload compacted cleanly to {comp_bytes} bytes (< 60 KB).")


def test_v3_snap_quotes_safety_and_cjk_and_aliases() -> None:
    print("[TEST 8] V3 snap_quotes strict numeric refusal, literal-substring safety, CJK & multi-doc alias resolution...")
    scripts_dir = str(SUBMISSION_DIR / "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    from common import extract_numbers  # noqa: E402
    from verify_notes import _number_matches_source, _snap_quote_to_paragraph, match_quote_in_text, snap_quotes  # noqa: E402

    en_src = (
        "Cu_{2}O catalysts reach 86.4% Faradaic efficiency at -0.9 V vs RHE under 1 atm CO_{2}, "
        "and activation energy decreased from 0.34 eV to 0.25 eV after annealing at 450 C for 2 h."
    )
    # Must REFUSE every numeric mismatch (transposed, within 0.5%, sign flip, reversed order, small int, formula subscript)
    bad_quotes = [
        "Cu_{2}O catalysts reach 84.6% Faradaic efficiency at -0.9 V vs RHE under 1 atm CO_{2}",
        "Cu_{2}O catalysts reach 86.3% Faradaic efficiency at -0.9 V vs RHE under 1 atm CO_{2}",
        "Cu_{2}O catalysts reach 86.4% Faradaic efficiency at +0.9 V vs RHE under 1 atm CO_{2}",
        "activation energy decreased from 0.25 eV to 0.34 eV after annealing at 450 C for 2 h",
        "activation energy decreased from 0.34 eV to 0.25 eV after annealing at 450 C for 3 h",
        "Cu_{3}O catalysts reach 86.4% Faradaic efficiency at -0.9 V vs RHE under 1 atm CO_{2}",
        "activation energy decreased from 0.34 eV to 0.25 eV after annealing at 450 C for 120 min",
    ]
    for bq in bad_quotes:
        snapped, _ = _snap_quote_to_paragraph(bq, en_src)
        assert snapped is None, f"_snap_quote_to_paragraph MUST refuse numeric mismatch! quote={bq!r} -> snapped={snapped!r}"

    # Must SNAP benign typography/dash/spacing drifts cleanly to EXACT literal substrings, preserving leading '-' and trailing '%'
    snapped_en, score_en = _snap_quote_to_paragraph(
        "-0.9 V vs RHE under 1 atm CO_{2}, and activation energy decreased from 0.34 eV to 0.25 eV",
        en_src.replace("-0.9", "–0.9"),
    )
    assert snapped_en is not None and snapped_en in en_src.replace("-0.9", "–0.9") and snapped_en.startswith("–0.9")

    snapped_pct, _ = _snap_quote_to_paragraph(
        "Cu_{2}O  catalysts reach 86.4%",
        en_src,
    )
    assert snapped_pct == "Cu_{2}O catalysts reach 86.4%" and snapped_pct in en_src

    # CJK quote snapping (spacing + en-dash drift) & CJK numeric mismatch refusal
    zh_src = "实验结果表明，在 25 °C 和 50 MPa 堆栈压力下，固态电解质离子电导率达到 4.8 mS cm-1，循环寿命提升至 400 次。"
    snapped_zh, score_zh = _snap_quote_to_paragraph(
        "在25°C和50MPa堆栈压力下，固态电解质离子电导率达到4.8 mS cm–1",
        zh_src,
    )
    assert snapped_zh is not None and snapped_zh in zh_src and score_zh >= 0.92, f"CJK snap failed: {snapped_zh!r}"
    bad_zh, _ = _snap_quote_to_paragraph(
        "在25°C和50MPa堆栈压力下，固态电解质离子电导率达到8.4 mS cm-1",
        zh_src,
    )
    assert bad_zh is None, f"CJK numeric mismatch MUST be refused: {bad_zh!r}"

    # Numeric quote matching uses one source span and preserves a leading sign.
    assert not match_quote_in_text("0.9 V vs RHE under dry argon", "The measurement was -0.9 V vs RHE under dry argon.")[0]
    assert not match_quote_in_text(
        "The sample was measured at 50 mPa under dry argon",
        "The sample was measured at 50 MPa under dry argon. The reference pressure was 50 mPa.",
    )[0]
    assert match_quote_in_text("50  MPa", "The chamber reached 50 MPa.")[0]
    assert match_quote_in_text(
        "The current was −0.9 V … for 24 h",
        "The current was -0.9 V at the electrode for 24 h.",
    )[0]

    # Reject equal-looking magnitudes with different units and protect subnanosecond comparisons.
    for claim, source, expected in (
        ("12 s", "12 ms", False),
        ("1000 ps", "1 ns", True),
        ("2 ns", "1 ns", False),
        ("5 μm", "5 μM", False),
        ("1 mS", "1 ms", False),
        ("0.924", "92.4%", True),
        ("92.4%", "0.924", True),
        ("0.5%", "0.5", False),
        ("4.8 mS/cm", "4.8 ± 0.2 mS cm⁻¹", True),
        ("4 mm^-1000", "4 mm^-1000", True),
        ("4 mm^1000", "99 mm^1000", False),
    ):
        assert _number_matches_source(extract_numbers(claim)[0], extract_numbers(source)) == expected, (claim, source)

    # Multi-doc source_paragraph_id alias resolution without cross-doc collision
    fake_index = {
        "paragraphs": [
            {
                "paragraph_id": "d1_p1",
                "source_paragraph_id": "p1",
                "doc_id": "d1",
                "section_id": "d1_sec_01",
                "page": None,
                "location_type": "jats_paragraph_id",
                "text": "Document one achieved 86.4% efficiency at -0.9 V under continuous flow.",
            },
            {
                "paragraph_id": "d2_p1",
                "source_paragraph_id": "p1",
                "doc_id": "d2",
                "section_id": "d2_sec_01",
                "page": None,
                "location_type": "jats_paragraph_id",
                "text": "Document two achieved 72.0% efficiency at -0.7 V under batch flow.",
            },
            {
                "paragraph_id": "d2_unique_p2",
                "source_paragraph_id": "unique_p2",
                "doc_id": "d2",
                "section_id": "d2_sec_01",
                "page": None,
                "location_type": "jats_paragraph_id",
                "text": "Unique alias paragraph reports 24 h stability.",
            },
        ]
    }
    fake_notes = {
        "paper_card": {
            "title": {
                "anchors": [
                    {
                        "doc_id": "d1",
                        "section_id": "wrong_sec",
                        "page": 1,
                        "paragraph_id": "p1",
                        "evidence_quote": "Document one achieved 86.4% efficiency at –0.9 V",
                    },
                    {
                        "doc_id": "d2",
                        "section_id": "wrong_sec",
                        "page": 1,
                        "paragraph_id": "p1",
                        "evidence_quote": "Document two achieved 72.0% efficiency at –0.7 V",
                    },
                    {
                        "section_id": "",
                        "page": 1,
                        "paragraph_id": "unique_p2",
                        "evidence_quote": "Unique alias paragraph reports 24 h stability.",
                    },
                ]
            }
        },
        "section_summaries": [],
        "condition_boundaries": [],
        "knowledge_items": [],
        "task_specific_answers": [],
    }
    res_snap = snap_quotes(fake_index, fake_notes)
    ancs = fake_notes["paper_card"]["title"]["anchors"]
    assert ancs[0]["paragraph_id"] == "d1_p1" and ancs[0]["page"] is None and ancs[0]["section_id"] == "d1_sec_01"
    assert ancs[0]["evidence_quote"] in fake_index["paragraphs"][0]["text"]
    assert ancs[1]["paragraph_id"] == "d2_p1" and ancs[1]["page"] is None and ancs[1]["section_id"] == "d2_sec_01"
    assert ancs[1]["evidence_quote"] in fake_index["paragraphs"][1]["text"]
    assert ancs[2]["paragraph_id"] == "d2_unique_p2" and ancs[2]["page"] is None and ancs[2]["section_id"] == "d2_sec_01"
    assert res_snap["quotes_snapped"] == 2
    print("  [PASS] snap_quotes numeric refusal, CJK snapping, literal-substring & multi-doc alias checks passed.")


def test_v3_zero_fake_page_across_all_non_pdf_formats() -> None:
    print("[TEST 9] V3 zero fake p.1 / p.None across ALL 6 non-PDF formats + incremental patch task_answers preservation...")
    import re as _re
    import zipfile

    p_none_or_fake_p1 = _re.compile(r"\bp\.(?:None|1)\b")

    def _create_minimal_docx(docx_path: Path) -> None:
        try:
            import docx  # type: ignore

            d = docx.Document()
            d.add_heading("1 Study Results", level=1)
            d.add_paragraph("Catalyst Turnover Frequency (TOF) reached 14.2 s-1 at 300 K.")
            d.add_paragraph("Table 1: TOF benchmark values at 300 K.")
            d.save(str(docx_path))
        except Exception:
            doc_xml = (
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
                '<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>1 Study Results</w:t></w:r></w:p>'
                '<w:p><w:r><w:t>Catalyst Turnover Frequency (TOF) reached 14.2 s-1 at 300 K.</w:t></w:r></w:p>'
                '<w:p><w:r><w:t>Table 1: TOF benchmark values at 300 K.</w:t></w:r></w:p>'
                '</w:body></w:document>'
            )
            with zipfile.ZipFile(str(docx_path), "w") as zf:
                zf.writestr("word/document.xml", doc_xml)

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        cases = []

        # 1. JATS XML (with corpus-manifest.json pointing to it + fig + table + acronym)
        d1 = root / "fmt_jats"
        d1.mkdir()
        (d1 / "article.xml").write_text(
            """<?xml version="1.0" encoding="UTF-8"?>
<article>
  <front><article-meta>
    <title-group><article-title>Solid-State Electrolyte (SSE) Study</article-title></title-group>
    <abstract><p id="abs1">Solid-State Electrolyte (SSE) conductivity reaches 4.8 mS cm-1 at 25 C.</p></abstract>
  </article-meta></front>
  <body>
    <sec id="s1"><title>1 Results</title>
      <p id="r1">Table 1 summarizes conductivity across temperatures.</p>
      <table-wrap id="tab1"><label>Table 1</label><caption><p>Conductivity values.</p></caption><tr><th>T</th><th>Val</th></tr><tr><td>25 C</td><td>4.8</td></tr></table-wrap>
      <fig id="fig1"><label>Fig. 1</label><caption><p>Arrhenius conductivity curve.</p></caption></fig>
    </sec>
  </body>
</article>
""",
            encoding="utf-8",
        )
        (d1 / "corpus-manifest.json").write_text(json.dumps({"documents": [{"path": "article.xml"}]}), encoding="utf-8")
        (d1 / "case.json").write_text(
            json.dumps({"case_id": "nonpdf-jats", "questions": ["What is the conductivity?", "Is code available?"]}),
            encoding="utf-8",
        )
        cases.append(("jats_xml", d1, "jats_paragraph_id"))

        # 2. material.json
        d2 = root / "fmt_material"
        d2.mkdir()
        (d2 / "material.json").write_text(
            json.dumps({
                "title": "Material JSON Acronym Test",
                "sections": [{
                    "id": "s1",
                    "heading": "1 Findings",
                    "paragraphs": [
                        {"paragraph_id": "mp1", "text": "Electrochemical Impedance Spectroscopy (EIS) measured 93.1% efficiency."},
                        {"paragraph_id": "mp2", "text": "Fig. 1: Impedance spectra collected at 300 K."},
                    ],
                }],
            }),
            encoding="utf-8",
        )
        (d2 / "case.json").write_text(json.dumps({"case_id": "nonpdf-material"}), encoding="utf-8")
        cases.append(("material_json", d2, "material_paragraph_id"))

        # 3. Markdown (.md)
        d3 = root / "fmt_md"
        d3.mkdir()
        (d3 / "paper.md").write_text(
            "# 1 Results\n\nGraph Neural Network (GNN) reached 88.5% accuracy.\n\nFig. 1: GNN accuracy curve.\n",
            encoding="utf-8",
        )
        (d3 / "case.json").write_text(json.dumps({"case_id": "nonpdf-md"}), encoding="utf-8")
        cases.append(("markdown", d3, "line_span"))

        # 4. HTML (.html)
        d4 = root / "fmt_html"
        d4.mkdir()
        (d4 / "paper.html").write_text(
            "<html><body><h1>1 Results</h1><p>Graph Neural Network (GNN) reached 88.5% accuracy.</p><p>Table 1: Benchmark results.</p></body></html>",
            encoding="utf-8",
        )
        (d4 / "case.json").write_text(json.dumps({"case_id": "nonpdf-html"}), encoding="utf-8")
        cases.append(("html", d4, "html_block_index"))

        # 5. DOCX (.docx)
        d5 = root / "fmt_docx"
        d5.mkdir()
        _create_minimal_docx(d5 / "paper.docx")
        (d5 / "case.json").write_text(json.dumps({"case_id": "nonpdf-docx"}), encoding="utf-8")
        cases.append(("docx", d5, "docx_paragraph_index"))

        # 6. Inline case.json (no external doc file)
        d6 = root / "fmt_inline"
        d6.mkdir()
        (d6 / "case.json").write_text(
            json.dumps({
                "case_id": "nonpdf-inline",
                "title": "Inline Case Manuscript",
                "sections": [{
                    "id": "in_s1",
                    "heading": "1 Inline Findings",
                    "paragraphs": [
                        {"paragraph_id": "in_p1", "text": "Solid-State Electrolyte (SSE) sustained 91.2% retention."},
                        {"paragraph_id": "in_p2", "text": "Fig. 1: Inline retention trajectory."},
                    ],
                }],
            }),
            encoding="utf-8",
        )
        cases.append(("inline_case", d6, "inline_case_field"))

        for label, in_dir, expected_loc in cases:
            w_dir = root / f"work_{label}"
            o_dir = root / f"out_{label}"
            run_cli(["prepare", "--input-dir", str(in_dir), "--work-dir", str(w_dir), "--output-dir", str(o_dir)])

            pidx = json.loads((w_dir / "paper_index.json").read_text(encoding="utf-8"))
            if label == "jats_xml":
                assert len(pidx["documents"]) == 1, f"corpus-manifest.json should not be indexed as extra doc: {pidx['documents']}"
            assert all(d["has_pdf_pages"] is False and d["page_count"] == 0 for d in pidx["documents"]), f"{label}: has_pdf_pages must be False!"
            assert all(p["page"] is None and p["location_type"] == expected_loc for p in pidx["paragraphs"]), f"{label}: paragraph page must be None!"
            assert all(s["page_start"] is None and s["page_end"] is None for s in pidx["sections"]), f"{label}: section page must be None!"

            # Check sections_text/*.txt and reading_outline.md for ZERO p.1 / p.None
            outline_txt = (w_dir / "reading_outline.md").read_text(encoding="utf-8")
            assert not p_none_or_fake_p1.search(outline_txt), f"{label}: p.1/p.None leaked in reading_outline.md:\n{outline_txt}"
            for stxt_file in (w_dir / "sections_text").glob("*.txt"):
                stxt = stxt_file.read_text(encoding="utf-8")
                assert "page=null" in stxt, f"{label}: missing page=null tag in {stxt_file.name}"
                assert not p_none_or_fake_p1.search(stxt), f"{label}: p.1/p.None leaked in {stxt_file.name}"

            # Populate one real anchor with page=None (and test incremental patch on jats_xml q01 preserving q02)
            draft = json.loads((w_dir / "notes_draft.json").read_text(encoding="utf-8"))
            p0 = next(p for p in pidx["paragraphs"] if not p["is_heading"])
            anc0 = {
                "doc_id": p0["doc_id"],
                "section_id": p0["section_id"],
                "page": None,
                "location_type": p0["location_type"],
                "paragraph_id": p0["paragraph_id"],
                "evidence_quote": p0["text"][:60],
            }
            patch_obj: Dict[str, Any] = {
                "paper_card": {
                    "title": {"value": f"Title for {label}", "reporting_status": "reported", "verification_mode": "machine_checkable", "anchors": [anc0]},
                }
            }
            if label == "jats_xml":
                patch_obj["task_specific_answers"] = [
                    {"question_id": "q01", "answer": "4.8 mS cm-1 at 25 C", "reporting_status": "reported", "verification_mode": "machine_checkable", "anchors": [anc0]}
                ]
            pf = w_dir / "p.json"
            pf.write_text(json.dumps(patch_obj, ensure_ascii=False), encoding="utf-8")
            run_cli(["patch", "--notes", str(w_dir / "notes_draft.json"), "--patch-file", str(pf)])

            if label == "jats_xml":
                patched_draft = json.loads((w_dir / "notes_draft.json").read_text(encoding="utf-8"))
                qids = [q["question_id"] for q in patched_draft["task_specific_answers"]]
                assert qids == ["q01", "q02"], f"Patching q01 wiped q02! Remaining: {qids}"

            run_cli([
                "export",
                "--notes", str(w_dir / "notes_draft.json"),
                "--index", str(w_dir / "paper_index.json"),
                "--manifest", str(w_dir / "bootstrap_manifest.json"),
                "--output-dir", str(o_dir),
            ])
            notes_md = (o_dir / "structured_notes.md").read_text(encoding="utf-8")
            card_csv = (o_dir / "paper_card_row.csv").read_text(encoding="utf-8")
            assert not p_none_or_fake_p1.search(notes_md), f"{label}: p.1/p.None leaked in structured_notes.md!"
            assert not p_none_or_fake_p1.search(card_csv), f"{label}: p.1/p.None leaked in paper_card_row.csv!"

        print("  [PASS] All 6 non-PDF formats (JATS XML, material.json, MD, HTML, DOCX, inline case.json) kept page=None with ZERO p.1/p.None everywhere.")


def test_v31_adversarial_regressions() -> None:
    print("[TEST 10] V3.1 adversarial regressions (5-class Harbor placeholders, bool/num alias + fuzzy ban, JATS floats/lists, pure-JSON manifest, corrupt case.json)...")
    scripts_dir = str(SUBMISSION_DIR / "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    from common import (  # noqa: E402
        coerce_to_contract_type,
        find_contract_placeholder_leaks,
        inspect_contract_placeholder,
        merge_contract_result,
    )

    # 10a. All 5 Harbor flat-contract placeholder classes detected identically by merger & leak checker
    flat_contract = {
        "verdict": "supported|unsupported|uncertain",
        "audit_verdict": "pass|partial|fail",
        "deliverables": "files",
        "evidence_locations": "source_id + paragraph_id + quote",
        "unreported": "items not reported",
        "gaps": "missing items",
        "methods_draft": "methods section with steps",
        "parameters": "extracted parameters with sources",
        "items": [],
        "tags": ["string"],
        "rows": [{"k": "string"}],
        "structured_rows": [{"item": "string", "source": "string"}],
        "format": "json",
        "output_format": "markdown",
    }
    for k, expected_type in (
        ("verdict", "string"),
        ("audit_verdict", "string"),
        ("deliverables", "array"),
        ("evidence_locations", "array"),
        ("unreported", "array"),
        ("gaps", "array"),
        ("methods_draft", "string"),
        ("parameters", "array"),
        ("items", "array"),
        ("tags", "array"),
        ("rows", "array"),
        ("structured_rows", "array"),
    ):
        is_ph, exp_t = inspect_contract_placeholder(k, flat_contract[k])
        assert is_ph is True and exp_t == expected_type, f"Placeholder detection failed for {k}={flat_contract[k]!r}: got {(is_ph, exp_t)}"
    # Literal tag keys MUST remain literal (not placeholders)
    assert inspect_contract_placeholder("format", "json")[0] is False
    assert inspect_contract_placeholder("output_format", "markdown")[0] is False

    # Verify find_contract_placeholder_leaks catches raw leaked placeholders across ALL 5 classes
    case_flat5 = {"case_id": "v31-flat5", "output_contract": flat_contract}
    leaked_dict = {
        "case_id": "v31-flat5",
        "verdict": "supported|unsupported|uncertain",
        "audit_verdict": "pass|partial|fail",
        "deliverables": "files",
        "evidence_locations": "source_id + paragraph_id + quote",
        "unreported": "items not reported",
        "gaps": "missing items",
        "methods_draft": "methods section with steps",
        "parameters": "extracted parameters with sources",
        "items": ["string"],
        "tags": ["string"],
        "rows": [{"k": "string"}],
        "structured_rows": [{"item": "string", "source": "string"}],
        "format": "json",
        "output_format": "markdown",
    }
    caught_leaks = find_contract_placeholder_leaks(case_flat5, leaked_dict)
    assert len(caught_leaks) == 12, f"Leak checker missed some 5-class placeholders: {caught_leaks}"

    # 10b. Boolean/integer/number alias_pool auto-mapping + Scalar/Boolean Fuzzy-Match Ban + Safe String Coercion
    assert coerce_to_contract_type("false", "boolean") is False
    assert coerce_to_contract_type("true", "boolean") is True
    assert coerce_to_contract_type("12", "integer") == 12 and type(coerce_to_contract_type("12", "integer")) is int
    assert coerce_to_contract_type("9.5", "number") == 9.5 and isinstance(coerce_to_contract_type("9.5", "number"), float)

    scalar_contract = {
        "verification_passed": "boolean",
        "section_count": "integer",
        "knowledge_items_count": "integer",
        "anchor_count": "integer",
        "is_verification_passed": "boolean",
        "is_conflict_free": "boolean",
        "has_unresolved_audit_errors": "boolean",
        "is_manuscript_corrupted": "boolean",
        "note_quality_score": "number",
        "change_ratio": "number",
        "is_conflict_free_untyped": None,
        "explicit_bool_false": "boolean",
        "explicit_int_str": "integer",
        "explicit_float_str": "number",
    }
    case_scalar = {"case_id": "v31-scalar", "output_contract": scalar_contract}
    # Simulate Stage 1 early checkpoint writing seeded defaults False / 0
    stage1_res = merge_contract_result(
        case_data=case_scalar,
        existing_result=None,
        updates={"case_id": "v31-scalar", "status": "partial"},
    )
    assert stage1_res["verification_passed"] is False and stage1_res["section_count"] == 0

    # Simulate Stage 5 export merging on top of Stage 1 early checkpoint with real alias_pool
    stage5_res = merge_contract_result(
        case_data=case_scalar,
        existing_result=stage1_res,
        updates={"case_id": "v31-scalar", "status": "completed"},
        auto_alias_pool={
            "verification_passed": True,
            "section_count": 5,
            "knowledge_items_count": 3,
            "anchor_count": 14,
            "verification_summary": {"errors_count": 0, "passed": True},
            "structured_notes": {"a": 1, "b": 2, "c": 3},
            "conflicts": [],
            "uncertainty": [{"category": "note", "description": "Minor note."}],
            "change_records": [{"stage": "export"}],
        },
        contract_values={
            "explicit_bool_false": "false",
            "explicit_int_str": "12",
            "explicit_float_str": "9.5",
        },
    )
    # Explicit scalar aliases MUST NOT short-circuit on seeded False/0!
    assert stage5_res["verification_passed"] is True, f"verification_passed stuck at False: {stage5_res}"
    assert stage5_res["section_count"] == 5, f"section_count stuck at 0: {stage5_res}"
    assert stage5_res["knowledge_items_count"] == 3
    assert stage5_res["anchor_count"] == 14
    # Scalar/boolean custom keys MUST NOT be polluted by fuzzy collection/dict matching!
    assert stage5_res["is_verification_passed"] is False, f"is_verification_passed polluted: {stage5_res}"
    assert stage5_res["is_conflict_free"] is False
    assert stage5_res["is_conflict_free_untyped"] == "", f"Untyped is_conflict_free polluted by conflicts list: {stage5_res['is_conflict_free_untyped']!r}"
    assert stage5_res["has_unresolved_audit_errors"] is False, f"has_unresolved_audit_errors polluted: {stage5_res}"
    assert stage5_res["is_manuscript_corrupted"] is False
    assert stage5_res["note_quality_score"] == 0, f"note_quality_score polluted by structured_notes len: {stage5_res}"
    assert stage5_res["change_ratio"] == 0
    # Explicit string-to-scalar coercion via contract_values
    assert stage5_res["explicit_bool_false"] is False
    assert stage5_res["explicit_int_str"] == 12 and type(stage5_res["explicit_int_str"]) is int
    assert stage5_res["explicit_float_str"] == 9.5
    assert find_contract_placeholder_leaks(case_scalar, stage5_res) == []

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)

        # 10c. End-to-end CLI test: JATS XML with <floats-group> (Table 1 + Figure 1) & <list><list-item> + 5-class flat contract + scalar aliases
        j_in, j_work, j_out = root / "jats_fl_in", root / "jats_fl_work", root / "jats_fl_out"
        j_in.mkdir()
        (j_in / "pmc_paper.xml").write_text(
            """<?xml version="1.0" encoding="UTF-8"?>
<article>
  <front>
    <article-meta>
      <title-group><article-title>Floats and Lists JATS Validation</article-title></title-group>
      <abstract><p id="abs-p1">Cu<sub>2</sub>O membrane achieved 86.4% efficiency in CO<sub>2</sub> reduction.</p></abstract>
    </article-meta>
  </front>
  <body>
    <sec id="sec-meth">
      <title>1 Methods</title>
      <p id="meth-p1">Protocol followed two deterministic stages:</p>
      <list list-type="order">
        <list-item id="meth-li1"><p>Anneal Cu<sub>2</sub>O powder at 450 C with barrier <inline-formula><tex-math>E_a = 0.25</tex-math></inline-formula> eV.</p></list-item>
        <list-item><p>Cold-press pellets at 380 MPa under dry Ar (H<sub>2</sub>O &lt; 0.5 ppm).</p></list-item>
      </list>
    </sec>
    <sec id="sec-res">
      <title>2 Results</title>
      <p id="res-p1">Table 1 and Figure 1 summarize performance across 24 h continuous operation.</p>
    </sec>
  </body>
  <floats-group>
    <table-wrap id="tab-float-1">
      <label>Table 1</label>
      <caption><title>Catalyst Metrics</title><p>Summary of Faradaic efficiency and stability.</p></caption>
      <table>
        <tr><th>Catalyst</th><th>FE (%)</th><th>Duration (h)</th></tr>
        <tr><td>Cu<sub>2</sub>O</td><td>86.4</td><td>24</td></tr>
        <tr><td>Pt</td><td>51.2</td><td>0.321</td></tr>
      </table>
    </table-wrap>
    <fig id="fig-float-1">
      <label>Figure 1</label>
      <caption><p>Continuous CO<sub>2</sub> electrolysis stability profile over 24 h.</p></caption>
    </fig>
  </floats-group>
  <back>
    <ref-list>
      <ref id="ref-1"><mixed-citation>Smith et al., J. Catal. 2024.</mixed-citation></ref>
    </ref-list>
  </back>
</article>
""",
            encoding="utf-8",
        )
        full_flat_contract = {
            **flat_contract,
            "verification_passed": "boolean",
            "section_count": "integer",
            "knowledge_items_count": "integer",
            "is_verification_passed": "boolean",
            "is_conflict_free": "boolean",
            "note_quality_score": "number",
        }
        (j_in / "case.json").write_text(
            json.dumps({"case_id": "v31-jats-floats", "output_contract": full_flat_contract}, ensure_ascii=False),
            encoding="utf-8",
        )
        run_cli(["prepare", "--input-dir", str(j_in), "--work-dir", str(j_work), "--output-dir", str(j_out)])

        pidx = json.loads((j_work / "paper_index.json").read_text(encoding="utf-8"))
        assert all(p["page"] is None and p["location_type"] == "jats_paragraph_id" for p in pidx["paragraphs"]), "JATS floats/lists must keep page=None!"
        para_by_id = {p["paragraph_id"]: p for p in pidx["paragraphs"]}
        # List items captured with inline sub/formula preserved
        assert "meth-li1" in para_by_id, f"Missing native list-item id 'meth-li1': {list(para_by_id)}"
        assert "Cu_{2}O" in para_by_id["meth-li1"]["text"] and "E_a = 0.25" in para_by_id["meth-li1"]["text"]
        assert "sec-meth_li2" in para_by_id, f"Missing generated list-item id 'sec-meth_li2': {list(para_by_id)}"
        assert "380 MPa" in para_by_id["sec-meth_li2"]["text"] and "H_{2}O" in para_by_id["sec-meth_li2"]["text"]
        # Floats-group Table 1 and Figure 1 captured, deduplicated, and NOT inside References
        assert "tab-float-1" in para_by_id, f"Table 1 in <floats-group> not captured: {list(para_by_id)}"
        assert "fig-float-1" in para_by_id, f"Figure 1 in <floats-group> not captured: {list(para_by_id)}"
        assert "86.4" in para_by_id["tab-float-1"]["text"] and "Cu_{2}O" in para_by_id["tab-float-1"]["text"]
        assert "24 h" in para_by_id["fig-float-1"]["text"]
        assert sum(1 for p in pidx["paragraphs"] if p["paragraph_id"] == "tab-float-1") == 1
        assert sum(1 for p in pidx["paragraphs"] if p["paragraph_id"] == "fig-float-1") == 1
        sec_role_by_id = {s["section_id"]: s["section_role"] for s in pidx["sections"]}
        assert sec_role_by_id[para_by_id["tab-float-1"]["section_id"]] != "references"
        assert sec_role_by_id[para_by_id["fig-float-1"]["section_id"]] != "references"
        vis_ids = {v["visual_id"] for v in pidx["figures_and_tables"]}
        assert "Table 1" in vis_ids and "Fig. 1" in vis_ids, f"Floats-group captions not registered in figures_and_tables: {vis_ids}"

        # Complete CLI export and assert zero leaks + semantic auto-mapping + scalar alias mapping
        draft = json.loads((j_work / "notes_draft.json").read_text(encoding="utf-8"))
        abs_sec = para_by_id["abs-p1"]["section_id"]
        patch_obj = {
            "paper_card": {
                k: {
                    "value": "Floats and Lists JATS Validation" if k == "title" else "86.4% FE",
                    "reporting_status": "reported" if k in {"title", "key_quantitative_findings"} else "not_reported",
                    "reason_if_unreported": "" if k in {"title", "key_quantitative_findings"} else "Checked JATS XML; not reported.",
                    "verification_mode": "machine_checkable",
                    "anchors": [{"doc_id": "d1", "section_id": abs_sec, "page": None, "paragraph_id": "abs-p1", "evidence_quote": "Cu_{2}O membrane achieved 86.4% efficiency"}] if k in {"title", "key_quantitative_findings"} else [],
                }
                for k in draft["paper_card"]
            },
            "section_summaries": [
                {
                    "section_id": s["section_id"],
                    "purpose": "Grounded section purpose.",
                    "core_argument_and_methods": "Grounded methods and findings.",
                    "key_evidence_and_results": "86.4% efficiency.",
                    "transition_from_previous": "Follows prior section.",
                    "transition_to_next": "Leads to next section.",
                    "conditions_and_caveats": "Dry Ar.",
                    "verification_mode": "machine_checkable",
                    "anchors": [{"doc_id": "d1", "section_id": abs_sec, "page": None, "paragraph_id": "abs-p1", "evidence_quote": "Cu_{2}O membrane achieved 86.4% efficiency"}],
                }
                for s in draft["section_summaries"]
            ],
            "condition_boundaries": [
                {
                    "boundary_id": "cb_01",
                    "claim_ref": "86.4% FE",
                    "finding_statement": "Cu2O reaches 86.4% efficiency.",
                    "condition_type": "experimental_setup",
                    "enabling_conditions": "Dry Ar atmosphere.",
                    "failure_or_exclusion_regime": "not_reported",
                    "reporting_status": "reported",
                    "reason_if_unreported": "",
                    "verification_mode": "machine_checkable",
                    "anchors": [{"doc_id": "d1", "section_id": abs_sec, "page": None, "paragraph_id": "abs-p1", "evidence_quote": "Cu_{2}O membrane achieved 86.4% efficiency"}],
                }
            ],
            "knowledge_items": [
                {
                    "item_id": "ki_01",
                    "item_type": "finding",
                    "canonical_term": "Cu2O Faradaic Efficiency",
                    "aliases": ["FE"],
                    "summary": "Cu2O achieves 86.4% FE over 24 h.",
                    "quantitative_values": "86.4%, 24 h",
                    "conditions_of_validity": "Dry Ar",
                    "related_items": [],
                    "tags": ["catalysis"],
                    "verification_mode": "machine_checkable",
                    "anchors": [{"doc_id": "d1", "section_id": para_by_id["tab-float-1"]["section_id"], "page": None, "paragraph_id": "tab-float-1", "evidence_quote": "86.4 | 24"}],
                }
            ],
        }
        pf = j_work / "patch_fl.json"
        pf.write_text(json.dumps(patch_obj, ensure_ascii=False), encoding="utf-8")
        run_cli(["patch", "--notes", str(j_work / "notes_draft.json"), "--patch-file", str(pf)])
        ver_fl = run_cli([
            "verify",
            "--index", str(j_work / "paper_index.json"),
            "--notes", str(j_work / "notes_draft.json"),
            "--report-json", str(j_work / "verification_report.json"),
            "--report-md", str(j_work / "verification_report.md"),
            "--snap-quotes",
        ])
        assert ver_fl["passed"] is True, f"JATS floats verification failed: {ver_fl}"

        wrong_units = json.loads((j_work / "notes_draft.json").read_text(encoding="utf-8"))
        wrong_units["knowledge_items"][0]["quantitative_values"] = "86.4 h, 24%, 32.1%"
        wrong_units_path = j_work / "notes_wrong_table_units.json"
        wrong_units_path.write_text(json.dumps(wrong_units, ensure_ascii=False), encoding="utf-8")
        wrong_units_report = j_work / "wrong_table_units.json"
        run_cli([
            "verify",
            "--index", str(j_work / "paper_index.json"),
            "--notes", str(wrong_units_path),
            "--report-json", str(wrong_units_report),
            "--report-md", str(j_work / "wrong_table_units.md"),
            "--strict",
        ], expect_rc=1)
        table_issues = json.loads(wrong_units_report.read_text(encoding="utf-8"))["issues"]
        for quantity in ("86.4 h", "24%", "32.1%"):
            assert any(
                i["code"] == "UNGROUNDED_NUMBER"
                and i["json_path"] == "knowledge_items[0].quantitative_values"
                and quantity in i["message"]
                for i in table_issues
            ), table_issues

        exp_fl = run_cli([
            "export",
            "--notes", str(j_work / "notes_draft.json"),
            "--index", str(j_work / "paper_index.json"),
            "--verification", str(j_work / "verification_report.json"),
            "--manifest", str(j_work / "bootstrap_manifest.json"),
            "--output-dir", str(j_out),
        ])
        assert exp_fl["status"] == "completed"
        assert exp_fl["contract_placeholder_leaks"] == [], f"Leaked placeholders: {exp_fl['contract_placeholder_leaks']}"
        res_fl = json.loads((j_out / "result.json").read_text(encoding="utf-8"))
        assert res_fl["verdict"] == "supported"
        assert res_fl["audit_verdict"] == "pass"
        assert isinstance(res_fl["deliverables"], list) and len(res_fl["deliverables"]) >= 5
        assert isinstance(res_fl["evidence_locations"], list) and len(res_fl["evidence_locations"]) >= 1
        assert isinstance(res_fl["unreported"], list) and len(res_fl["unreported"]) >= 1
        assert isinstance(res_fl["gaps"], list) and len(res_fl["gaps"]) >= 1
        assert res_fl["items"] == [] and res_fl["tags"] == [] and res_fl["rows"] == [] and res_fl["structured_rows"] == []
        assert res_fl["format"] == "json" and res_fl["output_format"] == "markdown"
        assert res_fl["verification_passed"] is True
        assert res_fl["section_count"] == len(draft["section_summaries"]) and res_fl["section_count"] >= 3
        assert res_fl["knowledge_items_count"] == 1
        assert res_fl["is_verification_passed"] is False
        assert res_fl["is_conflict_free"] is False
        assert res_fl["note_quality_score"] == 0

        # 10d. Pure-JSON corpus-manifest.json + primary-material.json + secondary-material.json -> exactly 2 docs indexed!
        pj_in, pj_work, pj_out = root / "pj_in", root / "pj_work", root / "pj_out"
        pj_in.mkdir()
        (pj_in / "corpus-manifest.json").write_text(
            json.dumps({
                "corpus_id": "pure-json-corpus",
                "documents": [
                    {"id": "primary", "path": "primary-material.json"},
                    {"id": "secondary", "path": "secondary-material.json"},
                ],
            }),
            encoding="utf-8",
        )
        (pj_in / "primary-material.json").write_text(
            json.dumps({
                "title": "Primary Material Study",
                "sections": [{"id": "ps1", "heading": "1 Primary Results", "paragraphs": [{"paragraph_id": "pp1", "text": "Primary metric reached 91.5%."}]}],
            }),
            encoding="utf-8",
        )
        (pj_in / "secondary-material.json").write_text(
            json.dumps({
                "title": "Secondary Material Study",
                "sections": [{"id": "ss1", "heading": "1 Secondary Results", "paragraphs": [{"paragraph_id": "sp1", "text": "Secondary metric reached 84.2%."}]}],
            }),
            encoding="utf-8",
        )
        (pj_in / "case.json").write_text(json.dumps({"case_id": "v31-pure-json-manifest"}), encoding="utf-8")
        run_cli(["prepare", "--input-dir", str(pj_in), "--work-dir", str(pj_work), "--output-dir", str(pj_out)])
        pj_idx = json.loads((pj_work / "paper_index.json").read_text(encoding="utf-8"))
        doc_names = [d["filename"] for d in pj_idx["documents"]]
        assert len(pj_idx["documents"]) == 2, f"Pure-JSON corpus-manifest.json leaked as extra doc: {doc_names}"
        assert doc_names == ["primary-material.json", "secondary-material.json"], f"Unexpected pure-JSON docs: {doc_names}"

        # 10e. Corrupt case.json handled gracefully without uncaught exception + explicit uncertainty recorded
        cc_in, cc_work, cc_out = root / "cc_in", root / "cc_work", root / "cc_out"
        cc_in.mkdir()
        (cc_in / "case.json").write_text("{corrupt: json without quotes", encoding="utf-8")
        (cc_in / "paper.md").write_text("# 1 Overview\n\nResilient extraction reached 95.0% recall.\n", encoding="utf-8")
        (cc_in / "task.md").write_text("Summarize the paper clearly.\n", encoding="utf-8")
        prep_cc = run_cli(["prepare", "--input-dir", str(cc_in), "--work-dir", str(cc_work), "--output-dir", str(cc_out)])
        assert prep_cc["status"] == "ready_for_authoring"
        cc_manifest = json.loads((cc_work / "bootstrap_manifest.json").read_text(encoding="utf-8"))
        assert cc_manifest.get("case_load_error"), "Expected case_load_error in bootstrap_manifest.json"
        cc_early_res = json.loads((cc_out / "result.json").read_text(encoding="utf-8"))
        assert any(u.get("category") == "corrupt_case_json" for u in cc_early_res["uncertainty"])
        cc_draft = json.loads((cc_work / "notes_draft.json").read_text(encoding="utf-8"))
        assert any(u.get("category") == "corrupt_case_json" for u in cc_draft["uncertainty_and_conflicts"])
        exp_cc = run_cli([
            "export",
            "--notes", str(cc_work / "notes_draft.json"),
            "--index", str(cc_work / "paper_index.json"),
            "--manifest", str(cc_work / "bootstrap_manifest.json"),
            "--output-dir", str(cc_out),
        ])
        assert exp_cc["status"] in {"completed", "partial"}
        cc_final_res = json.loads((cc_out / "result.json").read_text(encoding="utf-8"))
        assert any(u.get("category") == "corrupt_case_json" for u in cc_final_res["uncertainty"])

    print("  [PASS] All V3.1 adversarial regressions passed (5-class placeholders, bool/num alias + fuzzy ban, JATS floats/lists, pure-JSON manifest, corrupt case.json).")


def main() -> int:
    test_full_pipeline_and_defect_catching()
    test_edge_cases()
    test_v3_jats_material_snap_patch_and_contract()
    test_v3_contract_coercion_and_compaction_hardening()
    test_v3_snap_quotes_safety_and_cjk_and_aliases()
    test_v3_zero_fake_page_across_all_non_pdf_formats()
    test_v31_adversarial_regressions()
    test_harbor_submission_compliance()
    print("\nALL TESTS PASSED (100%).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
