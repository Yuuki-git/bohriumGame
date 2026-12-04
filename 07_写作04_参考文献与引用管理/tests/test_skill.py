#!/usr/bin/env python3
"""Comprehensive end-to-end automated test suite & Harbor compliance auditor for Challenge 07."""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Tuple

CHALLENGE_ROOT = Path(__file__).resolve().parent.parent
SUBMISSION_DIR = CHALLENGE_ROOT / "submission"
WORKFLOW_SCRIPT = SUBMISSION_DIR / "scripts" / "citation_workflow.py"


def run_cli(args: List[str], expect_ok: bool = True, *, script: Path = WORKFLOW_SCRIPT) -> Tuple[int, str, str]:
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONUTF8"] = "1"
    cmd = [sys.executable, "-B", str(script)] + args
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", env=env)
    if expect_ok and proc.returncode != 0:
        raise AssertionError(
            f"CLI failed (rc={proc.returncode}): {' '.join(cmd)}\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
        )
    return proc.returncode, proc.stdout, proc.stderr


def build_synthetic_case(input_dir: Path) -> None:
    input_dir.mkdir(parents=True, exist_ok=True)

    # 1. case.json with custom output_contract fields to verify preservation
    case_json = {
        "case_id": "test-case-citation-07",
        "title": "Synthetic Multi-Format Citation & Deduplication Benchmark",
        "target_style": "gbt7714_numeric",
        "notation_mode": "bracket_numeric",
        "output_contract": {
            "contract_version": "2026.1",
            "domain": "scientific_writing",
            "custom_evaluator_tag": "preserve_me_exact",
            "required_fields": [
                "case_id",
                "status",
                "primary_manuscript_output",
                "bibliography_output",
                "sources",
                "uncertainty",
                "change_records",
            ],
        },
    }
    (input_dir / "case.json").write_text(json.dumps(case_json, ensure_ascii=False, indent=2), encoding="utf-8")

    (input_dir / "task.md").write_text(
        "# Task\n"
        "Deduplicate the mixed bibliography (.bib, .ris, .enw, CNKI .txt), upgrade preprints to published versions, "
        "protect homonymous authors (Zhang, Wei 2022 vs 2023) from false merges, insert a claim-level citation for the "
        "94.6% catalysis benchmark, remove dangling [99], compress ranges [1,2,3]->[1-3], format in GB/T 7714-2015, "
        "and verify claim-to-reference alignment.\n",
        encoding="utf-8",
    )

    # 2. BibTeX library (.bib):
    #   - smith2022 (has abstract, missing pages -> RIS supplies pages!)
    #   - chen2024_pub (published version of arXiv:2304.09876 -> merges with ENW preprint!)
    #   - zhang2022_catalysis (Zhang, Wei 2022 — distinct paper #1)
    #   - zhang2023_battery (Zhang, Wei 2023 — distinct paper #2, MUST NOT MERGE with zhang2022!)
    #   - incomplete_2021 (missing volume/pages + invalid DOI syntax)
    #   - fake_placeholder (suspected fabricated entry — never cited in clean run)
    bib_content = r"""
@article{smith2022gnn,
  author = {Smith, John A. and Lee, Kevin and Brown, Alice and Davis, Robert},
  title = {Graph Attention Potentials for Molecular Dynamics},
  journal = {Journal of Chemical Theory and Computation},
  year = {2022},
  volume = {18},
  number = {4},
  doi = {10.1021/acs.jctc.2c00111},
  abstract = {Graph attention neural potentials accelerate molecular dynamics simulations with sub-meV force errors across organic liquids.}
}

@article{chen2024equivariant_pub,
  author = {Chen, Mei and Wang, Hao and Liu, Yang},
  title = {Equivariant Diffusion Models for Crystal Structure Generation},
  journal = {Nature Machine Intelligence},
  year = {2024},
  volume = {6},
  number = {2},
  pages = {180--192},
  doi = {10.1038/s42256-024-00801-2},
  eprint = {2304.09876},
  archivePrefix = {arXiv},
  abstract = {Equivariant diffusion models generate thermodynamically stable inorganic crystal structures with high symmetry fidelity.}
}

@article{zhang2022catalysis,
  author = {Zhang, Wei and Zhao, Jun},
  title = {Active Learning for Electrocatalytic CO2 Reduction Benchmarks},
  journal = {ACS Catalysis},
  year = {2022},
  volume = {12},
  number = {7},
  pages = {4110--4121},
  doi = {10.1021/acscatal.2c00555},
  abstract = {Active learning workflows achieve 94.6% selectivity screening accuracy on electrocatalytic CO2 reduction benchmarks.}
}

@article{zhang2023battery,
  author = {Zhang, Wei and Sun, Qiang},
  title = {Solid-State Electrolyte Ion Transport Modeling via Continuum Elasticity},
  journal = {Journal of Power Sources},
  year = {2023},
  volume = {560},
  pages = {232688},
  doi = {10.1016/j.jpowsour.2023.232688},
  abstract = {Continuum elasticity coupled with lithium ion transport explains dendrite suppression in solid-state battery electrolytes.}
}

@article{incomplete2021ref,
  author = {Miller, Sarah},
  title = {Sparse Descriptor Selection in Polymer Informatics},
  journal = {Computational Materials Science},
  year = {2021},
  doi = {10.invalid/bad doi syntax},
  abstract = {Sparse descriptor selection improves generalization in polymer informatics benchmarks.}
}

@article{fake2099placeholder,
  author = {Doe, Placeholder},
  title = {Placeholder Study TBD on Universal Materials},
  journal = {Journal of TBD},
  year = {2099},
  doi = {10.0000/fake-doi-0000}
}
"""
    (input_dir / "library_main.bib").write_text(bib_content.strip() + "\n", encoding="utf-8")

    # 3. RIS library (.ris):
    #   - Exact DOI duplicate of smith2022 (supplies missing pages 2210-2224!)
    #   - English counterpart of bilingual CNKI paper (with same DOI & translated title!)
    ris_content = """TY  - JOUR
ID  - ris_smith2022
TI  - Graph Attention Potentials for Molecular Dynamics
AU  - Smith, John A.
AU  - Lee, Kevin
AU  - Brown, Alice
AU  - Davis, Robert
JF  - Journal of Chemical Theory and Computation
PY  - 2022
VL  - 18
IS  - 4
SP  - 2210
EP  - 2224
DO  - https://doi.org/10.1021/acs.jctc.2c00111
ER  - 

TY  - JOUR
ID  - ris_bilingual_en
TI  - Multi-Scale Graph Neural Networks for Molecular Property Prediction
TT  - 基于多尺度图神经网络的分子性质预测
AU  - Li, Ming
AU  - Wang, Fang
AU  - Zhou, Tao
AU  - Wu, Lin
JF  - Chinese Journal of Computers
PY  - 2023
VL  - 46
IS  - 5
SP  - 1020
EP  - 1035
DO  - 10.11897/SP.J.1016.2023.01020
AB  - Multi-scale graph neural networks fuse atomic and motif-level representations for accurate molecular property prediction.
ER  - 
"""
    (input_dir / "library_scopus.ris").write_text(ris_content, encoding="utf-8")

    # 4. EndNote ENW (.enw):
    #   - Preprint version of chen2024_pub (arXiv:2304.09876 -> MUST merge into chen2024_pub!)
    #   - Conference paper (to verify [C] formatting!)
    enw_content = """%0 Electronic Article
%F enw_chen2023_preprint
%T Equivariant Diffusion Models for Crystal Structure Generation
%A Chen, Mei
%A Wang, Hao
%A Liu, Yang
%J arXiv preprint arXiv:2304.09876
%D 2023
%U https://arxiv.org/abs/2304.09876
%X Preprint version introducing equivariant diffusion for crystal generation.

%0 Conference Paper
%F enw_patel2021_conf
%T Benchmarking Force Fields on Periodic Interfaces
%A Patel, Ravi
%A Kim, Jihoon
%B Proceedings of the International Conference on Learning Representations (ICLR)
%D 2021
%P 112-125
%R 10.48550/iclr.2021.0042
%X Systematic benchmark of machine learning force fields on periodic solid-liquid interfaces.
"""
    (input_dir / "library_endnote.enw").write_text(enw_content, encoding="utf-8")

    # 5. CNKI Refworks (.txt):
    #   - Chinese version of bilingual paper (merges with ris_bilingual_en! Has 4 Chinese authors -> GB/T 7714 uses '等'!)
    cnki_content = """RT Journal Article
SR 1
ID cnki_liming2023
A1 李明;王芳;周涛;吴林
T1 基于多尺度图神经网络的分子性质预测
T2 Multi-Scale Graph Neural Networks for Molecular Property Prediction
JF 计算机学报
YR 2023
VO 46
IS 5
OP 1020-1035
DO 10.11897/SP.J.1016.2023.01020
LA 中文;
AB 本文提出基于多尺度图神经网络的分子性质预测模型，融合原子级与官能团级特征显著提升分子性质预测精度。
"""
    (input_dir / "library_cnki.txt").write_text(cnki_content, encoding="utf-8")

    # 6. Manuscript (.md) with intentional issues to fix:
    #   - Out-of-order: [3] appears before [1]
    #   - Duplicate-pointing: [2] (preprint) and [4] (published) point to the SAME canonical paper!
    #   - Claim lacking citation: "active learning workflows achieve 94.6% selectivity screening accuracy on electrocatalytic CO2 reduction benchmarks" -> insert zhang2022catalysis!
    #   - Dangling fabricated citation [99] -> delete!
    #   - Multi-citation [1, 2, 3] -> after sync becomes 3 consecutive refs compressed to [1-3]!
    #   - Homonymous author distinct paper cited separately ([5] Zhang, Wei 2023 solid-state battery)
    #   - Figure caption citation + Appendix citation
    manuscript_md = """# 多尺度图神经网络与催化材料建模进展

## 1. 引言

近年来，多尺度图神经网络通过融合原子级与官能团级特征显著提升了分子性质预测精度 [3]。同时，图注意力神经势函数在有机液体分子动力学模拟中实现了亚毫电子伏级力场误差 [1]。已有研究报道，主动学习流程在电催化二氧化碳还原基准上实现了94.6%的选择性筛选准确率。此外，等变扩散模型已被用于生成热力学稳定的无机晶体结构 [2, 4]，而某些未经核实的网络传言亦曾被误引 [99]。

## 2. 方法与对比

我们在固态电解质离子传输连续体弹性建模任务中对比了现有方法 [5]，并结合周期性界面力场基准 [6] 验证了多类主流模型 [1, 2, 3]。

Figure 1. 不同图神经网络力场与多尺度模型在基准数据集上的误差分布对比 [1, 3]。

## 3. 结果与讨论

本研究提出的统一基准测试流程在多项指标上保持稳定表现。

## 参考文献

[1] Smith J A, Lee K, Brown A, et al. Graph Attention Potentials for Molecular Dynamics[J]. Journal of Chemical Theory and Computation, 2022, 18(4): 2210-2224. DOI: 10.1021/acs.jctc.2c00111.

[2] Chen M, Wang H, Liu Y. Equivariant Diffusion Models for Crystal Structure Generation[EB/OL]. arXiv:2304.09876. (2023).

[3] 李明, 王芳, 周涛, 等. 基于多尺度图神经网络的分子性质预测[J]. 计算机学报, 2023, 46(5): 1020-1035. DOI: 10.11897/SP.J.1016.2023.01020.

[4] Chen M, Wang H, Liu Y. Equivariant Diffusion Models for Crystal Structure Generation[J]. Nature Machine Intelligence, 2024, 6(2): 180-192. DOI: 10.1038/s42256-024-00801-2.

[5] Zhang W, Sun Q. Solid-State Electrolyte Ion Transport Modeling via Continuum Elasticity[J]. Journal of Power Sources, 2023, 560: 232688. DOI: 10.1016/j.jpowsour.2023.232688.

[6] Patel R, Kim J. Benchmarking Force Fields on Periodic Interfaces[C]//ICLR. 2021: 112-125.

## 附录 A

附录中的补充参数表沿用了固态电解质建模的弹性模量假设 [5]。
"""
    (input_dir / "manuscript.md").write_text(manuscript_md.strip() + "\n", encoding="utf-8")


def test_full_lifecycle_and_fault_injection() -> None:
    print("[TEST 1] Multi-format parsing, explainable dedup, fault injection, sync, audit & export...")
    with tempfile.TemporaryDirectory(prefix="cite_test_") as tmp:
        root = Path(tmp)
        input_dir = root / "input"
        work_dir = root / "work"
        output_dir = root / "output"
        build_synthetic_case(input_dir)

        # --- Stage 1: prepare ---
        run_cli(["prepare", "--input-dir", str(input_dir), "--work-dir", str(work_dir), "--output-dir", str(output_dir)])

        # Verify early partial checkpoint exists and preserves output_contract
        early_res = json.loads((output_dir / "result.json").read_text(encoding="utf-8"))
        assert early_res["status"] == "partial", f"Expected early status 'partial', got {early_res['status']}"
        assert early_res["case_id"] == "test-case-citation-07"
        assert early_res["custom_evaluator_tag"] == "preserve_me_exact"
        assert early_res["output_contract"]["contract_version"] == "2026.1"

        # Verify multi-format parsing & explainable deduplication
        raw_snap = json.loads((work_dir / "library_raw_snapshot.json").read_text(encoding="utf-8"))
        canon = json.loads((work_dir / "library_canonical.json").read_text(encoding="utf-8"))
        dedup = json.loads((work_dir / "dedup_decisions.json").read_text(encoding="utf-8"))
        meta = json.loads((work_dir / "metadata_audit.json").read_text(encoding="utf-8"))
        analysis = json.loads((work_dir / "manuscript_analysis.json").read_text(encoding="utf-8"))

        # Raw records: 6 bib + 2 ris + 2 enw + 1 cnki = 11 raw records
        # Merges: smith2022 (bib+ris), chen2024 (bib+enw preprint), bilingual liming2023 (cnki+ris) => 3 duplicates collapsed => 8 canonical records!
        assert raw_snap["raw_count"] == 11, f"Expected 11 raw records, got {raw_snap['raw_count']}"
        assert canon["canonical_count"] == 8, f"Expected 8 canonical records, got {canon['canonical_count']}"
        assert dedup["summary"]["duplicates_collapsed"] == 3
        assert dedup["summary"]["preprint_upgrades_count"] >= 1, "Preprint-to-published upgrade not logged!"
        assert dedup["summary"]["bilingual_merges_count"] >= 1, "Bilingual CN/EN merge not logged!"

        # Verify smith2022 inherited BOTH abstract (from BibTeX) AND pages (from RIS)!
        smith_rec = next(r for r in canon["records"] if r["doi"] == "10.1021/acs.jctc.2c00111")
        assert smith_rec["pages"] == "2210-2224", f"RIS pages not backfilled: {smith_rec['pages']}"
        assert "sub-meV" in smith_rec["abstract"], "BibTeX abstract lost during merge"
        assert len(smith_rec["merged_raw_ids"]) == 2
        assert smith_rec["field_provenance"]["pages"] != smith_rec["field_provenance"]["abstract"]

        # Verify preprint-to-published upgrade
        chen_rec = next(r for r in canon["records"] if r["doi"] == "10.1038/s42256-024-00801-2")
        assert chen_rec["ref_type"] == "journal_article"
        assert chen_rec["is_preprint"] is False
        assert chen_rec["preprint_provenance"] is not None
        assert chen_rec["preprint_provenance"]["preprint_arxiv_id"] == "2304.09876"

        # Verify bilingual CN/EN merge preserved both titles
        bi_rec = next(r for r in canon["records"] if r["doi"] == "10.11897/sp.j.1016.2023.01020")
        assert bi_rec["bilingual_merged"] is True
        assert "分子性质预测" in bi_rec["title_zh"]
        assert "Molecular Property Prediction" in bi_rec["title_en"]

        # Verify homonymous author Zhang, Wei (2022 vs 2023) was NOT merged and logged in rejected_near_duplicates!
        zhang_recs = [r for r in canon["records"] if r["authors"] and r["authors"][0]["family"].lower() == "zhang"]
        assert len(zhang_recs) == 2, f"Homonymous Zhang, Wei papers were falsely merged! Found {len(zhang_recs)}"
        assert any(
            rj["reason"] == "homonymous_author_distinct_work"
            for rj in dedup["rejected_near_duplicates"]
        ), "Homonymous-author non-merge protection not logged in rejected_near_duplicates!"

        # Verify metadata audit caught invalid DOI & suspected fabricated placeholder
        inc_audit = next(a for a in meta["records"] if "Polymer Informatics" in a["title"])
        assert inc_audit["verification_status"] == "incomplete_metadata"
        assert any(i["code"] == "invalid_doi_syntax" for i in inc_audit["issues"])
        fake_audit = next(a for a in meta["records"] if "Placeholder" in a["title"])
        assert fake_audit["verification_status"] == "suspected_fabricated"
        assert fake_audit["external_verification"] == "offline_not_queried"

        # Verify manuscript analysis caught dangling [99], out-of-order numeric, duplicate-pointing [2, 4], and claim candidate
        assert analysis["summary"]["dangling_citations_count"] == 1
        assert analysis["summary"]["out_of_order_numeric"] is True
        assert analysis["summary"]["duplicate_pointing_old_refs_count"] == 1
        assert analysis["summary"]["claim_candidates_needing_citation"] >= 1

        # --- Fault Injection Test: run audit --strict on broken manuscript! ---
        broken_md = work_dir / "broken_injected.md"
        broken_md.write_text(
            "# Broken Draft\n\n"
            "## Intro\n\n"
            "Out of order [3] before [1], uncompressed [1, 2, 3], and dangling [99].\n\n"
            "## 参考文献\n\n"
            "[1] Smith J. Graph Attention Potentials for Molecular Dynamics. JCTC, 2022.\n\n"
            "[2] Chen M. Equivariant Diffusion Models for Crystal Structure Generation[J]. Nature Machine Intelligence, 2024.\n\n"
            "[3] Totally Invented Hallucinated Reference Not In Any Library[J]. Fake Journal, 2025.\n\n"
            "[4] Patel R. Benchmarking Force Fields on Periodic Interfaces[C]//ICLR. 2021.\n",
            encoding="utf-8",
        )
        # Inject a claim_reference_mismatch AND leave other cited refs uncovered to verify both Axis 6 faults are caught
        plan_path = work_dir / "citation_plan.json"
        orig_plan = json.loads(plan_path.read_text(encoding="utf-8"))
        broken_plan = dict(orig_plan)
        broken_plan["claim_alignments"] = [
            {
                "citation_point_id": "CP_INJECTED_MISMATCH",
                "block_id": "B001",
                "sentence_text": "Claim about ocean circulation wrongly citing a molecular dynamics paper.",
                "canonical_id": smith_rec["canonical_id"],
                "alignment_status": "mismatch",
                "evidence_basis": "Cited molecular dynamics paper does not address ocean circulation.",
            }
        ]
        plan_path.write_text(json.dumps(broken_plan, ensure_ascii=False, indent=2), encoding="utf-8")

        rc, out, _ = run_cli(["audit", "--work-dir", str(work_dir), "--manuscript", str(broken_md), "--strict"], expect_ok=False)
        assert rc == 1, f"Fault injection failed: expected exit code 1, got {rc}"
        broken_rep = json.loads((work_dir / "citation_audit_report.json").read_text(encoding="utf-8"))
        err_codes = {e["code"] for e in broken_rep["errors"]}
        for expected_code in (
            "dangling_in_text_citations",
            "uncited_bibliography_entries",
            "out_of_order_first_appearance",
            "uncompressed_numeric_range",
            "gbt_missing_type_indicator",
            "ungrounded_bibliography_entry",
            "missing_claim_alignment_coverage",
            "claim_reference_mismatch",
        ):
            assert expected_code in err_codes, f"Fault injection missed '{expected_code}'! Got: {sorted(err_codes)}"
        print(f"  [OK] Fault injection strictly caught {len(err_codes)} injected fault classes: {sorted(err_codes)}")

        # --- Stage 3: Refine citation_plan.json (claim-level insert + remove dangling [99]) ---
        zhang_cat = next(r for r in canon["records"] if r["doi"] == "10.1021/acscatal.2c00555")
        intro_block = next(b for b in analysis["blocks"] if "94.6%" in b["text"])
        orig_plan["operations"] = [
            {
                "op": "insert",
                "block_id": intro_block["block_id"],
                "after_substring": "94.6%的选择性筛选准确率",
                "canonical_ids": [zhang_cat["canonical_id"]],
                "reason": "Bind catalysis selectivity benchmark claim to Zhang & Zhao (2022)",
            },
            {
                "op": "delete",
                "block_id": intro_block["block_id"],
                "target_raw": "，而某些未经核实的网络传言亦曾被误引 [99]",
                "reason": "Remove unsupported dangling citation [99] absent from input library",
            },
        ]
        plan_path.write_text(json.dumps(orig_plan, ensure_ascii=False, indent=2), encoding="utf-8")

        # --- Stage 4: sync (GB/T 7714-2015 numeric) ---
        run_cli(["sync", "--work-dir", str(work_dir)])
        synced_text = (work_dir / "manuscript_synced.md").read_text(encoding="utf-8")
        # Verify range compression [1-3] or [1, 2, 4] etc. — wait: let's check what old [1, 2, 3] mapped to!
        # Appearance order in Intro:
        #   [1] = liming2023 (old [3])
        #   [2] = smith2022 (old [1])
        #   [3] = zhang2022catalysis (newly inserted!)
        #   [4] = chen2024 (old [2, 4] collapsed to single [4]!)
        #   [5] = zhang2023battery (old [5])
        #   [6] = patel2021 (old [6])
        # Old [1, 2, 3] -> canonical {smith2022(#2), chen2024(#4), liming2023(#1)} -> [1, 2, 4]!
        # Let's ALSO test explicit 3-consecutive range compression right below!
        assert "[99]" not in synced_text
        assert "94.6%的选择性筛选准确率[3]" in synced_text, f"Claim-level insertion misplaced:\n{synced_text}"
        assert "等." in synced_text and "et al." in synced_text, "GB/T 7714 bilingual 等/et al formatting missing!"
        assert "[J]." in synced_text and "[C]//" in synced_text, "GB/T 7714 type indicators [J]/[C] missing!"
        assert "Nature Machine Intelligence" in synced_text, "Preprint was not upgraded to published Nature Machine Intelligence!"

        # --- Stage 5: audit --strict (MUST PASS with exit code 0!) ---
        rc, out, _ = run_cli(["audit", "--work-dir", str(work_dir), "--strict"], expect_ok=True)
        assert rc == 0
        audit_rep = json.loads((work_dir / "citation_audit_report.json").read_text(encoding="utf-8"))
        assert audit_rep["overall_status"] in ("PASS", "PASS_WITH_WARNINGS")
        assert audit_rep["score_summary"]["axes_passed"] == 7
        assert audit_rep["score_summary"]["error_count"] == 0

        # --- Stage 6: export ---
        run_cli(["export", "--work-dir", str(work_dir), "--output-dir", str(output_dir)])
        final_res = json.loads((output_dir / "result.json").read_text(encoding="utf-8"))
        assert final_res["status"] == "completed"
        assert final_res["case_id"] == "test-case-citation-07"
        assert final_res["custom_evaluator_tag"] == "preserve_me_exact"
        assert final_res["output_contract"]["contract_version"] == "2026.1"
        assert len(final_res["change_records"]) >= 4
        for req_file in (
            "manuscript_synced.md",
            "references_formatted.md",
            "references_canonical.bib",
            "references_canonical.ris",
            "references_canonical.csl.json",
            "dedup_and_sync_report.md",
            "claim_alignment_ledger.md",
            "citation_audit_report.json",
            "result.json",
        ):
            assert (output_dir / req_file).exists(), f"Missing output deliverable: {req_file}"
        print("  [OK] Full GB/T 7714-2015 lifecycle PASSED (7/7 audit axes, contract preserved)!")

        # --- Test Range Compression [1-3] + All 5 Styles + Section Reordering ---
        # Add an explicit 3-consecutive citation (liming2023 + smith2022 + zhang2022catalysis -> #1,#2,#3)
        plan_rc = json.loads(plan_path.read_text(encoding="utf-8"))
        res_block = next(b for b in analysis["blocks"] if "统一基准测试流程" in b["text"])
        plan_rc["operations"].append({
            "op": "insert",
            "block_id": res_block["block_id"],
            "after_substring": "保持稳定表现",
            "canonical_ids": [bi_rec["canonical_id"], smith_rec["canonical_id"], zhang_cat["canonical_id"]],
            "reason": "Test 3-consecutive range compression across styles",
        })
        plan_path.write_text(json.dumps(plan_rc, ensure_ascii=False, indent=2), encoding="utf-8")

        for style, notation, expected_marker in [
            ("gbt7714_numeric", "bracket_numeric", "[1-3]"),
            ("gbt7714_numeric", "superscript_numeric", "^[1-3]"),
            ("ieee", "bracket_numeric", "[1]–[3]"),
            ("nature", "superscript_numeric", "<sup>1–3</sup>"),
            ("vancouver", "bracket_numeric", "[1-3]"),
            ("apa7", "author_year", "https://doi.org/"),
            ("gbt7714_author_year", "author_year", "李明等, 2023"),
        ]:
            run_cli(["sync", "--work-dir", str(work_dir), "--style", style, "--notation", notation])
            ms_out = (work_dir / "manuscript_synced.md").read_text(encoding="utf-8")
            assert expected_marker in ms_out, f"Style {style}/{notation} missing expected marker {expected_marker!r}!\n{ms_out}"
            run_cli(["audit", "--work-dir", str(work_dir), "--style", style, "--notation", notation, "--strict"])
        print("  [OK] All 5 target styles (GB/T 7714 numeric & author-year, APA 7th, IEEE, Nature, Vancouver) + range compression PASSED strict audit!")

        # --- Test Section Reordering ---
        plan_reord = json.loads(plan_path.read_text(encoding="utf-8"))
        plan_reord["section_order"] = ["## 2. 方法与对比", "## 1. 引言", "## 3. 结果与讨论"]
        plan_path.write_text(json.dumps(plan_reord, ensure_ascii=False, indent=2), encoding="utf-8")
        run_cli(["sync", "--work-dir", str(work_dir), "--style", "gbt7714_numeric", "--notation", "bracket_numeric"])
        reord_ms = (work_dir / "manuscript_synced.md").read_text(encoding="utf-8")
        assert reord_ms.index("## 2. 方法与对比") < reord_ms.index("## 1. 引言")
        run_cli(["audit", "--work-dir", str(work_dir), "--style", "gbt7714_numeric", "--notation", "bracket_numeric", "--strict"])
        print("  [OK] Section reordering + automatic renumbering + prose preservation PASSED strict audit!")


def test_latex_and_docx_and_convert_bib() -> None:
    print("[TEST 2] LaTeX .tex, Word .docx (with preview), and standalone convert-bib modes...")
    with tempfile.TemporaryDirectory(prefix="cite_formats_") as tmp:
        root = Path(tmp)

        # --- 2A: LaTeX .tex workflow ---
        tex_in = root / "tex_in"
        tex_work = root / "tex_work"
        tex_out = root / "tex_out"
        tex_in.mkdir()
        (tex_in / "case.json").write_text(json.dumps({"case_id": "latex-test-01", "target_style": "ieee"}), encoding="utf-8")
        (tex_in / "refs.bib").write_text(
            "@misc{chen_pre, author={Chen, Mei and Wang, Hao}, title={Diffusion for Crystals}, eprint={2304.09876}, archivePrefix={arXiv}, year={2023}}\n"
            "@article{chen_pub, author={Chen, Mei and Wang, Hao}, title={Diffusion for Crystals}, journal={Nature Machine Intelligence}, year={2024}, volume={6}, pages={10--20}, doi={10.1038/s42256-024-00801-2}, eprint={2304.09876}, archivePrefix={arXiv}, abstract={Diffusion models generate inorganic crystals.}}\n"
            "@article{smith2022, author={Smith, John}, title={Graph Potentials}, journal={JCTC}, year={2022}, volume={18}, pages={1--10}, doi={10.1021/acs.jctc.2c00111}, abstract={Graph potentials accelerate molecular simulations.}}\n",
            encoding="utf-8",
        )
        (tex_in / "paper.tex").write_text(
            r"\documentclass{article}" + "\n"
            r"\begin{document}" + "\n"
            r"\section{Introduction}" + "\n"
            r"Diffusion models generate inorganic crystals \cite{chen_pre,chen_pub} and graph potentials accelerate simulations \cite{smith2022}." + "\n"
            r"\bibliographystyle{IEEEtran}" + "\n"
            r"\bibliography{refs}" + "\n"
            r"\end{document}" + "\n",
            encoding="utf-8",
        )
        run_cli(["prepare", "--input-dir", str(tex_in), "--work-dir", str(tex_work), "--output-dir", str(tex_out)])
        run_cli(["sync", "--work-dir", str(tex_work)])
        synced_tex = (tex_work / "manuscript_synced.tex").read_text(encoding="utf-8")
        assert r"\cite{chen_pub}" in synced_tex and "chen_pre" not in synced_tex, f"Duplicate LaTeX keys not collapsed:\n{synced_tex}"
        assert r"\bibliography{references_canonical}" in synced_tex
        run_cli(["audit", "--work-dir", str(tex_work), "--strict"])
        run_cli(["export", "--work-dir", str(tex_work), "--output-dir", str(tex_out)])
        assert (tex_out / "manuscript_synced.tex").exists()
        assert (tex_out / "references_canonical.bib").exists()
        tex_res = json.loads((tex_out / "result.json").read_text(encoding="utf-8"))
        assert tex_res["preview_info"] is not None and tex_res["preview_info"]["rendered"] is True, f"LaTeX preview not rendered: {tex_res.get('preview_info')}"
        assert (tex_out / tex_res["preview_info"]["pdf"]).exists()
        assert len(tex_res["preview_info"]["pngs"]) >= 1
        print(f"  [OK] LaTeX .tex canonical \\cite{{}} dedup + real PDF/PNG preview ({tex_res['preview_info']['renderer']}) PASSED strict audit!")

        # --- 2B: Word .docx workflow (with real preview rendering!) ---
        import docx  # type: ignore

        docx_in = root / "docx_in"
        docx_work = root / "docx_work"
        docx_out = root / "docx_out"
        docx_in.mkdir()
        (docx_in / "case.json").write_text(
            json.dumps({"case_id": "docx-test-01", "target_style": "gbt7714_numeric", "notation_mode": "superscript_numeric"}),
            encoding="utf-8",
        )
        shutil.copy2(tex_in / "refs.bib", docx_in / "refs.bib")
        doc = docx.Document()
        doc.add_heading("Crystal Graph Modeling Study", level=1)
        p1 = doc.add_paragraph("Graph potentials accelerate molecular simulations")
        r_sup = p1.add_run("[2]")
        r_sup.font.superscript = True
        p1.add_run(". Diffusion models generate inorganic crystals")
        r_sup2 = p1.add_run("[1]")
        r_sup2.font.superscript = True
        p1.add_run(".")
        doc.add_heading("References", level=1)
        doc.add_paragraph("[1] Chen M, Wang H. Diffusion for Crystals[J]. Nature Machine Intelligence, 2024, 6: 10-20. DOI: 10.1038/s42256-024-00801-2.")
        doc.add_paragraph("[2] Smith J. Graph Potentials[J]. JCTC, 2022, 18: 1-10. DOI: 10.1021/acs.jctc.2c00111.")
        doc.save(str(docx_in / "draft.docx"))

        run_cli(["prepare", "--input-dir", str(docx_in), "--work-dir", str(docx_work), "--output-dir", str(docx_out)])
        run_cli(["sync", "--work-dir", str(docx_work)])
        run_cli(["audit", "--work-dir", str(docx_work), "--strict"])
        run_cli(["export", "--work-dir", str(docx_work), "--output-dir", str(docx_out)])
        docx_res = json.loads((docx_out / "result.json").read_text(encoding="utf-8"))
        assert docx_res["status"] == "completed"
        assert (docx_out / "manuscript_synced.docx").exists()
        assert docx_res["preview_info"] is not None and docx_res["preview_info"]["rendered"] is True
        assert (docx_out / docx_res["preview_info"]["pdf"]).exists()
        assert len(docx_res["preview_info"]["pngs"]) >= 1
        print(f"  [OK] Word .docx superscript sync + real preview ({docx_res['preview_info']['renderer']}) PASSED strict audit!")

        # --- 2C: Standalone convert-bib ---
        conv_out = root / "conv_out"
        run_cli(["convert-bib", "--inputs", str(tex_in / "refs.bib"), "--output-dir", str(conv_out), "--style", "apa7"])
        assert (conv_out / "references_formatted.md").exists()
        assert (conv_out / "references_canonical.csl.json").exists()
        csl = json.loads((conv_out / "references_canonical.csl.json").read_text(encoding="utf-8"))
        assert len(csl) == 2
        print("  [OK] Standalone convert-bib CLI mode PASSED!")


def test_no_bib_embedded_and_inline_case_json() -> None:
    print("[TEST 3] No-external-.bib embedded raw refs (CN+EN) & pure inline case.json + custom output_contract...")
    with tempfile.TemporaryDirectory(prefix="cite_v2_inline_") as tmp:
        root = Path(tmp)

        # --- 3A: Manuscript ONLY (NO external .bib!) with messy raw CN+EN references + duplicate + out-of-order ---
        nb_in = root / "nobib_in"
        nb_work = root / "nobib_work"
        nb_out = root / "nobib_out"
        nb_in.mkdir()
        (nb_in / "case.json").write_text(
            json.dumps({"case_id": "no-bib-raw-01", "target_style": "gbt7714_numeric"}, ensure_ascii=False),
            encoding="utf-8",
        )
        (nb_in / "task.md").write_text(
            "请整理稿件内的参考文献：去重、按正文首次出现顺序重排、按 GB/T 7714-2015 规范格式化。\n",
            encoding="utf-8",
        )
        # Mix GB/T [J] uppercase Western surname + plain-text APA (no italics!) + [C]// + [M] + [EB/OL] + wrapped multi-line + duplicate!
        (nb_in / "draft.md").write_text(
            "# 无外部Bib文件的稿件测试\n\n"
            "## 1. 引言\n\n"
            "神经网络代理模型加速了蛋白质结构预测 [2]，而图注意力势函数在分子动力学模拟中表现优异 [1, 4]。"
            "中文综述对多尺度计算方法进行了系统梳理 [3]，相关会议工作探讨了周期性界面基准 [5]，专著总结了理论基础 [6]，预印本提出了扩散模型 [7]。\n\n"
            "## 参考文献\n\n"
            "[1] SMITH J A, LEE K, BROWN A, DAVIS R. Graph Attention Potentials for Molecular Dynamics[J]. "
            "Journal of Chemical Theory and Computation, 2022, 18(4): 2210-2224.\n"
            "DOI: 10.1021/acs.jctc.2c00111.\n\n"
            "[2] Doe, A., & Park, B. (2022). Neural Surrogates for Protein Folding. Nature, 605(7910), 123–129. https://doi.org/10.1038/s41586-022-04801-1\n\n"
            "[3] 张三, 李四, 王五, 赵六. 多尺度计算材料学研究进展[J]. 计算机学报, 2023, 46(2): 301-315. DOI: 10.11897/SP.J.1016.2023.00301.\n\n"
            "[4] Smith, J. A., Lee, K., Brown, A., & Davis, R. (2022). Graph Attention Potentials for Molecular Dynamics. "
            "Journal of Chemical Theory and Computation, 18(4), 2210-2224. https://doi.org/10.1021/acs.jctc.2c00111\n\n"
            "[5] Patel R, Kim J. Benchmarking Force Fields on Periodic Interfaces[C]//Proceedings of ICLR. New York: OpenReview, 2021: 112-125.\n\n"
            "[6] Frenkel D, Smit B. Understanding Molecular Simulation[M]. San Diego: Academic Press, 2002: 1-638.\n\n"
            "[7] Chen M, Wang H. Equivariant Diffusion Models[EB/OL]. arXiv:2304.09876. (2023). https://arxiv.org/abs/2304.09876.\n",
            encoding="utf-8",
        )

        run_cli(["auto-sync", "--input-dir", str(nb_in), "--work-dir", str(nb_work), "--output-dir", str(nb_out), "--strict"])
        synced = (nb_out / "manuscript_synced.md").read_text(encoding="utf-8")
        # Verify duplicate [1] and [4] collapsed (7 -> 6 unique refs!)
        renum = json.loads((nb_out / "renumbering_map.json").read_text(encoding="utf-8"))
        assert renum["total_cited_references"] == 6, f"Expected 6 deduplicated refs, got {renum['total_cited_references']}"
        # Verify Western author "SMITH J A" was NOT mangled into "A S J"!!
        assert "SMITH J A, LEE K, BROWN A, et al." in synced, f"GB/T 7714 Western author mangled:\n{synced}"
        assert "A S J" not in synced, f"Surname/initials reversal bug detected!\n{synced}"
        # Verify plain-text APA entry got parsed cleanly into GB/T 7714 with volume 605(7910): 123-129 and DOE A, PARK B!
        assert "DOE A, PARK B." in synced and "605(7910): 123-129" in synced, f"Plain-text APA parsing failed:\n{synced}"
        assert "张三, 李四, 王五, 等." in synced, f"Chinese 3-author '等' missing:\n{synced}"
        assert "[C]//Proceedings of ICLR" in synced and "[M]." in synced and "[EB/OL]." in synced
        print("  [OK] No-external-.bib manuscript (messy CN+EN GB/T/APA/wrapped lines + dedup + GB/T 7714) PASSED strict audit!")

        # --- 3B: Pure inline case.json (NO standalone .md/.bib files!) + complex output_contract + requested output filenames ---
        in_dir = root / "inline_in"
        in_work = root / "inline_work"
        in_out = root / "inline_out"
        in_dir.mkdir()
        inline_case = {
            "case_id": "inline-contract-v2",
            "target_style": "gbt7714_numeric",
            "manuscript_text": (
                "# 内嵌稿件测试\n\n"
                "## 引言\n\n"
                "研究表明图神经网络提升了分子模拟效率 [1]，且扩散模型在晶体生成中有效 [2]。\n"
            ),
            "references": [
                {
                    "id": "k1",
                    "type": "article-journal",
                    "title": "Graph Potentials for Molecular Simulation",
                    "author": [{"family": "Smith", "given": "John A."}],
                    "container-title": "JCTC",
                    "issued": {"date-parts": [[2022]]},
                    "volume": "18",
                    "issue": "4",
                    "page": "100-115",
                    "DOI": "10.1021/acs.jctc.2c00111",
                    "abstract": "Graph neural potentials improve molecular simulation efficiency.",
                },
                {
                    "id": "k2",
                    "type": "article-journal",
                    "title": "Crystal Diffusion Models",
                    "author": [{"family": "Chen", "given": "Mei"}],
                    "container-title": "Nature Machine Intelligence",
                    "issued": {"date-parts": [[2024]]},
                    "volume": "6",
                    "page": "180-192",
                    "DOI": "10.1038/s42256-024-00801-2",
                    "abstract": "Diffusion models are effective for inorganic crystal generation.",
                },
            ],
            "output_files": ["revised_manuscript.md", "clean_library.bib", "verification_summary.md"],
            "output_contract": {
                "contract_version": "2026.2",
                "references": None,
                "bibliography": None,
                "dedup_decisions": None,
                "renumbering_map": None,
                "claim_alignments": None,
                "verification_report": None,
                "revised_manuscript": None,
                "issues": None,
                "custom_override_field": None,
                "properties": {
                    "formatted_bibliography": {"type": "string"},
                    "cited_references": {"type": "array"},
                },
            },
        }
        (in_dir / "case.json").write_text(json.dumps(inline_case, ensure_ascii=False, indent=2), encoding="utf-8")
        (in_dir / "task.md").write_text("输出 `/app/output/revised_manuscript.md` 与 `/app/output/clean_library.bib`。\n", encoding="utf-8")
        cv_file = root / "cv.json"
        cv_file.write_text(json.dumps({"custom_override_field": "explicit_scholarly_verdict_ok"}), encoding="utf-8")

        run_cli([
            "auto-sync",
            "--input-dir", str(in_dir),
            "--work-dir", str(in_work),
            "--output-dir", str(in_out),
            "--contract-values", str(cv_file),
            "--strict",
        ])
        res = json.loads((in_out / "result.json").read_text(encoding="utf-8"))
        assert res["status"] == "completed"
        assert res["contract_version"] == "2026.2"
        # Verify ZERO None stubs on populated contract keys!
        for k in ("references", "bibliography", "dedup_decisions", "renumbering_map", "claim_alignments", "verification_report", "revised_manuscript", "issues", "formatted_bibliography", "cited_references"):
            assert res.get(k) is not None, f"Contract field '{k}' was left None!"
        assert isinstance(res["references"], list) and len(res["references"]) == 2
        assert isinstance(res["cited_references"], list) and len(res["cited_references"]) == 2
        assert isinstance(res["formatted_bibliography"], str) and "[J]." in res["formatted_bibliography"]
        assert res["custom_override_field"] == "explicit_scholarly_verdict_ok"
        # Verify explicit requested filenames mirrored under output_dir!
        for mf in ("revised_manuscript.md", "clean_library.bib", "verification_summary.md"):
            assert (in_out / mf).exists(), f"Requested output filename not mirrored: {mf}"
        print("  [OK] Inline case.json ingestion + zero-null output_contract auto-population + --contract-values + filename mirroring PASSED!")


def test_pubmed_nbib_anomalies_and_bib_only_mode() -> None:
    print("[TEST 4] PubMed .nbib + multi-format bibliography-only mode + metadata anomaly detection...")
    with tempfile.TemporaryDirectory(prefix="cite_v2_nbib_") as tmp:
        root = Path(tmp)
        in_dir = root / "nbib_in"
        work_dir = root / "nbib_work"
        out_dir = root / "nbib_out"
        in_dir.mkdir()

        (in_dir / "case.json").write_text(
            json.dumps({
                "case_id": "pubmed-anomaly-audit-01",
                "target_style": "gbt7714_numeric",
                "output_contract": {"verification_report": None, "references": None, "issues": None},
            }, ensure_ascii=False),
            encoding="utf-8",
        )
        (in_dir / "task.md").write_text("核验多格式文献库（含 PubMed .nbib）元数据异常、去重并输出 GB/T 7714—2015。\n", encoding="utf-8")

        # PubMed MEDLINE .nbib (2 records: 1 duplicates .bib via DOI, 1 has inverted pages 120-105!)
        nbib_text = (
            "PMID- 36123456\n"
            "TI  - Graph Attention Potentials for Molecular\n"
            "      Dynamics Simulations.\n"
            "FAU - Smith, John A\n"
            "AU  - Smith JA\n"
            "FAU - Lee, Kevin\n"
            "AU  - Lee K\n"
            "JT  - Journal of Chemical Theory and Computation\n"
            "DP  - 2022 Apr\n"
            "VI  - 18\n"
            "IP  - 4\n"
            "PG  - 2210-2224\n"
            "AID - 10.1021/acs.jctc.2c00111 [doi]\n"
            "AB  - Graph attention neural potentials accelerate molecular dynamics.\n"
            "LA  - eng\n"
            "PT  - Journal Article\n\n"
            "PMID- 37999999\n"
            "TI  - Inverted Pagination Clinical Trial Study.\n"
            "FAU - Brown, Alice\n"
            "AU  - Brown A\n"
            "FAU - Brown, Alice\n"
            "AU  - Brown A\n"
            "JT  - Nature Medicine\n"
            "DP  - 2018 Jan\n"
            "VI  - 29\n"
            "IP  - 1\n"
            "PG  - 120-105\n"
            "AID - 10.1038/s41591-023-02100-1 [doi]\n"
            "LA  - eng\n"
            "PT  - Journal Article\n"
        )
        (in_dir / "pubmed_export.nbib").write_text(nbib_text, encoding="utf-8")

        # BibTeX with:
        #  - DOI duplicate of PMID 36123456 BUT conflicting pages (2210-2299) and reversed author order (Lee, Smith)!
        #  - arXiv preprint claiming year 2019 with arXiv:2304.12345 (year-arXiv mismatch!)
        #  - Homonymous authors Zhang, Wei 2022 vs 2023 (distinct DOIs -> must NOT merge!)
        bib_text = (
            "@article{smith_conflict,\n"
            "  author = {Lee, Kevin and Smith, John A.},\n"
            "  title = {Graph Attention Potentials for Molecular Dynamics Simulations},\n"
            "  journal = {Journal of Chemical Theory and Computation},\n"
            "  year = {2022},\n"
            "  volume = {18},\n"
            "  number = {4},\n"
            "  pages = {2210--2299},\n"
            "  doi = {10.1021/acs.jctc.2c00111}\n"
            "}\n\n"
            "@misc{arxiv_mismatch,\n"
            "  author = {Wang, Lin},\n"
            "  title = {Preprint Year Conflict Check},\n"
            "  eprint = {2304.12345},\n"
            "  archivePrefix = {arXiv},\n"
            "  year = {2019}\n"
            "}\n\n"
            "@article{zhang_a,\n"
            "  author = {Zhang, Wei},\n"
            "  title = {Electrocatalysis Model A},\n"
            "  journal = {ACS Catalysis},\n"
            "  year = {2022},\n"
            "  volume = {12},\n"
            "  pages = {100--110},\n"
            "  doi = {10.1021/acscatal.2c00100}\n"
            "}\n\n"
            "@article{zhang_b,\n"
            "  author = {Zhang, Wei},\n"
            "  title = {Solid Electrolyte Study B},\n"
            "  journal = {Journal of Power Sources},\n"
            "  year = {2023},\n"
            "  volume = {550},\n"
            "  pages = {232100},\n"
            "  doi = {10.1016/j.jpowsour.2023.232100}\n"
            "}\n"
        )
        (in_dir / "extra.bib").write_text(bib_text, encoding="utf-8")

        # Run full pipeline in bibliography_only mode (zero manuscript files!)
        run_cli(["prepare", "--input-dir", str(in_dir), "--work-dir", str(work_dir), "--output-dir", str(out_dir)])
        run_cli(["verify-library", "--work-dir", str(work_dir), "--output-dir", str(out_dir)])
        run_cli(["sync", "--work-dir", str(work_dir)])
        run_cli(["audit", "--work-dir", str(work_dir), "--strict"])
        run_cli(["export", "--work-dir", str(work_dir), "--output-dir", str(out_dir)])

        meta = json.loads((out_dir / "metadata_audit.json").read_text(encoding="utf-8"))
        dedup = json.loads((out_dir / "dedup_decisions.json").read_text(encoding="utf-8"))
        all_issue_codes = {iss["code"] for rec in meta["records"] for iss in rec.get("issues", [])}

        # Verify PubMed .nbib + .bib merged (6 raw -> 5 canonical) and homonymous Zhang, Wei protected!
        assert dedup["summary"]["raw_records"] == 6, f"Expected 6 raw records, got {dedup['summary']['raw_records']}"
        assert dedup["summary"]["canonical_records"] == 5, f"Expected 5 canonical records, got {dedup['summary']['canonical_records']}"
        assert dedup["summary"]["rejected_near_duplicates_count"] >= 1

        # Verify ALL injected anomalies were caught deterministically!
        for code in (
            "invalid_page_range",
            "doi_year_mismatch",
            "duplicate_author_in_entry",
            "arxiv_year_mismatch",
            "cross_source_pages_conflict",
            "cross_source_author_order_conflict",
        ):
            assert code in all_issue_codes, f"Anomaly detector missed '{code}'! Detected: {sorted(all_issue_codes)}"

        assert (out_dir / "verification_report.md").exists()
        res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        assert res["status"] == "completed"
        assert res["verification_report"] is not None and len(res["issues"]) >= 5
        print(f"  [OK] PubMed .nbib + bibliography-only mode + {len(all_issue_codes)} anomaly codes PASSED 100%!")


def test_plan_edit_cli_helper() -> None:
    print("[TEST 5] Zero-JSON-error plan-edit CLI helper...")
    with tempfile.TemporaryDirectory(prefix="cite_v2_planedit_") as tmp:
        root = Path(tmp)
        in_dir = root / "in"
        work_dir = root / "work"
        out_dir = root / "out"
        build_synthetic_case(in_dir)

        run_cli(["prepare", "--input-dir", str(in_dir), "--work-dir", str(work_dir), "--output-dir", str(out_dir)])
        analysis = json.loads((work_dir / "manuscript_analysis.json").read_text(encoding="utf-8"))
        canon = json.loads((work_dir / "library_canonical.json").read_text(encoding="utf-8"))
        intro_b = next(b for b in analysis["blocks"] if "94.6%" in b["text"])
        zhang_cat = next(r for r in canon["records"] if r["doi"] == "10.1021/acscatal.2c00555")

        # Use plan-edit CLI (ZERO manual JSON editing!)
        run_cli([
            "plan-edit",
            "--work-dir", str(work_dir),
            "--insert-block", intro_b["block_id"],
            "--after", "94.6%的选择性筛选准确率",
            "--refs", zhang_cat["canonical_id"],
            "--reason", "Anchor catalysis selectivity benchmark",
            "--auto-clean-dangling",
            "--remove-fabricated",
        ])
        run_cli(["sync", "--work-dir", str(work_dir)])
        run_cli(["audit", "--work-dir", str(work_dir), "--strict"])
        run_cli(["export", "--work-dir", str(work_dir), "--output-dir", str(out_dir)])
        synced = (out_dir / "manuscript_synced.md").read_text(encoding="utf-8")
        assert "[99]" not in synced and "94.6%的选择性筛选准确率[3]" in synced
        print("  [OK] plan-edit CLI helper (insert + auto-clean-dangling + remove-fabricated) PASSED strict audit!")


def test_harbor_submission_compliance() -> None:
    print("[TEST 18] Strict Harbor submission compliance & extension-allowlist audit on submission/ ...")
    assert SUBMISSION_DIR.exists(), "submission/ directory missing"

    skill_md = SUBMISSION_DIR / "SKILL.md"
    assert skill_md.exists(), "SKILL.md missing"
    skill_text = skill_md.read_text(encoding="utf-8")
    m_fm = re.match(r"^---\r?\n(.*?)\r?\n---", skill_text, re.S)
    assert m_fm, "SKILL.md missing YAML frontmatter!"
    fm = m_fm.group(1)
    assert re.search(r"^name:\s*reference-citation-management\s*$", fm, re.M), "Invalid name in SKILL.md frontmatter"
    assert re.search(r"^description:\s*.{40,}", fm, re.M), "Missing or too-short description in SKILL.md frontmatter"
    assert "Do NOT trigger for" in fm
    assert 10_000 <= skill_md.stat().st_size <= 11_264
    assert skill_text.count("PYTHONDONTWRITEBYTECODE=1 python3 -B") == 12
    assert "python -B" not in skill_text
    assert not (SUBMISSION_DIR / "GITHUB_URL.txt").exists()
    assert not list(CHALLENGE_ROOT.rglob("__pycache__")), "Bytecode cache created in challenge directory"
    assert not list(CHALLENGE_ROOT.rglob("*.pyc")), "Bytecode created in challenge directory"

    allowed_exts = {".md", ".py", ".json", ".txt", ".yaml", ".yml", ".bib", ".tex", ".csv"}
    forbidden_substrings = ("d:\\GAME", "d:/GAME", "D:\\GAME", "D:/GAME", "C:\\Users", "/app/submission")
    all_files: List[Path] = []
    total_bytes = 0

    for p in sorted(SUBMISSION_DIR.rglob("*")):
        assert not p.is_symlink(), f"Symlink forbidden in submission/: {p}"
        if p.is_dir():
            assert p.name != "__pycache__", f"__pycache__ forbidden in submission/: {p}"
            continue
        assert p.suffix != ".pyc", f".pyc forbidden in submission/: {p}"
        assert p.suffix.lower() in allowed_exts, f"Disallowed file extension in submission/: {p}"
        all_files.append(p)
        sz = p.stat().st_size
        total_bytes += sz
        assert sz <= 500 * 1024, f"File exceeds 500KB limit ({sz} bytes): {p}"
        raw = p.read_bytes()
        assert b"\x00" not in raw, f"Binary null byte detected in {p}"
        assert not raw.startswith(b"\xef\xbb\xbf"), f"UTF-8 BOM found in {p}"
        try:
            txt = raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise AssertionError(f"Non-UTF-8 file in submission/: {p}") from exc
        for bad in forbidden_substrings:
            assert bad not in txt, f"Hardcoded local/submission path {bad!r} found in {p}"

    assert len(all_files) <= 50, f"Too many files in submission/: {len(all_files)} > 50"
    assert total_bytes <= 2 * 1024 * 1024, f"Total size exceeds 2MB: {total_bytes} bytes"

    # Verify all examples explicitly carry illustrative notice
    for ex in (SUBMISSION_DIR / "examples").iterdir():
        txt = ex.read_text(encoding="utf-8")
        assert "ILLUSTRATIVE EXAMPLE ONLY" in txt, f"Example {ex.name} missing illustrative disclaimer!"

    print(
        f"  [OK] Harbor compliance 100% PASSED: {len(all_files)} UTF-8 text files "
        f"(<=50), {total_bytes / 1024:.1f} KB total (<=2048 KB), allowlisted extensions only, 0 symlinks, 0 __pycache__, 0 hardcoded paths!"
    )


def test_regression_single_author_narrative_citations() -> None:
    print("[TEST 7] Regression: single-author narrative citations (Smith (2020), O'Brien (2021)) & non-author guards...")
    sys.path.insert(0, str(SUBMISSION_DIR / "scripts"))
    from analyze_manuscript_citations import extract_citations_from_text  # type: ignore

    sample = (
        "In (2020), results in Table (2020) and Figure (2020) from Section (2020) and Appendix (2020) "
        "using Model (2020), Dataset (2020), Version (2020), Benchmark (2020), Study (2020), Report (2020), "
        "Survey (2020), Release (2020), Year (2020), Case (2020), Equation (2020), Algorithm (2020), "
        "Standard (2020), Since (2020), From (2020), and January (2020) were reviewed. "
        "Meanwhile, Smith (2020), Smith et al. (2020), Vaswani (2017), and O'Brien (2021) reported key findings."
    )
    hits = extract_citations_from_text(sample)
    raws = [h["raw"] for h in hits]
    assert raws == ["Smith (2020)", "Smith et al. (2020)", "Vaswani (2017)", "O'Brien (2021)"], (
        f"Unexpected narrative extraction results: {raws}"
    )

    with tempfile.TemporaryDirectory(prefix="cite_reg_narr_") as tmp:
        root = Path(tmp)
        in_dir = root / "in"
        work_dir = root / "work"
        out_dir = root / "out"
        in_dir.mkdir()

        (in_dir / "case.json").write_text(
            json.dumps({"case_id": "reg-single-author-narrative", "target_style": "apa7"}, ensure_ascii=False),
            encoding="utf-8",
        )
        (in_dir / "library.bib").write_text(
            "@article{smith2020single,\n"
            "  author = {Smith, John},\n"
            "  title = {Single Author Kernel Approximation for Graph Learning},\n"
            "  journal = {Journal of Machine Learning Research},\n"
            "  year = {2020},\n"
            "  volume = {21},\n"
            "  pages = {1--25},\n"
            "  doi = {10.5555/jmlr.2020.001},\n"
            "  abstract = {Kernel approximation accelerates graph learning across large molecular datasets.}\n"
            "}\n\n"
            "@article{smith2020multi,\n"
            "  author = {Smith, Alice and Lee, Kevin and Brown, Robert},\n"
            "  title = {Equivariant Message Passing for Crystal Diffusion},\n"
            "  journal = {Nature Computational Science},\n"
            "  year = {2020},\n"
            "  volume = {1},\n"
            "  pages = {45--58},\n"
            "  doi = {10.1038/s43588-020-00010-1},\n"
            "  abstract = {Equivariant message passing enables accurate crystal diffusion generation.}\n"
            "}\n\n"
            "@article{obrien2021,\n"
            "  author = {O'Brien, Patrick},\n"
            "  title = {Robust Uncertainty Calibration in Neural Potentials},\n"
            "  journal = {Physical Review Materials},\n"
            "  year = {2021},\n"
            "  volume = {5},\n"
            "  pages = {043801},\n"
            "  doi = {10.1103/physrevmaterials.5.043801},\n"
            "  abstract = {Ensemble calibration improves uncertainty quantification in neural potentials.}\n"
            "}\n",
            encoding="utf-8",
        )
        (in_dir / "manuscript.md").write_text(
            "# Narrative Citation Regression\n\n"
            "## Introduction\n\n"
            "In (2020), Table (2020) and Model (2020) summarized baseline benchmarks. "
            "Smith (2020) showed that kernel approximation accelerates graph learning across large molecular datasets. "
            "Furthermore, Smith et al. (2020) demonstrated that equivariant message passing enables accurate crystal diffusion generation. "
            "Later, O'Brien (2021) found that ensemble calibration improves uncertainty quantification in neural potentials.\n\n"
            "## References\n\n"
            "O'Brien, P. (2021). Robust Uncertainty Calibration in Neural Potentials. Physical Review Materials, 5, 043801. https://doi.org/10.1103/physrevmaterials.5.043801\n\n"
            "Smith, A., Lee, K., & Brown, R. (2020). Equivariant Message Passing for Crystal Diffusion. Nature Computational Science, 1, 45–58. https://doi.org/10.1038/s43588-020-00010-1\n\n"
            "Smith, J. (2020). Single Author Kernel Approximation for Graph Learning. Journal of Machine Learning Research, 21, 1–25. https://doi.org/10.5555/jmlr.2020.001\n",
            encoding="utf-8",
        )

        run_cli(["prepare", "--input-dir", str(in_dir), "--work-dir", str(work_dir), "--output-dir", str(out_dir)])
        analysis = json.loads((work_dir / "manuscript_analysis.json").read_text(encoding="utf-8"))
        assert analysis["summary"]["in_text_citation_markers"] == 3, (
            f"Expected exactly 3 narrative citations (zero false positives on In/Table/Model), got {analysis['summary']['in_text_citation_markers']}"
        )
        assert analysis["summary"]["resolved_unique_canonical_cited"] == 3, (
            f"Expected 3 distinct canonical records resolved (disambiguating Smith (2020) vs Smith et al. (2020)), got {analysis['summary']['resolved_unique_canonical_cited']}"
        )
        assert analysis["summary"]["dangling_citations_count"] == 0

        # Sync & strict audit in APA 7th (narrative citations preserved)
        run_cli(["sync", "--work-dir", str(work_dir), "--style", "apa7", "--notation", "author_year"])
        synced_apa = (work_dir / "manuscript_synced.md").read_text(encoding="utf-8")
        for expected in ("In (2020)", "Table (2020)", "Model (2020)", "Smith (2020)", "Smith et al. (2020)", "O'Brien (2021)"):
            assert expected in synced_apa, f"Missing {expected!r} in APA synced manuscript:\n{synced_apa}"
        run_cli(["audit", "--work-dir", str(work_dir), "--style", "apa7", "--notation", "author_year", "--strict"])

        # Sync & strict audit converting to GB/T 7714 numeric
        run_cli(["sync", "--work-dir", str(work_dir), "--style", "gbt7714_numeric", "--notation", "bracket_numeric"])
        synced_num = (work_dir / "manuscript_synced.md").read_text(encoding="utf-8")
        for kept in ("In (2020)", "Table (2020)", "Model (2020)", "Smith [1]", "Smith et al. [2]", "O'Brien [3]"):
            assert kept in synced_num, f"Expected {kept!r} in numeric synced manuscript:\n{synced_num}"
        run_cli(["audit", "--work-dir", str(work_dir), "--style", "gbt7714_numeric", "--notation", "bracket_numeric", "--strict"])
        run_cli(["export", "--work-dir", str(work_dir), "--output-dir", str(out_dir)])
        print("  [OK] Single-author narrative citations (Smith (2020), O'Brien (2021)) & non-author guards PASSED!")


def test_regression_units_and_math_powers_preserved() -> None:
    print("[TEST 8] Regression: SI units & math powers (m², cm³, s⁻¹, x^2, 10^3, R^2, $x^2$) remain 100% verbatim...")
    with tempfile.TemporaryDirectory(prefix="cite_reg_units_") as tmp:
        root = Path(tmp)
        in_dir = root / "in"
        work_dir = root / "work"
        out_dir = root / "out"
        in_dir.mkdir()

        (in_dir / "case.json").write_text(
            json.dumps({"case_id": "reg-units-math", "target_style": "gbt7714_numeric", "notation_mode": "bracket_numeric"}, ensure_ascii=False),
            encoding="utf-8",
        )
        (in_dir / "refs.bib").write_text(
            "@article{alpha2021,\n"
            "  author = {Alpha, Anna},\n"
            "  title = {Surface Area Measurement Protocols for Porous Catalysts},\n"
            "  journal = {Journal of Catalysis},\n"
            "  year = {2021},\n"
            "  volume = {400},\n"
            "  pages = {10--20},\n"
            "  doi = {10.1016/j.jcat.2021.0001},\n"
            "  abstract = {Surface area measurement protocols quantify porous catalyst areas accurately.}\n"
            "}\n\n"
            "@article{beta2022,\n"
            "  author = {Beta, Ben},\n"
            "  title = {Kinetic Rate Modeling in Flow Reactors},\n"
            "  journal = {Chemical Engineering Journal},\n"
            "  year = {2022},\n"
            "  volume = {430},\n"
            "  pages = {132500},\n"
            "  doi = {10.1016/j.cej.2022.132500},\n"
            "  abstract = {Kinetic rate modeling describes high-throughput flow reactor conversion.}\n"
            "}\n\n"
            "@article{gamma2023,\n"
            "  author = {Gamma, Grace},\n"
            "  title = {Polynomial Regression Calibration Methods},\n"
            "  journal = {Analytical Chemistry},\n"
            "  year = {2023},\n"
            "  volume = {95},\n"
            "  pages = {500--512},\n"
            "  doi = {10.1021/acs.analchem.3c00010},\n"
            "  abstract = {Polynomial regression calibration methods achieve high coefficient of determination.}\n"
            "}\n",
            encoding="utf-8",
        )
        # Deliberately out-of-order real citations: [3], ^[2], method¹ alongside dense units/math/ions/inline-code!
        (in_dir / "manuscript.md").write_text(
            "# Catalyst Surface Area and Kinetics\n\n"
            "## Methods\n\n"
            "The porous catalyst exhibited a surface area of 450 m² and pore volume of 1.2 cm³ under a flow rate of 5 s⁻¹ [3]. "
            "Ionic species such as Fe³⁺ and SO₄²⁻ were quantified at concentrations of 10^3 mol⁻¹ and 2^{10} μm² using an established kinetic protocol^[2]. "
            "Regression fitting followed x^2 scaling and $x^2 + y^2$ normalization with R^2 = 0.994 and code token `n^2` via our calibration method¹.\n\n"
            "## References\n\n"
            "[1] Gamma G. Polynomial Regression Calibration Methods[J]. Analytical Chemistry, 2023, 95: 500-512. DOI: 10.1021/acs.analchem.3c00010.\n\n"
            "[2] Beta B. Kinetic Rate Modeling in Flow Reactors[J]. Chemical Engineering Journal, 2022, 430: 132500. DOI: 10.1016/j.cej.2022.132500.\n\n"
            "[3] Alpha A. Surface Area Measurement Protocols for Porous Catalysts[J]. Journal of Catalysis, 2021, 400: 10-20. DOI: 10.1016/j.jcat.2021.0001.\n",
            encoding="utf-8",
        )

        run_cli(["prepare", "--input-dir", str(in_dir), "--work-dir", str(work_dir), "--output-dir", str(out_dir)])
        analysis = json.loads((work_dir / "manuscript_analysis.json").read_text(encoding="utf-8"))
        # Must extract ONLY the 3 real citations ([3], ^[2], ¹ after method), ZERO false hits on units/math!
        extracted_raws = [o["raw"] for o in analysis["citation_occurrences"]]
        assert extracted_raws == ["[3]", "^[2]", "¹"], f"Units/math falsely extracted as citations: {extracted_raws}"
        assert analysis["summary"]["dangling_citations_count"] == 0

        run_cli(["sync", "--work-dir", str(work_dir)])
        run_cli(["audit", "--work-dir", str(work_dir), "--strict"])
        run_cli(["export", "--work-dir", str(work_dir), "--output-dir", str(out_dir)])

        synced = (out_dir / "manuscript_synced.md").read_text(encoding="utf-8")
        # Every single unit and math expression MUST be 100% verbatim!
        for verbatim_tok in ("450 m²", "1.2 cm³", "5 s⁻¹", "Fe³⁺", "SO₄²⁻", "10^3", "mol⁻¹", "2^{10}", "μm²", "x^2", "$x^2 + y^2$", "R^2 = 0.994", "`n^2`"):
            assert verbatim_tok in synced, f"Unit/math expression corrupted during sync: missing {verbatim_tok!r} in:\n{synced}"
        # Real citations must be properly renumbered 1, 2, 3 in reading order!
        assert "5 s⁻¹ [1]." in synced, f"First citation [3]->[1] not renumbered properly:\n{synced}"
        assert "protocol[2]." in synced or "protocol [2]." in synced, f"Second citation ^[2]->[2] missing:\n{synced}"
        assert "method[3]." in synced or "method [3]." in synced, f"Third citation method¹->[3] missing:\n{synced}"
        print("  [OK] SI units & math powers remained 100% verbatim while real citations ([3], ^[2], method¹) renumbered cleanly!")


def test_regression_claim_polarity_contradiction() -> None:
    print("[TEST 9] Regression: EN ('did not improve') & ZH ('未改善') claim-support polarity contradiction detection...")
    sys.path.insert(0, str(SUBMISSION_DIR / "scripts"))
    from analyze_manuscript_citations import score_claim_alignment  # type: ignore

    en_abs_sent = "However, high-dose vitamin D supplementation did not improve respiratory infection recovery compared with placebo."
    en_rec = {
        "canonical_id": "ref_en_neg",
        "citekey": "trial2023vitd",
        "title": "Randomized Trial of Vitamin D Supplementation in Respiratory Infection",
        "abstract": f"We enrolled 1200 adults in a double-blind multicenter trial. {en_abs_sent}",
        "verification_status": "verified_in_input_library",
    }
    en_affirm = score_claim_alignment(
        "Prior randomized trials demonstrated that high-dose vitamin D supplementation significantly improved respiratory infection recovery [1].",
        en_rec,
    )
    assert en_affirm["alignment_status"] == "mismatch", f"EN affirmative vs negative abstract must be mismatch, got: {en_affirm}"
    assert en_abs_sent in en_affirm["evidence_basis"], f"Quoted abstract sentence missing in evidence_basis: {en_affirm['evidence_basis']}"
    assert en_abs_sent in en_affirm["library_excerpt"], f"Quoted abstract sentence missing in library_excerpt: {en_affirm['library_excerpt']}"
    assert en_affirm["matched_abstract_sentence"] == en_abs_sent

    en_neg = score_claim_alignment(
        "Prior randomized trials demonstrated that high-dose vitamin D supplementation did not improve respiratory infection recovery [1].",
        en_rec,
    )
    assert en_neg["alignment_status"] == "supported", f"EN matching negative claim should be supported, got: {en_neg}"
    assert en_abs_sent in en_neg["evidence_basis"]

    zh_abs_sent = "结果表明，高剂量维生素D补充剂未改善呼吸道感染患者的临床康复时间，与安慰剂组相比无显著差异。"
    zh_rec = {
        "canonical_id": "ref_zh_neg",
        "citekey": "wang2023vitd",
        "title": "高剂量维生素D补充剂治疗呼吸道感染的随机对照试验",
        "abstract": f"本研究纳入1200例成人患者开展多中心双盲随机对照试验。{zh_abs_sent}",
        "verification_status": "verified_in_input_library",
    }
    zh_affirm = score_claim_alignment(
        "已有随机对照试验表明，高剂量维生素D补充剂显著改善了呼吸道感染患者的临床康复时间 [1]。",
        zh_rec,
    )
    assert zh_affirm["alignment_status"] == "mismatch", f"ZH affirmative vs negative abstract must be mismatch, got: {zh_affirm}"
    assert zh_abs_sent in zh_affirm["evidence_basis"], f"Quoted ZH abstract sentence missing in evidence_basis: {zh_affirm['evidence_basis']}"
    assert zh_abs_sent in zh_affirm["library_excerpt"], f"Quoted ZH abstract sentence missing in library_excerpt: {zh_affirm['library_excerpt']}"
    assert zh_affirm["matched_abstract_sentence"] == zh_abs_sent

    zh_neg = score_claim_alignment(
        "已有随机对照试验表明，高剂量维生素D补充剂未改善呼吸道感染患者的临床康复时间 [1]。",
        zh_rec,
    )
    assert zh_neg["alignment_status"] == "supported", f"ZH matching negative claim should be supported, got: {zh_neg}"
    assert zh_abs_sent in zh_neg["evidence_basis"]

    # Also test end-to-end CLI pipeline with both affirmative (mismatch) and negative (supported) claims citing the same paper
    with tempfile.TemporaryDirectory(prefix="cite_reg_pol_") as tmp:
        root = Path(tmp)
        in_dir = root / "in"
        work_dir = root / "work"
        out_dir = root / "out"
        in_dir.mkdir()
        (in_dir / "case.json").write_text(
            json.dumps({"case_id": "reg-polarity-e2e", "target_style": "gbt7714_numeric"}, ensure_ascii=False),
            encoding="utf-8",
        )
        (in_dir / "refs.bib").write_text(
            "@article{trial2023vitd,\n"
            "  author = {Miller, Jane},\n"
            "  title = {Randomized Trial of Vitamin D Supplementation in Respiratory Infection},\n"
            "  journal = {The Lancet Respiratory Medicine},\n"
            "  year = {2023},\n"
            "  volume = {11},\n"
            "  pages = {100--110},\n"
            "  doi = {10.1016/s2213-2600(23)00001-1},\n"
            f"  abstract = {{We enrolled 1200 adults in a double-blind multicenter trial. {en_abs_sent}}}\n"
            "}\n",
            encoding="utf-8",
        )
        (in_dir / "manuscript.md").write_text(
            "# Polarity Verification\n\n"
            "## Discussion\n\n"
            "Earlier commentary claimed that high-dose vitamin D supplementation significantly improved respiratory infection recovery [1]. "
            "In fact, the primary trial showed that high-dose vitamin D supplementation did not improve respiratory infection recovery [1].\n\n"
            "## References\n\n"
            "[1] Miller J. Randomized Trial of Vitamin D Supplementation in Respiratory Infection[J]. The Lancet Respiratory Medicine, 2023, 11: 100-110. DOI: 10.1016/s2213-2600(23)00001-1.\n",
            encoding="utf-8",
        )
        run_cli(["prepare", "--input-dir", str(in_dir), "--work-dir", str(work_dir), "--output-dir", str(out_dir)])
        run_cli(["sync", "--work-dir", str(work_dir)])
        plan = json.loads((work_dir / "citation_plan.json").read_text(encoding="utf-8"))
        statuses = [a["alignment_status"] for a in plan["claim_alignments"]]
        assert statuses == ["mismatch", "supported"], f"Expected ['mismatch', 'supported'] in same-block E2E run, got: {statuses}"
        # Non-strict audit succeeds with warning; strict audit exits 1 on claim_reference_mismatch
        rc_nonstrict, _, _ = run_cli(["audit", "--work-dir", str(work_dir)], expect_ok=True)
        assert rc_nonstrict == 0
        rc_strict, _, _ = run_cli(["audit", "--work-dir", str(work_dir), "--strict"], expect_ok=False)
        assert rc_strict == 1
        print("  [OK] EN & ZH polarity contradiction detection (unit + E2E sync/audit) PASSED!")


def test_regression_contrastive_clause_polarity_scoping() -> None:
    print("[TEST 10] Regression: clause-scoped polarity verification on multi-metric contrastive abstracts (EN & ZH + E2E)...")
    sys.path.insert(0, str(SUBMISSION_DIR / "scripts"))
    from analyze_manuscript_citations import score_claim_alignment  # type: ignore

    abs_sent = "Adaptive sampling improved classification accuracy but did not reduce training time."
    rec = {
        "canonical_id": "ref_contrast",
        "citekey": "lin2024adaptive",
        "title": "Adaptive Sampling for Scalable Neural Classification",
        "abstract": f"We evaluate active batch selection on deep classifiers. {abs_sent}",
        "verification_status": "verified_in_input_library",
    }

    # --- Unit checks: all 4 polarity quadrants (EN & ZH) + multi-clause + ambiguous scope ---
    unit_cases = [
        # 1. Accuracy + -> supported
        ("Prior work showed that adaptive sampling improved classification accuracy [1].", "supported"),
        ("已有研究表明，自适应采样提高了分类准确率 [1]。", "supported"),
        # 2. Accuracy - -> mismatch
        ("Prior work showed that adaptive sampling did not improve classification accuracy [1].", "mismatch"),
        ("已有研究表明，自适应采样未能提高分类准确率 [1]。", "mismatch"),
        ("已有研究表明，自适应采样的准确率没有提高 [1]。", "mismatch"),
        # 3. Training time reduced (+) -> mismatch
        ("Prior work showed that adaptive sampling reduced training time [1].", "mismatch"),
        ("已有研究表明，自适应采样显著缩短了训练时间 [1]。", "mismatch"),
        ("已有研究表明，自适应采样降低了训练时间 [1]。", "mismatch"),
        # 4. Training time NOT reduced (-) -> supported
        ("Prior work showed that adaptive sampling did not reduce training time [1].", "supported"),
        ("已有研究表明，自适应采样并未缩短训练时间 [1]。", "supported"),
        ("已有研究表明，自适应采样没有减少训练时间 [1]。", "supported"),
        # 5. Multi-clause matching & contradicting claims
        ("Adaptive sampling improved classification accuracy, but did not reduce training time [1].", "supported"),
        ("Adaptive sampling improved classification accuracy and reduced training time [1].", "mismatch"),
    ]
    for claim_txt, expected_status in unit_cases:
        res = score_claim_alignment(claim_txt, rec)
        assert res["alignment_status"] == expected_status, (
            f"Clause polarity failed for {claim_txt!r}: expected {expected_status!r}, got {res}"
        )
        assert abs_sent in res["evidence_basis"], f"Missing quoted abstract sentence in evidence_basis: {res['evidence_basis']}"

    # Ambiguous-scope cases: missing target metric OR overlapping both opposing clauses -> NEVER supported or mismatch!
    ambiguous_claims = [
        "Prior work showed that adaptive sampling improved overall performance [1].",
        "Prior work studied how adaptive sampling affected classification accuracy and training time [1].",
        "已有研究评估了自适应采样方法的整体表现 [1]。",
    ]
    for amb_claim in ambiguous_claims:
        res = score_claim_alignment(amb_claim, rec)
        assert res["alignment_status"] in ("partial_support", "insufficient_library_evidence"), (
            f"Ambiguous-scope claim must not emit supported/mismatch: {amb_claim!r} -> {res}"
        )
        assert "manual" in res["evidence_basis"].lower() or "ambiguous" in res["evidence_basis"].lower(), (
            f"Ambiguous-scope claim missing explicit manual-verification explanation: {res['evidence_basis']}"
        )

    # Also verify Chinese contrastive abstract
    zh_rec = {
        "canonical_id": "ref_contrast_zh",
        "citekey": "chen2024adaptive",
        "title": "面向深度分类任务的自适应采样方法研究",
        "abstract": "自适应采样提高了分类准确率，但并未缩短训练时间。",
        "verification_status": "verified_in_input_library",
    }
    assert score_claim_alignment("自适应采样提高了分类准确率 [1]。", zh_rec)["alignment_status"] == "supported"
    assert score_claim_alignment("自适应采样未能提高分类准确率 [1]。", zh_rec)["alignment_status"] == "mismatch"
    assert score_claim_alignment("自适应采样缩短了训练时间 [1]。", zh_rec)["alignment_status"] == "mismatch"
    assert score_claim_alignment("自适应采样并未缩短训练时间 [1]。", zh_rec)["alignment_status"] == "supported"

    # --- E2E CLI checks (prepare -> sync -> audit --strict) across all 4 quadrants (EN + ZH) & ambiguous scope ---
    e2e_scenarios = [
        ("en_acc_pos", "Prior work showed that adaptive sampling improved classification accuracy [1].", "supported", 0),
        ("zh_acc_pos", "已有研究表明，自适应采样提高了分类准确率 [1]。", "supported", 0),
        ("en_acc_neg", "Prior work showed that adaptive sampling did not improve classification accuracy [1].", "mismatch", 1),
        ("zh_acc_neg_1", "已有研究表明，自适应采样的准确率没有提高 [1]。", "mismatch", 1),
        ("zh_acc_neg_2", "已有研究表明，自适应采样未能提高分类准确率 [1]。", "mismatch", 1),
        ("en_time_pos", "Prior work showed that adaptive sampling reduced training time [1].", "mismatch", 1),
        ("zh_time_pos", "已有研究表明，自适应采样显著缩短了训练时间 [1]。", "mismatch", 1),
        ("en_time_neg", "Prior work showed that adaptive sampling did not reduce training time [1].", "supported", 0),
        ("zh_time_neg", "已有研究表明，自适应采样并未缩短训练时间 [1]。", "supported", 0),
        ("en_ambiguous", "Prior work studied how adaptive sampling affected classification accuracy and training time [1].", "partial_support", 0),
    ]
    bib_str = (
        "@article{lin2024adaptive,\n"
        "  author = {Lin, Wei and Park, Jihoon},\n"
        "  title = {Adaptive Sampling for Scalable Neural Classification},\n"
        "  journal = {IEEE Transactions on Neural Networks},\n"
        "  year = {2024},\n"
        "  volume = {35},\n"
        "  pages = {120--134},\n"
        "  doi = {10.1109/tnn.2024.000120},\n"
        f"  abstract = {{We evaluate active batch selection on deep classifiers. {abs_sent}}}\n"
        "}\n"
    )
    ref_line = (
        "[1] LIN W, PARK J. Adaptive Sampling for Scalable Neural Classification[J]. "
        "IEEE Transactions on Neural Networks, 2024, 35: 120-134. DOI: 10.1109/tnn.2024.000120.\n"
    )

    with tempfile.TemporaryDirectory(prefix="cite_reg_clause_e2e_") as tmp:
        root = Path(tmp)
        for tag, claim_sent, exp_status, exp_rc in e2e_scenarios:
            in_dir = root / f"{tag}_in"
            work_dir = root / f"{tag}_work"
            out_dir = root / f"{tag}_out"
            in_dir.mkdir()
            (in_dir / "case.json").write_text(
                json.dumps({"case_id": f"reg-clause-{tag}", "target_style": "gbt7714_numeric"}, ensure_ascii=False),
                encoding="utf-8",
            )
            (in_dir / "refs.bib").write_text(bib_str, encoding="utf-8")
            (in_dir / "manuscript.md").write_text(
                f"# Contrastive Polarity E2E ({tag})\n\n"
                f"## Introduction\n\n"
                f"{claim_sent}\n\n"
                f"## References\n\n"
                f"{ref_line}",
                encoding="utf-8",
            )
            run_cli(["prepare", "--input-dir", str(in_dir), "--work-dir", str(work_dir), "--output-dir", str(out_dir)])
            run_cli(["sync", "--work-dir", str(work_dir)])
            rc, _, _ = run_cli(["audit", "--work-dir", str(work_dir), "--strict"], expect_ok=(exp_rc == 0))
            assert rc == exp_rc, f"E2E scenario {tag!r}: expected strict audit rc={exp_rc}, got {rc}"
            plan = json.loads((work_dir / "citation_plan.json").read_text(encoding="utf-8"))
            assert len(plan["claim_alignments"]) == 1, f"E2E scenario {tag!r}: expected 1 alignment, got {plan['claim_alignments']}"
            got_status = plan["claim_alignments"][0]["alignment_status"]
            assert got_status == exp_status, (
                f"E2E scenario {tag!r}: expected alignment_status={exp_status!r}, got {got_status!r} ({plan['claim_alignments'][0]})"
            )
    print(f"  [OK] Clause-scoped contrastive polarity verification ({len(unit_cases)} unit + {len(ambiguous_claims)} ambiguous + {len(e2e_scenarios)} E2E strict-audit cases) PASSED!")


def test_style_and_inline_discovery() -> None:
    print("[TEST 11] Citation style boundaries, inline instructions, and real PDF input priority...")
    from case_bootstrap import detect_target_style, sniff_text_content_role
    from common import read_json, write_json_atomic
    try:
        import pymupdf as pdf_module
    except ImportError:
        import fitz as pdf_module

    prose = "A capable team studies capacity and apparent changes in Japan and signs the signature."
    for phrase, style in (("IEEE", "ieee"), ("Nature citation", "nature"), ("Vancouver", "vancouver"), ("APA 7th", "apa7")):
        assert detect_target_style({"description": prose}, f"Use {phrase}.", "", ".md")["target_style"] == style
    assert detect_target_style({}, prose, "", ".md")["target_style"] == "ieee"
    assert detect_target_style({"citation_style": "APA 7th"}, "Our source used IEEE.", "", ".md")["target_style"] == "apa7"
    assert sniff_text_content_role("Darwin, C. (1859). *On the Origin of Species*. John Murray.")[0] == "library"

    with tempfile.TemporaryDirectory(prefix="cite_v3_pdf_") as tmp:
        root = Path(tmp)
        input_dir, work, out = root / "input", root / "work", root / "out"
        input_dir.mkdir()
        sibling = root / "input-shadow"
        sibling.mkdir()
        (sibling / "outside.md").write_text("# Outside input\n", encoding="utf-8")
        with pdf_module.open() as pdf:
            pdf.new_page().insert_text((72, 72), "1. Introduction\nThe measurements use a calibrated instrument.")
            pdf.new_page().insert_text((72, 72), "1.1 Results\nThe trend persists after normalization.")
            pdf.save(str(input_dir / "study.pdf"))
        style_instruction = "Use GB/T 7714-2015 numeric citation style"
        write_json_atomic(input_dir / "case.json", {
            "case_id": "real-pdf",
            "manuscript": "See the supplied PDF manuscript for the experiment, measurements, findings and full scientific context.",
            "manuscript_path": "../input-shadow/outside.md",
            "document": "Consult the attached study from the provided materials and preserve all original scientific statements.",
            "references": style_instruction,
            "materials": {"bibliography": [style_instruction, "Keep the references in order."]},
        })
        (input_dir / "task.md").write_text(f"```bibtex\n{style_instruction}\n```\n", encoding="utf-8")
        args = ["--input-dir", str(input_dir), "--work-dir", str(work), "--output-dir", str(out)]
        run_cli(args, script=SUBMISSION_DIR / "scripts" / "case_bootstrap.py")
        checkpoint = read_json(out / "result.json")
        assert checkpoint["stage"] == "bootstrapped" and checkpoint["case_status"] == "partial"
        assert checkpoint["document_structure"]["pdf_page_count"] == 2
        manifest = read_json(work / "manifest.json")
        assert manifest["primary_manuscript"]["relative_path"] == "study.pdf"
        assert len(manifest["manuscripts"]) == 1 and not manifest["libraries"]
        assert not (work / "_inline_inputs").exists(), manifest
        run_cli(["prepare", *args])
        structure = read_json(out / "result.json")["document_structure"]
        assert structure["manuscript_format"] == "pdf" and structure["raw_reference_count"] == 0
        intro = structure["sections"][0]
        assert intro["title"] == "Introduction" and intro["page"] == 1 and intro["block_id"]
        assert intro["children"][0]["title"] == "Results" and intro["children"][0]["page"] == 2


def test_identifier_and_book_roundtrips() -> None:
    print("[TEST 12] DOI and arXiv validity, plus strict APA/IEEE book roundtrips...")
    from common import extract_doi_year, normalize_doi, read_json, validate_doi_syntax, write_json_atomic
    from parse_and_dedup_library import parse_bibtex, parse_formatted_reference_line

    sici = "10.1002/(SICI)1097-4571(199605)47:5<360::AID-ASI3>3.0.CO;2--Q+"
    assert normalize_doi("https://doi.org/" + sici) == sici.lower()
    assert validate_doi_syntax(sici)["valid"] and validate_doi_syntax("10.1002/series<part+2>")["valid"]
    assert not validate_doi_syntax("10.1002/not a doi")["valid"]
    assert extract_doi_year("10.1088/1742-6596/1995/1/012019") is None
    assert extract_doi_year("10.1038/s42256-024-00801-2") == 2024
    for value, prefix, expected in (
        ("2402.12345", "", "2402.12345"),
        ("2400.12345", "", ""),
        ("2413.12345", "", ""),
        ("pmid:2402.12345", "PubMed", ""),
        ("other2402.12345tag", "", ""),
        ("arXiv:hep-th/9901001v2", "", "hep-th/9901001"),
        ("hep-th/9901001", "arXiv", "hep-th/9901001"),
    ):
        rec = parse_bibtex(f"@misc{{arx, title={{A record}}, eprint={{{value}}}, archivePrefix={{{prefix}}}}}", "arx.bib")[0]
        assert rec["arxiv_id"] == expected, (value, rec["arxiv_id"])

    with tempfile.TemporaryDirectory(prefix="cite_v3_books_") as tmp:
        root = Path(tmp)
        input_dir = root / "input"
        input_dir.mkdir()
        title = "On the Origin of Species"
        (input_dir / "draft.md").write_text("# Origins\n\nThe book describes natural selection [1].\n", encoding="utf-8")
        (input_dir / "books.bib").write_text(
            f"@book{{darwin, title={{{title}}}, author={{Darwin, Charles}}, year={{1859}}, publisher={{John Murray}}}}", encoding="utf-8"
        )
        for style in ("apa7", "ieee"):
            work, out = root / (style + "_work"), root / (style + "_out")
            write_json_atomic(input_dir / "case.json", {"target_style": style})
            run_cli(["auto-sync", "--input-dir", str(input_dir), "--work-dir", str(work), "--output-dir", str(out), "--strict"])
            line = (out / "references_formatted.md").read_text(encoding="utf-8").splitlines()[2]
            parsed = parse_formatted_reference_line(line, "references_formatted.md", 1)
            assert parsed and parsed["title"] == title and parsed["year"] == 1859
            assert parsed["ref_type"] == "book" and parsed["publisher"] == "John Murray"
            assert read_json(out / "result.json")["case_status"] == "completed"


def test_distinct_doi_clusters_and_nature_year_suffix() -> None:
    print("[TEST 13] Transitive DOI guard and independent multi-volume audit...")
    from common import read_json, write_json_atomic

    with tempfile.TemporaryDirectory(prefix="cite_v3_clusters_") as tmp:
        root = Path(tmp)
        input_dir, work, out = root / "input", root / "work", root / "out"
        input_dir.mkdir()
        write_json_atomic(input_dir / "case.json", {"target_style": "nature"})
        (input_dir / "draft.md").write_text(
            "# Introduction\n\nThe author discusses model bounds [1]. The companion paper covers related bounds [2].\n", encoding="utf-8",
        )
        rows = [("work_a", "10.2020/bounds-a"), ("work_no_doi", ""), ("work_b", "10.2020/bounds-b")]
        (input_dir / "library.bib").write_text("\n".join(
            f"@article{{{key}, author={{Smith, Amy}}, title={{Calibration of Model Bounds}}, "
            f"journal={{Journal of Model Calibration}}, year={{2023}}, volume={{7}}, pages={{10--20}}, doi={{{doi}}}}}"
            for key, doi in rows
        ), encoding="utf-8")
        run_cli(["auto-sync", "--input-dir", str(input_dir), "--work-dir", str(work), "--output-dir", str(out), "--strict"])
        canonical = read_json(work / "library_canonical.json")
        assert {r["doi"] for r in canonical["records"]} == {"10.2020/bounds-a", "10.2020/bounds-b"}
        decisions = read_json(work / "dedup_decisions.json")
        assert decisions["summary"]["canonical_records"] == 2
        assert any(r["reason"] == "distinct_dois_in_clusters" for r in decisions["rejected_near_duplicates"])
        synced = work / "manuscript_synced.md"
        text = synced.read_text(encoding="utf-8")
        assert "(2023)" in text
        synced.write_text(text.replace("(2023)", "(2023a)", 1), encoding="utf-8")
        run_cli(["audit", "--work-dir", str(work), "--strict"])
        checks = read_json(work / "citation_audit_report.json")["checks"]
        assert checks["deduplication_integrity"]["passed"] and checks["style_conformance"]["passed"]


def test_footnote_and_latex_grounding() -> None:
    print("[TEST 14] Footnote synchronization, citation guards, Chinese surnames, and escaped LaTeX...")
    from analyze_manuscript_citations import extract_citations_from_text, match_author_year_to_canonical, split_sentences_with_spans
    from common import parse_author_name, read_json, write_json_atomic

    snippet = r"Interval [0, 1], code `[3]`, math $x \in [5, 6]$ and \([4, 5]\) stay intact [2, 4]."
    assert [hit["raw"] for hit in extract_citations_from_text(snippet)] == ["[2, 4]"]
    assert len(split_sentences_with_spans("Smith (n.d.) assessed bias. The experiment followed.")) == 2
    for text in ("仇颖（2023）报告了该结果。", "该结果已报告（仇，2023）。"):
        clause = extract_citations_from_text(text)[0]["targets"][0]
        assert match_author_year_to_canonical(clause, [{"year": 2023, "authors": [parse_author_name("仇颖")], "canonical_id": "ref_a"}]) == "ref_a"
    latex_inline = r"Observed 10\% \cite{real}. % Ignore \cite{fake}"
    assert [hit["targets"] for hit in extract_citations_from_text(latex_inline, is_latex=True)] == [["real"]]

    with tempfile.TemporaryDirectory(prefix="cite_v3_footnotes_") as tmp:
        root = Path(tmp)
        input_dir, work, out = root / "input", root / "work", root / "out"
        input_dir.mkdir()
        write_json_atomic(input_dir / "case.json", {"target_style": "apa7", "notation_mode": "footnote"})
        (input_dir / "draft.md").write_text(
            "# Introduction\n\nA previous study assessed stable calibration bounds [^7].\n\n"
            "[^7]: Smith, A. (2023). Stable calibration bounds. *Testing Journal*, *1*, 10–15.\n",
            encoding="utf-8",
        )
        run_cli(["auto-sync", "--input-dir", str(input_dir), "--work-dir", str(work), "--output-dir", str(out), "--strict"])
        synced = work / "manuscript_synced.md"
        text = synced.read_text(encoding="utf-8")
        assert "[^1]" in text and "[^1]:" in text and "[^7]" not in text and "<<UNRESOLVED:" not in text
        plan_file = work / "citation_plan.json"
        plan = read_json(plan_file)
        canonical_id = plan["old_ref_to_canonical"]["footnote:7"]
        checks = read_json(work / "citation_audit_report.json")["checks"]
        assert checks["bidirectional_sync"]["cited_canonical_ids"] == [canonical_id]
        assert checks["metadata_and_anti_fabrication"]["cited_canonical_checked"] == 1
        assert checks["claim_alignment_ledger"]["alignment_records"] == 1
        write_json_atomic(plan_file, {**plan, "claim_alignments": []})
        rc, stdout, _ = run_cli(["audit", "--work-dir", str(work), "--strict"], expect_ok=False)
        assert rc == 1 and "missing_claim_alignment_coverage" in stdout
        synced.write_text(text.replace("Stable calibration bounds.", "Nonexistent galaxy metadata."), encoding="utf-8")
        rc, stdout, _ = run_cli(["audit", "--work-dir", str(work), "--strict"], expect_ok=False)
        assert rc == 1 and "ungrounded_bibliography_entry" in stdout

    with tempfile.TemporaryDirectory(prefix="cite_v3_tex_") as tmp:
        root = Path(tmp)
        input_dir, work, out = root / "input", root / "work", root / "out"
        input_dir.mkdir()
        write_json_atomic(input_dir / "case.json", {"target_style": "ieee"})
        (input_dir / "draft.tex").write_text(
            "\\documentclass{article}\n\\begin{document}\n\\section{Introduction}\n"
            "% Only an example \\cite{comment_only}\n" + latex_inline + "\n\\end{document}\n",
            encoding="utf-8",
        )
        (input_dir / "library.bib").write_text(
            "@article{real, author={Smith, Amy}, title={Bounds_2 at 50% for R&D #2}, "
            "journal={Data & Methods}, year={2023}, volume={1}, pages={10--15}}",
            encoding="utf-8",
        )
        run_cli(["auto-sync", "--input-dir", str(input_dir), "--work-dir", str(work), "--output-dir", str(out), "--strict"])
        manuscript = (out / "manuscript_synced.tex").read_text(encoding="utf-8")
        assert r"% Only an example \cite{comment_only}" in manuscript and "<<UNRESOLVED" not in manuscript
        bibitem = next(line for line in manuscript.splitlines() if line.startswith(r"\bibitem"))
        assert r"\emph{Data \& Methods}" in bibitem and "*" not in bibitem
        for content in (bibitem, (out / "references_canonical.bib").read_text(encoding="utf-8")):
            assert r"Bounds\_2 at 50\% for R\&D \#2" in content


def test_contract_shapes_and_placeholder_check() -> None:
    print("[TEST 15] Contract declarations, exact semantic keys, and recursive placeholder detection...")
    from common import find_contract_placeholder_leaks, preserve_output_contract

    for declaration in (
        ["summary", "custom_reference_commentary"],
        [{"name": "summary", "type": "string"}, {"field": "custom_reference_commentary", "type": "string"}],
        {"schema": {"type": "object", "properties": {"summary": {"type": "string"}, "custom_reference_commentary": {"type": "string"}}}},
        {"fields": {"summary": None}, "required_fields": ["custom_reference_commentary"]},
    ):
        case = {"case_id": "contract-shapes", "output_contract": declaration}
        result = preserve_output_contract(case, {"summary": "Processed the sources."}, {"references": ["Verified actual ref"]})
        assert result["summary"] == "Processed the sources." and result["custom_reference_commentary"] is None
        assert result["output_contract"] == declaration
        assert {"required_fields", "properties", "fields", "schema"}.isdisjoint(result)
        assert find_contract_placeholder_leaks(case, result) == [
            {"path": "custom_reference_commentary", "reason": "missing_required_field"}
        ]
    case = {"output_contract": {
        "literal_token": "citations_v108",
        "literal_false": False,
        "declared": {"type": "string", "description": "The supplied paragraph about citation choices."},
        "inline_template": "Write the Chinese interpretation here.",
        "deep": {"type": "object"},
        "real_content": {"type": "string"},
        "unfilled_count": {"type": "integer"},
        "unfilled_flag": {"type": "boolean"},
    }}
    known = {"literal_token": "wrong_override_should_not_come_from_substring_rules"}
    result = preserve_output_contract(case, {}, semantic_data=known, contract_values={
        "declared": "The supplied paragraph about citation choices.",
        "inline_template": "Write the Chinese interpretation here.",
        "deep": {"values": ["TBD", "TODO", ["string"], "a|b", "<...>", "before <<CITE:ref_001>>", {"stop": "<<UNRESOLVED:3>>"}]},
        "real_content": "The TODO label appears in the source. Our finding uses p < 0.05 and the text describes A|B in context. 这是基于原始材料撰写的正文。",
    })
    assert result["literal_token"] == "citations_v108" and result["literal_false"] is False
    assert result["unfilled_count"] is None and result["unfilled_flag"] is None
    leaks = {hit["path"]: hit["reason"] for hit in find_contract_placeholder_leaks(case, result)}
    assert leaks["declared"] == leaks["inline_template"] == "unchanged_template"
    assert "real_content" not in leaks
    assert set(leaks) == {"declared", "inline_template", "unfilled_count", "unfilled_flag"} | {
        *(f"deep.values[{i}]" for i in range(6)), "deep.values[6].stop",
    }


def test_topic108_export_policy() -> None:
    print("[TEST 16] Topic 108 checkpoint, eight checks, strict export, and safe output mirrors...")
    from common import CITATION_AUDIT_AXES, read_json, write_json_atomic

    with tempfile.TemporaryDirectory(prefix="cite_v3_export_") as tmp:
        root = Path(tmp)
        input_dir, work, out = root / "input", root / "work", root / "out"
        input_dir.mkdir()
        requested_ms = "revisions/revised_manuscript_with_refs.md"
        requested_json = "custom/investigator_data.json"
        requested_report = "reports/verification_summary.md"
        output_contract = {
            "deliverable_token": "exact_evaluator_token",
            "required_fields": ["case_id", "primary_manuscript_output", "audit_ok", "verified"],
            "properties": {
                "polished_chinese": {"type": "string", "description": "Write the requested Chinese passage."},
                "polished_english": {"type": "string", "description": "Write the requested English passage."},
                "nested_report": {"type": "object", "properties": {"outcomes": {"type": "array"}}, "required": ["outcomes"]},
                "explicit_zero": {"type": "integer"},
                "explicit_false": {"type": "boolean"},
            },
        }
        write_json_atomic(input_dir / "case.json", {
            "case_id": "topic-108",
            "target_style": "ieee",
            "output_contract": output_contract,
            "output_files": [requested_ms, requested_json, "../escaped.bib"],
        })
        (input_dir / "task.md").write_text(f"Save a report at `/app/output/{requested_report}`.\n", encoding="utf-8")
        (input_dir / "draft.md").write_text(
            "# Calibration\n\n## Methods\n\nA previous study established a two-point calibration method [1].\n",
            encoding="utf-8",
        )
        (input_dir / "library.bib").write_text(
            "@article{method, author={Smith, Amy}, title={Two-Point Calibration Method}, "
            "journal={Testing Journal}, year={2022}, volume={4}, pages={11--19}}",
            encoding="utf-8",
        )
        run_cli(["prepare", "--input-dir", str(input_dir), "--work-dir", str(work), "--output-dir", str(out)])
        checkpoint = read_json(out / "result.json")
        assert checkpoint["parse_status"] == "ok" and checkpoint["case_status"] == "partial"
        assert checkpoint["verification"]["status"] == "pending"
        assert checkpoint["document_structure"]["citation_count"] == 1
        audit_args = ["audit", "--work-dir", str(work), "--strict"]
        export_args = ["--work-dir", str(work), "--output-dir", str(out), "--strict"]
        run_cli(["sync", "--work-dir", str(work)])
        run_cli(audit_args)

        code, _, _ = run_cli(["export", *export_args], expect_ok=False)
        assert code == 1
        partial = read_json(out / "result.json")
        assert partial["status"] == partial["case_status"] == "partial" and partial["parse_status"] == "ok"
        assert partial["audit_overall_status"] in ("PASS", "PASS_WITH_WARNINGS")
        assert partial["verification"]["status"] == partial["output_contract_integrity"]["status"] == "fail"
        assert partial["audit_passed"] is partial["verification_passed"] is partial["audit_ok"] is partial["verified"] is False
        assert partial["explicit_zero"] is None and partial["explicit_false"] is None
        assert set(partial["verification"]["checks"]) == {*CITATION_AUDIT_AXES, "output_contract_integrity"}
        assert partial["output_contract"] == output_contract and partial["deliverable_token"] == "exact_evaluator_token"
        assert {"required_fields", "properties", "schema", "fields"}.isdisjoint(partial)
        assert not (out / requested_json).exists() and not (root / "escaped.bib").exists()
        assert (out / requested_ms).read_bytes() == (out / "manuscript_synced.md").read_bytes()
        assert (out / requested_report).read_bytes() == (out / "dedup_and_sync_report.md").read_bytes()

        values_file = root / "contract_values.json"
        supplied = {
            "polished_chinese": "我们用原始记录校核每个来源，并在正文写明 p < 0.05 的适用条件。",
            "polished_english": "The TODO annotation was discussed in the supplied text. The study reports p < 0.05.",
            "nested_report": {"outcomes": ["来源已核对。", "No unknown claims were added."]},
            "explicit_zero": 0,
            "explicit_false": False,
            "case_status": "completed",
            "audit_ok": True,
        }
        write_json_atomic(out / requested_json, {"case_specific": ["grounded output"]})
        write_json_atomic(values_file, supplied)
        run_cli(["export", *export_args, "--contract-values", str(values_file)])
        final = read_json(out / "result.json")
        assert final["status"] == final["case_status"] == "completed" and final["parse_status"] == "ok"
        assert final["contract_leaks"] == [] and final["audit_passed"] is True
        for key in ("polished_chinese", "polished_english", "nested_report", "explicit_zero", "explicit_false"):
            assert final[key] == supplied[key]
        structure = final["document_structure"]
        assert structure["manuscript_file"] == "draft.md" and structure["manuscript_format"] == "md"
        assert structure["sections"][0]["children"][0]["title"] == "Methods"
        assert structure["sections"][0]["children"][0]["line_start"] == 3
        assert structure["citation_count"] == structure["raw_reference_count"] == structure["canonical_reference_count"] == 1
        assert structure["unresolved_citation_count"] == structure["uncited_reference_count"] == 0
        assert structure["claim_alignment_counts"]["total"] == 1

        write_json_atomic(values_file, {**supplied, "nested_report": {"outcomes": ["TODO"]}})
        export_script = SUBMISSION_DIR / "scripts" / "export_package.py"
        code, _, _ = run_cli([*export_args, "--contract-values", str(values_file)], expect_ok=False, script=export_script)
        assert code == 1
        run_cli([*export_args, "--contract-values", str(values_file), "--allow-partial"], script=export_script)
        partial = read_json(out / "result.json")
        assert partial["case_status"] == "partial" and partial["contract_leaks"] == [{"path": "nested_report.outcomes[0]", "reason": "placeholder"}]
        assert partial["audit_ok"] is partial["verified"] is False

        # A failing citation audit independently fails the gate with complete contract values.
        write_json_atomic(values_file, supplied)
        synced = work / "manuscript_synced.md"
        synced.write_text(synced.read_text(encoding="utf-8").replace("method [1]", "method [99]"), encoding="utf-8")
        code, _, _ = run_cli(audit_args, expect_ok=False)
        assert code == 1
        code, _, _ = run_cli(["export", *export_args, "--contract-values", str(values_file)], expect_ok=False)
        assert code == 1
        run_cli(["export", *export_args, "--contract-values", str(values_file), "--allow-partial"])
        failed = read_json(out / "result.json")
        assert failed["parse_status"] == "ok" and failed["case_status"] == "partial"
        assert failed["contract_leaks"] == [] and failed["audit_overall_status"] == "FAIL"
        assert failed["verification"]["status"] == failed["output_contract_integrity"]["status"] == "fail"
        assert (out / requested_ms).read_bytes() == synced.read_bytes()
        assert read_json(out / requested_json) == {"case_specific": ["grounded output"]}


def test_empty_input_is_blocked() -> None:
    print("[TEST 17] Empty input cannot pass audit or export as completed...")
    from common import read_json, write_json_atomic

    with tempfile.TemporaryDirectory(prefix="cite_v3_empty_") as tmp:
        root = Path(tmp)
        input_dir, work, out = root / "input", root / "work", root / "out"
        input_dir.mkdir()
        write_json_atomic(input_dir / "case.json", {"case_id": "empty", "references": "Use GB/T 7714-2015 numeric citation style"})
        common_args = ["--input-dir", str(input_dir), "--work-dir", str(work), "--output-dir", str(out)]
        run_cli(["prepare", *common_args])
        checkpoint = read_json(out / "result.json")
        assert checkpoint["parse_status"] == "failed" and checkpoint["case_status"] == "blocked"
        assert checkpoint["missing_information"][0]["code"] == "no_usable_input"
        code, _, _ = run_cli(["auto-sync", *common_args, "--strict"], expect_ok=False)
        assert code == 1
        result = read_json(out / "result.json")
        assert result["parse_status"] == "failed" and result["case_status"] == "blocked" and result["status"] != "completed"
        assert result["audit_overall_status"] == "FAIL" and result["verification"]["status"] == "fail"
        assert len(result["verification"]["checks"]) == 8
        audit = read_json(out / "citation_audit_report.json")
        assert any(issue["code"] == "empty_input" for issue in audit["errors"])


def main() -> int:
    test_full_lifecycle_and_fault_injection()
    test_latex_and_docx_and_convert_bib()
    test_no_bib_embedded_and_inline_case_json()
    test_pubmed_nbib_anomalies_and_bib_only_mode()
    test_plan_edit_cli_helper()
    test_regression_single_author_narrative_citations()
    test_regression_units_and_math_powers_preserved()
    test_regression_claim_polarity_contradiction()
    test_regression_contrastive_clause_polarity_scoping()
    test_style_and_inline_discovery()
    test_identifier_and_book_roundtrips()
    test_distinct_doi_clusters_and_nature_year_suffix()
    test_footnote_and_latex_grounding()
    test_contract_shapes_and_placeholder_check()
    test_topic108_export_policy()
    test_empty_input_is_blocked()
    test_harbor_submission_compliance()
    print("\nALL TESTS PASSED 100%!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
