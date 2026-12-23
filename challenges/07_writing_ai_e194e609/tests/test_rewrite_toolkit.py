#!/usr/bin/env python3
"""Self-contained synthetic OOXML (.docx) test suite for inspect_docx_targets.py & audit_rewrite.py.

Run with:
  PYTHONDONTWRITEBYTECODE=1 python -u -B tests/test_rewrite_toolkit.py
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import copy
import hashlib
import json
import os
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Tuple

PKG_ROOT = Path(__file__).resolve().parent.parent
INSPECT_SCRIPT = PKG_ROOT / "scripts" / "inspect_docx_targets.py"
AUDIT_SCRIPT = PKG_ROOT / "scripts" / "audit_rewrite.py"

CONTENT_TYPES_XML = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
  <Override PartName="/word/comments.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.comments+xml"/>
</Types>
"""

ROOT_RELS_XML = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
</Relationships>
"""

DOC_RELS_XML = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/comments" Target="comments.xml"/>
</Relationships>
"""


def _xml_escape(text: str) -> str:
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def _w_run(text: str, highlight: str = "", shd_fill: str = "") -> str:
    rpr_parts: List[str] = []
    if highlight:
        rpr_parts.append(f'<w:highlight w:val="{highlight}"/>')
    if shd_fill:
        rpr_parts.append(f'<w:shd w:val="clear" w:color="auto" w:fill="{shd_fill}"/>')
    rpr = f"<w:rPr>{''.join(rpr_parts)}</w:rPr>" if rpr_parts else ""
    return f'<w:r>{rpr}<w:t xml:space="preserve">{_xml_escape(text)}</w:t></w:r>'


def _w_para(inner_xml: str, style: str = "") -> str:
    ppr = f'<w:pPr><w:pStyle w:val="{style}"/></w:pPr>' if style else ""
    return f"<w:p>{ppr}{inner_xml}</w:p>"


def _w_comment_ref(cid: str) -> str:
    return f'<w:r><w:commentReference w:id="{cid}"/></w:r>'


def _w_table(rows: List[List[Tuple[str, str]]]) -> str:
    """Build <w:tbl> where each cell is (cell_inner_xml, optional_cell_fill)."""
    tr_xml: List[str] = []
    for row in rows:
        tc_xml: List[str] = []
        for cell_inner, cell_fill in row:
            tcpr = f'<w:tcPr><w:shd w:val="clear" w:color="auto" w:fill="{cell_fill}"/></w:tcPr>' if cell_fill else ""
            tc_xml.append(f"<w:tc>{tcpr}{cell_inner}</w:tc>")
        tr_xml.append(f"<w:tr>{''.join(tc_xml)}</w:tr>")
    return f"<w:tbl>{''.join(tr_xml)}</w:tbl>"


def build_synthetic_docx(docx_path: Path) -> str:
    """Create a real synthetic OOXML .docx with body paragraphs, tables, highlights, and native comments."""
    comments_xml = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:comments xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:comment w:id="1" w:author="EditorA" w:date="2026-01-10T09:00:00Z" w:initials="EA">
    <w:p><w:r><w:t>E01 若原句已清楚交代路线和未开展状态，可原样保留并说明理由。</w:t></w:r></w:p>
  </w:comment>
  <w:comment w:id="2" w:author="EditorA" w:date="2026-01-10T09:05:00Z" w:initials="EA">
    <w:p><w:r><w:t>E02 删除套话，保留全部数值范围、10^-3阈值、引文[1, 2]及不显著结果。</w:t></w:r></w:p>
  </w:comment>
  <w:comment w:id="3" w:author="EditorB" w:date="2026-01-10T09:10:00Z" w:initials="EB">
    <w:p><w:r><w:t>E04 压缩空泛引导语，务必保留种子质量例外与 p &lt; .05。</w:t></w:r></w:p>
  </w:comment>
  <w:comment w:id="4" w:author="EditorB" w:date="2026-01-10T09:15:00Z" w:initials="EB">
    <w:p><w:r><w:t>E05 Tighten English phrasing; keep constructed example and self-report boundaries plus citations.</w:t></w:r></w:p>
  </w:comment>
  <w:comment w:id="5" w:author="EditorB" w:date="2026-01-10T09:20:00Z" w:initials="EB">
    <w:p><w:r><w:t>E07 Remove booster phrasing; keep correlational strength and [3-5].</w:t></w:r></w:p>
  </w:comment>
  <w:comment w:id="6" w:author="EditorA" w:date="2026-01-10T09:25:00Z" w:initials="EA">
    <w:p><w:r><w:t>E08 表格内段落去套话，保留 n=120 与 1,200 样本口径。</w:t></w:r></w:p>
  </w:comment>
</w:comments>
"""

    # Commission table at top of manuscript
    commission_table = _w_table(
        [
            [
                (_w_para(_w_run("编号")), "D9E1F2"),
                (_w_para(_w_run("编辑委托与锁定要求")), "D9E1F2"),
            ],
            [
                (_w_para(_w_run("E01")), ""),
                (_w_para(_w_run("概念阶段方案；若表述已清楚可原样保留并说明理由。")), ""),
            ],
            [
                (_w_para(_w_run("E02")), ""),
                (_w_para(_w_run("清理套话，保留 3.5–5.2 m、50%、10^-3、[1, 2] 和不显著结论。")), ""),
            ],
            [
                (_w_para(_w_run("E03")), ""),
                (_w_para(_w_run("避免把正相关拔高为因果，保留张三等（2020）归属。")), ""),
            ],
            [
                (_w_para(_w_run("E08")), ""),
                (_w_para(_w_run("表格说明去空话，保持 n = 120 和 1,200 数值。")), ""),
            ],
        ]
    )

    # Manuscript data table holding E08 inside a yellow-shaded cell
    manuscript_table = _w_table(
        [
            [
                (_w_para(_w_run("指标")), "F2F2F2"),
                (_w_para(_w_run("说明")), "F2F2F2"),
            ],
            [
                (_w_para(_w_run("样本规模")), ""),
                (
                    _w_para(
                        '<w:commentRangeStart w:id="6"/>'
                        + _w_run("[E08] ")
                        + _w_run("值得注意的是，在本研究框架下全方位凸显了样本设计的严谨性，")
                        + _w_run("拟纳入 n = 120 个试验站点并汇总 1,200 条待验证记录。")
                        + '<w:commentRangeEnd w:id="6"/>'
                        + _w_comment_ref("6")
                    ),
                    "FFFF00",
                ),
            ],
        ]
    )

    body_items = [
        _w_para(_w_run("编辑说明：本稿件包含 E01—E08 共八处圈定目标，未编号段落仅作只读上下文。"), style="Heading1"),
        commission_table,
        _w_para(_w_run("1. 概念方案与背景"), style="Heading1"),
        _w_para(_w_run("只读上文1：本节介绍检测框架的总体架构与阶段划分。")),
        _w_para(_w_run("只读上文2：后续试验将在原型机装配完成后分阶段推进。")),
        # E01: C01 E01 verbatim-retention eligible
        _w_para(
            '<w:commentRangeStart w:id="1"/>'
            + _w_run("【E01】")
            + _w_run("本阶段为概念方案，拟采用光学成像与声学传感协同路线，尚未开展现场试验，关键验收阈值 0.05 仍待冻结。", highlight="yellow")
            + '<w:commentRangeEnd w:id="1"/>'
            + _w_comment_ref("1")
        ),
        _w_para(_w_run("只读下文1：阶段一完成后再进入台架标定。")),
        _w_para(_w_run("只读下文2：以下给出关键指标的初步范围。")),
        # E02: w:highlight yellow + commentRangeStart/End + numbers + [1, 2] + negation
        _w_para(
            _w_run("[E02] ")
            + '<w:commentRangeStart w:id="2"/>'
            + _w_run("毫无疑问，值得注意的是，", highlight="yellow")
            + '<w:commentRangeEnd w:id="2"/>'
            + _w_comment_ref("2")
            + _w_run("拟定测量距离为 3.5–5.2 m，误报率目标低于 10^-3，采样覆盖率约 50% [1, 2]，但两组对照差异不显著。")
        ),
        _w_para(_w_run("只读上下文3：该测量口径与前期文献口径保持一致。")),
        # E03: w:shd yellow highlight + ZH citation + non-citation date (截至2023年) + correlation
        _w_para(
            _w_run("E03：")
            + _w_run("综上所述，这一机制充分赋能并深刻揭示了内在规律，", shd_fill="FFF2CC")
            + _w_run("叶面积与生长速率呈正相关，这与张三等（2020）的结论一致（截至2023年共汇总 18 组样地）。")
        ),
        _w_para(_w_run("只读上下文4：上述结果仅反映温带样地的观测趋势。")),
        # E04: NO literal "E04" in body text! Identified purely via attached native Word comment #3 + highlight
        _w_para(
            '<w:commentRangeStart w:id="3"/>'
            + _w_run("需要特别指出的是，从多维度视角来看，", highlight="yellow")
            + '<w:commentRangeEnd w:id="3"/>'
            + _w_comment_ref("3")
            + _w_run("多数性状随海拔升高而下降（p < .05），但种子质量是唯一例外。")
        ),
        _w_para(_w_run("2. English Discourse Section"), style="Heading1"),
        _w_para(_w_run("Read-only English context before E05.")),
        # E05: EN constructed example + self-report + author-year citations + percentage range
        _w_para(
            _w_run("[E05] ")
            + '<w:commentRangeStart w:id="4"/>'
            + _w_run("It is worth noting that this underscores the pivotal role of bilingual framing; ", highlight="yellow")
            + '<w:commentRangeEnd w:id="4"/>'
            + _w_comment_ref("4")
            + _w_run(
                "the constructed example illustrates how 15%–25% of self-reported turns shift languages "
                "(Smith et al., 2020; Lee & Park, 2021)."
            )
        ),
        _w_para(_w_run("Read-only English context between E05 and E06.")),
        # E06: EN proposed / to be validated + negative r + p < 10^-3 + narrative citation
        _w_para(
            _w_run("(E06) ")
            + _w_run("In a comprehensive and multifaceted manner, ", highlight="yellow")
            + _w_run(
                "this proposed protocol remains to be validated; Jones (2019) reported r = -0.45 (p < 10^-3) in prior work."
            )
        ),
        # E07: EN correlational + direction + bracket citation range [3-5]
        _w_para(
            _w_run("E07: ")
            + '<w:commentRangeStart w:id="5"/>'
            + _w_run("Remarkably, this transformative pattern highlights that ", highlight="yellow")
            + '<w:commentRangeEnd w:id="5"/>'
            + _w_comment_ref("5")
            + _w_run(
                "higher seminar density is associated with more frequent code-switching [3–5], which suggests a context-bound link."
            )
        ),
        _w_para(_w_run("Read-only English context before table.")),
        manuscript_table,
        _w_para(_w_run("Read-only closing paragraph.")),
    ]

    document_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body>{''.join(body_items)}</w:body>"
        "</w:document>"
    )

    docx_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(docx_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", CONTENT_TYPES_XML)
        zf.writestr("_rels/.rels", ROOT_RELS_XML)
        zf.writestr("word/_rels/document.xml.rels", DOC_RELS_XML)
        zf.writestr("word/document.xml", document_xml)
        zf.writestr("word/comments.xml", comments_xml)

    return hashlib.sha256(docx_path.read_bytes()).hexdigest()


def run_cli(script: Path, args: List[str]) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return subprocess.run(
        [sys.executable, "-u", "-B", str(script)] + args,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        timeout=60,
    )


def build_clean_result(manifest: Dict[str, Any]) -> Dict[str, Any]:
    """Build a contract-compliant, fidelity-preserving result covering E01..E08 (with C01 E01 verbatim retention)."""
    tmap = {t["target_id"]: t for t in manifest["targets"]}
    targets_out = [
        {
            "target_id": "E01",
            "anchor": tmap["E01"]["anchor"],
            "action": "retained",
            "replacement": tmap["E01"]["editable_text"],
            "fidelity_checklist": {
                "anchor": tmap["E01"]["anchor"],
                "action": "retained",
                "retention_reason": "原句已直接交代概念方案路线、未开展现场试验状态及待冻结阈值 0.05，符合 C01 E01 保留例外。",
                "original_issue": "经核查无明显 AI 套话或冗余，保留原句优于机械同义替换。",
                "preserved_facts": "概念方案、光学成像与声学传感协同路线、未开展现场试验、待冻结阈值 0.05。",
                "citation_check": "原文无引文，改写后无新增引文。",
                "claim_strength_check": "完整保留概念阶段与待冻结状态，未拔高为已完成研究。",
                "unresolved_items": [],
            },
        },
        {
            "target_id": "E02",
            "anchor": tmap["E02"]["anchor"],
            "action": "rewritten",
            "replacement": "拟定测量距离为 3.5-5.2 m，误报率目标低于 1e-3，采样覆盖率约 ５０％ [1, 2]；两组对照差异不显著。",
            "fidelity_checklist": {
                "anchor": tmap["E02"]["anchor"],
                "action": "rewritten",
                "original_issue": "句首存在“毫无疑问，值得注意的是”空泛引导套话。",
                "preserved_facts": "拟定测量距离 3.5-5.2 m、误报率目标 <1e-3 (10^-3)、覆盖率 50%、两组对照差异不显著。",
                "citation_check": "保留 [1, 2] 且仍附着于测量与覆盖率指标。",
                "claim_strength_check": "保留拟定目标状态及“不显著”否定边界。",
                "unresolved_items": [],
            },
        },
        {
            "target_id": "E03",
            "anchor": tmap["E03"]["anchor"],
            "action": "rewritten",
            "replacement": "叶面积与生长速率呈正相关，与张三等（2020）的结论一致（截至2023年共汇总 18 组样地）。",
            "fidelity_checklist": {
                "anchor": tmap["E03"]["anchor"],
                "action": "rewritten",
                "original_issue": "删除“综上所述，这一机制充分赋能并深刻揭示了内在规律”空话。",
                "preserved_facts": "叶面积与生长速率正相关、截至2023年汇总 18 组样地。",
                "citation_check": "保留张三等（2020）及原有归属关系。",
                "claim_strength_check": "保持正相关描述，未升级为因果断言。",
                "unresolved_items": [],
            },
        },
        {
            "target_id": "E04",
            "anchor": tmap["E04"]["anchor"],
            "action": "rewritten",
            "replacement": "多数性状随海拔升高而下降（p < 0.05），但种子质量是唯一例外。",
            "fidelity_checklist": {
                "anchor": tmap["E04"]["anchor"],
                "action": "rewritten",
                "original_issue": "去除“需要特别指出的是，从多维度视角来看”套话。",
                "preserved_facts": "多数性状随海拔下降、p < 0.05 (.05 等价)、种子质量例外。",
                "citation_check": "原文无引文。",
                "claim_strength_check": "保留趋势方向与唯一例外，未过度概括。",
                "unresolved_items": [],
            },
        },
        {
            "target_id": "E05",
            "anchor": tmap["E05"]["anchor"],
            "action": "rewritten",
            "replacement": (
                "This constructed example illustrates how 15–25% of self-reported turns shift languages, "
                "consistent with Smith et al. (2020) and Lee & Park (2021)."
            ),
            "fidelity_checklist": {
                "anchor": tmap["E05"]["anchor"],
                "action": "rewritten",
                "original_issue": "Removed generic signposting ('It is worth noting that this underscores the pivotal role').",
                "preserved_facts": "Constructed example status, 15-25% range, self-reported turns shifting languages.",
                "citation_check": "Preserved Smith et al. (2020) and Lee & Park (2021) attached to the same claim.",
                "claim_strength_check": "Preserved constructed example and self-report boundaries without turning into observed data.",
                "unresolved_items": [],
            },
        },
        {
            "target_id": "E06",
            "anchor": tmap["E06"]["anchor"],
            "action": "rewritten",
            "replacement": (
                "This proposed protocol remains to be validated; prior work by Jones (2019) reported r = -0.45 (p < 1e-3)."
            ),
            "fidelity_checklist": {
                "anchor": tmap["E06"]["anchor"],
                "action": "rewritten",
                "original_issue": "Removed filler phrase 'In a comprehensive and multifaceted manner'.",
                "preserved_facts": "Proposed protocol awaiting validation, r = -0.45, p < 1e-3 (10^-3).",
                "citation_check": "Preserved Jones (2019) attribution to the prior correlation result.",
                "claim_strength_check": "Preserved proposed/unvalidated status and negative correlation sign.",
                "unresolved_items": [],
            },
        },
        {
            "target_id": "E07",
            "anchor": tmap["E07"]["anchor"],
            "action": "rewritten",
            "replacement": (
                "Higher seminar density is associated with more frequent code-switching [3, 4, 5], "
                "suggesting a context-bound relationship."
            ),
            "fidelity_checklist": {
                "anchor": tmap["E07"]["anchor"],
                "action": "rewritten",
                "original_issue": "Removed booster framing ('Remarkably, this transformative pattern highlights that').",
                "preserved_facts": "Higher seminar density, more frequent code-switching, context-bound link.",
                "citation_check": "Preserved [3, 4, 5] equivalent to [3–5] on the same association claim.",
                "claim_strength_check": "Kept associative/hedged wording without escalating to causation.",
                "unresolved_items": [],
            },
        },
        {
            "target_id": "E08",
            "anchor": tmap["E08"]["anchor"],
            "action": "rewritten",
            "replacement": "研究拟纳入 n = 120 个试验站点，并汇总 1200 条待验证记录。",
            "fidelity_checklist": {
                "anchor": tmap["E08"]["anchor"],
                "action": "rewritten",
                "original_issue": "删去表格单元格中的“值得注意的是……全方位凸显了样本设计的严谨性”套话。",
                "preserved_facts": "拟纳入 n = 120 试验站点、1200 (1,200) 条待验证记录。",
                "citation_check": "原文无引文。",
                "claim_strength_check": "保持拟纳入与待验证状态。",
                "unresolved_items": [],
            },
        },
    ]

    return {
        "case_id": manifest["case_id"],
        "status": "completed",
        "result": {"targets": targets_out},
        "evidence": {
            "docx_path": manifest["docx_path"],
            "docx_sha256": manifest["docx_sha256"],
            "comments_inspected": [c["id"] for c in manifest["all_comments"]],
            "targets_inspected": manifest["discovered_target_ids"],
        },
        "uncertainties": [],
    }


class TestRewriteToolkit(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)
        self.input_dir = self.tmp_dir / "input"
        self.work_dir = self.tmp_dir / "work"
        self.output_dir = self.tmp_dir / "output"
        self.input_dir.mkdir()
        self.work_dir.mkdir()
        self.output_dir.mkdir()

        # Build common instructions & case input.json mirroring Harbor layout
        common_dir = self.input_dir / "common"
        common_dir.mkdir()
        (common_dir / "task-instruction.txt").write_text(
            "固定案例每篇为 E01—E08；固定 C01 的 E01 已清楚时可保留原句并说明理由。\n",
            encoding="utf-8",
        )
        (common_dir / "output-requirements.md").write_text(
            "统一外层字段：case_id、result、evidence、status、uncertainties。\n",
            encoding="utf-8",
        )

        case_dir = self.input_dir / "cases" / "C01"
        docx_path = case_dir / "materials" / "C01_synthetic.docx"
        docx_sha = build_synthetic_docx(docx_path)

        (case_dir / "input.json").write_text(
            json.dumps(
                {
                    "case_id": "C01",
                    "material": {
                        "filename": "C01_synthetic.docx",
                        "path": "materials/C01_synthetic.docx",
                        "sha256": docx_sha,
                        "format": "docx",
                    },
                    "common_task": "../../common/task-instruction.txt",
                    "common_output": "../../common/output-requirements.md",
                    "instruction": "读取 Word 正文、表格及原生批注。",
                    "case_specific_instruction": "E01 若原句已清楚，可保留并说明理由。",
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        self.case_dir = case_dir
        self.docx_sha = docx_sha

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _inspect(self, inp_dir: Path | None = None) -> Dict[str, Any]:
        proc = run_cli(
            INSPECT_SCRIPT,
            ["--input-dir", str(inp_dir or self.case_dir), "--work-dir", str(self.work_dir)],
        )
        self.assertEqual(proc.returncode, 0, msg=f"inspect failed:\n{proc.stdout}\n{proc.stderr}")
        manifest_path = self.work_dir / "targets_manifest.json"
        self.assertTrue(manifest_path.is_file())
        return json.loads(manifest_path.read_text(encoding="utf-8"))

    def _audit(self, result_doc: Dict[str, Any], strict: bool = True) -> Tuple[int, Dict[str, Any]]:
        res_p = self.output_dir / "result.json"
        res_p.write_text(json.dumps(result_doc, ensure_ascii=False, indent=2), encoding="utf-8")
        args = ["--manifest", str(self.work_dir / "targets_manifest.json"), "--result", str(res_p)]
        if strict:
            args.append("--strict")
        proc = run_cli(AUDIT_SCRIPT, args)
        report = json.loads(proc.stdout)
        return proc.returncode, report

    def test_01_inspect_extracts_body_tables_highlights_comments_and_tokens(self) -> None:
        manifest = self._inspect()
        self.assertEqual(manifest["case_id"], "C01")
        self.assertEqual(manifest["parse_status"], "ok")
        self.assertEqual(manifest["case_status"], "ready")
        self.assertTrue(manifest["sha256_match"])
        self.assertEqual(manifest["discovered_target_ids"], [f"E0{i}" for i in range(1, 9)])
        self.assertEqual(len(manifest["all_comments"]), 6)

        tmap = {t["target_id"]: t for t in manifest["targets"]}
        # E01: C01 retention eligible + yellow highlight + comment #1 + table commission note + 2 context paragraphs before/after
        self.assertTrue(tmap["E01"]["retention_eligible"])
        self.assertEqual(len(tmap["E01"]["highlighted_spans"]), 1)
        self.assertEqual(tmap["E01"]["highlighted_spans"][0]["color"], "yellow")
        self.assertEqual(len(tmap["E01"]["attached_comments"]), 1)
        self.assertEqual(tmap["E01"]["attached_comments"][0]["author"], "EditorA")
        self.assertTrue(len(tmap["E01"]["related_table_instructions"]) >= 1)
        self.assertEqual(len(tmap["E01"]["context_before"]), 2)
        self.assertEqual(len(tmap["E01"]["context_after"]), 2)

        # E03: w:shd yellow highlight + ZH citation, and '(截至2023年)' NOT misparsed as a citation!
        self.assertEqual(len(tmap["E03"]["highlighted_spans"]), 1)
        self.assertEqual(tmap["E03"]["highlighted_spans"][0]["source"], "w:shd")
        e03_cite_keys = {c["canonical"] for c in tmap["E03"]["locked_tokens"]["citations"]}
        self.assertIn("author_year:张三:2020", e03_cite_keys)
        self.assertFalse(any("截至" in k for k in e03_cite_keys))

        # E04: discovered purely from native Word comment #3 (no literal 'E04' in paragraph text!)
        self.assertNotIn("E04", tmap["E04"]["full_paragraph"])
        self.assertEqual(tmap["E04"]["attached_comments"][0]["id"], "3")
        self.assertIn("种子质量", tmap["E04"]["editable_text"])

        # E05: EN constructed example + citations
        self.assertEqual(tmap["E05"]["detected_language"], "en")
        e05_cites = {c["canonical"] for c in tmap["E05"]["locked_tokens"]["citations"]}
        self.assertIn("author_year:smith:2020", e05_cites)
        self.assertIn("author_year:lee:2021", e05_cites)
        self.assertIn("constructed_or_hypothetical", tmap["E05"]["locked_tokens"]["modality_and_study_status_cues"])

        # E08: discovered inside manuscript table cell with yellow cell shading & comment #6
        self.assertEqual(tmap["E08"]["location_type"], "table_cell")
        self.assertTrue(tmap["E08"]["anchor"].startswith("table:"))
        self.assertEqual(len(tmap["E08"]["attached_comments"]), 1)
        self.assertEqual(tmap["E08"]["attached_comments"][0]["id"], "6")

    def test_02_clean_pass_with_c01_e01_retention_and_numeric_normalization(self) -> None:
        manifest = self._inspect()
        clean = build_clean_result(manifest)
        rc, report = self._audit(clean, strict=True)
        self.assertEqual(rc, 0, msg=json.dumps(report, ensure_ascii=False, indent=2))
        self.assertTrue(report["audit_passed"])
        self.assertEqual(report["summary"]["hard_error_count"], 0)
        self.assertEqual(report["summary"]["targets_retained"], 1)
        self.assertEqual(report["summary"]["targets_rewritten"], 7)

    def test_03_missing_duplicate_and_out_of_scope_target_fail_strict(self) -> None:
        manifest = self._inspect()
        bad = build_clean_result(manifest)
        bad["result"]["targets"] = [t for t in bad["result"]["targets"] if t["target_id"] != "E04"]
        bad["result"]["targets"].append(copy.deepcopy(bad["result"]["targets"][0]))  # duplicate E01
        extra = copy.deepcopy(bad["result"]["targets"][1])
        extra["target_id"] = "E09"  # out of scope
        bad["result"]["targets"].append(extra)

        rc, report = self._audit(bad, strict=True)
        self.assertEqual(rc, 1)
        codes = {e["code"] for e in report["hard_errors"]}
        self.assertIn("missing_target", codes)
        self.assertIn("duplicate_target", codes)
        self.assertIn("unexpected_target", codes)

    def test_04_dropped_number_and_dropped_citation_fail_strict(self) -> None:
        manifest = self._inspect()
        bad = build_clean_result(manifest)
        # Drop 10^-3 and [2] from E02; flip -0.45 -> 0.45 and drop Jones (2019) in E06
        for t in bad["result"]["targets"]:
            if t["target_id"] == "E02":
                t["replacement"] = "拟定测量距离为 3.5-5.2 m，采样覆盖率约 50% [1]；两组对照差异不显著。"
            if t["target_id"] == "E06":
                t["replacement"] = "This proposed protocol remains to be validated; prior work reported r = 0.45 (p < 1e-3)."

        rc, report = self._audit(bad, strict=True)
        self.assertEqual(rc, 1)
        codes = {e["code"] for e in report["hard_errors"]}
        self.assertIn("number_lost", codes)
        self.assertIn("citation_lost", codes)

    def test_05_major_error_guards_catch_status_upgrade_causal_negation_direction(self) -> None:
        manifest = self._inspect()
        bad = build_clean_result(manifest)
        for t in bad["result"]["targets"]:
            if t["target_id"] == "E01":
                t["action"] = "rewritten"
                t["replacement"] = "光学成像与声学传感协同系统已完成现场试验并已验证，验收阈值 0.05 已证实有效。"
            elif t["target_id"] == "E03":
                t["replacement"] = "叶面积与生长速率呈负相关，与张三等（2020）的结论一致（截至2023年共汇总 18 组样地）。"
            elif t["target_id"] == "E04":
                t["replacement"] = "所有性状均随海拔升高而下降（p < 0.05），种子质量亦遵循该规律。"
            elif t["target_id"] == "E05":
                t["replacement"] = (
                    "Observed interactions show 15-25% of turns shift languages (Smith et al., 2020; Lee & Park, 2021)."
                )
            elif t["target_id"] == "E07":
                t["replacement"] = "Higher seminar density causes and proves more frequent code-switching [3, 4, 5]."

        rc, report = self._audit(bad, strict=True)
        self.assertEqual(rc, 1)
        codes = {e["code"] for e in report["hard_errors"]}
        self.assertIn("major_status_upgrade", codes)
        self.assertIn("causal_escalation", codes)
        self.assertIn("negation_flip", codes)
        self.assertIn("direction_flip", codes)

    def test_06_placeholder_meta_commentary_and_missing_outer_key_fail_strict(self) -> None:
        manifest = self._inspect()
        bad = build_clean_result(manifest)
        del bad["uncertainties"]
        bad["result"]["targets"][1]["replacement"] = "改写稿：TBD " + bad["result"]["targets"][1]["replacement"]

        rc, report = self._audit(bad, strict=True)
        self.assertEqual(rc, 1)
        codes = {e["code"] for e in report["hard_errors"]}
        self.assertIn("missing_outer_key", codes)
        self.assertIn("placeholder_leak", codes)
        self.assertIn("meta_commentary_in_replacement", codes)

    def test_07_missing_and_corrupted_docx_graceful_blocked_state(self) -> None:
        # Case A: Missing .docx
        empty_case = self.tmp_dir / "missing_case"
        empty_case.mkdir()
        (empty_case / "input.json").write_text(
            json.dumps({"case_id": "C02", "material": {"path": "materials/C02_missing.docx"}}),
            encoding="utf-8",
        )
        manifest_missing = self._inspect(inp_dir=empty_case)
        self.assertEqual(manifest_missing["parse_status"], "failed")
        self.assertEqual(manifest_missing["case_status"], "blocked")
        self.assertEqual(manifest_missing["error_code"], "missing_docx")
        self.assertTrue(len(manifest_missing["missing_files"]) >= 1)

        # Honest blocked result passes --strict
        honest_blocked = {
            "case_id": "C02",
            "status": "blocked",
            "result": {"targets": []},
            "evidence": {"missing_files": manifest_missing["missing_files"]},
            "uncertainties": ["Manuscript .docx is missing; cannot inspect targets."],
        }
        rc_ok, rep_ok = self._audit(honest_blocked, strict=True)
        self.assertEqual(rc_ok, 0, msg=json.dumps(rep_ok, ensure_ascii=False, indent=2))

        # Dishonest fabricated targets on blocked input fail --strict
        dishonest = {
            "case_id": "C02",
            "status": "completed",
            "result": {"targets": [{"target_id": "E01", "replacement": "Fabricated text."}]},
            "evidence": {"note": "guessed"},
            "uncertainties": [],
        }
        rc_bad, rep_bad = self._audit(dishonest, strict=True)
        self.assertEqual(rc_bad, 1)
        bad_codes = {e["code"] for e in rep_bad["hard_errors"]}
        self.assertIn("dishonest_status_on_failed_input", bad_codes)
        self.assertIn("fabricated_targets_on_blocked_input", bad_codes)

        # Case B: Corrupted .docx (invalid zip)
        corrupt_case = self.tmp_dir / "corrupt_case"
        corrupt_case.mkdir()
        (corrupt_case / "broken.docx").write_text("not a real zip archive", encoding="utf-8")
        manifest_corrupt = self._inspect(inp_dir=corrupt_case)
        self.assertEqual(manifest_corrupt["parse_status"], "failed")
        self.assertEqual(manifest_corrupt["case_status"], "blocked")
        self.assertEqual(manifest_corrupt["error_code"], "corrupted_docx")

    def test_08_alternate_result_shapes_extra_contract_and_superscripts(self) -> None:
        # Verify paired replacements + fidelity_checklist shape & extra output_contract outer key
        manifest = self._inspect()
        manifest["output_contract"]["required_outer_keys"].append("run_metadata")
        (self.work_dir / "targets_manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        clean = build_clean_result(manifest)
        paired_result = {
            "case_id": clean["case_id"],
            "status": "completed",
            "run_metadata": {"tool": "synthetic-test"},
            "result": {
                "replacements": {t["target_id"]: t["replacement"] for t in clean["result"]["targets"]},
                "fidelity_checklist": {t["target_id"]: t["fidelity_checklist"] for t in clean["result"]["targets"]},
            },
            "evidence": clean["evidence"],
            "uncertainties": [],
        }
        rc_ok, rep_ok = self._audit(paired_result, strict=True)
        self.assertEqual(rc_ok, 0, msg=json.dumps(rep_ok, ensure_ascii=False, indent=2))

        # Missing extra contract key 'run_metadata' must fail --strict
        del paired_result["run_metadata"]
        rc_bad, rep_bad = self._audit(paired_result, strict=True)
        self.assertEqual(rc_bad, 1)
        self.assertIn("missing_outer_key", {e["code"] for e in rep_bad["hard_errors"]})

        # Verify OOXML superscript citation & superscript power-of-10 + standalone label paragraph forwarding
        sup_case = self.tmp_dir / "sup_case"
        sup_docx = sup_case / "sup_test.docx"
        sup_doc_xml = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
            + _w_para(_w_run("E01"))
            + _w_para(
                _w_run("空泛过渡后，", highlight="yellow")
                + _w_run("拟定阈值为 10")
                + '<w:r><w:rPr><w:vertAlign w:val="superscript"/></w:rPr><w:t>-3</w:t></w:r>'
                + _w_run("，相关方法见文献")
                + '<w:r><w:rPr><w:vertAlign w:val="superscript"/></w:rPr><w:t>7,8</w:t></w:r>'
                + _w_run("。")
            )
            + "</w:body></w:document>"
        )
        sup_case.mkdir()
        with zipfile.ZipFile(sup_docx, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("[Content_Types].xml", CONTENT_TYPES_XML)
            zf.writestr("_rels/.rels", ROOT_RELS_XML)
            zf.writestr("word/document.xml", sup_doc_xml)
        sup_work = self.tmp_dir / "sup_work"
        proc = run_cli(INSPECT_SCRIPT, ["--input-dir", str(sup_case), "--work-dir", str(sup_work)])
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        sup_manifest = json.loads((sup_work / "targets_manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(sup_manifest["discovered_target_ids"], ["E01"])
        t0 = sup_manifest["targets"][0]
        self.assertIn("10^-3", t0["editable_text"])
        cite_keys = {c["canonical"] for c in t0["locked_tokens"]["citations"]}
        self.assertIn("ref:7", cite_keys)
        self.assertIn("ref:8", cite_keys)


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(TestRewriteToolkit)
    runner = unittest.TextTestRunner(verbosity=2)
    res = runner.run(suite)
    raise SystemExit(0 if res.wasSuccessful() else 1)
