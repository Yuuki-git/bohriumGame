#!/usr/bin/env python3
"""Comprehensive end-to-end & Harbor compliance test suite for literature-translation Skill.

Run with:
    PYTHONDONTWRITEBYTECODE=1 python tests/test_skill.py
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List

import pymupdf
import yaml
from PIL import Image, ImageDraw

CHALLENGE_DIR = Path(__file__).resolve().parent.parent
SUBMISSION_DIR = CHALLENGE_DIR / "submission"
SCRIPTS_DIR = SUBMISSION_DIR / "scripts"
WORKFLOW_PY = SCRIPTS_DIR / "translate_workflow.py"
SEGMENT_PY = SCRIPTS_DIR / "segment_source.py"
AUDIT_PY = SCRIPTS_DIR / "audit_translation.py"


def run_cmd(args: List[str], expect_rc: int = 0) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONUTF8"] = "1"
    proc = subprocess.run(
        [sys.executable] + args,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
    )
    if proc.returncode != expect_rc:
        raise AssertionError(
            f"Command failed (rc={proc.returncode}, expected={expect_rc}): {' '.join(args)}\n"
            f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
        )
    return proc


def create_two_column_scientific_pdf(pdf_path: Path, tmp_dir: Path) -> None:
    """Synthesize a realistic 3-page scientific PDF:
    - Page 1: Running header/footer, full-width title & abstract, 2-column body with
      cross-line hyphenation and cross-column paragraph continuation.
    - Page 2: Running header/footer, display equation (1), figure caption, table caption,
      conclusion repeating locked terms, and reference entry.
    - Page 3: Pure raster scanned image-only page (zero extractable text layer).
    """
    doc = pymupdf.open()
    W, H = 595, 842  # A4 points
    header = "Journal of Sustainable Photochemistry · Vol. 18 (2026)"

    def _box(page, rect, text, fontsize=9.5, fontname="helv"):
        rc = page.insert_textbox(pymupdf.Rect(*rect), text, fontsize=fontsize, fontname=fontname)
        assert rc >= 0, f"PDF fixture textbox overflowed for: {text[:50]} (rc={rc})"

    # --- PAGE 1 ---
    p1 = doc.new_page(width=W, height=H)
    _box(p1, (40, 20, W - 40, 44), header, fontsize=8, fontname="helv")
    _box(
        p1,
        (40, 56, W - 40, 112),
        "Visible-Light Photocatalytic Hydrogen Evolution over Defective Graphitic Carbon Nitride Nanosheets",
        fontsize=15,
        fontname="hebo",
    )
    _box(p1, (40, 116, W - 40, 142), "Abstract", fontsize=11, fontname="hebo")
    _box(
        p1,
        (40, 144, W - 40, 232),
        "Visible-light photocatalytic hydrogen evolution (PHE) over defective graphitic carbon nitride "
        "(g-C3N4) nanosheets achieved a production rate of 12.4 ± 0.3 mmol g^-1 h^-1 (p < 0.01) [1, 2]. "
        "However, the pristine catalyst did not exhibit statistically significant degradation during 24 h, "
        "and stable activity was observed only under anaerobic conditions.",
        fontsize=9.5,
        fontname="helv",
    )

    # Left column (x: 40..285)
    _box(p1, (40, 240, 285, 266), "1. Introduction", fontsize=11, fontname="hebo")
    _box(
        p1,
        (40, 270, 285, 445),
        "Solar-driven water splitting offers a clean pathway for renewable fuel generation. "
        "In particular, photo-\ncatalytic systems based on polymeric semiconductors have drawn broad interest "
        "because rapid charge-carrier recombination (CCR) limits quantum efficiency in conventional bulk samples [1]. "
        "Recent defect engineering strategies suppress recombination effectively.",
        fontsize=9.5,
        fontname="helv",
    )
    _box(
        p1,
        (40, 458, 285, 600),
        "Although noble-metal cocatalysts remain expensive, optimizing surface nitrogen vacancies improves "
        "interfacial electron extraction without altering the crystal lattice [2].",
        fontsize=9.5,
        fontname="helv",
    )

    # Right column (x: 310..555)
    _box(p1, (310, 240, 555, 266), "2. Results and Discussion", fontsize=11, fontname="hebo")
    _box(
        p1,
        (310, 270, 555, 470),
        "As summarized in Fig. 1 and Table 1, nitrogen-vacancy modulation suppressed charge-carrier recombination "
        "by 48.5% compared with pristine g-C3N4 [2]. However, introducing excessive defects reduced optical absorption "
        "at 420 nm and failed to enhance photocatalytic hydrogen evolution further, as described by Eq. (1) in",
        fontsize=9.5,
        fontname="helv",
    )
    _box(p1, (275, 800, 320, 826), "1", fontsize=9, fontname="helv")

    # --- PAGE 2 ---
    p2 = doc.new_page(width=W, height=H)
    _box(p2, (40, 20, W - 40, 44), header, fontsize=8, fontname="helv")
    # Continuation of right-column paragraph from Page 1 (tests cross-page stitching!)
    _box(
        p2,
        (40, 56, W - 40, 96),
        "the kinetic rate expression derived for competitive surface electron trapping.",
        fontsize=9.5,
        fontname="helv",
    )
    _box(
        p2,
        (60, 108, W - 60, 136),
        "r_H2 = k * I^0.5 / (1 + K_a * C_O2)    (1)",
        fontsize=10,
        fontname="cour",
    )
    _box(
        p2,
        (40, 148, W - 40, 196),
        "Fig. 1. Time-resolved photocatalytic hydrogen evolution kinetics over defective g-C3N4 under visible-light irradiation (420 nm).",
        fontsize=9.5,
        fontname="helv",
    )
    _box(
        p2,
        (40, 206, W - 40, 248),
        "Table 1. Comparative photocatalytic hydrogen evolution rates and charge-carrier recombination lifetimes.",
        fontsize=9.5,
        fontname="helv",
    )
    _box(p2, (40, 260, W - 40, 286), "3. Conclusion", fontsize=11, fontname="hebo")
    _box(
        p2,
        (40, 290, W - 40, 385),
        "In summary, defective g-C3N4 nanosheets markedly enhance visible-light photocatalytic hydrogen evolution "
        "(p < 0.01) by inhibiting charge-carrier recombination. Nevertheless, oxygen infiltration remains detrimental "
        "and long-term operation is viable only under anaerobic conditions.",
        fontsize=9.5,
        fontname="helv",
    )
    _box(p2, (40, 396, W - 40, 422), "References", fontsize=11, fontname="hebo")
    _box(
        p2,
        (40, 426, W - 40, 468),
        "[1] Smith, A.; Lin, B. Photocatalytic Water Splitting. J. Catal. 2024, 412, 100-112. https://doi.org/10.1016/j.jcat.2024.01.001",
        fontsize=8.5,
        fontname="helv",
    )
    _box(
        p2,
        (40, 474, W - 40, 514),
        "[2] Chen, C. et al. Defect Engineering in g-C3N4. Adv. Mater. 2025, 37, 2401122.",
        fontsize=8.5,
        fontname="helv",
    )
    _box(p2, (275, 800, 320, 826), "2", fontsize=9, fontname="helv")

    # --- PAGE 3: Scanned image-only page (no text layer!) ---
    img_path = tmp_dir / "scanned_page3.png"
    img = Image.new("RGB", (600, 800), color=(248, 248, 245))
    draw = ImageDraw.Draw(img)
    draw.rectangle([40, 40, 560, 760], outline=(80, 80, 80), width=3)
    draw.text((70, 80), "SCANNED SUPPLEMENTARY SPECTRUM (IMAGE ONLY)", fill=(30, 30, 30))
    img.save(img_path)
    p3 = doc.new_page(width=W, height=H)
    p3.insert_image(pymupdf.Rect(30, 30, W - 30, H - 30), filename=str(img_path))

    doc.save(str(pdf_path))
    doc.close()


def test_pdf_full_lifecycle_and_fault_injection() -> None:
    print("[TEST 1] Multi-page 2-column PDF + scanned page + fault injection & repair lifecycle...")
    with tempfile.TemporaryDirectory(prefix="lit_trans_pdf_") as td:
        tmp = Path(td)
        input_dir = tmp / "input"
        work_dir = tmp / "work"
        output_dir = tmp / "output"
        input_dir.mkdir()

        pdf_path = input_dir / "paper_2col.pdf"
        create_two_column_scientific_pdf(pdf_path, tmp)

        case_data = {
            "case_id": "test-pdf-case-001",
            "title": "Two-Column Scientific PDF Translation Test",
            "target_language": "zh",
            "source_files": ["paper_2col.pdf"],
            "glossary": {
                "photocatalytic hydrogen evolution": "光催化析氢"
            },
            "output_contract": {
                "case_id": "test-pdf-case-001",
                "custom_evaluator_token": "preserve-me-exact",
                "status": "",
                "summary": "",
                "translation": "",
                "glossary": {},
                "sources": [],
                "uncertainty": [],
                "change_records": [],
            },
        }
        (input_dir / "case.json").write_text(json.dumps(case_data, ensure_ascii=False, indent=2), encoding="utf-8")
        (input_dir / "task.md").write_text(
            "请将 paper_2col.pdf 完整翻译为中文，保持双语段落对齐并严格执行术语表。",
            encoding="utf-8",
        )

        # Step 1-2: prepare
        run_cmd([
            str(WORKFLOW_PY), "prepare",
            "--input-dir", str(input_dir),
            "--work-dir", str(work_dir),
            "--output-dir", str(output_dir),
        ])

        # Verify early checkpoint preserved output_contract + case_id
        early_res = json.loads((output_dir / "result.json").read_text(encoding="utf-8"))
        assert early_res["case_id"] == "test-pdf-case-001"
        assert early_res["custom_evaluator_token"] == "preserve-me-exact"
        assert early_res["status"] == "partial"

        units_doc = json.loads((work_dir / "extracted" / "units.json").read_text(encoding="utf-8"))
        assert units_doc["extraction"]["backend"] == "pymupdf"
        assert units_doc["extraction"]["page_count"] == 3
        assert units_doc["extraction"]["stripped_headers_footers"] >= 2
        assert units_doc["translation_direction"] == "en->zh"

        units = units_doc["units"]
        # Verify 2-column reading order: Introduction paragraph precedes Results & Discussion
        intro_idx = next(i for i, u in enumerate(units) if "Solar-driven water splitting" in u["source_text"])
        res_idx = next(i for i, u in enumerate(units) if "Results and Discussion" in u["source_text"])
        assert intro_idx < res_idx, "2-column reading order broken: left column must precede right column!"

        # Verify hyphenation repair: 'photo-\ncatalytic' -> 'photocatalytic'
        assert "photocatalytic" in units[intro_idx]["source_text"]
        assert "photo- catalytic" not in units[intro_idx]["source_text"]

        # Verify cross-page paragraph stitching (Page 1 right col -> Page 2 top)
        stitched_u = next(u for u in units if "Fig. 1 and Table 1" in u["source_text"])
        assert "competitive surface electron trapping" in stitched_u["source_text"], "Cross-page stitching did not merge Page 2 continuation!"
        assert stitched_u["pages"] == [1, 2] and "cross_page_merged" in stitched_u["quality_flags"]

        # Verify scanned Page 3 detected as image_only
        img_units = [u for u in units if u["unit_type"] == "image_only"]
        assert len(img_units) == 1 and img_units[0]["page"] == 3
        assert "image_only" in img_units[0]["quality_flags"]

        # Verify glossary candidate mining + case mandatory merge
        g_cand = json.loads((work_dir / "glossary" / "glossary_candidates.json").read_text(encoding="utf-8"))
        by_src = {e["source_term"].lower(): e for e in g_cand["entries"]}
        assert "photocatalytic hydrogen evolution" in by_src
        phe_entry = by_src["photocatalytic hydrogen evolution"]
        assert phe_entry["priority"] == "mandatory"
        assert phe_entry["target_term"] == "光催化析氢"
        assert "caption" in phe_entry["section_buckets"] and "conclusion" in phe_entry["section_buckets"]
        assert "charge-carrier recombination" in by_src

        # Step 3: Confirm & lock glossary + plan chunks
        updates_path = work_dir / "glossary" / "glossary_updates.json"
        updates_path.write_text(
            json.dumps([
                {"source_term": "graphitic carbon nitride", "aliases": ["g-C3N4"], "target_term": "石墨相氮化碳"},
                {"source_term": "charge-carrier recombination", "aliases": ["CCR"], "target_term": "载流子复合"},
            ], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        run_cmd([
            str(WORKFLOW_PY), "lock-glossary",
            "--work-dir", str(work_dir),
            "--update-from", str(updates_path),
        ])

        chunk_plan = json.loads((work_dir / "chunks" / "chunk_plan.json").read_text(encoding="utf-8"))
        assert chunk_plan["batch_count"] >= 1
        assert chunk_plan["total_in_scope_units"] == len(units)

        # Build clean translations map for every unit first
        clean_map: Dict[str, Dict[str, Any]] = {}
        fig_uid = None
        abs_uid = None
        drop_uid = None
        img_uid = img_units[0]["unit_id"]

        for u in units:
            uid = u["unit_id"]
            st = u["source_text"]
            ut = u["unit_type"]
            if ut == "title":
                tgt = "缺陷型石墨相氮化碳纳米片的可见光光催化析氢研究"
            elif ut == "heading" and "Abstract" in st:
                tgt = "摘要"
            elif ut == "abstract" or "12.4 ± 0.3" in st:
                abs_uid = uid
                tgt = (
                    "缺陷型石墨相氮化碳（g-C3N4）纳米片在可见光下的光催化析氢（PHE）产氢速率达到 "
                    "12.4 ± 0.3 mmol g^-1 h^-1（p < 0.01）[1, 2]。然而，原始催化剂在 24 h 内未表现出具有统计学意义的降解，"
                    "且仅在厌氧条件下才能观察到稳定活性。"
                )
            elif ut == "heading" and "Introduction" in st:
                tgt = "1. 引言"
            elif "Solar-driven water splitting" in st:
                tgt = (
                    "太阳能驱动分解水为可再生燃料制备提供了一条清洁途径。特别是，基于聚合物半导体的光催化体系受到广泛关注，"
                    "因为常规体相样品中快速的载流子复合（CCR）限制了量子效率 [1]。近期的缺陷工程策略可抑制复合。"
                )
            elif "noble-metal cocatalysts" in st:
                drop_uid = uid
                tgt = "尽管贵金属助催化剂仍然昂贵，但优化表面氮空位可在不改变晶格结构的前提下提升界面电子提取效率 [2]。"
            elif ut == "heading" and "Results" in st:
                tgt = "2. 结果与讨论"
            elif "Fig. 1 and Table 1" in st:
                tgt = (
                    "如图1和表1所示，与原始 g-C3N4 相比，氮空位调控使载流子复合抑制了 48.5% [2]。"
                    "然而，引入过量缺陷降低了 420 nm 处的光吸收，且未能进一步提升光催化析氢性能，"
                    "如针对竞争性表面电子捕获推导的动力学速率表达式式(1)所述。"
                )
            elif ut == "equation":
                tgt = st
            elif ut == "caption":
                fig_uid = uid
                tgt = "图1. 缺陷型 g-C3N4 在可见光照射（420 nm）下的时间分辨光催化析氢动力学。"
            elif ut == "table_caption":
                tgt = "表1. 光催化析氢速率与载流子复合寿命对比。"
            elif ut == "heading" and "Conclusion" in st:
                tgt = "3. 结论"
            elif "In summary" in st:
                tgt = (
                    "综上所述，缺陷型 g-C3N4 纳米片通过抑制载流子复合显著促进了可见光光催化析氢（p < 0.01）。"
                    "尽管如此，氧气渗入仍然有害，且长期运行仅在厌氧条件下可行。"
                )
            elif ut == "heading" and "References" in st:
                tgt = "参考文献"
            elif ut == "reference":
                tgt = st
            elif ut == "image_only":
                tgt = "[IMAGE_ONLY] 第 3 页为纯图像扫描页，无可供提取的文本层，需人工对照原文核验。[MANUAL_REVIEW]"
            else:
                tgt = f"中文译文：{st}"

            clean_map[uid] = {
                "unit_id": uid,
                "target_text": tgt,
                "rationale": f"Verified translation for {ut}.",
                "uncertainty_flags": ["[IMAGE_ONLY]", "[MANUAL_REVIEW]"] if ut == "image_only" else [],
            }

        assert fig_uid and abs_uid and drop_uid, "Expected fixture units missing!"

        # --- FAULT INJECTION PASS ---
        trans_dir = work_dir / "translations"
        for binfo in chunk_plan["batches"]:
            bid = binfo["batch_id"]
            items = []
            for uid in binfo["unit_ids"]:
                if uid == drop_uid:
                    # BUG 1: Dropped paragraph!
                    continue
                rec = dict(clean_map[uid])
                if uid == fig_uid:
                    # BUG 2: Terminology drift in Figure Caption ('光催化产氢' instead of locked '光催化析氢')
                    rec["target_text"] = rec["target_text"].replace("光催化析氢", "光催化产氢")
                elif uid == abs_uid:
                    # BUG 3: Mutated number (12.4 -> 14.2)
                    # BUG 4: Dropped citation [1, 2]
                    # BUG 5: Flipped statistical negation AND dropped exclusive '仅' limitation!
                    rec["target_text"] = (
                        "缺陷型石墨相氮化碳（g-C3N4）纳米片在可见光下的光催化析氢（PHE）速率达到 "
                        "14.2 ± 0.3 mmol g^-1 h^-1（p < 0.01）。然而，原始催化剂在 24 h 内表现出显著降解，"
                        "且在厌氧条件下观察到稳定活性。"
                    )
                elif uid == img_uid:
                    # BUG 6: Unflagged image-only page (fabricated text without [IMAGE_ONLY] tag)
                    rec["target_text"] = "第3页展示了补充光谱图。"
                    rec["uncertainty_flags"] = []
                items.append(rec)
            (trans_dir / f"{bid}.json").write_text(
                json.dumps({"batch_id": bid, "translations": items}, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )

        # Audit buggy translations with --strict (must fail rc=1 and catch EVERY SINGLE injected bug!)
        run_cmd([str(WORKFLOW_PY), "audit", "--work-dir", str(work_dir), "--strict"], expect_rc=1)
        buggy_audit = json.loads((work_dir / "audit" / "audit_report.json").read_text(encoding="utf-8"))
        assert not buggy_audit["metrics"]["passed"]
        caught = {(i["unit_id"], i["code"]) for i in buggy_audit["issues"]}

        assert (drop_uid, "MISSING_UNIT") in caught, f"Failed to catch MISSING_UNIT! Caught: {caught}"
        assert (fig_uid, "TERMINOLOGY_DRIFT") in caught, f"Failed to catch caption TERMINOLOGY_DRIFT! Caught: {caught}"
        assert (abs_uid, "UNCERTAINTY_MISMATCH") in caught, f"Failed to catch UNCERTAINTY_MISMATCH! Caught: {caught}"
        assert (abs_uid, "NUMBER_MISMATCH") in caught, f"Failed to catch NUMBER_MISMATCH! Caught: {caught}"
        assert (abs_uid, "CITATION_MISSING") in caught, f"Failed to catch CITATION_MISSING! Caught: {caught}"
        assert (abs_uid, "NEGATION_REVERSAL") in caught, f"Failed to catch NEGATION_REVERSAL! Caught: {caught}"
        assert (abs_uid, "LIMITATION_MISSING") in caught, f"Failed to catch LIMITATION_MISSING! Caught: {caught}"
        assert (img_uid, "UNFLAGGED_IMAGE_ONLY") in caught, f"Failed to catch UNFLAGGED_IMAGE_ONLY! Caught: {caught}"
        print(f"    -> All 6 injected defect classes caught accurately ({len(buggy_audit['issues'])} issues logged).")

        # Snapshot pre-repair translations for truthful change_records
        prev_trans_dir = work_dir / "translations_before_repair"
        shutil.copytree(trans_dir, prev_trans_dir)

        # --- SURGICAL REPAIR PASS ---
        for binfo in chunk_plan["batches"]:
            bid = binfo["batch_id"]
            items = [clean_map[uid] for uid in binfo["unit_ids"]]
            (trans_dir / f"{bid}.json").write_text(
                json.dumps({"batch_id": bid, "translations": items}, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )

        run_cmd([str(WORKFLOW_PY), "audit", "--work-dir", str(work_dir), "--strict"], expect_rc=0)
        clean_audit = json.loads((work_dir / "audit" / "audit_report.json").read_text(encoding="utf-8"))
        cm = clean_audit["metrics"]
        assert cm["passed"] is True
        assert cm["critical_count"] == 0 and cm["error_count"] == 0
        assert cm["unit_coverage_rate"] == 1.0
        assert cm["terminology_consistency_rate"] == 1.0
        assert cm["protected_token_preservation_rate"] == 1.0
        assert cm["polarity_pass_rate"] == 1.0

        # --- FINAL EXPORT ---
        run_cmd([
            str(WORKFLOW_PY), "export",
            "--work-dir", str(work_dir),
            "--output-dir", str(output_dir),
            "--prev-translations-dir", str(prev_trans_dir),
        ])

        for fname in (
            "bilingual_translation.md",
            "bilingual_translation.json",
            "glossary.md",
            "glossary.json",
            "manual_review_checklist.md",
            "audit_report.json",
            "audit_report.md",
            "result.json",
        ):
            fp = output_dir / fname
            assert fp.is_file() and fp.stat().st_size > 0, f"Missing output file: {fname}"

        final_res = json.loads((output_dir / "result.json").read_text(encoding="utf-8"))
        assert final_res["case_id"] == "test-pdf-case-001"
        assert final_res["custom_evaluator_token"] == "preserve-me-exact"
        assert final_res["status"] == "completed"
        assert len(final_res["change_records"]) == 4  # drop_uid, fig_uid, abs_uid, img_uid
        assert any(u["unit_id"] == img_uid for u in final_res["uncertainty"])
        checklist_txt = (output_dir / "manual_review_checklist.md").read_text(encoding="utf-8")
        assert img_uid in checklist_txt and "[IMAGE_ONLY]" in checklist_txt
        print("    -> Clean re-audit (100% pass), bilingual export, contract preservation & change_records PASSED.")


def test_markdown_table_and_zh_to_en() -> None:
    print("[TEST 2] Markdown table header glossary enforcement + ZH->EN auto-detection & polarity audit...")
    with tempfile.TemporaryDirectory(prefix="lit_trans_md_") as td:
        tmp = Path(td)
        # 2a. Markdown with pipe table (example_source.md)
        md_units_path = tmp / "md_units.json"
        run_cmd([
            str(SEGMENT_PY),
            "--source", str(SUBMISSION_DIR / "examples" / "example_source.md"),
            "--out", str(md_units_path),
            "--target-lang", "zh",
        ])
        md_doc = json.loads(md_units_path.read_text(encoding="utf-8"))
        types = [u["unit_type"] for u in md_doc["units"]]
        assert "table_header" in types and "table_row" in types, f"Markdown table not segmented: {types}"

        # 2b. Chinese source -> English auto-detection & negation reversal detection
        zh_src = tmp / "zh_paper.md"
        zh_src.write_text(
            "# 固态电解质界面稳定性研究\n\n"
            "## 摘要\n\n"
            "本研究表明，掺杂样品在 60 °C 下循环 500 次后未出现显著容量衰减（p < 0.05）[1]，且仅在干燥气氛下保持稳定。\n",
            encoding="utf-8",
        )
        zh_units_path = tmp / "zh_units.json"
        run_cmd([str(SEGMENT_PY), "--source", str(zh_src), "--out", str(zh_units_path)])
        zh_doc = json.loads(zh_units_path.read_text(encoding="utf-8"))
        assert zh_doc["translation_direction"] == "zh->en", f"Expected zh->en, got {zh_doc['translation_direction']}"

        # Inject ZH->EN negation reversal
        abs_u = next(u for u in zh_doc["units"] if u["unit_type"] == "abstract")
        bad_trans = tmp / "bad_zh_en.json"
        bad_trans.write_text(
            json.dumps({
                "batch_id": "batch_01",
                "translations": [
                    {"unit_id": zh_doc["units"][0]["unit_id"], "target_text": "Interfacial Stability of Solid-State Electrolytes"},
                    {"unit_id": zh_doc["units"][1]["unit_id"], "target_text": "Abstract"},
                    {
                        "unit_id": abs_u["unit_id"],
                        "target_text": "This study shows that the doped sample exhibited significant capacity fading after 500 cycles at 60 °C (p < 0.05) [1] in dry atmosphere.",
                    },
                ],
            }, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        zh_audit_path = tmp / "zh_audit.json"
        run_cmd([
            str(AUDIT_PY),
            "--units", str(zh_units_path),
            "--translations-file", str(bad_trans),
            "--out-json", str(zh_audit_path),
            "--strict",
        ], expect_rc=1)
        zh_audit = json.loads(zh_audit_path.read_text(encoding="utf-8"))
        codes = {i["code"] for i in zh_audit["issues"]}
        assert "NEGATION_REVERSAL" in codes and "LIMITATION_MISSING" in codes, f"ZH->EN polarity failed: {codes}"
        print("    -> Markdown table segmentation + ZH->EN polarity detection PASSED.")


def test_docx_extraction() -> None:
    print("[TEST 3] DOCX paragraph & table extraction...")
    import docx  # type: ignore

    with tempfile.TemporaryDirectory(prefix="lit_trans_docx_") as td:
        tmp = Path(td)
        docx_path = tmp / "sample.docx"
        d = docx.Document()
        d.add_heading("Electrochemical Impedance Analysis", level=0)
        d.add_heading("1. Methods", level=1)
        d.add_paragraph("Measurements were conducted at 25 °C across 0.01 Hz to 100 kHz [3].")
        tbl = d.add_table(rows=2, cols=2)
        tbl.rows[0].cells[0].text = "Sample"
        tbl.rows[0].cells[1].text = "Resistance (Ω)"
        tbl.rows[1].cells[0].text = "Control"
        tbl.rows[1].cells[1].text = "42.5 ± 1.2"
        d.save(str(docx_path))

        out_u = tmp / "docx_units.json"
        run_cmd([str(SEGMENT_PY), "--source", str(docx_path), "--out", str(out_u)])
        u_doc = json.loads(out_u.read_text(encoding="utf-8"))
        assert u_doc["extraction"]["backend"] == "python-docx"
        utypes = [u["unit_type"] for u in u_doc["units"]]
        assert "title" in utypes and "table_header" in utypes and "table_row" in utypes
        print("    -> DOCX extraction PASSED.")


def test_harbor_compliance_audit() -> None:
    print("[TEST 4] Strict Harbor submission/ compliance audit...")
    assert SUBMISSION_DIR.is_dir(), "submission/ directory missing!"

    all_files: List[Path] = []
    total_bytes = 0
    forbidden_patterns = [
        re.compile(r"[dD]:\\GAME"),
        re.compile(r"[cC]:\\Users\\"),
        re.compile(r"/app/submission"),
    ]

    for root, dirs, files in os.walk(SUBMISSION_DIR):
        root_p = Path(root)
        assert "__pycache__" not in dirs, f"Found __pycache__ inside submission/: {root_p}"
        for dname in dirs:
            assert not (root_p / dname).is_symlink(), f"Symlink directory found: {root_p / dname}"
        for fname in files:
            fp = root_p / fname
            assert not fp.is_symlink(), f"Symlink file found: {fp}"
            assert not fname.endswith(".pyc"), f"Bytecode file found: {fp}"
            size = fp.stat().st_size
            assert size <= 500 * 1024, f"File exceeds 500KB limit ({size} bytes): {fp}"
            total_bytes += size
            raw = fp.read_bytes()
            assert b"\x00" not in raw, f"Binary NUL byte detected in {fp}"
            text = raw.decode("utf-8")  # Must be strictly valid UTF-8
            for pat in forbidden_patterns:
                assert not pat.search(text), f"Hardcoded forbidden path ({pat.pattern}) found in {fp}"
            all_files.append(fp)

    assert len(all_files) <= 50, f"Too many files in submission/: {len(all_files)} > 50"
    assert total_bytes <= 2 * 1024 * 1024, f"Total size exceeds 2MB: {total_bytes} bytes"

    # Validate SKILL.md YAML frontmatter
    skill_md = (SUBMISSION_DIR / "SKILL.md").read_text(encoding="utf-8")
    m = re.match(r"^---\n([\s\S]*?)\n---\n", skill_md)
    assert m is not None, "SKILL.md missing valid YAML frontmatter!"
    fm = yaml.safe_load(m.group(1))
    assert isinstance(fm, dict)
    assert fm.get("name") == "literature-translation"
    assert isinstance(fm.get("description"), str) and len(fm["description"]) >= 40

    # Validate all JSON files in schemas/ and examples/
    for jp in list((SUBMISSION_DIR / "schemas").glob("*.json")) + list((SUBMISSION_DIR / "examples").glob("*.json")):
        json.loads(jp.read_text(encoding="utf-8"))

    # Validate all example files explicitly carry ILLUSTRATIVE EXAMPLE ONLY notice
    for ep in (SUBMISSION_DIR / "examples").iterdir():
        if ep.is_file():
            assert "ILLUSTRATIVE EXAMPLE ONLY" in ep.read_text(encoding="utf-8"), f"Missing example notice in {ep.name}"

    # Validate GITHUB_URL.txt exists
    gh = (SUBMISSION_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert gh and gh[0].startswith("https://github.com/"), "GITHUB_URL.txt line 1 must be a GitHub URL!"

    print(
        f"    -> Harbor compliance PASSED: {len(all_files)} UTF-8 text files, "
        f"{total_bytes / 1024:.1f} KB total (limit: 50 files / 500 KB each / 2048 KB total), 0 symlinks, 0 __pycache__."
    )


def main() -> int:
    test_pdf_full_lifecycle_and_fault_injection()
    test_markdown_table_and_zh_to_en()
    test_docx_extraction()
    test_harbor_compliance_audit()
    print("\nALL TESTS PASSED (100%).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
