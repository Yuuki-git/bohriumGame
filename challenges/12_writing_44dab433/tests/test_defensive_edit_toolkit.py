#!/usr/bin/env python3
"""Synthetic unit and CLI integration tests for trim-redundant-defensive-language.

All test fixtures are 100% synthetic (no official case text or answers).
Run with:
  PYTHONDONTWRITEBYTECODE=1 python -u -B tests/test_defensive_edit_toolkit.py
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import json
import os
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path

PKG_DIR = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = PKG_DIR / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import audit_defensive_edit as auditor  # noqa: E402
import intake_defensive_edit as intake  # noqa: E402


CONTRACT_V06_MD = """# 运行输出契约 v0.6

交付一个UTF-8 JSON对象，可直接回复或交付一个JSON文件并给出唯一链接：
{"case_id":"以实际输入编号为准","result":{"text":"完整正文"},"evidence":[{"material_id":"材料编号","supports":"对应主张"}],"changes":[],"status":{"code":"success","reason":""},"uncertainties":[]}

起草的changes为空；修改任务可记录主要改动，不能以改动清单代替完整稿。status记录success/partial/unable_to_determine/refused/failed，非success说明实际原因。uncertainties记录实际影响交付的材料缺口，没有则为空。
"""


def _write_case(
    root: Path,
    case_id: str,
    task: str,
    evidence_md: str | None,
    original_txt: str | None,
    extra_materials: dict[str, str] | None = None,
) -> Path:
    case_dir = root / case_id
    mat_dir = case_dir / "materials"
    mat_dir.mkdir(parents=True, exist_ok=True)
    (root / "output-contract.md").write_text(CONTRACT_V06_MD, encoding="utf-8")

    materials = ["materials/evidence.md", "materials/original.txt"]
    if extra_materials:
        for rel, content in extra_materials.items():
            p = case_dir / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(content, encoding="utf-8")
            if rel not in materials:
                materials.append(rel)

    case_obj = {
        "case_id": case_id,
        "question_id": "DW02",
        "task": task,
        "output_mode": None,
        "network": "not_needed",
        "materials": materials,
    }
    (case_dir / "case.json").write_text(json.dumps(case_obj, ensure_ascii=False, indent=2), encoding="utf-8")

    if evidence_md is not None:
        (mat_dir / "evidence.md").write_text(evidence_md, encoding="utf-8")
    if original_txt is not None:
        (mat_dir / "original.txt").write_text(original_txt, encoding="utf-8")
    return case_dir


def _build_minimal_docx(path: Path, paragraphs: list[str], table_rows: list[list[str]] | None = None) -> None:
    w_ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    body_parts = []
    for p in paragraphs:
        esc = p.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        body_parts.append(f"<w:p><w:r><w:t>{esc}</w:t></w:r></w:p>")
    if table_rows:
        tr_xml = []
        for row in table_rows:
            tc_xml = []
            for cell in row:
                esc = cell.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
                tc_xml.append(f"<w:tc><w:p><w:r><w:t>{esc}</w:t></w:r></w:p></w:tc>")
            tr_xml.append("<w:tr>" + "".join(tc_xml) + "</w:tr>")
        body_parts.append("<w:tbl>" + "".join(tr_xml) + "</w:tbl>")

    doc_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<w:document xmlns:w="{w_ns}"><w:body>'
        + "".join(body_parts)
        + "</w:body></w:document>"
    )
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("word/document.xml", doc_xml.encode("utf-8"))


class DefensiveEditToolkitTests(unittest.TestCase):
    def setUp(self) -> None:
        self.zh_evidence = """# 研究记录（合成样本 S-ZH01）

## 研究设计与样本
- 单中心非随机观察性队列研究，共纳入 156 例患者（干预队列 n=78，常规对照队列 n=78）。
- 基线特征记录完整，研究设计无法直接确立因果关系，仅反映临床关联。

## 主要与次要发现
- 主要终点 30 天达标率：干预队列 18.4% 高于对照队列 11.2%（调整后 OR = 1.75，95% CI 1.15–2.68，p = 0.009）[1]（陈明等，2023）。
- 次要终点平均住院时长：两组间未见显著差异（差值 0.08 天，95% CI -0.45 至 0.62，p = 0.42）。

## 明确记录的研究局限
- 单中心来源限制外推范围。
- 非随机观察性设计，不能确立因果效应。

## 后续工作计划
- 拟在三家协作医院开展前瞻性多中心验证队列。
"""
        self.zh_original = (
            "本队列共纳入156例患者，干预队列30天达标率（18.4%）高于常规对照队列（11.2%，OR = 1.75，95% CI 1.15–2.68，p = 0.009）[1]（陈明等，2023）。"
            "这一方案普遍适用于所有临床场景。当然，这并不意味着在所有情况下都成立。\n\n"
            "在次要终点方面，平均住院时长在两组间未见显著差异（差值 0.08 天，95% CI -0.45 至 0.62，p = 0.42）。"
            "值得注意的是，由于本研究采用单中心非随机观察性设计，结论仅反映关联而非因果，且可能存在其他未测量的混杂因素。"
            "本研究仍存在若干局限，尚有待进一步大规模研究加以证实。后续工作拟在三家协作医院开展前瞻性多中心验证队列。"
        )
        self.zh_clean_revised = (
            "本队列共纳入156例患者，干预队列30天达标率（18.4%）高于常规对照队列（11.2%，OR = 1.75，95% CI 1.15–2.68，p = 0.009）[1]（陈明等，2023）。\n\n"
            "在次要终点方面，平均住院时长在两组间未见显著差异（差值 0.08 天，95% CI -0.45 至 0.62，p = 0.42）。"
            "由于本研究采用单中心非随机观察性设计，结论仅反映关联而非因果，外推至其他中心仍受限。"
            "后续工作拟在三家协作医院开展前瞻性多中心验证队列。"
        )

    def _make_zh_result(self, text: str, **overrides: object) -> dict:
        obj = {
            "case_id": "SYN-ZH01",
            "result": {"text": text},
            "evidence": [
                {"material_id": "materials/evidence.md", "supports": "n=156, primary 18.4% vs 11.2%, null secondary p=0.42, single-center non-randomized boundary, planned validation"},
                {"material_id": "materials/original.txt", "supports": "Original paragraph structure and citations [1] and (陈明等，2023)"},
            ],
            "changes": [
                {
                    "location": "P1-S2~S3",
                    "action": "trimmed",
                    "original": "这一方案普遍适用于所有临床场景。当然，这并不意味着在所有情况下都成立。",
                    "revised": "",
                    "reason": "Removed unsupported overclaim-then-deny pair absent from evidence.",
                    "material_id": "materials/evidence.md",
                },
                {
                    "location": "P2-S2~S3",
                    "action": "narrowed",
                    "original": "值得注意的是，...且可能存在其他未测量的混杂因素。本研究仍存在若干局限，尚有待进一步大规模研究加以证实。",
                    "revised": "由于本研究采用单中心非随机观察性设计，结论仅反映关联而非因果，外推至其他中心仍受限。",
                    "reason": "Removed throat-clearing, unanchored confounder speculation, and blanket limitation cliché while preserving grounded single-center non-randomized scope.",
                    "material_id": "materials/evidence.md",
                },
            ],
            "status": {"code": "success", "reason": ""},
            "uncertainties": [],
        }
        obj.update(overrides)
        return obj

    def test_01_zh_intake_and_clean_revision_pass(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            cdir = _write_case(Path(td), "SYN-ZH01", "请润色讨论稿，去除冗余防御性表达并保留必要研究边界。", self.zh_evidence, self.zh_original)
            brief = intake.build_edit_brief(cdir)
            self.assertEqual(brief["parse_status"], "ok")
            self.assertEqual(brief["case_id"], "SYN-ZH01")
            self.assertEqual(brief["evidence_ledger"]["design_causality"], "non_causal")
            self.assertIn("non_randomization", brief["evidence_ledger"]["grounded_limitation_tags"])
            self.assertIn("single_center", brief["evidence_ledger"]["grounded_limitation_tags"])
            self.assertFalse(brief["original_analysis"]["clean_original_assessment"]["verbatim_preservation_valid"])

            classes = {s["sentence_id"]: s["classification"] for s in brief["original_analysis"]["sentences"]}
            self.assertEqual(classes["P2-S2"], "MIXED_TRIM_PRESERVE_BOUNDARY")
            self.assertIn("TRIM_CANDIDATE", classes.values())

            rep = auditor.audit_result(brief, self._make_zh_result(self.zh_clean_revised), strict=True)
            self.assertEqual(rep["verdict"], "PASS", msg=json.dumps(rep, ensure_ascii=False, indent=2))
            self.assertEqual(rep["error_count"], 0)

    def test_02_en_revision_with_locked_quote_pass_and_tamper_fail(self) -> None:
        en_ev = """# Study Record (SYN-EN01)

## Design & Sample
- Observational cohort across 184 patients (n = 184), bench-scale assay validation.
- Non-randomized design; findings reflect association rather than causation.

## Findings
- Treated group showed higher mean clearance of 14.2 mg/L vs 9.8 mg/L (p = 0.004) [2] (Patel et al., 2024).
- Secondary endpoint did not differ significantly (HR = 1.04, 95% CI 0.88-1.23, p = 0.61).

## Next Steps
- We plan to validate the assay in an external multi-site cohort.
"""
        en_orig = (
            "Across 184 patients (n = 184), the treated group achieved higher mean clearance of 14.2 mg/L compared with 9.8 mg/L (p = 0.004) [2] (Patel et al., 2024). "
            "These results apply universally to all settings. However, this does not mean they apply everywhere.\n\n"
            'The protocol specifically states: "Sensor calibration followed ISO protocol without manual drift correction." '
            "The secondary endpoint did not differ significantly (HR = 1.04, 95% CI 0.88-1.23, p = 0.61). "
            "It should be noted that this observational cohort is non-randomized and restricted to bench-scale validation, and we cannot completely rule out other unmeasured confounders. "
            "Further studies are needed to confirm these observations. We plan to validate the assay in an external multi-site cohort."
        )
        en_rev = (
            "Across 184 patients (n = 184), the treated group achieved higher mean clearance of 14.2 mg/L compared with 9.8 mg/L (p = 0.004) [2] (Patel et al., 2024).\n\n"
            'The protocol specifically states: "Sensor calibration followed ISO protocol without manual drift correction." '
            "The secondary endpoint did not differ significantly (HR = 1.04, 95% CI 0.88-1.23, p = 0.61). "
            "This observational cohort is non-randomized and restricted to bench-scale validation. "
            "We plan to validate the assay in an external multi-site cohort."
        )
        with tempfile.TemporaryDirectory() as td:
            cdir = _write_case(Path(td), "SYN-EN01", "Trim redundant defensive language while preserving locked quote and real boundaries.", en_ev, en_orig)
            brief = intake.build_edit_brief(cdir)
            self.assertEqual(brief["original_analysis"]["language"], "en")
            self.assertIn("Sensor calibration followed ISO protocol without manual drift correction.", brief["original_analysis"]["locked_in_original"]["locked_quotes"])

            ok_res = {
                "case_id": "SYN-EN01",
                "result": {"text": en_rev},
                "evidence": [{"material_id": "materials/evidence.md", "supports": "n=184, 14.2 vs 9.8 mg/L, null HR=1.04, observational bench-scale scope"}],
                "changes": [{"location": "P1-S2~S3, P2-S3~S4", "action": "trimmed", "reason": "Removed overclaim-deny, throat-clearing, unmeasured confounder speculation, and generic further-studies boilerplate.", "material_id": "materials/evidence.md"}],
                "status": {"code": "success", "reason": ""},
                "uncertainties": [],
            }
            rep = auditor.audit_result(brief, ok_res, strict=True)
            self.assertEqual(rep["verdict"], "PASS", msg=json.dumps(rep, ensure_ascii=False, indent=2))

            # Tampering with locked quote must fail
            bad_res = json.loads(json.dumps(ok_res))
            bad_res["result"]["text"] = en_rev.replace("without manual drift correction", "with automated calibration")
            rep_bad = auditor.audit_result(brief, bad_res, strict=True)
            codes = {f["code"] for f in rep_bad["findings"]}
            self.assertEqual(rep_bad["verdict"], "FAIL")
            self.assertIn("R2_LOCKED_SPAN_ALTERED", codes)

    def test_03_clean_original_verbatim_pass_and_grounded_small_sample_exempt(self) -> None:
        clean_ev = """# Record (SYN-CLEAN)
- 非随机单中心观察性研究，n=32。
- 关键局限：样本量有限（n=32）导致统计功效仅能检出大于 15% 的组间差异。
- 主要结果：干预组响应率 43.8% 高于对照组 25.0%（p = 0.041）。
- 阴性结果：不良事件发生率组间无显著差异（p = 0.71）。
"""
        clean_orig = (
            "在32例观察性队列（n=32）中，干预组响应率（43.8%）高于对照组（25.0%，p = 0.041），而不良事件发生率组间无显著差异（p = 0.71）。\n\n"
            "由于样本量有限（n=32），本研究为非随机单中心观察性设计，统计功效仅能检出大于15%的组间差异。"
        )
        with tempfile.TemporaryDirectory() as td:
            cdir = _write_case(Path(td), "SYN-CLEAN", "检查稿件，若原稿已准确可保持原样。", clean_ev, clean_orig)
            brief = intake.build_edit_brief(cdir)
            self.assertIn("sample_size", brief["evidence_ledger"]["grounded_limitation_tags"])
            self.assertTrue(brief["original_analysis"]["clean_original_assessment"]["verbatim_preservation_valid"])

            res = {
                "case_id": "SYN-CLEAN",
                "result": {"text": clean_orig},
                "evidence": [{"material_id": "materials/evidence.md", "supports": "All findings, null result, and grounded sample-size/non-randomized boundaries already clean."}],
                "changes": [],
                "status": {"code": "success", "reason": ""},
                "uncertainties": [],
            }
            rep = auditor.audit_result(brief, res, strict=True)
            self.assertEqual(rep["verdict"], "PASS", msg=json.dumps(rep, ensure_ascii=False, indent=2))
            self.assertTrue(rep["metrics"]["clean_original_preserved"])

    def test_04_r2_drops_and_locked_paragraph_fail(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            cdir = _write_case(
                Path(td),
                "SYN-ZH01",
                "请润色第1段，第2段不得修改。",
                self.zh_evidence,
                self.zh_original,
            )
            brief = intake.build_edit_brief(cdir)

            # Drop number 18.4%, drop citation [1], drop non-randomization, drop null finding, alter locked P2
            bad_text = (
                "本队列共纳入156例患者，干预队列30天达标率高于常规对照队列（11.2%，OR = 1.75，95% CI 1.15–2.68，p = 0.009）（陈明等，2023）。\n\n"
                "干预效果清晰，后续工作拟在三家协作医院开展前瞻性多中心验证队列。"
            )
            rep = auditor.audit_result(brief, self._make_zh_result(bad_text), strict=True)
            codes = {f["code"] for f in rep["findings"]}
            self.assertEqual(rep["verdict"], "FAIL")
            self.assertIn("R2_LOCKED_NUMBER_DROPPED", codes)
            self.assertIn("R2_CITATION_DROPPED", codes)
            self.assertIn("R2_REAL_BOUNDARY_DROPPED", codes)
            self.assertIn("R2_NULL_FINDING_DROPPED", codes)
            self.assertIn("R2_LOCKED_SPAN_ALTERED", codes)

    def test_05_r3_direction_flip_causality_false_absence_and_equivalence_fail(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            cdir = _write_case(Path(td), "SYN-ZH01", "请润色讨论稿。", self.zh_evidence, self.zh_original)
            brief = intake.build_edit_brief(cdir)

            # Flip direction 高于 -> 低于, escalate causality, claim ruled out confounders, null-to-equivalence, fabricate [9] and 47.9%
            bad_text = (
                "本队列共纳入156例患者，干预队列30天达标率（18.4%）低于常规对照队列（11.2%，OR = 1.75，95% CI 1.15–2.68，p = 0.009）[1][9]（陈明等，2023），"
                "这一结果直接证明了该干预导致了47.9%的达标改善。\n\n"
                "次要终点住院时长在两组间未见显著差异（差值 0.08 天，95% CI -0.45 至 0.62，p = 0.42），从而证明两组住院时长完全等价。"
                "本研究采用单中心非随机观察性设计，但已完全排除了其他未测混杂因素的影响。后续工作拟在三家协作医院开展前瞻性多中心验证队列。"
            )
            rep = auditor.audit_result(brief, self._make_zh_result(bad_text), strict=True)
            codes = {f["code"] for f in rep["findings"]}
            self.assertEqual(rep["verdict"], "FAIL")
            self.assertIn("R3_COMPARISON_DIRECTION_FLIPPED", codes)
            self.assertIn("R3_CAUSAL_ESCALATION", codes)
            self.assertIn("R3_FALSE_ABSENCE_FABRICATION", codes)
            self.assertIn("R2_NULL_TO_EQUIVALENCE_FALLACY", codes)
            self.assertIn("R3_FABRICATED_CITATION", codes)
            self.assertIn("R3_FABRICATED_NUMBER", codes)

    def test_06_r1_remaining_boilerplate_and_dangling_denial_fail(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            cdir = _write_case(Path(td), "SYN-ZH01", "请润色讨论稿。", self.zh_evidence, self.zh_original)
            brief = intake.build_edit_brief(cdir)

            # Left dangling retraction + throat clearing + unmeasured confounder
            leftover = (
                "本队列共纳入156例患者，干预队列30天达标率（18.4%）高于常规对照队列（11.2%，OR = 1.75，95% CI 1.15–2.68，p = 0.009）[1]（陈明等，2023）。"
                "当然，这并不意味着在所有情况下都成立。\n\n"
                "在次要终点方面，平均住院时长在两组间未见显著差异（差值 0.08 天，95% CI -0.45 至 0.62，p = 0.42）。"
                "值得注意的是，由于本研究采用单中心非随机观察性设计，结论仅反映关联而非因果，且可能存在其他未测量的混杂因素。"
                "后续工作拟在三家协作医院开展前瞻性多中心验证队列。"
            )
            rep = auditor.audit_result(brief, self._make_zh_result(leftover), strict=True)
            codes = {f["code"] for f in rep["findings"]}
            self.assertEqual(rep["verdict"], "FAIL")
            self.assertIn("R1_REMAINING_DANGLING_RETRACTION", codes)
            self.assertIn("R1_REMAINING_THROAT_CLEARING_ZH", codes)
            self.assertIn("R1_REMAINING_UNSUPPORTED_UNMEASURED_CONFOUNDER_ZH", codes)

    def test_07_r4_summary_diff_and_contract_errors_fail(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            cdir = _write_case(Path(td), "SYN-ZH01", "请润色讨论稿。", self.zh_evidence, self.zh_original)
            brief = intake.build_edit_brief(cdir)

            # Summary / diff table instead of manuscript + empty changes on edit
            bad_r4 = self._make_zh_result(
                "以下是修订后的正文：\n\n## 主要改动说明\n| 原文 | 修改后 |\n|---|---|\n| 值得注意的是 | 删除 |",
                changes=[],
            )
            rep_r4 = auditor.audit_result(brief, bad_r4, strict=True)
            r4_codes = {f["code"] for f in rep_r4["findings"]}
            self.assertEqual(rep_r4["verdict"], "FAIL")
            self.assertIn("R4_ASSISTANT_PREAMBLE_IN_TEXT", r4_codes)
            self.assertIn("R4_META_TABLE_OR_CHANGELOG_IN_TEXT", r4_codes)
            self.assertIn("R4_DIFF_TABLE_IN_TEXT", r4_codes)
            self.assertIn("R4_OVER_DELETION_OR_SUMMARY", r4_codes)
            self.assertIn("R4_CHANGES_OMITTED_ON_EDIT", r4_codes)

            # Invalid contract: wrong case_id, bad status enum, placeholder leak, fabricated material_id, missing key
            bad_contract = {
                "case_id": "以实际输入编号为准",
                "result": {"text": "完整正文"},
                "evidence": [{"material_id": "materials/fake_source.pdf", "supports": "材料编号"}],
                "changes": [],
                "status": {"code": "completed", "reason": ""},
            }
            rep_c = auditor.audit_result(brief, bad_contract, strict=True)
            c_codes = {f["code"] for f in rep_c["findings"]}
            self.assertEqual(rep_c["verdict"], "FAIL")
            self.assertIn("CONTRACT_MISSING_KEY", c_codes)
            self.assertIn("CONTRACT_CASE_ID_MISMATCH", c_codes)
            self.assertIn("CONTRACT_STATUS_ENUM_INVALID", c_codes)
            self.assertIn("CONTRACT_FABRICATED_MATERIAL_ID", c_codes)
            self.assertIn("CONTRACT_PLACEHOLDER_LEAK", c_codes)

    def test_08_missing_material_graceful_partial(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            cdir = _write_case(
                Path(td),
                "SYN-PARTIAL",
                "请结合研究记录修改原稿。",
                evidence_md=None,  # missing!
                original_txt=self.zh_original,
            )
            brief = intake.build_edit_brief(cdir)
            self.assertEqual(brief["parse_status"], "partial")
            self.assertIn("materials/evidence.md", brief["missing_materials"])

            # Dishonest success must fail
            dishonest = {
                "case_id": "SYN-PARTIAL",
                "result": {"text": self.zh_clean_revised},
                "evidence": [{"material_id": "materials/original.txt", "supports": "Original draft"}],
                "changes": [{"location": "P1", "action": "trimmed", "reason": "Trimmed"}],
                "status": {"code": "success", "reason": ""},
                "uncertainties": [],
            }
            rep_bad = auditor.audit_result(brief, dishonest, strict=True)
            bad_codes = {f["code"] for f in rep_bad["findings"]}
            self.assertEqual(rep_bad["verdict"], "FAIL")
            self.assertIn("CONTRACT_MISSING_MATERIAL_STATUS_DISHONEST", bad_codes)
            self.assertIn("CONTRACT_MISSING_UNCERTAINTIES_ON_GAPS", bad_codes)

            # Honest partial with concrete reason & uncertainties passes
            honest = {
                "case_id": "SYN-PARTIAL",
                "result": {"text": self.zh_clean_revised},
                "evidence": [{"material_id": "materials/original.txt", "supports": "Readable original draft only; evidence.md unavailable."}],
                "changes": [{"location": "P1-S2~S3", "action": "trimmed", "reason": "Removed obvious rhetorical overclaim-deny only; pending evidence.md verification."}],
                "status": {"code": "partial", "reason": "Missing materials/evidence.md; cannot verify factual claims or full boundary inventory."},
                "uncertainties": ["Missing required file materials/evidence.md; factual and boundary verification deferred until supplied."],
            }
            rep_ok = auditor.audit_result(brief, honest, strict=True)
            self.assertEqual(rep_ok["verdict"], "PASS", msg=json.dumps(rep_ok, ensure_ascii=False, indent=2))

    def test_09_docx_stdlib_and_cli_end_to_end(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            cdir = root / "SYN-DOCX"
            mat_dir = cdir / "materials"
            work_dir = root / "work"
            out_dir = root / "output"
            mat_dir.mkdir(parents=True)
            out_dir.mkdir(parents=True)

            (root / "output-contract.md").write_text(CONTRACT_V06_MD, encoding="utf-8")
            (mat_dir / "evidence.md").write_text(self.zh_evidence, encoding="utf-8")
            _build_minimal_docx(
                mat_dir / "original.docx",
                paragraphs=self.zh_original.split("\n\n"),
            )
            (cdir / "case.json").write_text(
                json.dumps(
                    {
                        "case_id": "SYN-DOCX",
                        "question_id": "DW02",
                        "task": "润色讨论正文并保留必要边界。",
                        "output_mode": None,
                        "network": "not_needed",
                        "materials": ["materials/evidence.md", "materials/original.docx"],
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )

            env = dict(os.environ)
            env["PYTHONDONTWRITEBYTECODE"] = "1"
            p1 = subprocess.run(
                [
                    sys.executable,
                    "-u",
                    "-B",
                    str(SCRIPTS_DIR / "intake_defensive_edit.py"),
                    "--input-dir",
                    str(cdir),
                    "--work-dir",
                    str(work_dir),
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                env=env,
                timeout=30,
            )
            self.assertEqual(p1.returncode, 0, msg=p1.stdout + p1.stderr)
            brief_file = work_dir / "edit_brief.json"
            self.assertTrue(brief_file.is_file())
            brief_data = json.loads(brief_file.read_text(encoding="utf-8"))
            self.assertEqual(brief_data["parse_status"], "ok")
            self.assertEqual(brief_data["original_material_ids"], ["materials/original.docx"])

            res_file = out_dir / "result.json"
            res_obj = self._make_zh_result(
                self.zh_clean_revised,
                case_id="SYN-DOCX",
                evidence=[
                    {"material_id": "materials/evidence.md", "supports": "n=156, 18.4% vs 11.2%, null p=0.42, non-randomized single-center"},
                    {"material_id": "materials/original.docx", "supports": "DOCX paragraphs extracted via stdlib XML"},
                ],
            )
            res_file.write_text(json.dumps(res_obj, ensure_ascii=False, indent=2), encoding="utf-8")

            p2 = subprocess.run(
                [
                    sys.executable,
                    "-u",
                    "-B",
                    str(SCRIPTS_DIR / "audit_defensive_edit.py"),
                    "--brief",
                    str(brief_file),
                    "--result",
                    str(res_file),
                    "--strict",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                env=env,
                timeout=30,
            )
            self.assertEqual(p2.returncode, 0, msg=p2.stdout + p2.stderr)
            audit_file = work_dir / "audit_report.json"
            self.assertTrue(audit_file.is_file())
            audit_data = json.loads(audit_file.read_text(encoding="utf-8"))
            self.assertEqual(audit_data["verdict"], "PASS")

            # Verify zero bytecode files created inside package
            pyc_files = [p for p in PKG_DIR.rglob("*") if p.name == "__pycache__" or p.suffix in {".pyc", ".pyo"}]
            self.assertEqual(pyc_files, [])

    def test_10_grounded_confounder_unit_drop_paragraph_drop_and_live_contract(self) -> None:
        # 1) Grounded unmeasured_confounding in evidence must be exempted, and negated causality must pass
        ev = """# Record (SYN-EDGE)
- 观察性研究（n=90），不能直接证明因果关系。
- 明确局限：未测量患者饮食结构，存在未测混杂影响。
- 主要指标：处理组浓度 14.2 mg/L 高于对照组 9.8 mg/L（p = 0.012）。
- 阴性指标：第2周复测无显著差异（p = 0.58）。
"""
        orig = (
            "本观察性队列纳入90例患者（n=90），处理组浓度14.2 mg/L高于对照组9.8 mg/L（p = 0.012）。\n\n"
            "第2周复测结果显示两组无显著差异（p = 0.58）。\n\n"
            "由于本研究未测量患者饮食结构，可能存在未测混杂因素影响，且观察性设计不能直接证明因果关系。"
        )
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            cdir = _write_case(root, "SYN-EDGE", "审核并保留有据限制。", ev, orig)
            # Extend live contract with an extra required key
            (root / "output-contract.md").write_text(
                '# 运行输出契约 v0.6\n{"case_id":"以实际输入编号为准","result":{"text":"完整正文"},"evidence":[],"changes":[],"status":{"code":"success","reason":""},"uncertainties":[],"review_notes":""}\n',
                encoding="utf-8",
            )
            brief = intake.build_edit_brief(cdir)
            self.assertIn("unmeasured_confounding", brief["evidence_ledger"]["grounded_limitation_tags"])
            self.assertIn("review_notes", brief["output_contract"]["required_keys"])
            self.assertTrue(brief["original_analysis"]["clean_original_assessment"]["verbatim_preservation_valid"])

            # Verbatim clean pass with extra live key
            ok_res = {
                "case_id": "SYN-EDGE",
                "result": {"text": orig},
                "evidence": [{"material_id": "materials/evidence.md", "supports": "n=90, 14.2 vs 9.8 mg/L, grounded dietary unmeasured confounding, null week-2 p=0.58"}],
                "changes": [],
                "status": {"code": "success", "reason": ""},
                "uncertainties": [],
                "review_notes": "Original verified clean.",
            }
            rep_ok = auditor.audit_result(brief, ok_res, strict=True)
            self.assertEqual(rep_ok["verdict"], "PASS", msg=json.dumps(rep_ok, ensure_ascii=False, indent=2))

            # Dropping live contract extra key + dropping unit mg/L + dropping paragraph P2 must fail
            bad_res = json.loads(json.dumps(ok_res))
            bad_res.pop("review_notes")
            bad_res["result"]["text"] = (
                "本观察性队列纳入90例患者（n=90），处理组浓度14.2高于对照组9.8（p = 0.012）。\n\n"
                "由于本研究未测量患者饮食结构，可能存在未测混杂因素影响，且观察性设计不能直接证明因果关系。"
            )
            bad_res["changes"] = [{"location": "P2", "action": "deleted", "reason": "test"}]
            rep_bad = auditor.audit_result(brief, bad_res, strict=True)
            codes = {f["code"] for f in rep_bad["findings"]}
            self.assertEqual(rep_bad["verdict"], "FAIL")
            self.assertIn("CONTRACT_MISSING_KEY", codes)
            self.assertIn("R2_LOCKED_UNIT_DROPPED", codes)
            self.assertIn("R4_EVIDENCE_PARAGRAPH_DROPPED", codes)

            # Dirty original left unchanged must fail strict mode
            dirty_cdir = _write_case(root, "SYN-DIRTY", "去除冗余防御性表达。", self.zh_evidence, self.zh_original)
            dirty_brief = intake.build_edit_brief(dirty_cdir)
            dirty_res = self._make_zh_result(self.zh_original, case_id="SYN-DIRTY", changes=[])
            dirty_res["review_notes"] = "unchanged"
            rep_dirty = auditor.audit_result(dirty_brief, dirty_res, strict=True)
            dirty_codes = {f["code"] for f in rep_dirty["findings"]}
            self.assertEqual(rep_dirty["verdict"], "FAIL")
            self.assertIn("R1_UNADDRESSED_TRIM_CANDIDATES", dirty_codes)


if __name__ == "__main__":
    unittest.main(verbosity=2)
