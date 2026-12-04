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

try:
    import pymupdf  # type: ignore
except ImportError:
    import fitz as pymupdf  # type: ignore
import yaml  # type: ignore

CHALLENGE_ROOT = Path(__file__).resolve().parent.parent
SUBMISSION_DIR = CHALLENGE_ROOT / "submission"
SCRIPTS_DIR = SUBMISSION_DIR / "scripts"
RUN_PIPELINE = SCRIPTS_DIR / "run_pipeline.py"
VERIFY_PACK = SCRIPTS_DIR / "verify_and_pack.py"
BOOTSTRAP_SCRIPT = SCRIPTS_DIR / "case_bootstrap.py"
STRUCTURE_SCRIPT = SCRIPTS_DIR / "structure_builder.py"

sys.path.insert(0, str(SCRIPTS_DIR))
import _common as common_mod  # noqa: E402
import table_extractor as table_mod  # noqa: E402
import structure_builder as struct_mod  # noqa: E402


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
    cmd = list(args)
    if cmd and cmd[0] == sys.executable and "-B" not in cmd[1:3]:
        cmd = [cmd[0], "-B"] + cmd[1:]
    return subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        timeout=120,
        check=False,
    )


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

    # 1. Contract preservation
    assert result["case_id"] == "test-case-a-2col"
    assert result["output_contract"] == custom_contract
    assert result["deliverable_version"] == "v2-test"
    assert result["custom_evaluator_tag"] == "reading-01-strict"
    assert result["status"] == "completed", f"Expected completed, got {result['status']}: {result['uncertainty']}"
    assert len(result["sources"]) >= 1
    assert len(result["change_records"]) >= 5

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
    assert len(tables) >= 3, f"Expected >=3 page table segments (T1, T2 p2, T2 p3), got {len(tables)}"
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
    assert len(stitched_t) >= 1, f"Cross-page continued Table 2 was not stitched! Tables={tables}"
    st2 = stitched_t[0]
    assert st2["page_span"] == [2, 3]
    flat_st2 = " ".join(" ".join(r) for r in st2["matrix"])
    for ds in ("D1-Physics", "D2-Chemistry", "D3-Biology", "D4-Materials", "0.96", "0.94", "F1 Score"):
        assert ds in flat_st2, f"Missing {ds} in stitched Table 2: {st2['matrix']}"
    # Ensure repeated continuation header row was deduplicated (1 header + 4 data rows = 5 rows!)
    assert st2["row_count"] == 5, f"Continuation header was not deduplicated! Got {st2['row_count']} rows: {st2['matrix']}"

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
    assert r1["status"] == "blocked"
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
    assert r2["status"] == "blocked"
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

    # Validate SKILL.md YAML frontmatter
    skill_md = (SUBMISSION_DIR / "SKILL.md").read_text(encoding="utf-8")
    m = re.match(r"^---\s*\n(.*?)\n---\s*\n", skill_md, re.DOTALL)
    assert m is not None, "SKILL.md missing YAML frontmatter!"
    fm = yaml.safe_load(m.group(1))
    assert isinstance(fm, dict)
    assert fm.get("name") == "literature-document-parsing"
    assert isinstance(fm.get("description"), str) and len(fm["description"].strip()) >= 40

    # Check GITHUB_URL.txt exists and points to reading-01-v5
    gh = (SUBMISSION_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").strip().splitlines()
    assert len(gh) >= 2 and gh[0].startswith("https://github.com/") and "/tree/reading-01-v5/" in gh[0]
    assert gh[1].strip() == "SKILL.md"
    assert 9000 <= len(skill_md.encode("utf-8")) <= 11264, f"SKILL.md size out of 9-11 KB range: {len(skill_md.encode('utf-8'))} bytes"
    assert "do not use" in fm["description"].lower(), "SKILL.md description missing negative trigger boundary!"

    metrics = {
        "file_count": len(files),
        "total_bytes": total_bytes,
        "max_file_bytes": max_file_bytes,
        "skill_name": fm["name"],
    }
    print(
        f"  PASS: Case D (Harbor compliance: {metrics['file_count']} files <= 50, "
        f"{metrics['total_bytes']} bytes <= 2 MB, max file {metrics['max_file_bytes']} bytes <= 500 KB)"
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
    assert result["edge_check"] is True
    print("  PASS: Case E (raster table crop + zero cell fabrication + garbled CID font detection)")


def test_case_f_contract_and_two_tier_leaks(tmp: Path) -> None:
    print("[TEST F] Contract shapes (dict/list/JSON Schema), literal tokens, two-tier leak gate, --strict/--allow-partial...")
    # 1. Unit assertions on two-tier placeholder helpers
    assert common_mod._is_strict_placeholder_value(None) is True
    assert common_mod._is_strict_placeholder_value("") is True
    assert common_mod._is_strict_placeholder_value("TBD") is True
    assert common_mod._is_strict_placeholder_value("TODO: add") is True
    assert common_mod._is_strict_placeholder_value("string") is True
    assert common_mod._is_strict_placeholder_value("boolean") is True
    assert common_mod._is_strict_placeholder_value("a|b") is True
    assert common_mod._is_strict_placeholder_value("<insert>") is True
    assert common_mod._is_strict_placeholder_value("{{val}}") is True
    assert common_mod._is_strict_placeholder_value("待补充") is True
    assert common_mod._is_strict_placeholder_value("待填") is True
    assert common_mod._is_strict_placeholder_value(["real", "TBD"]) is True, "Recursive any() must catch nested TBD!"
    assert common_mod._is_strict_placeholder_value({"ok": "real", "bad": "待补充"}) is True
    # Zero false positives on real academic prose and literal tokens
    for real_val in (
        "Summary of parsed sections covering Introduction, Methods, and Results.",
        "Description of Table 1 comparing Band-Gutter precision (0.98) and recall (0.97).",
        "文档解析结果说明",
        "c1",
        True,
        "scan-check-1",
    ):
        assert common_mod._is_strict_placeholder_value(real_val) is False, f"False positive on {real_val!r}!"

    # 2. End-to-end test: dict template with literal tokens + placeholder fields + --strict / --allow-partial / rerun preservation
    c_in = tmp / "case_f_in"
    c_work = tmp / "case_f_work"
    c_out = tmp / "case_f_out"
    c_in.mkdir(parents=True)
    synthesize_two_column_paper(c_in / "paper.pdf")

    contract_dict = {
        "contract_id": "c1",
        "edge_check": True,
        "schema_tag": "scan-check-1",
        "summary": "literal-summary-token-do-not-overwrite",
        "answer": "TBD",
        "section_overview": "Summary of parsed sections",
        "tags": ["string"],
    }
    case_json = c_in / "case.json"
    case_json.write_text(
        json.dumps({"case_id": "case-f-dict", "output_contract": contract_dict}, indent=2),
        encoding="utf-8",
    )

    # 2a) --strict without --allow-partial MUST fail (exit 1) when placeholders are unfilled
    p_strict = _run_cmd([
        sys.executable, str(RUN_PIPELINE),
        "--case", str(case_json),
        "--work-dir", str(c_work),
        "--output-dir", str(c_out),
        "--strict",
    ])
    assert p_strict.returncode == 1, f"Expected exit 1 under --strict with leaked placeholders, got {p_strict.returncode}"
    res_leak = json.loads((c_out / "result.json").read_text(encoding="utf-8"))
    assert res_leak["contract_id"] == "c1"
    assert res_leak["edge_check"] is True
    assert res_leak["schema_tag"] == "scan-check-1"
    assert res_leak["summary"] == "literal-summary-token-do-not-overwrite", "Pipeline overwrote literal contract token!"
    assert res_leak["parse_status"] == "ok"
    assert res_leak["case_status"] == "partial" and res_leak["status"] == "partial"
    assert res_leak["verification"]["output_contract_integrity"]["status"] == "fail"
    assert res_leak["verification"]["status"] == "fail"
    assert res_leak["verification_passed"] is False
    for alias in ("passed", "verified", "verification_passed", "audit_passed"):
        assert res_leak["verification"][alias] is False
        assert res_leak["audit_summary"][alias] is False

    # 2b) --strict + --allow-partial MUST allow honest exit 0
    p_allow = _run_cmd([
        sys.executable, str(VERIFY_PACK),
        "--case", str(case_json),
        "--work-dir", str(c_work),
        "--output-dir", str(c_out),
        "--strict",
        "--allow-partial",
    ])
    assert p_allow.returncode == 0, f"Expected exit 0 with --allow-partial, got {p_allow.returncode}"

    # 2c) Nested ["real", "TBD"] via --contract-values MUST be intercepted under --strict
    bad_cv = tmp / "bad_cv.json"
    bad_cv.write_text(
        json.dumps({
            "answer": "Summary of parsed sections from the 3-page paper.",
            "section_overview": "Description of Table 1 and 文档解析结果说明",
            "tags": ["real", "TBD"],
        }, ensure_ascii=False),
        encoding="utf-8",
    )
    p_nested = _run_cmd([
        sys.executable, str(VERIFY_PACK),
        "--case", str(case_json),
        "--work-dir", str(c_work),
        "--output-dir", str(c_out),
        "--contract-values", str(bad_cv),
        "--strict",
    ])
    assert p_nested.returncode == 1, "Nested ['real', 'TBD'] must fail --strict!"
    res_nested = json.loads((c_out / "result.json").read_text(encoding="utf-8"))
    assert res_nested["verification"]["output_contract_integrity"]["status"] == "fail"
    assert any(lk["field"] == "tags" for lk in res_nested["verification"]["output_contract_integrity"]["leaks"])

    # 2d) Real Chinese/English academic prose via --contract-values MUST pass with 0 false positives
    good_cv = tmp / "good_cv.json"
    good_cv.write_text(
        json.dumps({
            "answer": "Summary of parsed sections: 4 sections and 2 tables verified with exact anchors.",
            "section_overview": "Description of Table 1: Band-Gutter achieves 0.98 precision; 文档解析结果说明。",
            "tags": ["multi-column", "booktabs"],
        }, ensure_ascii=False),
        encoding="utf-8",
    )
    p_good = _run_cmd([
        sys.executable, str(VERIFY_PACK),
        "--case", str(case_json),
        "--work-dir", str(c_work),
        "--output-dir", str(c_out),
        "--contract-values", str(good_cv),
        "--strict",
    ])
    assert p_good.returncode == 0, f"Real prose triggered false positive!\n{p_good.stdout}\n{p_good.stderr}"
    res_good = json.loads((c_out / "result.json").read_text(encoding="utf-8"))
    assert res_good["status"] == "completed" and res_good["case_status"] == "completed"
    assert res_good["verification"]["status"] == "pass"
    assert res_good["verification"]["output_contract_integrity"]["status"] == "pass"
    assert res_good["verification_passed"] is True

    # 2e) Re-running verify_and_pack.py WITHOUT --contract-values MUST preserve existing Agent-filled answers!
    p_rerun = _run_cmd([
        sys.executable, str(VERIFY_PACK),
        "--case", str(case_json),
        "--work-dir", str(c_work),
        "--output-dir", str(c_out),
        "--strict",
    ])
    assert p_rerun.returncode == 0, f"Re-running verify_and_pack erased Agent-filled custom fields!\n{p_rerun.stdout}\n{p_rerun.stderr}"
    res_rerun = json.loads((c_out / "result.json").read_text(encoding="utf-8"))
    assert res_rerun["answer"].startswith("Summary of parsed sections:")
    assert res_rerun["tags"] == ["multi-column", "booktabs"]
    assert res_rerun["contract_id"] == "c1"

    # 3. List-of-str, list-of-dict, and JSON Schema properties/required contracts
    for label, oc, cv_obj in [
        ("list_str", ["case_id", "title", "custom_note"], {"custom_note": "文档解析结果说明"}),
        (
            "list_dict",
            [{"name": "token", "const": "const-val"}, {"name": "finding", "required": True}],
            {"finding": "Description of Table 1 shows 0.98 precision."},
        ),
        (
            "json_schema",
            {
                "type": "object",
                "required": ["schema_ver", "answer_text"],
                "properties": {
                    "schema_ver": {"type": "string", "const": "2.0"},
                    "answer_text": {"type": "string", "description": "Final answer"},
                    "optional_note": {"type": "string"},
                },
            },
            {"answer_text": "Summary of parsed sections verified."},
        ),
    ]:
        cj = c_in / f"case_{label}.json"
        cj.write_text(json.dumps({"case_id": f"case-f-{label}", "output_contract": oc}), encoding="utf-8")
        cvp = tmp / f"cv_{label}.json"
        cvp.write_text(json.dumps(cv_obj, ensure_ascii=False), encoding="utf-8")
        od = tmp / f"out_{label}"
        pr = _run_cmd([
            sys.executable, str(VERIFY_PACK),
            "--case", str(cj),
            "--work-dir", str(c_work),
            "--output-dir", str(od),
            "--contract-values", str(cvp),
            "--strict",
        ])
        assert pr.returncode == 0, f"Contract shape {label} failed:\n{pr.stdout}\n{pr.stderr}"
        rr = json.loads((od / "result.json").read_text(encoding="utf-8"))
        assert rr["status"] == "completed" and rr["verification"]["status"] == "pass"
        if label == "json_schema":
            assert rr["schema_ver"] == "2.0"
            assert "properties" not in rr, "JSON Schema metadata keyword leaked to top level!"

    print("  PASS: Case F (dict/list/JSON Schema contracts, literal locks, 2-tier leak gate, --strict/--allow-partial, rerun preservation)")


def test_case_g_three_state_and_document_structure(tmp: Path) -> None:
    print("[TEST G] Topic #108 three-state decoupling, bootstrap non-completed, verification ledger & document_structure...")
    c_in = tmp / "case_g_in"
    c_work = tmp / "case_g_work"
    c_out = tmp / "case_g_out"
    c_in.mkdir(parents=True)
    synthesize_two_column_paper(c_in / "paper_g.pdf")
    case_json = c_in / "case.json"
    case_json.write_text(json.dumps({"case_id": "case-g-108", "output_contract": {"tag": "t108"}}), encoding="utf-8")

    # 1. Bootstrap MUST NEVER emit completed
    pb = _run_cmd([
        sys.executable, str(BOOTSTRAP_SCRIPT),
        "--case", str(case_json),
        "--work-dir", str(c_work),
        "--output-dir", str(c_out),
    ])
    assert pb.returncode == 0
    boot_res = json.loads((c_out / "result.json").read_text(encoding="utf-8"))
    assert boot_res["case_status"] != "completed" and boot_res["status"] != "completed"
    assert boot_res["parse_status"] == "partial"
    assert isinstance(boot_res["missing_information"], list)
    assert boot_res["verification"]["status"] == "fail"

    # 2. Full pipeline populates decoupled state, 7-item verification, document_structure, AND parsed_result
    pp = _run_cmd([
        sys.executable, str(RUN_PIPELINE),
        "--case", str(case_json),
        "--work-dir", str(c_work),
        "--output-dir", str(c_out),
        "--strict",
    ])
    assert pp.returncode == 0, f"Case G pipeline failed:\n{pp.stdout}\n{pp.stderr}"
    res = json.loads((c_out / "result.json").read_text(encoding="utf-8"))
    assert res["parse_status"] == "ok"
    assert res["case_status"] == "completed" and res["status"] == "completed"
    assert res["missing_information"] == []

    ver = res["verification"]
    assert ver["status"] == "pass"
    for chk_name in (
        "output_contract_integrity",
        "required_fields_populated",
        "anchor_validity",
        "glyph_integrity",
        "reading_order_integrity",
        "table_extraction_integrity",
        "ocr_fallback_honesty",
    ):
        assert ver[chk_name]["status"] == "pass", f"Expected {chk_name}=pass, got {ver[chk_name]}"

    ds = res["document_structure"]
    assert ds["title"] and "Layout-Faithful Multi-Column Parsing" in ds["title"]
    assert ds["authors"] and "Alice Chen" in ds["authors"]
    assert ds["abstract"] and "deterministic layout parser" in ds["abstract"]
    assert len(ds["sections"]) >= 4 and all("page_span" in s for s in ds["sections"])
    assert len(ds["tables"]) >= 3
    for t in ds["tables"]:
        for tk in ("headers", "row_count", "col_count", "pages"):
            assert tk in t
    assert len(ds["figures"]) >= 1
    assert len(ds["equations"]) >= 1
    assert len(ds["footnotes"]) >= 1
    assert ds["references_count"] == 3
    assert ds["running_elements_count"] >= 6
    assert "parsed_result" in res and res["parsed_result"]["full_document_json"] == "parsed_document.json"
    print("  PASS: Case G (three-state decoupling, bootstrap non-completed, 7-item verification, document_structure)")


def synthesize_precision_regression_pdf(pdf_path: Path) -> None:
    """Synthesize PDF testing PUA bullets, 2-col short Abstract tail, References bottom 20%, © 2024/mix/dim, 10^{5} cell, f(1)=x+1 (1), stacked booktabs."""
    reg_file, bold_file = _find_unicode_fonts()
    doc = pymupdf.open()

    def register_fonts(pg: Any) -> Tuple[str, str]:
        if reg_file and bold_file:
            pg.insert_font(fontname="ureg", fontfile=reg_file)
            pg.insert_font(fontname="ubold", fontfile=bold_file)
            return "ureg", "ubold"
        return "helv", "hebo"

    # Page 1: 2-column with short Abstract tail line, PUA bullets, ruled table with 10^{5} & H_{2}O & "Figure 1" cell, and equation f(1) = x + 1 (1)
    p1 = doc.new_page(width=595, height=842)
    freg, fbold = register_fonts(p1)
    p1.insert_text((54, 800), "© 2024", fontname=freg, fontsize=8.5)
    p1.insert_text((54, 72), "Precision Regression Study on Scientific Layout Parsing", fontname=fbold, fontsize=14.0)
    p1.insert_text((54, 96), "Abstract", fontname=fbold, fontsize=10.5)
    # 2 full-width spanning lines + 1 SHORT tail line that does NOT cross the central gutter!
    _draw_wrapped_lines(
        p1,
        54,
        112,
        [
            "Full-width abstract line one spans cleanly across both left and right columns of this synthetic test paper.",
            "Full-width abstract line two also crosses the central gutter before ending on a very short trailing phrase",
            "ABSTRACT_TAIL_SENTINEL.",
        ],
        fontname=freg,
        fontsize=9.5,
        leading=12.5,
    )

    # Left column with PUA bullets (\uf0b7, \uf0a7, \uf0d8, \uf0fc) and body lines
    p1.insert_text((54, 175), "1 Methods", fontname=fbold, fontsize=11.0)
    _draw_wrapped_lines(
        p1,
        54,
        193,
        [
            "\uf0b7 First bullet item with PUA symbol.",
            "\uf0a7 Second bullet item with PUA square.",
            "\uf0d8 Third bullet item with PUA arrow.",
            "\uf0fc Fourth bullet item with PUA check.",
            "Normal left-column prose line one here.",
            "Normal left-column prose line two here.",
            "Normal left-column prose line three here.",
            "Normal left-column prose line four here.",
        ],
        fontname=freg,
        fontsize=9.5,
        leading=12.5,
    )

    # Right column with equation f(1) = x + 1  (1) and legitimate margin word "mix" / "dim"
    p1.insert_text((312, 175), "2 Formulation", fontname=fbold, fontsize=11.0)
    _draw_wrapped_lines(
        p1,
        312,
        193,
        [
            "Right column text establishes two-column",
            "gutter symmetry cleanly across the page.",
            "Additional right column line three here.",
            "Additional right column line four here.",
            "Additional right column line five here.",
            "Additional right column line six here.",
        ],
        fontname=freg,
        fontsize=9.5,
        leading=12.5,
    )
    p1.insert_text((322, 290), "f(1) = x + 1", fontname=freg, fontsize=10.0)
    p1.insert_text((518, 290), "(1)", fontname=freg, fontsize=10.0)
    # Word "mix" and "dim" near bottom margin (must NOT be misclassified as Roman page numbers!)
    p1.insert_text((312, 765), "mix", fontname=freg, fontsize=9.5)
    p1.insert_text((312, 780), "dim", fontname=freg, fontsize=9.5)

    # Ruled Table 1 with superscript 10^{5}, subscript H_{2}O, and a cell starting with "Figure 1"
    p1.insert_text((54, 345), "Table 1. Scientific cell notation fidelity check.", fontname=fbold, fontsize=9.5)
    xs = [54, 210, 380, 540]
    ys = [356, 382, 408]
    for y in ys:
        p1.draw_line((xs[0], y), (xs[-1], y), width=0.8)
    for x in xs:
        p1.draw_line((x, ys[0]), (x, ys[-1]), width=0.8)
    p1.insert_text((62, 373), "Reference", fontname=fbold, fontsize=9.0)
    p1.insert_text((218, 373), "Concentration", fontname=fbold, fontsize=9.0)
    p1.insert_text((388, 373), "Solvent", fontname=fbold, fontsize=9.0)
    p1.insert_text((62, 399), "Figure 1 panel", fontname=freg, fontsize=9.0)
    p1.insert_text((218, 399), "10", fontname=freg, fontsize=9.0)
    p1.insert_text((229, 395.5), "5", fontname=freg, fontsize=6.0)
    p1.insert_text((388, 399), "H", fontname=freg, fontsize=9.0)
    p1.insert_text((395, 401.5), "2", fontname=freg, fontsize=6.0)
    p1.insert_text((399, 399), "O", fontname=freg, fontsize=9.0)

    # Two stacked booktabs tables separated by prose + caption (must split into 2 tables!)
    p1.insert_text((54, 448), "Table 2. First stacked booktabs table.", fontname=fbold, fontsize=9.5)
    p1.draw_line((54, 458), (540, 458), width=1.0)
    p1.draw_line((54, 478), (540, 478), width=0.6)
    p1.draw_line((54, 514), (540, 514), width=1.0)
    p1.insert_text((64, 472), "Metric", fontname=fbold, fontsize=9.0)
    p1.insert_text((300, 472), "Value", fontname=fbold, fontsize=9.0)
    p1.insert_text((64, 498), "Alpha", fontname=freg, fontsize=9.0)
    p1.insert_text((300, 498), "0.91", fontname=freg, fontsize=9.0)

    p1.insert_text((54, 540), "Table 3. Second stacked booktabs table.", fontname=fbold, fontsize=9.5)
    p1.draw_line((54, 550), (540, 550), width=1.0)
    p1.draw_line((54, 570), (540, 570), width=0.6)
    p1.draw_line((54, 606), (540, 606), width=1.0)
    p1.insert_text((64, 564), "Model", fontname=fbold, fontsize=9.0)
    p1.insert_text((300, 564), "Score", fontname=fbold, fontsize=9.0)
    p1.insert_text((64, 590), "Beta", fontname=freg, fontsize=9.0)
    p1.insert_text((300, 590), "0.99", fontname=freg, fontsize=9.0)

    # Page 2: References reaching into bottom 20% (y >= 680) in small font (8.0pt) -> MUST NOT be stolen as footnotes!
    p2 = doc.new_page(width=595, height=842)
    freg2, fbold2 = register_fonts(p2)
    p2.insert_text((54, 72), "References", fontname=fbold2, fontsize=11.0)
    y_ref = 96.0
    for idx in range(1, 23):
        p2.insert_text(
            (54, y_ref),
            f"[{idx}] Author{idx}, A. Synthetic bibliography entry number {idx} for regression testing. J. Test 2024.",
            fontname=freg2,
            fontsize=8.0,
        )
        y_ref += 32.0  # spans y=96..768 (deep into bottom 20% of 842pt page!)

    doc.save(str(pdf_path))
    doc.close()


def test_case_h_parser_precision_regressions(tmp: Path) -> None:
    print("[TEST H] Parser regressions: PUA bullets, 2-col Abstract tail, References bottom 20%, 10^{5} cell, f(1)=x+1 (1), booktabs split, cross-page cols...")
    c_in = tmp / "case_h_in"
    c_work = tmp / "case_h_work"
    c_out = tmp / "case_h_out"
    c_in.mkdir(parents=True)
    pdf_path = c_in / "regressions.pdf"
    synthesize_precision_regression_pdf(pdf_path)

    case_json = c_in / "case.json"
    case_json.write_text(json.dumps({"case_id": "case-h-reg", "output_contract": {"ok_tag": "h1"}}), encoding="utf-8")

    proc = _run_cmd([
        sys.executable, str(RUN_PIPELINE),
        "--case", str(case_json),
        "--work-dir", str(c_work),
        "--output-dir", str(c_out),
        "--strict",
    ])
    assert proc.returncode == 0, f"Case H failed:\n{proc.stdout}\n{proc.stderr}"
    res = json.loads((c_out / "result.json").read_text(encoding="utf-8"))
    parsed = json.loads((c_out / "parsed_document.json").read_text(encoding="utf-8"))
    tables_doc = json.loads((c_out / "tables.json").read_text(encoding="utf-8"))

    # 1. PUA bullets normalized -> zero garbled blocks, status=completed (NOT partial!)
    assert res["status"] == "completed", f"PUA bullets caused false partial: {res['uncertainty']}"
    assert res["verification"]["glyph_integrity"]["status"] == "pass"

    # 2. 2-col Abstract short trailing line preserved (not truncated!)
    abs_txt = parsed["metadata"].get("abstract") or ""
    assert "ABSTRACT_TAIL_SENTINEL" in abs_txt, f"Short Abstract tail line was truncated! abstract={abs_txt!r}"

    # 3. References bottom 20% NOT stolen by FOOTNOTE_START_RE!
    assert len(parsed["references"]) == 22, f"Expected all 22 references preserved, got {len(parsed['references'])} (footnotes={parsed['footnotes']})"
    assert len(parsed["footnotes"]) == 0, f"References were falsely stolen into footnotes: {parsed['footnotes']}"

    # 4. © 2024 not extracted as printed_page_label & mix/dim not stripped as Roman page numbers
    p1_meta = next(p for p in parsed["pages"] if p["page_pdf_index"] == 1)
    assert p1_meta.get("printed_page_label") != "2024", "Copyright year 2024 falsely extracted as printed_page_label!"
    running_txts = [r["text"].strip().lower() for r in parsed["running_elements"]]
    assert "mix" not in running_txts and "dim" not in running_txts, f"Valid words mix/dim stripped as page numbers: {running_txts}"

    # 5. Table cell 10^{5} & H_{2}O preserved AND "Figure 1 panel" inside table_cell NOT misclassified as figure_caption
    t1 = next((t for t in tables_doc["tables"] if t.get("table_number") == "1"), None)
    assert t1 is not None
    flat_t1 = " ".join(" ".join(r) for r in t1["matrix"])
    assert "10^{5}" in flat_t1, f"Cell superscript 10^{{5}} lost! Got: {t1['matrix']}"
    assert "H_{2}O" in flat_t1, f"Cell subscript H_{{2}}O lost! Got: {t1['matrix']}"
    assert len(parsed["figure_captions"]) == 0, f"table_cell misclassified as figure_caption: {parsed['figure_captions']}"

    # 6. Stacked booktabs tables split cleanly into Table 2 and Table 3 (both end-to-end and directly in booktabs detector)
    t_nums = {t.get("table_number") for t in tables_doc["tables"]}
    assert "2" in t_nums and "3" in t_nums, f"Stacked booktabs tables were merged instead of split: {tables_doc['tables']}"
    doc_h = pymupdf.open(str(pdf_path))
    try:
        bt_direct = table_mod._detect_booktabs_tables_pymupdf(doc_h[0], existing_boxes=[t1["bbox"]])
        assert len(bt_direct) == 2, f"Booktabs detector merged stacked tables instead of splitting: {bt_direct}"
    finally:
        doc_h.close()

    # 7. Equation f(1) = x + 1 (1) preserves f(1) (right-hand removesuffix)
    eqs = parsed["equations"]
    assert any(e.get("label") == "(1)" and "f(1)" in e["expression"] for e in eqs), f"Equation f(1) corrupted: {eqs}"

    # 8. Cross-page stitching preserves wider column count without silent truncation
    mock_tables = [
        {
            "table_id": "p1_t1", "page_pdf_index": 1, "table_number": "9", "is_continued_caption": False,
            "caption": "Table 9. Wide continuation.", "bbox": [50, 500, 540, 750], "header_rows": 1,
            "col_count": 2, "extraction_mode": "vector_text", "footnotes": [],
            "matrix": [["A", "B"], ["1", "2"]],
        },
        {
            "table_id": "p2_t1", "page_pdf_index": 2, "table_number": "9", "is_continued_caption": True,
            "caption": "Table 9 (continued).", "bbox": [50, 80, 540, 220], "header_rows": 1,
            "col_count": 3, "extraction_mode": "vector_text", "footnotes": [],
            "matrix": [["3", "4", "EXTRA_COL"]],
        },
    ]
    stitched = table_mod._stitch_continued_tables(mock_tables, {1: 842.0, 2: 842.0})
    assert len(stitched) == 1 and stitched[0]["col_count"] == 3
    assert any("EXTRA_COL" in r for r in stitched[0]["matrix"]), f"Cross-page stitching truncated column: {stitched[0]['matrix']}"

    # 9. Born-digital multi-figure page MUST NOT be mislabeled as hybrid_needs_ocr
    import pdf_triage as triage_mod
    cls_fig = triage_mod._classify_page(
        char_count=160,
        text_coverage=0.12,
        image_coverage=0.55,
        image_count=3,
        garble_info={"is_garbled": False},
        max_single_image_coverage=0.22,
        has_caption_or_prose=True,
    )
    assert cls_fig == "born_digital", f"Born-digital figure page misclassified as {cls_fig}!"

    print("  PASS: Case H (PUA bullets, Abstract tail, References protection, ©/mix/dim, 10^{5}, f(1) suffix, booktabs split, lossless stitch, figure triage)")


def test_case_i_malformed_reuse_multipdf_nonpdf_ocr(tmp: Path) -> None:
    print("[TEST I] Malformed case.json, reuse-dir anti-contamination, multi-PDF, non-PDF page=null, and OCR block promotion...")
    # 1. Malformed case.json MUST NOT crash with JSONDecodeError
    m_in = tmp / "case_i_malformed"
    m_work = tmp / "case_i_mwork"
    m_out = tmp / "case_i_mout"
    m_in.mkdir(parents=True)
    bad_case = m_in / "case.json"
    bad_case.write_text("{not valid json!!!", encoding="utf-8")
    pm = _run_cmd([
        sys.executable, str(RUN_PIPELINE),
        "--case", str(bad_case),
        "--work-dir", str(m_work),
        "--output-dir", str(m_out),
    ])
    assert pm.returncode == 0, f"Malformed case.json crashed:\n{pm.stdout}\n{pm.stderr}"
    rm = json.loads((m_out / "result.json").read_text(encoding="utf-8"))
    assert rm["parse_status"] == "failed" and rm["case_status"] == "blocked" and rm["status"] == "blocked"
    assert any(m["field"] == "case.json" for m in rm["missing_information"])

    # 2. Reuse-directory anti-contamination: healthy Case 1 followed by corrupted Case 2 in SAME work_dir & output_dir
    r_work = tmp / "case_i_reuse_work"
    r_out = tmp / "case_i_reuse_out"
    r1_in = tmp / "case_i_r1"
    r2_in = tmp / "case_i_r2"
    r1_in.mkdir(parents=True)
    r2_in.mkdir(parents=True)
    synthesize_two_column_paper(r1_in / "good.pdf")
    c1 = r1_in / "case.json"
    c1.write_text(json.dumps({"case_id": "reuse-case-1"}), encoding="utf-8")
    p_r1 = _run_cmd([sys.executable, str(RUN_PIPELINE), "--case", str(c1), "--work-dir", str(r_work), "--output-dir", str(r_out)])
    assert p_r1.returncode == 0
    assert (r_out / "parsed_document.json").is_file()

    (r2_in / "bad.pdf").write_bytes(b"CORRUPT_DATA_NOT_PDF")
    c2 = r2_in / "case.json"
    c2.write_text(json.dumps({"case_id": "reuse-case-2"}), encoding="utf-8")
    p_r2 = _run_cmd([sys.executable, str(RUN_PIPELINE), "--case", str(c2), "--work-dir", str(r_work), "--output-dir", str(r_out)])
    assert p_r2.returncode == 0
    r2_res = json.loads((r_out / "result.json").read_text(encoding="utf-8"))
    assert r2_res["case_id"] == "reuse-case-2"
    assert r2_res["parse_status"] == "failed" and r2_res["case_status"] == "blocked"
    assert not (r_out / "parsed_document.json").is_file(), "Stale parsed_document.json contaminated unreadable case!"
    assert not any(a["path"] == "parsed_document.json" for a in r2_res["artifacts"])
    assert not any(a["type"] == "image_preview_png" for a in r2_res["artifacts"]), "Stale crops leaked into unreadable case!"
    assert all("reuse-case-1" not in json.dumps(cr) for cr in r2_res["change_records"])
    assert len(r2_res["change_records"]) <= 4, f"Old prior_changes leaked from Case 1: {r2_res['change_records']}"

    # 3. discover_input_pdfs excludes output_contract paths & records multiple PDFs in uncertainty
    mp_in = tmp / "case_i_multi"
    mp_in.mkdir(parents=True)
    ext_dir = tmp / "case_i_external_out"
    ext_dir.mkdir(parents=True)
    ext_out_pdf = ext_dir / "contract_target.pdf"
    ext_out_pdf.write_bytes(b"%PDF-1.4 dummy")
    synthesize_two_column_paper(mp_in / "primary.pdf")
    synthesize_two_column_paper(mp_in / "secondary.pdf")
    mp_case_data = {
        "case_id": "case-i-multi",
        "inputs": {"pdf": "primary.pdf"},
        "output_contract": {"deliverable": str(ext_out_pdf)},
    }
    mp_case = mp_in / "case.json"
    mp_case.write_text(json.dumps(mp_case_data), encoding="utf-8")
    discovered = common_mod.discover_input_pdfs(None, mp_case, mp_case_data)
    assert discovered[0].name == "primary.pdf"
    assert all(p.name != "contract_target.pdf" for p in discovered), f"output_contract path leaked into discover_input_pdfs: {discovered}"
    pmp = _run_cmd([
        sys.executable, str(RUN_PIPELINE),
        "--case", str(mp_case),
        "--work-dir", str(tmp / "mp_w"),
        "--output-dir", str(tmp / "mp_o"),
    ])
    assert pmp.returncode == 0
    rmp = json.loads((tmp / "mp_o" / "result.json").read_text(encoding="utf-8"))
    assert any("Multiple PDF files discovered" in u["detail"] for u in rmp["uncertainty"])

    # 4. Non-PDF Markdown/JATS input: lightweight extraction with strict page=null (NEVER page=1)
    np_in = tmp / "case_i_nonpdf"
    np_in.mkdir(parents=True)
    (np_in / "paper.md").write_text(
        "# Unpaginated Markdown Study\n\n## Introduction\n\nThis is a non-PDF markdown manuscript.\n",
        encoding="utf-8",
    )
    np_case = np_in / "case.json"
    np_case.write_text(json.dumps({"case_id": "case-i-nonpdf", "output_contract": {"src_tag": "md-1"}}), encoding="utf-8")
    pnp = _run_cmd([
        sys.executable, str(RUN_PIPELINE),
        "--case", str(np_case),
        "--work-dir", str(tmp / "np_w"),
        "--output-dir", str(tmp / "np_o"),
        "--strict",
    ])
    assert pnp.returncode == 0, f"Non-PDF pipeline failed:\n{pnp.stdout}\n{pnp.stderr}"
    rnp = json.loads((tmp / "np_o" / "result.json").read_text(encoding="utf-8"))
    pnp_doc = json.loads((tmp / "np_o" / "parsed_document.json").read_text(encoding="utf-8"))
    assert rnp["status"] == "completed" and rnp["verification"]["anchor_validity"]["status"] == "pass"
    assert len(pnp_doc["blocks"]) >= 2
    assert all(b["page_pdf_index"] is None for b in pnp_doc["blocks"]), "Non-PDF input fabricated an integer page!"

    # 5. High-confidence OCR page promoted into structured blocks & title (avoids 0 blocks / title=None)
    ocr_blocks = struct_mod._promote_high_confidence_ocr_blocks(
        blocks=[],
        ocr_pages=[{
            "page_pdf_index": 1,
            "status": "reported",
            "mean_confidence": 91.5,
            "engine": "tesseract_cli",
            "text": "Scanned Quantum Materials Paper\n\n1 Introduction\n\nMeasured conductivity reached 4.2 S/m at 300 K.",
        }],
        triage={"pages": [{"page_pdf_index": 1, "width": 595.0, "height": 842.0}]},
        body_size=10.0,
    )
    assert len(ocr_blocks) >= 3
    meta_ocr, _ = struct_mod._extract_metadata(ocr_blocks, 10.0, {})
    assert meta_ocr["title"] == "Scanned Quantum Materials Paper"

    print("  PASS: Case I (malformed case.json, reuse anti-contamination, multi-PDF, non-PDF page=null, OCR promotion)")


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="lit_parse_test_") as tmp_str:
        tmp = Path(tmp_str)
        test_case_a_two_column_paper(tmp)
        test_case_b_scanned_pdf(tmp)
        test_case_c_corrupted_and_encrypted(tmp)
        test_case_e_raster_table_and_garble(tmp)
        test_case_f_contract_and_two_tier_leaks(tmp)
        test_case_g_three_state_and_document_structure(tmp)
        test_case_h_parser_precision_regressions(tmp)
        test_case_i_malformed_reuse_multipdf_nonpdf_ocr(tmp)
    test_case_d_harbor_compliance()
    print("\nALL TESTS PASSED 100%!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
