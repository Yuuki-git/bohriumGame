#!/usr/bin/env python3
"""Comprehensive end-to-end & Harbor compliance test suite for literature-translation Skill (V2).

Run with:
    PYTHONDONTWRITEBYTECODE=1 python -B tests/test_skill.py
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

ALLOWED_HARBOR_EXTENSIONS = {".md", ".py", ".json", ".txt", ".yaml", ".yml", ".csv"}


def run_cmd(args: List[str], expect_rc: int = 0) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONUTF8"] = "1"
    proc = subprocess.run(
        [sys.executable, "-B"] + args,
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
    W, H = 595, 842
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

    # --- PAGE 3: Scanned image-only page ---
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
    print("[TEST 1] Multi-page 2-column PDF + scanned page + Quick Single-Batch + 6-class fault injection...")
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

        run_cmd([
            str(WORKFLOW_PY), "prepare",
            "--input-dir", str(input_dir),
            "--work-dir", str(work_dir),
            "--output-dir", str(output_dir),
        ])

        early_res = json.loads((output_dir / "result.json").read_text(encoding="utf-8"))
        assert early_res["case_id"] == "test-pdf-case-001"
        assert early_res["custom_evaluator_token"] == "preserve-me-exact"
        assert early_res["status"] == "partial"
        assert early_res["parse_status"] == "partial"
        assert early_res["case_status"] == "partial"
        assert early_res["missing_information"] == []

        units_doc = json.loads((work_dir / "extracted" / "units.json").read_text(encoding="utf-8"))
        assert units_doc["extraction"]["backend"] == "pymupdf"
        assert units_doc["extraction"]["page_count"] == 3
        assert units_doc["extraction"]["stripped_headers_footers"] >= 2
        assert units_doc["translation_direction"] == "en->zh"

        units = units_doc["units"]
        intro_idx = next(i for i, u in enumerate(units) if "Solar-driven water splitting" in u["source_text"])
        res_idx = next(i for i, u in enumerate(units) if "Results and Discussion" in u["source_text"])
        assert intro_idx < res_idx, "2-column reading order broken!"
        assert "photocatalytic" in units[intro_idx]["source_text"]
        assert "photo- catalytic" not in units[intro_idx]["source_text"]

        stitched_u = next(u for u in units if "Fig. 1 and Table 1" in u["source_text"])
        assert "competitive surface electron trapping" in stitched_u["source_text"]
        assert stitched_u["pages"] == [1, 2] and "cross_page_merged" in stitched_u["quality_flags"]

        img_units = [u for u in units if u["unit_type"] == "image_only"]
        assert len(img_units) == 1 and img_units[0]["page"] == 3

        g_cand = json.loads((work_dir / "glossary" / "glossary_candidates.json").read_text(encoding="utf-8"))
        by_src = {e["source_term"].lower(): e for e in g_cand["entries"]}
        assert "photocatalytic hydrogen evolution" in by_src
        phe_entry = by_src["photocatalytic hydrogen evolution"]
        assert phe_entry["priority"] == "mandatory" and phe_entry["target_term"] == "光催化析氢"
        assert "caption" in phe_entry["section_buckets"] and "conclusion" in phe_entry["section_buckets"]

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
        assert chunk_plan["planning_mode"] == "quick_single_batch", f"Expected quick_single_batch, got {chunk_plan['planning_mode']}"
        assert chunk_plan["batch_count"] == 1
        assert chunk_plan["total_in_scope_units"] == len(units)

        clean_map: Dict[str, Dict[str, Any]] = {}
        fig_uid = abs_uid = drop_uid = None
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

        assert fig_uid and abs_uid and drop_uid

        # Fault injection pass
        trans_dir = work_dir / "translations"
        for binfo in chunk_plan["batches"]:
            bid = binfo["batch_id"]
            items = []
            for uid in binfo["unit_ids"]:
                if uid == drop_uid:
                    continue
                rec = dict(clean_map[uid])
                if uid == fig_uid:
                    rec["target_text"] = rec["target_text"].replace("光催化析氢", "光催化产氢")
                elif uid == abs_uid:
                    rec["target_text"] = (
                        "缺陷型石墨相氮化碳（g-C3N4）纳米片在可见光下的光催化析氢（PHE）速率达到 "
                        "14.2 ± 0.3 mmol g^-1 h^-1（p < 0.01）。然而，原始催化剂在 24 h 内表现出显著降解，"
                        "且在厌氧条件下观察到稳定活性。"
                    )
                elif uid == img_uid:
                    rec["target_text"] = "第3页展示了补充光谱图。"
                    rec["uncertainty_flags"] = []
                items.append(rec)
            (trans_dir / f"{bid}.json").write_text(
                json.dumps({"batch_id": bid, "translations": items}, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )

        run_cmd([str(WORKFLOW_PY), "audit", "--work-dir", str(work_dir), "--strict"], expect_rc=1)
        buggy_audit = json.loads((work_dir / "audit" / "audit_report.json").read_text(encoding="utf-8"))
        caught = {(i["unit_id"], i["code"]) for i in buggy_audit["issues"]}
        for expected in (
            (drop_uid, "MISSING_UNIT"),
            (fig_uid, "TERMINOLOGY_DRIFT"),
            (abs_uid, "UNCERTAINTY_MISMATCH"),
            (abs_uid, "NUMBER_MISMATCH"),
            (abs_uid, "CITATION_MISSING"),
            (abs_uid, "NEGATION_REVERSAL"),
            (abs_uid, "LIMITATION_MISSING"),
            (img_uid, "UNFLAGGED_IMAGE_ONLY"),
        ):
            assert expected in caught, f"Failed to catch {expected}! Caught: {caught}"

        prev_trans_dir = work_dir / "translations_before_repair"
        shutil.copytree(trans_dir, prev_trans_dir)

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
        assert cm["passed"] is True and cm["critical_count"] == 0 and cm["error_count"] == 0
        assert cm["unit_coverage_rate"] == 1.0 and cm["terminology_consistency_rate"] == 1.0
        assert cm["protected_token_preservation_rate"] == 1.0 and cm["polarity_pass_rate"] == 1.0

        run_cmd([
            str(WORKFLOW_PY), "export",
            "--work-dir", str(work_dir),
            "--output-dir", str(output_dir),
            "--prev-translations-dir", str(prev_trans_dir),
        ])

        for fname in (
            "bilingual_translation.md", "bilingual_translation.json",
            "glossary.md", "glossary.json", "manual_review_checklist.md",
            "audit_report.json", "audit_report.md", "result.json",
        ):
            fp = output_dir / fname
            assert fp.is_file() and fp.stat().st_size > 0, f"Missing output file: {fname}"

        final_res_bytes = (output_dir / "result.json").stat().st_size
        final_res = json.loads((output_dir / "result.json").read_text(encoding="utf-8"))
        assert final_res["case_id"] == "test-pdf-case-001"
        assert final_res["custom_evaluator_token"] == "preserve-me-exact"
        assert final_res["status"] == "completed"
        assert final_res["parse_status"] == "partial_image_only"
        assert final_res["case_status"] == "completed"
        assert final_res["unit_summary"]["paginated"] is True
        assert final_res["unit_summary"]["pages_covered"] == [1, 2, 3]
        assert final_res["verification"]["status"] == "pass"
        for vk in (
            "unit_bijection", "terminology_lock", "protected_tokens",
            "polarity_and_limitation", "length_and_completeness",
            "uncertainty_honesty", "output_contract_integrity",
        ):
            assert vk in final_res["verification"] and final_res["verification"][vk]["status"] == "pass", (
                f"Expected verification['{vk}'] pass, got {final_res['verification'].get(vk)}"
            )
        assert "bilingual_units" not in final_res, "result.json should NOT bloat with unrequested bilingual_units!"
        assert "unit_summary" in final_res and final_res["unit_summary"]["translated_units"] == len(units)
        ds = final_res.get("document_structure")
        assert isinstance(ds, dict) and ds["paginated"] is True
        assert isinstance(ds["title"], dict) and ds["title"]["unit_id"] and "Visible-Light" in ds["title"]["text"]
        assert isinstance(ds["by_type_counts"], dict) and ds["by_type_counts"].get("paragraph", 0) >= 1
        assert isinstance(ds["headings"], list) and 1 <= len(ds["headings"]) <= 20
        for ek in ("abstract", "figures", "tables", "equations", "references", "image_only"):
            assert ek in ds["elements"] and ds["elements"][ek]["count"] >= 1 and len(ds["elements"][ek]["unit_ids"]) <= 5
        assert final_res_bytes < 25 * 1024, f"result.json unexpectedly large: {final_res_bytes} bytes"
        assert len(final_res["change_records"]) == 4
        assert any(u["unit_id"] == img_uid for u in final_res["uncertainty"])
        print(f"    -> PASSED (quick_single_batch, 6 defect classes caught, compact result.json={final_res_bytes} bytes).")


def test_markdown_table_and_zh_to_en() -> None:
    print("[TEST 2] Markdown table segmentation + ZH->EN auto-detection & polarity audit...")
    with tempfile.TemporaryDirectory(prefix="lit_trans_md_") as td:
        tmp = Path(td)
        md_units_path = tmp / "md_units.json"
        run_cmd([
            str(SEGMENT_PY),
            "--source", str(SUBMISSION_DIR / "examples" / "example_source.md"),
            "--out", str(md_units_path),
            "--target-lang", "zh",
        ])
        md_doc = json.loads(md_units_path.read_text(encoding="utf-8"))
        types = [u["unit_type"] for u in md_doc["units"]]
        assert "table_header" in types and "table_row" in types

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
        assert zh_doc["translation_direction"] == "zh->en"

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
        assert "NEGATION_REVERSAL" in codes and "LIMITATION_MISSING" in codes
        print("    -> PASSED.")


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
        print("    -> PASSED.")


def test_harbor_material_json_jats_xml_and_inline_case() -> None:
    print("[TEST 4] Harbor input resilience: material.json + JATS XML + inline case.json...")
    with tempfile.TemporaryDirectory(prefix="lit_trans_harbor_in_") as td:
        tmp = Path(td)

        # 4a. material.json auto-discovery (NOT explicitly listed in case.json)
        in_mat = tmp / "case_mat" / "input"
        w_mat = tmp / "case_mat" / "work"
        o_mat = tmp / "case_mat" / "output"
        in_mat.mkdir(parents=True)
        (in_mat / "case.json").write_text(json.dumps({
            "case_id": "harbor-mat-001",
            "target_language": "zh",
            "output_contract": {"case_id": "harbor-mat-001", "status": "", "translation": ""},
        }), encoding="utf-8")
        (in_mat / "task.md").write_text("Translate material.json into Chinese.", encoding="utf-8")
        (in_mat / "material.json").write_text(json.dumps({
            "title": "Single-Atom Catalysis for CO2 Reduction",
            "paragraphs": [
                {"paragraph_id": "P-ABS-01", "section": "Abstract", "page": 1, "text": "Single-atom nickel catalysts achieve 96.4% Faradaic efficiency for CO2 electroreduction at -0.8 V [1]."},
                {"paragraph_id": "P-RES-01", "section": "Results", "page": 2, "text": "No significant structural decay was observed after 100 h of continuous electrolysis (p > 0.05)."},
            ],
        }, ensure_ascii=False, indent=2), encoding="utf-8")
        run_cmd([str(WORKFLOW_PY), "prepare", "--input-dir", str(in_mat), "--work-dir", str(w_mat), "--output-dir", str(o_mat)])
        mat_units = json.loads((w_mat / "extracted" / "units.json").read_text(encoding="utf-8"))
        assert mat_units["extraction"]["backend"] == "json_article"
        assert mat_units["extraction"]["page_count"] == 2
        src_ids = [u["bbox_or_line"].get("source_id") for u in mat_units["units"] if u["bbox_or_line"].get("source_id")]
        assert "P-ABS-01" in src_ids and "P-RES-01" in src_ids, f"Missing material.json paragraph_ids: {src_ids}"
        assert not any("{'paragraph_id'" in u["source_text"] for u in mat_units["units"]), "Dict stringification bug!"

        # 4b. JATS XML with sub/sup, inline-formula, embedded <fig>, <table-wrap>, <disp-formula>, <ref-list>
        in_xml = tmp / "case_xml" / "input"
        w_xml = tmp / "case_xml" / "work"
        o_xml = tmp / "case_xml" / "output"
        in_xml.mkdir(parents=True)
        (in_xml / "case.json").write_text(json.dumps({"case_id": "harbor-jats-002", "target_language": "zh"}), encoding="utf-8")
        (in_xml / "article.xml").write_text(
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<article xmlns:mml="http://www.w3.org/1998/Math/MathML">\n'
            '  <front><article-meta>\n'
            '    <title-group><article-title>Quantum Confinement in TiO<sub>2</sub> Nanotubes</article-title></title-group>\n'
            '    <abstract><p id="abs1">Hydrogen evolution from H<sub>2</sub>O reached 8.5 mmol g<sup>-1</sup> h<sup>-1</sup> with <inline-formula><tex-math>\\Delta G_{H^*} = -0.12\\ \\mathrm{eV}</tex-math></inline-formula> <xref ref-type="bibr">1,2</xref>.</p></abstract>\n'
            '  </article-meta></front>\n'
            '  <body>\n'
            '    <sec id="s1"><title>1. Results</title>\n'
            '      <p id="p1">As shown in Fig. 1, activity remained stable.<fig id="f1"><label>Fig. 1.</label><caption><p>Catalytic durability over 50 h.</p></caption></fig></p>\n'
            '      <disp-formula id="eq1"><label>(1)</label><tex-math>\\eta = a + b \\log j</tex-math></disp-formula>\n'
            '      <table-wrap id="t1"><label>Table 1.</label><caption><p>Performance metrics.</p></caption>\n'
            '        <table><thead><tr><th>Catalyst</th><th>Rate (mmol g<sup>-1</sup> h<sup>-1</sup>)</th></tr></thead>\n'
            '        <tbody><tr><td>TiO<sub>2</sub></td><td>8.5 ± 0.2</td></tr></tbody></table>\n'
            '      </table-wrap>\n'
            '    </sec>\n'
            '  </body>\n'
            '  <back><ref-list><ref id="r1">Kim et al. Nature Catal. 2025.</ref></ref-list></back>\n'
            '</article>\n',
            encoding="utf-8",
        )
        run_cmd([str(WORKFLOW_PY), "prepare", "--input-dir", str(in_xml), "--work-dir", str(w_xml), "--output-dir", str(o_xml)])
        xml_units = json.loads((w_xml / "extracted" / "units.json").read_text(encoding="utf-8"))
        assert xml_units["extraction"]["backend"] == "jats_xml"
        utypes = [u["unit_type"] for u in xml_units["units"]]
        for req_t in ("title", "abstract", "heading", "paragraph", "caption", "equation", "table_caption", "table_header", "table_row", "reference"):
            assert req_t in utypes, f"JATS XML missing {req_t}; got {utypes}"
        abs_xml = next(u for u in xml_units["units"] if u["unit_type"] == "abstract")
        assert "H2O" in abs_xml["source_text"] and "g^-1" in abs_xml["source_text"]
        assert "$\\Delta G_{H^*} = -0.12\\ \\mathrm{eV}$" in abs_xml["source_text"]
        assert "[1,2]" in abs_xml["source_text"]
        p1_xml = next(u for u in xml_units["units"] if u["bbox_or_line"].get("source_id") == "p1")
        assert "Catalytic durability" not in p1_xml["source_text"], "Embedded <fig> duplicated into parent <p>!"

        # 4c. Inline case.json passage (zero external document files!)
        in_inl = tmp / "case_inline" / "input"
        w_inl = tmp / "case_inline" / "work"
        o_inl = tmp / "case_inline" / "output"
        in_inl.mkdir(parents=True)
        (in_inl / "case.json").write_text(json.dumps({
            "case_id": "harbor-inline-003",
            "title": "Inline Case Passage Translation",
            "target_language": "zh",
            "paragraphs": [
                {"paragraph_id": "INL-1", "section": "Methods", "text": "All reactions were performed at 298 K under argon without light exposure [4]."},
                {"paragraph_id": "INL-2", "section": "Results", "text": "Conversion exceeded 92.3% only when the cocatalyst loading reached at least 1.5 wt%."},
            ],
        }, ensure_ascii=False, indent=2), encoding="utf-8")
        run_cmd([str(WORKFLOW_PY), "prepare", "--input-dir", str(in_inl), "--work-dir", str(w_inl), "--output-dir", str(o_inl)])
        inl_units = json.loads((w_inl / "extracted" / "units.json").read_text(encoding="utf-8"))
        assert inl_units["stats"]["in_scope_units"] >= 4
        assert any(u["bbox_or_line"].get("source_id") == "INL-1" for u in inl_units["units"])
        print("    -> PASSED (material.json + JATS XML + inline case.json all cleanly extracted).")


def test_contract_population_and_compact_long_paper_result_json() -> None:
    print("[TEST 5] Custom output_contract auto-mapping + --contract-values + custom files + compact result.json on 80-unit paper...")
    with tempfile.TemporaryDirectory(prefix="lit_trans_long_") as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        w_dir = tmp / "work"
        o_dir = tmp / "output"
        in_dir.mkdir()

        # Build an 80-unit long paper (~35 KB prose) to stress-test multi_batch + compact result.json
        md_lines = [
            "# High-Throughput Electrochemical Ammonia Synthesis over Strained Ruthenium Catalysts",
            "",
            "## Abstract",
            "",
            "Electrochemical ammonia synthesis (EAS) achieved a yield rate of 45.2 ± 1.1 ug h^-1 mg^-1 (p < 0.01) [1].",
            "",
        ]
        for sec_i in range(1, 5):
            md_lines.append(f"## {sec_i}. Experimental Section {sec_i}")
            md_lines.append("")
            for p_i in range(1, 20):
                md_lines.append(
                    f"In experiment group {sec_i}.{p_i}, electrochemical ammonia synthesis was evaluated at {20 + p_i} °C "
                    f"over strained Ru nanoparticles supported on TiO2, yielding {10.0 + p_i:.1f}% Faradaic efficiency "
                    f"with reproducible kinetics across 50 cycles [{sec_i}]. This detailed paragraph provides sustained "
                    f"scientific prose so total document length exceeds the single-batch ceiling and tests multi-batch planning."
                )
                md_lines.append("")
        (in_dir / "long_paper.md").write_text("\n".join(md_lines), encoding="utf-8")

        case_data = {
            "case_id": "harbor-contract-005",
            "target_language": "zh",
            "glossary": {"electrochemical ammonia synthesis": "电化学合成氨"},
            "output_contract": {
                "case_id": "harbor-contract-005",
                "custom_evaluator_token": "keep-exact-v2",
                "required_fields": ["quality_report", "terminology", "manual_review", "evidence", "warnings", "domain_answer"],
                "glossary": [],
                "alignment": {},
                "domain_answer": "",
            },
        }
        (in_dir / "case.json").write_text(json.dumps(case_data, ensure_ascii=False, indent=2), encoding="utf-8")
        (in_dir / "task.md").write_text(
            "请完整翻译 long_paper.md 为中文，并额外输出 /app/output/custom_translation.md 和 /app/output/custom_glossary.csv。",
            encoding="utf-8",
        )

        run_cmd([str(WORKFLOW_PY), "prepare", "--input-dir", str(in_dir), "--work-dir", str(w_dir), "--output-dir", str(o_dir)])
        run_cmd([str(WORKFLOW_PY), "lock-glossary", "--work-dir", str(w_dir)])

        plan = json.loads((w_dir / "chunks" / "chunk_plan.json").read_text(encoding="utf-8"))
        assert plan["planning_mode"] == "multi_batch", f"Expected multi_batch for 80+ units, got {plan['planning_mode']}"
        assert plan["batch_count"] >= 2

        units_doc = json.loads((w_dir / "extracted" / "units.json").read_text(encoding="utf-8"))
        u_map = {u["unit_id"]: u for u in units_doc["units"]}
        trans_dir = w_dir / "translations"
        for b in plan["batches"]:
            items = []
            for uid in b["unit_ids"]:
                u = u_map[uid]
                st = u["source_text"]
                # Preserve exact tokens/numbers/TiO2 and locked Chinese term
                tgt = st.replace("Electrochemical ammonia synthesis", "电化学合成氨").replace("electrochemical ammonia synthesis", "电化学合成氨")
                tgt = f"中文译文：{tgt}"
                items.append({"unit_id": uid, "target_text": tgt, "rationale": "Locked glossary applied.", "uncertainty_flags": []})
            (trans_dir / f"{b['batch_id']}.json").write_text(
                json.dumps({"batch_id": b["batch_id"], "translations": items}, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )

        cv_path = w_dir / "contract_values.json"
        cv_path.write_text(json.dumps({"domain_answer": "EAS yield rate = 45.2 ± 1.1 ug h^-1 mg^-1 (p < 0.01)."}), encoding="utf-8")

        run_cmd([
            str(WORKFLOW_PY), "export",
            "--work-dir", str(w_dir),
            "--output-dir", str(o_dir),
            "--contract-values", str(cv_path),
        ])

        res_path = o_dir / "result.json"
        res_bytes = res_path.stat().st_size
        res = json.loads(res_path.read_text(encoding="utf-8"))

        assert res["case_id"] == "harbor-contract-005"
        assert res["custom_evaluator_token"] == "keep-exact-v2"
        assert res["domain_answer"] == "EAS yield rate = 45.2 ± 1.1 ug h^-1 mg^-1 (p < 0.01)."
        assert isinstance(res["glossary"], list) and len(res["glossary"]) >= 1
        assert isinstance(res["alignment"], dict) and "file" in res["alignment"]
        for rf in ("quality_report", "terminology", "manual_review", "evidence", "warnings", "domain_answer"):
            assert rf in res and res[rf] is not None, f"Contract required_field '{rf}' is null/missing!"
        ds5 = res.get("document_structure")
        assert isinstance(ds5, dict) and ds5["paginated"] is False
        assert isinstance(ds5["title"], dict) and isinstance(ds5["by_type_counts"], dict)
        assert isinstance(ds5["headings"], list) and len(ds5["headings"]) <= 20
        assert set(ds5["elements"].keys()) == {"abstract", "figures", "tables", "equations", "references", "image_only"}
        assert res_bytes < 45 * 1024, f"result.json bloated on 80-unit paper: {res_bytes} bytes (>= 45 KB)!"
        assert (o_dir / "custom_translation.md").is_file()
        assert (o_dir / "custom_glossary.csv").is_file()
        csv_txt = (o_dir / "custom_glossary.csv").read_text(encoding="utf-8")
        assert "electrochemical ammonia synthesis,电化学合成氨" in csv_txt.lower(), f"Unexpected CSV:\n{csv_txt}"

        # Verify bounded bilingual_pairs when output_contract EXPLICITLY requests a list key
        case_pairs = dict(case_data)
        case_pairs["output_contract"] = {"case_id": "harbor-contract-005", "bilingual_pairs": [], "status": ""}
        (in_dir / "case.json").write_text(json.dumps(case_pairs, ensure_ascii=False), encoding="utf-8")
        run_cmd([str(WORKFLOW_PY), "export", "--work-dir", str(w_dir), "--output-dir", str(o_dir)])
        res2_bytes = res_path.stat().st_size
        res2 = json.loads(res_path.read_text(encoding="utf-8"))
        assert isinstance(res2["bilingual_pairs"], list) and len(res2["bilingual_pairs"]) > 0
        assert res2_bytes < 65 * 1024, f"Explicit bilingual_pairs result.json not bounded: {res2_bytes} bytes"
        print(f"    -> PASSED (multi_batch={plan['batch_count']}, default result.json={res_bytes} bytes, custom files mirrored).")


def test_protected_span_masking_and_reflection_repair() -> None:
    print("[TEST 6] PDFMathTranslate {v0}/{v1} span masking + formula/chemical audit + two-pass repair + --allow-partial...")
    with tempfile.TemporaryDirectory(prefix="lit_trans_mask_") as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        w_dir = tmp / "work"
        o_dir = tmp / "output"
        in_dir.mkdir()

        (in_dir / "math_paper.md").write_text(
            "# Gibbs Free Energy Scaling in Electrocatalysis\n\n"
            "## Abstract\n\n"
            "On rutile TiO2 surfaces, the adsorption free energy $\\Delta G_{\\mathrm{H}^*} = -0.12\\ \\mathrm{eV}$ yields "
            "a current density of 18.6 ± 0.4 mA cm^-2 (p < 0.001) [1, 2]; data at https://doi.org/10.1038/s41586-026-00001-x.\n",
            encoding="utf-8",
        )
        (in_dir / "case.json").write_text(json.dumps({"case_id": "mask-test-006", "target_language": "zh"}), encoding="utf-8")

        run_cmd([str(WORKFLOW_PY), "prepare", "--input-dir", str(in_dir), "--work-dir", str(w_dir), "--output-dir", str(o_dir)])
        run_cmd([str(WORKFLOW_PY), "lock-glossary", "--work-dir", str(w_dir), "--protect-tokens"])

        batch1 = json.loads((w_dir / "chunks" / "batch_01.json").read_text(encoding="utf-8"))
        abs_u = next(u for u in batch1["units"] if u["unit_type"] == "abstract")
        assert "masked_source_text" in abs_u and "{v0}" in abs_u["masked_source_text"]
        spans = abs_u["protected_spans"]
        span_kinds = {s["kind"] for s in spans}
        assert {"formula", "url_doi", "uncertainty", "pvalue", "citation", "chemical"}.issubset(span_kinds), f"Missing span kinds: {span_kinds}"

        # Pass 1 (Faulty): drop {v0} formula, invent {v99}, omit TiO2
        trans_dir = w_dir / "translations"
        title_u = next(u for u in batch1["units"] if u["unit_type"] == "title")
        head_u = next(u for u in batch1["units"] if u["unit_type"] == "heading")

        # Keep one real placeholder ({v1}) so masked mode triggers, drop others and add {v99}
        formula_sp = next(s for s in spans if s["kind"] == "formula")
        unc_sp = next(s for s in spans if s["kind"] == "uncertainty")
        (trans_dir / "batch_01.json").write_text(json.dumps({
            "batch_id": "batch_01",
            "translations": [
                {"unit_id": title_u["unit_id"], "target_text": "电催化中的吉布斯自由能标度关系"},
                {"unit_id": head_u["unit_id"], "target_text": "摘要"},
                {
                    "unit_id": abs_u["unit_id"],
                    "target_text": f"在金红石表面，吸附自由能产生了 {unc_sp['id']} 的电流密度 {{v99}}。",
                },
            ],
        }, ensure_ascii=False, indent=2), encoding="utf-8")

        run_cmd([str(WORKFLOW_PY), "audit", "--work-dir", str(w_dir), "--strict"], expect_rc=1)
        bad_aud = json.loads((w_dir / "audit" / "audit_report.json").read_text(encoding="utf-8"))
        bad_codes = {i["code"] for i in bad_aud["issues"]}
        for expected in ("PLACEHOLDER_LOST", "PLACEHOLDER_UNKNOWN", "FORMULA_MISMATCH", "CHEMICAL_FORMULA_MISMATCH"):
            assert expected in bad_codes, f"Expected {expected}, caught: {bad_codes}"

        # Honest --allow-partial export must succeed (rc=0) with status='partial'
        run_cmd([str(WORKFLOW_PY), "export", "--work-dir", str(w_dir), "--output-dir", str(o_dir), "--allow-partial"], expect_rc=0)
        partial_res = json.loads((o_dir / "result.json").read_text(encoding="utf-8"))
        assert partial_res["status"] == "partial"

        # Pass 2 (Targeted Reflection Repair using exact {v0}..{vN} placeholders!)
        prev_dir = w_dir / "translations_before_repair"
        shutil.copytree(trans_dir, prev_dir)
        by_kind = {s["kind"]: s["id"] for s in spans}
        (trans_dir / "batch_01.json").write_text(json.dumps({
            "batch_id": "batch_01",
            "translations": [
                {"unit_id": title_u["unit_id"], "target_text": "电催化中的吉布斯自由能标度关系"},
                {"unit_id": head_u["unit_id"], "target_text": "摘要"},
                {
                    "unit_id": abs_u["unit_id"],
                    "target_text": (
                        f"在金红石 {by_kind['chemical']} 表面，吸附自由能 {by_kind['formula']} 产生了 "
                        f"{by_kind['uncertainty']} 的电流密度（{by_kind['pvalue']}）{by_kind['citation']}；数据见 {by_kind['url_doi']}。"
                    ),
                    "rationale": "Translated using {vN} protected spans for zero math/chemical/DOI corruption.",
                },
            ],
        }, ensure_ascii=False, indent=2), encoding="utf-8")

        run_cmd([str(WORKFLOW_PY), "audit", "--work-dir", str(w_dir), "--strict"], expect_rc=0)
        run_cmd([
            str(WORKFLOW_PY), "export",
            "--work-dir", str(w_dir),
            "--output-dir", str(o_dir),
            "--prev-translations-dir", str(prev_dir),
        ])

        bilingual_md = (o_dir / "bilingual_translation.md").read_text(encoding="utf-8")
        assert "{v0}" not in bilingual_md and "{v1}" not in bilingual_md, "Unrestored {vN} placeholder leaked into final bilingual_translation.md!"
        assert formula_sp["text"] in bilingual_md
        assert "18.6 ± 0.4 mA cm^-2" in bilingual_md
        assert "https://doi.org/10.1038/s41586-026-00001-x" in bilingual_md
        assert "TiO2" in bilingual_md
        final_res = json.loads((o_dir / "result.json").read_text(encoding="utf-8"))
        assert final_res["status"] == "completed"
        print("    -> PASSED ({v0}..{vN} masking, fault detection, --allow-partial, Pass-2 repair & verbatim restoration).")


def test_false_positive_fixes_and_hedging_warning() -> None:
    print("[TEST 8] Audit false-positive fixes (table_row/front-matter, ZH author-year, IUPAC chem, fullwidth/polarity) & HEDGING_ESCALATION...")
    sys.path.insert(0, str(SCRIPTS_DIR))
    from common import _is_chemical_formula, build_protected_spans, restore_protected_spans  # type: ignore

    # 8a. Direct unit checks on IUPAC 118-element chemical whitelist & fullwidth brace restoration
    for real_chem in ("H2O", "CO2", "TiO2", "g-C3N4", "BiVO4", "Al2O3", "Pt/TiO2", "BiVO4/g-C3N4"):
        assert _is_chemical_formula(real_chem), f"Real chemical formula rejected: {real_chem}"
    for fake_chem in ("ViT16", "MoE8", "LoRA2", "CoT2", "GPT4", "FP16"):
        assert not _is_chemical_formula(fake_chem), f"AI/engineering token falsely matched as chemical: {fake_chem}"

    _, spans = build_protected_spans("Adsorption energy $\\Delta G = -0.12$ on TiO2 (p < 0.01).")
    assert spans, "Expected protected spans"
    restored, miss_ph, unk_ph = restore_protected_spans("在 ｛v1｝ 上吸附能 ｛v0｝（｛v2｝）。", spans)
    assert not miss_ph and not unk_ph, f"Fullwidth braces restoration failed: missing={miss_ph}, unknown={unk_ph}"
    assert "TiO2" in restored and "$\\Delta G = -0.12$" in restored and "p < 0.01" in restored

    with tempfile.TemporaryDirectory(prefix="lit_trans_fp_") as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        w_dir = tmp / "work"
        o_dir = tmp / "output"
        in_dir.mkdir()

        md_doc = (
            "# Multimodal Vision-Catalysis Benchmark Study\n\n"
            "Alice Smith1, Bob Lin1,2,*, Carol Chen2, David Wang1,3, Elena Zhang2\n\n"
            "1 Department of Chemistry, Tsinghua University, Beijing 100084, China; *Correspondence: bob.lin@tsinghua.edu.cn; ORCID: 0000-0002-1825-0097\n\n"
            "## 1. Results\n\n"
            "Prior studies (Smith et al., 2020) and Smith et al. (2021) evaluated ViT16, MoE8, LoRA2, and CoT2 models "
            "on TiO2, g-C3N4, H2O, BiVO4, Al2O3, and Pt/TiO2 datasets (p < 0.01) [2].\n\n"
            "This strategy is not only faster, but also requires at least 10 cycles while remaining robust.\n\n"
            "These preliminary results may suggest a synergistic charge-transfer pathway.\n\n"
            "These results indicate an intermediate state and confirm prior spectroscopic observations.\n\n"
            "| Catalyst | Rate | Efficiency | Error | Ref |\n"
            "| --- | --- | --- | --- | --- |\n"
            "| BiVO4/g-C3N4 (10 wt%) | 12.4 ± 0.3 | 95.2% | 0.004 | [12] |\n"
            "| Method A | This method significantly improves photocatalytic hydrogen evolution across all tested conditions in the laboratory. | 95.2% | 0.004 | [13] |\n"
        )
        (in_dir / "fp_paper.md").write_text(md_doc, encoding="utf-8")
        (in_dir / "case.json").write_text(json.dumps({"case_id": "fp-reg-008", "target_language": "zh"}), encoding="utf-8")

        run_cmd([str(WORKFLOW_PY), "prepare", "--input-dir", str(in_dir), "--work-dir", str(w_dir), "--output-dir", str(o_dir)])
        run_cmd([str(WORKFLOW_PY), "lock-glossary", "--work-dir", str(w_dir)])

        units_doc = json.loads((w_dir / "extracted" / "units.json").read_text(encoding="utf-8"))
        assert units_doc["extraction"]["paginated"] is False
        units = units_doc["units"]

        trans_items = []
        prose_para_uid = None
        prose_row_uid = None
        hedge_uid = None
        chem_uid = None
        for u in units:
            uid = u["unit_id"]
            st = u["source_text"]
            if u["unit_type"] == "title":
                tgt = "多模态视觉与催化基准研究"
            elif "Alice Smith1" in st or "Correspondence:" in st:
                # Retained verbatim per academic convention on Page 1
                tgt = st
            elif u["unit_type"] == "heading":
                tgt = "1. 结果"
            elif "Prior studies (Smith et al., 2020)" in st:
                chem_uid = uid
                # Chinese author-year formats + fullwidth p＜0.01 + Chinese translation of ViT16/MoE8/LoRA2/CoT2 without verbatim AI tokens
                tgt = (
                    "既往研究（Smith 等，2020）和 Smith 等（2021）在 TiO2、g-C3N4、H2O、BiVO4、Al2O3 与 Pt/TiO2 数据集上"
                    "评估了视觉变换器、混合专家、低秩适配与思维链模型（p＜0.01）[2]。"
                )
            elif "not only faster" in st:
                prose_para_uid = uid
                # Test `既……又……` (zero negation chars!) + `不少于`
                tgt = "该策略既更快，又需要不少于 10 次循环且保持稳健。"
            elif "preliminary results may suggest" in st:
                hedge_uid = uid
                # Escalate `may suggest` -> `证实` to trigger non-blocking WARNING: HEDGING_ESCALATION
                tgt = "这些结果证实了一种协同电荷转移路径。"
            elif "confirm prior spectroscopic" in st:
                # Source has `confirm`, so `证实` must NOT trigger HEDGING_ESCALATION
                tgt = "这些结果提示了中间态并证实了先前的光谱观测。"
            elif u["unit_type"] == "table_header":
                tgt = "| 催化剂 | 速率 | 效率 | 误差 | 参考文献 |"
            elif "BiVO4/g-C3N4 (10 wt%)" in st:
                # Numeric/chemical table row retained verbatim
                tgt = st
            elif "This method significantly improves" in st:
                prose_row_uid = uid
                tgt = "| 方法 A | 该方法在实验室所有测试条件下均显著提升了光催化析氢性能。 | 95.2% | 0.004 | [13] |"
            else:
                tgt = f"中文译文：{st}"
            trans_items.append({"unit_id": uid, "target_text": tgt, "rationale": "Regression check.", "uncertainty_flags": []})

        trans_dir = w_dir / "translations"
        (trans_dir / "batch_01.json").write_text(
            json.dumps({"batch_id": "batch_01", "translations": trans_items}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

        # Clean run with HEDGING_ESCALATION warning MUST STILL PASS --strict (rc=0)!
        run_cmd([str(WORKFLOW_PY), "audit", "--work-dir", str(w_dir), "--strict"], expect_rc=0)
        aud = json.loads((w_dir / "audit" / "audit_report.json").read_text(encoding="utf-8"))
        assert aud["metrics"]["critical_count"] == 0 and aud["metrics"]["error_count"] == 0, f"Unexpected errors: {aud['issues']}"
        warn_pairs = {(i["unit_id"], i["severity"], i["code"]) for i in aud["issues"]}
        assert (hedge_uid, "WARNING", "HEDGING_ESCALATION") in warn_pairs, f"Expected HEDGING_ESCALATION warning on {hedge_uid}, got {warn_pairs}"
        assert not any(i["code"] == "HEDGING_ESCALATION" and i["unit_id"] != hedge_uid for i in aud["issues"])

        # Also test `不但……而且……` variant cleanly passes
        for item in trans_items:
            if item["unit_id"] == prose_para_uid:
                item["target_text"] = "该策略不但更快，而且需要不少于 10 次循环且保持稳健。"
        (trans_dir / "batch_01.json").write_text(
            json.dumps({"batch_id": "batch_01", "translations": trans_items}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        run_cmd([str(WORKFLOW_PY), "audit", "--work-dir", str(w_dir), "--strict"], expect_rc=0)
        # Verify non-paginated Markdown export also omits fabricated "Page 1" and sets paginated=False
        run_cmd([str(WORKFLOW_PY), "export", "--work-dir", str(w_dir), "--output-dir", str(o_dir), "--strict"], expect_rc=0)
        md_res = json.loads((o_dir / "result.json").read_text(encoding="utf-8"))
        assert md_res["unit_summary"]["paginated"] is False and md_res["unit_summary"]["pages_covered"] == []
        for s in md_res["unit_summary"]["anchor_samples"]:
            assert "Page 1" not in s["location"], f"Fabricated Page 1 in Markdown location: {s}"
        md_bilingual = json.loads((o_dir / "bilingual_translation.json").read_text(encoding="utf-8"))
        for bu in md_bilingual["units"]:
            assert "Page 1" not in bu["location"], f"Fabricated Page 1 in Markdown aligned unit: {bu['location']}"
        assert md_res["verification"]["status"] == "pass"
        assert md_res["verification"]["polarity_and_limitation"]["warnings"] >= 1

        # Verify bytecode isolation even if invoked WITHOUT -B and WITHOUT PYTHONDONTWRITEBYTECODE
        no_b_env = {k: v for k, v in os.environ.items() if k != "PYTHONDONTWRITEBYTECODE"}
        no_b_env["PYTHONUTF8"] = "1"
        proc_nob = subprocess.run(
            [sys.executable, str(WORKFLOW_PY), "status", "--work-dir", str(w_dir)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", env=no_b_env,
        )
        assert proc_nob.returncode == 0, f"status without -B failed: {proc_nob.stderr}"
        assert not (SCRIPTS_DIR / "__pycache__").exists(), "Bytecode isolation failed: __pycache__ created!"

        # Now inject real defects: untranslated prose paragraph, untranslated prose table_row, missing real TiO2/g-C3N4/H2O
        faulty = [dict(x) for x in trans_items]
        for item in faulty:
            if item["unit_id"] == prose_para_uid:
                item["target_text"] = "This strategy is not only faster, but also requires at least 10 cycles while remaining robust."
            elif item["unit_id"] == prose_row_uid:
                item["target_text"] = "| Method A | This method significantly improves photocatalytic hydrogen evolution across all tested conditions in the laboratory. | 95.2% | 0.004 | [13] |"
            elif item["unit_id"] == chem_uid:
                item["target_text"] = "既往研究（Smith 等，2020）和 Smith 等（2021）在 BiVO4、Al2O3 与 Pt/TiO2 数据集上评估了模型（p＜0.01）[2]。"
        (trans_dir / "batch_01.json").write_text(
            json.dumps({"batch_id": "batch_01", "translations": faulty}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        run_cmd([str(WORKFLOW_PY), "audit", "--work-dir", str(w_dir), "--strict"], expect_rc=1)
        bad_aud = json.loads((w_dir / "audit" / "audit_report.json").read_text(encoding="utf-8"))
        bad_pairs = {(i["unit_id"], i["code"]) for i in bad_aud["issues"]}
        assert (prose_para_uid, "UNTRANSLATED_LEAKAGE") in bad_pairs, f"Missed prose UNTRANSLATED_LEAKAGE: {bad_pairs}"
        assert (prose_row_uid, "UNTRANSLATED_LEAKAGE") in bad_pairs, f"Missed prose table_row UNTRANSLATED_LEAKAGE: {bad_pairs}"
        assert (chem_uid, "CHEMICAL_FORMULA_MISMATCH") in bad_pairs, f"Missed real chemical mismatch: {bad_pairs}"
        print("    -> PASSED (zero false positives on all 4 bug classes, real defects caught, non-blocking HEDGING_ESCALATION verified).")


def test_contract_shapes_placeholder_leaks_and_unpaginated_locations() -> None:
    print("[TEST 9] List/JSON-Schema output_contract + placeholder leak detection + non-paginated honest locations & 7-check verification...")
    sys.path.insert(0, str(SCRIPTS_DIR))
    from common import find_contract_placeholder_leaks  # type: ignore

    with tempfile.TemporaryDirectory(prefix="lit_trans_contract_v3_") as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        w_dir = tmp / "work"
        o_dir = tmp / "output"
        in_dir.mkdir()

        # Non-paginated JATS XML source to verify honest unpaginated locations (NO fabricated "Page 1")
        (in_dir / "article.xml").write_text(
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<article>\n'
            '  <front><article-meta>\n'
            '    <title-group><article-title>Photocatalytic CO2 Reduction over Cu2O</article-title></title-group>\n'
            '    <abstract><p id="abs1">Cu2O catalysts achieved 88.5% selectivity at 298 K [1].</p></abstract>\n'
            '  </article-meta></front>\n'
            '  <body><sec id="s1"><title>1. Results</title>'
            '    <p id="p1">Stable conversion was observed over 12 h without degradation.</p>'
            '  </sec></body>\n'
            '</article>\n',
            encoding="utf-8",
        )

        # 9a. List-shaped output_contract
        (in_dir / "case.json").write_text(json.dumps({
            "case_id": "contract-list-009a",
            "target_language": "zh",
            "glossary": {"photocatalytic": "光催化"},
            "output_contract": [
                "bilingual_translation", "glossary", "verification_report",
                "terminology_table", "parse_status", "case_status",
                "needs_human_review", "missing_information", "evidence_map",
            ],
        }, ensure_ascii=False, indent=2), encoding="utf-8")

        run_cmd([str(WORKFLOW_PY), "prepare", "--input-dir", str(in_dir), "--work-dir", str(w_dir), "--output-dir", str(o_dir)])
        run_cmd([str(WORKFLOW_PY), "lock-glossary", "--work-dir", str(w_dir)])

        units_doc = json.loads((w_dir / "extracted" / "units.json").read_text(encoding="utf-8"))
        assert units_doc["extraction"]["paginated"] is False

        trans_items = []
        for u in units_doc["units"]:
            st = u["source_text"]
            if u["unit_type"] == "title":
                tgt = "Cu2O 催化剂上的光催化 CO2 还原"
            elif u["unit_type"] == "heading" and "Abstract" in st:
                tgt = "摘要"
            elif u["unit_type"] == "abstract":
                tgt = "Cu2O 催化剂在 298 K 下实现了 88.5% 的选择性 [1]。"
            elif u["unit_type"] == "heading":
                tgt = "1. 结果"
            else:
                tgt = "在 12 h 内未观察到降解，保持了稳定转化。"
            trans_items.append({"unit_id": u["unit_id"], "target_text": tgt, "rationale": "Exact.", "uncertainty_flags": []})
        (w_dir / "translations" / "batch_01.json").write_text(
            json.dumps({"batch_id": "batch_01", "translations": trans_items}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

        run_cmd([str(WORKFLOW_PY), "audit", "--work-dir", str(w_dir), "--strict"], expect_rc=0)
        run_cmd([str(WORKFLOW_PY), "export", "--work-dir", str(w_dir), "--output-dir", str(o_dir), "--strict"], expect_rc=0)

        res_a = json.loads((o_dir / "result.json").read_text(encoding="utf-8"))
        assert res_a["parse_status"] == "ok" and res_a["case_status"] == "completed" and res_a["status"] == "completed"
        assert res_a["unit_summary"]["paginated"] is False
        assert res_a["unit_summary"]["pages_covered"] == []
        for sample in res_a["unit_summary"]["anchor_samples"]:
            assert "Page 1" not in sample["location"], f"Fabricated 'Page 1' leaked into unpaginated location: {sample}"
        bilingual_json = json.loads((o_dir / "bilingual_translation.json").read_text(encoding="utf-8"))
        for bu in bilingual_json["units"]:
            assert "Page 1" not in bu["location"], f"Fabricated 'Page 1' in aligned unit: {bu['location']}"
        p1_bu = next(bu for bu in bilingual_json["units"] if bu["bbox_or_line"].get("source_id") == "p1")
        assert "ID `p1`" in p1_bu["location"]
        assert res_a["verification"]["status"] == "pass"
        assert res_a["verification"]["output_contract_integrity"]["status"] == "pass"
        assert res_a["verification"]["output_contract_integrity"]["leak_count"] == 0
        assert isinstance(res_a["needs_human_review"], bool) and res_a["needs_human_review"] is False
        assert isinstance(res_a["verification_report"], dict) and res_a["verification_report"]["status"] == "pass"
        assert isinstance(res_a["terminology_table"], list)
        assert find_contract_placeholder_leaks(res_a, [
            "bilingual_translation", "glossary", "verification_report",
            "terminology_table", "parse_status", "case_status",
            "needs_human_review", "missing_information", "evidence_map",
        ]) == []

        # 9b. JSON Schema `required` + rich placeholder templates + literal evaluator tokens preserved verbatim
        schema_contract = {
            "type": "object",
            "required": ["bilingual_translation", "glossary_table", "audit_summary", "bilingual_pairs"],
            "properties": {
                "bilingual_translation": {"type": "string"},
                "glossary_table": {"type": "array"},
                "audit_summary": {"type": "object"},
                "bilingual_pairs": {"type": "array"},
            },
            "status": "completed|partial|blocked",
            "translation_result": "bilingual markdown translation",
            "term_table": "术语表列表",
            "missing_information": ["string"],
            "evidence_map": [{}],
            "glossary": [{"source": "string"}],
            "custom_token_1": "preserve-me-exact",
            "custom_token_2": "keep-exact-v2",
        }
        (in_dir / "case.json").write_text(json.dumps({
            "case_id": "contract-schema-009b",
            "target_language": "zh",
            "glossary": {"photocatalytic": "光催化"},
            "output_contract": schema_contract,
        }, ensure_ascii=False, indent=2), encoding="utf-8")

        run_cmd([str(WORKFLOW_PY), "export", "--work-dir", str(w_dir), "--output-dir", str(o_dir), "--strict"], expect_rc=0)
        res_b = json.loads((o_dir / "result.json").read_text(encoding="utf-8"))
        assert res_b["custom_token_1"] == "preserve-me-exact"
        assert res_b["custom_token_2"] == "keep-exact-v2"
        assert res_b["status"] == "completed"
        assert res_b["translation_result"] != "bilingual markdown translation" and "bilingual_translation.md" in res_b["translation_result"]
        assert res_b["term_table"] != "术语表列表" and "glossary.md" in res_b["term_table"]
        assert isinstance(res_b["bilingual_pairs"], list) and len(res_b["bilingual_pairs"]) == len(units_doc["units"])
        assert isinstance(res_b["glossary"], list) and len(res_b["glossary"]) >= 1
        assert res_b["missing_information"] == []
        assert find_contract_placeholder_leaks(res_b, schema_contract) == []
        assert res_b["verification"]["output_contract_integrity"]["status"] == "pass"

        # 9c. Unresolved placeholder on custom contract field MUST fail export --strict with rc=1,
        #     AND under --allow-partial (rc=0) must downgrade status/case_status to partial without contradiction
        leaky_contract = dict(schema_contract)
        leaky_contract["needs_human_review"] = "boolean"
        leaky_contract["document_structure"] = {}
        leaky_contract["unresolved_domain_field"] = "<fill_domain_conclusion>"
        leaky_contract["unresolved_list_field"] = ["string"]
        (in_dir / "case.json").write_text(json.dumps({
            "case_id": "contract-leak-009c",
            "target_language": "zh",
            "output_contract": leaky_contract,
        }, ensure_ascii=False, indent=2), encoding="utf-8")

        proc_leak = run_cmd([str(WORKFLOW_PY), "export", "--work-dir", str(w_dir), "--output-dir", str(o_dir), "--strict"], expect_rc=1)
        assert "unresolved_domain_field" in proc_leak.stderr and "unresolved_list_field" in proc_leak.stderr
        res_c = json.loads((o_dir / "result.json").read_text(encoding="utf-8"))
        assert res_c["verification"]["output_contract_integrity"]["status"] == "fail"
        assert "unresolved_domain_field" in res_c["verification"]["output_contract_integrity"]["unresolved_placeholders"]
        assert "unresolved_list_field" in res_c["verification"]["output_contract_integrity"]["unresolved_placeholders"]
        assert res_c["verification"]["status"] == "fail"
        assert res_c["status"] == "partial" and res_c["case_status"] == "partial"
        assert res_c["needs_human_review"] is True
        assert isinstance(res_c["document_structure"], dict) and res_c["document_structure"]["paginated"] is False

        proc_partial = run_cmd([str(WORKFLOW_PY), "export", "--work-dir", str(w_dir), "--output-dir", str(o_dir), "--allow-partial"], expect_rc=0)
        stdout_partial = json.loads(proc_partial.stdout)
        res_p = json.loads((o_dir / "result.json").read_text(encoding="utf-8"))
        assert res_p["status"] == "partial" and res_p["case_status"] == "partial"
        assert res_p["verification"]["status"] == "fail"
        assert res_p["needs_human_review"] is True
        assert "unresolved_domain_field" in res_p["status_reason"] and "unresolved_list_field" in res_p["status_reason"]
        assert any(
            u.get("type") == "contract_placeholder_leak"
            and "unresolved_domain_field" in (u.get("fields") or [])
            and "unresolved_list_field" in (u.get("fields") or [])
            for u in res_p["uncertainty"]
        ), f"Missing contract_placeholder_leak in uncertainty: {res_p['uncertainty']}"
        assert stdout_partial["status"] == res_p["status"] == "partial"
        assert stdout_partial["case_status"] == res_p["case_status"] == "partial"
        assert stdout_partial["status_reason"] == res_p["status_reason"]

        # 9d. Empty-source bootstrap checkpoint must emit parse_status='failed', case_status='blocked', status='blocked'
        empty_in = tmp / "empty_in"
        empty_w = tmp / "empty_w"
        empty_o = tmp / "empty_o"
        empty_in.mkdir()
        (empty_in / "case.json").write_text(json.dumps({"case_id": "empty-source-009d"}), encoding="utf-8")
        run_cmd([str(WORKFLOW_PY), "prepare", "--input-dir", str(empty_in), "--work-dir", str(empty_w), "--output-dir", str(empty_o)], expect_rc=2)
        empty_res = json.loads((empty_o / "result.json").read_text(encoding="utf-8"))
        assert empty_res["status"] == "blocked"
        assert empty_res["parse_status"] == "failed"
        assert empty_res["case_status"] == "blocked"
        print("    -> PASSED (list/JSON-Schema contracts, placeholder auto-resolution, leak downgrade parity, bootstrap parity, document_structure & unpaginated locations).")


def test_harbor_compliance_audit() -> None:
    print("[TEST 7] Strict Harbor submission/ file-extension allowlist & compliance audit...")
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
            assert fp.suffix.lower() in ALLOWED_HARBOR_EXTENSIONS, (
                f"Disallowed extension '{fp.suffix}' in submission/: {fp} "
                f"(allowed: {sorted(ALLOWED_HARBOR_EXTENSIONS)})"
            )
            size = fp.stat().st_size
            assert size <= 500 * 1024, f"File exceeds 500KB limit ({size} bytes): {fp}"
            total_bytes += size
            raw = fp.read_bytes()
            assert b"\x00" not in raw, f"Binary NUL byte detected in {fp}"
            text = raw.decode("utf-8")
            for pat in forbidden_patterns:
                assert not pat.search(text), f"Hardcoded forbidden path ({pat.pattern}) found in {fp}"
            all_files.append(fp)

    assert len(all_files) == 25, f"Expected exact 25 files in submission/, found {len(all_files)}"
    assert total_bytes < 400 * 1024, f"Total size exceeds 400KB budget: {total_bytes} bytes"

    skill_md = (SUBMISSION_DIR / "SKILL.md").read_text(encoding="utf-8")
    m = re.match(r"^---\n([\s\S]*?)\n---\n", skill_md)
    assert m is not None, "SKILL.md missing valid YAML frontmatter!"
    fm = yaml.safe_load(m.group(1))
    assert isinstance(fm, dict)
    assert fm.get("name") == "literature-translation"
    assert isinstance(fm.get("description"), str) and len(fm["description"]) >= 40
    for req_heading in ("## Workflow", "## Validation", "## Failure Modes & 900s Degradation Order"):
        assert req_heading in skill_md, f"SKILL.md missing standardized heading: {req_heading}"
    assert "python3 -B /skills/weekly-skill/scripts/translate_workflow.py" in skill_md
    assert "python3 /skills/weekly-skill/scripts/translate_workflow.py" not in skill_md, "Found non-'-B' workflow invocation in SKILL.md!"

    for jp in list((SUBMISSION_DIR / "schemas").glob("*.json")) + list((SUBMISSION_DIR / "examples").glob("*.json")):
        json.loads(jp.read_text(encoding="utf-8"))

    for ep in (SUBMISSION_DIR / "examples").iterdir():
        if ep.is_file():
            assert "ILLUSTRATIVE EXAMPLE ONLY" in ep.read_text(encoding="utf-8"), f"Missing example notice in {ep.name}"

    gh = (SUBMISSION_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert gh and gh[0] == "https://github.com/Yuuki-git/bohriumGame/tree/reading-02-v4/02_%E9%98%85%E8%AF%BB03_%E6%96%87%E7%8C%AE%E7%BF%BB%E8%AF%91/submission", (
        f"GITHUB_URL.txt line 1 modified unexpectedly: {gh}"
    )
    assert len(gh) >= 2 and gh[1].strip() == "SKILL.md", f"GITHUB_URL.txt line 2 modified unexpectedly: {gh}"

    print(
        f"    -> Harbor compliance PASSED: {len(all_files)} pure UTF-8 files (extensions strictly in {sorted(ALLOWED_HARBOR_EXTENSIONS)}), "
        f"{total_bytes / 1024:.1f} KB total (limit: 50 files / 500 KB each / 2048 KB total), 0 symlinks, 0 __pycache__."
    )


def test_v4_bug_regressions() -> None:
    print("[TEST 10] V4 surgical regression suite (prose/nested placeholders, 10^-4 & mol/L sci-notation, --strict --allow-partial + bool aliases, missing_information, malformed case.json)...")
    sys.path.insert(0, str(SCRIPTS_DIR))
    from common import (  # type: ignore
        canonicalize_number,
        extract_protected_tokens,
        find_contract_placeholder_leaks,
        normalize_pvalue_str,
    )

    # 10a. Bug 1: Zero false positives on real EN/ZH prose; 100% detection on nested TBD & unchanged template defaults
    assert find_contract_placeholder_leaks(
        {"translation_notes": "Summary of translation edits applied to main.md."},
        {"translation_notes": "Brief summary of translation"},
    ) == []
    assert find_contract_placeholder_leaks(
        {"translation_notes": "Brief summary of translation"},
        {"translation_notes": "Brief summary of translation"},
    ) == ["translation_notes"]
    assert find_contract_placeholder_leaks(
        {"custom_findings": "Description of method section terminology alignment across pages."},
        {"custom_findings": "Description of findings"},
    ) == []
    assert find_contract_placeholder_leaks(
        {"custom_findings": "Description of method section terminology alignment across pages."},
        ["custom_findings"],
    ) == []
    assert find_contract_placeholder_leaks(
        {"reviewer_note": "术语表说明"},
        {"reviewer_note": "待填"},
    ) == []
    assert find_contract_placeholder_leaks(
        {"reviewer_note": "术语表说明"},
        ["reviewer_note"],
    ) == []
    assert find_contract_placeholder_leaks(
        {"domain_list": ["real entry", "TBD"]},
        ["domain_list"],
    ) == ["domain_list"]
    assert find_contract_placeholder_leaks(
        {"nested_obj": {"ok": "real value", "missing": "TBD"}},
        ["nested_obj"],
    ) == ["nested_obj"]
    assert find_contract_placeholder_leaks(
        {"missing_information": ["real gap", "FIXME"]},
        ["missing_information"],
    ) == ["missing_information"]
    assert find_contract_placeholder_leaks(
        {"missing_information": []},
        ["missing_information"],
    ) == []
    assert find_contract_placeholder_leaks(
        {"glossary": [{"source_term": "Na", "target_term": "钠", "aliases": []}]},
        {"glossary": []},
    ) == []

    # 10b. Bug 2: 10^-4 / 10^{-4} / 10⁻⁴ == 1e-4 & Unicode superscript unit extraction (2.3×10⁻³ mol/L)
    for eq_tok in ("10^-4", "10^{-4}", "10⁻⁴", "1e-4", "1E-4", "1 × 10^-4"):
        assert canonicalize_number(eq_tok) == "1e-4", f"canonicalize_number({eq_tok!r}) != '1e-4'"
    for eq_pos in ("10^3", "10³", "10^{+3}", "1e3", "1e+3"):
        assert canonicalize_number(eq_pos) == "1e3", f"canonicalize_number({eq_pos!r}) != '1e3'"
    assert canonicalize_number("103") == "103"

    for pv_raw in ("p < 10^-4", "p < 10^{-4}", "p < 10⁻⁴", "p < 1e-4", "p < 1×10⁻⁴"):
        assert normalize_pvalue_str(pv_raw) == "p<1e-4", f"normalize_pvalue_str({pv_raw!r}) != 'p<1e-4'"

    t_p_src = extract_protected_tokens("The kinetic difference was significant (p < 10^-4).")
    t_p_tgt1 = extract_protected_tokens("动力学差异具有统计学意义（p < 1e-4）。")
    t_p_tgt2 = extract_protected_tokens("动力学差异具有统计学意义（p < 10⁻⁴）。")
    assert t_p_src["numbers"] == ["1e-4"] and t_p_src["p_values"] == ["p<1e-4"], f"Unexpected src tokens: {t_p_src}"
    assert t_p_tgt1["numbers"] == ["1e-4"] and t_p_tgt1["p_values"] == ["p<1e-4"], f"Unexpected tgt1 tokens: {t_p_tgt1}"
    assert t_p_tgt2["numbers"] == ["1e-4"] and t_p_tgt2["p_values"] == ["p<1e-4"], f"Unexpected tgt2 tokens: {t_p_tgt2}"

    t_u_src = extract_protected_tokens("Solution concentration was 2.3 x 10^-3 mol/L.")
    t_u_tgt1 = extract_protected_tokens("溶液浓度为 2.3×10⁻³ mol/L。")
    t_u_tgt2 = extract_protected_tokens("溶液浓度为 2.3 × 10^{-3} mol/L。")
    assert t_u_src["numbers"] == ["2.3e-3"] and t_u_src["units"] == ["mol/L"], f"Unexpected unit src: {t_u_src}"
    assert t_u_tgt1["numbers"] == ["2.3e-3"] and t_u_tgt1["units"] == ["mol/L"], f"Unexpected unit tgt1: {t_u_tgt1}"
    assert t_u_tgt2["numbers"] == ["2.3e-3"] and t_u_tgt2["units"] == ["mol/L"], f"Unexpected unit tgt2: {t_u_tgt2}"

    with tempfile.TemporaryDirectory(prefix="lit_trans_v4_") as td:
        tmp = Path(td)

        # 10c. End-to-end audit + --strict --allow-partial + bool audit aliases + top-level missing_information
        in_dir = tmp / "case_ok" / "input"
        w_dir = tmp / "case_ok" / "work"
        o_dir = tmp / "case_ok" / "output"
        in_dir.mkdir(parents=True)

        (in_dir / "sci.md").write_text(
            "# Trace Concentration Kinetics\n\n"
            "## Results\n\n"
            "At 2.3 x 10^-3 mol/L, the catalytic turnover increased significantly (p < 10^-4).\n",
            encoding="utf-8",
        )
        contract_v4 = {
            "case_id": "v4-reg-010",
            "status": "completed|partial|blocked",
            "verification_passed": "boolean",
            "verified": True,
            "passed": True,
            "audit_passed": "boolean",
            "audit_clean": True,
            "translation_notes": "Brief summary of translation",
            "custom_findings": "",
            "reviewer_note": "待填",
            "domain_list": [],
        }
        (in_dir / "case.json").write_text(json.dumps({
            "case_id": "v4-reg-010",
            "target_language": "zh",
            "output_contract": contract_v4,
        }, ensure_ascii=False, indent=2), encoding="utf-8")

        run_cmd([str(WORKFLOW_PY), "prepare", "--input-dir", str(in_dir), "--work-dir", str(w_dir), "--output-dir", str(o_dir)])
        boot_res = json.loads((o_dir / "result.json").read_text(encoding="utf-8"))
        assert boot_res["parse_status"] == "partial" and boot_res["status"] == "partial" and boot_res["case_status"] == "partial"
        assert boot_res["missing_information"] == []

        run_cmd([str(WORKFLOW_PY), "lock-glossary", "--work-dir", str(w_dir)])
        units_doc = json.loads((w_dir / "extracted" / "units.json").read_text(encoding="utf-8"))
        trans_items = []
        res_uid = None
        for u in units_doc["units"]:
            if u["unit_type"] == "title":
                tgt = "痕量浓度动力学研究"
            elif u["unit_type"] == "heading":
                tgt = "结果"
            else:
                res_uid = u["unit_id"]
                # Chinese typographic 2.3×10⁻³ mol/L and p < 1e-4 MUST pass strict audit with 0 errors
                tgt = "在 2.3×10⁻³ mol/L 浓度下，催化转化频率显著提高（p < 1e-4）。"
            trans_items.append({"unit_id": u["unit_id"], "target_text": tgt, "rationale": "Verified.", "uncertainty_flags": []})
        (w_dir / "translations" / "batch_01.json").write_text(
            json.dumps({"batch_id": "batch_01", "translations": trans_items}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        run_cmd([str(WORKFLOW_PY), "audit", "--work-dir", str(w_dir), "--strict"], expect_rc=0)

        # Negative audit check: mutate exponent and drop mol/L must fail strict audit
        bad_items = [dict(x) for x in trans_items]
        for x in bad_items:
            if x["unit_id"] == res_uid:
                x["target_text"] = "在 2.3×10⁻³ 浓度下，催化转化频率显著提高（p < 10^-2）。"
        bad_file = tmp / "bad_sci.json"
        bad_file.write_text(json.dumps({"batch_id": "batch_01", "translations": bad_items}, ensure_ascii=False), encoding="utf-8")
        bad_aud_out = tmp / "bad_sci_aud.json"
        run_cmd([
            str(AUDIT_PY), "--units", str(w_dir / "extracted" / "units.json"),
            "--translations-file", str(bad_file), "--out-json", str(bad_aud_out), "--strict",
        ], expect_rc=1)
        bad_codes = {i["code"] for i in json.loads(bad_aud_out.read_text(encoding="utf-8"))["issues"]}
        assert {"PVALUE_MISMATCH", "NUMBER_MISMATCH", "UNIT_MISMATCH"}.issubset(bad_codes), f"Missed sci/unit defects: {bad_codes}"

        # Supply real prose for 3 fields + nested TBD leak on domain_list
        cv_leaky = w_dir / "cv_leaky.json"
        cv_leaky.write_text(json.dumps({
            "translation_notes": "Summary of translation edits applied to main.md.",
            "custom_findings": "Description of method section terminology alignment across pages.",
            "reviewer_note": "术语表说明",
            "domain_list": ["real entry", "TBD"],
        }, ensure_ascii=False, indent=2), encoding="utf-8")

        # --strict alone MUST exit 1
        proc_strict = run_cmd([
            str(WORKFLOW_PY), "export", "--work-dir", str(w_dir), "--output-dir", str(o_dir),
            "--contract-values", str(cv_leaky), "--strict",
        ], expect_rc=1)
        assert "ERROR:" in proc_strict.stderr and "domain_list" in proc_strict.stderr

        # --strict --allow-partial MUST exit 0, emit stderr warning, mark partial/fail, reset all 5 bool aliases to False, and populate missing_information
        proc_ap = run_cmd([
            str(WORKFLOW_PY), "export", "--work-dir", str(w_dir), "--output-dir", str(o_dir),
            "--contract-values", str(cv_leaky), "--strict", "--allow-partial",
        ], expect_rc=0)
        assert "WARNING:" in proc_ap.stderr and "domain_list" in proc_ap.stderr
        res_ap = json.loads((o_dir / "result.json").read_text(encoding="utf-8"))
        assert res_ap["status"] == "partial" and res_ap["case_status"] == "partial"
        assert res_ap["verification"]["status"] == "fail"
        assert res_ap["verification"]["output_contract_integrity"]["unresolved_placeholders"] == ["domain_list"]
        for bool_k in ("verification_passed", "verified", "passed", "audit_passed", "audit_clean"):
            assert res_ap[bool_k] is False, f"Expected bool alias {bool_k}=False on contract leak, got {res_ap[bool_k]!r}"
        assert isinstance(res_ap.get("missing_information"), list)
        assert any(
            mi.get("field") == "domain_list" and mi.get("reason_code") == "contract_placeholder_leak" and mi.get("detail")
            for mi in res_ap["missing_information"]
        ), f"Expected structured leak entry in missing_information, got {res_ap.get('missing_information')}"

        # Resolve domain_list cleanly -> --strict exits 0, all 5 bool aliases True, top-level missing_information == []
        cv_clean = w_dir / "cv_clean.json"
        cv_clean.write_text(json.dumps({
            "translation_notes": "Summary of translation edits applied to main.md.",
            "custom_findings": "Description of method section terminology alignment across pages.",
            "reviewer_note": "术语表说明",
            "domain_list": ["real entry", "confirmed note"],
        }, ensure_ascii=False, indent=2), encoding="utf-8")
        run_cmd([
            str(WORKFLOW_PY), "export", "--work-dir", str(w_dir), "--output-dir", str(o_dir),
            "--contract-values", str(cv_clean), "--strict",
        ], expect_rc=0)
        res_clean = json.loads((o_dir / "result.json").read_text(encoding="utf-8"))
        assert res_clean["status"] == "completed" and res_clean["verification"]["status"] == "pass"
        assert res_clean["missing_information"] == []
        for bool_k in ("verification_passed", "verified", "passed", "audit_passed", "audit_clean"):
            assert res_clean[bool_k] is True, f"Expected clean bool alias {bool_k}=True, got {res_clean[bool_k]!r}"

        # 10d. Bug 5: Malformed case.json in case_bootstrap.py (even when a source file exists) -> blocked/failed + warnings + missing_information
        bad_in = tmp / "case_malformed" / "input"
        bad_w = tmp / "case_malformed" / "work"
        bad_o = tmp / "case_malformed" / "output"
        bad_in.mkdir(parents=True)
        (bad_in / "case.json").write_text('{"case_id": "broken-json", "target_language": ', encoding="utf-8")
        (bad_in / "paper.md").write_text("# Valid Paper\n\nSome scientific content.\n", encoding="utf-8")

        run_cmd([
            str(SCRIPTS_DIR / "case_bootstrap.py"),
            "--input-dir", str(bad_in), "--work-dir", str(bad_w), "--output-dir", str(bad_o),
        ], expect_rc=0)
        bad_manifest = json.loads((bad_w / "manifest.json").read_text(encoding="utf-8"))
        assert bad_manifest.get("case_json_parse_error"), "Expected case_json_parse_error in manifest"
        assert any("case.json" in w for w in bad_manifest.get("warnings") or []), f"Expected warning for malformed case.json: {bad_manifest.get('warnings')}"
        bad_boot_res = json.loads((bad_o / "result.json").read_text(encoding="utf-8"))
        assert bad_boot_res["status"] == "blocked"
        assert bad_boot_res["parse_status"] == "failed"
        assert bad_boot_res["case_status"] == "blocked"
        assert any(
            mi.get("field") == "case.json" and mi.get("reason_code") == "malformed_case_json" and mi.get("detail")
            for mi in bad_boot_res.get("missing_information") or []
        ), f"Expected malformed_case_json in missing_information: {bad_boot_res.get('missing_information')}"

    print("    -> PASSED (all 5 V4 bugs verified with positive & negative regressions).")


def main() -> int:
    test_pdf_full_lifecycle_and_fault_injection()
    test_markdown_table_and_zh_to_en()
    test_docx_extraction()
    test_harbor_material_json_jats_xml_and_inline_case()
    test_contract_population_and_compact_long_paper_result_json()
    test_protected_span_masking_and_reflection_repair()
    test_false_positive_fixes_and_hedging_warning()
    test_contract_shapes_placeholder_leaks_and_unpaginated_locations()
    test_harbor_compliance_audit()
    test_v4_bug_regressions()
    print("\nALL 10 TEST SUITES PASSED (100%).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
