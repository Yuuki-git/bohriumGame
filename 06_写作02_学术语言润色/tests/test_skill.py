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

    # 1. No symlinks, no __pycache__, no .pyc anywhere under challenge root or submission/
    for p in list(CHALLENGE_ROOT.rglob("*")):
        assert not p.is_symlink(), f"Symlink prohibited: {p}"
        assert "__pycache__" not in p.parts, f"__pycache__ prohibited: {p}"
        assert p.suffix != ".pyc", f".pyc prohibited: {p}"

    # 2. Exact 24 files in submission/ and no GITHUB_URL.txt
    assert len(files) == 24, f"Expected exact 24 files in submission/, got {len(files)}: {[f.name for f in files]}"
    assert not (SUBMISSION_DIR / "GITHUB_URL.txt").exists(), "GITHUB_URL.txt must NOT exist in submission/!"

    # 3. Allowlisted extensions ONLY, UTF-8 text only, <= 500KB/file, <= 2MB total, no hardcoded local paths
    allowed_exts = {".md", ".py", ".json", ".txt", ".yaml", ".yml", ".bib", ".tex", ".csv"}
    total_bytes = 0
    forbidden_path_re = re.compile(r"d:\\GAME|d:/GAME|/app/submission", re.I)
    for f in files:
        assert f.suffix.lower() in allowed_exts, f"Disallowed file extension in submission/: {f} ({f.suffix})"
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

    # 4. Valid SKILL.md frontmatter + normalized sections + 9-10.5 KB size + bytecode-free commands
    skill_path = SUBMISSION_DIR / "SKILL.md"
    skill_bytes = skill_path.read_bytes()
    skill_md = skill_bytes.decode("utf-8")
    skill_lines = skill_md.splitlines()
    assert 9 * 1024 <= len(skill_bytes) <= int(10.5 * 1024), (
        f"SKILL.md must be in 9-10.5 KB range (9216-10752 bytes), got {len(skill_bytes)} bytes ({len(skill_bytes)/1024:.2f} KB)"
    )
    fm_match = re.match(r"^---\r?\n([\s\S]*?)\r?\n---", skill_md)
    assert fm_match, "SKILL.md missing YAML frontmatter!"
    fm = fm_match.group(1)
    assert re.search(r"^name:\s*academic-language-polishing\s*$", fm, re.M), "SKILL.md frontmatter name mismatch!"
    desc_m = re.search(r"^description:\s*(.+)$", fm, re.M)
    assert desc_m and len(desc_m.group(1).strip().strip('"\'')) >= 80, (
        "SKILL.md frontmatter description missing or < 80 chars!"
    )
    assert "do not trigger for" in fm.lower(), "SKILL.md description must include 'Do NOT trigger for...' boundary!"
    for req_sec in ("## Workflow", "## Validation", "## Failure Modes & 900s Degradation Order"):
        assert req_sec in skill_md, f"SKILL.md missing required section '{req_sec}'"
    assert "--strict" in skill_md, "SKILL.md must document 'export --strict' zero-leak gate!"
    for line in skill_lines:
        if "polish_workflow.py" in line:
            assert "PYTHONDONTWRITEBYTECODE=1 python3 -B" in line, (
                f"Every Python command in SKILL.md must use 'PYTHONDONTWRITEBYTECODE=1 python3 -B': {line!r}"
            )

    # 5. All example files clearly marked as illustrative only
    examples_dir = SUBMISSION_DIR / "examples"
    assert examples_dir.is_dir()
    example_files = list(examples_dir.iterdir())
    assert len(example_files) >= 5
    for ef in example_files:
        txt = ef.read_text(encoding="utf-8")
        assert "ILLUSTRATIVE EXAMPLE ONLY" in txt, f"Example file missing illustrative disclaimer: {ef.name}"

    print(
        f"  [OK] Harbor compliance PASSED: {len(files)}/24 pure UTF-8 text files, "
        f"{total_bytes / 1024:.1f} KB / 2048 KB total, SKILL.md={len(skill_lines)} lines / {len(skill_bytes)} B ({len(skill_bytes)/1024:.2f} KB), "
        f"0 symlinks, 0 __pycache__, 0 .pyc, 0 GITHUB_URL.txt, 0 hardcoded paths!"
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
            "We added a short explanatory note to Section 2 of the manuscript.\n",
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
            elif "We added a short explanatory note" in orig:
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


# ---------------------------------------------------------------------------
# TEST 8: V3 Sparse apply-edits Workflow + 4-Pillar Audit Summary
# ---------------------------------------------------------------------------
def test_v3_sparse_apply_edits_and_4pillar_audit() -> None:
    print("[Test 8] Running V3 sparse apply-edits workflow & 4-pillar audit report test...")
    with tempfile.TemporaryDirectory(prefix="polish_t8_") as tmp:
        root = Path(tmp)
        in_dir, work_dir, out_dir = root / "in", root / "work", root / "out"
        in_dir.mkdir()

        write_json(in_dir / "case.json", {"case_id": "CASE-V3-SPARSE-008", "target_genre": "journal_paper"})
        (in_dir / "task.md").write_text("Minimally polish this manuscript, editing only defective sentences.\n", encoding="utf-8")
        (in_dir / "draft.md").write_text(
            "## Introduction\n\n"
            "Catalytic water splitting offers a clean pathway for hydrogen production [1]. "
            "The experimental data shows stable performance over 100 h at 25 °C. "
            "Previous reports established clear kinetic benchmarks [2].\n\n"
            "## Results\n\n"
            "Sample A retained 96.4% of its initial current density after 500 cycles. "
            "There is two main mechanisms that contributes to lower overpotential. "
            "Control experiments verified reproducibility across three independent batches.\n",
            encoding="utf-8",
        )

        run_cli([
            "prepare",
            "--input-dir", str(in_dir),
            "--work-dir", str(work_dir),
            "--output-dir", str(out_dir),
            "--max-sents-per-batch", "3",
        ])
        units = read_json(work_dir / "manuscript_units.json")
        sents = units["sentences"]
        total_n = len(sents)
        assert total_n >= 6, f"Expected >= 6 sentences, got {total_n}"
        assert len(units["batch_plan"]) >= 2, "Expected >= 2 batches to exercise multi-batch sparse apply-edits"

        target_1 = next(s for s in sents if "data shows" in s["original"])
        target_2 = next(s for s in sents if "There is two main mechanisms" in s["original"])

        # Supply ONLY 2 modified sent_ids in sparse patch JSON!
        sparse_patch = {
            "edits": [
                {
                    "sent_id": target_1["sent_id"],
                    "polished": "The experimental data show stable performance over 100 h at 25 °C.",
                    "edit_types": ["grammar_agreement"],
                    "rationale": "Corrected plural subject-verb agreement ('data shows' -> 'data show') while preserving 100 h and 25 °C.",
                    "needs_author_confirmation": False,
                },
                {
                    "sent_id": target_2["sent_id"],
                    "polished": "Two main mechanisms contribute to lower overpotential.",
                    "edit_types": ["grammar_agreement", "conciseness_redundancy"],
                    "rationale": "Fixed subject-verb agreement ('There is two ... that contributes' -> 'Two ... contribute') and tightened dummy-there construction.",
                    "needs_author_confirmation": False,
                },
            ]
        }
        patch_path = work_dir / "sparse_patch.json"
        write_json(patch_path, sparse_patch)

        ap_proc = run_cli(["apply-edits", "--work-dir", str(work_dir), "--edits-file", str(patch_path)])
        assert f"patched=2 untouched_no_change={total_n - 2}" in ap_proc.stdout, f"Unexpected apply-edits stdout: {ap_proc.stdout}"

        # Run non-strict V3 audit & verify 0 CRITICAL / 0 ERROR and 4-pillar summary
        run_cli(["audit", "--work-dir", str(work_dir)], expect_code=0)
        aud = read_json(work_dir / "audit_report.json")
        assert aud["passed"] is True
        assert aud["summary"]["critical_count"] == 0 and aud["summary"]["error_count"] == 0
        assert aud["summary"]["covered_sentences"] == total_n
        assert aud["summary"]["modified_sentences"] == 2
        assert aud["summary"]["unchanged_sentences"] == total_n - 2
        for pillar in ("改得对", "说得像", "没改坏", "讲得清"):
            assert pillar in aud["pillar_summary"], f"Missing pillar '{pillar}' in audit_report.json"
            assert aud["pillar_summary"][pillar]["status"] == "PASS"

        aud_md = (work_dir / "audit_report.md").read_text(encoding="utf-8")
        for pillar in ("改得对", "说得像", "没改坏", "讲得清"):
            assert pillar in aud_md, f"Missing pillar '{pillar}' in audit_report.md"

        # Non-blocking export -> status MUST be "completed"
        run_cli(["export", "--work-dir", str(work_dir), "--output-dir", str(out_dir)], expect_code=0)
        res = read_json(out_dir / "result.json")
        assert res["status"] == "completed", f"Expected completed status, got {res['status']}"
        assert res["summary_metrics"]["modified_sentences"] == 2
        assert res["summary_metrics"]["unchanged_sentences"] == total_n - 2

        polished_md = (out_dir / "polished_manuscript.md").read_text(encoding="utf-8")
        assert "The experimental data show stable performance over 100 h at 25 °C." in polished_md
        assert "Two main mechanisms contribute to lower overpotential." in polished_md
        assert "Catalytic water splitting offers a clean pathway for hydrogen production [1]." in polished_md
        assert "Control experiments verified reproducibility across three independent batches." in polished_md

        # Verify subsequent single-batch repair preserves earlier edits on untouched sent_ids
        repair_path = work_dir / "repair_patch.json"
        write_json(repair_path, {"edits": [{
            "sent_id": target_1["sent_id"],
            "polished": "The experimental data show stable performance over 100 h at 25 °C.",
            "edit_types": ["grammar_agreement"],
            "rationale": "Confirmed plural agreement ('data show') while preserving 100 h and 25 °C.",
            "needs_author_confirmation": False,
        }]})
        run_cli(["apply-edits", "--work-dir", str(work_dir), "--edits-file", str(repair_path), "--batch", "batch_01"])
        run_cli(["audit", "--work-dir", str(work_dir)], expect_code=0)
        assert read_json(work_dir / "audit_report.json")["summary"]["modified_sentences"] == 2
        print(f"  [OK] V3 sparse apply-edits (2/{total_n} patched, {total_n - 2} preserved verbatim as no_change) + 4-pillar audit passed!")


# ---------------------------------------------------------------------------
# TEST 9: V3 Output Contract (Flat Description + JSON Schema + --contract-values + Auto-Mirroring + <60KB)
# ---------------------------------------------------------------------------
def test_v3_output_contract_flat_schema_and_mirroring() -> None:
    print("[Test 9] Running V3 output_contract (flat description, JSON Schema, --contract-values, auto-mirroring, <60KB)...")
    scripts_dir = str(SUBMISSION_DIR / "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    from common import find_contract_placeholder_leaks

    # 9A: Flat description output_contract + --contract-values + requested output filename auto-mirroring
    with tempfile.TemporaryDirectory(prefix="polish_t9a_") as tmp:
        root = Path(tmp)
        in_dir, work_dir, out_dir = root / "in", root / "work", root / "out"
        in_dir.mkdir()

        case_flat = {
            "case_id": "CASE-V3-FLAT-009A",
            "target_genre": "journal_paper",
            "output_contract": {
                "polished_text": "润色后的稿件",
                "change_log": "array",
                "custom_note": "string",
                "custom_eval_tag": "v3-tag",
            },
        }
        write_json(in_dir / "case.json", case_flat)
        (in_dir / "task.md").write_text(
            "Polish this research excerpt and save the clean manuscript to /app/output/custom_polished.md "
            "and tabular edits to /app/output/custom_changes.csv.\n",
            encoding="utf-8",
        )
        (in_dir / "draft.md").write_text(
            "## Results\n\n"
            "The film exhibit high transmittance of 91.2% at 550 nm. "
            "All measurements were performed at 298 K.\n",
            encoding="utf-8",
        )

        run_cli(["prepare", "--input-dir", str(in_dir), "--work-dir", str(work_dir), "--output-dir", str(out_dir)])
        units = read_json(work_dir / "manuscript_units.json")
        t_sent = next(s for s in units["sentences"] if "film exhibit" in s["original"])
        write_json(work_dir / "patch.json", {
            "edits": [{
                "sent_id": t_sent["sent_id"],
                "polished": "The film exhibited high transmittance of 91.2% at 550 nm.",
                "edit_types": ["grammar_agreement", "tense_voice"],
                "rationale": "Corrected subject-verb agreement and past tense ('film exhibit' -> 'film exhibited') while preserving 91.2% and 550 nm.",
                "needs_author_confirmation": False,
            }]
        })
        run_cli(["apply-edits", "--work-dir", str(work_dir), "--edits-file", str(work_dir / "patch.json")])
        run_cli(["audit", "--work-dir", str(work_dir)], expect_code=0)

        cv_path = work_dir / "contract_values.json"
        write_json(cv_path, {"custom_note": "All optical metrics (91.2%, 550 nm, 298 K) verified unchanged."})
        run_cli(["export", "--work-dir", str(work_dir), "--output-dir", str(out_dir), "--contract-values", str(cv_path)])

        res_path = out_dir / "result.json"
        res_size = res_path.stat().st_size
        assert res_size < 60 * 1024, f"result.json exceeds 60 KB: {res_size} bytes"
        res = read_json(res_path)

        assert res["status"] == "completed"
        assert res["polished_text"] != "润色后的稿件" and "exhibited high transmittance of 91.2%" in res["polished_text"]
        assert isinstance(res["change_log"], list) and len(res["change_log"]) >= 2
        assert res["custom_note"] == "All optical metrics (91.2%, 550 nm, 298 K) verified unchanged."
        assert res["custom_eval_tag"] == "v3-tag"
        for k, v in res.items():
            assert v is not None, f"Top-level null detected in result.json for key '{k}'"
        leaks = find_contract_placeholder_leaks(case_flat, res)
        assert not leaks, f"Placeholder leaks detected: {leaks}"

        # Verify auto-mirrored requested filenames
        mirrored_md = out_dir / "custom_polished.md"
        mirrored_csv = out_dir / "custom_changes.csv"
        assert mirrored_md.is_file(), "Expected auto-mirrored /app/output/custom_polished.md"
        assert "exhibited high transmittance of 91.2%" in mirrored_md.read_text(encoding="utf-8")
        assert mirrored_csv.is_file(), "Expected auto-mirrored /app/output/custom_changes.csv"
        assert "sent_id,section_path,modified" in mirrored_csv.read_text(encoding="utf-8")

    # 9B: JSON Schema properties + required contract coercion + <60KB stress compaction
    with tempfile.TemporaryDirectory(prefix="polish_t9b_") as tmp:
        root = Path(tmp)
        in_dir, work_dir, out_dir = root / "in", root / "work", root / "out"
        in_dir.mkdir()

        case_schema = {
            "case_id": "CASE-V3-SCHEMA-009B",
            "target_genre": "journal_paper",
            "output_contract": {
                "type": "object",
                "required": [
                    "polished_manuscript",
                    "edits",
                    "audit_passed",
                    "total_modified",
                    "terminology_map",
                    "coerced_array_field",
                    "extra_required_field",
                ],
                "properties": {
                    "polished_manuscript": {"type": "string", "description": "Clean polished manuscript"},
                    "edits": {"type": "array", "items": {"type": "object"}},
                    "audit_passed": {"type": "boolean"},
                    "total_modified": {"type": "integer"},
                    "terminology_map": {"type": "object"},
                    "coerced_array_field": {"type": "array"},
                },
            },
        }
        write_json(in_dir / "case.json", case_schema)
        (in_dir / "task.md").write_text("Polish this long synthetic draft under JSON Schema output contract.\n", encoding="utf-8")

        # Generate a long draft (~80 sentences) to also verify compact < 60 KB result.json!
        long_paras = ["## Experimental Summary\n"]
        long_paras.append("The catalyst show steady activity of 15.6 mA cm^-2 over 48 h.")
        for idx in range(1, 75):
            long_paras.append(
                f"Run {idx} recorded reproducible faradaic efficiency of {85 + (idx % 10)}.{idx % 9}% "
                f"under identical ambient conditions with negligible drift across replicate electrodes."
            )
        (in_dir / "long_draft.md").write_text("\n\n".join(long_paras) + "\n", encoding="utf-8")

        run_cli(["prepare", "--input-dir", str(in_dir), "--work-dir", str(work_dir), "--output-dir", str(out_dir)])
        units = read_json(work_dir / "manuscript_units.json")
        t_sent = next(s for s in units["sentences"] if "catalyst show" in s["original"])
        write_json(work_dir / "patch.json", {
            "edits": [{
                "sent_id": t_sent["sent_id"],
                "polished": "The catalyst showed steady activity of 15.6 mA cm^-2 over 48 h.",
                "edit_types": ["grammar_agreement", "tense_voice"],
                "rationale": "Fixed subject-verb agreement and past tense ('catalyst show' -> 'catalyst showed') while preserving 15.6 mA cm^-2 and 48 h.",
                "needs_author_confirmation": False,
            }]
        })
        run_cli(["apply-edits", "--work-dir", str(work_dir), "--edits-file", str(work_dir / "patch.json")])
        run_cli(["audit", "--work-dir", str(work_dir)], expect_code=0)

        cv_path = work_dir / "cv_schema.json"
        write_json(cv_path, {
            "terminology_map": {"faradaic efficiency": "Faradaic efficiency"},
            "coerced_array_field": "single-entry-coerced-to-array",
            "extra_required_field": "All 75 sentences verified under minimal-edit policy.",
        })
        run_cli(["export", "--work-dir", str(work_dir), "--output-dir", str(out_dir), "--contract-values", str(cv_path), "--strict"])

        res_path = out_dir / "result.json"
        res_size = res_path.stat().st_size
        assert res_size < 60 * 1024, f"Compacted result.json exceeded 60 KB: {res_size} bytes"
        res = read_json(res_path)

        assert res["status"] == "completed"
        assert isinstance(res["polished_manuscript"], str) and "The catalyst showed steady activity" in res["polished_manuscript"]
        assert isinstance(res["edits"], list) and len(res["edits"]) >= 1
        assert res["audit_passed"] is True
        assert isinstance(res["total_modified"], int) and res["total_modified"] == 1
        assert isinstance(res["terminology_map"], dict)
        assert res["coerced_array_field"] == ["single-entry-coerced-to-array"], (
            f"Expected JSON Schema array coercion on --contract-values, got {res['coerced_array_field']!r}"
        )
        assert res["extra_required_field"] == "All 75 sentences verified under minimal-edit policy."
        for k, v in res.items():
            assert v is not None, f"Top-level null detected in schema result.json for key '{k}'"
        assert not find_contract_placeholder_leaks(case_schema, res)
        print(f"  [OK] V3 output_contract (flat + JSON Schema + coercion + mirroring + compact {res_size / 1024:.1f} KB < 60 KB) passed!")


# ---------------------------------------------------------------------------
# TEST 10: V3 Polymorphic Ingestion (JATS .xml + material.json)
# ---------------------------------------------------------------------------
def test_v3_polymorphic_jats_xml_and_material_json() -> None:
    print("[Test 10] Running V3 polymorphic ingestion tests (JATS .xml + material.json)...")

    # 10A: JATS .xml ingestion end-to-end
    with tempfile.TemporaryDirectory(prefix="polish_t10a_") as tmp:
        root = Path(tmp)
        in_dir, work_dir, out_dir = root / "in", root / "work", root / "out"
        in_dir.mkdir()

        write_json(in_dir / "case.json", {"case_id": "CASE-V3-JATS-10A", "target_genre": "journal_paper"})
        (in_dir / "task.md").write_text("Polish the JATS XML research article with minimal edits.\n", encoding="utf-8")
        jats_xml = """<?xml version="1.0" encoding="UTF-8"?>
<article>
  <front>
    <article-meta>
      <title-group><article-title>Thermal Stability of Layered Oxides</article-title></title-group>
      <abstract>
        <p>The layered oxide samples shows excellent structural retention at 600 °C.</p>
      </abstract>
    </article-meta>
  </front>
  <body>
    <sec>
      <title>Introduction</title>
      <p>Layered transition-metal oxides remain central to high-energy cathodes [1].</p>
    </sec>
    <sec>
      <title>Results</title>
      <p>Capacity retention reached 94.2% after 200 cycles (p = 0.018).</p>
    </sec>
  </body>
  <back>
    <ref-list>
      <ref id="r1"><mixed-citation>Doe J. Reference entry that should not pollute prose.</mixed-citation></ref>
    </ref-list>
  </back>
</article>
"""
        (in_dir / "article.xml").write_text(jats_xml, encoding="utf-8")

        run_cli(["prepare", "--input-dir", str(in_dir), "--work-dir", str(work_dir), "--output-dir", str(out_dir)])
        units = read_json(work_dir / "manuscript_units.json")
        orig_joined = "\n".join(s["original"] for s in units["sentences"])
        assert "Thermal Stability of Layered Oxides" in orig_joined
        assert "samples shows excellent structural retention" in orig_joined
        assert "Capacity retention reached 94.2%" in orig_joined
        assert "Reference entry that should not pollute prose" not in orig_joined

        t_sent = next(s for s in units["sentences"] if "samples shows" in s["original"])
        write_json(work_dir / "patch.json", {
            "edits": [{
                "sent_id": t_sent["sent_id"],
                "polished": "The layered oxide samples showed strong structural retention at 600 °C.",
                "edit_types": ["grammar_agreement", "tense_voice"],
                "rationale": "Fixed plural subject-verb agreement and past tense ('samples shows' -> 'samples showed') while preserving 600 °C.",
                "needs_author_confirmation": False,
            }]
        })
        run_cli(["apply-edits", "--work-dir", str(work_dir), "--edits-file", str(work_dir / "patch.json")])
        run_cli(["audit", "--work-dir", str(work_dir)], expect_code=0)
        run_cli(["export", "--work-dir", str(work_dir), "--output-dir", str(out_dir)], expect_code=0)
        res = read_json(out_dir / "result.json")
        assert res["status"] == "completed"
        assert "samples showed strong structural retention at 600 °C." in (out_dir / "polished_manuscript.md").read_text(encoding="utf-8")

    # 10B: material.json with sections[].paragraphs[] AND top-level abstract (ensuring abstract doesn't shadow sections!)
    with tempfile.TemporaryDirectory(prefix="polish_t10b_") as tmp:
        root = Path(tmp)
        in_dir, work_dir, out_dir = root / "in", root / "work", root / "out"
        in_dir.mkdir()

        write_json(in_dir / "case.json", {"case_id": "CASE-V3-MATJSON-10B", "target_genre": "journal_paper"})
        (in_dir / "task.md").write_text("Polish the JSON structured material manuscript.\n", encoding="utf-8")
        write_json(in_dir / "material.json", {
            "title": "Electrocatalytic Nitrate Reduction",
            "abstract": "Copper-nickel alloys achieve selective ammonia synthesis at low overpotential.",
            "sections": [
                {
                    "heading": "Methods",
                    "paragraphs": [
                        {"id": "p1", "text": "Electrodes was annealed under argon flow at 450 °C for 2 h."}
                    ],
                },
                {
                    "heading": "Results",
                    "paragraphs": [
                        {"id": "p2", "text": "Ammonia faradaic efficiency reached 92.8% at -0.35 V."}
                    ],
                },
            ],
        })

        run_cli(["prepare", "--input-dir", str(in_dir), "--work-dir", str(work_dir), "--output-dir", str(out_dir)])
        units = read_json(work_dir / "manuscript_units.json")
        orig_joined = "\n".join(s["original"] for s in units["sentences"])
        assert "Copper-nickel alloys achieve" in orig_joined
        assert "Electrodes was annealed" in orig_joined
        assert "92.8% at -0.35 V" in orig_joined

        t_sent = next(s for s in units["sentences"] if "Electrodes was annealed" in s["original"])
        write_json(work_dir / "patch.json", {
            "edits": [{
                "sent_id": t_sent["sent_id"],
                "polished": "Electrodes were annealed under argon flow at 450 °C for 2 h.",
                "edit_types": ["grammar_agreement"],
                "rationale": "Corrected plural subject-verb agreement ('Electrodes was annealed' -> 'Electrodes were annealed') while preserving 450 °C and 2 h.",
                "needs_author_confirmation": False,
            }]
        })
        run_cli(["apply-edits", "--work-dir", str(work_dir), "--edits-file", str(work_dir / "patch.json")])
        run_cli(["audit", "--work-dir", str(work_dir)], expect_code=0)
        run_cli(["export", "--work-dir", str(work_dir), "--output-dir", str(out_dir)], expect_code=0)
        assert read_json(out_dir / "result.json")["status"] == "completed"
        assert "Electrodes were annealed under argon flow at 450 °C for 2 h." in (out_dir / "polished_manuscript.md").read_text(encoding="utf-8")

    # 10C: material.json with top-level paragraphs[]
    with tempfile.TemporaryDirectory(prefix="polish_t10c_") as tmp:
        root = Path(tmp)
        in_dir, work_dir, out_dir = root / "in", root / "work", root / "out"
        in_dir.mkdir()

        write_json(in_dir / "case.json", {"case_id": "CASE-V3-MATPARA-10C", "target_genre": "journal_paper"})
        (in_dir / "task.md").write_text("Polish the paragraphs array in material.json.\n", encoding="utf-8")
        write_json(in_dir / "material.json", {
            "paragraphs": [
                {"section": "Introduction", "text": "Membrane selectivity depend on pore diameter distribution."},
                {"section": "Discussion", "text": "These results may suggest size-exclusion transport at 300 K."},
            ]
        })

        run_cli(["prepare", "--input-dir", str(in_dir), "--work-dir", str(work_dir), "--output-dir", str(out_dir)])
        units = read_json(work_dir / "manuscript_units.json")
        t_sent = next(s for s in units["sentences"] if "selectivity depend" in s["original"])
        write_json(work_dir / "patch.json", {
            "edits": [{
                "sent_id": t_sent["sent_id"],
                "polished": "Membrane selectivity depends on pore diameter distribution.",
                "edit_types": ["grammar_agreement"],
                "rationale": "Fixed singular subject-verb agreement ('selectivity depend' -> 'selectivity depends').",
                "needs_author_confirmation": False,
            }]
        })
        run_cli(["apply-edits", "--work-dir", str(work_dir), "--edits-file", str(work_dir / "patch.json")])
        run_cli(["audit", "--work-dir", str(work_dir)], expect_code=0)
        run_cli(["export", "--work-dir", str(work_dir), "--output-dir", str(out_dir)], expect_code=0)
        assert read_json(out_dir / "result.json")["status"] == "completed"
        assert "Membrane selectivity depends on pore diameter distribution." in (out_dir / "polished_manuscript.md").read_text(encoding="utf-8")

    print("  [OK] V3 polymorphic JATS .xml and material.json (sections[].paragraphs[] & paragraphs[]) ingestion passed 100%!")


# ---------------------------------------------------------------------------
# TEST 11: V3.1 Adversarial Defenses (5-Class Flat Placeholders, Safe Coercion,
# Scalar/Bool Fuzzy Ban, 170KB+ Compaction Ceiling, Multi-Batch Materialization)
# ---------------------------------------------------------------------------
def test_v31_adversarial_defenses() -> None:
    print("[Test 11] Running V3.1 adversarial defenses (5-class placeholders, coercion, fuzzy ban, 170KB compaction, multi-batch --batch)...")
    scripts_dir = str(SUBMISSION_DIR / "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    from common import (
        _coerce_contract_value,
        compact_result_payload,
        find_contract_placeholder_leaks,
    )

    # 11A: 5-class Harbor flat-contract placeholders + literal tags + unified leak checker
    with tempfile.TemporaryDirectory(prefix="polish_t11a_") as tmp:
        root = Path(tmp)
        in_dir, work_dir, out_dir = root / "in", root / "work", root / "out"
        in_dir.mkdir()

        case_flat_5 = {
            "case_id": "CASE-V31-FLAT5-11A",
            "target_genre": "journal_paper",
            "output_contract": {
                "verdict": "pass|partial|fail",
                "alt_verdict": "supported|unsupported|uncertain",
                "artifacts": "files",
                "deliverables": "files",
                "evidence_locations": "source_id + paragraph_id + quote",
                "unreported": "items not reported",
                "gaps": "missing items",
                "methods_draft": "methods section with steps",
                "parameters": "extracted parameters with sources",
                "items": [],
                "tags": ["string"],
                "rows": [{"k": "string"}],
                "format": "json",
                "output_format": "markdown",
            },
        }
        write_json(in_dir / "case.json", case_flat_5)
        (in_dir / "task.md").write_text("Polish this manuscript under Harbor flat 5-class contract.\n", encoding="utf-8")
        (in_dir / "draft.md").write_text(
            "## Results\n\n"
            "The alloy samples shows stable strength of 512 MPa at 300 °C. "
            "Control tests verified reproducibility across three lots.\n",
            encoding="utf-8",
        )

        run_cli(["prepare", "--input-dir", str(in_dir), "--work-dir", str(work_dir), "--output-dir", str(out_dir)])
        units = read_json(work_dir / "manuscript_units.json")
        t_sent = next(s for s in units["sentences"] if "samples shows" in s["original"])
        write_json(work_dir / "patch.json", {
            "edits": [{
                "sent_id": t_sent["sent_id"],
                "polished": "The alloy samples showed stable strength of 512 MPa at 300 °C.",
                "edit_types": ["grammar_agreement", "tense_voice"],
                "rationale": "Corrected subject-verb agreement and past tense ('samples shows' -> 'samples showed') while preserving 512 MPa and 300 °C.",
                "needs_author_confirmation": False,
            }]
        })
        run_cli(["apply-edits", "--work-dir", str(work_dir), "--edits-file", str(work_dir / "patch.json")])
        run_cli(["audit", "--work-dir", str(work_dir), "--strict"], expect_code=0)

        # Without --contract-values, non-canonical bespoke keys must NOT be substring-guessed or masked with fake defaults!
        run_cli(["export", "--work-dir", str(work_dir), "--output-dir", str(out_dir), "--strict"], expect_code=1)
        res_unfilled = read_json(out_dir / "result.json")
        assert res_unfilled["status"] == "partial" and res_unfilled["case_status"] == "partial"
        assert res_unfilled["verification"]["status"] == "fail"
        assert res_unfilled["verification"]["output_contract_integrity"]["status"] == "fail"
        assert res_unfilled["audit_summary"]["passed"] is False
        for must_be_missing in ("alt_verdict", "methods_draft", "parameters", "items", "tags", "rows"):
            assert must_be_missing not in res_unfilled, f"Unfilled non-canonical key '{must_be_missing}' should not be fabricated!"

        # Supply real values via --contract-values -> --strict MUST PASS with 0 leaks!
        cv_11a = work_dir / "cv_11a.json"
        write_json(cv_11a, {
            "alt_verdict": "supported",
            "methods_draft": "Alloy strength measurements at 300 C were polished minimally with invariants preserved.",
            "parameters": [{"name": "strength", "value": "512 MPa", "source": "draft.md"}],
            "items": ["P2_S1"],
            "tags": ["metallurgy", "minimal-edit"],
            "rows": [{"k": "strength_512_MPa"}],
        })
        run_cli(["export", "--work-dir", str(work_dir), "--output-dir", str(out_dir), "--contract-values", str(cv_11a), "--strict"], expect_code=0)

        res_path = out_dir / "result.json"
        assert res_path.stat().st_size <= 58000
        res = read_json(res_path)
        assert res["status"] == "completed" and res["case_status"] == "completed"
        assert res["verdict"] == "pass", f"Expected verdict='pass', got {res['verdict']!r}"
        assert res["alt_verdict"] == "supported", f"Expected alt_verdict='supported', got {res['alt_verdict']!r}"
        assert isinstance(res["artifacts"], list) and len(res["artifacts"]) >= 3 and "files" not in res["artifacts"]
        assert isinstance(res["deliverables"], list) and len(res["deliverables"]) >= 3 and "files" not in res["deliverables"]
        assert isinstance(res["evidence_locations"], list) and len(res["evidence_locations"]) >= 1
        assert "sent_id" in res["evidence_locations"][0] and "quote" in res["evidence_locations"][0]
        assert isinstance(res["unreported"], list)
        assert isinstance(res["gaps"], list)
        assert res["methods_draft"] != "methods section with steps"
        assert isinstance(res["parameters"], list) and len(res["parameters"]) == 1
        assert res["items"] == ["P2_S1"]
        assert res["tags"] == ["metallurgy", "minimal-edit"]
        assert res["rows"] == [{"k": "strength_512_MPa"}]
        assert res["format"] == "json"
        assert res["output_format"] == "markdown"
        leaks = find_contract_placeholder_leaks(res, case_flat_5["output_contract"])
        assert not leaks, f"Unexpected placeholder leaks: {leaks}"

        # Verify leak checker catches all 5 placeholder classes if leaked raw
        raw_leaked = {
            "verdict": "pass|partial|fail",
            "alt_verdict": "supported|unsupported|uncertain",
            "artifacts": "files",
            "deliverables": "files",
            "evidence_locations": "source_id + paragraph_id + quote",
            "unreported": "items not reported",
            "gaps": "missing items",
            "methods_draft": "methods section with steps",
            "parameters": "extracted parameters with sources",
            "items": [],
            "tags": ["string"],
            "rows": [{"k": "string"}],
            "format": "json",
            "output_format": "markdown",
        }
        detected = find_contract_placeholder_leaks(raw_leaked, case_flat_5["output_contract"])
        for must_catch in ("verdict", "alt_verdict", "artifacts", "evidence_locations", "unreported", "gaps", "methods_draft", "parameters", "tags", "rows"):
            assert any(must_catch in msg for msg in detected), f"Leak checker missed '{must_catch}'; detected={detected}"

    # 11B: Safe string scalar coercion + Scalar/Boolean fuzzy-match ban
    assert _coerce_contract_value("false", "boolean") is False
    assert _coerce_contract_value("False", "boolean") is False
    assert _coerce_contract_value("no", "boolean") is False
    assert _coerce_contract_value("0", "boolean") is False
    assert _coerce_contract_value("off", "boolean") is False
    assert _coerce_contract_value("", "boolean") is False
    assert _coerce_contract_value("true", "boolean") is True
    assert _coerce_contract_value("yes", "boolean") is True
    assert _coerce_contract_value("1", "boolean") is True
    assert _coerce_contract_value("on", "boolean") is True
    assert _coerce_contract_value("12", "integer") == 12 and type(_coerce_contract_value("12", "integer")) is int
    assert _coerce_contract_value("9.5", "number") == 9.5

    with tempfile.TemporaryDirectory(prefix="polish_t11b_") as tmp:
        root = Path(tmp)
        in_dir, work_dir, out_dir = root / "in", root / "work", root / "out"
        in_dir.mkdir()

        case_scalar = {
            "case_id": "CASE-V31-SCALAR-11B",
            "target_genre": "journal_paper",
            "output_contract": {
                "is_manuscript_corrupted": "boolean",
                "has_unresolved_audit_errors": "boolean",
                "is_conflict_free": "boolean",
                "change_ratio": "number",
                "polished_score": "number",
                "audit_passed": "boolean",
                "total_sentences": "integer",
                "modified_sentences": "integer",
                "mean_edit_ratio": "number",
                "explicit_false_str": "boolean",
                "explicit_true_str": "boolean",
                "explicit_int_str": "integer",
                "explicit_num_str": "number",
            },
        }
        write_json(in_dir / "case.json", case_scalar)
        (in_dir / "task.md").write_text("Polish this excerpt and populate scalar contract fields.\n", encoding="utf-8")
        (in_dir / "draft.md").write_text(
            "## Discussion\n\n"
            "The measurements confirms high selectivity of 88.5% at 400 °C. "
            "Additional tests reproduced these values consistently.\n",
            encoding="utf-8",
        )

        run_cli(["prepare", "--input-dir", str(in_dir), "--work-dir", str(work_dir), "--output-dir", str(out_dir)])
        units = read_json(work_dir / "manuscript_units.json")
        t_sent = next(s for s in units["sentences"] if "measurements confirms" in s["original"])
        write_json(work_dir / "patch.json", {
            "edits": [{
                "sent_id": t_sent["sent_id"],
                "polished": "The measurements confirm high selectivity of 88.5% at 400 °C.",
                "edit_types": ["grammar_agreement"],
                "rationale": "Fixed plural subject-verb agreement ('measurements confirms' -> 'measurements confirm') while preserving 88.5% and 400 °C.",
                "needs_author_confirmation": False,
            }]
        })
        run_cli(["apply-edits", "--work-dir", str(work_dir), "--edits-file", str(work_dir / "patch.json")])
        run_cli(["audit", "--work-dir", str(work_dir), "--strict"], expect_code=0)

        # Verify non-canonical scalar/bool keys are NOT fabricated as False/0 when omitted
        cv_partial = work_dir / "cv_scalar_partial.json"
        write_json(cv_partial, {
            "explicit_false_str": "false",
            "explicit_true_str": "yes",
            "explicit_int_str": "12",
            "explicit_num_str": "9.5",
        })
        run_cli(["export", "--work-dir", str(work_dir), "--output-dir", str(out_dir), "--contract-values", str(cv_partial), "--strict"], expect_code=1)
        res_unfilled = read_json(out_dir / "result.json")
        assert res_unfilled["audit_passed"] is False, "audit_passed must flip to False on contract leaks!"
        for omitted_k in ("is_manuscript_corrupted", "has_unresolved_audit_errors", "is_conflict_free", "change_ratio", "polished_score"):
            assert omitted_k not in res_unfilled, f"Unfilled scalar key '{omitted_k}' must not be masked with fabricated default!"

        cv_path = work_dir / "cv_scalar.json"
        write_json(cv_path, {
            "is_manuscript_corrupted": "false",
            "has_unresolved_audit_errors": "no",
            "is_conflict_free": "true",
            "change_ratio": "0.12",
            "polished_score": "9.8",
            "explicit_false_str": "false",
            "explicit_true_str": "yes",
            "explicit_int_str": "12",
            "explicit_num_str": "9.5",
        })
        run_cli(["export", "--work-dir", str(work_dir), "--output-dir", str(out_dir), "--contract-values", str(cv_path), "--strict"], expect_code=0)

        res = read_json(out_dir / "result.json")
        assert res["is_manuscript_corrupted"] is False
        assert res["has_unresolved_audit_errors"] is False
        assert res["is_conflict_free"] is True
        assert res["change_ratio"] == 0.12
        assert res["polished_score"] == 9.8
        assert res["audit_passed"] is True
        assert isinstance(res["total_sentences"], int) and res["total_sentences"] >= 2
        assert res["modified_sentences"] == 1
        assert isinstance(res["mean_edit_ratio"], (int, float))
        assert res["explicit_false_str"] is False
        assert res["explicit_true_str"] is True
        assert res["explicit_int_str"] == 12 and type(res["explicit_int_str"]) is int
        assert res["explicit_num_str"] == 9.5
        assert not find_contract_placeholder_leaks(res, case_scalar["output_contract"])

    # 11C: Extreme 250+ KB non-contract bloat compaction ceiling (<= 58,000 bytes) while NEVER truncating contract answers or state/verification/structure
    exact_contract_note = "Verified 512 MPa strength and 88.5% selectivity across replicates. " * 25
    huge_payload: Dict[str, Any] = {
        "case_id": "CASE-V31-COMPACT-11C",
        "status": "partial",
        "parse_status": "ok",
        "case_status": "partial",
        "missing_information": ["Optional supplementary table not provided."],
        "document_structure": {"format": "markdown", "encoding": "utf-8", "page_count": None, "sentence_count": 2},
        "verification": {"status": "pass", "passed": True, "total_checks": 10, "checks": {}, "output_contract_integrity": {"status": "pass", "leak_count": 0, "leaks": []}},
        "output_contract": {
            "case_id": "CASE-V31-COMPACT-11C",
            "protected_contract_note": "string",
            "literal_token": "preserve-me-exact",
        },
        "skill_name": "academic-language-polishing",
        "deliverables": {"polished_manuscript": "/app/output/polished_manuscript.md"},
        "audit_summary": {"passed": True, "critical_count": 0, "error_count": 0, "warning_count": 0},
        "uncertainty": [
            {
                "category": f"stress_warning_{i:04d}",
                "severity": "warning",
                "detail": f"Synthetic large uncertainty payload record #{i} " + ("X" * 300),
            }
            for i in range(600)
        ],
        "change_records": [
            {"sent_id": f"P{i}_S1", "original": "O" * 180, "polished": "P" * 180, "modified": False}
            for i in range(250)
        ],
        "protected_contract_note": exact_contract_note,
        "literal_token": "preserve-me-exact",
    }
    raw_bytes = len((json.dumps(huge_payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    assert raw_bytes > 250000, f"Stress payload too small: {raw_bytes}"
    comp, was_compacted, final_bytes = compact_result_payload(
        huge_payload,
        max_bytes=58000,
    )
    actual_bytes = len((json.dumps(comp, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    assert was_compacted is True
    assert actual_bytes == final_bytes
    assert final_bytes <= 58000, f"Compaction failed hard ceiling: {final_bytes} > 58000 bytes"
    assert comp["case_id"] == "CASE-V31-COMPACT-11C"
    assert comp["status"] == "partial"
    assert comp["parse_status"] == "ok"
    assert comp["case_status"] == "partial"
    assert comp["missing_information"] == ["Optional supplementary table not provided."]
    assert comp["document_structure"] == huge_payload["document_structure"]
    assert comp["verification"] == huge_payload["verification"]
    assert comp["output_contract"] == huge_payload["output_contract"]
    assert comp["uncertainty_total"] == 600
    assert comp["uncertainty_full_file"] == "audit_report.json"
    assert isinstance(comp["uncertainty"], list) and len(comp["uncertainty"]) <= 15
    assert comp["protected_contract_note"] == exact_contract_note, "Contract answer MUST NEVER be truncated!"
    assert comp["literal_token"] == "preserve-me-exact", "Literal token MUST be preserved verbatim!"

    # 11D: Multi-batch `apply-edits --batch batch_01` auto-materializes clean `batch_02`
    with tempfile.TemporaryDirectory(prefix="polish_t11d_") as tmp:
        root = Path(tmp)
        in_dir, work_dir, out_dir = root / "in", root / "work", root / "out"
        in_dir.mkdir()

        write_json(in_dir / "case.json", {"case_id": "CASE-V31-BATCH-11D", "target_genre": "journal_paper"})
        (in_dir / "task.md").write_text("Polish this 30-sentence manuscript with minimal edits.\n", encoding="utf-8")
        lines_30 = ["## Experimental Data", ""]
        lines_30.append("The catalytic results shows reproducible output of 12.4 mA cm^-2 across tests.")
        for idx in range(2, 31):
            lines_30.append(f"Trial {idx} maintained stable performance at {200 + idx} K without measurable degradation.")
        (in_dir / "draft30.md").write_text("\n\n".join(lines_30) + "\n", encoding="utf-8")

        run_cli([
            "prepare",
            "--input-dir", str(in_dir),
            "--work-dir", str(work_dir),
            "--output-dir", str(out_dir),
            "--max-sents-per-batch", "25",
        ])
        units = read_json(work_dir / "manuscript_units.json")
        assert len(units["batch_plan"]) == 2, f"Expected 2 batches, got {len(units['batch_plan'])}"
        b2_pol = Path(units["batch_plan"][1]["polished_path"])
        assert not b2_pol.is_file()

        t_sent = next(s for s in units["sentences"] if "results shows" in s["original"])
        patch_p = work_dir / "patch_b1.json"
        write_json(patch_p, {
            "edits": [{
                "sent_id": t_sent["sent_id"],
                "polished": "The catalytic results show reproducible output of 12.4 mA cm^-2 across tests.",
                "edit_types": ["grammar_agreement"],
                "rationale": "Corrected plural subject-verb agreement ('results shows' -> 'results show') while preserving 12.4 mA cm^-2.",
                "needs_author_confirmation": False,
            }]
        })
        ap_proc = run_cli(["apply-edits", "--work-dir", str(work_dir), "--edits-file", str(patch_p), "--batch", "batch_01"])
        assert "materialized_other_batches=1" in ap_proc.stdout
        assert b2_pol.is_file(), "Expected batch_02_polished.json to be auto-materialized from scaffold!"
        b2_data = read_json(b2_pol)
        assert all(
            e["edit_types"] == ["no_change"] and e["rationale"] == "Retained verbatim under minimal-edit policy."
            for e in b2_data["edits"]
        )

        run_cli(["audit", "--work-dir", str(work_dir), "--strict"], expect_code=0)
        aud = read_json(work_dir / "audit_report.json")
        assert aud["passed"] is True
        assert aud["summary"]["covered_sentences"] == aud["summary"]["total_sentences"]
        assert aud["summary"]["modified_sentences"] == 1

        run_cli(["export", "--work-dir", str(work_dir), "--output-dir", str(out_dir)], expect_code=0)
        res = read_json(out_dir / "result.json")
        assert res["status"] == "completed", f"Expected completed status after --batch auto-materialization, got {res['status']}"
        assert (out_dir / "result.json").stat().st_size <= 58000

    print(
        f"  [OK] V3.1 adversarial defenses passed 100% (5-class flat placeholders, safe coercion, "
        f"scalar/bool fuzzy ban, compaction {raw_bytes // 1024} KB -> {final_bytes} B <= 58 KB, multi-batch --batch materialization)!"
    )


# ---------------------------------------------------------------------------
# TEST 12: GRAMMAR_CORRECTNESS Axis & "改得对" Pillar Adversarial Regression
# ---------------------------------------------------------------------------
def test_grammar_correctness_pillar_gate() -> None:
    print("[Test 12] Running GRAMMAR_CORRECTNESS axis & '改得对' pillar adversarial regression tests...")
    scripts_dir = str(SUBMISSION_DIR / "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    from common import detect_grammar_defects

    # 12A: Clean sentences left untouched (no_change via empty sparse patch) -> PASS with 0 false positives
    with tempfile.TemporaryDirectory(prefix="polish_t12a_") as tmp:
        root = Path(tmp)
        in_dir, work_dir, out_dir = root / "in", root / "work", root / "out"
        in_dir.mkdir()

        write_json(in_dir / "case.json", {"case_id": "CASE-GRAMMAR-CLEAN-12A", "target_genre": "journal_paper"})
        (in_dir / "task.md").write_text("Minimally polish this manuscript, leaving clean sentences unchanged.\n", encoding="utf-8")
        clean_draft = (
            "## Results and Discussion\n\n"
            "The analysis of these results shows a consistent trend across all runs. "
            "The impact of these factors is significant across all temperatures. "
            "The United States was included in the analysis. "
            "The United States of America was included in the regional cohort. "
            "The United Nations has published updated environmental standards. "
            "The Netherlands is represented in the European dataset. "
            "The mechanism that drives these results is still under investigation. "
            "The method producing results achieves high throughput with a uniform grid. "
            "We recommend that this method remain unchanged in future benchmarks. "
            "If this model were trained longer, variance would decrease within an hour. "
            "Model A accuracy was observed in in situ XRD using a unique probe and an SVM classifier. "
            "There is multiple scattering in turbid media, and there is two-fold symmetry in the lattice. "
            "The study reports uses of carbon nanotubes, and the training data is normalized before evaluation. "
            "The measurements of temperature increases show a steady climb. "
            'Quoted examples such as "These results shows" and code spans like `a experiment` remain protected.\n'
        )
        (in_dir / "clean.md").write_text(clean_draft, encoding="utf-8")

        run_cli(["prepare", "--input-dir", str(in_dir), "--work-dir", str(work_dir), "--output-dir", str(out_dir)])
        diag = read_json(work_dir / "style_and_term_diagnostics.json")
        assert diag.get("grammar_sentences") == [], f"False-positive grammar hints on clean prose: {diag.get('grammar_sentences')}"

        empty_patch = work_dir / "empty_patch.json"
        write_json(empty_patch, {"edits": []})
        run_cli(["apply-edits", "--work-dir", str(work_dir), "--edits-file", str(empty_patch)])
        run_cli(["audit", "--work-dir", str(work_dir), "--strict"], expect_code=0)

        aud = read_json(work_dir / "audit_report.json")
        assert aud["passed"] is True
        assert aud["pillar_summary"]["改得对"]["status"] == "PASS"
        assert aud["axis_counts"]["GRAMMAR_CORRECTNESS"] == 0
        assert aud["summary"]["error_count"] == 0

        run_cli(["export", "--work-dir", str(work_dir), "--output-dir", str(out_dir)], expect_code=0)
        res = read_json(out_dir / "result.json")
        assert res["status"] == "completed", f"Expected clean no_change export to complete, got {res['status']}"
        assert res["audit_summary"]["passed"] is True

    # 12B: Clear SVA errors + empty sparse patch -> audit FAILS ('改得对' = FAIL), export NOT completed -> fix -> PASS
    with tempfile.TemporaryDirectory(prefix="polish_t12b_") as tmp:
        root = Path(tmp)
        in_dir, work_dir, out_dir = root / "in", root / "work", root / "out"
        in_dir.mkdir()

        write_json(in_dir / "case.json", {"case_id": "CASE-GRAMMAR-FAIL-12B", "target_genre": "journal_paper"})
        (in_dir / "task.md").write_text("Proofread and fix grammatical errors in this English excerpt.\n", encoding="utf-8")
        buggy_draft = (
            "These results shows a significant gain over the baseline across all metrics (p = 0.012). "
            "The experiments demonstrates stable convergence under ambient conditions.\n"
        )
        (in_dir / "draft.md").write_text(buggy_draft, encoding="utf-8")

        run_cli(["prepare", "--input-dir", str(in_dir), "--work-dir", str(work_dir), "--output-dir", str(out_dir)])
        units = read_json(work_dir / "manuscript_units.json")
        assert len(units["sentences"]) == 2
        s1_id = units["sentences"][0]["sent_id"]
        s2_id = units["sentences"][1]["sent_id"]

        # Verify prepare surfaces grammar hints in diagnostics and scaffold _baseline_hints
        diag = read_json(work_dir / "style_and_term_diagnostics.json")
        diag_sids = {item["sent_id"] for item in diag.get("grammar_sentences", [])}
        assert diag_sids == {s1_id, s2_id}, f"Expected both sent_ids in grammar_sentences, got {diag_sids}"
        scaff = read_json(Path(units["batch_plan"][0]["scaffold_path"]))
        for entry in scaff["edits"]:
            assert entry["_baseline_hints"]["grammar_flags"], f"Missing grammar_flags hint on {entry['sent_id']}"

        # Empty sparse patch leaves both defective sentences as no_change
        empty_patch = work_dir / "empty_patch.json"
        write_json(empty_patch, {"edits": []})
        run_cli(["apply-edits", "--work-dir", str(work_dir), "--edits-file", str(empty_patch)])

        # Strict audit MUST FAIL and flag both sent_ids under GRAMMAR_CORRECTNESS / '改得对'
        run_cli(["audit", "--work-dir", str(work_dir), "--strict"], expect_code=1)
        aud_fail = read_json(work_dir / "audit_report.json")
        assert aud_fail["passed"] is False
        assert aud_fail["pillar_summary"]["改得对"]["status"] == "FAIL"
        assert "GRAMMAR_CORRECTNESS" in aud_fail["pillar_summary"]["改得对"]["axes"]
        assert aud_fail["axis_counts"]["GRAMMAR_CORRECTNESS"] == 2
        gram_defects = [d for d in aud_fail["defects"] if d["axis"] == "GRAMMAR_CORRECTNESS"]
        assert len(gram_defects) == 2
        assert {d["sent_id"] for d in gram_defects} == {s1_id, s2_id}
        for d in gram_defects:
            assert d["code"] == "UNRESOLVED_GRAMMAR_ERROR"
            assert d["severity"] == "ERROR"
            assert d["evidence"].get("matched") and d["evidence"].get("suggested_fix") and d["evidence"].get("explanation")

        # Export MUST NOT silently claim 'completed' with 0 defects
        run_cli(["export", "--work-dir", str(work_dir), "--output-dir", str(out_dir)], expect_code=0)
        res_fail = read_json(out_dir / "result.json")
        assert res_fail["status"] != "completed", f"Export silently claimed completed despite unresolved grammar errors: {res_fail}"
        assert res_fail["status"] == "partial"
        assert res_fail["audit_summary"]["passed"] is False
        assert res_fail["audit_summary"]["error_count"] == 2
        assert res_fail["audit_summary"]["pillar_summary"]["改得对"]["status"] == "FAIL"
        assert any(u.get("category") == "unresolved_audit_defects" for u in res_fail["uncertainty"])

        # Fix both sentences via apply-edits -> audit PASSES and export emits 'completed'
        fix_patch = work_dir / "fix_patch.json"
        write_json(
            fix_patch,
            {
                "edits": [
                    {
                        "sent_id": s1_id,
                        "polished": "These results show a significant gain over the baseline across all metrics (p = 0.012).",
                        "edit_types": ["grammar_agreement"],
                        "rationale": "Fixed plural subject-verb agreement ('These results shows' -> 'These results show') while preserving p = 0.012.",
                        "needs_author_confirmation": False,
                    },
                    {
                        "sent_id": s2_id,
                        "polished": "The experiments demonstrate stable convergence under ambient conditions.",
                        "edit_types": ["grammar_agreement"],
                        "rationale": "Fixed plural subject-verb agreement ('The experiments demonstrates' -> 'The experiments demonstrate').",
                        "needs_author_confirmation": False,
                    },
                ]
            },
        )
        run_cli(["apply-edits", "--work-dir", str(work_dir), "--edits-file", str(fix_patch)])
        run_cli(["audit", "--work-dir", str(work_dir), "--strict"], expect_code=0)
        aud_pass = read_json(work_dir / "audit_report.json")
        assert aud_pass["passed"] is True
        assert aud_pass["pillar_summary"]["改得对"]["status"] == "PASS"
        assert aud_pass["axis_counts"]["GRAMMAR_CORRECTNESS"] == 0

        run_cli(["export", "--work-dir", str(work_dir), "--output-dir", str(out_dir)], expect_code=0)
        res_pass = read_json(out_dir / "result.json")
        assert res_pass["status"] == "completed", f"Expected completed after fixing grammar errors, got {res_pass['status']}"
        assert res_pass["audit_summary"]["passed"] is True
        assert res_pass["audit_summary"]["error_count"] == 0

    # 12C: Unit matrix across all 6 grammar rules + false-positive defenses
    positive_cases = [
        ("These results shows a gain.", "PLURAL_SUBJECT_SINGULAR_VERB", "These results show"),
        ("The experiments demonstrates convergence.", "PLURAL_SUBJECT_SINGULAR_VERB", "The experiments demonstrate"),
        ("Our findings indicates higher selectivity.", "PLURAL_SUBJECT_SINGULAR_VERB", "Our findings indicate"),
        ("Those models achieves lower latency.", "PLURAL_SUBJECT_SINGULAR_VERB", "Those models achieve"),
        ("These observations confirms the trend.", "PLURAL_SUBJECT_SINGULAR_VERB", "These observations confirm"),
        ("The measurements suggests linear scaling.", "PLURAL_SUBJECT_SINGULAR_VERB", "The measurements suggest"),
        ("Both approaches requires large memory.", "PLURAL_SUBJECT_SINGULAR_VERB", "Both approaches require"),
        ("Several methods uses attention.", "PLURAL_SUBJECT_SINGULAR_VERB", "Several methods use"),
        ("Many studies reports rapid decay.", "PLURAL_SUBJECT_SINGULAR_VERB", "Many studies report"),
        ("The results of the experiment shows a clear trend.", "PLURAL_SUBJECT_SINGULAR_VERB", "The results of the experiment show"),
        ("Our findings from the ablation study demonstrates robustness.", "PLURAL_SUBJECT_SINGULAR_VERB", "Our findings from the ablation study demonstrate"),
        ("These observations across all trials indicates linear scaling.", "PLURAL_SUBJECT_SINGULAR_VERB", "These observations across all trials indicate"),
        ("These results is consistent with theory.", "PLURAL_SUBJECT_SINGULAR_COPULA", "These results are"),
        ("The experiments was conducted at 300 K.", "PLURAL_SUBJECT_SINGULAR_COPULA", "The experiments were"),
        ("Our findings has been replicated.", "PLURAL_SUBJECT_SINGULAR_COPULA", "Our findings have"),
        ("They was evaluated on three benchmarks.", "PLURAL_SUBJECT_SINGULAR_COPULA", "They were"),
        ("The parameters of this model is fixed.", "PLURAL_SUBJECT_SINGULAR_COPULA", "The parameters of this model are"),
        ("The measurements in Table 1 was normalized.", "PLURAL_SUBJECT_SINGULAR_COPULA", "The measurements in Table 1 were"),
        ("This result show strong alignment.", "SINGULAR_SUBJECT_PLURAL_VERB", "This result shows"),
        ("This study demonstrate high stability.", "SINGULAR_SUBJECT_PLURAL_VERB", "This study demonstrates"),
        ("This method require minimal tuning.", "SINGULAR_SUBJECT_PLURAL_VERB", "This method requires"),
        ("This model achieve 95% accuracy.", "SINGULAR_SUBJECT_PLURAL_VERB", "This model achieves"),
        ("This finding indicate surface oxidation.", "SINGULAR_SUBJECT_PLURAL_VERB", "This finding indicates"),
        ("The method are robust to noise.", "SINGULAR_SUBJECT_PLURAL_VERB", "The method is"),
        ("This study were carried out in triplicate.", "SINGULAR_SUBJECT_PLURAL_VERB", "This study was"),
        ("There is several factors affecting stability.", "EXISTENTIAL_AGREEMENT_MISMATCH", "There are several"),
        ("There is many studies on this topic.", "EXISTENTIAL_AGREEMENT_MISMATCH", "There are many"),
        ("There is multiple limitations in prior work.", "EXISTENTIAL_AGREEMENT_MISMATCH", "There are multiple"),
        ("There is two main mechanisms involved.", "EXISTENTIAL_AGREEMENT_MISMATCH", "There are two"),
        ("The sample was placed in the the chamber.", "DOUBLED_CONSECUTIVE_WORD", "the"),
        ("A summary of of the baseline follows.", "DOUBLED_CONSECUTIVE_WORD", "of"),
        ("Noise accumulated in in the sensor.", "DOUBLED_CONSECUTIVE_WORD", "in"),
        ("This parameter is is fixed at 0.5.", "DOUBLED_CONSECUTIVE_WORD", "is"),
        ("We trained the model to to converge.", "DOUBLED_CONSECUTIVE_WORD", "to"),
        ("We observed a a shift in phase.", "DOUBLED_CONSECUTIVE_WORD", "a"),
        ("We designed a experiment to test drift.", "INDEFINITE_ARTICLE_MISMATCH", "an experiment"),
        ("This provides a approach for calibration.", "INDEFINITE_ARTICLE_MISMATCH", "an approach"),
        ("We propose a algorithm for clustering.", "INDEFINITE_ARTICLE_MISMATCH", "an algorithm"),
        ("We derived a equation for flux.", "INDEFINITE_ARTICLE_MISMATCH", "an equation"),
        ("We performed a analysis of residuals.", "INDEFINITE_ARTICLE_MISMATCH", "an analysis"),
        ("The model reached a accuracy of 92%.", "INDEFINITE_ARTICLE_MISMATCH", "an accuracy"),
        ("We introduced an method for alignment.", "INDEFINITE_ARTICLE_MISMATCH", "a method"),
        ("We trained an model on synthetic data.", "INDEFINITE_ARTICLE_MISMATCH", "a model"),
        ("We conducted an study across five sites.", "INDEFINITE_ARTICLE_MISMATCH", "a study"),
        ("We reviewed an paper on catalysis.", "INDEFINITE_ARTICLE_MISMATCH", "a paper"),
        ("This yields an result consistent with theory.", "INDEFINITE_ARTICLE_MISMATCH", "a result"),
        ("Metrics are listed in an table below.", "INDEFINITE_ARTICLE_MISMATCH", "a table"),
        ("Trends are plotted in an figure below.", "INDEFINITE_ARTICLE_MISMATCH", "a figure"),
    ]
    for sentence, exp_rule, exp_fix in positive_cases:
        hits = detect_grammar_defects(sentence)
        assert hits, f"Missed grammar error in: {sentence!r}"
        assert any(h["rule"] == exp_rule and h["suggested_fix"] == exp_fix for h in hits), (
            f"Unexpected grammar match for {sentence!r}: expected ({exp_rule}, {exp_fix!r}), got {hits}"
        )

    negative_cases = [
        "We trained a user model with a uniform grid and a unique objective.",
        "The reaction completed within an hour with an MSE of 0.01 and an SVM baseline.",
        "We achieved an F1 score of 0.91 on an RGB dataset.",
        "Measurements were recorded in in situ XRD and in in vivo assays.",
        "Gallium was doped in In-doped oxide films.",
        "Model A accuracy and Group A analysis matched the An method.",
        "The analysis of these results shows strong repeatability.",
        "The impact of these factors is significant.",
        "The United States was included in the analysis.",
        "The United States of America was included in the analysis.",
        "The United Nations has adopted the framework.",
        "The Netherlands is included in the cohort.",
        "The National Institutes of Health funds this research.",
        "The Centers for Disease Control recommends annual screening.",
        "The Nature Methods reports a new imaging protocol.",
        "The measurements of temperature increases show a steady climb.",
        "The parameters for which the model converges are listed in Table 2.",
        "The mechanism that drives these results is thermally activated.",
        "The method producing results achieves linear scaling.",
        "We recommend that this method remain unchanged.",
        "If this study were repeated, the variance would narrow.",
        "Does this model achieve convergence under noisy labels?",
        "There is multiple scattering and two-fold symmetry in this crystal.",
        "The study reports uses of porous frameworks in catalysis.",
        "We showed that that model had had lower validation loss.",
        'The phrase "These results shows" is cited as an example alongside `a experiment` and $a + b$.',
        "The data is split into training and validation subsets.",
    ]
    for sentence in negative_cases:
        hits = detect_grammar_defects(sentence)
        assert not hits, f"False-positive grammar hit on clean sentence {sentence!r}: {hits}"

    # 12D: End-to-end PP-bridged SVA regression ('The results of the experiment shows a clear trend.')
    with tempfile.TemporaryDirectory(prefix="polish_t12d_") as tmp:
        root = Path(tmp)
        in_dir, work_dir, out_dir = root / "in", root / "work", root / "out"
        in_dir.mkdir()

        write_json(in_dir / "case.json", {"case_id": "CASE-GRAMMAR-PP-12D", "target_genre": "journal_paper"})
        (in_dir / "task.md").write_text("Proofread and fix grammatical errors in this excerpt.\n", encoding="utf-8")
        (in_dir / "draft.md").write_text(
            "The results of the experiment shows a clear trend. "
            "The parameters of this model is fixed. "
            "The United States was included in the analysis.\n",
            encoding="utf-8",
        )

        run_cli(["prepare", "--input-dir", str(in_dir), "--work-dir", str(work_dir), "--output-dir", str(out_dir)])
        units = read_json(work_dir / "manuscript_units.json")
        s_pp1 = next(s for s in units["sentences"] if "results of the experiment shows" in s["original"])
        s_pp2 = next(s for s in units["sentences"] if "parameters of this model is" in s["original"])
        s_us = next(s for s in units["sentences"] if "United States was included" in s["original"])

        empty_patch = work_dir / "empty_patch.json"
        write_json(empty_patch, {"edits": []})
        run_cli(["apply-edits", "--work-dir", str(work_dir), "--edits-file", str(empty_patch)])
        run_cli(["audit", "--work-dir", str(work_dir), "--strict"], expect_code=1)

        aud_fail = read_json(work_dir / "audit_report.json")
        assert aud_fail["passed"] is False
        assert aud_fail["pillar_summary"]["改得对"]["status"] == "FAIL"
        gram_defects = [d for d in aud_fail["defects"] if d["axis"] == "GRAMMAR_CORRECTNESS"]
        assert {d["sent_id"] for d in gram_defects} == {s_pp1["sent_id"], s_pp2["sent_id"]}, (
            f"Expected only PP SVA sentences flagged (NOT United States), got {gram_defects}"
        )
        assert s_us["sent_id"] not in {d["sent_id"] for d in gram_defects}

        run_cli(["export", "--work-dir", str(work_dir), "--output-dir", str(out_dir)], expect_code=0)
        res_fail = read_json(out_dir / "result.json")
        assert res_fail["status"] != "completed" and res_fail["status"] == "partial"

        fix_patch = work_dir / "fix_pp_patch.json"
        write_json(
            fix_patch,
            {
                "edits": [
                    {
                        "sent_id": s_pp1["sent_id"],
                        "polished": "The results of the experiment show a clear trend.",
                        "edit_types": ["grammar_agreement"],
                        "rationale": "Fixed plural head subject-verb agreement across prepositional phrase ('results of the experiment shows' -> 'show').",
                        "needs_author_confirmation": False,
                    },
                    {
                        "sent_id": s_pp2["sent_id"],
                        "polished": "The parameters of this model are fixed.",
                        "edit_types": ["grammar_agreement"],
                        "rationale": "Fixed plural head subject-verb agreement across prepositional phrase ('parameters of this model is' -> 'are').",
                        "needs_author_confirmation": False,
                    },
                ]
            },
        )
        run_cli(["apply-edits", "--work-dir", str(work_dir), "--edits-file", str(fix_patch)])
        run_cli(["audit", "--work-dir", str(work_dir), "--strict"], expect_code=0)
        aud_pass = read_json(work_dir / "audit_report.json")
        assert aud_pass["passed"] is True
        assert aud_pass["pillar_summary"]["改得对"]["status"] == "PASS"
        assert aud_pass["axis_counts"]["GRAMMAR_CORRECTNESS"] == 0

        run_cli(["export", "--work-dir", str(work_dir), "--output-dir", str(out_dir)], expect_code=0)
        res_pass = read_json(out_dir / "result.json")
        assert res_pass["status"] == "completed", f"Expected completed after fixing PP SVA, got {res_pass['status']}"
        assert res_pass["audit_summary"]["passed"] is True

    print(
        f"  [OK] GRAMMAR_CORRECTNESS axis & '改得对' pillar gate passed 100% "
        f"(clean no_change + proper-noun PASS, empty-patch SVA & PP-SVA FAIL -> fix -> PASS, {len(positive_cases)} positive + {len(negative_cases)} zero-FP unit cases)!"
    )


# ---------------------------------------------------------------------------
# TEST 13: Part 1 P0 Misclassifications, Auto-Discovery, Missing Manuscript & Stale Batches
# ---------------------------------------------------------------------------
def test_part1_bootstrap_and_segmentation_p0_fixes() -> None:
    print("[Test 13] Running Part 1 P0 regression tests (glossary hints, genre, auto-discovery, missing manuscript, stale batches, DOCX merged cells, PDF page_count)...")
    scripts_dir = str(SUBMISSION_DIR / "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    from case_bootstrap import _detect_genre, _extract_json_manuscript_text, _is_glossary_filename

    # 13A: Glossary filename word-boundary & .pdf/.tex exclusion
    assert not _is_glossary_filename(Path("prediction_paper.md"))
    assert not _is_glossary_filename(Path("addiction_study.docx"))
    assert not _is_glossary_filename(Path("lifestyle_cohort.md"))
    assert not _is_glossary_filename(Path("terminology_survey.pdf"))
    assert not _is_glossary_filename(Path("style_guide.tex"))
    assert _is_glossary_filename(Path("glossary.md"))
    assert _is_glossary_filename(Path("my_dict.json"))
    assert _is_glossary_filename(Path("style_guide.md"))
    assert _is_glossary_filename(Path("project_terms.csv"))

    # Explicit primary_manuscript named style_analysis.md must NEVER be classified into glossaries
    with tempfile.TemporaryDirectory(prefix="polish_t13a_") as tmp:
        root = Path(tmp)
        in_dir, work_dir, out_dir = root / "in", root / "work", root / "out"
        in_dir.mkdir()
        write_json(in_dir / "case.json", {
            "case_id": "CASE-T13A",
            "materials": [{"path": "style_analysis.md", "role": "primary_manuscript"}],
        })
        (in_dir / "style_analysis.md").write_text("This study evaluates writing register across cohorts.\n", encoding="utf-8")
        (in_dir / "prediction_paper.md").write_text("Secondary prediction paper content.\n", encoding="utf-8")
        run_cli(["prepare", "--input-dir", str(in_dir), "--work-dir", str(work_dir), "--output-dir", str(out_dir)])
        m = read_json(work_dir / "manifest.json")
        assert Path(m["primary_manuscript"]["path"]).name == "style_analysis.md"
        assert m["glossary_files"] == [], f"Unexpected glossaries: {m['glossary_files']}"

    # 13B: _detect_genre word boundaries & journal context
    lp_en = {"primary_language": "en", "en_word_count": 30}
    for non_journal_task in (
        "Polish this excerpt about cellular senescence.",
        "Refine the solar cell efficiency paragraph.",
        "Improve the gene signature explanation.",
        "Edit this paragraph on the nature of defects in materials science.",
    ):
        g, _, amb = _detect_genre({}, non_journal_task, "Short draft text without IMRaD headings.", lp_en)
        assert g == "unspecified_default_academic" and amb is True, (
            f"False-triggered genre '{g}' on task: {non_journal_task!r}"
        )
    for journal_task in (
        "Polish this manuscript for submission to Nature.",
        "Prepare this paper for Nature Communications.",
        "Target journal: Cell",
        "Polish this draft in IEEE style.",
    ):
        g, _, amb = _detect_genre({}, journal_task, "Short draft text.", lp_en)
        assert g == "journal_paper" and amb is False, f"Missed journal_paper on task: {journal_task!r}"

    # 13C: Auto-discovery excludes readme.md, notes.md, metadata.json, schema.json from preempting .docx / .pdf
    with tempfile.TemporaryDirectory(prefix="polish_t13c_") as tmp:
        root = Path(tmp)
        in_dir, work_dir, out_dir = root / "in", root / "work", root / "out"
        in_dir.mkdir()
        write_json(in_dir / "case.json", {"case_id": "CASE-T13C"})
        (in_dir / "README.md").write_text("# Readme\nInstructions for archive.\n", encoding="utf-8")
        (in_dir / "notes.md").write_text("Internal scratch notes.\n", encoding="utf-8")
        write_json(in_dir / "metadata.json", {"version": 1})
        write_json(in_dir / "schema.json", {"type": "object"})
        (in_dir / "addiction_study.txt").write_text("Alcohol addiction study results at 24 h.\n", encoding="utf-8")
        run_cli(["prepare", "--input-dir", str(in_dir), "--work-dir", str(work_dir), "--output-dir", str(out_dir)])
        m = read_json(work_dir / "manifest.json")
        assert Path(m["primary_manuscript"]["path"]).name == "addiction_study.txt", (
            f"Metadata preempted primary manuscript: {m['primary_manuscript']['path']}"
        )

    # 13D: Missing primary manuscript + filename-like string in case.json -> NO FileNotFoundError crash!
    assert _extract_json_manuscript_text({"manuscript": "missing_paper.docx"}) == ""
    assert _extract_json_manuscript_text({"manuscript": "/input/papers/absent.pdf"}) == ""
    assert _extract_json_manuscript_text({"text": "This real inline manuscript contains experimental data."}) != ""

    with tempfile.TemporaryDirectory(prefix="polish_t13d_") as tmp:
        root = Path(tmp)
        in_dir, work_dir, out_dir = root / "in", root / "work", root / "out"
        in_dir.mkdir()
        write_json(in_dir / "case.json", {"case_id": "CASE-MISSING-13D", "manuscript": "nonexistent_manuscript.docx"})
        (in_dir / "task.md").write_text("Polish the manuscript.\n", encoding="utf-8")
        run_cli(["prepare", "--input-dir", str(in_dir), "--work-dir", str(work_dir), "--output-dir", str(out_dir)], expect_code=0)
        m = read_json(work_dir / "manifest.json")
        u = read_json(work_dir / "manuscript_units.json")
        r = read_json(out_dir / "result.json")
        assert m["parse_status"] == "failed" and m["case_status"] == "blocked"
        assert u["parse_status"] == "failed" and u["case_status"] == "blocked"
        assert r["parse_status"] == "failed" and r["case_status"] == "blocked"
        assert len(r["missing_information"]) >= 1
        assert u["stats"]["total_sentences"] == 0
        run_cli(["export", "--work-dir", str(work_dir), "--output-dir", str(out_dir), "--strict"], expect_code=1)
        run_cli(["export", "--work-dir", str(work_dir), "--output-dir", str(out_dir), "--allow-partial"], expect_code=0)
        r2 = read_json(out_dir / "result.json")
        assert r2["parse_status"] == "failed" and r2["case_status"] == "blocked"

    # 13E: Stale batch_*_polished.json cleanup on re-running prepare
    with tempfile.TemporaryDirectory(prefix="polish_t13e_") as tmp:
        root = Path(tmp)
        in_dir, work_dir, out_dir = root / "in", root / "work", root / "out"
        in_dir.mkdir()
        write_json(in_dir / "case.json", {"case_id": "CASE-STALE-13E"})
        (in_dir / "draft.md").write_text("Clean sentence one at 300 K.\n", encoding="utf-8")
        run_cli(["prepare", "--input-dir", str(in_dir), "--work-dir", str(work_dir), "--output-dir", str(out_dir)])
        stale_p = work_dir / "batches" / "batch_99_polished.json"
        write_json(stale_p, {"batch_id": "batch_99", "edits": []})
        assert stale_p.is_file()
        run_cli(["prepare", "--input-dir", str(in_dir), "--work-dir", str(work_dir), "--output-dir", str(out_dir)])
        assert not list((work_dir / "batches").glob("batch_*_polished.json")), "Stale polished batch files were not cleaned!"

    # 13F: DOCX merged table cell deduplication via id(cell._tc)
    try:
        import docx  # type: ignore
    except Exception:
        docx = None
    if docx is not None:
        with tempfile.TemporaryDirectory(prefix="polish_t13f_") as tmp:
            root = Path(tmp)
            in_dir, work_dir, out_dir = root / "in", root / "work", root / "out"
            in_dir.mkdir()
            d = docx.Document()
            d.add_paragraph("Catalyst stability remained high over 100 cycles.")
            tbl = d.add_table(rows=2, cols=2)
            merged = tbl.cell(0, 0).merge(tbl.cell(0, 1))
            merged.text = "Merged header describing all experimental trials cleanly."
            tbl.cell(1, 0).text = "A"
            tbl.cell(1, 1).text = "Observed capacity retention remained above ninety percent."
            d.save(str(in_dir / "merged.docx"))
            write_json(in_dir / "case.json", {"case_id": "CASE-DOCX-MERGE-13F"})
            run_cli(["prepare", "--input-dir", str(in_dir), "--work-dir", str(work_dir), "--output-dir", str(out_dir)])
            units = read_json(work_dir / "manuscript_units.json")
            merged_hits = [s for s in units["sentences"] if "Merged header describing" in s["original"]]
            assert len(merged_hits) == 1, f"Merged DOCX cell duplicated: found {len(merged_hits)} occurrences!"

    # 13G: Multi-page PDF page_count preserved in document_structure
    try:
        try:
            import pymupdf as fitz  # type: ignore
        except Exception:
            import fitz  # type: ignore
    except Exception:
        fitz = None
    if fitz is not None:
        with tempfile.TemporaryDirectory(prefix="polish_t13g_") as tmp:
            root = Path(tmp)
            in_dir, work_dir, out_dir = root / "in", root / "work", root / "out"
            in_dir.mkdir()
            pdf = fitz.open()
            p1 = pdf.new_page()
            p1.insert_text((72, 72), "Introduction\nFirst page describes experimental setup at 298 K.")
            p2 = pdf.new_page()
            p2.insert_text((72, 72), "Results\nSecond page summarizes stability over 200 cycles.")
            pdf.save(str(in_dir / "two_page.pdf"))
            pdf.close()
            write_json(in_dir / "case.json", {"case_id": "CASE-PDF-PAGES-13G"})
            run_cli(["prepare", "--input-dir", str(in_dir), "--work-dir", str(work_dir), "--output-dir", str(out_dir)])
            u = read_json(work_dir / "manuscript_units.json")
            r = read_json(out_dir / "result.json")
            assert u["page_count"] == 2 and u["document_structure"]["page_count"] == 2
            assert r["document_structure"]["page_count"] == 2

    print("  [OK] Part 1 P0 bootstrap & segmentation regression tests passed 100%!")


# ---------------------------------------------------------------------------
# TEST 14: Part 2 Zero False-Positive Audit Deadlocks & Terminology Calibration
# ---------------------------------------------------------------------------
def test_part2_zero_false_positive_audit_deadlocks() -> None:
    print("[Test 14] Running Part 2 audit deadlock, invariant, hedging, causation, hype & terminology regressions...")
    scripts_dir = str(SUBMISSION_DIR / "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    from audit_polishing import _is_vague_rationale, _normalize_author_year
    from common import (
        COMMON_NON_ACRONYMS,
        classify_causality,
        classify_epistemic_strength,
        detect_hype_phrases_by_severity,
        extract_invariants,
        extract_negation_scope,
        has_equivalent_morphological_negation,
        load_style_profiles,
    )
    from lock_terminology import _parse_glossary_file, _parse_markdown_glossary_tables

    # 14A: Negation / bound exclusions & morphological equivalences
    assert not extract_negation_scope("It goes without saying that catalysts degrade.")["has_negation"]
    assert not extract_negation_scope("Sample No. 3 exhibited stable output.")["has_negation"]
    assert not extract_negation_scope("This method not only lowers cost but also improves yield.")["has_negation"]
    assert "RESTRICT_ONLY" not in extract_negation_scope("This method not only lowers cost but also improves yield.")["scope_families"]
    assert "BOUND_MAX" not in extract_negation_scope("This review provides an up to date overview up to now.")["scope_families"]
    assert "BOUND_MAX" in extract_negation_scope("The catalyst remained stable up to 500 cycles.")["scope_families"]
    assert not extract_negation_scope("不同样品在高温下表现稳定。")["has_negation"]
    assert has_equivalent_morphological_negation("The data were not consistent with theory.", "The data were inconsistent with theory.")
    assert has_equivalent_morphological_negation("Our measurements did not agree with prior reports.", "Our measurements disagreed with prior reports.")
    assert has_equivalent_morphological_negation("The sample size was not sufficient for inference.", "The sample size was insufficient for inference.")
    assert not has_equivalent_morphological_negation("The data were not consistent with theory.", "The data were consistent with theory.")

    # 14B: Scientific hype exclusions + 'totally' downgraded to WARNING
    jp_prof = load_style_profiles()["profiles"]["journal_paper"]
    zh_prof = load_style_profiles()["profiles"]["chinese_academic"]
    for sci_sent in (
        "We imaged the lattice using super-resolution microscopy.",
        "The super-hydrophobic coating prevented icing on the super-lattice.",
    ):
        hc = detect_hype_phrases_by_severity(sci_sent, jp_prof)
        assert hc["error"] == [] and hc["warning"] == [], f"False hype on {sci_sent!r}: {hc}"
    for zh_sci in ("超级电容器件表现出良好循环性。", "该模拟运行在超级计算平台上。", "镍基超级合金在高温下保持稳定。"):
        hc = detect_hype_phrases_by_severity(zh_sci, zh_prof)
        assert hc["error"] == [], f"False ZH hype on {zh_sci!r}: {hc}"
    assert detect_hype_phrases_by_severity("这个效果超级好。", zh_prof)["error"] == ["超级"]
    tot_hc = detect_hype_phrases_by_severity("Let X be a totally ordered metric space.", jp_prof)
    assert tot_hc["error"] == [] and tot_hc["warning"] == ["totally"]

    # 14C: Causation & hedging exclusions
    for non_causal in (
        "The results in Table 1 summarize all experimental trials.",
        "The results in Fig. 2 are shown below.",
        "The results in Section 3 match theoretical bounds.",
        "The band gap was determined by UV-Vis spectroscopy.",
        "Rate constants were determined from Arrhenius fits.",
        "Crystal structure was determined using XRD.",
        "We proposed a data-driven estimator for all-cause mortality.",
        "本研究采用数据驱动的模型分析光谱特征。",
    ):
        c = classify_causality(non_causal)
        assert c["class"] == "none", f"False causality on {non_causal!r}: {c}"

    for non_hedged in (
        "Samples were collected in May 2023 and again in May.",
        "May 2024 marked the end of enrollment.",
        "我们尽可能降低了测量噪声。",
        "We performed control assays to validate the protocol.",
        "Additional DFT runs were conducted to verify the pathway.",
        "This study aims to establish a unified benchmark.",
    ):
        ep = classify_epistemic_strength(non_hedged)
        assert ep["tier"] == 0, f"False hedging tier on {non_hedged!r}: {ep}"

    # 14D: Numeric / unit / citation / math conservation
    inv_u1 = extract_invariants("Power density reached 24.5 mW cm^-2.")
    inv_u2 = extract_invariants("Power density reached 24.5 mW/cm^2.")
    assert inv_u1["units"] == inv_u2["units"] and inv_u1["numbers"] == inv_u2["numbers"]

    inv_d1 = extract_invariants("Significance reached p < .05 with error 1e-4 for 2-D and 3-D films.")
    inv_d2 = extract_invariants("Significance reached p < 0.05 with error 10^-4 for 2D and 3D films.")
    inv_d3 = extract_invariants("Significance reached p < 0.05 with error 10^{-4} for 2D and 3D films.")
    inv_d4 = extract_invariants("Significance reached p < 0.05 with error 10⁻⁴ for 2D and 3D films.")
    assert inv_d1["numbers"] == inv_d2["numbers"] == inv_d3["numbers"] == inv_d4["numbers"]
    assert inv_d1["p_values"] == inv_d2["p_values"]

    assert _normalize_author_year("Smith et al., 2020") == _normalize_author_year("Smith et al. 2020")
    assert _normalize_author_year("Smith et al., 2020") == _normalize_author_year("Smith et al, 2020")
    assert _normalize_author_year("Wang & Li, 2021") == _normalize_author_year("Wang and Li 2021")

    inv_c1 = extract_invariants("Prior work \\cite{wang2023} observed $p<0.05$.")
    inv_c2 = extract_invariants("Prior work \\citep{wang2023} observed $p < 0.05$.")
    inv_c3 = extract_invariants("Prior work \\citet{wang2023} observed $p < 0.05$.")
    assert inv_c1["critical_latex_macros"] == inv_c2["critical_latex_macros"] == inv_c3["critical_latex_macros"]
    assert inv_c1["math_spans"] == inv_c2["math_spans"] == inv_c3["math_spans"]

    # 14E: Terminology lock, COMMON_NON_ACRONYMS, rationale & short-sentence over-rewrite
    for tok in ("CO2", "H2O", "DNA", "RNA", "NMR", "XRD", "SEM", "TEM", "XPS", "DFT", "AI", "ML", "LLM"):
        assert tok in COMMON_NON_ACRONYMS, f"Missing '{tok}' in COMMON_NON_ACRONYMS"
    md_tbl = "| Concept | Preferred | Forbidden |\n| --- | --- | --- |\n| power density | mW cm^-2 | mW/cm^2, mW·cm-2 |\n"
    parsed_tbl = _parse_markdown_glossary_tables(md_tbl, "test")
    assert "mW/cm^2" in parsed_tbl[0]["forbidden_variants"], f"Slash split broke mW/cm^2: {parsed_tbl}"
    with tempfile.TemporaryDirectory(prefix="polish_t14_gloss_") as gtmp:
        gp = Path(gtmp) / "glossary.txt"
        gp.write_text("- metal-organic framework -> MOF\n- power density: mW/cm^2\n", encoding="utf-8")
        g_entries = _parse_glossary_file(gp)
        assert g_entries[0]["concept"] == "metal-organic framework" and g_entries[0]["preferred_form"] == "MOF"
        assert g_entries[1]["preferred_form"] == "mW/cm^2"

    assert not _is_vague_rationale("Fixed 'shows' -> 'show'")
    assert not _is_vague_rationale("Removed 'amazing'")
    assert _is_vague_rationale("improved flow")

    # 14F: End-to-end audit pass across ALL Part 2 fixes (morphological neg, Tier 5->3 hype softening, auto-mined hyphen WARNING, Gray et al. WARNING, 'totally' WARNING, short <10 token edit WARNING, concise rationale)
    with tempfile.TemporaryDirectory(prefix="polish_t14f_") as tmp:
        root = Path(tmp)
        in_dir, work_dir, out_dir = root / "in", root / "work", root / "out"
        in_dir.mkdir()
        write_json(in_dir / "case.json", {"case_id": "CASE-T14F", "target_genre": "journal_paper", "spelling_standard": "UK"})
        (in_dir / "draft.md").write_text(
            "The high-temperature catalyst operated at high temperature and high-temperature stability held. "
            "Gray et al. (2020) studied a totally ordered 2-D lattice at 24.5 mW cm^-2 ($p<0.05$). "
            "These data were not consistent with theory. "
            "It goes without saying that this undoubtedly proves high yield. "
            "This film is good.\n",
            encoding="utf-8",
        )
        run_cli(["prepare", "--input-dir", str(in_dir), "--work-dir", str(work_dir), "--output-dir", str(out_dir)])
        units = read_json(work_dir / "manuscript_units.json")
        s_list = units["sentences"]
        patch_edits = [
            {
                "sent_id": s_list[1]["sent_id"],
                "polished": "Gray et al. (2020) studied a totally ordered 2D lattice at 24.5 mW/cm^2 ($p < 0.05$).",
                "edit_types": ["formatting_markup"],
                "rationale": "Unified '2-D' -> '2D' and 'mW cm^-2' -> 'mW/cm^2'.",
                "needs_author_confirmation": False,
            },
            {
                "sent_id": s_list[2]["sent_id"],
                "polished": "These data were inconsistent with theory.",
                "edit_types": ["conciseness_redundancy"],
                "rationale": "Replaced 'not consistent' -> 'inconsistent'.",
                "needs_author_confirmation": False,
            },
            {
                "sent_id": s_list[3]["sent_id"],
                "polished": "This indicates high yield.",
                "edit_types": ["hype_removal", "register_academic_tone"],
                "rationale": "Removed 'It goes without saying' and softened 'undoubtedly proves' -> 'indicates'.",
                "needs_author_confirmation": True,
                "confirmation_note": "Softened Tier 5 hype claim to Tier 3.",
            },
            {
                "sent_id": s_list[4]["sent_id"],
                "polished": "The thin coating exhibits strong stability.",
                "edit_types": ["register_academic_tone"],
                "rationale": "Replaced 'is good' -> 'exhibits strong stability'.",
                "needs_author_confirmation": False,
            },
        ]
        write_json(work_dir / "patch14.json", {"edits": patch_edits})
        run_cli(["apply-edits", "--work-dir", str(work_dir), "--edits-file", str(work_dir / "patch14.json")])
        run_cli(["audit", "--work-dir", str(work_dir), "--strict"], expect_code=0)
        aud = read_json(work_dir / "audit_report.json")
        assert aud["passed"] is True and aud["summary"]["critical_count"] == 0 and aud["summary"]["error_count"] == 0
        warn_codes = {d["code"] for d in aud["defects"] if d["severity"] == "WARNING"}
        assert "TERMINOLOGY_DRIFT" in warn_codes
        assert "SPELLING_STANDARD_VIOLATION" in warn_codes
        assert "RESIDUAL_HYPE_OR_COLLOQUIALISM" in warn_codes
        assert "HIGH_EDIT_RATIO_REVIEW" in warn_codes
        assert "UNJUSTIFIED_OVER_REWRITE" not in {d["code"] for d in aud["defects"]}

    print("  [OK] Part 2 zero false-positive audit deadlock & calibration regressions passed 100%!")


# ---------------------------------------------------------------------------
# TEST 15: Part 3 Export Mirrored Refresh & DOCX Formatting Run Preservation
# ---------------------------------------------------------------------------
def test_part3_export_refresh_and_docx_formatting() -> None:
    print("[Test 15] Running Part 3 mirrored export refresh & DOCX run-formatting preservation tests...")

    # 15A: Repeated export always refreshes mirrored requested output files
    with tempfile.TemporaryDirectory(prefix="polish_t15a_") as tmp:
        root = Path(tmp)
        in_dir, work_dir, out_dir = root / "in", root / "work", root / "out"
        in_dir.mkdir()
        write_json(in_dir / "case.json", {"case_id": "CASE-T15A", "target_genre": "journal_paper"})
        (in_dir / "task.md").write_text("Save polished text to /app/output/final_clean.md.\n", encoding="utf-8")
        (in_dir / "draft.md").write_text("The samples shows high stability at 300 K.\n", encoding="utf-8")
        run_cli(["prepare", "--input-dir", str(in_dir), "--work-dir", str(work_dir), "--output-dir", str(out_dir)])
        sid = read_json(work_dir / "manuscript_units.json")["sentences"][0]["sent_id"]

        write_json(work_dir / "p1.json", {"edits": [{
            "sent_id": sid,
            "polished": "The samples show high stability at 300 K.",
            "edit_types": ["grammar_agreement"],
            "rationale": "Fixed 'shows' -> 'show'.",
        }]})
        run_cli(["apply-edits", "--work-dir", str(work_dir), "--edits-file", str(work_dir / "p1.json")])
        run_cli(["export", "--work-dir", str(work_dir), "--output-dir", str(out_dir), "--strict"], expect_code=0)
        assert "show high stability" in (out_dir / "final_clean.md").read_text(encoding="utf-8")

        write_json(work_dir / "p2.json", {"edits": [{
            "sent_id": sid,
            "polished": "The samples exhibited high stability at 300 K.",
            "edit_types": ["grammar_agreement", "tense_voice"],
            "rationale": "Changed 'shows' -> 'exhibited'.",
        }]})
        run_cli(["apply-edits", "--work-dir", str(work_dir), "--edits-file", str(work_dir / "p2.json")])
        run_cli(["export", "--work-dir", str(work_dir), "--output-dir", str(out_dir), "--strict"], expect_code=0)
        refreshed = (out_dir / "final_clean.md").read_text(encoding="utf-8")
        assert "exhibited high stability" in refreshed, f"Mirrored file was NOT refreshed on repeated export: {refreshed!r}"

    # 15B: DOCX unmodified paragraphs preserve italic, superscript, subscript runs
    try:
        import docx  # type: ignore
    except Exception:
        docx = None
    if docx is not None:
        with tempfile.TemporaryDirectory(prefix="polish_t15b_") as tmp:
            root = Path(tmp)
            in_dir, work_dir, out_dir = root / "in", root / "work", root / "out"
            in_dir.mkdir()
            d = docx.Document()
            p_keep = d.add_paragraph()
            r1 = p_keep.add_run("Measurements of ")
            r2 = p_keep.add_run("in situ")
            r2.italic = True
            r3 = p_keep.add_run(" H")
            r4 = p_keep.add_run("2")
            r4.font.subscript = True
            r5 = p_keep.add_run("O at 10")
            r6 = p_keep.add_run("-4")
            r6.font.superscript = True
            r7 = p_keep.add_run(" bar remained steady.")
            d.add_paragraph("The electrodes was tested under argon.")
            d.save(str(in_dir / "formatted.docx"))

            write_json(in_dir / "case.json", {"case_id": "CASE-T15B", "target_genre": "journal_paper"})
            run_cli(["prepare", "--input-dir", str(in_dir), "--work-dir", str(work_dir), "--output-dir", str(out_dir)])
            units = read_json(work_dir / "manuscript_units.json")
            s_edit = next(s for s in units["sentences"] if "electrodes was" in s["original"])
            write_json(work_dir / "p_docx.json", {"edits": [{
                "sent_id": s_edit["sent_id"],
                "polished": "The electrodes were tested under argon.",
                "edit_types": ["grammar_agreement"],
                "rationale": "Fixed 'was' -> 'were'.",
            }]})
            run_cli(["apply-edits", "--work-dir", str(work_dir), "--edits-file", str(work_dir / "p_docx.json")])
            run_cli(["export", "--work-dir", str(work_dir), "--output-dir", str(out_dir), "--strict"], expect_code=0)

            reloaded = docx.Document(str(out_dir / "polished_manuscript.docx"))
            p0_runs = reloaded.paragraphs[0].runs
            assert any(r.text == "in situ" and r.italic for r in p0_runs), "Italic run lost in unmodified DOCX paragraph!"
            assert any(r.text == "2" and r.font.subscript for r in p0_runs), "Subscript run lost in unmodified DOCX paragraph!"
            assert any(r.text == "-4" and r.font.superscript for r in p0_runs), "Superscript run lost in unmodified DOCX paragraph!"
            assert reloaded.paragraphs[1].text == "The electrodes were tested under argon."

    print("  [OK] Part 3 mirrored export refresh & DOCX run-formatting preservation passed 100%!")


# ---------------------------------------------------------------------------
# TEST 16: Part 4 Contract Integrity, Two-Tier Leak Detection, 10-Item Verification & Decoupled State
# ---------------------------------------------------------------------------
def test_part4_contract_state_verification_and_structure() -> None:
    print("[Test 16] Running Part 4 contract integrity, zero-FP ZH/EN prose, nested TBD blocking, 10-item verification & document_structure tests...")
    scripts_dir = str(SUBMISSION_DIR / "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    from common import _is_strict_placeholder_value, find_contract_placeholder_leaks

    # 16A: Two-tier sentinel unit assertions (lists/dicts recurse with any(...), zero FP on real ZH/EN prose)
    assert _is_strict_placeholder_value(None)
    assert _is_strict_placeholder_value("   ")
    assert _is_strict_placeholder_value("TBD")
    assert _is_strict_placeholder_value("TODO: complete later")
    assert _is_strict_placeholder_value("FIXME")
    assert _is_strict_placeholder_value("<your_summary>")
    assert _is_strict_placeholder_value("Value is {{placeholder}}")
    assert _is_strict_placeholder_value("pass|fail")
    assert _is_strict_placeholder_value("string")
    assert _is_strict_placeholder_value("请填写总结")
    assert _is_strict_placeholder_value("待补充实验依据")
    assert _is_strict_placeholder_value(["ok", "TBD"])
    assert _is_strict_placeholder_value({"good": "verified", "nested": {"note": "待填写"}})
    assert not _is_strict_placeholder_value("本文已完成语言润色与术语统一，保留了全部数值与限定强度。")
    assert not _is_strict_placeholder_value("Polished manuscript summary preserving p = 0.032 and hedging.")
    assert not _is_strict_placeholder_value("preserve-me-exact")

    with tempfile.TemporaryDirectory(prefix="polish_t16_") as tmp:
        root = Path(tmp)
        in_dir, work_dir, out_dir = root / "in", root / "work", root / "out"
        in_dir.mkdir()
        contract_obj = {
            "case_id": "CASE-T16-CONTRACT",
            "zh_summary": "请填写中文润色总结说明",
            "en_summary": "summary of key revisions",
            "nested_checks": ["string"],
            "literal_marker": "preserve-me-exact",
            "audit_passed": "boolean",
        }
        write_json(in_dir / "case.json", {
            "case_id": "CASE-T16-CONTRACT",
            "target_genre": "journal_paper",
            "output_contract": contract_obj,
        })
        (in_dir / "task.md").write_text("Polish this manuscript and populate all contract fields.\n", encoding="utf-8")
        (in_dir / "draft.md").write_text(
            "## Introduction\n\n"
            "As shown in Fig. 1 and Table 1, the film displays $E_g = 2.15\\text{ eV}$ [1].\n\n"
            "## Results\n\n"
            "The results shows 95.4% retention over 500 cycles (p = 0.012).\n",
            encoding="utf-8",
        )

        # Bootstrap checkpoint MUST NEVER be "completed"
        run_cli(["prepare", "--input-dir", str(in_dir), "--work-dir", str(work_dir), "--output-dir", str(out_dir)])
        boot_res = read_json(out_dir / "result.json")
        assert boot_res["parse_status"] == "ok"
        assert boot_res["case_status"] != "completed" and boot_res["case_status"] == "partial"
        assert boot_res["verification"]["total_checks"] == 10
        assert boot_res["literal_marker"] == "preserve-me-exact"

        # Fix the grammar defect cleanly
        units = read_json(work_dir / "manuscript_units.json")
        s_fix = next(s for s in units["sentences"] if "results shows" in s["original"])
        write_json(work_dir / "patch16.json", {"edits": [{
            "sent_id": s_fix["sent_id"],
            "polished": "The results show 95.4% retention over 500 cycles (p = 0.012).",
            "edit_types": ["grammar_agreement"],
            "rationale": "Fixed 'shows' -> 'show' while preserving 95.4%, 500 cycles, and p = 0.012.",
        }]})
        run_cli(["apply-edits", "--work-dir", str(work_dir), "--edits-file", str(work_dir / "patch16.json")])
        run_cli(["audit", "--work-dir", str(work_dir), "--strict"], expect_code=0)

        # 16B: Untouched template default + nested ["ok", "TBD"] -> BLOCKED under --strict (exit 1), honest "partial" under --allow-partial (exit 0)
        bad_cv = work_dir / "bad_cv.json"
        write_json(bad_cv, {
            "zh_summary": "本文已完成语言润色，保留全部数值。",
            "en_summary": "summary of key revisions",  # untouched template default!
            "nested_checks": ["ok", "TBD"],            # nested strict placeholder!
        })
        proc_strict = run_cli(
            ["export", "--work-dir", str(work_dir), "--output-dir", str(out_dir), "--contract-values", str(bad_cv), "--strict"],
            expect_code=1,
        )
        res_bad = read_json(out_dir / "result.json")
        assert res_bad["status"] == "partial" and res_bad["case_status"] == "partial"
        assert "status=partial" in proc_strict.stdout and "case_status=partial" in proc_strict.stdout
        assert res_bad["verification"]["status"] == "fail" and res_bad["verification"]["passed"] is False
        assert res_bad["verification"]["output_contract_integrity"]["status"] == "fail"
        assert res_bad["verification"]["checks"]["output_contract_integrity"]["status"] == "fail"
        assert res_bad["audit_summary"]["passed"] is False
        assert res_bad["audit_passed"] is False
        assert any(u.get("category") == "output_contract_placeholder_leak" for u in res_bad["uncertainty"])
        assert len(res_bad["missing_information"]) >= 2

        proc_allow = run_cli(
            ["export", "--work-dir", str(work_dir), "--output-dir", str(out_dir), "--contract-values", str(bad_cv), "--allow-partial"],
            expect_code=0,
        )
        assert "status=partial" in proc_allow.stdout
        assert read_json(out_dir / "result.json")["case_status"] == "partial"

        # 16C: Genuine Chinese & English prose via --contract-values -> 0 false positives, --strict exits 0!
        good_cv = work_dir / "good_cv.json"
        write_json(good_cv, {
            "zh_summary": "本研究稿件已完成最小化语言润色：修正了结果段主谓一致错误，完整保留了数值、单位、公式与引用。",
            "en_summary": "Minimal copyediting corrected subject-verb agreement in Results while preserving all numbers, equations, and citations.",
            "nested_checks": ["invariants verified", "terminology consistent"],
        })
        proc_ok = run_cli(
            ["export", "--work-dir", str(work_dir), "--output-dir", str(out_dir), "--contract-values", str(good_cv), "--strict"],
            expect_code=0,
        )
        res_ok = read_json(out_dir / "result.json")
        assert "status=completed" in proc_ok.stdout and "case_status=completed" in proc_ok.stdout
        assert res_ok["parse_status"] == "ok"
        assert res_ok["status"] == "completed" and res_ok["case_status"] == "completed"
        assert res_ok["literal_marker"] == "preserve-me-exact"
        assert res_ok["audit_summary"]["passed"] is True and res_ok["audit_passed"] is True
        assert res_ok["verification"]["status"] == "pass" and res_ok["verification"]["passed"] is True
        assert res_ok["verification"]["total_checks"] == 10 and res_ok["verification"]["passed_checks"] == 10
        assert res_ok["verification"]["output_contract_integrity"]["status"] == "pass"
        assert not find_contract_placeholder_leaks(res_ok, contract_obj)

        ds = res_ok["document_structure"]
        assert ds["format"] == "markdown" and ds["encoding"] == "utf-8"
        assert ds["sentence_count"] >= 2 and ds["block_count"] >= 2
        assert ds["figure_count"] >= 1 and ds["table_count"] >= 1 and ds["equation_count"] >= 1 and ds["citation_count"] >= 1
        assert len(ds["sections"]) >= 2 and all("sent_id_range" in sec for sec in ds["sections"])

    print("  [OK] Part 4 contract integrity, zero-FP ZH/EN prose, 10-item verification ledger & document_structure passed 100%!")


def main() -> int:
    test_markdown_e2e_and_8class_fault_injection()
    test_latex_roundtrip()
    test_docx_roundtrip_and_preview()
    test_chinese_academic_polishing()
    test_edge_cases_conflicts_and_acronyms()
    test_stress_matrix()
    test_v3_sparse_apply_edits_and_4pillar_audit()
    test_v3_output_contract_flat_schema_and_mirroring()
    test_v3_polymorphic_jats_xml_and_material_json()
    test_v31_adversarial_defenses()
    test_grammar_correctness_pillar_gate()
    test_part1_bootstrap_and_segmentation_p0_fixes()
    test_part2_zero_false_positive_audit_deadlocks()
    test_part3_export_refresh_and_docx_formatting()
    test_part4_contract_state_verification_and_structure()
    test_harbor_submission_compliance()
    print("\nALL 16 TEST SUITES PASSED 100%!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
