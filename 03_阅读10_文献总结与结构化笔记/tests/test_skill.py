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

    # Validate SKILL.md YAML frontmatter
    skill_text = skill_md.read_text(encoding="utf-8")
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

    gh_file = SUBMISSION_DIR / "GITHUB_URL.txt"
    assert gh_file.exists(), "GITHUB_URL.txt missing"
    gh_first_line = gh_file.read_text(encoding="utf-8").splitlines()[0].strip()
    assert gh_first_line.startswith("https://github.com/"), f"Invalid GITHUB_URL.txt line 1: {gh_first_line}"

    print(
        f"  [PASS] Harbor compliance verified: {len(files)} UTF-8 files (limit 50), "
        f"{total_bytes / 1024:.1f} KB total (limit 2048 KB), 0 binaries, 0 symlinks, 0 __pycache__, 0 hardcoded paths."
    )


def main() -> int:
    test_full_pipeline_and_defect_catching()
    test_edge_cases()
    test_harbor_submission_compliance()
    print("\nALL TESTS PASSED (100%).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
