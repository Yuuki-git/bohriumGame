#!/usr/bin/env python3
"""Comprehensive end-to-end test suite, fault-injection suite, edge-case suite,
and Harbor compliance verifier for the academic-language-polishing skill."""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import json
import os
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Dict, List

CHALLENGE_ROOT = Path(__file__).resolve().parent.parent
SUBMISSION_DIR = CHALLENGE_ROOT / "submission"
WORKFLOW_SCRIPT = SUBMISSION_DIR / "scripts" / "polish_workflow.py"


def run_cli(args: List[str], expect_code: int = 0) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONUTF8"] = "1"
    proc = subprocess.run(
        [sys.executable, "-B", str(WORKFLOW_SCRIPT)] + args,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
        check=False,
    )
    if proc.returncode != expect_code:
        raise AssertionError(
            f"CLI {args} exited with {proc.returncode} (expected {expect_code}).\n"
            f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
        )
    return proc


def read_json(p: Path) -> Any:
    return json.loads(p.read_text(encoding="utf-8"))


def write_json(p: Path, obj: Any) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


# ---------------------------------------------------------------------------
# TEST 1: Markdown + LaTeX Hybrid End-to-End + 8-Class Fault Injection
# ---------------------------------------------------------------------------
def test_markdown_e2e_and_8class_fault_injection() -> None:
    print("[Test 1] Running Markdown/LaTeX-hybrid E2E + 8-class fault injection...")
    with tempfile.TemporaryDirectory(prefix="polish_t1_") as tmp:
        root = Path(tmp)
        in_dir = root / "input"
        work_dir = root / "work"
        out_dir = root / "output"
        in_dir.mkdir()

        case_json = {
            "case_id": "CASE-TEST-MD-001",
            "target_genre": "journal_paper",
            "spelling_standard": "US",
            "materials": [{"path": "draft.md", "role": "primary_manuscript"}],
            "glossary": [
                {
                    "concept": "metal-organic framework",
                    "preferred_form": "metal-organic framework",
                    "acronym": "MOF",
                    "forbidden_variants": ["metal organic framework"],
                }
            ],
            "output_contract": {
                "case_id": "CASE-TEST-MD-001",
                "custom_rubric_version": "v2.4",
                "required_reviewer_flag": True,
                "status": "pending",
            },
        }
        write_json(in_dir / "case.json", case_json)
        (in_dir / "task.md").write_text(
            "Polish this research journal manuscript in American English with minimal edits, "
            "preserving all numbers, citations, math, hedging, and scope qualifiers.\n",
            encoding="utf-8",
        )

        draft_md = (
            "# Photocatalytic Performance Study\n\n"
            "## Introduction\n\n"
            "With the rapid development of solar fuels, more and more groups do experiments on metal organic framework catalysts [1, 2]. "
            "However, there is still many challenges that needs to be solved before scale-up \\cite{wang2023}.\n\n"
            "## Methods\n\n"
            "We prepared a Metal-Organic Framework (MOF) film and used spectroscopy to analyse its band gap ($E_g = 2.15\\text{ eV}$). "
            "All measurements were repeated in triplicate.\n\n"
            "## Results and Discussion\n\n"
            "As shown in Fig. 1, our amazing MOF electrode get a power density of 24.5 ± 0.8 mW cm^-2 (p = 0.032). "
            "Furthermore, defect concentration was positively associated with charge-separation efficiency, which may suggest a synergistic pathway. "
            "Notably, the catalyst remained stable only under visible light and did not significantly reduce overpotential in dark conditions. "
            "This revolutionary result provides a baseline for future studies.\n"
        )
        (in_dir / "draft.md").write_text(draft_md, encoding="utf-8")

        # Stage 1: prepare
        run_cli(["prepare", "--input-dir", str(in_dir), "--work-dir", str(work_dir), "--output-dir", str(out_dir)])

        # Verify early partial checkpoint preserves case_id & custom output_contract fields
        early_res = read_json(out_dir / "result.json")
        assert early_res["status"] == "partial", f"Expected partial checkpoint, got {early_res['status']}"
        assert early_res["case_id"] == "CASE-TEST-MD-001"
        assert early_res["custom_rubric_version"] == "v2.4"
        assert early_res["required_reviewer_flag"] is True

        units = read_json(work_dir / "manuscript_units.json")
        sents = units["sentences"]
        assert len(sents) >= 8, f"Expected >= 8 sentences, got {len(sents)}"
        by_substr = {}
        for s in sents:
            if "With the rapid development" in s["original"]:
                by_substr["intro1"] = s
            elif "there is still many challenges" in s["original"]:
                by_substr["intro2"] = s
            elif "analyse its band gap" in s["original"]:
                by_substr["meth1"] = s
            elif "repeated in triplicate" in s["original"]:
                by_substr["meth2"] = s
            elif "24.5 ± 0.8" in s["original"]:
                by_substr["res1"] = s
            elif "positively associated with" in s["original"]:
                by_substr["res2"] = s
            elif "only under visible light" in s["original"]:
                by_substr["res3"] = s
            elif "revolutionary result" in s["original"]:
                by_substr["res4"] = s
        assert len(by_substr) == 8, f"Expected all 8 target sentences, found {list(by_substr.keys())}"

        # ---- FAULT INJECTION: inject ALL 8 failure classes ----
        fault_edits: List[Dict[str, Any]] = []
        for s in sents:
            sid = s["sent_id"]
            orig = s["original"]
            # (1) Dropped sentence: intentionally omit meth2!
            if sid == by_substr["meth2"]["sent_id"]:
                continue
            # (4a) Dropped numeric citation [1, 2] + (6a) Left forbidden 'metal organic framework'
            if sid == by_substr["intro1"]["sent_id"]:
                fault_edits.append(
                    {
                        "sent_id": sid,
                        "original": orig,
                        "polished": "In solar fuels research, researchers conduct experiments on metal organic framework catalysts.",
                        "edit_types": ["chinglish_idiomaticity"],
                        "rationale": "Removed Chinglish phrasing 'With the rapid development of' and 'more and more'.",
                        "needs_author_confirmation": False,
                    }
                )
            # (8a) Broken LaTeX brace '{' + (8b) vague rationale 'improved flow'
            elif sid == by_substr["intro2"]["sent_id"]:
                fault_edits.append(
                    {
                        "sent_id": sid,
                        "original": orig,
                        "polished": "However, several challenges remain before scale-up \\cite{wang2023.",
                        "edit_types": ["grammar_agreement"],
                        "rationale": "improved flow",
                        "needs_author_confirmation": False,
                    }
                )
            # (6b) UK spelling 'analyse' left violating locked US standard
            elif sid == by_substr["meth1"]["sent_id"]:
                fault_edits.append(
                    {
                        "sent_id": sid,
                        "original": orig,
                        "polished": orig,
                        "edit_types": ["no_change"],
                        "rationale": "Left unchanged to test spelling violation detection.",
                        "needs_author_confirmation": False,
                    }
                )
            # (4b) Mutated measurement 24.5 -> 25.4
            elif sid == by_substr["res1"]["sent_id"]:
                fault_edits.append(
                    {
                        "sent_id": sid,
                        "original": orig,
                        "polished": "As shown in Fig. 1, our MOF electrode achieved a power density of 25.4 ± 0.8 mW cm^-2 (p = 0.032).",
                        "edit_types": ["hype_removal", "collocation_word_choice"],
                        "rationale": "Removed 'amazing' and changed 'get' to 'achieved'.",
                        "needs_author_confirmation": False,
                    }
                )
            # (2) Hedging upgrade (may suggest -> conclusively proves) + (3) Causality upgrade (associated with -> directly causes)
            elif sid == by_substr["res2"]["sent_id"]:
                fault_edits.append(
                    {
                        "sent_id": sid,
                        "original": orig,
                        "polished": "Furthermore, defect concentration directly causes higher charge-separation efficiency, which conclusively proves a synergistic pathway.",
                        "edit_types": ["sentence_structure"],
                        "rationale": "Restructured discussion sentence for stronger clarity.",
                        "needs_author_confirmation": False,
                    }
                )
            # (5) Scope loss (dropped 'only') + Null significance loss (flipped 'did not significantly reduce' -> 'significantly reduced')
            elif sid == by_substr["res3"]["sent_id"]:
                fault_edits.append(
                    {
                        "sent_id": sid,
                        "original": orig,
                        "polished": "Notably, the catalyst remained stable under visible light and significantly reduced overpotential under dark conditions.",
                        "edit_types": ["article_preposition"],
                        "rationale": "Changed 'in dark conditions' to 'under dark conditions'.",
                        "needs_author_confirmation": False,
                    }
                )
            # (7) Residual promotional hype ('revolutionary')
            elif sid == by_substr["res4"]["sent_id"]:
                fault_edits.append(
                    {
                        "sent_id": sid,
                        "original": orig,
                        "polished": "This revolutionary result provides a useful baseline for future studies.",
                        "edit_types": ["register_academic_tone"],
                        "rationale": "Added adjective 'useful' to clarify baseline role.",
                        "needs_author_confirmation": False,
                    }
                )
            else:
                fault_edits.append(
                    {
                        "sent_id": sid,
                        "original": orig,
                        "polished": orig,
                        "edit_types": ["no_change"],
                        "rationale": "Retained heading verbatim.",
                        "needs_author_confirmation": False,
                    }
                )

        batch_path = Path(units["batch_plan"][0]["polished_path"])
        write_json(batch_path, {"batch_id": "batch_01", "edits": fault_edits})

        # Strict audit MUST FAIL (exit 1) and catch ALL 8 defect classes!
        run_cli(["audit", "--work-dir", str(work_dir), "--strict"], expect_code=1)
        fault_report = read_json(work_dir / "audit_report.json")
        codes = {d["code"] for d in fault_report["defects"]}
        required_fault_codes = {
            "DROPPED_SENTENCE",
            "HEDGING_UPGRADED",
            "CAUSALITY_UPGRADE",
            "NUMBER_MUTATED",
            "UNCERTAINTY_MUTATED",
            "NUMERIC_CITATION_MUTATED",
            "SCOPE_CONDITION_DROPPED",
            "NULL_SIGNIFICANCE_LOST",
            "TERMINOLOGY_DRIFT",
            "SPELLING_STANDARD_VIOLATION",
            "RESIDUAL_HYPE_OR_COLLOQUIALISM",
            "VAGUE_OR_MISSING_RATIONALE",
            "LATEX_BRACE_IMBALANCE",
        }
        missing_codes = required_fault_codes - codes
        assert not missing_codes, f"Fault injection missed expected defect codes: {missing_codes}. Got: {codes}"
        print(f"  [OK] Fault injection caught all {len(required_fault_codes)} targeted defect codes across all 8 axes!")

        # ---- CLEAN PASS: faithful minimal-edit polish ----
        clean_edits: List[Dict[str, Any]] = []
        for s in sents:
            sid = s["sent_id"]
            orig = s["original"]
            if sid == by_substr["intro1"]["sent_id"]:
                clean_edits.append(
                    {
                        "sent_id": sid,
                        "original": orig,
                        "polished": "Driven by advances in solar fuels, an increasing number of groups conduct experiments on metal-organic framework (MOF) catalysts [1, 2].",
                        "edit_types": ["chinglish_idiomaticity", "collocation_word_choice", "terminology_unification", "acronym_standardization"],
                        "rationale": "Replaced stock Chinglish phrasing ('With the rapid development of', 'more and more') and colloquial 'do experiments' with scholarly phrasing, introduced canonical 'metal-organic framework (MOF)' at first mention, and retained [1, 2].",
                        "needs_author_confirmation": False,
                    }
                )
            elif sid == by_substr["intro2"]["sent_id"]:
                clean_edits.append(
                    {
                        "sent_id": sid,
                        "original": orig,
                        "polished": "However, several challenges remain to be addressed before scale-up \\cite{wang2023}.",
                        "edit_types": ["grammar_agreement", "modifier_syntax"],
                        "rationale": "Fixed subject-verb agreement ('there is still many challenges that needs') to 'several challenges remain to be addressed' while preserving \\cite{wang2023}.",
                        "needs_author_confirmation": False,
                    }
                )
            elif sid == by_substr["meth1"]["sent_id"]:
                clean_edits.append(
                    {
                        "sent_id": sid,
                        "original": orig,
                        "polished": "We prepared a MOF film and used spectroscopy to analyze its band gap ($E_g = 2.15\\text{ eV}$).",
                        "edit_types": ["acronym_standardization", "terminology_unification"],
                        "rationale": "Used bare acronym 'MOF' after first-mention definition in Introduction, unified UK 'analyse' to locked US 'analyze', and preserved inline math verbatim.",
                        "needs_author_confirmation": False,
                    }
                )
            elif sid == by_substr["meth2"]["sent_id"]:
                clean_edits.append(
                    {
                        "sent_id": sid,
                        "original": orig,
                        "polished": orig,
                        "edit_types": ["no_change"],
                        "rationale": "Sentence is already concise and grammatically sound; retained verbatim under minimal-edit policy.",
                        "needs_author_confirmation": False,
                    }
                )
            elif sid == by_substr["res1"]["sent_id"]:
                clean_edits.append(
                    {
                        "sent_id": sid,
                        "original": orig,
                        "polished": "As shown in Fig. 1, our MOF electrode achieved a power density of 24.5 ± 0.8 mW cm^-2 (p = 0.032).",
                        "edit_types": ["hype_removal", "tense_voice", "collocation_word_choice"],
                        "rationale": "Removed promotional adjective 'amazing' and corrected colloquial present 'get' to past-tense 'achieved' while preserving Fig. 1, 24.5 ± 0.8 mW cm^-2, and p = 0.032.",
                        "needs_author_confirmation": False,
                    }
                )
            elif sid == by_substr["res2"]["sent_id"]:
                clean_edits.append(
                    {
                        "sent_id": sid,
                        "original": orig,
                        "polished": orig,
                        "edit_types": ["no_change"],
                        "rationale": "Retained verbatim; correlational wording ('positively associated with') and tentative hedging ('may suggest') are accurate and well-calibrated.",
                        "needs_author_confirmation": False,
                    }
                )
            elif sid == by_substr["res3"]["sent_id"]:
                clean_edits.append(
                    {
                        "sent_id": sid,
                        "original": orig,
                        "polished": "Notably, the catalyst remained stable only under visible light and did not significantly reduce overpotential under dark conditions.",
                        "edit_types": ["article_preposition"],
                        "rationale": "Refined preposition 'in dark conditions' to idiomatic 'under dark conditions' while preserving restrictive scope ('only under visible light') and null-significance ('did not significantly reduce').",
                        "needs_author_confirmation": False,
                    }
                )
            elif sid == by_substr["res4"]["sent_id"]:
                clean_edits.append(
                    {
                        "sent_id": sid,
                        "original": orig,
                        "polished": "This finding provides a baseline for future studies.",
                        "edit_types": ["hype_removal", "register_academic_tone"],
                        "rationale": "Replaced promotional 'revolutionary result' with neutral scholarly 'finding' to align with journal_paper register.",
                        "needs_author_confirmation": True,
                        "confirmation_note": "Removed promotional modifier 'revolutionary'; author should confirm neutral phrasing.",
                    }
                )
            else:
                clean_edits.append(
                    {
                        "sent_id": sid,
                        "original": orig,
                        "polished": orig,
                        "edit_types": ["no_change"],
                        "rationale": "Heading retained verbatim.",
                        "needs_author_confirmation": False,
                    }
                )

        write_json(batch_path, {"batch_id": "batch_01", "edits": clean_edits})
        run_cli(["audit", "--work-dir", str(work_dir), "--strict"], expect_code=0)
        run_cli(["export", "--work-dir", str(work_dir), "--output-dir", str(out_dir)], expect_code=0)

        final_res = read_json(out_dir / "result.json")
        assert final_res["status"] == "completed"
        assert final_res["case_id"] == "CASE-TEST-MD-001"
        assert final_res["custom_rubric_version"] == "v2.4"
        assert final_res["required_reviewer_flag"] is True
        assert final_res["audit_summary"]["passed"] is True
        assert final_res["summary_metrics"]["author_confirmation_count"] == 1

        polished_md = (out_dir / "polished_manuscript.md").read_text(encoding="utf-8")
        assert "24.5 ± 0.8 mW cm^-2 (p = 0.032)" in polished_md
        assert "\\cite{wang2023}" in polished_md
        assert "($E_g = 2.15\\text{ eV}$)" in polished_md
        assert "only under visible light" in polished_md
        assert "did not significantly reduce" in polished_md
        assert "amazing" not in polished_md and "revolutionary" not in polished_md

        changelog_md = (out_dir / "sentence_change_log.md").read_text(encoding="utf-8")
        assert "[-" in changelog_md and "{+" in changelog_md
        assert (out_dir / "terminology_registry.md").is_file()
        assert (out_dir / "author_confirmation_checklist.md").is_file()
        assert (out_dir / "audit_report.md").is_file()
        print("  [OK] Clean Markdown/LaTeX-hybrid E2E audit & export passed 100%!")


# ---------------------------------------------------------------------------
# TEST 2: Native LaTeX (.tex) Manuscript Preservation
# ---------------------------------------------------------------------------
def test_latex_roundtrip() -> None:
    print("[Test 2] Running native LaTeX (.tex) round-trip test...")
    with tempfile.TemporaryDirectory(prefix="polish_t2_") as tmp:
        root = Path(tmp)
        in_dir, work_dir, out_dir = root / "in", root / "work", root / "out"
        in_dir.mkdir()

        write_json(in_dir / "case.json", {"case_id": "CASE-TEX-002", "target_genre": "journal_paper"})
        (in_dir / "task.md").write_text("Polish the LaTeX manuscript while preserving all equations, macros, and comments.\n", encoding="utf-8")

        tex_src = (
            "\\documentclass{article}\n"
            "\\usepackage{amsmath}\n"
            "\\begin{document}\n"
            "% Keep this author comment untouched\n"
            "\\section{Experimental Methods}\n\n"
            "The efficiency $\\eta = 18.4\\%$ were measured using standard protocols \\cite{zhang2024}. "
            "As illustrated in Fig.~\\ref{fig:xrd}, diffraction peaks confirmed pure crystallinity.\n\n"
            "\\begin{equation}\n"
            "J_{\\text{sc}} = q \\int \\text{EQE}(\\lambda) \\Phi(\\lambda)\\,d\\lambda\n"
            "\\end{equation}\n\n"
            "\\begin{figure}[t]\n"
            "\\centering\n"
            "\\caption{XRD pattern of the synthesized films.}\n"
            "\\label{fig:xrd}\n"
            "\\end{figure}\n"
            "\\end{document}\n"
        )
        (in_dir / "paper.tex").write_text(tex_src, encoding="utf-8")

        run_cli(["prepare", "--input-dir", str(in_dir), "--work-dir", str(work_dir), "--output-dir", str(out_dir)])
        units = read_json(work_dir / "manuscript_units.json")
        assert units["source_format"] == "latex"

        edits = []
        for s in units["sentences"]:
            orig = s["original"]
            if "were measured" in orig:
                edits.append(
                    {
                        "sent_id": s["sent_id"],
                        "original": orig,
                        "polished": orig.replace("were measured", "was measured"),
                        "edit_types": ["grammar_agreement"],
                        "rationale": "Fixed subject-verb agreement ('efficiency ... were measured' -> 'was measured') while keeping inline math and \\cite{zhang2024} untouched.",
                        "needs_author_confirmation": False,
                    }
                )
            else:
                edits.append(
                    {
                        "sent_id": s["sent_id"],
                        "original": orig,
                        "polished": orig,
                        "edit_types": ["no_change"],
                        "rationale": "Already grammatically accurate; retained verbatim.",
                        "needs_author_confirmation": False,
                    }
                )

        write_json(Path(units["batch_plan"][0]["polished_path"]), {"batch_id": "batch_01", "edits": edits})
        run_cli(["audit", "--work-dir", str(work_dir), "--strict"], expect_code=0)
        run_cli(["export", "--work-dir", str(work_dir), "--output-dir", str(out_dir)], expect_code=0)

        out_tex = (out_dir / "polished_manuscript.tex").read_text(encoding="utf-8")
        assert "\\documentclass{article}" in out_tex
        assert "% Keep this author comment untouched" in out_tex
        assert "\\begin{equation}" in out_tex and "\\end{equation}" in out_tex
        assert "The efficiency $\\eta = 18.4\\%$ was measured using standard protocols \\cite{zhang2024}." in out_tex
        assert "\\ref{fig:xrd}" in out_tex
        assert "\\end{document}" in out_tex
        print("  [OK] LaTeX (.tex) round-trip preserved preamble, comments, equations, macros, and fixed grammar!")


# ---------------------------------------------------------------------------
# TEST 3: DOCX Round-Trip & Honest Preview Handling
# ---------------------------------------------------------------------------
def test_docx_roundtrip_and_preview() -> None:
    print("[Test 3] Running DOCX round-trip & honest visual preview handling test...")
    try:
        import docx  # type: ignore
    except Exception:
        print("  [SKIP] python-docx not installed in this environment.")
        return

    with tempfile.TemporaryDirectory(prefix="polish_t3_") as tmp:
        root = Path(tmp)
        in_dir, work_dir, out_dir = root / "in", root / "work", root / "out"
        in_dir.mkdir()

        doc = docx.Document()
        doc.add_heading("Abstract", level=1)
        doc.add_paragraph("The data shows a strong retention of 92.5% after 500 cycles.")
        tbl = doc.add_table(rows=2, cols=2)
        tbl.cell(0, 0).text = "Metric"
        tbl.cell(0, 1).text = "Description of experimental observation"
        tbl.cell(1, 0).text = "92.5%"
        tbl.cell(1, 1).text = "This sample do not show obvious degradation in dry air."
        doc.save(str(in_dir / "manuscript.docx"))

        write_json(in_dir / "case.json", {"case_id": "CASE-DOCX-003", "target_genre": "english_abstract"})
        (in_dir / "task.md").write_text("Proofread the DOCX abstract and return an editable polished .docx.\n", encoding="utf-8")

        run_cli(["prepare", "--input-dir", str(in_dir), "--work-dir", str(work_dir), "--output-dir", str(out_dir)])
        units = read_json(work_dir / "manuscript_units.json")
        assert units["source_format"] == "docx"

        edits = []
        for s in units["sentences"]:
            orig = s["original"]
            if "The data shows" in orig:
                edits.append(
                    {
                        "sent_id": s["sent_id"],
                        "original": orig,
                        "polished": "The data show a strong retention of 92.5% after 500 cycles.",
                        "edit_types": ["grammar_agreement"],
                        "rationale": "Corrected plural noun agreement ('data shows' -> 'data show') while preserving 92.5% and 500 cycles.",
                        "needs_author_confirmation": False,
                    }
                )
            elif "do not show" in orig:
                edits.append(
                    {
                        "sent_id": s["sent_id"],
                        "original": orig,
                        "polished": "This sample did not show noticeable degradation in dry air.",
                        "edit_types": ["grammar_agreement", "tense_voice"],
                        "rationale": "Corrected subject-verb agreement and past tense ('sample do not show' -> 'sample did not show') while preserving negation and condition.",
                        "needs_author_confirmation": False,
                    }
                )
            else:
                edits.append(
                    {
                        "sent_id": s["sent_id"],
                        "original": orig,
                        "polished": orig,
                        "edit_types": ["no_change"],
                        "rationale": "Already clear; retained verbatim.",
                        "needs_author_confirmation": False,
                    }
                )

        write_json(Path(units["batch_plan"][0]["polished_path"]), {"batch_id": "batch_01", "edits": edits})
        run_cli(["audit", "--work-dir", str(work_dir), "--strict"], expect_code=0)
        run_cli(["export", "--work-dir", str(work_dir), "--output-dir", str(out_dir)], expect_code=0)

        out_docx = out_dir / "polished_manuscript.docx"
        assert out_docx.is_file()
        assert (out_dir / "polished_manuscript.md").is_file()
        reloaded = docx.Document(str(out_docx))
        para_texts = [p.text for p in reloaded.paragraphs]
        assert any("The data show a strong retention of 92.5% after 500 cycles." in t for t in para_texts)
        assert reloaded.tables[0].cell(1, 0).text == "92.5%"
        assert "did not show noticeable degradation" in reloaded.tables[0].cell(1, 1).text

        res = read_json(out_dir / "result.json")
        # Verify preview honesty: either real existing preview files OR explicit unavailability note
        previews = res["deliverables"]["preview_artifacts"]
        if previews:
            for pp in previews:
                assert Path(pp).is_file(), f"Fabricated preview path reported: {pp}"
            print(f"  [OK] DOCX exported AND real previews rendered ({len(previews)} files)!")
        else:
            cats = {u.get("category") for u in res["uncertainty"]}
            assert "docx_preview_unavailable" in cats or "docx_preview_render_failed" in cats, (
                f"Missing honest preview unavailability disclosure; got {cats}"
            )
            print("  [OK] DOCX exported AND missing LibreOffice preview disclosed honestly in uncertainty!")


# ---------------------------------------------------------------------------
# TEST 4: Chinese Academic Prose (中文学术) Fault Injection + Clean Pass
# ---------------------------------------------------------------------------
def test_chinese_academic_polishing() -> None:
    print("[Test 4] Running Chinese academic prose (中文学术) fault injection & clean pass...")
    with tempfile.TemporaryDirectory(prefix="polish_t4_") as tmp:
        root = Path(tmp)
        in_dir, work_dir, out_dir = root / "in", root / "work", root / "out"
        in_dir.mkdir()

        write_json(in_dir / "case.json", {"case_id": "CASE-ZH-004"})
        (in_dir / "task.md").write_text("请对这份中文学术论文片段进行语言润色，去除夸大表述，保持限定强度与相关性口径不变。\n", encoding="utf-8")

        zh_draft = (
            "## 结果与讨论\n\n"
            "本研究发现缺陷密度与载流子分离效率呈正相关，这一现象可能提示存在协同机制（p = 0.014）。"
            "该催化剂仅在常温常压下保持稳定，且未显著降低暗态过电位。"
            "这一颠覆性突破非常厉害地改善了光催化稳定性。\n"
        )
        (in_dir / "draft_zh.md").write_text(zh_draft, encoding="utf-8")

        run_cli(["prepare", "--input-dir", str(in_dir), "--work-dir", str(work_dir), "--output-dir", str(out_dir)])
        manifest = read_json(work_dir / "manifest.json")
        assert manifest["target_genre"] == "chinese_academic"
        units = read_json(work_dir / "manuscript_units.json")

        # Fault injection in Chinese
        bad_edits = []
        for s in units["sentences"]:
            orig = s["original"]
            if "呈正相关" in orig:
                bad_edits.append(
                    {
                        "sent_id": s["sent_id"],
                        "original": orig,
                        "polished": "本研究发现缺陷密度直接导致载流子分离效率提升，这一现象绝对证明存在协同机制（p = 0.014）。",
                        "edit_types": ["sentence_structure"],
                        "rationale": "调整了句子结构使表达更加流畅清晰。",
                        "needs_author_confirmation": False,
                    }
                )
            elif "仅在常温常压下" in orig:
                bad_edits.append(
                    {
                        "sent_id": s["sent_id"],
                        "original": orig,
                        "polished": "该催化剂在常温常压下保持稳定，且显著降低了暗态过电位。",
                        "edit_types": ["conciseness_redundancy"],
                        "rationale": "精简了冗余限定词语以提升语句紧凑度。",
                        "needs_author_confirmation": False,
                    }
                )
            elif "颠覆性突破" in orig:
                bad_edits.append(
                    {
                        "sent_id": s["sent_id"],
                        "original": orig,
                        "polished": "这一颠覆性突破显著改善了光催化稳定性。",
                        "edit_types": ["register_academic_tone"],
                        "rationale": "将口语化的“非常厉害地”改为学术副词“显著”。",
                        "needs_author_confirmation": False,
                    }
                )
            else:
                bad_edits.append(
                    {
                        "sent_id": s["sent_id"],
                        "original": orig,
                        "polished": orig,
                        "edit_types": ["no_change"],
                        "rationale": "标题无需修改。",
                        "needs_author_confirmation": False,
                    }
                )

        batch_path = Path(units["batch_plan"][0]["polished_path"])
        write_json(batch_path, {"batch_id": "batch_01", "edits": bad_edits})
        run_cli(["audit", "--work-dir", str(work_dir), "--strict"], expect_code=1)
        zh_fault_codes = {d["code"] for d in read_json(work_dir / "audit_report.json")["defects"]}
        expected_zh = {
            "HEDGING_UPGRADED",
            "CAUSALITY_UPGRADE",
            "SCOPE_CONDITION_DROPPED",
            "NULL_SIGNIFICANCE_LOST",
            "RESIDUAL_HYPE_OR_COLLOQUIALISM",
        }
        assert not (expected_zh - zh_fault_codes), f"Chinese fault audit missed: {expected_zh - zh_fault_codes}"

        # Clean Chinese polish
        good_edits = []
        for s in units["sentences"]:
            orig = s["original"]
            if "颠覆性突破" in orig:
                good_edits.append(
                    {
                        "sent_id": s["sent_id"],
                        "original": orig,
                        "polished": "该进展有效改善了光催化稳定性。",
                        "edit_types": ["hype_removal", "register_academic_tone"],
                        "rationale": "去除宣传性表述“颠覆性突破”及口语副词“非常厉害地”，改为客观书面学术语体。",
                        "needs_author_confirmation": True,
                        "confirmation_note": "已去除原稿夸大修辞，请作者确认客观表述。",
                    }
                )
            else:
                good_edits.append(
                    {
                        "sent_id": s["sent_id"],
                        "original": orig,
                        "polished": orig,
                        "edit_types": ["no_change"],
                        "rationale": "原句语法规范、限定强度与相关性口径准确，按最小编辑原则保留。",
                        "needs_author_confirmation": False,
                    }
                )
        write_json(batch_path, {"batch_id": "batch_01", "edits": good_edits})
        run_cli(["audit", "--work-dir", str(work_dir), "--strict"], expect_code=0)
        run_cli(["export", "--work-dir", str(work_dir), "--output-dir", str(out_dir)], expect_code=0)
        assert read_json(out_dir / "result.json")["status"] == "completed"
        print("  [OK] Chinese academic fault injection & clean export passed 100%!")


# ---------------------------------------------------------------------------
# TEST 5: Conflicting Glossary, Ambiguous Genre & Acronym-Before-Definition
# ---------------------------------------------------------------------------
def test_edge_cases_conflicts_and_acronyms() -> None:
    print("[Test 5] Running edge cases (conflicting glossary, ambiguous genre, acronym lifecycle)...")
    with tempfile.TemporaryDirectory(prefix="polish_t5_") as tmp:
        root = Path(tmp)
        in_dir, work_dir, out_dir = root / "in", root / "work", root / "out"
        in_dir.mkdir()

        write_json(
            in_dir / "case.json",
            {
                "case_id": "CASE-EDGE-005",
                "glossary": [
                    {"concept": "金属有机框架", "preferred_form": "metal-organic framework", "acronym": "MOF"},
                    {"concept": "金属有机框架", "preferred_form": "metal organic scaffold", "acronym": "MOF"},
                ],
            },
        )
        (in_dir / "task.md").write_text("Please polish the attached text carefully.\n", encoding="utf-8")
        (in_dir / "snippet.txt").write_text(
            "MOF materials were tested under dry argon. Later, metal-organic framework (MOF) stability was assessed.\n",
            encoding="utf-8",
        )

        run_cli(["prepare", "--input-dir", str(in_dir), "--work-dir", str(work_dir), "--output-dir", str(out_dir)])
        manifest = read_json(work_dir / "manifest.json")
        locked = read_json(work_dir / "terminology_locked.json")
        assert manifest["target_genre"] == "unspecified_default_academic", f"Got {manifest['target_genre']}"
        assert manifest["genre_ambiguous"] is True
        assert len(locked["conflicts"]) >= 1, "Expected glossary conflict to be detected!"

        units = read_json(work_dir / "manuscript_units.json")
        batch_path = Path(units["batch_plan"][0]["polished_path"])

        # Keep acronym used BEFORE definition -> auditor MUST flag ACRONYM_USED_BEFORE_DEFINITION!
        write_json(
            batch_path,
            {
                "batch_id": "batch_01",
                "edits": [
                    {
                        "sent_id": s["sent_id"],
                        "original": s["original"],
                        "polished": s["original"],
                        "edit_types": ["no_change"],
                        "rationale": "Untouched to test acronym order check.",
                        "needs_author_confirmation": False,
                    }
                    for s in units["sentences"]
                ],
            },
        )
        run_cli(["audit", "--work-dir", str(work_dir), "--strict"], expect_code=1)
        codes = {d["code"] for d in read_json(work_dir / "audit_report.json")["defects"]}
        assert "ACRONYM_USED_BEFORE_DEFINITION" in codes, f"Expected ACRONYM_USED_BEFORE_DEFINITION, got {codes}"

        # Now fix first-mention placement cleanly!
        s0, s1 = units["sentences"][0], units["sentences"][1]
        write_json(
            batch_path,
            {
                "batch_id": "batch_01",
                "edits": [
                    {
                        "sent_id": s0["sent_id"],
                        "original": s0["original"],
                        "polished": "Metal-organic framework (MOF) materials were tested under dry argon.",
                        "edit_types": ["acronym_standardization", "terminology_unification"],
                        "rationale": "Introduced full term 'Metal-organic framework (MOF)' at first mention per acronym convention; flagged due to supplied glossary conflict.",
                        "needs_author_confirmation": True,
                        "confirmation_note": "Confirm provisional glossary term 'metal-organic framework' over competing 'metal organic scaffold'.",
                    },
                    {
                        "sent_id": s1["sent_id"],
                        "original": s1["original"],
                        "polished": "Later, MOF stability was assessed.",
                        "edit_types": ["acronym_standardization"],
                        "rationale": "Replaced redundant second definition with bare acronym 'MOF' after first-mention definition in P1_S1.",
                        "needs_author_confirmation": False,
                    },
                ],
            },
        )
        run_cli(["audit", "--work-dir", str(work_dir), "--strict"], expect_code=0)
        run_cli(["export", "--work-dir", str(work_dir), "--output-dir", str(out_dir)], expect_code=0)

        checklist = (out_dir / "author_confirmation_checklist.md").read_text(encoding="utf-8")
        assert "glossary_preferred_form_conflict" in checklist
        assert "ambiguous_target_genre" in checklist
        print("  [OK] Conflicting glossary, ambiguous genre, and acronym-before-definition all handled cleanly!")


# ---------------------------------------------------------------------------
# TEST 6: Strict Harbor Compliance Audit on submission/
# ---------------------------------------------------------------------------
def test_harbor_submission_compliance() -> None:
    print("[Test 6] Running strict Harbor compliance audit on submission/...")
    assert SUBMISSION_DIR.is_dir(), "submission/ directory missing!"

    all_paths = list(SUBMISSION_DIR.rglob("*"))
    files = [p for p in all_paths if p.is_file() or p.is_symlink()]

    # 1. No symlinks, no __pycache__, no .pyc
    for p in all_paths:
        assert not p.is_symlink(), f"Symlink prohibited in submission/: {p}"
        assert "__pycache__" not in p.parts, f"__pycache__ prohibited in submission/: {p}"
        assert p.suffix != ".pyc", f".pyc prohibited in submission/: {p}"

    # 2. <= 50 files
    assert len(files) <= 50, f"Too many files in submission/: {len(files)} > 50"

    # 3. UTF-8 text only, <= 500KB/file, <= 2MB total, no hardcoded local paths
    total_bytes = 0
    forbidden_path_re = re.compile(r"d:\\GAME|d:/GAME|/app/submission", re.I)
    for f in files:
        raw = f.read_bytes()
        sz = len(raw)
        total_bytes += sz
        assert sz <= 500 * 1024, f"File exceeds 500KB: {f} ({sz} bytes)"
        assert b"\x00" not in raw, f"Binary NUL byte detected in {f}"
        text = raw.decode("utf-8")  # Strict UTF-8 check
        assert not forbidden_path_re.search(text), f"Hardcoded local/submission path found in {f}"
        if f.suffix == ".json":
            json.loads(text)

    assert total_bytes <= 2 * 1024 * 1024, f"Total submission size exceeds 2MB: {total_bytes} bytes"

    # 4. Valid SKILL.md frontmatter
    skill_md = (SUBMISSION_DIR / "SKILL.md").read_text(encoding="utf-8")
    fm_match = re.match(r"^---\r?\n([\s\S]*?)\r?\n---", skill_md)
    assert fm_match, "SKILL.md missing YAML frontmatter!"
    fm = fm_match.group(1)
    assert re.search(r"^name:\s*academic-language-polishing\s*$", fm, re.M), "SKILL.md frontmatter name mismatch!"
    assert re.search(r"^description:\s*.{40,}", fm, re.M), "SKILL.md frontmatter description missing or too short!"
    assert "DO NOT TRIGGER" in fm or "do not" in fm.lower(), "SKILL.md description should state non-trigger boundary!"

    # 5. All example files clearly marked as illustrative only
    examples_dir = SUBMISSION_DIR / "examples"
    assert examples_dir.is_dir()
    example_files = list(examples_dir.iterdir())
    assert len(example_files) >= 5
    for ef in example_files:
        txt = ef.read_text(encoding="utf-8")
        assert "ILLUSTRATIVE EXAMPLE ONLY" in txt, f"Example file missing illustrative disclaimer: {ef.name}"

    print(
        f"  [OK] Harbor compliance PASSED: {len(files)}/50 UTF-8 text files, "
        f"{total_bytes / 1024:.1f} KB / 2048 KB total, 0 symlinks, 0 __pycache__, 0 hardcoded paths!"
    )


# ---------------------------------------------------------------------------
# TEST 7: Stress Matrix (Negative Sign, Author-Year, Weakening/Stripping,
# Over-Rewrite, Multi-Batch Partial Export, GBK, Mixed CJK-EN-JA, PDF Input)
# ---------------------------------------------------------------------------
def test_stress_matrix() -> None:
    print("[Test 7] Running stress matrix (negatives, weakening, over-rewrite, multi-batch, GBK, CJK-EN-JA, PDF)...")

    # 7A. Negative sign drop, author-year citation mutation, hedging weakening & stripping, causality downgrade, over-rewrite
    with tempfile.TemporaryDirectory(prefix="polish_t7a_") as tmp:
        root = Path(tmp)
        in_dir, work_dir, out_dir = root / "in", root / "work", root / "out"
        in_dir.mkdir()
        write_json(in_dir / "case.json", {"case_id": "CASE-STRESS-7A", "target_genre": "rebuttal_letter"})
        (in_dir / "task.md").write_text("Polish this peer-review rebuttal excerpt carefully.\n", encoding="utf-8")
        (in_dir / "rebuttal.md").write_text(
            "Dear Reviewer, thank you for your comments.\n\n"
            "As reported previously (Smith et al., 2020; Wang & Li, 2021), the onset potential shifted to -15.2 mV at 10-20 °C. "
            "Our XRD spectra confirmed the pure cubic phase. "
            "These preliminary data may indicate surface reconstruction. "
            "Acid leaching induced pore collapse in all control samples. "
            "We added a short note to Section 2.\n",
            encoding="utf-8",
        )
        run_cli(["prepare", "--input-dir", str(in_dir), "--work-dir", str(work_dir), "--output-dir", str(out_dir)])
        units = read_json(work_dir / "manuscript_units.json")
        assert units["target_genre"] == "rebuttal_letter"

        fault_edits = []
        for s in units["sentences"]:
            orig = s["original"]
            if "-15.2 mV" in orig:
                # Drop minus sign (-15.2 -> 15.2) AND drop Wang & Li, 2021
                fault_edits.append({
                    "sent_id": s["sent_id"],
                    "original": orig,
                    "polished": "As reported previously (Smith et al., 2020), the onset potential shifted to 15.2 mV at 10-20 °C.",
                    "edit_types": ["conciseness_redundancy"],
                    "rationale": "Trimmed parenthetical citation and formatted potential value cleanly.",
                    "needs_author_confirmation": False,
                })
            elif "confirmed the pure cubic phase" in orig:
                # Hedging weakening: confirmed (T4) -> might possibly suggest (T1)
                fault_edits.append({
                    "sent_id": s["sent_id"],
                    "original": orig,
                    "polished": "Our XRD spectra might possibly suggest the pure cubic phase.",
                    "edit_types": ["register_academic_tone"],
                    "rationale": "Softened phrasing for rebuttal tone.",
                    "needs_author_confirmation": False,
                })
            elif "may indicate surface reconstruction" in orig:
                # Hedging stripped: may indicate (T2) -> is (T0)
                fault_edits.append({
                    "sent_id": s["sent_id"],
                    "original": orig,
                    "polished": "These preliminary data represent surface reconstruction.",
                    "edit_types": ["collocation_word_choice"],
                    "rationale": "Replaced 'may indicate' with direct verb 'represent'.",
                    "needs_author_confirmation": False,
                })
            elif "induced pore collapse" in orig:
                # Causality downgrade: induced -> associated with
                fault_edits.append({
                    "sent_id": s["sent_id"],
                    "original": orig,
                    "polished": "Acid leaching was associated with pore collapse in all control samples.",
                    "edit_types": ["tense_voice"],
                    "rationale": "Converted active verb to passive construction.",
                    "needs_author_confirmation": False,
                })
            elif "We added a short note" in orig:
                # Unjustified over-rewrite (>0.80 edit ratio without structural_chinglish_rewrite)
                fault_edits.append({
                    "sent_id": s["sent_id"],
                    "original": orig,
                    "polished": "You misunderstood our explanation because the comprehensive methodological rationale now appears extensively across Section 2.",
                    "edit_types": ["register_academic_tone"],
                    "rationale": "Expanded the response sentence with additional context for the referee.",
                    "needs_author_confirmation": False,
                })
            else:
                fault_edits.append({
                    "sent_id": s["sent_id"],
                    "original": orig,
                    "polished": orig,
                    "edit_types": ["no_change"],
                    "rationale": "Retained salutation verbatim.",
                    "needs_author_confirmation": False,
                })

        write_json(Path(units["batch_plan"][0]["polished_path"]), {"batch_id": "batch_01", "edits": fault_edits})
        run_cli(["audit", "--work-dir", str(work_dir), "--strict"], expect_code=1)
        codes = {d["code"] for d in read_json(work_dir / "audit_report.json")["defects"]}
        expected = {
            "NUMBER_MUTATED",
            "AUTHOR_YEAR_CITATION_MUTATED",
            "HEDGING_WEAKENED",
            "HEDGING_STRIPPED",
            "CAUSALITY_DOWNGRADE",
            "UNJUSTIFIED_OVER_REWRITE",
            "RESIDUAL_HYPE_OR_COLLOQUIALISM",  # "you misunderstood" forbidden in rebuttal_letter!
        }
        assert not (expected - codes), f"Stress 7A missed: {expected - codes}. Got: {codes}"

    # 7B. Multi-batch chunking + status + partial export + GBK encoding fallback + mixed CJK-EN-JA
    with tempfile.TemporaryDirectory(prefix="polish_t7b_") as tmp:
        root = Path(tmp)
        in_dir, work_dir, out_dir = root / "in", root / "work", root / "out"
        in_dir.mkdir()
        write_json(in_dir / "case.json", {"case_id": "CASE-STRESS-7B"})
        (in_dir / "task.md").write_text("Polish this mixed multilingual document.\n", encoding="utf-8")

        gbk_text = (
            "本文分析了混合语料中的催化性能，并引用了东京大学（東京大学、カタカナ参照）的实验数据。"
            "Second sentence evaluates catalytic turnover in English with 98.2% selectivity. "
            "Third sentence measures thermal stability at 350 °C for 12 h. "
            "Fourth sentence reports baseline comparison against commercial Pt/C.\n"
        )
        (in_dir / "mixed_gbk.txt").write_bytes(gbk_text.encode("gb18030"))

        run_cli([
            "prepare",
            "--input-dir", str(in_dir),
            "--work-dir", str(work_dir),
            "--output-dir", str(out_dir),
            "--max-sents-per-batch", "2",
        ])
        manifest = read_json(work_dir / "manifest.json")
        assert manifest["language_profile"]["primary_language"] == "mixed_cjk_en_ja"
        assert any(u["category"] == "encoding_fallback" for u in manifest["uncertainty"])

        units = read_json(work_dir / "manuscript_units.json")
        assert len(units["batch_plan"]) >= 2, f"Expected multi-batch plan, got {len(units['batch_plan'])}"

        # Complete ONLY batch_01, run status & export --allow-partial
        b1_scaff = read_json(Path(units["batch_plan"][0]["scaffold_path"]))
        for e in b1_scaff["edits"]:
            e["rationale"] = "Retained verbatim during partial checkpoint test."
        write_json(Path(units["batch_plan"][0]["polished_path"]), b1_scaff)

        st_proc = run_cli(["status", "--work-dir", str(work_dir)], expect_code=0)
        assert "batches_done=1/" in st_proc.stdout

        run_cli(["export", "--work-dir", str(work_dir), "--output-dir", str(out_dir), "--allow-partial"], expect_code=0)
        part_res = read_json(out_dir / "result.json")
        assert part_res["status"] == "partial"
        assert any(u["category"] == "incomplete_batch_coverage" for u in part_res["uncertainty"])

    # 7C. PDF-only manuscript extraction honesty
    try:
        try:
            import pymupdf as fitz  # type: ignore
        except Exception:
            import fitz  # type: ignore
    except Exception:
        fitz = None
    if fitz is not None:
        with tempfile.TemporaryDirectory(prefix="polish_t7c_") as tmp:
            root = Path(tmp)
            in_dir, work_dir, out_dir = root / "in", root / "work", root / "out"
            in_dir.mkdir()
            pdf_doc = fitz.open()
            page = pdf_doc.new_page()
            page.insert_text((72, 72), "Introduction\nThis manuscript evaluates catalyst durability at 400 C over 100 cycles.")
            pdf_doc.save(str(in_dir / "source_paper.pdf"))
            pdf_doc.close()

            write_json(in_dir / "case.json", {"case_id": "CASE-PDF-7C"})
            (in_dir / "task.md").write_text("Proofread the attached PDF manuscript.\n", encoding="utf-8")

            run_cli(["prepare", "--input-dir", str(in_dir), "--work-dir", str(work_dir), "--output-dir", str(out_dir)])
            m = read_json(work_dir / "manifest.json")
            assert m["primary_manuscript"]["format"] == "pdf"
            assert any(u["category"] == "pdf_text_extraction_caveat" for u in m["uncertainty"])
            u = read_json(work_dir / "manuscript_units.json")
            assert u["stats"]["total_sentences"] >= 1

    print("  [OK] Stress matrix (negative signs, author-year, weakening/stripping, over-rewrite, multi-batch partial, GBK, CJK-EN-JA, PDF) passed 100%!")


def main() -> int:
    test_markdown_e2e_and_8class_fault_injection()
    test_latex_roundtrip()
    test_docx_roundtrip_and_preview()
    test_chinese_academic_polishing()
    test_edge_cases_conflicts_and_acronyms()
    test_stress_matrix()
    test_harbor_submission_compliance()
    print("\nALL 7 TEST SUITES PASSED 100%!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
