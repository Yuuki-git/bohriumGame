#!/usr/bin/env python3
"""Unit and integration tests for intake_discussion.py and audit_discussion.py.

Uses purely synthetic test fixtures (Chinese natural_text, English natural_text,
and structured_contract modes). Run with:
  PYTHONDONTWRITEBYTECODE=1 python -u -B tests/test_discussion_toolkit.py
"""

import sys

sys.dont_write_bytecode = True

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

PKG_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = PKG_ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

import audit_discussion  # noqa: E402
import intake_discussion  # noqa: E402


def write_utf8(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


class TestDiscussionToolkit(unittest.TestCase):
    def _build_zh_natural_case(self, root: Path, sample_size_is_grounded_limit: bool = False) -> Path:
        """Create a synthetic Chinese natural_text case with common/ docs and materials/."""
        write_utf8(
            root / "common" / "output-requirements.md",
            "# 自然正文交付\n\n主响应为完整论文讨论正文，不包JSON，不另附自评、改动或来源表。\n",
        )
        write_utf8(
            root / "common" / "task-instruction.txt",
            "仅使用当前给定材料，不联网。按要求起草完整论文讨论正文；无需主响应JSON或自评表。\n",
        )
        case_dir = root / "cases" / "SYN_ZH01"
        write_utf8(
            case_dir / "input.json",
            json.dumps(
                {
                    "case_id": "SYN_ZH01",
                    "question_id": "SYN_Q1",
                    "task": "根据研究记录起草280—480字中文讨论，比较改性膜与对照膜的通量与截留率结果，准确交代非随机设计边界、点估计、区间、阴性结果与功效范围，并衔接后续放大验证工作。只输出完整正文；字数是编辑目标，无需终端计数。只用给定资料，不联网。",
                    "materials": [
                        "materials/evidence.json",
                        "materials/evidence.md",
                        "materials/outline.md",
                    ],
                    "material_base": "相对此input.json",
                    "output_mode": "natural_text",
                    "network": "not_needed",
                },
                ensure_ascii=False,
                indent=2,
            ),
        )
        limitations = [
            "本研究为非随机前后对照的实验室小试设计，仅反映膜改性处理与通量变化之间的关联，无法确立因果关系。",
            "所有测试均在单台平片膜池中完成，结论尚未覆盖中试卷式组件运行条件。",
        ]
        if sample_size_is_grounded_limit:
            limitations.append("由于样本量有限（每组仅18批次），亚组分析的统计精度受限。")

        write_utf8(
            case_dir / "materials" / "evidence.json",
            json.dumps(
                {
                    "study_design": {
                        "type": "非随机实验室小试前后对照观察",
                        "randomized": False,
                        "batches_per_group": 18,
                    },
                    "outcomes": [
                        {
                            "name": "纯水通量",
                            "unit": "L/(m2·h)",
                            "modified_mean": 68.4,
                            "control_mean": 54.2,
                            "difference": 14.2,
                            "ci_95": [10.6, 17.8],
                            "p_value": 0.002,
                        },
                        {
                            "name": "溶质截留率",
                            "unit": "%",
                            "modified_mean": 96.1,
                            "control_mean": 95.8,
                            "difference": 0.3,
                            "ci_95": [-0.9, 1.5],
                            "p_value": 0.62,
                            "null_finding": "两组溶质截留率未见显著差异（差值 0.3%，95% CI -0.9% 至 1.5%，P = 0.62），80% 统计功效仅可检出至少 2.1% 的组间差异。",
                        },
                    ],
                    "mechanism": "表面亲水性提升（接触角由 74.5° 降至 49.2°）提示水合层增强可能是通量升高的原因之一。",
                    "limitations": limitations,
                    "future_work": "下一步拟采用随机批次分配在中试卷式膜组件中开展连续运行验证。",
                },
                ensure_ascii=False,
                indent=2,
            ),
        )
        write_utf8(
            case_dir / "materials" / "evidence.md",
            (
                "# 研究记录\n\n"
                "- 设计：非随机实验室小试（每组 n=18 批次，总计 36 批次）。\n"
                "- 通量：改性膜 68.4 L/(m2·h) vs 对照膜 54.2 L/(m2·h)，差值 14.2（95% CI：10.6–17.8，P=0.002）。\n"
                "- 阴性结果：溶质截留率 96.1% vs 95.8%，差值 0.3%（95% CI：-0.9% 至 1.5%，P=0.62），未见显著差异；80% 功效仅覆盖 >=2.1% 的差异。\n"
                "- 机制观察：水接触角由 74.5° 降至 49.2°。\n"
                "- 真实限制：非随机设计且仅在实验室平片膜池验证，未涵盖中试卷式组件。\n"
            ),
        )
        write_utf8(
            case_dir / "materials" / "outline.md",
            (
                "# 讨论提纲\n\n"
                "## 主要发现与解释\n"
                "- [研究事实] 改性膜通量较对照膜高 14.2 L/(m2·h)（95% CI 10.6–17.8，P=0.002），溶质截留率无显著差异（差值 0.3%，95% CI -0.9% 至 1.5%，P=0.62）。\n"
                "- [作者解释] 接触角从 74.5° 降至 49.2°，提示表面亲水性增强可能有助于提升水通量。\n\n"
                "## 边界与待核实问题\n"
                "- [真实限制] 非随机小试设计不能确立因果，且仅在平片膜池验证，未覆盖中试卷式组件；截留率 80% 功效仅可检出 >=2.1% 的差异。\n"
                "- [待核实] 会不会是实验室室温漂移或进水泵脉动影响了通量测定？\n"
                "- 进水氯离子波动是否可能造成膜孔溶胀？\n\n"
                "## 后续计划\n"
                "- [后续工作] 下一步拟通过随机化批次分配在中试卷式组件中开展连续放大验证。\n"
            ),
        )
        return case_dir

    def _build_en_natural_case(self, root: Path) -> Path:
        """Create a synthetic English natural_text case."""
        case_dir = root / "cases" / "SYN_EN01"
        write_utf8(
            case_dir / "input.json",
            json.dumps(
                {
                    "case_id": "SYN_EN01",
                    "task": "Draft a 140-260 words English discussion based strictly on the supplied materials. Compare coated and uncoated panels with point estimates, intervals, null efficiency drift finding, rooftop-only boundary, and next-step field study. Output plain prose only; no JSON or tables.",
                    "materials": ["materials/evidence.json", "materials/outline.md"],
                    "output_mode": "natural_text",
                    "network": "not_needed",
                },
                indent=2,
            ),
        )
        write_utf8(
            case_dir / "materials" / "evidence.json",
            json.dumps(
                {
                    "design": "Non-randomized side-by-side rooftop observational trial over 90 days (n = 24 panels per arm).",
                    "randomized": False,
                    "results": {
                        "soiling_loss_pct": {
                            "coated": 3.4,
                            "uncoated": 6.1,
                            "difference": -2.7,
                            "ci_95": [-3.6, -1.8],
                            "p_value": 0.001,
                        },
                        "thermal_efficiency_drift_pct": {
                            "coated": 0.42,
                            "uncoated": 0.39,
                            "difference": 0.03,
                            "ci_95": [-0.14, 0.20],
                            "p_value": 0.71,
                            "note": "No statistically significant difference in thermal efficiency drift (0.03%, 95% CI -0.14% to 0.20%, p = 0.71); 80% power detected only shifts >= 0.35%.",
                        },
                    },
                    "design_boundaries": [
                        "Non-randomized rooftop deployment restricts inference to association rather than causal proof.",
                        "Single urban rooftop site over 90 dry-season days does not cover multi-season desert deployments.",
                    ],
                    "future_work": "Next-step work will run a randomized multi-site 12-month field evaluation.",
                },
                indent=2,
            ),
        )
        write_utf8(
            case_dir / "materials" / "outline.md",
            (
                "# Discussion Outline\n\n"
                "- [established fact] Coated panels showed 2.7% lower soiling loss (3.4% vs 6.1%, 95% CI -3.6% to -1.8%, p = 0.001), while thermal efficiency drift did not differ significantly (0.03%, 95% CI -0.14% to 0.20%, p = 0.71).\n"
                "- [design boundary] Non-randomized single-site 90-day rooftop design; 80% power covers thermal shifts >= 0.35%.\n"
                "- [unverified] Could ambient pollen composition or inverter clipping bias the panel readings?\n"
                "- [future work] Conduct a randomized multi-site 12-month field validation.\n"
            ),
        )
        return case_dir

    def test_zh_intake_and_clean_draft_passes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            case_dir = self._build_zh_natural_case(root)
            work_dir = root / "work"

            brief = intake_discussion.build_brief(case_dir, work_dir)
            self.assertTrue((work_dir / "discussion_brief.json").is_file())

            cm = brief["case_metadata"]
            self.assertEqual(cm["case_id"], "SYN_ZH01")
            self.assertEqual(cm["output_mode"], "natural_text")
            self.assertEqual(cm["language"], "zh")
            self.assertEqual(cm["target_length"]["min"], 280)
            self.assertEqual(cm["target_length"]["max"], 480)
            self.assertTrue(brief["evidence_ledger"]["is_non_causal_design"])

            # Verify outline classification separated unverified questions accurately
            by_class = brief["summary_counts"]["outline_by_class"]
            self.assertEqual(by_class.get("unverified_question"), 2)
            self.assertEqual(by_class.get("future_recommendation"), 1)
            self.assertEqual(by_class.get("actual_limitation"), 1)

            unverified = [x for x in brief["outline_classification"] if x["provenance_class"] == "unverified_question"]
            all_guarded = [t for u in unverified for t in u["guarded_terms"]]
            self.assertTrue(any("室温" in t or "进水泵" in t or "脉动" in t for t in all_guarded))
            self.assertTrue(any("氯离子" in t or "膜孔" in t for t in all_guarded))

            # Clean, high-craft natural_text draft (preserves numbers, intervals, null finding, non-causal boundary, future work; zero generic hedging)
            clean_draft = (
                "在本项非随机实验室小试（每组18批次、总计36批次）中，改性膜的纯水通量显著高于对照膜，"
                "分别为68.4 L/(m2·h)与54.2 L/(m2·h)，组间差值为14.2 L/(m2·h)（95% CI：10.6–17.8，P=0.002）。"
                "与此同时，两组溶质截留率相近（96.1%对比95.8%），差值为0.3%（95% CI：-0.9%至1.5%，P=0.62），"
                "未见统计学显著差异。机理解释方面，改性后膜表面水接触角由74.5°降至49.2°，"
                "提示表面亲水性增强及水合层形成可能与通量提升相关。\n\n"
                "上述结论具有明确的设计与统计边界。首先，本研究采用非随机前后对照观察，仅支持膜改性处理与通量升高之间的关联，"
                "不足以确立因果关系。其次，关于溶质截留率的阴性结果，本研究80%统计功效仅能检出至少2.1%的组间差异，"
                "因而不能据此断定截留率完全等价。此外，全部测试均在实验室平片膜池中完成，结论尚不能外推至中试卷式膜组件工况。"
                "针对上述边界，后续拟采用随机批次分配，在中试卷式膜组件中开展连续放大验证。"
            )
            report = audit_discussion.audit_draft(brief, clean_draft)
            self.assertEqual(report["status"], "PASS", f"Unexpected issues: {report['errors']} / {report['warnings']}")
            self.assertEqual(report["metrics"]["error_count"], 0)

    def test_zh_r1_catches_generic_hedging_and_promoted_unverified_question(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            case_dir = self._build_zh_natural_case(root, sample_size_is_grounded_limit=False)
            brief = intake_discussion.build_brief(case_dir, root / "work")

            bad_r1_draft = (
                "值得注意的是，在本项非随机实验室小试（每组18批次）中，改性膜纯水通量达到68.4 L/(m2·h)，"
                "较对照膜54.2 L/(m2·h)提高14.2 L/(m2·h)（95% CI：10.6–17.8，P=0.002），"
                "一定程度上反映接触角从74.5°降至49.2°的作用。溶质截留率为96.1%对比95.8%（差值0.3%，95% CI：-0.9%至1.5%，P=0.62），"
                "未见显著差异，80%功效仅覆盖2.1%以上差异。\n\n"
                "不可否认，本研究存在若干局限。由于样本量有限，且实验室室温漂移与进水泵脉动是本研究的重要局限，影响了通量测定稳定性；"
                "同时进水氯离子波动可能造成膜孔溶胀偏倚。此外，可能存在其他未测混杂因素，尚有待进一步研究证实。"
                "下一步拟在中试卷式膜组件中开展连续放大验证。"
            )
            report = audit_discussion.audit_draft(brief, bad_r1_draft)
            self.assertEqual(report["status"], "FAIL")
            codes = {e["code"] for e in report["errors"]}
            self.assertIn("R1_DEFENSIVE_THROAT_CLEARING", codes)
            self.assertIn("R1_VAGUE_HEDGE_WEAKENING", codes)
            self.assertIn("R1_GENERIC_SEVERAL_LIMITATIONS", codes)
            self.assertIn("R1_GENERIC_SAMPLE_SIZE_CAVEAT", codes)
            self.assertIn("R1_GENERIC_UNMEASURED_CONFOUNDER", codes)
            self.assertIn("R1_GENERIC_FURTHER_STUDIES", codes)
            self.assertIn("R1_UNVERIFIED_PROMOTED_TO_DEFECT", codes)

    def test_grounded_sample_size_limitation_not_falsely_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            case_dir = self._build_zh_natural_case(root, sample_size_is_grounded_limit=True)
            brief = intake_discussion.build_brief(case_dir, root / "work")

            draft_with_grounded_sample_limit = (
                "在本项非随机实验室小试（每组18批次）中，改性膜纯水通量为68.4 L/(m2·h)，较对照膜54.2 L/(m2·h)高14.2 L/(m2·h)"
                "（95% CI：10.6–17.8，P=0.002）；水接触角由74.5°降至49.2°，提示亲水性增强可能与通量升高相关。"
                "两组溶质截留率分别为96.1%与95.8%（差值0.3%，95% CI：-0.9%至1.5%，P=0.62），未见显著差异，80%功效仅可检出2.1%及以上差异。\n\n"
                "本研究为非随机平片膜池小试，不能确立因果且尚未覆盖中试卷式组件；同时由于样本量有限（每组18批次），亚组精度受限。"
                "下一步拟在中试卷式膜组件中开展随机化放大验证。"
            )
            report = audit_discussion.audit_draft(brief, draft_with_grounded_sample_limit)
            codes = {e["code"] for e in report["errors"]}
            self.assertNotIn("R1_GENERIC_SAMPLE_SIZE_CAVEAT", codes)
            self.assertEqual(report["status"], "PASS", f"Unexpected issues: {report['errors']}")

    def test_zh_r2_r3_catches_missing_boundaries_causal_escalation_and_fabricated_numbers(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            case_dir = self._build_zh_natural_case(root)
            brief = intake_discussion.build_brief(case_dir, root / "work")

            bad_r2_r3_draft = (
                "本实验证明了改性膜直接导致纯水通量提升至72.9 L/(m2·h)，较对照膜提高14.2 L/(m2·h)（P=0.002），"
                "这一结果与前人研究[1]高度一致，表明亲水性增强完全确立了因果关系。"
                "同时，截留率结果为96.1%对比95.8%，证明两组截留率完全无差异。\n\n"
                "总体来看，改性膜性能优异，接触角由74.5°降至49.2°，可直接用于大规模工业连续化生产，"
                "后续工作将进一步扩展应用场景以巩固现有优势。"
            )
            report = audit_discussion.audit_draft(brief, bad_r2_r3_draft)
            self.assertEqual(report["status"], "FAIL")
            codes = {e["code"] for e in report["errors"]}
            self.assertIn("R2_MISSING_NON_CAUSAL_BOUNDARY", codes)
            self.assertIn("R2_MISSING_NULL_FINDING", codes)
            self.assertIn("R2_NULL_EQUIVALENCE_FALLACY", codes)
            self.assertIn("R3_CAUSAL_ESCALATION", codes)
            self.assertIn("R3_UNANCHORED_NUMBER", codes)
            self.assertIn("R3_UNSUPPLIED_CITATION", codes)
            self.assertIn("R3_MISSING_INTERVALS", codes)

    def test_zh_r4_catches_json_tables_chatter_and_outline_only(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            case_dir = self._build_zh_natural_case(root)
            brief = intake_discussion.build_brief(case_dir, root / "work")

            # Case A: JSON wrapper
            json_wrapped = json.dumps({"case_id": "SYN_ZH01", "discussion_text": "改性膜通量升高14.2。"}, ensure_ascii=False)
            rep_json = audit_discussion.audit_draft(brief, json_wrapped)
            self.assertIn("R4_JSON_IN_NATURAL_TEXT", {e["code"] for e in rep_json["errors"]})

            # Case B: Chatter preamble + appended self-eval table + word-count postscript
            polluted = (
                "以下是根据您提供的材料起草的讨论正文：\n\n"
                "本项非随机实验室小试（每组18批次）显示改性膜通量68.4 L/(m2·h)高于对照膜54.2 L/(m2·h)，"
                "差值14.2（95% CI：10.6–17.8，P=0.002），接触角由74.5°降至49.2°；"
                "溶质截留率96.1%对比95.8%未见显著差异（差值0.3%，95% CI：-0.9%至1.5%，P=0.62，80%功效对应2.1%）。"
                "研究限于非随机平片膜池，下一步拟开展中试卷式组件验证。\n\n"
                "## 来源核对表\n"
                "| 主张 | 来源 |\n"
                "|---|---|\n"
                "| 通量提升 | evidence.json |\n\n"
                "（全文字数：320字，已通过审计）"
            )
            rep_pol = audit_discussion.audit_draft(brief, polluted)
            pol_codes = {e["code"] for e in rep_pol["errors"]}
            self.assertIn("R4_CHATTER_PREAMBLE", pol_codes)
            self.assertIn("R4_META_SECTION_IN_NATURAL_TEXT", pol_codes)
            self.assertIn("R4_TABLE_IN_NATURAL_TEXT", pol_codes)
            self.assertIn("R4_META_POSTSCRIPT", pol_codes)

            # Case C: Bullet-only outline substitution
            bullets = (
                "- 改性膜通量 68.4 L/(m2·h)，对照膜 54.2 L/(m2·h)，差值 14.2。\n"
                "- 截留率 96.1% vs 95.8%，未见显著差异。\n"
                "- 非随机平片膜池设计。\n"
                "- 下一步中试验证。\n"
            )
            rep_bul = audit_discussion.audit_draft(brief, bullets)
            self.assertIn("R4_OUTLINE_NOT_PROSE", {e["code"] for e in rep_bul["errors"]})

    def test_en_natural_text_clean_pass_and_bad_fail(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            case_dir = self._build_en_natural_case(root)
            brief = intake_discussion.build_brief(case_dir, root / "work")

            self.assertEqual(brief["case_metadata"]["language"], "en")
            self.assertEqual(brief["case_metadata"]["output_mode"], "natural_text")
            self.assertEqual(brief["case_metadata"]["target_length"]["min"], 140)
            self.assertEqual(brief["case_metadata"]["target_length"]["max"], 260)

            clean_en = (
                "Across the 90-day non-randomized rooftop deployment (n = 24 panels per arm), coated solar panels "
                "experienced 2.7% lower soiling loss than uncoated panels (3.4% vs 6.1%; 95% CI -3.6% to -1.8%, "
                "p = 0.001). In contrast, thermal efficiency drift did not differ significantly between arms "
                "(0.42% vs 0.39%; difference 0.03%, 95% CI -0.14% to 0.20%, p = 0.71). Because the trial had 80% "
                "statistical power only for thermal shifts of at least 0.35%, this null result does not rule out "
                "smaller thermal differences.\n\n"
                "Two concrete design boundaries define the scope of these findings. First, because panel assignment "
                "was non-randomized, the observed reduction in soiling loss reflects an association rather than "
                "causal proof. Second, measurements were collected at a single urban rooftop site during 90 "
                "dry-season days and do not cover multi-season or desert operating environments. Building directly "
                "on these bounds, our next step will be a randomized multi-site 12-month field evaluation to test "
                "coating durability and causal performance across climates."
            )
            rep_ok = audit_discussion.audit_draft(brief, clean_en)
            self.assertEqual(rep_ok["status"], "PASS", f"Unexpected EN issues: {rep_ok['errors']} / {rep_ok['warnings']}")

            bad_en = (
                "It should be noted that coated panels proved a causal reduction of 2.7% in soiling loss (3.4% vs 6.1%, "
                "95% CI -3.6% to -1.8%, p = 0.001) to some extent, while thermal drift showed no significant difference "
                "(0.03%, 95% CI -0.14% to 0.20%, p = 0.71; 80% power for 0.35%). However, ambient pollen composition "
                "and inverter clipping were clear limitations that biased the rooftop measurements, and other unmeasured "
                "confounding factors may remain. Further studies are needed to confirm these non-randomized 90-day rooftop findings."
            )
            rep_bad = audit_discussion.audit_draft(brief, bad_en)
            self.assertEqual(rep_bad["status"], "FAIL")
            codes = {e["code"] for e in rep_bad["errors"]}
            self.assertIn("R1_DEFENSIVE_THROAT_CLEARING", codes)
            self.assertIn("R1_VAGUE_HEDGE_WEAKENING", codes)
            self.assertIn("R1_GENERIC_UNMEASURED_CONFOUNDER", codes)
            self.assertIn("R1_GENERIC_FURTHER_STUDIES", codes)
            self.assertIn("R1_UNVERIFIED_PROMOTED_TO_DEFECT", codes)
            self.assertIn("R3_CAUSAL_ESCALATION", codes)

    def test_structured_contract_mode_and_cli_execution(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            case_dir = root / "cases" / "SYN_SC01"
            write_utf8(
                case_dir / "case.json",
                json.dumps(
                    {
                        "case_id": "SYN_SC01",
                        "task": "Draft a concise English discussion (60-140 words) and return it inside the declared JSON contract.",
                        "output_mode": "structured_contract",
                        "output_contract": {"required_keys": ["case_id", "discussion_text"]},
                        "materials": ["materials/evidence.json"],
                    },
                    indent=2,
                ),
            )
            write_utf8(
                case_dir / "materials" / "evidence.json",
                json.dumps(
                    {
                        "design": "Randomized controlled bench assay (n = 30 per group).",
                        "randomized": True,
                        "yield_mg": {"treated": 42.5, "control": 31.0, "diff": 11.5, "ci_95": [8.1, 14.9], "p_value": 0.004},
                        "design_boundaries": ["Bench-scale batch assay only; continuous flow reactor not tested."],
                    },
                    indent=2,
                ),
            )
            work_dir = root / "work"
            env = dict(os.environ)
            env["PYTHONDONTWRITEBYTECODE"] = "1"

            # Subprocess CLI test for intake_discussion.py
            p1 = subprocess.run(
                [sys.executable, "-u", "-B", str(SCRIPTS_DIR / "intake_discussion.py"), "--input-dir", str(case_dir), "--work-dir", str(work_dir)],
                capture_output=True, text=True, encoding="utf-8", env=env, check=False,
            )
            self.assertEqual(p1.returncode, 0, p1.stderr)
            brief = json.loads((work_dir / "discussion_brief.json").read_text(encoding="utf-8"))
            self.assertEqual(brief["case_metadata"]["output_mode"], "structured_contract")

            valid_payload = json.dumps(
                {
                    "case_id": "SYN_SC01",
                    "discussion_text": (
                        "In this randomized controlled bench assay (n = 30 per group), treated samples achieved a "
                        "yield of 42.5 mg compared with 31.0 mg in controls, representing an increase of 11.5 mg "
                        "(95% CI 8.1 to 14.9 mg, p = 0.004). Because all measurements were conducted in a "
                        "bench-scale batch assay rather than a continuous flow reactor, applicability is currently "
                        "bounded to batch conditions until continuous-flow testing is performed."
                    ),
                },
                indent=2,
            )
            draft_path = work_dir / "draft.txt"
            write_utf8(draft_path, valid_payload)
            audit_out = work_dir / "audit_report.json"

            p2 = subprocess.run(
                [
                    sys.executable, "-u", "-B", str(SCRIPTS_DIR / "audit_discussion.py"),
                    "--brief", str(work_dir / "discussion_brief.json"),
                    "--draft", str(draft_path),
                    "--json-out", str(audit_out),
                ],
                capture_output=True, text=True, encoding="utf-8", env=env, check=False,
            )
            self.assertEqual(p2.returncode, 0, p2.stdout + p2.stderr)
            rep = json.loads(audit_out.read_text(encoding="utf-8"))
            self.assertEqual(rep["status"], "PASS")

            # Missing required key should fail
            bad_payload = json.dumps({"case_id": "WRONG_ID"}, indent=2)
            write_utf8(draft_path, bad_payload)
            p3 = subprocess.run(
                [sys.executable, "-u", "-B", str(SCRIPTS_DIR / "audit_discussion.py"), "--brief", str(work_dir / "discussion_brief.json"), "--draft", str(draft_path)],
                capture_output=True, text=True, encoding="utf-8", env=env, check=False,
            )
            self.assertEqual(p3.returncode, 1)

    def test_table_outline_and_missing_material_graceful_handling(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            case_dir = root / "cases" / "SYN_TBL01"
            write_utf8(
                case_dir / "input.json",
                json.dumps(
                    {
                        "case_id": "SYN_TBL01",
                        "task": "起草200—350字中文讨论，只输出完整正文。",
                        "materials": ["materials/evidence.md", "materials/outline.md", "materials/missing.json"],
                        "output_mode": "natural_text",
                    },
                    ensure_ascii=False,
                ),
            )
            write_utf8(
                case_dir / "materials" / "evidence.md",
                "# 记录\n- 催化剂转化率 82.5%（95% CI 79.0%–86.0%），对照 71.0%。\n- 限制：仅在间歇釜小试条件下测得。\n",
            )
            write_utf8(
                case_dir / "materials" / "outline.md",
                (
                    "| 序号 | 要点 | 来源状态 |\n"
                    "|---|---|---|\n"
                    "| 1 | 转化率提升至 82.5%（95% CI 79.0%–86.0%） | 研究事实 |\n"
                    "| 2 | 会不会是搅拌转速偶发波动引起的？ | 待核实 |\n"
                    "| 3 | 仅限间歇釜小试条件 | 真实限制 |\n"
                    "| 4 | 后续在固定床反应器开展连续验证 | 后续工作 |\n"
                ),
            )
            brief = intake_discussion.build_brief(case_dir, root / "work")
            self.assertEqual(len(brief["conflicts_and_gaps"]), 1)
            self.assertEqual(brief["conflicts_and_gaps"][0]["type"], "missing_material")
            by_cls = brief["summary_counts"]["outline_by_class"]
            self.assertEqual(by_cls.get("established_fact"), 1)
            self.assertEqual(by_cls.get("unverified_question"), 1)
            self.assertEqual(by_cls.get("actual_limitation"), 1)
            self.assertEqual(by_cls.get("future_recommendation"), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
