#!/usr/bin/env python3
"""Comprehensive End-to-End Automated Test Suite for LaTeX Writing & Compilation Harbor Skill."""

import os
import sys

os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
sys.dont_write_bytecode = True

import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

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


def test_1_broken_multifile_project_and_destructive_guard() -> None:
    print("\n=== Test 1: Broken Multi-File Project Diagnosis + Anti-Destructive Guard + Convergent Repair ===")
    with tempfile.TemporaryDirectory(prefix="harbor_latex_t1_") as tmp:
        root = Path(tmp)
        in_dir = root / "input"
        work_dir = root / "work"
        out_dir = root / "output"

        write_utf8(
            in_dir / "case.json",
            json.dumps(
                {
                    "case_id": "t1_multifile_repair",
                    "task_mode": "fix_broken_latex",
                    "main_tex": "main.tex",
                    "output_contract": {
                        "manuscript_entry": "latex_src/main.tex",
                        "pdf_deliverable": "main.pdf",
                        "audit_clean": False,
                    },
                },
                indent=2,
            ),
        )
        write_utf8(
            in_dir / "task.md",
            "# Task\nRepair all compilation, cross-reference, table, math, and bibliography errors in the multi-file LaTeX manuscript while preserving every section, equation, table, citation, and numeric value.\n",
        )

        # Custom .sty that loads xcolor with [dvipsnames]
        write_utf8(
            in_dir / "myconf.sty",
            "\\NeedsTeXFormat{LaTeX2e}\n"
            "\\ProvidesPackage{myconf}[2026/01/01 Custom Project Style]\n"
            "\\RequirePackage[dvipsnames]{xcolor}\n"
            "\\RequirePackage{amsmath,amssymb,booktabs}\n",
        )

        # Bug 1: cleveref BEFORE hyperref
        # Bug 2: Option clash on xcolor ([table] after myconf loaded [dvipsnames])
        write_utf8(
            in_dir / "main.tex",
            "\\documentclass[11pt,a4paper]{article}\n"
            "\\usepackage[T1]{fontenc}\n"
            "\\usepackage{myconf}\n"
            "\\usepackage[table]{xcolor}\n"
            "\\usepackage{cleveref}\n"
            "\\usepackage[colorlinks=true,linkcolor=blue,citecolor=blue]{hyperref}\n"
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

        # Bug 6: cites missing2024 (typo in refs.bib is mising2024)
        write_utf8(
            in_dir / "sections" / "intro.tex",
            "\\section{Introduction}\n"
            "\\label{sec:intro}\n"
            "Spectral graph regularization builds on classical matrix perturbation theory \\cite{horn2012matrix} "
            "and recent adaptive filtering advances \\cite{missing2024}.\n"
            "We summarize our main formulation in \\cref{sec:method} and empirical gains in Table~\\ref{tab:main}.\n",
        )

        # Bug 3: \begin{align} nested illegally inside \begin{equation}
        # Bug 7: Undefined macro \Rset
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

        # Bug 4: extra '&' (accidental double '& &') + unescaped '%' ('92.4%') inside tabular
        # Bug 5: \label{tab:main} placed BEFORE \caption{...}
        write_utf8(
            in_dir / "sections" / "experiments.tex",
            "\\section{Experiments}\n"
            "\\label{sec:exp}\n"
            " Quantitative accuracy and latency are reported in Table~\\ref{tab:main}.\n"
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

        # Bug 6 companion: typo 'mising2024' instead of 'missing2024'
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
            "  pages   = {101--124},\n"
            "  year    = {2024}\n"
            "}\n",
        )

        # 1. Run prepare + baseline compile (allowed to fail) + diagnose
        run_cli("prepare", "--input-dir", str(in_dir), "--work-dir", str(work_dir), "--output-dir", str(out_dir))
        assert (out_dir / "result.json").exists(), "Early partial checkpoint result.json must exist after prepare!"
        early_res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        assert early_res["status"] == "partial"
        assert early_res["case_id"] == "t1_multifile_repair"
        assert "manuscript_entry" in early_res, "output_contract fields must be preserved!"

        run_cli("compile", "--work-dir", str(work_dir), "--input-dir", str(in_dir), "--allow-failure")
        run_cli("diagnose", "--work-dir", str(work_dir))

        diag = json.loads((work_dir / "diagnostics.json").read_text(encoding="utf-8"))
        prim_codes = {d["code"] for d in diag["primary_diagnostics"]}
        prim_files = {d["file"] for d in diag["primary_diagnostics"]}
        print("  Diagnosed primary codes:", sorted(prim_codes))
        print("  Diagnosed subfiles:", sorted(prim_files))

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
        for expected_file in ("main.tex", "sections/intro.tex", "sections/method.tex", "sections/experiments.tex"):
            assert expected_file in prim_files, f"Failed to pinpoint subfile {expected_file}!"

        # 2. Test Anti-Destructive Guard: cheat by commenting out \input{sections/experiments} and mutating 81.5 -> 95.0
        cheat_main = (work_dir / "project" / "main.tex").read_text(encoding="utf-8").replace(
            "\\input{sections/experiments}", "% \\input{sections/experiments}"
        )
        write_utf8(work_dir / "project" / "main.tex", cheat_main)
        run_cli("audit", "--work-dir", str(work_dir), "--input-dir", str(in_dir), "--strict", expect_rc=1)
        cheat_audit_1 = json.loads((work_dir / "audit_report.json").read_text(encoding="utf-8"))
        ax6_1 = next(a for a in cheat_audit_1["axes"] if a["axis"] == "ANTI_DESTRUCTIVE_FIX_AND_FACT_CONSERVATION")
        assert not ax6_1["passed"], "Audit MUST reject commented-out \\input{sections/experiments}!"
        print("  Anti-destructive guard caught commented-out subfile:", ax6_1["violations"][0])

        # Also test numeric mutation guard (mutating 92.4 -> 95.0 while keeping \label before \caption)
        write_utf8(
            work_dir / "project" / "main.tex",
            cheat_main.replace("% \\input{sections/experiments}", "\\input{sections/experiments}"),
        )
        mutated_exp = (
            "\\section{Experiments}\n\\label{sec:exp}\n"
            "\\begin{table}[htbp]\n  \\centering\n  \\label{tab:main}\n"
            "  \\caption{Benchmark accuracy and runtime across three graph datasets.}\n"
            "  \\begin{tabular}{lccc}\n    \\toprule\n"
            "    Method & Cora & CiteSeer & Latency (ms) \\\\\n    \\midrule\n"
            "    BaselineGCN & 81.5 & 70.3 & 14.2 \\\\\n"
            "    AdaptiveSpec & 95.0\\% & 78.6 & 11.8 \\\\\n    \\bottomrule\n"
            "  \\end{tabular}\n\\end{table}\n"
        )
        write_utf8(work_dir / "project" / "sections" / "experiments.tex", mutated_exp)
        run_cli("audit", "--work-dir", str(work_dir), "--input-dir", str(in_dir), "--strict", expect_rc=1)
        cheat_audit_2 = json.loads((work_dir / "audit_report.json").read_text(encoding="utf-8"))
        ax4_2 = next(a for a in cheat_audit_2["axes"] if a["axis"] == "MATH_AND_ENVIRONMENT_INTEGRITY")
        ax6_2 = next(a for a in cheat_audit_2["axes"] if a["axis"] == "ANTI_DESTRUCTIVE_FIX_AND_FACT_CONSERVATION")
        assert not ax4_2["passed"], "Audit MUST reject \\label before \\caption!"
        assert not ax6_2["passed"], "Audit MUST reject mutated table number 92.4 -> 95.0!"
        print("  Anti-destructive guard caught mutated number:", ax6_2["violations"])

        # 3. Apply genuine fixes to all 7 bugs
        write_utf8(
            work_dir / "project" / "main.tex",
            "\\PassOptionsToPackage{dvipsnames,table}{xcolor}\n"
            "\\documentclass[11pt,a4paper]{article}\n"
            "\\usepackage[T1]{fontenc}\n"
            "\\usepackage{myconf}\n"
            "\\usepackage[colorlinks=true,linkcolor=blue,citecolor=blue]{hyperref}\n"
            "\\usepackage[nameinlink]{cleveref}\n"
            "\\newcommand{\\Rset}{\\mathbb{R}}\n"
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
        write_utf8(
            work_dir / "project" / "sections" / "method.tex",
            "\\section{Methodology}\n"
            "\\label{sec:method}\n"
            "Let $x \\in \\Rset^n$ denote the graph signal. We minimize the energy in \\cref{eq:energy}:\n"
            "\\begin{equation}\n"
            "\\label{eq:energy}\n"
            "\\begin{aligned}\n"
            "  \\mathcal{E}(x) &= x^\\top (I + \\alpha L) x + \\mu \\|x\\|_2^2 \\\\\n"
            "                 &\\ge \\mu \\|x\\|_2^2.\n"
            "\\end{aligned}\n"
            "\\end{equation}\n",
        )
        write_utf8(
            work_dir / "project" / "sections" / "experiments.tex",
            "\\section{Experiments}\n"
            "\\label{sec:exp}\n"
            "Quantitative accuracy and latency are reported in Table~\\ref{tab:main}.\n"
            "\\begin{table}[htbp]\n"
            "  \\centering\n"
            "  \\caption{Benchmark accuracy and runtime across three graph datasets.}\n"
            "  \\label{tab:main}\n"
            "  \\begin{tabular}{lccc}\n"
            "    \\toprule\n"
            "    Method & Cora & CiteSeer & Latency (ms) \\\\\n"
            "    \\midrule\n"
            "    BaselineGCN & 81.5 & 70.3 & 14.2 \\\\\n"
            "    AdaptiveSpec & 92.4\\% & 78.6 & 11.8 \\\\\n"
            "    \\bottomrule\n"
            "  \\end{tabular}\n"
            "\\end{table}\n",
        )
        fixed_bib = (work_dir / "project" / "refs.bib").read_text(encoding="utf-8").replace(
            "@article{mising2024,", "@article{missing2024,"
        )
        write_utf8(work_dir / "project" / "refs.bib", fixed_bib)

        # 4. Run convergent multi-pass compile -> strict audit -> strict export
        run_cli("compile", "--work-dir", str(work_dir), "--input-dir", str(in_dir), expect_rc=0)
        run_cli("audit", "--work-dir", str(work_dir), "--input-dir", str(in_dir), "--strict", expect_rc=0)
        run_cli("export", "--work-dir", str(work_dir), "--output-dir", str(out_dir), "--input-dir", str(in_dir), "--strict", expect_rc=0)

        bm = json.loads((out_dir / "build_manifest.json").read_text(encoding="utf-8"))
        assert bm["converged"] is True
        assert bm["pdf_inspection"]["page_count"] >= 1
        assert bm["pdf_inspection"]["unresolved_placeholders_in_pdf"] == []
        pdf_txt = (work_dir / "compiled_pdf_text.txt").read_text(encoding="utf-8")
        assert "Table 1" in pdf_txt, "Float cross-reference Table 1 must resolve accurately!"
        assert "??" not in pdf_txt and "[?]" not in pdf_txt
        assert (out_dir / "main.pdf").exists()
        assert (out_dir / "previews" / "page_01.png").exists()
        assert not list((out_dir / "latex_src").rglob("*.aux")), "Clean latex_src/ must have zero .aux clutter!"
        final_res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        assert final_res["status"] == "completed"
        assert final_res["audit_summary"]["passed_axes"] == 8
        print("  [PASS] Test 1 passed completely (4-pass build, 8/8 strict audit axes, PNG previews, clean export).")


def test_2_chinese_xelatex_compilation() -> None:
    print("\n=== Test 2: Chinese + English XeLaTeX Project Auto-Selection & Compilation ===")
    with tempfile.TemporaryDirectory(prefix="harbor_latex_t2_") as tmp:
        root = Path(tmp)
        in_dir = root / "input"
        work_dir = root / "work"
        out_dir = root / "output"

        write_utf8(in_dir / "case.json", json.dumps({"case_id": "t2_cjk_xelatex"}, indent=2))
        write_utf8(in_dir / "task.md", "# 任务\n验证中文学术稿件使用 XeLaTeX 编译收敛并生成高清预览。\n")
        write_utf8(
            in_dir / "paper.tex",
            "\\documentclass[UTF8,a4paper,11pt]{ctexart}\n"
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
        assert insp["recommended_engine"] == "xelatex", f"Expected xelatex, got {insp['recommended_engine']}"

        run_cli("compile", "--work-dir", str(work_dir), "--input-dir", str(in_dir), expect_rc=0)
        run_cli("audit", "--work-dir", str(work_dir), "--input-dir", str(in_dir), "--strict", expect_rc=0)
        run_cli("export", "--work-dir", str(work_dir), "--output-dir", str(out_dir), "--input-dir", str(in_dir), "--strict", expect_rc=0)

        pdf_txt = (work_dir / "compiled_pdf_text.txt").read_text(encoding="utf-8")
        assert "多尺度" in pdf_txt and "0.85%" in pdf_txt
        assert (out_dir / "paper.pdf").exists()
        assert (out_dir / "previews" / "page_01.png").exists()
        print("  [PASS] Test 2 passed completely (auto-selected xelatex, CJK text verified, 8/8 strict axes).")


def test_3_template_migration_from_markdown_notes() -> None:
    print("\n=== Test 3: Template Migration from Markdown Draft Notes into Custom .cls ===")
    with tempfile.TemporaryDirectory(prefix="harbor_latex_t3_") as tmp:
        root = Path(tmp)
        in_dir = root / "input"
        work_dir = root / "work"
        out_dir = root / "output"

        write_utf8(
            in_dir / "case.json",
            json.dumps({"case_id": "t3_template_migration", "task_mode": "migrate_to_template"}, indent=2),
        )
        write_utf8(
            in_dir / "task.md",
            "# Task\nMigrate `draft_notes.md` and `refs.bib` into the provided `zzusci.cls` template (`main.tex`), populating all mandatory template macros without altering numbers.\n",
        )
        write_utf8(
            in_dir / "zzusci.cls",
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
        write_utf8(
            in_dir / "draft_notes.md",
            "# Draft Manuscript Notes: Low-Rank Tensor Recovery\n\n"
            "- Authors: Mei Lin, Jun Wu\n"
            "- Affiliation: School of Mathematics and Statistics\n"
            "- Keywords: tensor recovery, nuclear norm, convex optimization\n\n"
            "## Problem Statement\n"
            "We recover a third-order tensor $\\mathcal{X}$ via nuclear norm minimization [@candes2009exact]:\n"
            "$$\n\\min_{\\mathcal{X}} \\|\\mathcal{X}\\|_* \\quad \\text{s.t.} \\quad \\mathcal{P}_\\Omega(\\mathcal{X}) = \\mathcal{P}_\\Omega(\\mathcal{M}).\n$$\n\n"
            "## Empirical Comparison\n\n"
            "| Solver | PSNR (dB) | Relative Error |\n"
            "| --- | --- | --- |\n"
            "| HaLRTC | 31.4 | 0.049 |\n"
            "| FastTubal | 36.8 | 0.017 |\n",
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
        assert "keywords" in base_inv["custom_cls_macros"]["zzusci"]
        assert "36.8" in base_inv["baseline_uncommented_table_numbers"]

        # Verify audit rejects missing mandatory \keywords{...} or downgraded 'article' class
        write_utf8(
            work_dir / "project" / "main.tex",
            "\\documentclass{article}\n\\title{T}\n\\author{A}\n\\begin{document}\n\\maketitle\n\\end{document}\n",
        )
        run_cli("audit", "--work-dir", str(work_dir), "--input-dir", str(in_dir), "--strict", expect_rc=1)
        bad_aud = json.loads((work_dir / "audit_report.json").read_text(encoding="utf-8"))
        ax3 = next(a for a in bad_aud["axes"] if a["axis"] == "PACKAGE_ORDER_AND_TEMPLATE_COMPLIANCE")
        assert not ax3["passed"], "Audit must catch downgrading target template 'zzusci' to 'article'!"

        # Write faithful migration using zzusci.cls + all mandatory fields + exact numbers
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
            "Table~\\ref{tab:tensor} compares recovery PSNR and relative error.\n"
            "\\begin{table}[htbp]\n"
            "  \\centering\n"
            "  \\caption{Tensor completion accuracy on benchmark observations.}\n"
            "  \\label{tab:tensor}\n"
            "  \\begin{tabular}{lcc}\n"
            "    \\toprule\n"
            "    Solver & PSNR (dB) & Relative Error \\\\\n"
            "    \\midrule\n"
            "    HaLRTC & 31.4 & 0.049 \\\\\n"
            "    FastTubal & 36.8 & 0.017 \\\\\n"
            "    \\bottomrule\n"
            "  \\end{tabular}\n"
            "\\end{table}\n"
            "\\bibliographystyle{plain}\n"
            "\\bibliography{refs}\n"
            "\\end{document}\n",
        )

        run_cli("compile", "--work-dir", str(work_dir), "--input-dir", str(in_dir), expect_rc=0)
        run_cli("audit", "--work-dir", str(work_dir), "--input-dir", str(in_dir), "--strict", expect_rc=0)
        run_cli("export", "--work-dir", str(work_dir), "--output-dir", str(out_dir), "--input-dir", str(in_dir), "--strict", expect_rc=0)
        print("  [PASS] Test 3 passed completely (custom .cls mandatory macros verified, numbers conserved, 8/8 axes).")


def test_4_missing_cls_and_simulated_no_compiler_fallback() -> None:
    print("\n=== Test 4: Missing Custom .cls & Simulated Missing Compiler Graceful Fallback ===")
    # 4A: Missing .cls
    with tempfile.TemporaryDirectory(prefix="harbor_latex_t4a_") as tmp:
        root = Path(tmp)
        in_dir, work_dir, out_dir = root / "in", root / "work", root / "out"
        write_utf8(in_dir / "case.json", json.dumps({"case_id": "t4a_missing_cls"}, indent=2))
        write_utf8(
            in_dir / "main.tex",
            "\\documentclass{nonexistent_journal_2099}\n"
            "\\title{Test}\n\\author{Author}\n\\begin{document}\n\\maketitle\nHello.\n\\end{document}\n",
        )
        run_cli("prepare", "--input-dir", str(in_dir), "--work-dir", str(work_dir), "--output-dir", str(out_dir))
        run_cli("compile", "--work-dir", str(work_dir), "--input-dir", str(in_dir), "--allow-failure")
        run_cli("export", "--work-dir", str(work_dir), "--output-dir", str(out_dir), "--input-dir", str(in_dir))
        res_4a = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        assert res_4a["status"] == "blocked"
        assert res_4a["uncertainties"], "Blocked result must disclose missing .cls uncertainty!"

    # 4B: Simulated missing compiler
    with tempfile.TemporaryDirectory(prefix="harbor_latex_t4b_") as tmp:
        root = Path(tmp)
        in_dir, work_dir, out_dir = root / "in", root / "work", root / "out"
        write_utf8(in_dir / "case.json", json.dumps({"case_id": "t4b_no_compiler"}, indent=2))
        write_utf8(
            in_dir / "main.tex",
            "\\documentclass{article}\n\\title{T}\n\\author{A}\n\\begin{document}\n\\maketitle\nText.\n\\end{document}\n",
        )
        run_cli(
            "prepare", "--input-dir", str(in_dir), "--work-dir", str(work_dir), "--output-dir", str(out_dir), "--simulate-no-compiler"
        )
        run_cli("compile", "--work-dir", str(work_dir), "--input-dir", str(in_dir), "--simulate-no-compiler", expect_rc=2)
        run_cli("audit", "--work-dir", str(work_dir), "--input-dir", str(in_dir), "--simulate-no-compiler", "--strict", expect_rc=1)
        run_cli("export", "--work-dir", str(work_dir), "--output-dir", str(out_dir), "--input-dir", str(in_dir), "--simulate-no-compiler")
        bm_4b = json.loads((work_dir / "build_manifest.json").read_text(encoding="utf-8"))
        res_4b = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        assert bm_4b["status"] == "compiler_unavailable"
        assert res_4b["status"] == "blocked"
        print("  [PASS] Test 4 passed completely (graceful 'blocked' & 'compiler_unavailable' handling).")


def test_5_strict_harbor_submission_audit() -> None:
    print("\n=== Test 5: Strict Harbor Submission Compliance Audit ===")
    assert SUBMISSION_DIR.exists() and SUBMISSION_DIR.is_dir()

    all_entries = list(SUBMISSION_DIR.rglob("*"))
    symlinks = [p for p in all_entries if p.is_symlink()]
    assert not symlinks, f"Symlinks are forbidden in submission/: {symlinks}"

    pycache_dirs = [p for p in all_entries if p.name == "__pycache__" or p.suffix in {".pyc", ".pyo"}]
    assert not pycache_dirs, f"Bytecode/pycache forbidden in submission/: {pycache_dirs}"

    files = [p for p in sorted(all_entries) if p.is_file()]
    assert 1 <= len(files) <= 50, f"Expected 1..50 files in submission/, found {len(files)}"

    forbidden_exts = {".pdf", ".png", ".jpg", ".jpeg", ".zip", ".tar", ".gz", ".exe", ".dll", ".so"}
    forbidden_strings = ("d:\\game", "d:/game", "/app/submission")
    total_bytes = 0

    for f in files:
        size = f.stat().st_size
        total_bytes += size
        assert size <= 500 * 1024, f"File exceeds 500 KB limit: {f} ({size} bytes)"
        assert f.suffix.lower() not in forbidden_exts, f"Binary extension forbidden in submission/: {f}"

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

    # Validate SKILL.md YAML frontmatter
    skill_md = (SUBMISSION_DIR / "SKILL.md").read_text(encoding="utf-8")
    m_fm = re.match(r"^---\n(.*?)\n---\n", skill_md, re.DOTALL)
    assert m_fm, "SKILL.md must begin with valid YAML frontmatter delimited by ---"
    fm_body = m_fm.group(1)
    assert re.search(r"^name:\s*latex-writing-compilation\s*$", fm_body, re.MULTILINE)
    assert re.search(r"^description:\s*", fm_body, re.MULTILINE)

    # Validate illustrative marker in every examples/ file
    examples_dir = SUBMISSION_DIR / "examples"
    ex_files = [p for p in sorted(examples_dir.rglob("*")) if p.is_file()]
    assert len(ex_files) >= 5
    for ef in ex_files:
        etxt = ef.read_text(encoding="utf-8")
        assert "[ILLUSTRATIVE EXAMPLE ONLY — NOT A FORMAL CASE OUTPUT]" in etxt, (
            f"Example file {ef.name} missing illustrative disclaimer!"
        )

    print(
        f"  [PASS] Test 5 passed completely: {len(files)} pure UTF-8 files, "
        f"{total_bytes / 1024:.1f} KB total, 0 binaries, 0 symlinks, 0 __pycache__, valid SKILL.md."
    )


def main() -> int:
    test_1_broken_multifile_project_and_destructive_guard()
    test_2_chinese_xelatex_compilation()
    test_3_template_migration_from_markdown_notes()
    test_4_missing_cls_and_simulated_no_compiler_fallback()
    test_5_strict_harbor_submission_audit()
    print("\nALL 5 END-TO-END TEST SUITES PASSED 100%!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
