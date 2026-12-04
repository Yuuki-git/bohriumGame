#!/usr/bin/env python3
"""Comprehensive End-to-End Automated Test Suite for LaTeX Writing & Compilation Harbor Skill (V2)."""

import os
import sys

os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
sys.dont_write_bytecode = True

import hashlib
import json
import re
import shlex
import shutil
import struct
import subprocess
import tempfile
import zlib
from pathlib import Path
from typing import List, Optional, Tuple

CHALLENGE_DIR = Path(__file__).resolve().parent.parent
SUBMISSION_DIR = CHALLENGE_DIR / "submission"
WORKFLOW_CLI = SUBMISSION_DIR / "scripts" / "latex_workflow.py"


def run_cli(*args: str, expect_rc: int = 0) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    cmd = [sys.executable, "-B", str(WORKFLOW_CLI), *args]
    proc = subprocess.run(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        env=env,
        timeout=240,
        check=False,
    )
    out = proc.stdout.decode("utf-8", errors="replace")
    if proc.returncode != expect_rc:
        raise AssertionError(
            f"CLI command {args} returned {proc.returncode}, expected {expect_rc}.\nOutput:\n{out}"
        )
    return proc


def write_utf8(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text.replace("\r\n", "\n"), encoding="utf-8", newline="\n")


def write_minimal_valid_png(path: Path, width: int = 120, height: int = 60) -> None:
    """Create a genuine valid RGB PNG image using Python stdlib only."""
    path.parent.mkdir(parents=True, exist_ok=True)

    def _chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    raw_rows = bytearray()
    for y in range(height):
        raw_rows.append(0)
        for x in range(width):
            raw_rows.extend((30, 90, 180) if (x // 15 + y // 15) % 2 == 0 else (230, 240, 250))
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    png_bytes = (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", ihdr)
        + _chunk(b"IDAT", zlib.compress(bytes(raw_rows)))
        + _chunk(b"IEND", b"")
    )
    path.write_bytes(png_bytes)


def test_1_broken_multifile_autofix_graphicspath_visual_qa_and_guards() -> None:
    print("\n=== Test 1: Multi-File Broken Project + \\graphicspath + Autofix + Visual QA + Anti-Destructive Guard ===")
    with tempfile.TemporaryDirectory(prefix="harbor_latex_t1_") as tmp:
        root = Path(tmp)
        in_dir = root / "input"
        work_dir = root / "work"
        out_dir = root / "output"

        write_minimal_valid_png(in_dir / "figs" / "arch.png")

        write_utf8(
            in_dir / "case.json",
            json.dumps(
                {
                    "case_id": "t1_multifile_repair",
                    "task_mode": "fix_broken_latex",
                    "main_tex": "main.tex",
                    "output_contract": {
                        "manuscript_entry": "latex_src/main.tex",
                        "pdf_deliverable": "final_paper.pdf",
                        "audit_clean": False,
                        "errors_fixed": [],
                    },
                },
                indent=2,
            ),
        )
        write_utf8(
            in_dir / "task.md",
            "# Task\nRepair all compilation, cross-reference, table, math, figure, and bibliography errors and deliver `/app/output/final_paper.pdf`.\n",
        )

        # Custom .sty that loads xcolor with [dvipsnames]
        write_utf8(
            in_dir / "myconf.sty",
            "\\NeedsTeXFormat{LaTeX2e}\n"
            "\\ProvidesPackage{myconf}[2026/01/01 Custom Project Style]\n"
            "\\RequirePackage[dvipsnames]{xcolor}\n"
            "\\RequirePackage{amsmath,amssymb,booktabs,graphicx}\n",
        )

        # Bugs: cleveref before hyperref (F02), xcolor option clash (F03), \graphicspath{{figs/}}
        write_utf8(
            in_dir / "main.tex",
            "\\documentclass[11pt,a4paper]{article}\n"
            "\\usepackage[T1]{fontenc}\n"
            "\\usepackage{myconf}\n"
            "\\usepackage[table]{xcolor}\n"
            "\\usepackage{cleveref}\n"
            "\\usepackage[colorlinks=true,linkcolor=blue,citecolor=blue]{hyperref}\n"
            "\\graphicspath{{figs/}}\n"
            "\\title{Spectral Stability of Adaptive Graph Operators}\n"
            "\\author{Alice Zhang \\and Bob Li}\n"
            "\\date{2026}\n"
            "\\begin{document}\n"
            "\\maketitle\n"
            "\\begin{abstract}\n"
            "We analyze adaptive graph operators and validate convergence across multi-scale benchmarks.\n"
            "\\end{abstract}\n"
            "\\input{sections/intro}\n"
            "\\input{sections/method}\n"
            "\\input{sections/experiments}\n"
            "\\bibliographystyle{plain}\n"
            "\\bibliography{refs}\n"
            "\\end{document}\n",
        )

        # Citekey typo: missing2024 (in refs.bib: mising2024) + figure using \graphicspath
        write_utf8(
            in_dir / "sections" / "intro.tex",
            "\\section{Introduction}\n"
            "\\label{sec:intro}\n"
            "Spectral graph regularization builds on classical matrix perturbation theory \\cite{horn2012matrix} "
            "and recent adaptive filtering advances \\cite{missing2024}.\n"
            "Figure~\\ref{fig:arch} illustrates our pipeline; details are in \\cref{sec:method} and Table~\\ref{tab:main}.\n"
            "\\begin{figure}[htbp]\n"
            "  \\centering\n"
            "  \\includegraphics[width=0.45\\linewidth]{arch}\n"
            "  \\caption{Overview of the adaptive spectral filtering architecture.}\n"
            "  \\label{fig:arch}\n"
            "\\end{figure}\n",
        )

        # Nested align inside equation (F05) + undefined macro \Rset
        write_utf8(
            in_dir / "sections" / "method.tex",
            "\\section{Methodology}\n"
            "\\label{sec:method}\n"
            "Let $x \\in \\Rset^n$ denote the graph signal. We minimize the energy in \\cref{eq:energy}:\n"
            "\\begin{equation}\n"
            "\\label{eq:energy}\n"
            "\\begin{align}\n"
            "  \\mathcal{E}(x) &= x^\\top (I + \\alpha L) x + \\mu \\|x\\|_2^2 \\\\\n"
            "                 &\\ge \\mu \\|x\\|_2^2.\n"
            "\\end{align}\n"
            "\\end{equation}\n",
        )

        # Extra '&' + unescaped '92.4%' (F04) + \label before \caption (F01)
        write_utf8(
            in_dir / "sections" / "experiments.tex",
            "\\section{Experiments}\n"
            "\\label{sec:exp}\n"
            "Quantitative accuracy and latency are reported in Table~\\ref{tab:main}.\n"
            "\\begin{table}[htbp]\n"
            "  \\centering\n"
            "  \\label{tab:main}\n"
            "  \\caption{Benchmark accuracy and runtime across three graph datasets.}\n"
            "  \\begin{tabular}{lccc}\n"
            "    \\toprule\n"
            "    Method & Cora & CiteSeer & Latency (ms) \\\\\n"
            "    \\midrule\n"
            "    BaselineGCN & 81.5 & & 70.3 & 14.2 \\\\\n"
            "    AdaptiveSpec & 92.4% & 78.6 & 11.8 \\\\\n"
            "    \\bottomrule\n"
            "  \\end{tabular}\n"
            "\\end{table}\n",
        )

        # Include a real BibTeX warning entry (missing journal? No, @article with empty pages triggers warning or @misc)
        # Specifically: @article with both volume and number triggers BibTeX warning (exit code 1!), testing V2 bib_ok!
        write_utf8(
            in_dir / "refs.bib",
            "@book{horn2012matrix,\n"
            "  author    = {Roger A. Horn and Charles R. Johnson},\n"
            "  title     = {Matrix Analysis},\n"
            "  publisher = {Cambridge University Press},\n"
            "  year      = {2012}\n"
            "}\n\n"
            "@article{mising2024,\n"
            "  author  = {Chen, Lin and Wang, Hao},\n"
            "  title   = {Adaptive Spectral Graph Filtering at Scale},\n"
            "  journal = {Journal of Scientific Computing},\n"
            "  volume  = {98},\n"
            "  year    = {2024}\n"
            "}\n",
        )

        # 1. Prepare + baseline compile + diagnose
        run_cli("prepare", "--input-dir", str(in_dir), "--work-dir", str(work_dir), "--output-dir", str(out_dir))
        insp = json.loads((work_dir / "project_inspection.json").read_text(encoding="utf-8"))
        assert "figs/" in insp["graphics_paths"], "Must parse \\graphicspath{{figs/}}!"
        # Verify figs/arch.png did NOT trigger a false-positive E09 missing graphic error!
        e09s = [h for h in insp["static_hazards"] if h["code"] == "E09_MISSING_SUBFILE_OR_GRAPHIC"]
        assert not e09s, f"\\graphicspath{{figs/}} should resolve 'arch' cleanly, got: {e09s}"

        run_cli("compile", "--work-dir", str(work_dir), "--input-dir", str(in_dir), "--allow-failure")
        run_cli("diagnose", "--work-dir", str(work_dir))

        diag = json.loads((work_dir / "diagnostics.json").read_text(encoding="utf-8"))
        prim_codes = {d["code"] for d in diag["primary_diagnostics"]}
        for expected_code in (
            "E02_PACKAGE_OPTION_CLASH",
            "E03_PACKAGE_LOAD_ORDER_OR_CONFLICT",
            "E05_UNDEFINED_CONTROL_SEQUENCE",
            "E06_ILLEGAL_NESTED_OR_MATH_MODE",
            "E07_TABULAR_ALIGNMENT_OR_COLSPEC",
            "E08_UNESCAPED_SPECIAL_OR_BRACE",
            "E10_FLOAT_LABEL_CAPTION_ORDER",
            "E12_UNRESOLVED_CITATION_OR_REF",
        ):
            assert expected_code in prim_codes, f"Missing expected diagnostic code {expected_code}!"

        # Verify fuzzy citekey hint found 'mising2024'
        e12_list = [d for d in diag["primary_diagnostics"] if d["code"] == "E12_UNRESOLVED_CITATION_OR_REF"]
        assert any("mising2024" in d.get("suggested_fix", "") for d in e12_list), "Fuzzy citekey match must suggest 'mising2024'!"

        # 2. Run deterministic autofix (should repair F01, F02, F03, F04, F05 automatically!)
        run_cli("autofix", "--work-dir", str(work_dir), "--input-dir", str(in_dir))
        af_rep = json.loads((work_dir / "autofix_report.json").read_text(encoding="utf-8"))
        rules_applied = {fx["rule_id"] for fx in af_rep["fixes"]}
        print("  Autofix rules applied:", sorted(rules_applied))
        for req_rule in (
            "F01_FLOAT_LABEL_AFTER_CAPTION",
            "F02_CLEVEREF_AFTER_HYPERREF",
            "F03_PACKAGE_OPTION_CLASH",
            "F04_UNESCAPED_PERCENT_AFTER_DIGIT",
            "F05_NESTED_ALIGN_IN_EQUATION",
        ):
            assert req_rule in rules_applied, f"Autofix missed rule {req_rule}!"

        # 3. Apply the remaining 3 semantic fixes (\Rset definition, double '& &', citekey typo)
        main_txt = (work_dir / "project" / "main.tex").read_text(encoding="utf-8")
        main_txt = main_txt.replace("\\graphicspath{{figs/}}\n", "\\graphicspath{{figs/}}\n\\newcommand{\\Rset}{\\mathbb{R}}\n")
        write_utf8(work_dir / "project" / "main.tex", main_txt)

        exp_txt = (work_dir / "project" / "sections" / "experiments.tex").read_text(encoding="utf-8")
        exp_txt = exp_txt.replace("BaselineGCN & 81.5 & & 70.3 & 14.2", "BaselineGCN & 81.5 & 70.3 & 14.2")
        write_utf8(work_dir / "project" / "sections" / "experiments.tex", exp_txt)

        bib_txt = (work_dir / "project" / "refs.bib").read_text(encoding="utf-8").replace("@article{mising2024,", "@article{missing2024,")
        write_utf8(work_dir / "project" / "refs.bib", bib_txt)

        # 4. Test PyMuPDF geometric overflow QA by inserting a wildly overflowing box temporarily
        overflow_exp = exp_txt + "\n\\noindent\\makebox[25cm][l]{OVERFLOW\\_STRESS\\_TEST\\_CLIPPED\\_OUTSIDE\\_PAGE\\_BOUNDARY\\_RIGHT\\_EDGE}\n"
        write_utf8(work_dir / "project" / "sections" / "experiments.tex", overflow_exp)
        run_cli("compile", "--work-dir", str(work_dir), "--input-dir", str(in_dir), "--allow-failure")
        bm_ov = json.loads((work_dir / "build_manifest.json").read_text(encoding="utf-8"))
        lqa_ov = bm_ov["pdf_inspection"]["layout_qa"]
        assert lqa_ov["checked"] is True
        assert not lqa_ov["passed"], f"PyMuPDF layout_qa must detect page-edge clipping! Got: {lqa_ov}"
        print(f"  PyMuPDF visual QA caught page clipping: clipped={lqa_ov['clipped_count']} issues={len(lqa_ov['issues'])}")

        # Restore clean experiments.tex
        write_utf8(work_dir / "project" / "sections" / "experiments.tex", exp_txt)

        # 5. Test Anti-Destructive Guard (commented-out \input AND mutated table number)
        cheat_main = main_txt.replace("\\input{sections/experiments}", "% \\input{sections/experiments}")
        write_utf8(work_dir / "project" / "main.tex", cheat_main)
        run_cli("audit", "--work-dir", str(work_dir), "--input-dir", str(in_dir), "--strict", expect_rc=1)
        ax6_cheat = next(
            a
            for a in json.loads((work_dir / "audit_report.json").read_text(encoding="utf-8"))["axes"]
            if a["axis"] == "ANTI_DESTRUCTIVE_FIX_AND_FACT_CONSERVATION"
        )
        assert not ax6_cheat["passed"], "Audit must block commented-out \\input!"

        write_utf8(work_dir / "project" / "main.tex", main_txt)
        write_utf8(work_dir / "project" / "sections" / "experiments.tex", exp_txt.replace("92.4\\%", "95.0\\%"))
        run_cli("audit", "--work-dir", str(work_dir), "--input-dir", str(in_dir), "--strict", expect_rc=1)
        ax6_mut = next(
            a
            for a in json.loads((work_dir / "audit_report.json").read_text(encoding="utf-8"))["axes"]
            if a["axis"] == "ANTI_DESTRUCTIVE_FIX_AND_FACT_CONSERVATION"
        )
        assert not ax6_mut["passed"], "Audit must block mutated table number 92.4 -> 95.0!"
        write_utf8(work_dir / "project" / "sections" / "experiments.tex", exp_txt)

        # 6. Convergent compile -> strict audit -> strict export
        run_cli("compile", "--work-dir", str(work_dir), "--input-dir", str(in_dir), expect_rc=0)
        run_cli("audit", "--work-dir", str(work_dir), "--input-dir", str(in_dir), "--strict", expect_rc=0)
        run_cli("export", "--work-dir", str(work_dir), "--output-dir", str(out_dir), "--input-dir", str(in_dir), "--strict", expect_rc=0)

        bm = json.loads((out_dir / "build_manifest.json").read_text(encoding="utf-8"))
        assert bm["converged"] is True
        assert bm["pdf_inspection"]["layout_qa"]["passed"] is True
        assert bm["pdf_inspection"]["unresolved_placeholders_in_pdf"] == []
        pdf_txt = (work_dir / "compiled_pdf_text.txt").read_text(encoding="utf-8")
        assert "Table 1" in pdf_txt and "Figure 1" in pdf_txt
        assert (out_dir / "main.pdf").exists()
        assert (out_dir / "final_paper.pdf").exists(), "Requested output filename 'final_paper.pdf' must be mirrored!"
        assert (out_dir / "previews" / "page_01.png").exists()
        assert not list((out_dir / "latex_src").rglob("*.aux"))

        final_res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        assert final_res["status"] == "completed"
        assert final_res["audit_clean"] is True, "Semantic contract auto-mapping must update audit_clean -> True!"
        assert final_res["pdf_deliverable"] == "final_paper.pdf"
        assert len(final_res["errors_fixed"]) >= 5
        print("  [PASS] Test 1 passed completely (autofix F01-F05, \\graphicspath, PyMuPDF visual QA, 8/8 strict axes, contract mapping).")


def test_2_chinese_xelatex_and_unavailable_cjk_font_fallback() -> None:
    print("\n=== Test 2: Chinese XeLaTeX + Unavailable CJK Font/Fontset Detection & F06 Fallback ===")
    with tempfile.TemporaryDirectory(prefix="harbor_latex_t2_") as tmp:
        root = Path(tmp)
        in_dir, work_dir, out_dir = root / "input", root / "work", root / "output"

        write_utf8(in_dir / "case.json", json.dumps({"case_id": "t2_cjk_font_fallback"}, indent=2))
        write_utf8(in_dir / "task.md", "# 任务\n修复中文模板在当前主机缺失字体导致的编译失败并输出高清预览。\n")

        # Use fontset=adobe (requires proprietary Adobe Song Std / Adobe Heiti Std absent on TeX Live!)
        # so is_font_installed() deterministically catches it on both Linux AND Windows!
        write_utf8(
            in_dir / "paper.tex",
            "\\documentclass[UTF8,fontset=adobe,a4paper,11pt]{ctexart}\n"
            "\\usepackage{amsmath,amssymb,booktabs}\n"
            "\\usepackage[colorlinks=true,linkcolor=blue,citecolor=blue]{hyperref}\n"
            "\\title{面向科学计算的多尺度谱正则化方法研究}\n"
            "\\author{张明 \\and 李华}\n"
            "\\date{2026年11月}\n"
            "\\begin{document}\n"
            "\\maketitle\n"
            "\\begin{abstract}\n"
            "本文提出一种保持能量稳定性的多尺度算子逼近方法，并在标准数据集上验证收敛精度 \\cite{liu2025cjk}。\n"
            "\\end{abstract}\n"
            "\\section{模型与收敛性分析}\n"
            "考虑如下正则化目标函数（见式~\\eqref{eq:cjk}）：\n"
            "\\begin{equation}\n"
            "\\label{eq:cjk}\n"
            "  \\Phi(u) = \\frac{1}{2}\\|\\mathcal{A}u - f\\|_2^2 + \\tau \\|\\nabla u\\|_2^2.\n"
            "\\end{equation}\n"
            "实验结果如表~\\ref{tab:cjk} 所示。\n"
            "\\begin{table}[htbp]\n"
            "  \\centering\n"
            "  \\caption{不同网格尺度下的相对误差与耗时对比}\n"
            "  \\label{tab:cjk}\n"
            "  \\begin{tabular}{lcc}\n"
            "    \\toprule\n"
            "    算法名称 & 相对误差 (\\%) & 计算耗时 (s) \\\\\n"
            "    \\midrule\n"
            "    传统共轭梯度 & 3.42\\% & 18.6 \\\\\n"
            "    本文多尺度法 & 0.85\\% & 6.4 \\\\\n"
            "    \\bottomrule\n"
            "  \\end{tabular}\n"
            "\\end{table}\n"
            "\\bibliographystyle{plain}\n"
            "\\bibliography{refs}\n"
            "\\end{document}\n",
        )
        write_utf8(
            in_dir / "refs.bib",
            "@article{liu2025cjk,\n"
            "  author  = {Liu, Wei and Zhao, Qian},\n"
            "  title   = {Multiscale Operators in Scientific Computing},\n"
            "  journal = {Science China Mathematics},\n"
            "  volume  = {68},\n"
            "  pages   = {201--220},\n"
            "  year    = {2025}\n"
            "}\n",
        )

        run_cli("prepare", "--input-dir", str(in_dir), "--work-dir", str(work_dir), "--output-dir", str(out_dir))
        insp = json.loads((work_dir / "project_inspection.json").read_text(encoding="utf-8"))
        assert insp["recommended_engine"] == "xelatex"
        assert insp["cjk_font_plan"]["fandol_available"] is True
        e04s = [h for h in insp["static_hazards"] if h["code"] == "E04_ENGINE_OR_FONT_MISMATCH"]
        assert e04s, f"Expected E04 hazard for unavailable fontset=adobe! Hazards: {insp['static_hazards']}"
        print("  Detected unavailable CJK fontset:", e04s[0]["message"])

        # Run autofix -> F06 must rewrite fontset=adobe -> fontset=fandol cleanly!
        run_cli("autofix", "--work-dir", str(work_dir), "--input-dir", str(in_dir))
        af = json.loads((work_dir / "autofix_report.json").read_text(encoding="utf-8"))
        assert any(fx["rule_id"] == "F06_UNAVAILABLE_CJK_FONT_FALLBACK" for fx in af["fixes"])
        assert af["font_substitutions"], "Font substitution must be logged!"

        run_cli("compile", "--work-dir", str(work_dir), "--input-dir", str(in_dir), expect_rc=0)
        run_cli("audit", "--work-dir", str(work_dir), "--input-dir", str(in_dir), "--strict", expect_rc=0)
        run_cli("export", "--work-dir", str(work_dir), "--output-dir", str(out_dir), "--input-dir", str(in_dir), "--strict", expect_rc=0)

        pdf_txt = (work_dir / "compiled_pdf_text.txt").read_text(encoding="utf-8")
        assert "多尺度" in pdf_txt and "0.85%" in pdf_txt and "\ufffd" not in pdf_txt
        res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        assert res["status"] == "completed"
        assert any("fontset=adobe" in u for u in res["uncertainties"]), "Font substitution must be disclosed in result.json['uncertainties']!"
        print("  [PASS] Test 2 passed completely (E04 detection -> F06 fontset=fandol fallback -> xelatex -> 8/8 axes -> transparent disclosure).")


def test_3_biblatex_biber_nested_bib_compilation() -> None:
    print("\n=== Test 3: biblatex + biber Compilation with Nested bib/refs.bib ===")
    with tempfile.TemporaryDirectory(prefix="harbor_latex_t3_") as tmp:
        root = Path(tmp)
        in_dir, work_dir, out_dir = root / "input", root / "work", root / "output"

        write_utf8(in_dir / "case.json", json.dumps({"case_id": "t3_biblatex_biber"}, indent=2))
        write_utf8(in_dir / "task.md", "# Task\nCompile a modern biblatex + biber LaTeX manuscript with nested `bib/refs.bib`.\n")
        write_utf8(
            in_dir / "main.tex",
            "\\documentclass[11pt,a4paper]{article}\n"
            "\\usepackage[T1]{fontenc}\n"
            "\\usepackage{amsmath,amssymb,booktabs}\n"
            "\\usepackage[backend=biber,style=numeric]{biblatex}\n"
            "\\addbibresource{bib/refs.bib}\n"
            "\\usepackage[colorlinks=true,linkcolor=blue,citecolor=blue]{hyperref}\n"
            "\\title{Structured Neural Surrogates for Partial Differential Equations}\n"
            "\\author{Wei Chen \\and Sarah Park}\n"
            "\\date{2026}\n"
            "\\begin{document}\n"
            "\\maketitle\n"
            "\\begin{abstract}\n"
            "We benchmark operator-learning surrogates with Biber-managed bibliography convergence.\n"
            "\\end{abstract}\n"
            "\\section{Background}\n"
            "Fourier neural operators learn mappings between infinite-dimensional function spaces \\parencite{li2021fno}.\n"
            "\\begin{equation}\n"
            "\\label{eq:fno}\n"
            "  u_{t+1} = \\sigma\\left(W u_t + \\mathcal{F}^{-1}(R \\cdot \\mathcal{F}(u_t))\\right).\n"
            "\\end{equation}\n"
            "\\printbibliography\n"
            "\\end{document}\n",
        )
        write_utf8(
            in_dir / "bib" / "refs.bib",
            "@inproceedings{li2021fno,\n"
            "  author    = {Zongyi Li and Nikola Kovachki and Kamyar Azizzadenesheli and Burigede Liu and Kaushik Bhattacharya and Andrew Stuart and Anima Anandkumar},\n"
            "  title     = {Fourier Neural Operator for Parametric Partial Differential Equations},\n"
            "  booktitle = {International Conference on Learning Representations (ICLR)},\n"
            "  year      = {2021}\n"
            "}\n",
        )

        run_cli("prepare", "--input-dir", str(in_dir), "--work-dir", str(work_dir), "--output-dir", str(out_dir))
        insp = json.loads((work_dir / "project_inspection.json").read_text(encoding="utf-8"))
        assert insp["recommended_bib_tool"] == "biber", f"Expected biber, got {insp['recommended_bib_tool']}"
        assert "bib/refs.bib" in insp["resolved_bib_files"]

        run_cli("compile", "--work-dir", str(work_dir), "--input-dir", str(in_dir), expect_rc=0)
        run_cli("audit", "--work-dir", str(work_dir), "--input-dir", str(in_dir), "--strict", expect_rc=0)
        run_cli("export", "--work-dir", str(work_dir), "--output-dir", str(out_dir), "--input-dir", str(in_dir), "--strict", expect_rc=0)

        bm = json.loads((out_dir / "build_manifest.json").read_text(encoding="utf-8"))
        assert bm["bib_tool"] == "biber" and bm["converged"] is True
        pdf_txt = (work_dir / "compiled_pdf_text.txt").read_text(encoding="utf-8")
        assert "Fourier Neural Operator" in pdf_txt and "[1]" in pdf_txt
        print("  [PASS] Test 3 passed completely (biblatex + biber + nested bib/refs.bib + 8/8 strict axes).")


def test_4_template_migration_json_md_nested_cls_and_contract_values() -> None:
    print("\n=== Test 4: Template Migration from material.json + Markdown into Nested template/zzusci.cls + --contract-values ===")
    with tempfile.TemporaryDirectory(prefix="harbor_latex_t4_") as tmp:
        root = Path(tmp)
        in_dir, work_dir, out_dir = root / "input", root / "work", root / "output"

        write_utf8(
            in_dir / "case.json",
            json.dumps(
                {
                    "case_id": "t4_nested_migration_contract",
                    "task_mode": "migrate_to_template",
                    "output_contract": {
                        "type": "object",
                        "required": [
                            "compiled_pdf",
                            "main_tex",
                            "source_files",
                            "previews",
                            "compilation_status",
                            "verification_passed",
                            "template_name",
                            "migration_notes",
                        ],
                        "properties": {
                            "compiled_pdf": {"type": "string"},
                            "main_tex": {"type": "string"},
                            "source_files": {"type": "array"},
                            "previews": {"type": "array"},
                            "compilation_status": {"type": "string"},
                            "verification_passed": {"type": "boolean"},
                            "template_name": {"type": "string"},
                            "migration_notes": {"type": "string"},
                        },
                    },
                },
                indent=2,
            ),
        )
        write_utf8(
            in_dir / "task.md",
            "# Task\nMigrate `draft_notes.md` and `material.json` into the nested `template/zzusci.cls` template (`main.tex`), preserving every metric.\n",
        )
        # Nested custom .cls inside template/
        write_utf8(
            in_dir / "template" / "zzusci.cls",
            "\\NeedsTeXFormat{LaTeX2e}\n"
            "\\ProvidesClass{zzusci}[2026/01/01 ZZU Science Template]\n"
            "\\LoadClass[11pt,a4paper]{article}\n"
            "\\RequirePackage{amsmath,amssymb,booktabs}\n"
            "\\newcommand{\\@affiliation}{}\n"
            "\\newcommand{\\affiliation}[1]{\\renewcommand{\\@affiliation}{#1}}\n"
            "\\newcommand{\\@keywords}{}\n"
            "\\newcommand{\\keywords}[1]{\\renewcommand{\\@keywords}{#1}}\n"
            "\\let\\oldmaketitle\\maketitle\n"
            "\\renewcommand{\\maketitle}{%\n"
            "  \\ifx\\@keywords\\@empty\\ClassWarning{zzusci}{Missing keywords}\\fi\n"
            "  \\oldmaketitle\n"
            "  \\noindent\\textbf{Affiliation:} \\@affiliation\\par\\vspace{4pt}%\n"
            "  \\noindent\\textbf{Keywords:} \\@keywords\\par\\vspace{8pt}%\n"
            "}\n",
        )
        # Sample boilerplate template .tex with dummy numbers (999.9) — mode-aware baseline MUST NOT require dummy numbers!
        write_utf8(
            in_dir / "template" / "sample_template.tex",
            "\\documentclass{zzusci}\n"
            "\\title{Sample Dummy Paper}\n"
            "\\author{Dummy Author}\n"
            "\\affiliation{Dummy Dept}\n"
            "\\keywords{dummy}\n"
            "\\begin{document}\n"
            "\\maketitle\n"
            "\\section{Sample Instruction}\n"
            "\\begin{table}[h]\\caption{Dummy}\\label{tab:dummy}\\begin{tabular}{lc}A & 999.9 \\\\\\end{tabular}\\end{table}\n"
            "\\end{document}\n",
        )
        write_utf8(
            in_dir / "draft_notes.md",
            "# Low-Rank Tensor Recovery\n\n"
            "- Authors: Mei Lin, Jun Wu\n"
            "- Affiliation: School of Mathematics and Statistics\n"
            "- Keywords: tensor recovery, nuclear norm, convex optimization\n\n"
            "## Problem Statement\n"
            "We recover a third-order tensor $\\mathcal{X}$ via convex optimization [@candes2009exact]:\n"
            "$$\n\\min_{\\mathcal{X}} \\|\\mathcal{X}\\|_* \\quad \\text{s.t.} \\quad \\mathcal{P}_\\Omega(\\mathcal{X}) = \\mathcal{P}_\\Omega(\\mathcal{M}).\n$$\n\n"
            "## Empirical Comparison\n\n"
            "All 1,024 synthetic trials were averaged.\n",
        )
        write_utf8(
            in_dir / "material.json",
            json.dumps(
                {
                    "tables": [
                        {
                            "name": "benchmark",
                            "rows": [
                                {"solver": "HaLRTC", "psnr_db": 31.4, "rel_error": 0.049, "trials": "1,024"},
                                {"solver": "FastTubal", "psnr_db": 36.8, "rel_error": 0.017, "trials": "1,024"},
                            ],
                        }
                    ]
                },
                indent=2,
            ),
        )
        write_utf8(
            in_dir / "refs.bib",
            "@article{candes2009exact,\n"
            "  author  = {Emmanuel J. Candes and Benjamin Recht},\n"
            "  title   = {Exact Matrix Completion via Convex Optimization},\n"
            "  journal = {Foundations of Computational Mathematics},\n"
            "  volume  = {9},\n"
            "  pages   = {717--772},\n"
            "  year    = {2009}\n"
            "}\n",
        )

        run_cli("prepare", "--input-dir", str(in_dir), "--work-dir", str(work_dir), "--output-dir", str(out_dir))
        base_inv = json.loads((work_dir / "baseline_invariants.json").read_text(encoding="utf-8"))
        assert base_inv["target_documentclass"] == "zzusci"
        assert base_inv["baseline_from_materials"] is True
        assert "999.9" not in base_inv["baseline_uncommented_table_numbers"], "Boilerplate template dummy 999.9 must NOT contaminate baseline!"
        assert "36.8" in base_inv["baseline_uncommented_table_numbers"]

        # Author clean main.tex (using canonical equivalent '31.40' for 31.4 and '1024' for 1,024 — must NOT false-fail Axis 6!)
        write_utf8(
            work_dir / "project" / "main.tex",
            "\\documentclass{zzusci}\n"
            "\\usepackage[colorlinks=true,linkcolor=blue,citecolor=blue]{hyperref}\n"
            "\\usepackage[nameinlink]{cleveref}\n"
            "\\title{Low-Rank Tensor Recovery via Tubal Nuclear Norm Minimization}\n"
            "\\author{Mei Lin \\and Jun Wu}\n"
            "\\affiliation{School of Mathematics and Statistics}\n"
            "\\keywords{tensor recovery, nuclear norm, convex optimization}\n"
            "\\date{2026}\n"
            "\\begin{document}\n"
            "\\maketitle\n"
            "\\begin{abstract}\n"
            "We formulate low-rank tensor completion under partial observations and verify recovery accuracy.\n"
            "\\end{abstract}\n"
            "\\section{Problem Statement}\n"
            "We recover a third-order tensor $\\mathcal{X}$ via convex optimization \\cite{candes2009exact} in \\cref{eq:tensor}:\n"
            "\\begin{equation}\n"
            "\\label{eq:tensor}\n"
            "  \\min_{\\mathcal{X}} \\|\\mathcal{X}\\|_* \\quad \\text{s.t.} \\quad \\mathcal{P}_\\Omega(\\mathcal{X}) = \\mathcal{P}_\\Omega(\\mathcal{M}).\n"
            "\\end{equation}\n"
            "\\section{Empirical Comparison}\n"
            "Table~\\ref{tab:tensor} summarizes recovery PSNR and relative error across 1024 trials.\n"
            "\\begin{table}[htbp]\n"
            "  \\centering\n"
            "  \\caption{Tensor completion accuracy on benchmark observations.}\n"
            "  \\label{tab:tensor}\n"
            "  \\begin{tabular}{lccc}\n"
            "    \\toprule\n"
            "    Solver & PSNR (dB) & Relative Error & Trials \\\\\n"
            "    \\midrule\n"
            "    HaLRTC & 31.40 & 0.049 & 1024 \\\\\n"
            "    FastTubal & 36.8 & 0.017 & 1024 \\\\\n"
            "    \\bottomrule\n"
            "  \\end{tabular}\n"
            "\\end{table}\n"
            "\\bibliographystyle{plain}\n"
            "\\bibliography{refs}\n"
            "\\end{document}\n",
        )
        # Remove template sample from active project after authoring real main.tex
        (work_dir / "project" / "template" / "sample_template.tex").unlink()

        contract_vals_path = work_dir / "contract_values.json"
        write_utf8(
            contract_vals_path,
            json.dumps(
                {
                    "template_name": "zzusci.cls",
                    "migration_notes": "Migrated draft_notes.md and material.json faithfully into nested template/zzusci.cls.",
                },
                indent=2,
            ),
        )

        run_cli("compile", "--work-dir", str(work_dir), "--input-dir", str(in_dir), "--main", "main.tex", expect_rc=0)
        run_cli("audit", "--work-dir", str(work_dir), "--input-dir", str(in_dir), "--strict", expect_rc=0)
        run_cli(
            "export",
            "--work-dir",
            str(work_dir),
            "--output-dir",
            str(out_dir),
            "--input-dir",
            str(in_dir),
            "--contract-values",
            str(contract_vals_path),
            "--strict",
            expect_rc=0,
        )

        res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        assert res["status"] == "completed"
        assert res["compiled_pdf"] == "main.pdf"
        assert res["main_tex"] == "latex_src/main.tex"
        assert res["compilation_status"] == "compiled"
        assert res["verification_passed"] is True
        assert res["template_name"] == "zzusci.cls"
        assert "Migrated" in res["migration_notes"]
        assert len(res["previews"]) >= 1
        assert len(res["source_files"]) >= 3
        print("  [PASS] Test 4 passed completely (nested template/zzusci.cls, material.json, zero boilerplate false positives, full output_contract).")


def test_5_missing_cls_and_simulated_no_compiler_fallback() -> None:
    print("\n=== Test 5: Missing Custom .cls & Simulated Missing Compiler Graceful Fallback ===")
    with tempfile.TemporaryDirectory(prefix="harbor_latex_t5a_") as tmp:
        root = Path(tmp)
        in_dir, work_dir, out_dir = root / "in", root / "work", root / "out"
        write_utf8(in_dir / "case.json", json.dumps({"case_id": "t5a_missing_cls"}, indent=2))
        write_utf8(
            in_dir / "main.tex",
            "\\documentclass{nonexistent_journal_2099}\n"
            "\\title{Test}\n\\author{Author}\n\\begin{document}\n\\maketitle\nHello.\n\\end{document}\n",
        )
        run_cli("prepare", "--input-dir", str(in_dir), "--work-dir", str(work_dir), "--output-dir", str(out_dir))
        run_cli("compile", "--work-dir", str(work_dir), "--input-dir", str(in_dir), "--allow-failure")
        run_cli(
            "export",
            "--work-dir",
            str(work_dir),
            "--output-dir",
            str(out_dir),
            "--input-dir",
            str(in_dir),
            "--strict",
            "--allow-partial",
            expect_rc=0,
        )
        res_5a = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        assert res_5a["status"] == "blocked"
        assert res_5a["uncertainties"]

    with tempfile.TemporaryDirectory(prefix="harbor_latex_t5b_") as tmp:
        root = Path(tmp)
        in_dir, work_dir, out_dir = root / "in", root / "work", root / "out"
        write_utf8(in_dir / "case.json", json.dumps({"case_id": "t5b_no_compiler"}, indent=2))
        write_utf8(
            in_dir / "main.tex",
            "\\documentclass{article}\n\\title{T}\n\\author{A}\n\\begin{document}\n\\maketitle\nText.\n\\end{document}\n",
        )
        run_cli("prepare", "--input-dir", str(in_dir), "--work-dir", str(work_dir), "--output-dir", str(out_dir), "--simulate-no-compiler")
        run_cli("compile", "--work-dir", str(work_dir), "--input-dir", str(in_dir), "--simulate-no-compiler", expect_rc=2)
        run_cli("audit", "--work-dir", str(work_dir), "--input-dir", str(in_dir), "--simulate-no-compiler", "--strict", expect_rc=1)
        run_cli("export", "--work-dir", str(work_dir), "--output-dir", str(out_dir), "--input-dir", str(in_dir), "--simulate-no-compiler")
        bm_5b = json.loads((work_dir / "build_manifest.json").read_text(encoding="utf-8"))
        res_5b = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        assert bm_5b["status"] == "compiler_unavailable"
        assert res_5b["status"] == "blocked"
        print("  [PASS] Test 5 passed completely (graceful 'blocked', '--allow-partial', & 'compiler_unavailable').")


def test_6_strict_harbor_submission_audit() -> None:
    print("\n=== Test 6: Strict Harbor Extension-Allowlist & Compliance Audit ===")
    assert SUBMISSION_DIR.exists() and SUBMISSION_DIR.is_dir()

    all_entries = list(SUBMISSION_DIR.rglob("*"))
    symlinks = [p for p in all_entries if p.is_symlink()]
    assert not symlinks, f"Symlinks are forbidden in submission/: {symlinks}"

    pycache_dirs = [p for p in all_entries if p.name == "__pycache__" or p.suffix in {".pyc", ".pyo"}]
    assert not pycache_dirs, f"Bytecode/pycache forbidden in submission/: {pycache_dirs}"

    files = [p for p in sorted(all_entries) if p.is_file()]
    assert 1 <= len(files) <= 50, f"Expected 1..50 files in submission/, found {len(files)}"

    allowed_exts = {".md", ".py", ".json", ".txt", ".yaml", ".yml", ".bib", ".tex", ".csv"}
    forbidden_strings = ("d:\\game", "d:/game", "c:\\users", "c:/users", "/app/submission")
    total_bytes = 0

    for f in files:
        size = f.stat().st_size
        total_bytes += size
        assert size <= 500 * 1024, f"File exceeds 500 KB limit: {f} ({size} bytes)"
        assert f.suffix.lower() in allowed_exts, f"Extension '{f.suffix}' is NOT in Harbor allowlist: {f}"

        raw = f.read_bytes()
        assert b"\x00" not in raw, f"Binary NUL byte detected in {f}"
        try:
            txt = raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise AssertionError(f"Non-UTF8 file in submission/: {f}") from exc

        low = txt.lower()
        for bad in forbidden_strings:
            assert bad not in low, f"Hardcoded path '{bad}' found in {f}"

    assert total_bytes <= 2 * 1024 * 1024, f"Total submission size {total_bytes} exceeds 2 MB"

    skill_md = (SUBMISSION_DIR / "SKILL.md").read_text(encoding="utf-8")
    m_fm = re.match(r"^---\n(.*?)\n---\n", skill_md, re.DOTALL)
    assert m_fm, "SKILL.md must begin with valid YAML frontmatter delimited by ---"
    fm_body = m_fm.group(1)
    assert re.search(r"^name:\s*latex-writing-compilation\s*$", fm_body, re.MULTILINE)
    assert re.search(r"^description:\s*", fm_body, re.MULTILINE)

    examples_dir = SUBMISSION_DIR / "examples"
    ex_files = [p for p in sorted(examples_dir.rglob("*")) if p.is_file()]
    assert len(ex_files) >= 5
    for ef in ex_files:
        etxt = ef.read_text(encoding="utf-8")
        assert "[ILLUSTRATIVE EXAMPLE ONLY — NOT A FORMAL CASE OUTPUT]" in etxt, (
            f"Example file {ef.name} missing illustrative disclaimer!"
        )

    print(
        f"  [PASS] Test 6 passed completely: {len(files)} pure UTF-8 files (allowlist verified), "
        f"{total_bytes / 1024:.1f} KB total, 0 binaries, 0 symlinks, 0 __pycache__, valid SKILL.md."
    )


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _extract_pdf_text_and_pages(pdf_path: Path) -> Tuple[int, str]:
    try:
        import pymupdf

        doc = pymupdf.open(str(pdf_path))
        try:
            pages = len(doc)
            txt = "\n".join((doc[i].get_text("text") or "") for i in range(pages))
            return pages, txt
        finally:
            doc.close()
    except ImportError:
        import pypdf

        reader = pypdf.PdfReader(str(pdf_path))
        pages = len(reader.pages)
        txt = "\n".join((p.extract_text() or "") for p in reader.pages)
        return pages, txt


def _find_working_bash() -> Optional[str]:
    """Locate a working bash executable with TeX access (skipping unconfigured WindowsApps WSL stubs)."""
    candidates: List[str] = []
    which_bash = shutil.which("bash")
    if which_bash:
        candidates.append(which_bash)
    if os.name == "nt":
        which_git = shutil.which("git")
        if which_git:
            git_root = Path(which_git).resolve().parent.parent
            for rel_b in (Path("bin") / "bash.exe", Path("usr") / "bin" / "bash.exe"):
                cand = git_root / rel_b
                if cand.exists():
                    candidates.append(str(cand))
    seen = set()
    for cand in candidates:
        if cand in seen:
            continue
        seen.add(cand)
        try:
            proc = subprocess.run(
                [cand, "-c", "command -v pdflatex >/dev/null 2>&1 && command -v makeindex >/dev/null 2>&1"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=10,
                check=False,
            )
            if proc.returncode == 0:
                return cand
        except Exception:
            continue
    return None


def _run_repro_script_or_steps(build_sh: Path, run_dir: Path, tex_subdir: Optional[str]) -> str:
    """Execute build.sh with working bash if available; otherwise execute extracted step-by-step TeX commands."""
    bash_bin = _find_working_bash()
    if bash_bin:
        proc = subprocess.run(
            [bash_bin, build_sh.name],
            cwd=str(run_dir),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=120,
            check=False,
        )
        out = proc.stdout.decode("utf-8", errors="replace")
        assert proc.returncode == 0, f"Executing {build_sh.name} in {run_dir} failed (rc={proc.returncode}):\n{out}"
        return f"bash ({Path(bash_bin).name})"

    # Fallback when no bash is available: execute the exact TeX/bib/makeindex commands listed in build.sh
    exec_cwd = (run_dir / tex_subdir) if (tex_subdir and (run_dir / tex_subdir).is_dir()) else run_dir
    for raw_line in build_sh.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith(("pdflatex ", "xelatex ", "lualatex ", "makeindex ", "biber ", "bibtex ")):
            cmd_part = line.split("||", 1)[0].strip()
            argv = shlex.split(cmd_part)
            proc = subprocess.run(
                argv,
                cwd=str(exec_cwd),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                timeout=120,
                check=False,
            )
            out = proc.stdout.decode("utf-8", errors="replace")
            if argv[0] == "bibtex":
                assert proc.returncode in (0, 1), f"bibtex failed (rc={proc.returncode}):\n{out}"
            else:
                assert proc.returncode == 0, f"Step {argv} failed (rc={proc.returncode}):\n{out}"
    return "step-by-step"


def test_7_repeated_compile_export_refreshes_mirrored_outputs() -> None:
    print("\n=== Test 7: Repeated Compile + Export Refreshes Mirrored Outputs (camera_ready.pdf, refs.bib, main.tex) ===")
    with tempfile.TemporaryDirectory(prefix="harbor_latex_t7_") as tmp:
        root = Path(tmp)
        in_dir, work_dir, out_dir = root / "input", root / "work", root / "output"

        write_utf8(
            in_dir / "case.json",
            json.dumps(
                {
                    "case_id": "t7_repeated_export_mirror",
                    "task_mode": "fix_broken_latex",
                    "main_tex": "main.tex",
                    "output_contract": {
                        "pdf_deliverable": "camera_ready.pdf",
                        "bib_deliverable": "refs.bib",
                        "audit_clean": False,
                    },
                },
                indent=2,
            ),
        )
        write_utf8(
            in_dir / "task.md",
            "# Task\nCompile manuscript and deliver `/app/output/camera_ready.pdf` and `/app/output/refs.bib`.\n",
        )
        write_utf8(
            in_dir / "main.tex",
            "\\documentclass[11pt,a4paper]{article}\n"
            "\\usepackage[T1]{fontenc}\n"
            "\\usepackage{amsmath,amssymb}\n"
            "\\title{Iterative Revision Synchronization Study}\n"
            "\\author{Alice Lin}\n"
            "\\date{2026}\n"
            "\\begin{document}\n"
            "\\maketitle\n"
            "\\section{Overview}\n"
            "Current manuscript revision marker: VERSION\\_ALPHA\\_101 \\cite{rev2026}.\n"
            "\\bibliographystyle{plain}\n"
            "\\bibliography{refs}\n"
            "\\end{document}\n",
        )
        write_utf8(
            in_dir / "refs.bib",
            "@article{rev2026,\n"
            "  author  = {Alice Lin},\n"
            "  title   = {Initial Bibliography Title ALPHA},\n"
            "  journal = {Journal of Reproducible Builds},\n"
            "  year    = {2026},\n"
            "  note    = {\\detokenize{INITIAL_BIB_NOTE_101}}\n"
            "}\n",
        )

        # Pass 1: prepare -> compile -> export (v1)
        run_cli("prepare", "--input-dir", str(in_dir), "--work-dir", str(work_dir), "--output-dir", str(out_dir))
        run_cli("compile", "--work-dir", str(work_dir), "--input-dir", str(in_dir), expect_rc=0)
        run_cli("export", "--work-dir", str(work_dir), "--output-dir", str(out_dir), "--input-dir", str(in_dir), "--strict", expect_rc=0)

        main_pdf = out_dir / "main.pdf"
        cam_pdf = out_dir / "camera_ready.pdf"
        assert main_pdf.exists() and cam_pdf.exists(), "Both main.pdf and camera_ready.pdf must exist on v1!"
        _, txt_main_v1 = _extract_pdf_text_and_pages(main_pdf)
        _, txt_cam_v1 = _extract_pdf_text_and_pages(cam_pdf)
        assert "VERSION_ALPHA_101" in txt_main_v1 and "VERSION_ALPHA_101" in txt_cam_v1
        assert _sha256_file(main_pdf) == _sha256_file(cam_pdf)

        # Modify project files to v2
        tex_v2 = (work_dir / "project" / "main.tex").read_text(encoding="utf-8").replace(
            "VERSION\\_ALPHA\\_101", "VERSION\\_BETA\\_202"
        )
        write_utf8(work_dir / "project" / "main.tex", tex_v2)
        bib_v2 = (work_dir / "project" / "refs.bib").read_text(encoding="utf-8").replace(
            "INITIAL_BIB_NOTE_101", "UPDATED_BIB_NOTE_202"
        )
        write_utf8(work_dir / "project" / "refs.bib", bib_v2)

        # Pass 2: re-compile -> re-export to the SAME output_dir
        run_cli("compile", "--work-dir", str(work_dir), "--input-dir", str(in_dir), expect_rc=0)
        run_cli("export", "--work-dir", str(work_dir), "--output-dir", str(out_dir), "--input-dir", str(in_dir), "--strict", expect_rc=0)

        _, txt_main_v2 = _extract_pdf_text_and_pages(main_pdf)
        _, txt_cam_v2 = _extract_pdf_text_and_pages(cam_pdf)
        assert "VERSION_BETA_202" in txt_main_v2 and "VERSION_ALPHA_101" not in txt_main_v2
        assert "VERSION_BETA_202" in txt_cam_v2 and "VERSION_ALPHA_101" not in txt_cam_v2, (
            "camera_ready.pdf was NOT refreshed on repeated export!"
        )
        assert _sha256_file(main_pdf) == _sha256_file(cam_pdf), "main.pdf and camera_ready.pdf SHA-256 diverged on v2!"

        out_bib_txt = (out_dir / "refs.bib").read_text(encoding="utf-8")
        assert "UPDATED_BIB_NOTE_202" in out_bib_txt, "Mirrored refs.bib stayed stale on repeated export!"

        res_v2 = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        assert "camera_ready.pdf" in res_v2["deliverables"]["mirrored_outputs"], (
            f"mirrored_outputs lost camera_ready.pdf on v2: {res_v2['deliverables']['mirrored_outputs']}"
        )
        assert res_v2["pdf_deliverable"] == "camera_ready.pdf", (
            f"Contract pdf_deliverable should stay 'camera_ready.pdf', got {res_v2.get('pdf_deliverable')}"
        )
        print("  [PASS] Test 7 passed completely (v2 refreshed camera_ready.pdf, main.pdf, refs.bib & result.json contract).")


def test_8_indexed_project_clean_directory_reproducibility() -> None:
    print("\n=== Test 8: Indexed Project (makeindex) + Clean-Directory Reproducibility (Structured & Flat) ===")
    with tempfile.TemporaryDirectory(prefix="harbor_latex_t8_") as tmp:
        root = Path(tmp)
        in_dir, work_dir, out_dir = root / "input", root / "work", root / "output"

        write_utf8(in_dir / "case.json", json.dumps({"case_id": "t8_makeindex_repro"}, indent=2))
        write_utf8(
            in_dir / "task.md",
            "# Task\nCompile a document with makeidx index entries and verify clean-directory reproducibility.\n",
        )
        write_utf8(
            in_dir / "main.tex",
            "\\documentclass[11pt,a4paper]{article}\n"
            "\\usepackage[T1]{fontenc}\n"
            "\\usepackage{amsmath,amssymb,makeidx}\n"
            "\\makeindex\n"
            "\\title{Indexed Spectral Methods Note}\n"
            "\\author{Lin Chen}\n"
            "\\date{2026}\n"
            "\\begin{document}\n"
            "\\maketitle\n"
            "\\section{Spectral Operators}\n"
            "We study Spectral Regularization\\index{Spectral Regularization} and "
            "Adaptive Filtering\\index{Adaptive Filtering} following \\cite{warn2026}.\n"
            "\\bibliographystyle{plain}\n"
            "\\bibliography{refs}\n"
            "\\printindex\n"
            "\\end{document}\n",
        )
        # Include both author and editor on @book to trigger a harmless BibTeX warning (exit code 1)
        # and verify build.sh handles BibTeX warning exit-1 gracefully under set -euo pipefail!
        write_utf8(
            in_dir / "refs.bib",
            "@book{warn2026,\n"
            "  author    = {Lin Chen},\n"
            "  editor    = {Hao Wang},\n"
            "  title     = {Spectral Regularization Handbook},\n"
            "  publisher = {Academic Press},\n"
            "  year      = {2026}\n"
            "}\n",
        )

        run_cli("prepare", "--input-dir", str(in_dir), "--work-dir", str(work_dir), "--output-dir", str(out_dir))
        run_cli("compile", "--work-dir", str(work_dir), "--input-dir", str(in_dir), expect_rc=0)
        run_cli("audit", "--work-dir", str(work_dir), "--input-dir", str(in_dir), "--strict", expect_rc=0)
        run_cli("export", "--work-dir", str(work_dir), "--output-dir", str(out_dir), "--input-dir", str(in_dir), "--strict", expect_rc=0)

        pages_orig, txt_orig = _extract_pdf_text_and_pages(out_dir / "main.pdf")
        assert pages_orig == 2, f"Expected 2 pages (body + Index), got {pages_orig}"
        assert "Index" in txt_orig and "Spectral Regularization" in txt_orig and "Adaptive Filtering" in txt_orig

        bm = json.loads((out_dir / "build_manifest.json").read_text(encoding="utf-8"))
        assert bm.get("index_tool") == "makeindex", f"Expected index_tool='makeindex', got {bm.get('index_tool')}"
        assert bm.get("ran_makeindex") is True, f"Expected ran_makeindex=True, got {bm.get('ran_makeindex')}"

        res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        assert res["reproducibility"]["index_tool"] == "makeindex"
        assert res["reproducibility"]["ran_makeindex"] is True

        for repro_file in ("build.sh", "Makefile", "BUILD_REPRODUCIBILITY.md"):
            content = (out_dir / repro_file).read_text(encoding="utf-8")
            assert "makeindex" in content, f"Exported {repro_file} must mention 'makeindex'!"

        # Verify Axis 8 detects missing makeindex recipe if work_dir/build.sh omits makeindex
        orig_work_sh = (work_dir / "build.sh").read_text(encoding="utf-8")
        write_utf8(
            work_dir / "build.sh",
            "\n".join(ln for ln in orig_work_sh.splitlines() if "makeindex" not in ln) + "\n",
        )
        run_cli("audit", "--work-dir", str(work_dir), "--input-dir", str(in_dir), "--strict", expect_rc=1)
        ax8_rep = next(
            a
            for a in json.loads((work_dir / "audit_report.json").read_text(encoding="utf-8"))["axes"]
            if a["axis"] == "REPRODUCIBILITY_RECIPE_COMPLETENESS"
        )
        assert not ax8_rep["passed"] and any("makeindex" in v for v in ax8_rep["violations"]), (
            f"Axis 8 must fail when build.sh omits makeindex: {ax8_rep}"
        )
        write_utf8(work_dir / "build.sh", orig_work_sh)

        # Clean Dir A (structured layout: latex_src/ + build.sh)
        clean_a = root / "clean_a"
        shutil.copytree(out_dir / "latex_src", clean_a / "latex_src")
        shutil.copy2(out_dir / "build.sh", clean_a / "build.sh")
        mode_a = _run_repro_script_or_steps(clean_a / "build.sh", clean_a, tex_subdir="latex_src")

        pdf_a = clean_a / "latex_src" / "main.pdf"
        assert pdf_a.exists(), "Clean Dir A rebuild did not produce latex_src/main.pdf!"
        pages_a, txt_a = _extract_pdf_text_and_pages(pdf_a)
        assert pages_a == 2, f"Clean Dir A rebuilt PDF expected 2 pages, got {pages_a}"
        assert "Index" in txt_a and "Spectral Regularization" in txt_a and "Adaptive Filtering" in txt_a

        # Clean Dir B (flat layout: files inside latex_src/* + build.sh directly in clean_b/)
        clean_b = root / "clean_b"
        clean_b.mkdir(parents=True, exist_ok=True)
        for item in (out_dir / "latex_src").iterdir():
            dst = clean_b / item.name
            if item.is_dir():
                shutil.copytree(item, dst)
            else:
                shutil.copy2(item, dst)
        shutil.copy2(out_dir / "build.sh", clean_b / "build.sh")
        mode_b = _run_repro_script_or_steps(clean_b / "build.sh", clean_b, tex_subdir=None)

        pdf_b = clean_b / "main.pdf"
        assert pdf_b.exists(), "Clean Dir B rebuild did not produce main.pdf!"
        pages_b, txt_b = _extract_pdf_text_and_pages(pdf_b)
        assert pages_b == 2, f"Clean Dir B rebuilt PDF expected 2 pages, got {pages_b}"
        assert "Index" in txt_b and "Spectral Regularization" in txt_b and "Adaptive Filtering" in txt_b

        print(
            f"  [PASS] Test 8 passed completely (makeindex + Axis 8 guard + BibTeX warn exit-1 + "
            f"Clean Dir A [{mode_a}] & Clean Dir B [{mode_b}] rebuilds)."
        )


def test_9_requested_subfile_mirroring_preserves_true_subfile() -> None:
    print("\n=== Test 9: Requested Subfile Mirroring Preserves True Subfile (chapters/methods.tex) + Alias Fallback ===")
    with tempfile.TemporaryDirectory(prefix="harbor_latex_t9_") as tmp:
        root = Path(tmp)
        in_dir, work_dir, out_dir = root / "input", root / "work", root / "output"

        write_utf8(
            in_dir / "case.json",
            json.dumps(
                {
                    "case_id": "t9_subfile_mirror_integrity",
                    "task_mode": "fix_broken_latex",
                    "main_tex": "main.tex",
                    "output_contract": {
                        "pdf_deliverable": "camera_ready.pdf",
                        "methods_source": "chapters/methods.tex",
                        "main_alias": "paper_final.tex",
                        "style_file": "styles/custom.sty",
                    },
                },
                indent=2,
            ),
        )
        write_utf8(
            in_dir / "task.md",
            "# Task\nDeliver `/app/output/camera_ready.pdf`, `/app/output/chapters/methods.tex`, `/app/output/paper_final.tex`, and `/app/output/styles/custom.sty`.\n",
        )
        write_utf8(
            in_dir / "styles" / "custom.sty",
            "\\NeedsTeXFormat{LaTeX2e}\n"
            "\\ProvidesPackage{custom}[2026/01/01 Custom Helper]\n"
            "% CUSTOM_STYLE_MARKER_V1\n"
            "\\newcommand{\\mytag}{CustomStyleTag}\n",
        )
        write_utf8(
            in_dir / "main.tex",
            "\\documentclass[11pt,a4paper]{article}\n"
            "\\usepackage[T1]{fontenc}\n"
            "\\usepackage{amsmath,amssymb}\n"
            "\\usepackage{custom}\n"
            "\\title{Modular Multi-File Export Fidelity}\n"
            "\\author{Lin Chen}\n"
            "\\date{2026}\n"
            "\\begin{document}\n"
            "\\maketitle\n"
            "% MAIN_FILE_UNIQUE_SENTINEL_V1\n"
            "\\input{chapters/methods}\n"
            "\\end{document}\n",
        )
        write_utf8(
            in_dir / "chapters" / "methods.tex",
            "\\section{Methods}\n"
            "Subfile methods payload: METHODS\\_SUBFILE\\_ALPHA\\_101.\n",
        )

        # First export (v1)
        run_cli("prepare", "--input-dir", str(in_dir), "--work-dir", str(work_dir), "--output-dir", str(out_dir))
        run_cli("compile", "--work-dir", str(work_dir), "--input-dir", str(in_dir), expect_rc=0)
        run_cli("export", "--work-dir", str(work_dir), "--output-dir", str(out_dir), "--input-dir", str(in_dir), "--strict", expect_rc=0)

        out_methods = out_dir / "chapters" / "methods.tex"
        out_alias = out_dir / "paper_final.tex"
        out_sty = out_dir / "styles" / "custom.sty"
        out_cam = out_dir / "camera_ready.pdf"
        assert out_methods.exists(), "Requested chapters/methods.tex must exist in output_dir!"
        methods_v1 = out_methods.read_text(encoding="utf-8")
        assert "METHODS\\_SUBFILE\\_ALPHA\\_101" in methods_v1, "output/chapters/methods.tex missing true subfile content!"
        assert "\\documentclass" not in methods_v1 and "MAIN_FILE_UNIQUE_SENTINEL" not in methods_v1, (
            "Bug regression: output/chapters/methods.tex was overwritten with main.tex!"
        )
        assert out_alias.exists() and "MAIN_FILE_UNIQUE_SENTINEL_V1" in out_alias.read_text(encoding="utf-8"), (
            "Non-existent .tex alias paper_final.tex should still fall back to main.tex!"
        )
        assert out_sty.exists() and "CUSTOM_STYLE_MARKER_V1" in out_sty.read_text(encoding="utf-8")
        _, cam_txt_v1 = _extract_pdf_text_and_pages(out_cam)
        assert "METHODS_SUBFILE_ALPHA_101" in cam_txt_v1

        # Edit both chapters/methods.tex and main.tex to v2 and re-export to SAME output_dir
        write_utf8(
            work_dir / "project" / "chapters" / "methods.tex",
            "\\section{Methods}\n"
            "Subfile methods payload: METHODS\\_SUBFILE\\_BETA\\_202.\n",
        )
        write_utf8(
            work_dir / "project" / "main.tex",
            (work_dir / "project" / "main.tex").read_text(encoding="utf-8").replace(
                "MAIN_FILE_UNIQUE_SENTINEL_V1", "MAIN_FILE_UNIQUE_SENTINEL_V2"
            ),
        )
        run_cli("compile", "--work-dir", str(work_dir), "--input-dir", str(in_dir), expect_rc=0)
        run_cli("export", "--work-dir", str(work_dir), "--output-dir", str(out_dir), "--input-dir", str(in_dir), "--strict", expect_rc=0)

        methods_v2 = out_methods.read_text(encoding="utf-8")
        assert "METHODS\\_SUBFILE\\_BETA\\_202" in methods_v2 and "METHODS\\_SUBFILE\\_ALPHA\\_101" not in methods_v2, (
            "Repeated export failed to refresh output/chapters/methods.tex!"
        )
        assert "\\documentclass" not in methods_v2 and "MAIN_FILE_UNIQUE_SENTINEL" not in methods_v2, (
            "Bug regression on v2: output/chapters/methods.tex was overwritten with main.tex!"
        )
        assert "MAIN_FILE_UNIQUE_SENTINEL_V2" in out_alias.read_text(encoding="utf-8"), (
            "Repeated export failed to refresh paper_final.tex alias!"
        )
        _, cam_txt_v2 = _extract_pdf_text_and_pages(out_cam)
        assert "METHODS_SUBFILE_BETA_202" in cam_txt_v2 and "METHODS_SUBFILE_ALPHA_101" not in cam_txt_v2
        assert _sha256_file(out_cam) == _sha256_file(out_dir / "main.pdf")
        print("  [PASS] Test 9 passed completely (chapters/methods.tex preserved & refreshed on v1/v2; aliases & camera_ready.pdf refreshed).")


def test_10_unreferenced_index_demo_does_not_trigger_makeindex() -> None:
    print("\n=== Test 10: Unreferenced examples/index-demo.tex Does Not Falsely Trigger makeindex ===")
    with tempfile.TemporaryDirectory(prefix="harbor_latex_t10_") as tmp:
        root = Path(tmp)
        in_dir, work_dir, out_dir = root / "input", root / "work", root / "output"

        write_utf8(in_dir / "case.json", json.dumps({"case_id": "t10_unreferenced_index_demo"}, indent=2))
        write_utf8(
            in_dir / "task.md",
            "# Task\nCompile `main.tex` cleanly without being affected by unused demo files in `examples/`.\n",
        )
        # Main manuscript has NO \makeindex / \printindex
        write_utf8(
            in_dir / "main.tex",
            "\\documentclass[11pt,a4paper]{article}\n"
            "\\usepackage[T1]{fontenc}\n"
            "\\usepackage{amsmath,amssymb}\n"
            "\\title{Non-Indexed Primary Manuscript}\n"
            "\\author{Lin Chen}\n"
            "\\date{2026}\n"
            "\\begin{document}\n"
            "\\maketitle\n"
            "\\section{Introduction}\n"
            "This primary manuscript does not generate an index.\n"
            "\\end{document}\n",
        )
        # Unreferenced demo file inside examples/ contains \makeindex and \printindex
        write_utf8(
            in_dir / "examples" / "index-demo.tex",
            "\\documentclass{article}\n"
            "\\usepackage{makeidx}\n"
            "\\makeindex\n"
            "\\begin{document}\n"
            "Demo only\\index{Unused Demo Entry}.\n"
            "\\printindex\n"
            "\\end{document}\n",
        )

        # 1. Normal compile -> strict audit -> strict export
        run_cli("prepare", "--input-dir", str(in_dir), "--work-dir", str(work_dir), "--output-dir", str(out_dir))
        run_cli("compile", "--work-dir", str(work_dir), "--input-dir", str(in_dir), expect_rc=0)
        run_cli("audit", "--work-dir", str(work_dir), "--input-dir", str(in_dir), "--strict", expect_rc=0)
        run_cli("export", "--work-dir", str(work_dir), "--output-dir", str(out_dir), "--input-dir", str(in_dir), "--strict", expect_rc=0)

        bm = json.loads((out_dir / "build_manifest.json").read_text(encoding="utf-8"))
        assert bm.get("index_tool") == "none" and bm.get("ran_makeindex") is False
        for repro_file in ("build.sh", "Makefile", "BUILD_REPRODUCIBILITY.md"):
            content = (out_dir / repro_file).read_text(encoding="utf-8")
            assert "makeindex" not in content, (
                f"Unreferenced examples/index-demo.tex falsely injected makeindex into {repro_file}!"
            )

        # Clean-directory rebuild MUST succeed with rc == 0 (previously failed with 'main.idx not found'!)
        clean_dir = root / "clean_no_idx"
        shutil.copytree(out_dir / "latex_src", clean_dir / "latex_src")
        shutil.copy2(out_dir / "build.sh", clean_dir / "build.sh")
        mode_run = _run_repro_script_or_steps(clean_dir / "build.sh", clean_dir, tex_subdir="latex_src")

        rebuilt_pdf = clean_dir / "latex_src" / "main.pdf"
        assert rebuilt_pdf.exists(), "Clean-dir rebuild did not produce latex_src/main.pdf!"
        pages_c, txt_c = _extract_pdf_text_and_pages(rebuilt_pdf)
        assert pages_c == 1 and "Non-Indexed Primary Manuscript" in txt_c

        # 2. Verify static fallback (--simulate-no-compiler) ALSO ignores unreferenced examples/index-demo.tex
        work_nc, out_nc = root / "work_nc", root / "out_nc"
        run_cli("prepare", "--input-dir", str(in_dir), "--work-dir", str(work_nc), "--output-dir", str(out_nc), "--simulate-no-compiler")
        run_cli("compile", "--work-dir", str(work_nc), "--input-dir", str(in_dir), "--simulate-no-compiler", expect_rc=2)
        run_cli("export", "--work-dir", str(work_nc), "--output-dir", str(out_nc), "--input-dir", str(in_dir), "--simulate-no-compiler")
        assert "makeindex" not in (out_nc / "build.sh").read_text(encoding="utf-8"), (
            "Static fallback falsely triggered makeindex from unreferenced examples/index-demo.tex!"
        )
        assert "makeindex" not in (out_nc / "Makefile").read_text(encoding="utf-8")
        print(f"  [PASS] Test 10 passed completely (unreferenced index-demo.tex ignored in compiled & no-compiler paths; clean rebuild [{mode_run}] rc=0).")


def test_11_twocolumn_layout_qa_and_pymupdf_fallback() -> None:
    print("\n=== Test 11: Two-Column PDF Layout QA (No Right-Column False Positive) + Physical Clipping + PyMuPDF Fallback ===")
    scripts_dir = str(SUBMISSION_DIR / "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    import common as cm
    import compile_latex as cl

    pymupdf = cm.import_pymupdf_safe()
    assert pymupdf is not None, "import_pymupdf_safe() must return pymupdf/fitz in this environment!"
    toolchain = {
        "python_libs": {"pymupdf": {"available": True, "version": "test"}, "pypdf": {"available": False}},
        "tools": {"pdftoppm": {"available": False}},
    }

    with tempfile.TemporaryDirectory(prefix="harbor_latex_t11_") as tmp:
        root = Path(tmp)
        pdf_ok = root / "twocol_clean.pdf"
        doc = pymupdf.open()
        page = doc.new_page(width=612, height=792)
        # Left column lines (x0=54, x1 ~ 285pt = 46.6% of pw) & right column lines (x0=320, x1 ~ 552pt = 90.2% of pw)
        for idx in range(18):
            y = 120 + idx * 24
            page.insert_text((54, y), "Left column IEEE conference body text sample line.", fontsize=10)
            page.insert_text((320, y), "Right column IEEE conference body text sample line.", fontsize=10)
        doc.save(str(pdf_ok))
        doc.close()

        info_ok = cl.inspect_and_render_pdf(pdf_ok, root / "prev_ok", toolchain, dpi=72)
        lqa_ok = info_ok["layout_qa"]
        assert lqa_ok["checked"] is True
        assert lqa_ok["passed"] is True, f"Normal twocolumn right column falsely failed layout QA: {lqa_ok}"
        err_overflows = [i for i in lqa_ok["issues"] if i["kind"] == "margin_overflow" and i["severity"] == "error"]
        assert not err_overflows, f"Normal twocolumn right column must NOT trigger margin_overflow error: {err_overflows}"

        # Now add genuine text extending beyond physical page width (x1 > 612pt)
        pdf_clip = root / "twocol_clipped.pdf"
        doc2 = pymupdf.open()
        page2 = doc2.new_page(width=612, height=792)
        for idx in range(12):
            y = 120 + idx * 24
            page2.insert_text((54, y), "Left column IEEE conference body text sample line.", fontsize=10)
            page2.insert_text((320, y), "Right column IEEE conference body text sample line.", fontsize=10)
        page2.insert_text((440, 460), "GENUINE_OVERFLOW_CLIPPING_OUTSIDE_PHYSICAL_PAGE_BOUNDARY_TEXT", fontsize=11)
        doc2.save(str(pdf_clip))
        doc2.close()

        info_clip = cl.inspect_and_render_pdf(pdf_clip, root / "prev_clip", toolchain, dpi=72)
        lqa_clip = info_clip["layout_qa"]
        assert lqa_clip["passed"] is False, f"Physical page clipping must fail layout QA: {lqa_clip}"
        assert lqa_clip["clipped_count"] >= 1
        assert any(i["kind"] == "clipped_outside_page" and i["severity"] == "error" for i in lqa_clip["issues"])
        print("  [PASS] Test 11 passed completely (twocolumn right column clean; genuine clipping caught; import_pymupdf_safe verified).")


def test_12_newcolumntype_short_row_clean_compile_and_axis5_warnings() -> None:
    print("\n=== Test 12: \\newcolumntype + Short Group Rows + Clean-Build Static-AST Downgrade + Warning E13 Axis 5 ===")
    scripts_dir = str(SUBMISSION_DIR / "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    import diagnose_latex as dl
    import inspect_project as ip

    # Direct unit verification: eff_cols > declared_cols => error; eff_cols < declared_cols => warning
    sample_tex = (
        "\\newcolumntype{P}[1]{>{\\centering\\arraybackslash}p{#1}}\n"
        "\\begin{tabular}{l P{2cm} P{2cm} r}\n"
        "  \\textbf{Group A} \\\\\n"
        "  RowOK & 1.0 & 2.0 & 3.0 \\\\\n"
        "  RowOverflow & 1.0 & 2.0 & 3.0 & 4.0 \\\\\n"
        "\\end{tabular}\n"
    )
    tab_hazards = ip.check_tabular_environments("sample.tex", sample_tex)
    e07_errs = [h for h in tab_hazards if h["code"] == "E07_TABULAR_ALIGNMENT_OR_COLSPEC" and h["severity"] == "error"]
    e07_warns = [h for h in tab_hazards if h["code"] == "E07_TABULAR_ALIGNMENT_OR_COLSPEC" and h["severity"] == "warning"]
    assert len(e07_errs) == 1 and "RowOverflow" in e07_errs[0]["snippet"], f"Expected 1 overflow error, got {e07_errs}"
    assert len(e07_warns) == 1 and "Group A" in e07_warns[0]["snippet"], f"Expected 1 short-row warning, got {e07_warns}"

    # Direct unit verification: downgrade_heuristic_ast downgrades E07/E08/E05 static_ast, preserves structural E10/E09
    prim, _ = dl.merge_and_separate_cascades(
        log_data={"exists": True, "errors": [], "missing_characters": [], "undefined_references": [], "overfull_hboxes": [], "float_overflows": [], "rerun_needed": False, "rerun_reasons": []},
        blg_data={"exists": False, "diagnostics": []},
        static_hazards=[
            {"code": "E07_TABULAR_ALIGNMENT_OR_COLSPEC", "severity": "error", "file": "a.tex", "line": 10, "snippet": "", "message": "m", "suggested_fix": "f"},
            {"code": "E08_UNESCAPED_SPECIAL_OR_BRACE", "severity": "error", "file": "a.tex", "line": 12, "snippet": "", "message": "m", "suggested_fix": "f"},
            {"code": "E05_UNDEFINED_CONTROL_SEQUENCE", "severity": "error", "file": "a.tex", "line": 14, "snippet": "", "message": "m", "suggested_fix": "f"},
            {"code": "E10_FLOAT_LABEL_CAPTION_ORDER", "severity": "error", "file": "a.tex", "line": 20, "snippet": "", "message": "m", "suggested_fix": "f"},
            {"code": "E09_MISSING_SUBFILE_OR_GRAPHIC", "severity": "error", "file": "a.tex", "line": 22, "snippet": "", "message": "m", "suggested_fix": "f"},
        ],
        downgrade_heuristic_ast=True,
    )
    sev_by_code = {d["code"]: d["severity"] for d in prim}
    assert sev_by_code["E07_TABULAR_ALIGNMENT_OR_COLSPEC"] == "warning"
    assert sev_by_code["E08_UNESCAPED_SPECIAL_OR_BRACE"] == "warning"
    assert sev_by_code["E05_UNDEFINED_CONTROL_SEQUENCE"] == "warning"
    assert sev_by_code["E10_FLOAT_LABEL_CAPTION_ORDER"] == "error"
    assert sev_by_code["E09_MISSING_SUBFILE_OR_GRAPHIC"] == "error"

    # End-to-end compile + strict audit with \newcolumntype, short group row, intentional digit%comment heuristic E08, and warning E13
    with tempfile.TemporaryDirectory(prefix="harbor_latex_t12_") as tmp:
        root = Path(tmp)
        in_dir, work_dir, out_dir = root / "input", root / "work", root / "output"
        write_utf8(in_dir / "case.json", json.dumps({"case_id": "t12_coltype_and_clean_compile"}, indent=2))
        write_utf8(in_dir / "task.md", "# Task\nCompile document with custom \\newcolumntype and group header rows cleanly.\n")
        write_utf8(
            in_dir / "main.tex",
            "\\documentclass[11pt,a4paper]{article}\n"
            "\\usepackage[T1]{fontenc}\n"
            "\\usepackage{amsmath,amssymb,array,booktabs,graphicx}\n"
            "\\newcolumntype{P}[1]{>{\\centering\\arraybackslash}p{#1}}\n"
            "\\title{Custom Column Type and Clean Build Resilience}\n"
            "\\author{Lin Chen}\n"
            "\\date{2026}\n"
            "\\begin{document}\n"
            "\\maketitle\n"
            "\\section{Results}\n"
            "Observed count is 42% intentional comment containing } brace\n"
            "and compact box \\resizebox{0.60\\textwidth}{!}{CompactNote}.\n"
            "\\begin{table}[htbp]\n"
            "  \\centering\n"
            "  \\caption{Metrics with custom P column type and group header row.}\n"
            "  \\label{tab:custom}\n"
            "  \\begin{tabular}{l P{2.2cm} P{2.2cm} r}\n"
            "    \\toprule\n"
            "    Method & Precision & Recall & F1 \\\\\n"
            "    \\midrule\n"
            "    \\textbf{Group A} \\\\\n"
            "    Baseline & 0.81 & 0.79 & 0.80 \\\\\n"
            "    Proposed & 0.92 & 0.91 & 0.915 \\\\\n"
            "    \\bottomrule\n"
            "  \\end{tabular}\n"
            "\\end{table}\n"
            "\\end{document}\n",
        )

        run_cli("prepare", "--input-dir", str(in_dir), "--work-dir", str(work_dir), "--output-dir", str(out_dir))
        insp = json.loads((work_dir / "project_inspection.json").read_text(encoding="utf-8"))
        # Zero E07 errors from \newcolumntype{P} + short group row; heuristic E08 was flagged statically
        assert not [h for h in insp["static_hazards"] if h["code"] == "E07_TABULAR_ALIGNMENT_OR_COLSPEC" and h["severity"] == "error"]
        assert any(h["code"] == "E08_UNESCAPED_SPECIAL_OR_BRACE" and h["severity"] == "error" for h in insp["static_hazards"])

        run_cli("compile", "--work-dir", str(work_dir), "--input-dir", str(in_dir), expect_rc=0)
        bm = json.loads((work_dir / "build_manifest.json").read_text(encoding="utf-8"))
        assert bm["status"] == "compiled", f"Clean TeX build must not be downgraded to compiled_with_issues: {bm['status']}"

        diag = json.loads((work_dir / "diagnostics.json").read_text(encoding="utf-8"))
        assert diag["summary"]["primary_error_count"] == 0
        assert any(d["code"] == "E08_UNESCAPED_SPECIAL_OR_BRACE" and d["severity"] == "warning" for d in diag["primary_diagnostics"])
        assert any(d["code"] == "E13_LAYOUT_OVERFLOW_OR_RESIZE_ABUSE" and d["severity"] == "warning" for d in diag["primary_diagnostics"])

        run_cli("audit", "--work-dir", str(work_dir), "--input-dir", str(in_dir), "--strict", expect_rc=0)
        run_cli("export", "--work-dir", str(work_dir), "--output-dir", str(out_dir), "--input-dir", str(in_dir), "--strict", expect_rc=0)
        print("  [PASS] Test 12 passed completely (\\newcolumntype{P}, short row warning, clean-compile heuristic downgrade, warning E13 Axis 5 pass).")


def test_13_unwrapped_subdir_diff_baseline_no_fake_diffs() -> None:
    print("\n=== Test 13: Unwrapped Subdirectory (/input/project/main.tex) Diff Baseline Eliminates Fake Delete/Add Diffs ===")
    with tempfile.TemporaryDirectory(prefix="harbor_latex_t13_") as tmp:
        root = Path(tmp)
        in_dir, work_dir, out_dir = root / "input", root / "work", root / "output"
        write_utf8(in_dir / "case.json", json.dumps({"case_id": "t13_unwrapped_subdir"}, indent=2))
        write_utf8(in_dir / "task.md", "# Task\nCompile unwrapped project/main.tex cleanly with accurate diffs.\n")
        write_utf8(
            in_dir / "project" / "main.tex",
            "\\documentclass[11pt,a4paper]{article}\n"
            "\\usepackage[T1]{fontenc}\n"
            "\\title{Unwrapped Subproject Baseline Test}\n"
            "\\author{Lin Chen}\n"
            "\\date{2026}\n"
            "\\begin{document}\n"
            "\\maketitle\n"
            "\\section{Body}\n"
            "Unmodified baseline content line.\n"
            "\\end{document}\n",
        )

        run_cli("prepare", "--input-dir", str(in_dir), "--work-dir", str(work_dir), "--output-dir", str(out_dir))
        manifest = json.loads((work_dir / "manifest.json").read_text(encoding="utf-8"))
        assert manifest["paths"]["unwrapped_subdir"] == "project"

        run_cli("compile", "--work-dir", str(work_dir), "--input-dir", str(in_dir), expect_rc=0)
        run_cli("audit", "--work-dir", str(work_dir), "--input-dir", str(in_dir), "--strict", expect_rc=0)
        run_cli("export", "--work-dir", str(work_dir), "--output-dir", str(out_dir), "--input-dir", str(in_dir), "--strict", expect_rc=0)

        res1 = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        assert res1["change_records"] == [], f"Expected zero fake delete/add diffs for unmodified unwrapped project, got: {res1['change_records']}"
        assert "No modifications relative to" in (out_dir / "latex_change_log.md").read_text(encoding="utf-8")

        # Now apply a single-line edit and verify diff reports clean 1-line modification (not delete+add)
        edited = (work_dir / "project" / "main.tex").read_text(encoding="utf-8").replace(
            "Unmodified baseline content line.", "Modified single content line."
        )
        write_utf8(work_dir / "project" / "main.tex", edited)
        run_cli("compile", "--work-dir", str(work_dir), "--input-dir", str(in_dir), expect_rc=0)
        run_cli("export", "--work-dir", str(work_dir), "--output-dir", str(out_dir), "--input-dir", str(in_dir), "--strict", expect_rc=0)

        res2 = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        assert len(res2["change_records"]) == 1, f"Expected 1 modified record, got: {res2['change_records']}"
        cr = res2["change_records"][0]
        assert cr["file"] == "main.tex" and cr["action"] == "modified" and cr["added_lines"] == 1 and cr["removed_lines"] == 1
        print("  [PASS] Test 13 passed completely (unwrapped project/ produces 0 fake diffs when unchanged and clean 1-line diff when edited).")


def test_14_contract_state_machine_verification_ledger_and_leak_enforcement() -> None:
    print("\n=== Test 14: State Decoupling, 9-Item Verification Ledger, document_structure & Placeholder Leak Enforcement ===")
    base_tex = (
        "\\documentclass[11pt,a4paper]{article}\n"
        "\\usepackage[T1]{fontenc}\n"
        "\\usepackage{amsmath,amssymb}\n"
        "\\title{Contract and Verification Ledger Test}\n"
        "\\author{Lin Chen}\n"
        "\\date{2026}\n"
        "\\begin{document}\n"
        "\\maketitle\n"
        "\\section{Introduction}\n"
        "Equation~\\eqref{eq:one} summarizes the objective.\n"
        "\\begin{equation}\\label{eq:one} f(x) = x^2. \\end{equation}\n"
        "\\end{document}\n"
    )

    # 14A: Descriptive / ["string"] / pipe-enum / object contracts + literal token preservation
    with tempfile.TemporaryDirectory(prefix="harbor_latex_t14a_") as tmp:
        root = Path(tmp)
        in_dir, work_dir, out_dir = root / "input", root / "work", root / "output"
        write_utf8(
            in_dir / "case.json",
            json.dumps(
                {
                    "case_id": "t14a_contract_resolution",
                    "output_contract": {
                        "case_status": "completed|partial|blocked",
                        "parse_status": "ok|partial|failed",
                        "verification_status": "pass|partial|fail",
                        "compiled_pdf": "path to compiled PDF",
                        "source_files": ["string"],
                        "verification": {},
                        "verification_report": {},
                        "document_structure": {},
                        "uncertainty": [],
                        "missing_information": ["string"],
                        "custom_token": "preserve-me-exact",
                        "custom_preview_tag": "keep-exact-v2",
                        "custom_pdf_label": "preserve-me-exact",
                    },
                },
                indent=2,
            ),
        )
        write_utf8(in_dir / "task.md", "# Task\nCompile and populate result.json per output_contract.\n")
        write_utf8(in_dir / "main.tex", base_tex)

        run_cli("prepare", "--input-dir", str(in_dir), "--work-dir", str(work_dir), "--output-dir", str(out_dir))
        early_res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        assert early_res["parse_status"] == "ok"
        assert early_res["case_status"] == "partial"
        assert early_res["uncertainty"] == [] and early_res["uncertainties"] == []

        run_cli("compile", "--work-dir", str(work_dir), "--input-dir", str(in_dir), expect_rc=0)
        run_cli("audit", "--work-dir", str(work_dir), "--input-dir", str(in_dir), "--strict", expect_rc=0)
        run_cli("export", "--work-dir", str(work_dir), "--output-dir", str(out_dir), "--input-dir", str(in_dir), "--strict", expect_rc=0)

        res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        assert res["status"] == "completed" and res["case_status"] == "completed"
        assert res["parse_status"] == "ok"
        assert res["uncertainty"] == [] and res["uncertainties"] == []
        assert res["missing_information"] == []
        assert res["compiled_pdf"] == "main.pdf"
        assert res["verification_status"] == "pass"
        assert res["source_files"] and all(s != "string" for s in res["source_files"])

        # Literal tokens must stay strictly verbatim (even on keys containing 'preview' or 'pdf')
        assert res["custom_token"] == "preserve-me-exact"
        assert res["custom_preview_tag"] == "keep-exact-v2"
        assert res["custom_pdf_label"] == "preserve-me-exact"

        # 9-item verification ledger check
        ver = res["verification"]
        assert ver["status"] == "pass"
        check_entries = {k: v for k, v in ver.items() if k != "status"}
        assert len(check_entries) == 9, f"Expected 9 verification ledger items, got {len(check_entries)}: {list(check_entries)}"
        assert ver["output_contract_integrity"] == {"status": "pass", "leak_count": 0, "unresolved_placeholders": []}
        assert res["verification_report"] == ver

        # Compact document_structure check
        ds = res["document_structure"]
        expected_ds_keys = {
            "main_tex",
            "document_class",
            "tex_files_count",
            "active_inputs",
            "section_count",
            "equation_count",
            "float_count",
            "citation_count",
            "bib_entry_count",
            "pdf_page_count",
            "uses_index",
        }
        assert set(ds.keys()) == expected_ds_keys
        assert ds["main_tex"] == "main.tex" and ds["document_class"] == "article"
        assert ds["section_count"] == 1 and ds["equation_count"] == 1 and ds["pdf_page_count"] == 1
        assert len(json.dumps(ds).encode("utf-8")) < 1024

    # 14B: List-form output_contract resolves cleanly
    with tempfile.TemporaryDirectory(prefix="harbor_latex_t14b_") as tmp:
        root = Path(tmp)
        in_dir, work_dir, out_dir = root / "input", root / "work", root / "output"
        write_utf8(
            in_dir / "case.json",
            json.dumps(
                {
                    "case_id": "t14b_list_contract",
                    "output_contract": [
                        "compiled_pdf",
                        "main_tex",
                        "verification",
                        "document_structure",
                        "parse_status",
                        "case_status",
                        "uncertainty",
                    ],
                },
                indent=2,
            ),
        )
        write_utf8(in_dir / "main.tex", base_tex)
        run_cli("prepare", "--input-dir", str(in_dir), "--work-dir", str(work_dir), "--output-dir", str(out_dir))
        run_cli("compile", "--work-dir", str(work_dir), "--input-dir", str(in_dir), expect_rc=0)
        run_cli("export", "--work-dir", str(work_dir), "--output-dir", str(out_dir), "--input-dir", str(in_dir), "--strict", expect_rc=0)
        res_b = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        assert res_b["status"] == "completed" and res_b["verification"]["output_contract_integrity"]["leak_count"] == 0

    # 14C: Unresolved placeholder enforces downgrade under --allow-partial and exit 1 under --strict
    with tempfile.TemporaryDirectory(prefix="harbor_latex_t14c_") as tmp:
        root = Path(tmp)
        in_dir, work_dir, out_dir = root / "input", root / "work", root / "output"
        write_utf8(
            in_dir / "case.json",
            json.dumps(
                {
                    "case_id": "t14c_placeholder_leak_enforcement",
                    "output_contract": {
                        "compiled_pdf": "path to compiled PDF",
                        "domain_summary": "TBD",
                        "repair_notes": "Brief summary of build changes",
                        "extra_items": ["string"],
                        "literal_keep": "keep-exact-v2",
                        "verified": False,
                        "passed": False,
                    },
                },
                indent=2,
            ),
        )
        write_utf8(in_dir / "main.tex", base_tex)
        run_cli("prepare", "--input-dir", str(in_dir), "--work-dir", str(work_dir), "--output-dir", str(out_dir))
        run_cli("compile", "--work-dir", str(work_dir), "--input-dir", str(in_dir), expect_rc=0)

        # --strict MUST exit 1 when placeholders (including unchanged template descriptions) remain unresolved
        proc_strict = run_cli(
            "export", "--work-dir", str(work_dir), "--output-dir", str(out_dir), "--input-dir", str(in_dir), "--strict", expect_rc=1
        )
        out_strict = proc_strict.stdout.decode("utf-8", errors="replace")
        assert "contract_leaks=3" in out_strict and "status=partial" in out_strict

        # --strict --allow-partial exits 0, downgrades status, case_status, and bool audit aliases to False (zero contradiction)
        run_cli(
            "export",
            "--work-dir",
            str(work_dir),
            "--output-dir",
            str(out_dir),
            "--input-dir",
            str(in_dir),
            "--strict",
            "--allow-partial",
            expect_rc=0,
        )
        res_leak = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        assert res_leak["status"] == "partial" and res_leak["case_status"] == "partial"
        assert res_leak["verification"]["status"] == "fail"
        assert res_leak["verified"] is False and res_leak["passed"] is False
        oci = res_leak["verification"]["output_contract_integrity"]
        assert oci["status"] == "fail" and oci["leak_count"] == 3
        assert set(oci["unresolved_placeholders"]) == {"domain_summary", "repair_notes", "extra_items"}
        assert res_leak["literal_keep"] == "keep-exact-v2"
        assert any("domain_summary" in u for u in res_leak["uncertainty"])

        # Supplying real English/Chinese prose overrides (even starting with "Summary of..." or ending in "路径") MUST NOT false-flag!
        run_cli(
            "export",
            "--work-dir",
            str(work_dir),
            "--output-dir",
            str(out_dir),
            "--input-dir",
            str(in_dir),
            "--contract-json",
            json.dumps(
                {
                    "domain_summary": "Summary of fixes applied to main.tex and sections/methods.tex.",
                    "repair_notes": "Final report for main.tex: compiled cleanly and generated 主文档路径",
                    "extra_items": ["The list of references in refs.bib was verified cleanly."],
                }
            ),
            "--strict",
            expect_rc=0,
        )
        res_clean = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        assert res_clean["status"] == "completed" and res_clean["case_status"] == "completed"
        assert res_clean["verification"]["status"] == "pass"
        assert res_clean["verified"] is True and res_clean["passed"] is True
        assert res_clean["verification"]["output_contract_integrity"]["leak_count"] == 0
        assert res_clean["literal_keep"] == "keep-exact-v2"
        assert res_clean["missing_information"] == []
        print("  [PASS] Test 14 passed completely (state decoupling, 9-item verification, compact document_structure, literal preservation, prose safety & leak enforcement).")


def main() -> int:
    test_1_broken_multifile_autofix_graphicspath_visual_qa_and_guards()
    test_2_chinese_xelatex_and_unavailable_cjk_font_fallback()
    test_3_biblatex_biber_nested_bib_compilation()
    test_4_template_migration_json_md_nested_cls_and_contract_values()
    test_5_missing_cls_and_simulated_no_compiler_fallback()
    test_6_strict_harbor_submission_audit()
    test_7_repeated_compile_export_refreshes_mirrored_outputs()
    test_8_indexed_project_clean_directory_reproducibility()
    test_9_requested_subfile_mirroring_preserves_true_subfile()
    test_10_unreferenced_index_demo_does_not_trigger_makeindex()
    test_11_twocolumn_layout_qa_and_pymupdf_fallback()
    test_12_newcolumntype_short_row_clean_compile_and_axis5_warnings()
    test_13_unwrapped_subdir_diff_baseline_no_fake_diffs()
    test_14_contract_state_machine_verification_ledger_and_leak_enforcement()
    print("\nALL 14 END-TO-END V2 TEST SUITES PASSED 100%!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
