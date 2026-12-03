#!/usr/bin/env python3
"""Comprehensive automated test suite for the Literature Document Parsing skill.

Dynamically synthesizes realistic scientific PDFs (multi-page 2-column with
equations/tables/booktabs/continued tables, scanned image-only PDF, encrypted PDF,
and corrupted file), executes submission/scripts/run_pipeline.py end-to-end via
subprocess, verifies parsing accuracy & multi-backend fallbacks, and audits
strict Harbor submission compliance.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

sys.dont_write_bytecode = True

import pymupdf  # type: ignore
import yaml  # type: ignore

CHALLENGE_ROOT = Path(__file__).resolve().parent.parent
SUBMISSION_DIR = CHALLENGE_ROOT / "submission"
RUN_PIPELINE = SUBMISSION_DIR / "scripts" / "run_pipeline.py"
VERIFY_PACK = SUBMISSION_DIR / "scripts" / "verify_and_pack.py"


def _find_unicode_fonts() -> Tuple[Optional[str], Optional[str]]:
    """Find regular & bold TrueType fonts with Greek/math coverage on Windows or Linux."""
    reg_candidates = [
        r"C:\Windows\Fonts\arial.ttf",
        r"C:\Windows\Fonts\times.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    ]
    bold_candidates = [
        r"C:\Windows\Fonts\arialbd.ttf",
        r"C:\Windows\Fonts\timesbd.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    ]
    reg = next((p for p in reg_candidates if os.path.isfile(p)), None)
    bold = next((p for p in bold_candidates if os.path.isfile(p)), None)
    return reg, bold


def _add_running_hf(page: Any, page_no: int, fn_reg: str) -> None:
    page.insert_text((54, 34), "Journal of Scientific Parsing, Vol. 14, No. 3", fontname=fn_reg, fontsize=8.5)
    page.insert_text((54, 812), f"Copyright 2026 Scientific Press - Page {page_no}", fontname=fn_reg, fontsize=8.5)


def _draw_wrapped_lines(
    page: Any,
    x: float,
    y_start: float,
    lines: List[str],
    fontname: str,
    fontsize: float = 9.5,
    leading: float = 12.5,
) -> float:
    y = y_start
    for ln in lines:
        page.insert_text((x, y), ln, fontname=fontname, fontsize=fontsize)
        y += leading
    return y


def synthesize_two_column_paper(pdf_path: Path) -> None:
    """Create a realistic 3-page scientific paper exercising every parsing module."""
    reg_file, bold_file = _find_unicode_fonts()
    doc = pymupdf.open()

    def register_fonts(pg: Any) -> Tuple[str, str]:
        if reg_file and bold_file:
            pg.insert_font(fontname="ureg", fontfile=reg_file)
            pg.insert_font(fontname="ubold", fontfile=bold_file)
            return "ureg", "ubold"
        return "helv", "hebo"

    # ==================== PAGE 1 ====================
    p1 = doc.new_page(width=595, height=842)
    freg, fbold = register_fonts(p1)
    _add_running_hf(p1, 1, freg)

    # Full-width spanning title, authors, affiliation, abstract, keywords
    p1.insert_text(
        (54, 82),
        "Layout-Faithful Multi-Column Parsing of Scientific Literature",
        fontname=fbold,
        fontsize=15.0,
    )
    p1.insert_text((54, 104), "Alice Chen, Bob Zhang, Carol Li", fontname=freg, fontsize=10.5)
    p1.insert_text(
        (54, 120),
        "Department of Computer Science, National Science University",
        fontname=freg,
        fontsize=9.0,
    )
    p1.insert_text((54, 146), "Abstract", fontname=fbold, fontsize=10.5)
    _draw_wrapped_lines(
        p1,
        54,
        162,
        [
            "Scientific PDFs mix full-width metadata headers with multi-column body prose, complex tables,",
            "and mathematical notation. We present a deterministic layout parser that reconstructs exact",
            "reading order, separates running headers and footers, and anchors every block to page coordinates.",
        ],
        fontname=freg,
        fontsize=9.5,
        leading=12.5,
    )
    p1.insert_text(
        (54, 206),
        "Keywords: PDF parsing, multi-column layout, table reconstruction, provenance",
        fontname=freg,
        fontsize=9.0,
    )

    # Left Column (x=54..280)
    p1.insert_text((54, 240), "1 Introduction", fontname=fbold, fontsize=11.0)
    y_l = _draw_wrapped_lines(
        p1,
        54,
        258,
        [
            "LEFT_COL_SENTINEL_START Modern literature",
            "pipelines require faithful extraction of computa-",
            "tional methods from multi-column journals.",
            "Naive text dumps frequently scramble columns",
            "and pollute prose with page headers.",
        ],
        fontname=freg,
        fontsize=9.5,
        leading=12.5,
    )

    # Line with real chemical subscript H_{2}O and superscript x^{2} and Greek alpha/beta
    y_chem = y_l + 10
    p1.insert_text((54, y_chem), "Reaction solvent H", fontname=freg, fontsize=9.5)
    p1.insert_text((135, y_chem + 2.5), "2", fontname=freg, fontsize=6.5)
    p1.insert_text((140, y_chem), "O scales as x", fontname=freg, fontsize=9.5)
    p1.insert_text((198, y_chem - 3.5), "2", fontname=freg, fontsize=6.5)
    p1.insert_text((204, y_chem), " with α and β.", fontname=freg, fontsize=9.5)

    # Paragraph in Col 0 that continues seamlessly into top of Col 1 (no terminal period!)
    _draw_wrapped_lines(
        p1,
        54,
        y_chem + 24,
        [
            "To evaluate column continuity, this concluding",
            "paragraph at the bottom of the left column",
            "intentionally flows without punctuation across",
        ],
        fontname=freg,
        fontsize=9.5,
        leading=12.5,
    )

    # Footnote rule and footnote at bottom of Col 0
    p1.draw_line((54, 738), (180, 738), width=0.7)
    p1.insert_text((54, 752), "* Corresponding author: alice@nsu.edu", fontname=freg, fontsize=7.8)

    # Right Column (x=312..540)
    # Continuation of left column paragraph (starts lowercase!)
    y_r = _draw_wrapped_lines(
        p1,
        312,
        240,
        [
            "into the top of the right column so the",
            "reading order engine confirms LEFT_TO_RIGHT",
            "continuity without column interleaving.",
        ],
        fontname=freg,
        fontsize=9.5,
        leading=12.5,
    )

    p1.insert_text((312, y_r + 14), "1.1 Mathematical Formulation", fontname=fbold, fontsize=10.5)
    y_r = _draw_wrapped_lines(
        p1,
        312,
        y_r + 32,
        [
            "RIGHT_COL_SENTINEL_MID The energy functional",
            "combines quadratic and linear response terms",
            "as expressed in the numbered equation below:",
        ],
        fontname=freg,
        fontsize=9.5,
        leading=12.5,
    )

    # Display numbered equation with Greek, superscript, subscript, and right-aligned (1)
    y_eq = y_r + 16
    p1.insert_text((322, y_eq), "E = αx", fontname=freg, fontsize=10.0)
    p1.insert_text((354, y_eq - 3.5), "2", fontname=freg, fontsize=6.5)
    p1.insert_text((360, y_eq), " + βH", fontname=freg, fontsize=10.0)
    p1.insert_text((388, y_eq + 2.5), "2", fontname=freg, fontsize=6.5)
    p1.insert_text((394, y_eq), "O ± Δ", fontname=freg, fontsize=10.0)
    p1.insert_text((518, y_eq), "(1)", fontname=freg, fontsize=10.0)

    # Figure box + Figure caption in right column
    p1.draw_rect(pymupdf.Rect(318, y_eq + 24, 530, y_eq + 95), width=0.8)
    p1.insert_text((365, y_eq + 62), "[Vector Schematic Placeholder]", fontname=freg, fontsize=8.5)
    y_cap = _draw_wrapped_lines(
        p1,
        312,
        y_eq + 112,
        [
            "Figure 1. Overview of the alternating spanning",
            "and multi-column band decomposition pipeline.",
        ],
        fontname=freg,
        fontsize=8.8,
        leading=11.5,
    )

    # End of Page 1 Col 1 paragraph continuing onto Page 2 Col 0!
    _draw_wrapped_lines(
        p1,
        312,
        y_cap + 18,
        [
            "Finally, the concluding sentence of page one",
            "demonstrates cross-page paragraph continuation",
            "that bridges directly over the page boundary",
        ],
        fontname=freg,
        fontsize=9.5,
        leading=12.5,
    )

    # ==================== PAGE 2 ====================
    p2 = doc.new_page(width=595, height=842)
    freg2, fbold2 = register_fonts(p2)
    _add_running_hf(p2, 2, freg2)

    # Upper 2-column band on Page 2
    y_p2l = _draw_wrapped_lines(
        p2,
        54,
        84,
        [
            "onto the second page without absorbing any",
            "running footer or header strings into prose.",
        ],
        fontname=freg2,
        fontsize=9.5,
        leading=12.5,
    )
    p2.insert_text((54, y_p2l + 14), "2 Experimental Results", fontname=fbold2, fontsize=11.0)
    _draw_wrapped_lines(
        p2,
        54,
        y_p2l + 32,
        [
            "We benchmarked our multi-column parser on",
            "both ruled grids and three-line academic",
            "tables across multiple page boundaries.",
            "Accuracy remained consistent on dense text.",
        ],
        fontname=freg2,
        fontsize=9.5,
        leading=12.5,
    )

    _draw_wrapped_lines(
        p2,
        312,
        84,
        [
            "Right-column discussion on page two verifies",
            "that upper two-column bands finish before",
            "full-width spanning tables located below.",
            "Table 1 reports precision, recall, and speed",
            "across three representative baseline systems.",
        ],
        fontname=freg2,
        fontsize=9.5,
        leading=12.5,
    )

    # Full-width spanning Table 1 (ruled grid table with vertical & horizontal lines)
    p2.insert_text(
        (54, 240),
        "Table 1. Quantitative evaluation of layout parsing methods.",
        fontname=fbold2,
        fontsize=9.5,
    )
    t1_xs = [54, 210, 320, 430, 540]
    t1_ys = [252, 276, 300, 324, 348]
    for y in t1_ys:
        p2.draw_line((t1_xs[0], y), (t1_xs[-1], y), width=0.8)
    for x in t1_xs:
        p2.draw_line((x, t1_ys[0]), (x, t1_ys[-1]), width=0.8)

    t1_rows = [
        ["Method", "Precision", "Recall", "Latency (ms)"],
        ["Naive Dump", "0.71", "0.68", "12.4"],
        ["Heuristic Col", "0.89", "0.86", "28.1"],
        ["Band-Gutter", "0.98", "0.97", "34.5"],
    ]
    for r_idx, row in enumerate(t1_rows):
        fn = fbold2 if r_idx == 0 else freg2
        y_txt = t1_ys[r_idx] + 16
        for c_idx, val in enumerate(row):
            p2.insert_text((t1_xs[c_idx] + 8, y_txt), val, fontname=fn, fontsize=9.0)

    p2.insert_text(
        (54, 364),
        "Note: All latency values measured on a single CPU core.",
        fontname=freg2,
        fontsize=8.2,
    )

    # Full-width spanning Table 2 (BOOKTABS three-line academic table — ZERO vertical lines!)
    # Positioned in lower half of Page 2, continued onto Page 3!
    p2.insert_text(
        (54, 520),
        "Table 2. Per-dataset parameter breakdown across benchmark splits.",
        fontname=fbold2,
        fontsize=9.5,
    )
    # Toprule, midrule, bottomrule
    p2.draw_line((54, 532), (540, 532), width=1.2)
    p2.draw_line((54, 556), (540, 556), width=0.7)
    p2.draw_line((54, 608), (540, 608), width=1.2)

    bt_cols = [64, 240, 420]
    bt_p2_rows = [
        ["Dataset", "Samples", "F1 Score"],
        ["D1-Physics", "120", "0.96"],
        ["D2-Chemistry", "145", "0.95"],
    ]
    bt_p2_ys = [548, 574, 598]
    for r_idx, row in enumerate(bt_p2_rows):
        fn = fbold2 if r_idx == 0 else freg2
        for c_idx, val in enumerate(row):
            p2.insert_text((bt_cols[c_idx], bt_p2_ys[r_idx]), val, fontname=fn, fontsize=9.5)

    # ==================== PAGE 3 ====================
    p3 = doc.new_page(width=595, height=842)
    freg3, fbold3 = register_fonts(p3)
    _add_running_hf(p3, 3, freg3)

    # Table 2 (continued) at top of Page 3 (booktabs style with repeated header)
    p3.insert_text(
        (54, 86),
        "Table 2 (continued). Per-dataset parameter breakdown across benchmark splits.",
        fontname=fbold3,
        fontsize=9.5,
    )
    p3.draw_line((54, 98), (540, 98), width=1.2)
    p3.draw_line((54, 122), (540, 122), width=0.7)
    p3.draw_line((54, 174), (540, 174), width=1.2)

    bt_p3_rows = [
        ["Dataset", "Samples", "F1 Score"],
        ["D3-Biology", "180", "0.97"],
        ["D4-Materials", "110", "0.94"],
    ]
    bt_p3_ys = [114, 140, 164]
    for r_idx, row in enumerate(bt_p3_rows):
        fn = fbold3 if r_idx == 0 else freg3
        for c_idx, val in enumerate(row):
            p3.insert_text((bt_cols[c_idx], bt_p3_ys[r_idx]), val, fontname=fn, fontsize=9.5)

    # Section 3 Discussion
    p3.insert_text((54, 218), "3 Discussion", fontname=fbold3, fontsize=11.0)
    _draw_wrapped_lines(
        p3,
        54,
        236,
        [
            "Combining horizontal-rule booktabs reconstruction with cross-page table stitching",
            "recovers complete four-dataset summaries without duplicating continuation headers.",
        ],
        fontname=freg3,
        fontsize=9.5,
        leading=12.5,
    )

    # References section
    p3.insert_text((54, 290), "References", fontname=fbold3, fontsize=11.0)
    _draw_wrapped_lines(
        p3,
        54,
        310,
        [
            "[1] Smith, J. and Lee, K. Multi-Column Layout Analysis in Scientific PDFs. J. Doc. 2023.",
            "[2] Wang, L. Booktabs Table Structure Recovery via Vector Rules. Proc. ICDAR 2024.",
            "[3] Patel, R. Provenance-Anchored Scientific Reading Workflows. SciBench 2025.",
        ],
        fontname=freg3,
        fontsize=9.0,
        leading=15.0,
    )

    doc.set_metadata({"title": "Layout-Faithful Multi-Column Parsing of Scientific Literature"})
    doc.save(str(pdf_path))
    doc.close()


def synthesize_scanned_image_only_pdf(pdf_path: Path) -> None:
    """Render text onto a temporary PDF, rasterize to PNG, and wrap as a zero-text scanned PDF."""
    src = pymupdf.open()
    sp = src.new_page(width=595, height=842)
    sp.insert_text((72, 100), "SCANNED ARCHIVAL MANUSCRIPT (1987)", fontsize=16)
    sp.insert_text((72, 140), "This page contains only raster image pixels and zero embedded PDF text.", fontsize=11)
    pix = sp.get_pixmap(dpi=150)
    png_bytes = pix.tobytes("png")
    src.close()

    dst = pymupdf.open()
    dp = dst.new_page(width=595, height=842)
    dp.insert_image(dp.rect, stream=png_bytes)
    dst.save(str(pdf_path))
    dst.close()


def synthesize_encrypted_pdf(pdf_path: Path) -> None:
    doc = pymupdf.open()
    p = doc.new_page(width=595, height=842)
    p.insert_text((72, 100), "Confidential encrypted content.", fontsize=12)
    doc.save(
        str(pdf_path),
        encryption=pymupdf.PDF_ENCRYPT_AES_256,
        user_pw="secret123",
        owner_pw="owner123",
    )
    doc.close()


def _run_cmd(args: List[str]) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return subprocess.run(args, capture_output=True, text=True, env=env, timeout=120, check=False)


def test_case_a_two_column_paper(tmp: Path) -> None:
    print("[TEST A] Multi-page 2-column scientific paper end-to-end...")
    case_dir = tmp / "case_a_input"
    work_dir = tmp / "case_a_work"
    out_dir = tmp / "case_a_output"
    case_dir.mkdir(parents=True)

    pdf_path = case_dir / "paper_2col.pdf"
    synthesize_two_column_paper(pdf_path)

    custom_contract = {
        "format": "json",
        "deliverable_version": "v2-test",
        "custom_evaluator_tag": "reading-01-strict",
        "required_fields": ["case_id", "status", "parsed_result", "sources", "uncertainty", "change_records"],
    }
    case_json = case_dir / "case.json"
    case_json.write_text(
        json.dumps(
            {
                "case_id": "test-case-a-2col",
                "inputs": {"pdf": "paper_2col.pdf"},
                "output_contract": custom_contract,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    task_md = case_dir / "task.md"
    task_md.write_text("Parse paper_2col.pdf completely with exact anchors and table stitching.\n", encoding="utf-8")

    proc = _run_cmd([
        sys.executable, str(RUN_PIPELINE),
        "--case", str(case_json),
        "--task", str(task_md),
        "--work-dir", str(work_dir),
        "--output-dir", str(out_dir),
    ])
    assert proc.returncode == 0, f"Pipeline failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"

    # Verify validate-only passes
    vproc = _run_cmd([
        sys.executable, str(VERIFY_PACK),
        "--case", str(case_json),
        "--output-dir", str(out_dir),
        "--validate-only",
    ])
    assert vproc.returncode == 0, f"validate-only failed:\n{vproc.stdout}\n{vproc.stderr}"

    result = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
    parsed = json.loads((out_dir / "parsed_document.json").read_text(encoding="utf-8"))
    tables_doc = json.loads((out_dir / "tables.json").read_text(encoding="utf-8"))
    md_text = (out_dir / "parsed_document.md").read_text(encoding="utf-8")

    # 1. Contract preservation & decoupled statuses
    assert result["case_id"] == "test-case-a-2col"
    assert result["output_contract"] == custom_contract
    assert result["deliverable_version"] == "v2-test"
    assert result["custom_evaluator_tag"] == "reading-01-strict"
    assert result["parse_status"] == "ok", f"Expected parse_status=ok, got {result.get('parse_status')}"
    assert result["case_status"] == "complete", f"Expected case_status=complete, got {result.get('case_status')}: {result.get('status_reason')}"
    assert result["status"] == "completed", f"Expected completed, got {result['status']}: {result['uncertainty']}"
    assert result["missing_information"] == [], f"Expected empty missing_information, got {result['missing_information']}"
    assert len(result["sources"]) >= 1
    assert len(result["change_records"]) >= 5

    # Verify judge-readable document_structure & 9-check verification block
    ds_obj = result.get("document_structure") or {}
    for req_ds in (
        "title", "authors", "has_abstract", "section_tree", "figure_captions",
        "tables_summary", "equation_count", "equation_pages", "reference_count",
        "reference_pages", "stripped_headers_footers",
    ):
        assert req_ds in ds_obj, f"Missing document_structure.{req_ds}"
    assert ds_obj["has_abstract"] is True
    assert any(t.get("is_cross_page") is True for t in ds_obj["tables_summary"]), f"Cross-page table missing in document_structure: {ds_obj['tables_summary']}"
    assert len(ds_obj["stripped_headers_footers"]) >= 2, f"Expected stripped headers/footers in document_structure: {ds_obj}"

    verif = result.get("verification") or {}
    for vkey in (
        "required_fields", "contract_coverage", "placeholder_leak_free",
        "page_range_validity", "verbatim_quote_grounding", "numeric_grounding",
        "table_structure_consistency", "missing_info_declared", "cross_engine_sanity",
    ):
        assert vkey in verif and verif[vkey]["status"] == "pass", f"Verification check {vkey} failed: {verif.get(vkey)}"

    # 2. Reading order (no column interleaving)
    assert result["audit_summary"]["metrics"]["interleave_violations"] == 0
    assert result["audit_summary"]["metrics"]["bad_anchors"] == 0
    pos_left = md_text.find("LEFT_COL_SENTINEL_START")
    pos_right = md_text.find("RIGHT_COL_SENTINEL_MID")
    assert pos_left != -1 and pos_right != -1 and pos_left < pos_right, "Column reading order violated!"
    # Left column continuation must appear before right column heading 1.1
    pos_flow = md_text.find("intentionally flows without punctuation")
    pos_cont = md_text.find("into the top of the right column")
    assert pos_flow != -1 and pos_cont != -1 and pos_flow < pos_cont < pos_right

    # 3. Running header/footer separation
    assert result["audit_summary"]["metrics"]["leaked_running"] == 0
    assert len(parsed["running_elements"]) >= 6, f"Expected >=6 running elements, got {len(parsed['running_elements'])}"
    body_text_all = "\n".join(b["text"] for b in parsed["blocks"] if b["role"] == "body")
    assert "Journal of Scientific Parsing" not in body_text_all, "Running header leaked into body!"
    assert "Copyright 2026 Scientific Press" not in body_text_all, "Running footer leaked into body!"

    # 4. De-hyphenation, super/subscript, and Greek symbols
    assert "computational" in body_text_all, "Cross-line hyphenation was not repaired!"
    assert "H_{2}O" in body_text_all, f"Subscript H_{{2}}O missing in body:\n{body_text_all}"
    assert "x^{2}" in body_text_all, f"Superscript x^{{2}} missing in body:\n{body_text_all}"
    assert "α" in body_text_all and "β" in body_text_all, "Greek symbols missing in body!"

    # 5. Cross-column & cross-page paragraph stitching
    stitched_p = parsed["stitched_paragraphs"]
    assert len(stitched_p) >= 2, f"Expected >=2 stitched paragraphs (cross-col + cross-page), got {stitched_p}"
    assert any(sp["page_span"] == [1, 2] for sp in stitched_p), f"Cross-page paragraph stitch missing: {stitched_p}"

    # 6. Metadata & hierarchical sections
    meta = parsed["metadata"]
    assert meta["title"] and "Layout-Faithful Multi-Column Parsing" in meta["title"]
    assert meta["authors"] and "Alice Chen" in meta["authors"]
    assert meta["abstract"] and "deterministic layout parser" in meta["abstract"]
    assert len(meta["keywords"]) >= 3

    secs = parsed["sections"]
    sec_headings = [(s["number"], s["heading"], s["level"]) for s in secs]
    assert any(n == "1" and "Introduction" in h and l == 1 for n, h, l in sec_headings), f"Missing sec 1: {sec_headings}"
    assert any(n == "1.1" and "Mathematical Formulation" in h and l == 2 for n, h, l in sec_headings), f"Missing sec 1.1: {sec_headings}"
    assert any(n == "2" and "Experimental Results" in h and l == 1 for n, h, l in sec_headings), f"Missing sec 2: {sec_headings}"
    assert any(s.get("is_references") for s in secs), f"Missing References section: {sec_headings}"

    # 7. Tables (ruled Table 1 + booktabs Table 2 + cross-page stitched Table 2)
    tables = tables_doc["tables"]
    assert len(tables) == 3, f"Expected EXACTLY 3 page table segments (T1, T2 p2, T2 p3), got {len(tables)}: {tables}"
    assert tables_doc.get("missing_table_segment_count", 0) == 0, f"Unexpected missing_table_segments: {tables_doc.get('missing_table_segments')}"
    t1 = next((t for t in tables if t.get("table_number") == "1"), None)
    assert t1 is not None, f"Table 1 not matched to caption: {tables}"
    assert t1["col_count"] == 4, f"Spurious stroke column not pruned in Table 1! Got {t1['col_count']} cols: {t1['matrix']}"
    assert t1["row_count"] == 4
    flat_t1 = " ".join(" ".join(r) for r in t1["matrix"])
    assert "0.98" in flat_t1 and "12.4" in flat_t1 and "Latency (ms)" in flat_t1 and "Band-Gutter" in flat_t1, (
        f"Decimal/hyphen fidelity lost in Table 1: {t1['matrix']}"
    )
    assert "<table>" in t1["html"] and "| Method |" in t1["markdown"]
    assert len(t1["footnotes"]) >= 1, "Table 1 footnote not associated!"

    stitched_t = tables_doc["stitched_tables"]
    assert len(stitched_t) == 1, f"Expected EXACTLY 1 cross-page stitched Table 2! Got {len(stitched_t)}: {stitched_t}"
    st2 = stitched_t[0]
    assert st2["page_span"] == [2, 3]
    flat_st2 = " ".join(" ".join(r) for r in st2["matrix"])
    for ds in ("D1-Physics", "D2-Chemistry", "D3-Biology", "D4-Materials", "0.96", "0.94", "F1 Score"):
        assert ds in flat_st2, f"Missing {ds} in stitched Table 2: {st2['matrix']}"
    # Ensure repeated continuation header row was deduplicated (1 header + 4 data rows = 5 rows!)
    assert st2["row_count"] == 5, f"Continuation header was not deduplicated! Got {st2['row_count']} rows: {st2['matrix']}"

    # 7b. Direct P0 regression check across PyMuPDF versions:
    # Even when find_tables() ONLY finds ruled Table 1 (PyMuPDF 1.24/1.25 behavior),
    # _detect_booktabs_tables_pymupdf MUST still recover booktabs Table 2 on Page 2!
    sys.path.insert(0, str(SUBMISSION_DIR / "scripts"))
    import table_extractor as _te
    _doc_p0 = pymupdf.open(str(pdf_path))
    try:
        _bt_sim = _te._detect_booktabs_tables_pymupdf(_doc_p0[1], [[54.0, 252.0, 540.0, 348.0]])
        assert len(_bt_sim) == 1, f"P0 regression: booktabs Table 2 dropped when ruled Table 1 in existing_boxes! Got {_bt_sim}"
        _bt_flat = " ".join(" ".join(r) for r in _bt_sim[0]["matrix"])
        assert "D1-Physics" in _bt_flat and "D2-Chemistry" in _bt_flat, f"P0 regression: missing D1/D2 in {_bt_sim[0]['matrix']}"
        # Also verify two same-width tables split cleanly even when existing_boxes=[]
        _bt_both = _te._detect_booktabs_tables_pymupdf(_doc_p0[1], [])
        assert len(_bt_both) == 2, f"Same-width multi-table split failed when existing_boxes=[]: got {len(_bt_both)}"
    finally:
        _doc_p0.close()

    # 8. Equations, figure captions, footnotes, references
    eqs = parsed["equations"]
    assert len(eqs) >= 1 and any(e.get("label") == "(1)" for e in eqs), f"Equation (1) missing: {eqs}"
    assert any("α" in e["expression"] and "x^{2}" in e["expression"] for e in eqs), f"Equation symbols lost: {eqs}"
    assert len(parsed["figure_captions"]) >= 1 and "Figure 1" in parsed["figure_captions"][0]["text"]
    assert len(parsed["footnotes"]) >= 1 and "alice@nsu.edu" in parsed["footnotes"][0]["text"]
    assert len(parsed["references"]) == 3, f"Expected 3 references, got {len(parsed['references'])}: {parsed['references']}"

    # 9. Test multi-backend fallback (poppler and pypdf) cleanly on same PDF
    for bk in ("poppler", "pypdf"):
        w_bk = tmp / f"case_a_work_{bk}"
        o_bk = tmp / f"case_a_out_{bk}"
        p_bk = _run_cmd([
            sys.executable, str(RUN_PIPELINE),
            "--case", str(case_json),
            "--task", str(task_md),
            "--work-dir", str(w_bk),
            "--output-dir", str(o_bk),
            "--force-backend", bk,
        ])
        assert p_bk.returncode == 0, f"Fallback backend {bk} failed:\n{p_bk.stdout}\n{p_bk.stderr}"
        res_bk = json.loads((o_bk / "result.json").read_text(encoding="utf-8"))
        assert res_bk["case_id"] == "test-case-a-2col"
        assert res_bk["output_contract"] == custom_contract
        if bk == "pypdf":
            assert any(u["category"] == "backend_fallback" for u in res_bk["uncertainty"])

    print("  PASS: Case A (2-col paper, booktabs + stitched tables, equations, anchors, poppler & pypdf fallbacks)")


def test_case_b_scanned_pdf(tmp: Path) -> None:
    print("[TEST B] Scanned image-only PDF triage & graceful OCR/crop fallback...")
    case_dir = tmp / "case_b_input"
    work_dir = tmp / "case_b_work"
    out_dir = tmp / "case_b_output"
    case_dir.mkdir(parents=True)

    pdf_path = case_dir / "scanned_only.pdf"
    synthesize_scanned_image_only_pdf(pdf_path)

    case_json = case_dir / "case.json"
    case_json.write_text(
        json.dumps(
            {
                "case_id": "test-case-b-scanned",
                "output_contract": {"schema_tag": "scan-check-1", "required_fields": ["case_id", "status", "uncertainty"]},
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    proc = _run_cmd([
        sys.executable, str(RUN_PIPELINE),
        "--case", str(case_json),
        "--work-dir", str(work_dir),
        "--output-dir", str(out_dir),
    ])
    assert proc.returncode == 0, f"Case B failed:\n{proc.stdout}\n{proc.stderr}"

    triage = json.loads((out_dir / "triage_report.json").read_text(encoding="utf-8"))
    result = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
    ocr = json.loads((work_dir / "ocr" / "ocr_results.json").read_text(encoding="utf-8"))

    assert triage["pages"][0]["classification"] == "scanned_image_only"
    assert 1 in triage["summary"]["needs_ocr_pages"]
    assert (out_dir / "previews" / "page_1_render_300dpi.png").is_file(), "300-DPI PNG preview was not rendered!"
    assert result["case_id"] == "test-case-b-scanned"
    assert result["schema_tag"] == "scan-check-1"
    if not ocr["ocr_available"]:
        assert result["status"] == "partial"
        assert any(u["category"] == "image_only" and u["page"] == 1 for u in result["uncertainty"])
        assert ocr["pages"][0]["text"] == "", "Must not fabricate text when OCR engine is unavailable!"
    else:
        assert ocr["pages"][0]["status"] in ("reported", "ocr_low_confidence", "image_only")

    print("  PASS: Case B (scanned image-only triage, 300-DPI PNG preview, honest uncertainty)")


def test_case_c_corrupted_and_encrypted(tmp: Path) -> None:
    print("[TEST C] Corrupted & password-encrypted PDFs...")
    # C1: Corrupted file
    c1_in = tmp / "case_c1_in"
    c1_in.mkdir(parents=True)
    (c1_in / "corrupt.pdf").write_bytes(b"NOT A VALID PDF HEADER 0123456789")
    c1_case = c1_in / "case.json"
    c1_case.write_text(
        json.dumps({"case_id": "test-case-c1-corrupt", "output_contract": {"contract_id": "c1"}}),
        encoding="utf-8",
    )
    p1 = _run_cmd([
        sys.executable, str(RUN_PIPELINE),
        "--case", str(c1_case),
        "--work-dir", str(tmp / "c1_work"),
        "--output-dir", str(tmp / "c1_out"),
    ])
    assert p1.returncode == 0, f"Case C1 crashed:\n{p1.stdout}\n{p1.stderr}"
    r1 = json.loads((tmp / "c1_out" / "result.json").read_text(encoding="utf-8"))
    assert r1["parse_status"] == "failed"
    assert r1["case_status"] == "blocked"
    assert r1["status"] == "blocked"
    assert len(r1["missing_information"]) >= 1
    assert r1["case_id"] == "test-case-c1-corrupt"
    assert r1["output_contract"] == {"contract_id": "c1"}
    assert any(u["category"] == "encrypted_or_blocked" for u in r1["uncertainty"])

    # C2: AES-256 encrypted PDF
    c2_in = tmp / "case_c2_in"
    c2_in.mkdir(parents=True)
    synthesize_encrypted_pdf(c2_in / "locked.pdf")
    c2_case = c2_in / "case.json"
    c2_case.write_text(
        json.dumps({"case_id": "test-case-c2-encrypted", "output_contract": {"contract_id": "c2"}}),
        encoding="utf-8",
    )
    p2 = _run_cmd([
        sys.executable, str(RUN_PIPELINE),
        "--case", str(c2_case),
        "--work-dir", str(tmp / "c2_work"),
        "--output-dir", str(tmp / "c2_out"),
    ])
    assert p2.returncode == 0, f"Case C2 crashed:\n{p2.stdout}\n{p2.stderr}"
    r2 = json.loads((tmp / "c2_out" / "result.json").read_text(encoding="utf-8"))
    t2 = json.loads((tmp / "c2_out" / "triage_report.json").read_text(encoding="utf-8"))
    assert t2["needs_password"] is True
    assert r2["parse_status"] == "failed"
    assert r2["case_status"] == "blocked"
    assert r2["status"] == "blocked"
    assert len(r2["missing_information"]) >= 1
    assert r2["case_id"] == "test-case-c2-encrypted"
    assert r2["output_contract"] == {"contract_id": "c2"}
    assert any(u["category"] == "encrypted_or_blocked" for u in r2["uncertainty"])

    print("  PASS: Case C (corrupted & AES-256 encrypted PDFs handled honestly as blocked)")


def test_case_d_harbor_compliance() -> Dict[str, Any]:
    print("[TEST D] Strict Harbor submission/ compliance audit...")
    assert SUBMISSION_DIR.is_dir(), "submission/ directory missing!"

    all_entries = list(SUBMISSION_DIR.rglob("*"))
    files: List[Path] = []
    for entry in all_entries:
        assert not entry.is_symlink(), f"Forbidden symlink inside submission/: {entry}"
        assert "__pycache__" not in entry.parts, f"Forbidden __pycache__ inside submission/: {entry}"
        if entry.is_file():
            assert entry.suffix.lower() != ".pyc", f"Forbidden .pyc file: {entry}"
            files.append(entry)

    assert len(files) <= 50, f"Too many files in submission/: {len(files)} > 50"

    total_bytes = 0
    max_file_bytes = 0
    forbidden_patterns = [
        re.compile(r"d:\\game", re.IGNORECASE),
        re.compile(r"d:/game", re.IGNORECASE),
        re.compile(r"c:\\users\\", re.IGNORECASE),
        re.compile(r"/app/submission", re.IGNORECASE),
    ]

    for fp in files:
        raw = fp.read_bytes()
        sz = len(raw)
        total_bytes += sz
        max_file_bytes = max(max_file_bytes, sz)
        assert sz <= 500 * 1024, f"File exceeds 500 KB: {fp} ({sz} bytes)"
        assert b"\x00" not in raw, f"Binary NUL byte found in {fp}"
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise AssertionError(f"Non-UTF-8 file in submission/: {fp}: {exc}") from exc

        for pat in forbidden_patterns:
            assert not pat.search(text), f"Forbidden hardcoded path {pat.pattern} found in {fp}"

        if fp.suffix.lower() == ".json":
            json.loads(text)

    assert total_bytes <= 2 * 1024 * 1024, f"Total submission size exceeds 2 MB: {total_bytes} bytes"

    # Validate SKILL.md YAML frontmatter, canonical skeleton, lean size & zero --strict export block
    skill_md_path = SUBMISSION_DIR / "SKILL.md"
    skill_md = skill_md_path.read_text(encoding="utf-8")
    skill_lines = len(skill_md.splitlines())
    skill_bytes = skill_md_path.stat().st_size
    assert 90 <= skill_lines <= 115, f"SKILL.md lines out of 90-115 target: {skill_lines}"
    assert skill_bytes <= int(9.5 * 1024), f"SKILL.md exceeds 9.5 KB: {skill_bytes}"
    assert "--strict" not in skill_md, "SKILL.md must not contain --strict export blocking!"
    for heading in ("## Workflow", "## Validation", "## Failure modes", "## Budget & Degradation Guardrails"):
        assert heading in skill_md, f"SKILL.md missing canonical section heading: {heading}"
    allowed_exts = {".md", ".py", ".json", ".txt", ".yaml", ".yml"}
    for fp in files:
        assert fp.suffix.lower() in allowed_exts, f"Disallowed extension in submission/: {fp}"
    m = re.match(r"^---\s*\n(.*?)\n---\s*\n", skill_md, re.DOTALL)
    assert m is not None, "SKILL.md missing YAML frontmatter!"
    fm = yaml.safe_load(m.group(1))
    assert isinstance(fm, dict)
    assert fm.get("name") == "literature-document-parsing"
    assert isinstance(fm.get("description"), str) and len(fm["description"].strip()) >= 40
    assert "Not for" in fm["description"], "SKILL.md frontmatter description must include explicit negative exclusions ('Not for ...')!"

    # Verify every script under submission/scripts/ disables bytecode writing before local imports
    for py_fp in sorted((SUBMISSION_DIR / "scripts").glob("*.py")):
        py_src = py_fp.read_text(encoding="utf-8")
        assert "sys.dont_write_bytecode = True" in py_src, f"Missing sys.dont_write_bytecode = True in {py_fp}"

    # Verify illustrative example carries explicit non-answer tags & new schema keys
    ex_res = json.loads((SUBMISSION_DIR / "examples" / "example_result.json").read_text(encoding="utf-8"))
    assert ex_res.get("is_illustrative_example") is True
    assert isinstance(ex_res.get("example_notice"), str) and "illustrative" in ex_res["example_notice"].lower()
    for ex_k in ("parse_status", "case_status", "document_structure", "verification", "missing_information"):
        assert ex_k in ex_res, f"example_result.json missing updated key: {ex_k}"

    # Check GITHUB_URL.txt exists
    gh = (SUBMISSION_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").strip().splitlines()
    assert len(gh) >= 1 and gh[0].startswith("https://github.com/")

    metrics = {
        "file_count": len(files),
        "total_bytes": total_bytes,
        "max_file_bytes": max_file_bytes,
        "skill_md_lines": skill_lines,
        "skill_md_bytes": skill_bytes,
        "skill_md_strict_count": skill_md.count("--strict"),
        "skill_name": fm["name"],
    }
    print(
        f"  PASS: Case D (Harbor compliance: {metrics['file_count']} files <= 50, "
        f"{metrics['total_bytes']} bytes <= 2 MB, max file {metrics['max_file_bytes']} bytes <= 500 KB, "
        f"SKILL.md={metrics['skill_md_lines']} lines / {metrics['skill_md_bytes']} B / 0 --strict)"
    )
    return metrics


def synthesize_raster_table_and_garble_pdf(pdf_path: Path) -> None:
    """Create a 2-page PDF: Page 1 has a raster image-only table; Page 2 has garbled CID/PUA text."""
    # Render a small raster table image
    tsrc = pymupdf.open()
    tp = tsrc.new_page(width=400, height=120)
    tp.draw_rect(pymupdf.Rect(10, 10, 390, 110), width=1.0)
    tp.draw_line((10, 40), (390, 40), width=0.8)
    tp.insert_text((20, 30), "Peak   Wavelength(nm)   Intensity", fontsize=11)
    tp.insert_text((20, 70), "P1     412.5            0.88", fontsize=11)
    tp.insert_text((20, 95), "P2     528.1            0.64", fontsize=11)
    tbl_png = tp.get_pixmap(dpi=150).tobytes("png")
    tsrc.close()

    doc = pymupdf.open()
    # Page 1: born-digital prose + Table 3 caption + raster table image
    p1 = doc.new_page(width=595, height=842)
    p1.insert_text((54, 72), "1 Optical Measurements", fontsize=12)
    p1.insert_text((54, 96), "Spectroscopic data are summarized in the embedded raster Table 3 below.", fontsize=10)
    p1.insert_text((54, 130), "Table 3. Rasterized spectroscopic peak measurements.", fontsize=10)
    p1.insert_image(pymupdf.Rect(54, 145, 454, 265), stream=tbl_png)

    # Page 2: garbled CID / replacement-char text
    p2 = doc.new_page(width=595, height=842)
    p2.insert_text((54, 72), "2 Corrupted Font Appendix", fontsize=12)
    p2.insert_text(
        (54, 100),
        "Unmapped stream (cid:12) (cid:45) (cid:89) (cid:102) (cid:105) unreadable glyphs.",
        fontsize=10,
    )
    doc.save(str(pdf_path))
    doc.close()


def test_case_e_raster_table_and_garble(tmp: Path) -> None:
    print("[TEST E] Image-only raster table & garbled CID font detection...")
    c_in = tmp / "case_e_in"
    c_work = tmp / "case_e_work"
    c_out = tmp / "case_e_out"
    c_in.mkdir(parents=True)

    pdf_path = c_in / "raster_and_garble.pdf"
    synthesize_raster_table_and_garble_pdf(pdf_path)
    case_json = c_in / "case.json"
    case_json.write_text(
        json.dumps({"case_id": "test-case-e-edge", "output_contract": {"edge_check": True}}),
        encoding="utf-8",
    )

    proc = _run_cmd([
        sys.executable, str(RUN_PIPELINE),
        "--case", str(case_json),
        "--work-dir", str(c_work),
        "--output-dir", str(c_out),
    ])
    assert proc.returncode == 0, f"Case E failed:\n{proc.stdout}\n{proc.stderr}"

    triage = json.loads((c_out / "triage_report.json").read_text(encoding="utf-8"))
    tables_doc = json.loads((c_out / "tables.json").read_text(encoding="utf-8"))
    result = json.loads((c_out / "result.json").read_text(encoding="utf-8"))

    # Page 1 raster table honesty check
    img_tables = [t for t in tables_doc["tables"] if t.get("extraction_mode") == "image_only"]
    assert len(img_tables) == 1, f"Expected 1 image_only raster table, got {tables_doc['tables']}"
    assert img_tables[0]["requires_visual_or_ocr_verification"] is True
    assert img_tables[0]["matrix"] == [], "Must not fabricate cells for raster table!"
    assert img_tables[0]["crop_path"] and Path(img_tables[0]["crop_path"]).is_file()

    # Page 2 garbled font detection check
    assert triage["pages"][1]["classification"] == "garbled_font"
    assert 2 in triage["summary"]["garbled_pages"]
    assert result["status"] == "partial"
    cats = {u["category"] for u in result["uncertainty"]}
    assert "image_only" in cats and "garbled_glyph" in cats, f"Expected both image_only and garbled_glyph in {cats}"
    assert result["output_contract"] == {"edge_check": True}
    print("  PASS: Case E (raster table crop + zero cell fabrication + garbled CID font detection)")


def test_case_f_v3_contract_mapping_mirror_and_patch(tmp: Path) -> None:
    print("[TEST F] V3 flat/JSON-Schema output_contract mapping, zero placeholder leaks, mirroring & sparse patch...")
    c_in = tmp / "case_f_in"
    c_work = tmp / "case_f_work"
    c_out = tmp / "case_f_out"
    c_in.mkdir(parents=True)

    pdf_path = c_in / "paper.pdf"
    synthesize_two_column_paper(pdf_path)
    orig_contract = {
        "deliverable_version": "v3-test",
        "sections": "章节结构",
        "tables": "array",
        "equations": "公式列表",
        "reading_answer": "string",
    }
    case_json = c_in / "case.json"
    case_json.write_text(
        json.dumps({"case_id": "test-case-f-contract", "output_contract": orig_contract}, ensure_ascii=False),
        encoding="utf-8",
    )
    task_md = c_in / "task.md"
    task_md.write_text(
        "请解析论文并保存完整报告至 `/app/output/custom_summary.md`，同时导出表格到 `/app/output/extracted_tables.csv`。\n",
        encoding="utf-8",
    )

    proc = _run_cmd([
        sys.executable, str(RUN_PIPELINE),
        "--case", str(case_json),
        "--task", str(task_md),
        "--work-dir", str(c_work),
        "--output-dir", str(c_out),
    ])
    assert proc.returncode == 0, f"Case F pipeline failed:\n{proc.stdout}\n{proc.stderr}"

    res = json.loads((c_out / "result.json").read_text(encoding="utf-8"))
    assert res["output_contract"] == orig_contract
    assert res["deliverable_version"] == "v3-test"
    assert isinstance(res["sections"], list) and len(res["sections"]) >= 3, f"sections not auto-mapped: {res.get('sections')}"
    assert isinstance(res["tables"], list) and len(res["tables"]) >= 1, f"tables not auto-mapped: {res.get('tables')}"
    assert isinstance(res["equations"], list) and len(res["equations"]) >= 1, f"equations not auto-mapped: {res.get('equations')}"
    assert res["sections"] != "章节结构" and res["tables"] != "array" and res["reading_answer"] != "string"
    assert (c_out / "custom_summary.md").is_file(), "Requested custom_summary.md was not auto-mirrored!"
    assert (c_out / "extracted_tables.csv").is_file(), "Requested extracted_tables.csv was not auto-mirrored!"
    assert (c_out / "audit_report.md").is_file(), "audit_report.md missing!"
    assert (c_out / "result.json").stat().st_size <= 60 * 1024, "result.json exceeded 60 KB!"

    # Now apply sparse patch for bespoke reading_answer
    patch_file = c_work / "contract_patch.json"
    patch_file.write_text(
        json.dumps({"reading_answer": "Verified answer grounded at [p1|p1_b1]."}, ensure_ascii=False),
        encoding="utf-8",
    )
    p_patch = _run_cmd([
        sys.executable, str(VERIFY_PACK),
        "--case", str(case_json),
        "--output-dir", str(c_out),
        "--patch-existing",
        "--contract-values", str(patch_file),
    ])
    assert p_patch.returncode == 0, f"Sparse patch failed:\n{p_patch.stdout}\n{p_patch.stderr}"
    res2 = json.loads((c_out / "result.json").read_text(encoding="utf-8"))
    assert res2["reading_answer"] == "Verified answer grounded at [p1|p1_b1]."

    p_val = _run_cmd([
        sys.executable, str(VERIFY_PACK),
        "--case", str(case_json),
        "--output-dir", str(c_out),
        "--validate-only",
    ])
    assert p_val.returncode == 0, f"Case F validate-only failed:\n{p_val.stdout}\n{p_val.stderr}"

    # Also test JSON Schema output_contract
    c2_in = tmp / "case_f2_in"
    c2_work = tmp / "case_f2_work"
    c2_out = tmp / "case_f2_out"
    c2_in.mkdir(parents=True)
    synthesize_two_column_paper(c2_in / "paper2.pdf")
    schema_contract = {
        "type": "object",
        "required": ["paper_title", "extracted_tables", "document_markdown"],
        "properties": {
            "paper_title": {"type": "string"},
            "extracted_tables": {"type": "array"},
            "document_markdown": {"type": "string"},
        },
    }
    c2_json = c2_in / "case.json"
    c2_json.write_text(json.dumps({"case_id": "test-case-f2-schema", "output_contract": schema_contract}), encoding="utf-8")
    p2 = _run_cmd([sys.executable, str(RUN_PIPELINE), "--case", str(c2_json), "--work-dir", str(c2_work), "--output-dir", str(c2_out)])
    assert p2.returncode == 0, f"Case F2 failed:\n{p2.stdout}\n{p2.stderr}"
    r2 = json.loads((c2_out / "result.json").read_text(encoding="utf-8"))
    assert isinstance(r2["paper_title"], str) and "Layout-Faithful" in r2["paper_title"]
    assert isinstance(r2["extracted_tables"], list) and len(r2["extracted_tables"]) >= 1
    assert isinstance(r2["document_markdown"], str) and len(r2["document_markdown"]) > 100
    assert r2["output_contract"] == schema_contract
    print("  PASS: Case F (flat & JSON-Schema contract mapping, zero placeholder leaks, file mirroring, sparse patch)")


def test_case_g_multi_pdf_corpus(tmp: Path) -> None:
    print("[TEST G] Multi-PDF corpus parsing...")
    c_in = tmp / "case_g_in"
    c_work = tmp / "case_g_work"
    c_out = tmp / "case_g_out"
    c_in.mkdir(parents=True)

    synthesize_two_column_paper(c_in / "paper_alpha.pdf")
    synthesize_raster_table_and_garble_pdf(c_in / "paper_beta.pdf")
    case_json = c_in / "case.json"
    case_json.write_text(
        json.dumps({"case_id": "test-case-g-multipdf", "output_contract": {"documents": "array"}}),
        encoding="utf-8",
    )
    proc = _run_cmd([
        sys.executable, str(RUN_PIPELINE),
        "--case", str(case_json),
        "--work-dir", str(c_work),
        "--output-dir", str(c_out),
    ])
    assert proc.returncode == 0, f"Case G failed:\n{proc.stdout}\n{proc.stderr}"
    res = json.loads((c_out / "result.json").read_text(encoding="utf-8"))
    assert len(res["documents"]) == 2, f"Expected 2 documents, got {len(res['documents'])}"
    assert len(res["sources"]) == 2, f"Expected 2 sources, got {len(res['sources'])}"
    assert res["summary"]["document_count"] == 2
    print("  PASS: Case G (multi-PDF corpus parsed & indexed cleanly)")


def test_case_h_polymorphic_non_pdf_no_fake_pages(tmp: Path) -> None:
    print("[TEST H] Polymorphic JATS XML, material.json & inline case text (zero fake p.1)...")
    # H1: JATS XML (including nested <p> inside <caption> and <fn>, <fig>, <disp-formula>)
    h1_in = tmp / "case_h1_in"
    h1_work = tmp / "case_h1_work"
    h1_out = tmp / "case_h1_out"
    h1_in.mkdir(parents=True)
    jats_xml = """<?xml version="1.0" encoding="UTF-8"?>
<article>
  <front>
    <article-meta>
      <title-group><article-title>Catalytic CO<sub>2</sub> Reduction on Cu<sub>2</sub>O</article-title></title-group>
      <contrib-group>
        <contrib contrib-type="author"><name><surname>Wang</surname><given-names>Lin</given-names></name></contrib>
      </contrib-group>
      <abstract><p id="abs-p1">We report Faradaic efficiency of 84.2% at -0.9 V vs RHE.</p></abstract>
    </article-meta>
  </front>
  <body>
    <sec id="sec-methods">
      <title>Methods</title>
      <p id="p-m1">Electrodes were annealed at 450 C in H<sub>2</sub>/Ar for 2 h with potential 10<sup>-3</sup> A.<fn id="fn-inline"><p id="fn-inline-p1">Inline footnote note must not duplicate into body.</p></fn> Tail prose after footnote.</p>
      <disp-formula id="eq-1"><label>(1)</label><tex-math>FE = Q_{prod} / Q_{tot}</tex-math></disp-formula>
      <table-wrap id="tab1">
        <label>Table 1</label>
        <caption><title>Performance</title><p id="cap-t1-p1">Catalyst performance metrics.</p></caption>
        <table>
          <tr><th>Catalyst</th><th>FE (%)</th></tr>
          <tr><td>Cu2O-450</td><td>84.2</td></tr>
        </table>
        <table-wrap-foot>
          <fn id="tfn1"><p id="tfn1-p1">Table footnote measured at 298 K.</p></fn>
        </table-wrap-foot>
      </table-wrap>
      <fig id="fig1">
        <label>Figure 1</label>
        <caption><p id="cap-f1-p1">SEM micrograph of Cu<sub>2</sub>O catalysts.</p></caption>
      </fig>
    </sec>
  </body>
</article>
"""
    (h1_in / "article.xml").write_text(jats_xml, encoding="utf-8")
    h1_case = h1_in / "case.json"
    h1_case.write_text(
        json.dumps({"case_id": "test-case-h1-jats", "output_contract": {"sections": "章节结构", "tables": "array"}}),
        encoding="utf-8",
    )
    p1 = _run_cmd([sys.executable, str(RUN_PIPELINE), "--case", str(h1_case), "--work-dir", str(h1_work), "--output-dir", str(h1_out)])
    assert p1.returncode == 0, f"Case H1 failed:\n{p1.stdout}\n{p1.stderr}"
    r1 = json.loads((h1_out / "result.json").read_text(encoding="utf-8"))
    pd1 = json.loads((h1_out / "parsed_document.json").read_text(encoding="utf-8"))
    assert r1["status"] == "completed", f"Expected completed on clean JATS XML, got {r1['status']}"
    assert "CO_{2}" in (pd1["metadata"]["title"] or ""), f"Subscript not preserved: {pd1['metadata']}"
    body_blocks_h1 = [b for b in pd1["blocks"] if b.get("role") == "body"]
    pm1 = next((b for b in body_blocks_h1 if b.get("paragraph_id") == "p-m1"), None)
    assert pm1 is not None, f"p-m1 paragraph_id dropped: {body_blocks_h1}"
    assert "10^{{-3}}" not in pm1["text"] and "10^{-3}" in pm1["text"]
    assert "Tail prose after footnote." in pm1["text"], f"Tail prose after inline <fn> lost: {pm1['text']}"
    assert "Inline footnote note" not in pm1["text"], f"Inline <fn><p> duplicated into body prose: {pm1['text']}"
    all_body_prose_h1 = " ".join(b["text"] for b in body_blocks_h1)
    assert "Catalyst performance metrics." not in all_body_prose_h1, "Table <caption><p> duplicated into body blocks!"
    assert "SEM micrograph" not in all_body_prose_h1, "Figure <caption><p> duplicated into body blocks!"
    assert "Table footnote measured at 298 K." not in all_body_prose_h1, "<table-wrap-foot><fn><p> duplicated into body blocks!"
    assert len(pd1["footnotes"]) == 2, f"Expected 2 JATS footnotes without duplication, got {pd1['footnotes']}"
    assert {fn["paragraph_id"] for fn in pd1["footnotes"]} == {"fn-inline", "tfn1"}
    assert len(pd1["figure_captions"]) == 1 and pd1["figure_captions"][0]["paragraph_id"] == "fig1"
    assert "Cu_{2}O" in pd1["figure_captions"][0]["caption"]
    assert len(pd1["equations"]) == 1 and pd1["equations"][0]["paragraph_id"] == "eq-1"
    # Verify page_pdf_index is ALWAYS None across EVERY non-PDF collection
    for coll_key in ("blocks", "tables", "equations", "figure_captions", "footnotes", "references"):
        for item in pd1.get(coll_key, []):
            assert item.get("page_pdf_index") is None, f"Fake page_pdf_index fabricated on JATS {coll_key}: {item}"
            assert item.get("location_type") == "jats_paragraph_id", f"Wrong location_type on JATS {coll_key}: {item}"
    for sec in pd1.get("sections", []):
        assert sec.get("page_pdf_index") is None, f"Fake page_pdf_index on JATS section: {sec}"
        assert sec.get("page_span") == [None, None], f"Fake page_span on JATS section: {sec}"
        assert (sec.get("start_anchor") or {}).get("page_pdf_index") is None, f"Fake start_anchor page on JATS section: {sec}"
    assert r1["audit_summary"]["metrics"]["fake_non_pdf_pages"] == 0
    assert r1["audit_summary"]["metrics"]["bad_anchors"] == 0
    assert len(r1["tables"]) == 1 and r1["tables"][0]["row_count"] == 2

    # H2: material.json with BOTH abstract AND sections[] (both text-based and paragraphs-based sections)
    h2_in = tmp / "case_h2_in"
    h2_work = tmp / "case_h2_work"
    h2_out = tmp / "case_h2_out"
    h2_in.mkdir(parents=True)
    (h2_in / "material.json").write_text(
        json.dumps({
            "title": "Structured Material Corpus",
            "abstract": "Concise abstract reporting 95.3% selectivity across cycles.",
            "sections": [
                {"id": "s_intro", "heading": "Introduction", "text": "Intro paragraph supplied via section text field."},
                {"id": "s1", "heading": "Results", "paragraphs": [{"paragraph_id": "mat_p1", "text": "Peak conversion reached 91.5%."}]},
            ],
            "equations": [{"id": "mat_eq1", "label": "(1)", "expression": "eta = 0.915"}],
        }),
        encoding="utf-8",
    )
    h2_case = h2_in / "case.json"
    h2_case.write_text(
        json.dumps({"case_id": "test-case-h2-material", "output_contract": {"abstract": "string", "sections": "array", "equation_count": "integer"}}),
        encoding="utf-8",
    )
    p2 = _run_cmd([sys.executable, str(RUN_PIPELINE), "--case", str(h2_case), "--work-dir", str(h2_work), "--output-dir", str(h2_out)])
    assert p2.returncode == 0, f"Case H2 failed:\n{p2.stdout}\n{p2.stderr}"
    r2 = json.loads((h2_out / "result.json").read_text(encoding="utf-8"))
    pd2 = json.loads((h2_out / "parsed_document.json").read_text(encoding="utf-8"))
    md2 = (h2_out / "parsed_document.md").read_text(encoding="utf-8")
    assert r2["status"] == "completed"
    assert pd2["metadata"]["abstract"] == "Concise abstract reporting 95.3% selectivity across cycles."
    assert r2["abstract"] == "Concise abstract reporting 95.3% selectivity across cycles."
    assert len(pd2["sections"]) == 2, f"Expected both sections preserved alongside abstract, got {pd2['sections']}"
    assert any("Intro paragraph supplied via section text field." in b["text"] for b in pd2["blocks"]), "Section text field was dropped!"
    assert any(b.get("paragraph_id") == "mat_p1" and "91.5%" in b["text"] for b in pd2["blocks"])
    assert md2.count("Concise abstract reporting 95.3% selectivity across cycles.") == 1, "Abstract duplicated in Markdown!"
    assert r2["equation_count"] == 1
    for coll_key in ("blocks", "tables", "equations", "figure_captions", "footnotes", "references"):
        for item in pd2.get(coll_key, []):
            assert item.get("page_pdf_index") is None and item.get("location_type") == "material_paragraph_id"
    for sec in pd2.get("sections", []):
        assert sec.get("page_pdf_index") is None and sec.get("page_span") == [None, None]
        assert (sec.get("start_anchor") or {}).get("page_pdf_index") is None

    # H3: inline case.json text
    h3_in = tmp / "case_h3_in"
    h3_work = tmp / "case_h3_work"
    h3_out = tmp / "case_h3_out"
    h3_in.mkdir(parents=True)
    h3_case = h3_in / "case.json"
    h3_case.write_text(
        json.dumps({
            "case_id": "test-case-h3-inline",
            "title": "Inline Passage Study",
            "passage": "First paragraph describing sample preparation at 300 K.\n\nSecond paragraph showing 12.4 mS/cm conductivity.",
            "output_contract": {"title": "string", "parsed_text": "string"},
        }),
        encoding="utf-8",
    )
    p3 = _run_cmd([sys.executable, str(RUN_PIPELINE), "--case", str(h3_case), "--work-dir", str(h3_work), "--output-dir", str(h3_out)])
    assert p3.returncode == 0, f"Case H3 failed:\n{p3.stdout}\n{p3.stderr}"
    r3 = json.loads((h3_out / "result.json").read_text(encoding="utf-8"))
    pd3 = json.loads((h3_out / "parsed_document.json").read_text(encoding="utf-8"))
    assert r3["status"] == "completed"
    assert r3["title"] == "Inline Passage Study"
    assert "12.4 mS/cm" in r3["parsed_text"]
    assert all(b.get("page_pdf_index") is None and b.get("location_type") == "inline_case_field" for b in pd3["blocks"])
    print("  PASS: Case H (JATS XML nested <p>/<caption>/<fn> + material.json abstract+sections + inline text, zero fake pages)")


def test_case_i_v3_coercion_scalars_and_compaction(tmp: Path) -> None:
    print("[TEST I] V3 --contract-values coercion, scalar/boolean aliases, zero fuzzy corruption & <60KB compaction...")
    sys.path.insert(0, str(SUBMISSION_DIR / "scripts"))
    from _common import compact_result_payload, find_contract_placeholder_leaks, preserve_output_contract

    # 1. End-to-end scalar/boolean alias mapping + zero fuzzy dict/list corruption + CLI --contract-values coercion
    c_in = tmp / "case_i_in"
    c_work = tmp / "case_i_work"
    c_out = tmp / "case_i_out"
    c_in.mkdir(parents=True)
    synthesize_two_column_paper(c_in / "paper_scalar.pdf")

    scalar_contract = {
        "type": "object",
        "required": [
            "readable",
            "page_count",
            "table_count",
            "section_count",
            "equation_count",
            "document_count",
            "is_table_corrupted",
            "section_quality_score",
            "items_list",
            "note_str",
            "flag_false",
            "flag_true",
            "meta_obj",
            "override_count",
        ],
        "properties": {
            "readable": {"type": "boolean"},
            "page_count": {"type": "integer"},
            "table_count": {"type": "integer"},
            "section_count": {"type": "integer"},
            "equation_count": {"type": "integer"},
            "document_count": {"type": "integer"},
            "is_table_corrupted": {"type": "boolean"},
            "section_quality_score": {"type": "number"},
            "items_list": {"type": "array"},
            "note_str": {"type": "string"},
            "flag_false": {"type": "boolean"},
            "flag_true": {"type": "boolean"},
            "meta_obj": {"type": "object"},
            "override_count": {"type": "integer"},
        },
    }
    case_json = c_in / "case.json"
    case_json.write_text(
        json.dumps({"case_id": "test-case-i-scalars", "output_contract": scalar_contract}, ensure_ascii=False),
        encoding="utf-8",
    )
    # Explicit --contract-values exercising coercion + Loop 4 non-overwrite guard
    cv_file = c_in / "initial_cv.json"
    cv_file.write_text(
        json.dumps({
            "items_list": "",
            "note_str": None,
            "flag_false": "false",
            "flag_true": "true",
            "meta_obj": "",
            "override_count": "7",
            "extra_custom_key": "preserved_extra",
        }),
        encoding="utf-8",
    )
    proc = _run_cmd([
        sys.executable, str(RUN_PIPELINE),
        "--case", str(case_json),
        "--work-dir", str(c_work),
        "--output-dir", str(c_out),
        "--contract-values", str(cv_file),
    ])
    assert proc.returncode == 0, f"Case I pipeline failed:\n{proc.stdout}\n{proc.stderr}"
    res = json.loads((c_out / "result.json").read_text(encoding="utf-8"))

    # Crisp scalar & boolean aliases resolved accurately (not defaulted or fuzzy-corrupted)
    assert res["readable"] is True, f"Expected readable=True, got {res['readable']!r}"
    assert res["page_count"] == 3 and type(res["page_count"]) is int, f"Bad page_count: {res['page_count']!r}"
    assert isinstance(res["table_count"], int) and res["table_count"] >= 3, f"Bad table_count: {res['table_count']!r}"
    assert isinstance(res["section_count"], int) and res["section_count"] >= 4, f"Bad section_count: {res['section_count']!r}"
    assert isinstance(res["equation_count"], int) and res["equation_count"] >= 1, f"Bad equation_count: {res['equation_count']!r}"
    assert res["document_count"] == 1 and type(res["document_count"]) is int, f"Bad document_count: {res['document_count']!r}"

    # Non-alias boolean/number fields MUST NOT fuzzy-match tables/sections lists!
    assert res["is_table_corrupted"] is False, f"is_table_corrupted accidentally fuzzy-matched tables list: {res['is_table_corrupted']!r}"
    assert res["section_quality_score"] == 0, f"section_quality_score accidentally fuzzy-matched sections list: {res['section_quality_score']!r}"
    pending = res.get("audit_summary", {}).get("pending_contract_fields", [])
    assert "is_table_corrupted" in pending and "section_quality_score" in pending, f"Expected custom scalars in pending_contract_fields: {pending}"

    # Loop 4 MUST NOT overwrite type-coerced field_specs keys!
    assert res["items_list"] == [], f"Loop 4 overwrote coerced [] back to '': {res['items_list']!r}"
    assert res["note_str"] == "", f"Loop 4 overwrote coerced '' back to None: {res['note_str']!r}"
    assert res["flag_false"] is False, f"'false' coerced incorrectly to {res['flag_false']!r}"
    assert res["flag_true"] is True, f"'true' coerced incorrectly to {res['flag_true']!r}"
    assert res["meta_obj"] == {}, f"Loop 4 overwrote coerced {{}} back to '': {res['meta_obj']!r}"
    assert res["override_count"] == 7 and type(res["override_count"]) is int
    assert res["extra_custom_key"] == "preserved_extra"
    assert find_contract_placeholder_leaks({"output_contract": scalar_contract}, res) == []

    # Sparse --patch-existing resolves remaining custom fields and clears stale pending_contract_fields
    patch_file = c_work / "resolve_pending.json"
    patch_file.write_text(json.dumps({"is_table_corrupted": False, "section_quality_score": 0.98}), encoding="utf-8")
    p_patch = _run_cmd([
        sys.executable, str(VERIFY_PACK),
        "--case", str(case_json),
        "--output-dir", str(c_out),
        "--patch-existing",
        "--contract-values", str(patch_file),
    ])
    assert p_patch.returncode == 0, f"Case I patch failed:\n{p_patch.stdout}\n{p_patch.stderr}"
    res_patched = json.loads((c_out / "result.json").read_text(encoding="utf-8"))
    assert res_patched["section_quality_score"] == 0.98
    assert "pending_contract_fields" not in (res_patched.get("audit_summary") or {}), (
        f"Stale pending_contract_fields not cleared: {res_patched.get('audit_summary')}"
    )

    # Also check Chinese scalar placeholder descriptions + readable=False on blocked payload
    zh_case = {
        "case_id": "test-zh-scalars",
        "output_contract": {"readable": "是否可读", "page_count": "总页数", "table_count": "表格个数"},
    }
    blocked_packed = preserve_output_contract(
        zh_case,
        {
            "case_id": "test-zh-scalars",
            "status": "blocked",
            "sources": [{"type": "pdf_input", "name": "bad.pdf"}],
            "uncertainty": [{"category": "encrypted_or_blocked", "detail": "locked"}],
            "change_records": [],
            "audit_summary": {"overall_status": "blocked", "metrics": {"readable": False, "page_count": 0}},
            "artifacts": [],
        },
    )
    assert blocked_packed["readable"] is False
    assert blocked_packed["page_count"] == 0
    assert blocked_packed["table_count"] == 0
    assert find_contract_placeholder_leaks(zh_case, blocked_packed) == []

    # 2. Huge (>250 KB) synthetic payload MUST compact strictly < 60 KB (<= 58000 bytes)
    huge_contract = {
        "parsed_text": "string",
        "tables": "array",
        "custom_dict": "object",
        "custom_answer": "string",
    }
    huge_payload = {
        "case_id": "test-huge-compact",
        "output_contract": huge_contract,
        "status": "partial",
        "status_reason": "Large synthetic stress payload.",
        "generated_at": "2026-01-01T00:00:00Z",
        "parsed_text": "Scientific observation paragraph. " * 3000,
        "tables": [
            {
                "table_id": f"p{i}_t1",
                "caption": f"Table {i} dense measurements",
                "matrix": [[f"val_{r}_{c}_" + "x" * 20 for c in range(12)] for r in range(25)],
                "html": "<table>" + "<tr><td>cell</td></tr>" * 80 + "</table>",
                "markdown": "| a | b |\n|---|---|\n" + "| 1 | 2 |\n" * 60,
            }
            for i in range(1, 20)
        ],
        "custom_dict": {f"k_{i}": "nested detail text " * 40 for i in range(60)},
        "custom_answer": "Explicit protected answer body. " * 2500,
        "parsed_result": {
            "metadata": {"title": "Huge Paper", "abstract": "Abstract prose. " * 1500},
            "sections": [{"section_id": f"sec_{i}", "heading": f"Section {i} " + "H" * 120, "level": 1, "page_span": [i, i]} for i in range(1, 80)],
            "tables_summary": [{"table_id": f"t_{i}", "caption": "C" * 300} for i in range(50)],
            "equations_summary": [{"equation_id": f"eq_{i}", "expression": "E = mc^2 " * 50} for i in range(50)],
            "figure_captions": [{"caption_id": f"f_{i}", "text": "Figure caption " * 40} for i in range(50)],
            "full_document_json": "parsed_document.json",
            "full_document_markdown": "parsed_document.md",
        },
        "sources": [
            {
                "type": "pdf_input",
                "name": f"doc_{i}.pdf",
                "page_classifications": [{"page_pdf_index": p, "classification": "born_digital"} for p in range(1, 60)],
            }
            for i in range(1, 15)
        ],
        "uncertainty": [
            {"category": "garbled_glyph", "page": i, "bbox": [0, 0, 100, 100], "detail": f"Garbled glyph item {i} " + "d" * 160}
            for i in range(1, 220)
        ],
        "change_records": [
            {"timestamp": "2026-01-01T00:00:00Z", "stage": f"stage_{i}", "action": f"Processed batch {i} " + "a" * 120, "details": {"i": i}}
            for i in range(1, 120)
        ],
        "audit_summary": {
            "overall_status": "partial",
            "checks": [{"check": f"chk_{i}", "status": "pass", "detail": "ok " * 60} for i in range(30)],
            "metrics": {"readable": True, "page_count": 120},
        },
        "artifacts": [
            {"path": f"previews/page_{i}.png", "type": "image_preview_png", "size_bytes": 12345, "description": f"Rendered preview {i}"}
            for i in range(1, 200)
        ],
    }
    raw_huge_bytes = len((json.dumps(huge_payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    assert raw_huge_bytes > 250 * 1024, f"Synthetic payload should be >250 KB, got {raw_huge_bytes}"

    compacted, was_compacted, out_bytes = compact_result_payload(
        huge_payload,
        max_bytes=58000,
        protected_keys=["custom_answer"],
    )
    serialized_bytes = len((json.dumps(compacted, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    assert was_compacted is True
    assert serialized_bytes == out_bytes
    assert serialized_bytes <= 58000 and serialized_bytes < 60 * 1024, (
        f"Compacted payload exceeded 60 KB limit: {serialized_bytes} bytes"
    )
    assert compacted["case_id"] == "test-huge-compact"
    assert compacted["output_contract"] == huge_contract
    assert compacted["status"] == "partial"
    assert isinstance(compacted["sources"], list) and len(compacted["sources"]) >= 1
    assert isinstance(compacted["uncertainty"], list) and len(compacted["uncertainty"]) >= 1
    assert isinstance(compacted["change_records"], list) and len(compacted["change_records"]) >= 1
    assert isinstance(compacted["artifacts"], list) and len(compacted["artifacts"]) >= 1
    assert isinstance(compacted["tables"], list)
    assert isinstance(compacted["custom_dict"], dict)
    assert isinstance(compacted["custom_answer"], str) and len(compacted["custom_answer"]) > 0
    print(f"  PASS: Case I (coercion, scalar aliases, zero fuzzy corruption, {raw_huge_bytes}B -> {serialized_bytes}B < 60KB)")


def test_case_j_v31_adversarial_flat_contract_and_list_contract(tmp: Path) -> None:
    print("[TEST J] V3.1 Harbor flat-contract 5-class placeholder defense, leak checker & list output_contract...")
    sys.path.insert(0, str(SUBMISSION_DIR / "scripts"))
    from _common import find_contract_placeholder_leaks, inspect_contract_placeholder, preserve_output_contract

    # 1. Unit-level check of all 5 placeholder classes + literal-tag preservation + honest-prose non-false-positive
    assert inspect_contract_placeholder("format", "json") == (False, None)
    assert inspect_contract_placeholder("output_format", "markdown") == (False, None)
    assert inspect_contract_placeholder("deliverable_version", "v3.1-test") == (False, None)
    assert inspect_contract_placeholder("custom_evaluator_tag", "reading-01-strict") == (False, None)
    assert inspect_contract_placeholder("verdict", "supported|unsupported|uncertain") == (True, "string")
    assert inspect_contract_placeholder("verdict", "pass|partial|fail") == (True, "string")
    assert inspect_contract_placeholder("deliverables", "files") == (True, "array")
    assert inspect_contract_placeholder("notes", "notes") == (True, "array")
    assert inspect_contract_placeholder("custom_path", "path") == (True, "string")
    assert inspect_contract_placeholder("custom_json", "json") == (True, "object")
    assert inspect_contract_placeholder("evidence_locations", "source_id + paragraph_id + quote") == (True, "array")
    assert inspect_contract_placeholder("evidence_locations", "source_id + line_number + quote") == (True, "array")
    assert inspect_contract_placeholder("unreported", "items not reported") == (True, "array")
    assert inspect_contract_placeholder("gaps", "missing items") == (True, "array")
    assert inspect_contract_placeholder("methods_draft", "methods section with steps") == (True, "string")
    assert inspect_contract_placeholder("parameters", "extracted parameters with sources") == (True, "array")
    assert inspect_contract_placeholder("items", []) == (True, "array")
    assert inspect_contract_placeholder("tags", ["string"]) == (True, "array")
    assert inspect_contract_placeholder("rows", [{"item": "string", "source": "string"}]) == (True, "array")
    assert inspect_contract_placeholder("rows", [{"k": "string"}]) == (True, "array")
    # Real honest prose / paper titles must NOT trigger false positives
    assert inspect_contract_placeholder("title", "Structured Material Corpus")[0] is False
    assert inspect_contract_placeholder("temperature", "Temperature was not reported in the manuscript.")[0] is False
    assert inspect_contract_placeholder("reading_answer", "Verified answer grounded at [p1|p1_b1].")[0] is False

    # 2. End-to-end Harbor flat contract with ALL 5 placeholder classes
    j_in = tmp / "case_j_in"
    j_work = tmp / "case_j_work"
    j_out = tmp / "case_j_out"
    j_in.mkdir(parents=True)
    synthesize_two_column_paper(j_in / "paper_flat.pdf")

    flat_contract = {
        "format": "json",
        "deliverable_version": "v3.1-flat",
        "verdict": "supported|unsupported|uncertain",
        "deliverables": "files",
        "evidence_locations": "source_id + paragraph_id + quote",
        "unreported": "items not reported",
        "methods_draft": "methods section with steps",
        "parameters": "extracted parameters with sources",
        "items": [],
        "tags": ["string"],
        "rows": [{"k": "string"}],
    }
    case_json = j_in / "case.json"
    case_json.write_text(
        json.dumps({"case_id": "test-case-j-flat5", "output_contract": flat_contract}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    proc = _run_cmd([
        sys.executable, str(RUN_PIPELINE),
        "--case", str(case_json),
        "--work-dir", str(j_work),
        "--output-dir", str(j_out),
    ])
    assert proc.returncode == 0, f"Case J pipeline failed:\n{proc.stdout}\n{proc.stderr}"

    res = json.loads((j_out / "result.json").read_text(encoding="utf-8"))
    assert res["output_contract"] == flat_contract
    assert res["format"] == "json"
    assert res["deliverable_version"] == "v3.1-flat"
    # Zero leaked placeholder strings/templates
    assert isinstance(res["verdict"], str) and res["verdict"] == "uncertain"
    assert res["verdict"] != "supported|unsupported|uncertain"
    assert isinstance(res["deliverables"], list) and len(res["deliverables"]) >= 4
    assert isinstance(res["evidence_locations"], list) and len(res["evidence_locations"]) >= 3
    assert isinstance(res["unreported"], list)
    assert isinstance(res["methods_draft"], str) and res["methods_draft"] != "methods section with steps"
    assert isinstance(res["parameters"], list) and res["parameters"] != "extracted parameters with sources"
    assert res["items"] == []
    assert res["tags"] == []
    assert res["rows"] == []

    # --validate-only MUST pass cleanly on resolved result.json
    val_ok = _run_cmd([
        sys.executable, str(VERIFY_PACK),
        "--case", str(case_json),
        "--output-dir", str(j_out),
        "--validate-only",
    ])
    assert val_ok.returncode == 0, f"Case J validate-only failed unexpectedly:\n{val_ok.stdout}\n{val_ok.stderr}"

    # Negative regression: injecting ANY leaked placeholder MUST fail --validate-only with rc=1!
    for field_name, leaked_val in (
        ("verdict", "supported|unsupported|uncertain"),
        ("deliverables", "files"),
        ("evidence_locations", "source_id + paragraph_id + quote"),
        ("unreported", "items not reported"),
        ("tags", ["string"]),
        ("rows", [{"k": "string"}]),
    ):
        bad_dir = tmp / f"case_j_bad_{field_name}"
        bad_dir.mkdir(parents=True)
        bad_res = json.loads(json.dumps(res))
        bad_res[field_name] = leaked_val
        (bad_dir / "result.json").write_text(json.dumps(bad_res, ensure_ascii=False, indent=2), encoding="utf-8")
        val_bad = _run_cmd([
            sys.executable, str(VERIFY_PACK),
            "--case", str(case_json),
            "--output-dir", str(bad_dir),
            "--validate-only",
        ])
        assert val_bad.returncode == 1, (
            f"validate-only MUST fail (rc=1) when {field_name}={leaked_val!r} leaks! "
            f"Got rc={val_bad.returncode}, stdout={val_bad.stdout}, stderr={val_bad.stderr}"
        )

    # 3. End-to-end list-shaped output_contract (["sections", "tables"])
    j2_in = tmp / "case_j2_list_in"
    j2_work = tmp / "case_j2_list_work"
    j2_out = tmp / "case_j2_list_out"
    j2_in.mkdir(parents=True)
    synthesize_two_column_paper(j2_in / "paper_list.pdf")
    j2_case = j2_in / "case.json"
    j2_case.write_text(
        json.dumps({"case_id": "test-case-j2-list", "output_contract": ["sections", "tables"]}, indent=2),
        encoding="utf-8",
    )
    p2 = _run_cmd([
        sys.executable, str(RUN_PIPELINE),
        "--case", str(j2_case),
        "--work-dir", str(j2_work),
        "--output-dir", str(j2_out),
    ])
    assert p2.returncode == 0, f"Case J2 list contract failed:\n{p2.stdout}\n{p2.stderr}"
    r2 = json.loads((j2_out / "result.json").read_text(encoding="utf-8"))
    assert r2["output_contract"] == ["sections", "tables"]
    assert isinstance(r2["sections"], list) and len(r2["sections"]) >= 3
    assert isinstance(r2["tables"], list) and len(r2["tables"]) >= 1
    v2 = _run_cmd([
        sys.executable, str(VERIFY_PACK),
        "--case", str(j2_case),
        "--output-dir", str(j2_out),
        "--validate-only",
    ])
    assert v2.returncode == 0, f"Case J2 list contract validate-only failed:\n{v2.stdout}\n{v2.stderr}"

    # 4. Fast-Track regression [01-RECHECK-P0]: JSON Schema string summary -> run_pipeline -> --patch-existing
    j3_in = tmp / "case_j3_str_summary_in"
    j3_work = tmp / "case_j3_str_summary_work"
    j3_out = tmp / "case_j3_str_summary_out"
    j3_in.mkdir(parents=True)
    synthesize_two_column_paper(j3_in / "paper_str_summary.pdf")
    j3_schema = {
        "type": "object",
        "properties": {
            "summary": {"type": "string"},
            "custom_q": {"type": "string"},
        },
    }
    j3_case = j3_in / "case.json"
    j3_case.write_text(
        json.dumps({"case_id": "test-case-j3-str-summary", "output_contract": j3_schema}, indent=2),
        encoding="utf-8",
    )
    p3 = _run_cmd([
        sys.executable, str(RUN_PIPELINE),
        "--case", str(j3_case),
        "--work-dir", str(j3_work),
        "--output-dir", str(j3_out),
    ])
    assert p3.returncode == 0, f"Case J3 run_pipeline failed:\n{p3.stdout}\n{p3.stderr}"
    j3_patch_file = j3_work / "j3_patch.json"
    j3_patch_file.write_text(
        json.dumps({"custom_q": "Grounded answer for custom_q [p1|p1_b1]."}, ensure_ascii=False),
        encoding="utf-8",
    )
    p3_patch = _run_cmd([
        sys.executable, str(VERIFY_PACK),
        "--case", str(j3_case),
        "--output-dir", str(j3_out),
        "--patch-existing",
        "--contract-values", str(j3_patch_file),
    ])
    assert p3_patch.returncode == 0, f"Case J3 --patch-existing crashed:\n{p3_patch.stdout}\n{p3_patch.stderr}"
    r3 = json.loads((j3_out / "result.json").read_text(encoding="utf-8"))
    assert isinstance(r3["summary"], str) and len(r3["summary"].strip()) > 0, (
        f"Expected non-empty str summary, got {r3.get('summary')!r}"
    )
    assert r3["custom_q"] == "Grounded answer for custom_q [p1|p1_b1].", (
        f"custom_q was not updated: {r3.get('custom_q')!r}"
    )
    v3 = _run_cmd([
        sys.executable, str(VERIFY_PACK),
        "--case", str(j3_case),
        "--output-dir", str(j3_out),
        "--validate-only",
    ])
    assert v3.returncode == 0, f"Case J3 --validate-only failed:\n{v3.stdout}\n{v3.stderr}"

    # Also verify string-coerced audit_summary never raises AttributeError in preserve_output_contract
    str_audit_case = {"output_contract": {"type": "object", "properties": {"audit_summary": {"type": "string"}, "custom_q": {"type": "string"}}}}
    str_audit_res = preserve_output_contract(
        str_audit_case,
        {"status": "completed", "audit_summary": "overall_status=completed", "summary": "concise summary", "custom_q": ""},
        contract_values={"custom_q": "patched"},
        preserve_existing_resolution=True,
    )
    assert str_audit_res["audit_summary"] == "overall_status=completed"
    assert str_audit_res["custom_q"] == "patched"

    # 5. Fast-Track regression [01-RECHECK-P1]: real scientific plus-phrases never wiped or flagged as leaks
    for sci_phrase in ("AdamW + cosine decay", "ResNet + batch norm", "NaCl + distilled water"):
        sci_case = {"output_contract": {"method_note": "string"}}
        sci_res = preserve_output_contract(sci_case, {"status": "completed", "method_note": sci_phrase})
        assert sci_res["method_note"] == sci_phrase, (
            f"Real scientific phrase {sci_phrase!r} was corrupted to {sci_res['method_note']!r}"
        )
        assert find_contract_placeholder_leaks(sci_case, sci_res) == [], (
            f"Real scientific phrase {sci_phrase!r} falsely flagged as placeholder leak!"
        )

    print("  PASS: Case J (5-class flat placeholders, negative leak checks rc=1, list contract, string-summary patch & scientific plus-phrases)")


def test_case_k_pure_json_corpus_manifest_dedup(tmp: Path) -> None:
    print("[TEST K] Pure-JSON corpus-manifest.json index filtering (zero ghost doc3)...")
    k_in = tmp / "case_k_in"
    k_work = tmp / "case_k_work"
    k_out = tmp / "case_k_out"
    k_in.mkdir(parents=True)

    (k_in / "corpus-manifest.json").write_text(
        json.dumps({
            "corpus_id": "pure-json-corpus",
            "documents": [
                {"doc_id": "primary", "role": "primary", "path": "primary-material.json"},
                {"doc_id": "secondary", "role": "secondary", "path": "secondary-material.json"},
            ],
        }, indent=2),
        encoding="utf-8",
    )
    (k_in / "primary-material.json").write_text(
        json.dumps({
            "title": "Primary Electrochemical Material Study",
            "sections": [
                {
                    "id": "p_sec1",
                    "heading": "Methods",
                    "paragraphs": [
                        {"paragraph_id": "prim_p1", "text": "Catalyst samples were tested at 298 K with 0.1 M KHCO3."},
                    ],
                }
            ],
        }, indent=2),
        encoding="utf-8",
    )
    (k_in / "secondary-material.json").write_text(
        json.dumps({
            "title": "Secondary Benchmarking Supplement",
            "sections": [
                {
                    "id": "s_sec1",
                    "heading": "Results",
                    "paragraphs": [
                        {"paragraph_id": "sec_p1", "text": "Replicate runs achieved 88.4% Faradaic efficiency."},
                    ],
                }
            ],
            "tables": [
                {
                    "table_id": "sec_t1",
                    "caption": "Table S1. Replicate efficiency runs.",
                    "matrix": [["Run", "FE (%)"], ["R1", "88.4"], ["R2", "87.9"]],
                }
            ],
        }, indent=2),
        encoding="utf-8",
    )
    k_case = k_in / "case.json"
    k_case.write_text(
        json.dumps({
            "case_id": "test-case-k-pure-json-manifest",
            "manifest": "corpus-manifest.json",
            "output_contract": {
                "documents": "array",
                "sections": "array",
                "verdict": "pass|partial|fail",
            },
        }, indent=2),
        encoding="utf-8",
    )

    proc = _run_cmd([
        sys.executable, str(RUN_PIPELINE),
        "--case", str(k_case),
        "--work-dir", str(k_work),
        "--output-dir", str(k_out),
    ])
    assert proc.returncode == 0, f"Case K failed:\n{proc.stdout}\n{proc.stderr}"

    res = json.loads((k_out / "result.json").read_text(encoding="utf-8"))
    parsed = json.loads((k_out / "parsed_document.json").read_text(encoding="utf-8"))

    assert res["status"] == "completed", f"Expected completed, got {res['status']}: {res.get('uncertainty')}"
    assert res["verdict"] == "pass", f"Expected pass for clean pass|partial|fail contract, got {res['verdict']!r}"
    assert len(res["documents"]) == 2, f"Ghost document leaked! Got {len(res['documents'])}: {res['documents']}"
    assert len(res["sources"]) == 2, f"Expected 2 sources, got {len(res['sources'])}: {res['sources']}"
    assert res["summary"]["document_count"] == 2
    doc_names = {d["name"] for d in res["documents"]}
    assert doc_names == {"primary-material.json", "secondary-material.json"}, f"Unexpected docs: {doc_names}"
    assert "corpus-manifest.json" not in doc_names
    assert len(parsed["blocks"]) >= 4
    for b in parsed["blocks"]:
        assert b.get("page_pdf_index") is None and b.get("location_type") == "material_paragraph_id"

    vk = _run_cmd([
        sys.executable, str(VERIFY_PACK),
        "--case", str(k_case),
        "--output-dir", str(k_out),
        "--validate-only",
    ])
    assert vk.returncode == 0, f"Case K validate-only failed:\n{vk.stdout}\n{vk.stderr}"
    print("  PASS: Case K (pure-JSON corpus-manifest.json filtered; exactly 2 real docs, zero ghost doc3)")


def test_case_l_missing_table_segment_detection(tmp: Path) -> None:
    print("[TEST L] Captioned table with no extractable table triggers missing_table_segment (never silent complete)...")
    l_in = tmp / "case_l_in"
    l_work = tmp / "case_l_work"
    l_out = tmp / "case_l_out"
    l_in.mkdir(parents=True)

    pdf_path = l_in / "missing_table.pdf"
    doc = pymupdf.open()
    p1 = doc.new_page(width=595, height=842)
    p1.insert_text((54, 72), "1 Thermal Transport Study", fontsize=12)
    p1.insert_text((54, 100), "Experimental conductivity values were measured across five ceramic alloys.", fontsize=10)
    p1.insert_text((54, 145), "Table 9: Summary of thermal conductivity measurements.", fontsize=10)
    p1.insert_text((54, 240), "2 Discussion", fontsize=12)
    p1.insert_text((54, 265), "The trend aligns with phonon scattering theory at room temperature.", fontsize=10)
    doc.save(str(pdf_path))
    doc.close()

    l_case = l_in / "case.json"
    l_case.write_text(
        json.dumps({"case_id": "test-case-l-missing-table", "output_contract": {"tables": "array"}}),
        encoding="utf-8",
    )
    proc = _run_cmd([
        sys.executable, str(RUN_PIPELINE),
        "--case", str(l_case),
        "--work-dir", str(l_work),
        "--output-dir", str(l_out),
    ])
    assert proc.returncode == 0, f"Case L failed:\n{proc.stdout}\n{proc.stderr}"

    res = json.loads((l_out / "result.json").read_text(encoding="utf-8"))
    tbls = json.loads((l_out / "tables.json").read_text(encoding="utf-8"))
    assert tbls["missing_table_segment_count"] == 1, f"Expected 1 missing table segment, got {tbls}"
    assert tbls["missing_table_segments"][0]["table_number"] == "9"
    assert any(u["category"] == "missing_table_segment" for u in res["uncertainty"]), f"Missing uncertainty: {res['uncertainty']}"
    assert any(m["reason"] == "parse_failed" and "9" in str(m["field_or_item"]) for m in res["missing_information"]), (
        f"Missing entry in missing_information: {res['missing_information']}"
    )
    assert res["parse_status"] == "partial", f"Expected parse_status=partial, got {res['parse_status']}"
    assert res["case_status"] == "incomplete", f"Must NOT silently report complete! Got {res['case_status']}"
    assert res["status"] == "partial"
    assert res["verification"]["table_structure_consistency"]["status"] != "pass"
    print("  PASS: Case L (missing_table_segment flagged honestly in uncertainty & missing_information; case_status=incomplete)")


def test_case_m_status_decoupling_and_early_checkpoint(tmp: Path) -> None:
    print("[TEST M] Strict parse_status vs case_status decoupling & early safe-floor checkpoint...")
    m_in = tmp / "case_m_in"
    m_work = tmp / "case_m_work"
    m_out = tmp / "case_m_out"
    m_in.mkdir(parents=True)
    synthesize_two_column_paper(m_in / "paper_m.pdf")

    m_case = m_in / "case.json"
    m_case.write_text(
        json.dumps({
            "case_id": "test-case-m-decouple",
            "output_contract": {
                "type": "object",
                "required": ["title", "custom_finding"],
                "properties": {
                    "title": {"type": "string"},
                    "custom_finding": {"type": "string"},
                },
            },
        }, indent=2),
        encoding="utf-8",
    )

    # 1. Early safe-floor checkpoint via case_bootstrap.py
    bootstrap_script = SUBMISSION_DIR / "scripts" / "case_bootstrap.py"
    p_boot = _run_cmd([
        sys.executable, str(bootstrap_script),
        "--case", str(m_case),
        "--work-dir", str(m_work),
        "--output-dir", str(m_out),
    ])
    assert p_boot.returncode == 0, f"Bootstrap failed:\n{p_boot.stdout}\n{p_boot.stderr}"
    early = json.loads((m_out / "result.json").read_text(encoding="utf-8"))
    assert early["parse_status"] == "partial", f"Early checkpoint parse_status: {early}"
    assert early["case_status"] == "incomplete", f"Early checkpoint case_status: {early}"
    assert early["status"] == "partial"

    # 2. Full pipeline with unresolved required custom_finding -> parse_status=ok, case_status=incomplete!
    p_run = _run_cmd([
        sys.executable, str(RUN_PIPELINE),
        "--case", str(m_case),
        "--work-dir", str(m_work),
        "--output-dir", str(m_out),
    ])
    assert p_run.returncode == 0, f"Case M pipeline failed:\n{p_run.stdout}\n{p_run.stderr}"
    res_inc = json.loads((m_out / "result.json").read_text(encoding="utf-8"))
    assert res_inc["parse_status"] == "ok", f"Expected parse_status=ok, got {res_inc['parse_status']}"
    assert res_inc["case_status"] == "incomplete", f"Expected case_status=incomplete when custom_finding unresolved, got {res_inc['case_status']}"
    assert res_inc["status"] == "partial"
    assert any(m["field_or_item"] == "custom_finding" and m["reason"] == "not_reported" for m in res_inc["missing_information"]), (
        f"Expected custom_finding in missing_information: {res_inc['missing_information']}"
    )
    assert res_inc["verification"]["contract_coverage"]["status"] == "fail"

    # 3. Patch custom_finding with grounded answer -> upgrades automatically to case_status=complete!
    patch_p = m_work / "patch_m.json"
    patch_p.write_text(
        json.dumps({"custom_finding": "Band-Gutter achieved 0.98 precision with 34.5 ms latency [p2|p2_t1]."}),
        encoding="utf-8",
    )
    p_patch = _run_cmd([
        sys.executable, str(VERIFY_PACK),
        "--case", str(m_case),
        "--output-dir", str(m_out),
        "--patch-existing",
        "--contract-values", str(patch_p),
    ])
    assert p_patch.returncode == 0, f"Case M patch failed:\n{p_patch.stdout}\n{p_patch.stderr}"
    res_ok = json.loads((m_out / "result.json").read_text(encoding="utf-8"))
    assert res_ok["parse_status"] == "ok"
    assert res_ok["case_status"] == "complete", f"Expected case_status=complete after patch, got {res_ok['case_status']}: {res_ok['verification']}"
    assert res_ok["status"] == "completed"
    assert res_ok["missing_information"] == []
    assert res_ok["verification"]["contract_coverage"]["status"] == "pass"

    v_ok = _run_cmd([sys.executable, str(VERIFY_PACK), "--case", str(m_case), "--output-dir", str(m_out), "--validate-only"])
    assert v_ok.returncode == 0, f"Case M validate-only failed:\n{v_ok.stdout}\n{v_ok.stderr}"
    print("  PASS: Case M (early safe-floor checkpoint, parse_status/case_status decoupling, auto-upgrade on patch)")


def test_case_n_structure_verification_grounding_and_header_frequency(tmp: Path) -> None:
    print("[TEST N] document_structure, 9-check verification, quote & unit-aware numeric grounding (50 MPa vs 50 kPa), >=40% header filter...")
    n_in = tmp / "case_n_in"
    n_work = tmp / "case_n_work"
    n_out = tmp / "case_n_out"
    n_in.mkdir(parents=True)

    # Synthesize a 5-page PDF with 50 MPa measurement, >=40% running header/footer, and top-margin genuine heading
    pdf_path = n_in / "mechanics_5p.pdf"
    doc = pymupdf.open()
    for pno in range(1, 6):
        pg = doc.new_page(width=595, height=842)
        # Running header on all 5 pages (100% >= 40%)
        pg.insert_text((54, 34), "Advances in Materials Mechanics, Vol. 9", fontsize=8.0)
        # Running footer on pages 1, 3, 5 (60% >= 40%)
        if pno in (1, 3, 5):
            pg.insert_text((54, 810), f"Materials Press Archive - Page {pno}", fontsize=8.0)
        if pno == 1:
            pg.insert_text((54, 84), "Mechanical Response of Layered Composites", fontsize=15.0)
            pg.insert_text((54, 108), "Jane Doe, John Roe", fontsize=10.5)
            pg.insert_text((54, 134), "Abstract", fontsize=11.0)
            pg.insert_text((54, 152), "We characterize layered ceramic-polymer composites under uniaxial loading.", fontsize=10.0)
            pg.insert_text((54, 190), "1 Experimental Results", fontsize=11.5)
            pg.insert_text((54, 212), "The composite achieved a yield strength of 50 MPa at 300 K under quasi-static strain.", fontsize=10.0)
        elif pno == 2:
            # Genuine section heading near top margin (must NOT be stripped as running header!)
            pg.insert_text((54, 78), "2 Mechanical Properties", fontsize=11.5)
            pg.insert_text((54, 118), "Stress-strain curves confirmed ductile deformation beyond 45 MPa.", fontsize=10.0)
        elif pno == 3:
            # Single-page top-margin note (20% < 40% -> must NOT be stripped!)
            pg.insert_text((54, 78), "Special experimental calibration note for batch gamma.", fontsize=10.0)
            pg.insert_text((54, 120), "Microstructural imaging revealed uniform lamellae.", fontsize=10.0)
        elif pno == 4:
            pg.insert_text((54, 120), "3 Discussion", fontsize=11.5)
            pg.insert_text((54, 145), "Interface toughening delays brittle crack propagation.", fontsize=10.0)
        else:
            pg.insert_text((54, 120), "References", fontsize=11.5)
            pg.insert_text((54, 145), "[1] Doe, J. Layered Composite Strength. J. Mat. 2025.", fontsize=9.5)
    doc.save(str(pdf_path))
    doc.close()

    n_case = n_in / "case.json"
    n_case.write_text(
        json.dumps({
            "case_id": "test-case-n-grounding",
            "output_contract": {
                "strength_answer": "string",
                "evidence": "array",
            },
        }, indent=2),
        encoding="utf-8",
    )
    p_run = _run_cmd([
        sys.executable, str(RUN_PIPELINE),
        "--case", str(n_case),
        "--work-dir", str(n_work),
        "--output-dir", str(n_out),
    ])
    assert p_run.returncode == 0, f"Case N pipeline failed:\n{p_run.stdout}\n{p_run.stderr}"

    res0 = json.loads((n_out / "result.json").read_text(encoding="utf-8"))
    parsed_n = json.loads((n_out / "parsed_document.json").read_text(encoding="utf-8"))
    ds = res0["document_structure"]
    assert any("Advances in Materials Mechanics" in s for s in ds["stripped_headers_footers"]), (
        f"Running header not surfaced in document_structure.stripped_headers_footers: {ds}"
    )
    assert any("Materials Press Archive" in s for s in ds["stripped_headers_footers"]), (
        f"60%-frequency footer not stripped: {ds['stripped_headers_footers']}"
    )
    # Genuine section title & <40% single-page note MUST NOT be stripped!
    sec_headings_n = [s["heading"] for s in ds["section_tree"]]
    assert any("Mechanical Properties" in h for h in sec_headings_n), f"Genuine section title stripped! {sec_headings_n}"
    all_body_n = "\n".join(b["text"] for b in parsed_n["blocks"])
    assert "Special experimental calibration note for batch gamma." in all_body_n, "<40% page note was falsely stripped!"

    # 1. Negative unit/magnitude grounding test: 50 kPa != 50 MPa -> MUST FAIL numeric_grounding!
    bad_unit_patch = n_work / "patch_bad_unit.json"
    bad_unit_patch.write_text(
        json.dumps({
            "strength_answer": "The composite achieved a yield strength of 50 kPa at 300 K [p1|p1_b5].",
            "evidence": [{"quote": "yield strength of 50 MPa at 300 K", "page": 1}],
        }),
        encoding="utf-8",
    )
    p_bad_u = _run_cmd([
        sys.executable, str(VERIFY_PACK),
        "--case", str(n_case),
        "--output-dir", str(n_out),
        "--patch-existing",
        "--contract-values", str(bad_unit_patch),
    ])
    assert p_bad_u.returncode == 0
    res_bad_u = json.loads((n_out / "result.json").read_text(encoding="utf-8"))
    assert res_bad_u["verification"]["verbatim_quote_grounding"]["status"] == "pass"
    assert res_bad_u["verification"]["numeric_grounding"]["status"] == "fail", (
        f"50 kPa MUST fail numeric_grounding when source says 50 MPa! Got: {res_bad_u['verification']}"
    )
    assert res_bad_u["case_status"] == "incomplete", f"case_status must NOT be complete on unit mismatch: {res_bad_u['case_status']}"

    # 2. Negative quote grounding test: fabricated quote MUST FAIL verbatim_quote_grounding!
    bad_quote_patch = n_work / "patch_bad_quote.json"
    bad_quote_patch.write_text(
        json.dumps({
            "strength_answer": "The composite achieved a yield strength of 50 MPa at 300 K [p1|p1_b5].",
            "evidence": [{"quote": "fabricated quote that never appeared anywhere", "page": 1}],
        }),
        encoding="utf-8",
    )
    p_bad_q = _run_cmd([
        sys.executable, str(VERIFY_PACK),
        "--case", str(n_case),
        "--output-dir", str(n_out),
        "--patch-existing",
        "--contract-values", str(bad_quote_patch),
    ])
    assert p_bad_q.returncode == 0
    res_bad_q = json.loads((n_out / "result.json").read_text(encoding="utf-8"))
    assert res_bad_q["verification"]["verbatim_quote_grounding"]["status"] == "fail", (
        f"Fabricated quote MUST fail verbatim_quote_grounding! Got: {res_bad_q['verification']}"
    )
    assert res_bad_q["case_status"] == "incomplete"

    # 3. Positive grounding test: exact 50 MPa + real verbatim quote -> PASS & case_status=complete!
    good_patch = n_work / "patch_good.json"
    good_patch.write_text(
        json.dumps({
            "strength_answer": "The composite achieved a yield strength of 50 MPa at 300 K [p1|p1_b5].",
            "evidence": [{"quote": "yield strength of 50 MPa at 300 K", "page": 1}],
        }),
        encoding="utf-8",
    )
    p_good = _run_cmd([
        sys.executable, str(VERIFY_PACK),
        "--case", str(n_case),
        "--output-dir", str(n_out),
        "--patch-existing",
        "--contract-values", str(good_patch),
    ])
    assert p_good.returncode == 0
    res_good = json.loads((n_out / "result.json").read_text(encoding="utf-8"))
    for vkey in (
        "required_fields", "contract_coverage", "placeholder_leak_free",
        "page_range_validity", "verbatim_quote_grounding", "numeric_grounding",
        "table_structure_consistency", "missing_info_declared", "cross_engine_sanity",
    ):
        assert res_good["verification"][vkey]["status"] == "pass", (
            f"Expected {vkey}=pass on valid patch, got {res_good['verification'][vkey]}"
        )
    assert res_good["parse_status"] == "ok"
    assert res_good["case_status"] == "complete"
    assert res_good["status"] == "completed"

    v_good = _run_cmd([sys.executable, str(VERIFY_PACK), "--case", str(n_case), "--output-dir", str(n_out), "--validate-only"])
    assert v_good.returncode == 0, f"Case N validate-only failed:\n{v_good.stdout}\n{v_good.stderr}"
    print("  PASS: Case N (document_structure, 9-check verification, 50 MPa pass / 50 kPa fail, quote fail/pass, >=40% header filter)")


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="lit_parse_test_") as tmp_str:
        tmp = Path(tmp_str)
        test_case_a_two_column_paper(tmp)
        test_case_b_scanned_pdf(tmp)
        test_case_c_corrupted_and_encrypted(tmp)
        test_case_e_raster_table_and_garble(tmp)
        test_case_f_v3_contract_mapping_mirror_and_patch(tmp)
        test_case_g_multi_pdf_corpus(tmp)
        test_case_h_polymorphic_non_pdf_no_fake_pages(tmp)
        test_case_i_v3_coercion_scalars_and_compaction(tmp)
        test_case_j_v31_adversarial_flat_contract_and_list_contract(tmp)
        test_case_k_pure_json_corpus_manifest_dedup(tmp)
        test_case_l_missing_table_segment_detection(tmp)
        test_case_m_status_decoupling_and_early_checkpoint(tmp)
        test_case_n_structure_verification_grounding_and_header_frequency(tmp)
    test_case_d_harbor_compliance()
    print("\nALL TESTS PASSED 100%!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
