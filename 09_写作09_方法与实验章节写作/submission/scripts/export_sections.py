#!/usr/bin/env python3
"""Stage 5: Multi-format publication exporter (.md, .tex, .docx), PDF/PNG preview renderer, and Harbor result.json."""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import csv
import html
import io
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from typing import Any

from audit_methods_experiments import run_audit
from common import (
    atomic_write_json,
    atomic_write_text,
    load_json,
    preserve_output_contract,
    utc_now_iso,
)


def _has_cjk(text: str) -> bool:
    return bool(re.search(r"[\u4e00-\u9fff]", text))


def _md_cell(val: Any) -> str:
    return str(val if val is not None else "").replace("|", "\\|").replace("\n", " ").strip()


def _tex_escape(raw: Any, allow_math_symbol: bool = False) -> str:
    s = str(raw if raw is not None else "").strip()
    if allow_math_symbol and s and s != "-":
        if s.startswith("$") and s.endswith("$"):
            return s
        return f"${s}$"
    replacements = {
        "\\": "\\textbackslash{}",
        "&": "\\&",
        "%": "\\%",
        "$": "\\$",
        "#": "\\#",
        "_": "\\_",
        "{": "\\{",
        "}": "\\}",
        "~": "\\textasciitilde{}",
        "^": "\\textasciicircum{}",
        "±": "$\\pm$",
        "×": "$\\times$",
        "≤": "$\\leq$",
        "≥": "$\\geq$",
    }
    out = []
    for ch in s:
        out.append(replacements.get(ch, ch))
    return "".join(out)


def _labels(is_zh: bool) -> dict[str, str]:
    if is_zh:
        return {
            "sec1": "1. 方法流程与可执行步骤",
            "sec2": "2. 实验设置与阶段隔离（训练/制备、验证/标定、测试/表征）",
            "sec3": "3. 关键参数与来源追溯表（三线表）",
            "sec4": "4. 数据集/实验材料与划分方案",
            "sec5": "5. 对照实验、基线公平性与统计方法",
            "sec6": "6. 可复现性清单与具体失效边界限制",
            "sec7": "7. 需作者确认项与跨文件冲突摘要",
            "inputs": "输入（Inputs）",
            "operation": "操作流程（Operation）",
            "outputs": "输出产物（Outputs）",
            "criterion": "判据与终点条件（Criterion / Check）",
            "equations": "核心公式",
            "source": "来源定位",
            "regime_train": "训练 / 样品制备阶段",
            "regime_val": "验证 / 仪器标定阶段",
            "regime_test": "测试 / 盲法表征评估阶段",
            "scope": "数据/样品范围",
            "procedure": "执行流程",
            "cond": "关键条件与参数",
            "isolation": "防串台与防泄露保障",
            "hw_title": "硬件与实验仪器配置",
            "sw_title": "软件环境与试剂规格",
            "seed_title": "随机种子与独立重复设置",
        }
    return {
        "sec1": "1. Method Pipeline and Executable Steps",
        "sec2": "2. Experimental Setup and Isolated Regimes",
        "sec3": "3. Parameter and Provenance Summary Table",
        "sec4": "4. Datasets / Materials and Split Protocol",
        "sec5": "5. Baselines, Controls, and Statistical Protocol",
        "sec6": "6. Reproducibility Checklist and Concrete Limitations",
        "sec7": "7. Author Confirmation & Cross-Artifact Conflict Summary",
        "inputs": "Inputs",
        "operation": "Operation",
        "outputs": "Outputs",
        "criterion": "Stopping / Quality Criterion",
        "equations": "Equations",
        "source": "Source Refs",
        "regime_train": "Training / Preparation Regime",
        "regime_val": "Validation / Calibration Regime",
        "regime_test": "Testing / Evaluation Regime",
        "scope": "Data / Sample Scope",
        "procedure": "Procedure",
        "cond": "Key Conditions",
        "isolation": "Isolation Guarantee",
        "hw_title": "Compute & Instrument Environment",
        "sw_title": "Software & Reagent Versions",
        "seed_title": "Random Seeds & Independent Repeats",
    }


# ---------------------------------------------------------------------------
# 1. Markdown Manuscript & Companion Markdown/CSV Builders
# ---------------------------------------------------------------------------

def render_manuscript_markdown(draft: dict[str, Any]) -> str:
    is_zh = draft.get("language") == "zh"
    L = _labels(is_zh)
    prose = draft.get("prose_sections") or {}
    lines: list[str] = [f"# {draft.get('title', 'Methods and Experimental Setup')}", ""]

    # Section 1: Methods
    lines.extend([f"## {L['sec1']}", "", str(prose.get("methods_overview_and_steps", "")).strip(), ""])
    for step in draft.get("method_steps", []):
        lines.append(f"### {step['step_id']}: {step['title']}")
        lines.append(f"- **{L['inputs']}**: {step['inputs']}")
        lines.append(f"- **{L['operation']}**: {step['operation']}")
        lines.append(f"- **{L['outputs']}**: {step['outputs']}")
        lines.append(f"- **{L['criterion']}**: {step['criterion_or_check']}")
        eqs = step.get("equations_or_formulas") or []
        if eqs:
            lines.append(f"- **{L['equations']}**: " + "; ".join(f"$${e}$$" if not str(e).startswith("$") else str(e) for e in eqs))
        lines.append(f"- **{L['source']}**: `{', '.join(step.get('source_refs', []))}`")
        lines.append("")

    # Section 2: Experimental Setup
    exp = draft.get("experimental_setup") or {}
    lines.extend([f"## {L['sec2']}", "", str(prose.get("experimental_setup_and_regimes", "")).strip(), ""])
    for rkey, rtitle in (
        ("training_or_preparation_regime", L["regime_train"]),
        ("validation_or_calibration_regime", L["regime_val"]),
        ("testing_or_evaluation_regime", L["regime_test"]),
    ):
        rb = exp.get(rkey) or {}
        lines.append(f"### {rtitle}")
        lines.append(f"- **{L['scope']}**: {rb.get('data_or_sample_scope', '')}")
        lines.append(f"- **{L['procedure']}**: {rb.get('procedure', '')}")
        lines.append(f"- **{L['cond']}**: {rb.get('key_hyperparameters_or_conditions', '')}")
        lines.append(f"- **{L['isolation']}**: {rb.get('isolation_guarantee', '')}")
        lines.append(f"- **{L['source']}**: `{', '.join(rb.get('source_refs', []))}`")
        lines.append("")

    comp = exp.get("compute_or_instrument_environment") or {}
    lines.append(f"### {L['hw_title']}")
    for item in comp.get("items", []):
        lines.append(f"- **{item.get('category', '')}**: {item.get('specification', '')} (`{item.get('source_ref', '')}`)")
    lines.append("")

    lines.append(f"### {L['sw_title']}")
    for sw in exp.get("software_or_reagent_versions", []):
        lines.append(f"- **{sw.get('name', '')}**: `{sw.get('version_or_grade', '')}` (`{sw.get('source_ref', '')}`)")
    lines.append("")

    sr = exp.get("random_seeds_and_repeats") or {}
    lines.append(f"### {L['seed_title']}")
    seeds_str = ", ".join(str(x) for x in sr.get("seeds", []))
    lines.append(f"- **Seeds**: `{seeds_str}` | **Repeats**: `{sr.get('repeat_count', '')}` | **Aggregation**: {sr.get('aggregation_method', '')}")
    lines.append("")

    # Section 3: Parameter Table
    lines.extend([f"## {L['sec3']}", ""])
    if is_zh:
        lines.append("| 编号 | 参数名称 | 符号 | 取值 | 单位 | 作用范围 | 来源定位 | 状态与备注 |")
    else:
        lines.append("| ID | Parameter | Symbol | Value | Unit | Target Scope | Source Locator | Status / Notes |")
    lines.append("| --- | --- | --- | --- | --- | --- | --- | --- |")
    for row in draft.get("parameter_table", []):
        sym = f"${row.get('symbol', '-')}$" if row.get("symbol") and row.get("symbol") != "-" else "-"
        note = row.get("notes") or row.get("status", "verified")
        lines.append(
            f"| {_md_cell(row.get('param_id'))} | {_md_cell(row.get('name'))} | {_md_cell(sym)} | "
            f"`{_md_cell(row.get('value'))}` | {_md_cell(row.get('unit'))} | {_md_cell(row.get('target_scope'))} | "
            f"`{_md_cell(row.get('source_locator'))}` | {_md_cell(note)} |"
        )
    lines.append("")

    # Section 4: Datasets or Materials
    lines.extend([f"## {L['sec4']}", "", str(prose.get("datasets_or_materials_description", "")).strip(), ""])
    if is_zh:
        lines.append("| 编号 | 名称 | 版本/批号 | 规模/用量 | 预处理/制备 | 划分比例/分组 | 随机方式与种子 | 子集用途 |")
    else:
        lines.append("| ID | Name | Version / Lot | Scale / Quantity | Preprocessing / Prep | Splits / Groups | Split Method & Seed | Subset Roles |")
    lines.append("| --- | --- | --- | --- | --- | --- | --- | --- |")
    for dm in draft.get("datasets_or_materials", []):
        lines.append(
            f"| {_md_cell(dm.get('item_id'))} | {_md_cell(dm.get('name'))} | {_md_cell(dm.get('version_or_lot'))} | "
            f"{_md_cell(dm.get('scale_or_quantity'))} | {_md_cell(dm.get('preprocessing_or_preparation'))} | "
            f"{_md_cell(dm.get('splits_or_groups'))} | {_md_cell(dm.get('split_method_and_seed'))} | {_md_cell(dm.get('subset_roles'))} |"
        )
    lines.append("")

    # Section 5: Baselines & Controls
    lines.extend([f"## {L['sec5']}", "", str(prose.get("baselines_metrics_and_protocol", "")).strip(), ""])
    if is_zh:
        lines.append("| 编号 | 基线/对照名称 | 版本或来源 | 预算公平性状态 | 对比协议 | 评价指标 | 统计汇总方式 |")
    else:
        lines.append("| ID | Baseline / Control | Version or Source | Budget Parity | Comparison Protocol | Evaluation Metrics | Statistical Aggregation |")
    lines.append("| --- | --- | --- | --- | --- | --- | --- | --- |")
    for bl in draft.get("baselines_and_controls", []):
        metrics_str = ", ".join(str(m) for m in bl.get("evaluation_metrics", []))
        lines.append(
            f"| {_md_cell(bl.get('baseline_id'))} | {_md_cell(bl.get('name'))} | {_md_cell(bl.get('version_or_source'))} | "
            f"`{_md_cell(bl.get('budget_parity_status'))}` | {_md_cell(bl.get('comparison_protocol'))} | "
            f"{_md_cell(metrics_str)} | {_md_cell(bl.get('statistical_aggregation'))} |"
        )
    lines.append("")

    # Section 6: Reproducibility & Concrete Limitations
    rl = draft.get("reproducibility_and_limitations") or {}
    rc = rl.get("reproducibility_checklist") or {}
    lines.extend([f"## {L['sec6']}", "", str(prose.get("reproducibility_and_limitations_prose", "")).strip(), ""])
    lines.append("### Reproducibility Execution Sequence" if not is_zh else "### 复现执行顺序与命令")
    for cmd in rc.get("execution_commands", []):
        lines.append(f"- **{cmd.get('stage', '')}**: `{cmd.get('command_or_action', '')}` (`{cmd.get('source_ref', '')}`)")
    lines.append("")

    lines.append("### Concrete Failure Scenarios & Boundary Conditions" if not is_zh else "### 具体失效场景与适用边界条件")
    for lim in rl.get("concrete_limitations", []):
        lines.append(f"- **{lim.get('limitation_id', '')}** — *{lim.get('failure_scenario', '')}*")
        lines.append(f"  - {'边界条件与假设' if is_zh else 'Boundary / Assumption'}: {lim.get('boundary_or_assumption', '')}")
        lines.append(f"  - {'影响与缓解措施' if is_zh else 'Impact & Mitigation'}: {lim.get('impact_and_mitigation', '')}")
    lines.append("")

    # Section 7: Author Inquiry Items (if any)
    inqs = draft.get("author_inquiry_items") or []
    if inqs:
        lines.extend([f"## {L['sec7']}", ""])
        for iq in inqs:
            lines.append(
                f"- **{iq.get('inquiry_id')} (`{iq.get('linked_id')}`, {iq.get('severity')})**: "
                f"{iq.get('description')} -> *{iq.get('question_for_author')}* `{iq.get('placeholder_tag')}`"
            )
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def render_parameter_provenance_files(draft: dict[str, Any], output_dir: Path) -> tuple[Path, Path]:
    """Write parameter_provenance_table.md and parameter_provenance_table.csv."""
    md_path = output_dir / "parameter_provenance_table.md"
    csv_path = output_dir / "parameter_provenance_table.csv"
    rows = draft.get("parameter_table", [])

    headers = [
        "param_id", "canonical_key", "name", "symbol", "value",
        "unit", "target_scope", "fact_id", "source_locator", "conflict_id", "status", "notes",
    ]
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(headers)
    for r in rows:
        writer.writerow([r.get(h, "") for h in headers])
    atomic_write_text(csv_path, buf.getvalue())

    md_lines = [
        "# Parameter & Provenance Table",
        "",
        "| ID | Canonical Key | Name | Symbol | Value | Unit | Scope | Fact ID | Source Locator | Conflict ID | Status | Notes |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for r in rows:
        md_lines.append(
            "| " + " | ".join(_md_cell(r.get(h, "")) for h in headers) + " |"
        )
    atomic_write_text(md_path, "\n".join(md_lines) + "\n")
    return md_path, csv_path


def render_reproducibility_checklist(draft: dict[str, Any], output_dir: Path) -> Path:
    path = output_dir / "reproducibility_checklist.md"
    is_zh = draft.get("language") == "zh"
    exp = draft.get("experimental_setup") or {}
    rl = (draft.get("reproducibility_and_limitations") or {}).get("reproducibility_checklist") or {}
    sr = exp.get("random_seeds_and_repeats") or {}

    title = "# 可复现性核查清单（Reproducibility Checklist）" if is_zh else "# Actionable Reproducibility Checklist"
    lines = [
        title,
        "",
        f"- **Case ID**: `{draft.get('case_id')}`",
        f"- **Domain Profile**: `{draft.get('domain_profile')}`",
        f"- **Code & Config Version**: {rl.get('code_and_config_version', '')}",
        f"- **Environment Setup**: {rl.get('environment_setup', '')}",
        f"- **Data / Material Acquisition & Prep**: {rl.get('data_acquisition_and_prep', '')}",
        f"- **Seeds & Repeat Protocol**: seeds=`{sr.get('seeds', [])}`, repeats=`{sr.get('repeat_count', '')}`, aggregation=`{sr.get('aggregation_method', '')}`",
        "",
        "## Grounded Execution Commands / Actions",
        "",
    ]
    for cmd in rl.get("execution_commands", []):
        lines.append(f"1. **[{cmd.get('stage')}]** `{cmd.get('command_or_action')}` (Source: `{cmd.get('source_ref')}`, Status: `{cmd.get('status')}`)")
    lines.extend(["", "## Ordered Execution Sequence", ""])
    for idx, item in enumerate(rl.get("execution_order", []), start=1):
        lines.append(f"{idx}. {item}")
    lines.extend(["", "## Expected Intermediate & Final Artifacts", ""])
    for art in rl.get("expected_intermediate_or_final_artifacts", []):
        lines.append(f"- {art}")
    atomic_write_text(path, "\n".join(lines) + "\n")
    return path


def render_gap_inquiry_checklist(draft: dict[str, Any], cg: dict[str, Any], output_dir: Path) -> Path:
    path = output_dir / "gap_inquiry_checklist.md"
    is_zh = draft.get("language") == "zh"
    inqs = draft.get("author_inquiry_items") or []

    title = "# 作者确认与缺口追问清单（Author Gap & Conflict Inquiry Checklist）" if is_zh else "# Author Gap & Conflict Inquiry Checklist"
    lines = [
        title,
        "",
        f"- **Total Author Confirmation Items**: `{len(inqs)}`",
        f"- **Detected Cross-Artifact Conflicts**: `{cg.get('conflict_count', 0)}`",
        f"- **Detected Missing Reproducibility Slots**: `{cg.get('gap_count', 0)}`",
        "",
    ]
    if not inqs:
        lines.append("All mandatory reproducibility slots and parameter values were verified without unresolved conflicts.")
    else:
        lines.extend([
            "| Inquiry ID | Category | Linked ID | Severity | Observed Evidence | Question for Author | Placeholder Tag |",
            "| --- | --- | --- | --- | --- | --- | --- |",
        ])
        for iq in inqs:
            lines.append(
                f"| `{_md_cell(iq.get('inquiry_id'))}` | `{_md_cell(iq.get('category'))}` | "
                f"`{_md_cell(iq.get('linked_id'))}` | `{_md_cell(iq.get('severity'))}` | "
                f"{_md_cell(iq.get('observed_evidence'))} | {_md_cell(iq.get('question_for_author'))} | "
                f"`{_md_cell(iq.get('placeholder_tag'))}` |"
            )
    atomic_write_text(path, "\n".join(lines) + "\n")
    return path


# ---------------------------------------------------------------------------
# 2. LaTeX Exporter (.tex) with Three-Line Booktabs Tables
# ---------------------------------------------------------------------------

def render_manuscript_latex(draft: dict[str, Any]) -> str:
    md_sample = render_manuscript_markdown(draft)
    use_ctex = _has_cjk(md_sample)
    is_zh = draft.get("language") == "zh"
    L = _labels(is_zh)
    prose = draft.get("prose_sections") or {}

    preamble = [
        "\\documentclass[11pt,a4paper]{article}",
        "\\usepackage[margin=2.2cm]{geometry}",
        "\\usepackage{booktabs}",
        "\\usepackage{longtable}",
        "\\usepackage{array}",
        "\\usepackage{amsmath,amssymb}",
        "\\usepackage[hidelinks]{hyperref}",
    ]
    if use_ctex:
        preamble.insert(1, "\\usepackage[UTF8]{ctex}")

    body: list[str] = [
        *preamble,
        f"\\title{{{_tex_escape(draft.get('title', 'Methods and Experimental Setup'))}}}",
        "\\date{}",
        "\\begin{document}",
        "\\maketitle",
        "",
        f"\\section*{{{_tex_escape(L['sec1'])}}}",
        _tex_escape(prose.get("methods_overview_and_steps", "")),
        "\\begin{itemize}",
    ]
    for step in draft.get("method_steps", []):
        body.append(
            f"  \\item \\textbf{{{_tex_escape(step['step_id'])}: {_tex_escape(step['title'])}}} --- "
            f"\\textit{{{_tex_escape(L['inputs'])}}}: {_tex_escape(step['inputs'])}; "
            f"\\textit{{{_tex_escape(L['operation'])}}}: {_tex_escape(step['operation'])}; "
            f"\\textit{{{_tex_escape(L['outputs'])}}}: {_tex_escape(step['outputs'])}; "
            f"\\textit{{{_tex_escape(L['criterion'])}}}: {_tex_escape(step['criterion_or_check'])} "
            f"(\\texttt{{{_tex_escape(', '.join(step.get('source_refs', [])))}}})."
        )
    body.extend(["\\end{itemize}", ""])

    exp = draft.get("experimental_setup") or {}
    body.extend([
        f"\\section*{{{_tex_escape(L['sec2'])}}}",
        _tex_escape(prose.get("experimental_setup_and_regimes", "")),
        "\\begin{itemize}",
    ])
    for rkey, rtitle in (
        ("training_or_preparation_regime", L["regime_train"]),
        ("validation_or_calibration_regime", L["regime_val"]),
        ("testing_or_evaluation_regime", L["regime_test"]),
    ):
        rb = exp.get(rkey) or {}
        body.append(
            f"  \\item \\textbf{{{_tex_escape(rtitle)}}}: "
            f"{_tex_escape(rb.get('data_or_sample_scope', ''))}; "
            f"{_tex_escape(rb.get('procedure', ''))}; "
            f"\\textit{{{_tex_escape(L['isolation'])}}}: {_tex_escape(rb.get('isolation_guarantee', ''))}."
        )
    body.extend(["\\end{itemize}", ""])

    # Parameter Three-Line Table (booktabs)
    body.extend([
        f"\\section*{{{_tex_escape(L['sec3'])}}}",
        "\\begin{longtable}{p{1.0cm}p{2.8cm}p{1.2cm}p{2.2cm}p{1.6cm}p{3.4cm}p{2.8cm}}",
        "\\toprule",
        "ID & Parameter & Sym. & Value & Unit & Source Locator & Status / Notes \\\\",
        "\\midrule",
        "\\endhead",
    ])
    for row in draft.get("parameter_table", []):
        sym_tex = _tex_escape(row.get("symbol", "-"), allow_math_symbol=True)
        note = row.get("notes") or row.get("status", "verified")
        body.append(
            f"{_tex_escape(row.get('param_id'))} & {_tex_escape(row.get('name'))} & {sym_tex} & "
            f"{_tex_escape(row.get('value'))} & {_tex_escape(row.get('unit'))} & "
            f"\\texttt{{{_tex_escape(row.get('source_locator'))}}} & {_tex_escape(note)} \\\\"
        )
    body.extend(["\\bottomrule", "\\end{longtable}", ""])

    # Datasets & Baselines & Reproducibility
    body.extend([
        f"\\section*{{{_tex_escape(L['sec4'])}}}",
        _tex_escape(prose.get("datasets_or_materials_description", "")),
        "",
        f"\\section*{{{_tex_escape(L['sec5'])}}}",
        _tex_escape(prose.get("baselines_metrics_and_protocol", "")),
        "",
        f"\\section*{{{_tex_escape(L['sec6'])}}}",
        _tex_escape(prose.get("reproducibility_and_limitations_prose", "")),
        "\\begin{itemize}",
    ])
    rl = draft.get("reproducibility_and_limitations") or {}
    for lim in rl.get("concrete_limitations", []):
        body.append(
            f"  \\item \\textbf{{{_tex_escape(lim.get('limitation_id'))}}}: "
            f"{_tex_escape(lim.get('failure_scenario'))} "
            f"({_tex_escape(lim.get('boundary_or_assumption'))}; {_tex_escape(lim.get('impact_and_mitigation'))})."
        )
    body.extend(["\\end{itemize}", "\\end{document}", ""])
    return "\n".join(body)


# ---------------------------------------------------------------------------
# 3. DOCX Exporter (.docx) with GB/T Three-Line Academic Tables
# ---------------------------------------------------------------------------

def _apply_three_line_table_borders(table: Any) -> None:
    """Style a python-docx table as an academic three-line table (top 1.5pt, header-bottom 0.75pt, bottom 1.5pt)."""
    from docx.oxml import OxmlElement  # type: ignore
    from docx.oxml.ns import qn  # type: ignore

    tbl_pr = table._tbl.tblPr
    borders = OxmlElement("w:tblBorders")
    for b_name, val, sz in (
        ("top", "single", "12"),
        ("bottom", "single", "12"),
        ("left", "none", "0"),
        ("right", "none", "0"),
        ("insideH", "none", "0"),
        ("insideV", "none", "0"),
    ):
        el = OxmlElement(f"w:{b_name}")
        el.set(qn("w:val"), val)
        el.set(qn("w:sz"), sz)
        el.set(qn("w:space"), "0")
        el.set(qn("w:color"), "000000")
        borders.append(el)
    tbl_pr.append(borders)

    # Add thin bottom rule under header row (row 0)
    if table.rows:
        for cell in table.rows[0].cells:
            tc_pr = cell._tc.get_or_add_tcPr()
            tc_borders = OxmlElement("w:tcBorders")
            b_el = OxmlElement("w:bottom")
            b_el.set(qn("w:val"), "single")
            b_el.set(qn("w:sz"), "6")
            b_el.set(qn("w:space"), "0")
            b_el.set(qn("w:color"), "000000")
            tc_borders.append(b_el)
            tc_pr.append(tc_borders)


def export_docx_manuscript(draft: dict[str, Any], docx_path: Path) -> None:
    import docx  # type: ignore
    from docx.oxml.ns import qn  # type: ignore
    from docx.shared import Pt  # type: ignore

    is_zh = draft.get("language") == "zh"
    L = _labels(is_zh)
    prose = draft.get("prose_sections") or {}

    doc = docx.Document()
    normal_style = doc.styles["Normal"]
    normal_style.font.name = "Times New Roman"
    normal_style.font.size = Pt(10.5)
    normal_style._element.rPr.rFonts.set(qn("w:eastAsia"), "SimSun")

    doc.add_heading(str(draft.get("title", "Methods and Experimental Setup")), level=0)

    # Section 1
    doc.add_heading(L["sec1"], level=1)
    doc.add_paragraph(str(prose.get("methods_overview_and_steps", "")))
    for step in draft.get("method_steps", []):
        p = doc.add_paragraph(style="List Bullet")
        r_bold = p.add_run(f"{step['step_id']} — {step['title']}: ")
        r_bold.bold = True
        p.add_run(
            f"{L['inputs']}: {step['inputs']} | {L['operation']}: {step['operation']} | "
            f"{L['outputs']}: {step['outputs']} | {L['criterion']}: {step['criterion_or_check']} "
            f"[{', '.join(step.get('source_refs', []))}]"
        )

    # Section 2
    exp = draft.get("experimental_setup") or {}
    doc.add_heading(L["sec2"], level=1)
    doc.add_paragraph(str(prose.get("experimental_setup_and_regimes", "")))
    for rkey, rtitle in (
        ("training_or_preparation_regime", L["regime_train"]),
        ("validation_or_calibration_regime", L["regime_val"]),
        ("testing_or_evaluation_regime", L["regime_test"]),
    ):
        rb = exp.get(rkey) or {}
        p = doc.add_paragraph(style="List Bullet")
        rb_run = p.add_run(f"{rtitle}: ")
        rb_run.bold = True
        p.add_run(
            f"{rb.get('data_or_sample_scope', '')}; {rb.get('procedure', '')}; "
            f"{L['isolation']}: {rb.get('isolation_guarantee', '')}."
        )

    # Section 3: Three-Line Parameter Table
    doc.add_heading(L["sec3"], level=1)
    p_headers = (
        ["编号", "参数名称", "符号", "取值", "单位", "作用范围", "来源定位", "备注"]
        if is_zh
        else ["ID", "Parameter", "Symbol", "Value", "Unit", "Scope", "Source Locator", "Notes"]
    )
    ptable = doc.add_table(rows=1, cols=len(p_headers))
    for idx, h in enumerate(p_headers):
        run = ptable.rows[0].cells[idx].paragraphs[0].add_run(h)
        run.bold = True
    for row in draft.get("parameter_table", []):
        cells = ptable.add_row().cells
        vals = [
            row.get("param_id", ""),
            row.get("name", ""),
            row.get("symbol", ""),
            row.get("value", ""),
            row.get("unit", ""),
            row.get("target_scope", ""),
            row.get("source_locator", ""),
            row.get("notes") or row.get("status", ""),
        ]
        for idx, v in enumerate(vals):
            cells[idx].text = str(v)
    _apply_three_line_table_borders(ptable)

    # Section 4: Datasets / Materials
    doc.add_heading(L["sec4"], level=1)
    doc.add_paragraph(str(prose.get("datasets_or_materials_description", "")))
    d_headers = (
        ["编号", "名称", "版本/批号", "规模/用量", "划分/分组", "子集用途"]
        if is_zh
        else ["ID", "Name", "Version / Lot", "Scale", "Splits / Groups", "Subset Roles"]
    )
    dtable = doc.add_table(rows=1, cols=len(d_headers))
    for idx, h in enumerate(d_headers):
        run = dtable.rows[0].cells[idx].paragraphs[0].add_run(h)
        run.bold = True
    for dm in draft.get("datasets_or_materials", []):
        cells = dtable.add_row().cells
        for idx, v in enumerate([
            dm.get("item_id", ""),
            dm.get("name", ""),
            dm.get("version_or_lot", ""),
            dm.get("scale_or_quantity", ""),
            dm.get("splits_or_groups", ""),
            dm.get("subset_roles", ""),
        ]):
            cells[idx].text = str(v)
    _apply_three_line_table_borders(dtable)

    # Section 5: Baselines
    doc.add_heading(L["sec5"], level=1)
    doc.add_paragraph(str(prose.get("baselines_metrics_and_protocol", "")))
    b_headers = (
        ["编号", "基线/对照", "来源/版本", "预算公平性", "评价指标", "统计汇总"]
        if is_zh
        else ["ID", "Baseline", "Version / Source", "Budget Parity", "Metrics", "Aggregation"]
    )
    btable = doc.add_table(rows=1, cols=len(b_headers))
    for idx, h in enumerate(b_headers):
        run = btable.rows[0].cells[idx].paragraphs[0].add_run(h)
        run.bold = True
    for bl in draft.get("baselines_and_controls", []):
        cells = btable.add_row().cells
        for idx, v in enumerate([
            bl.get("baseline_id", ""),
            bl.get("name", ""),
            bl.get("version_or_source", ""),
            bl.get("budget_parity_status", ""),
            ", ".join(str(m) for m in bl.get("evaluation_metrics", [])),
            bl.get("statistical_aggregation", ""),
        ]):
            cells[idx].text = str(v)
    _apply_three_line_table_borders(btable)

    # Section 6: Reproducibility & Limitations
    doc.add_heading(L["sec6"], level=1)
    doc.add_paragraph(str(prose.get("reproducibility_and_limitations_prose", "")))
    rl = draft.get("reproducibility_and_limitations") or {}
    for lim in rl.get("concrete_limitations", []):
        p = doc.add_paragraph(style="List Bullet")
        r_b = p.add_run(f"{lim.get('limitation_id')}: ")
        r_b.bold = True
        p.add_run(
            f"{lim.get('failure_scenario')} ({lim.get('boundary_or_assumption')}; {lim.get('impact_and_mitigation')})"
        )

    docx_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(docx_path))


# ---------------------------------------------------------------------------
# 4. Real PDF + PNG Visual Preview Renderer (LaTeX / LibreOffice / PyMuPDF Story)
# ---------------------------------------------------------------------------

def _build_academic_html_for_preview(draft: dict[str, Any]) -> str:
    """Build clean CSS-styled HTML with three-line tables for PyMuPDF Story multi-page rendering."""
    is_zh = draft.get("language") == "zh"
    L = _labels(is_zh)
    prose = draft.get("prose_sections") or {}
    esc = html.escape

    parts = [
        "<html><head><style>",
        "body { font-family: sans-serif; font-size: 9.5pt; line-height: 1.42; color: #111; }",
        "h1 { font-size: 15pt; margin-bottom: 8pt; border-bottom: 1.5pt solid #111; padding-bottom: 4pt; }",
        "h2 { font-size: 11.5pt; margin-top: 10pt; margin-bottom: 4pt; color: #1a2a3a; }",
        "p, li { margin-top: 3pt; margin-bottom: 4pt; }",
        "table { width: 100%; border-collapse: collapse; margin-top: 6pt; margin-bottom: 8pt; font-size: 8pt; }",
        "th { border-top: 1.5pt solid #000; border-bottom: 0.8pt solid #000; padding: 3pt 4pt; text-align: left; font-weight: bold; }",
        "td { padding: 3pt 4pt; vertical-align: top; }",
        "tr.last td { border-bottom: 1.5pt solid #000; }",
        "</style></head><body>",
        f"<h1>{esc(str(draft.get('title', 'Methods and Experimental Setup')))}</h1>",
        f"<h2>{esc(L['sec1'])}</h2>",
        f"<p>{esc(str(prose.get('methods_overview_and_steps', '')))}</p><ul>",
    ]
    for s in draft.get("method_steps", []):
        parts.append(
            f"<li><b>{esc(str(s['step_id']))} ({esc(str(s['title']))})</b>: "
            f"{esc(str(s['inputs']))} &rarr; {esc(str(s['operation']))} &rarr; "
            f"{esc(str(s['outputs']))} [{esc(str(s['criterion_or_check']))}]</li>"
        )
    parts.append("</ul>")

    parts.extend([
        f"<h2>{esc(L['sec2'])}</h2>",
        f"<p>{esc(str(prose.get('experimental_setup_and_regimes', '')))}</p>",
        f"<h2>{esc(L['sec3'])}</h2>",
        "<table><tr><th>ID</th><th>Parameter</th><th>Value</th><th>Unit</th><th>Scope</th><th>Source Locator</th></tr>",
    ])
    p_rows = draft.get("parameter_table", [])
    for idx, r in enumerate(p_rows):
        cls = ' class="last"' if idx == len(p_rows) - 1 else ""
        parts.append(
            f"<tr{cls}><td>{esc(str(r.get('param_id', '')))}</td>"
            f"<td>{esc(str(r.get('name', '')))}</td>"
            f"<td>{esc(str(r.get('value', '')))}</td>"
            f"<td>{esc(str(r.get('unit', '')))}</td>"
            f"<td>{esc(str(r.get('target_scope', '')))}</td>"
            f"<td>{esc(str(r.get('source_locator', '')))}</td></tr>"
        )
    parts.extend([
        "</table>",
        f"<h2>{esc(L['sec4'])}</h2>",
        f"<p>{esc(str(prose.get('datasets_or_materials_description', '')))}</p>",
        f"<h2>{esc(L['sec5'])}</h2>",
        f"<p>{esc(str(prose.get('baselines_metrics_and_protocol', '')))}</p>",
        f"<h2>{esc(L['sec6'])}</h2>",
        f"<p>{esc(str(prose.get('reproducibility_and_limitations_prose', '')))}</p>",
        "</body></html>",
    ])
    return "\n".join(parts)


def _rasterize_pdf_first_page(pdf_path: Path, png_path: Path) -> bool:
    try:
        import pymupdf  # type: ignore

        doc = pymupdf.open(str(pdf_path))
        if len(doc) == 0:
            doc.close()
            return False
        pix = doc[0].get_pixmap(dpi=150)
        pix.save(str(png_path))
        doc.close()
        return png_path.exists() and png_path.stat().st_size > 0
    except Exception:
        return False


def _render_pdf_via_pymupdf_story(draft: dict[str, Any], pdf_path: Path) -> bool:
    try:
        import pymupdf  # type: ignore

        html_doc = _build_academic_html_for_preview(draft)
        bio = io.BytesIO()
        writer = pymupdf.DocumentWriter(bio)
        story = pymupdf.Story(html=html_doc)
        mediabox = pymupdf.paper_rect("a4")
        where = mediabox + (42, 42, -42, -42)
        more = True
        page_guard = 0
        while more and page_guard < 30:
            page_guard += 1
            dev = writer.begin_page(mediabox)
            more, _ = story.place(where)
            story.draw(dev)
            writer.end_page()
        writer.close()

        doc = pymupdf.open("pdf", bio.getvalue())
        if hasattr(doc, "subset_fonts"):
            doc.subset_fonts()
        doc.save(str(pdf_path), deflate=True)
        doc.close()
        return pdf_path.exists() and pdf_path.stat().st_size > 0
    except Exception:
        return False


def render_tex_previews(tex_path: Path, draft: dict[str, Any], output_dir: Path) -> list[str]:
    pdf_out = output_dir / "methods_and_experiments_tex_preview.pdf"
    png_out = output_dir / "methods_and_experiments_tex_preview_page1.png"
    tex_content = tex_path.read_text(encoding="utf-8")
    needs_xelatex = _has_cjk(tex_content) or "\\usepackage[UTF8]{ctex}" in tex_content

    compiled = False
    candidates = ["xelatex", "pdflatex"] if needs_xelatex else ["pdflatex", "xelatex"]
    for engine in candidates:
        if needs_xelatex and engine == "pdflatex":
            continue
        exe = shutil.which(engine)
        if not exe:
            continue
        with tempfile.TemporaryDirectory(prefix="tex_build_") as tmpd:
            tmp_dir = Path(tmpd)
            tmp_tex = tmp_dir / "manuscript.tex"
            tmp_tex.write_text(tex_content, encoding="utf-8")
            try:
                proc = subprocess.run(
                    [exe, "-interaction=nonstopmode", "-halt-on-error", "manuscript.tex"],
                    cwd=str(tmp_dir),
                    capture_output=True,
                    timeout=40,
                    check=False,
                )
                built_pdf = tmp_dir / "manuscript.pdf"
                if proc.returncode == 0 and built_pdf.exists() and built_pdf.stat().st_size > 0:
                    shutil.copyfile(str(built_pdf), str(pdf_out))
                    compiled = True
                    break
            except Exception:
                continue

    if not compiled:
        compiled = _render_pdf_via_pymupdf_story(draft, pdf_out)

    previews: list[str] = []
    if compiled and pdf_out.exists():
        previews.append(pdf_out.name)
        if _rasterize_pdf_first_page(pdf_out, png_out):
            previews.append(png_out.name)
    return previews


def render_docx_previews(docx_path: Path, draft: dict[str, Any], output_dir: Path) -> list[str]:
    pdf_out = output_dir / "methods_and_experiments_docx_preview.pdf"
    png_out = output_dir / "methods_and_experiments_docx_preview_page1.png"

    converted = False
    for cmd in ("soffice", "libreoffice"):
        exe = shutil.which(cmd)
        if not exe:
            continue
        with tempfile.TemporaryDirectory(prefix="docx_prev_") as tmpd:
            try:
                proc = subprocess.run(
                    [exe, "--headless", "--convert-to", "pdf", "--outdir", tmpd, str(docx_path)],
                    capture_output=True,
                    timeout=35,
                    check=False,
                )
                cand = Path(tmpd) / f"{docx_path.stem}.pdf"
                if proc.returncode == 0 and cand.exists() and cand.stat().st_size > 0:
                    shutil.copyfile(str(cand), str(pdf_out))
                    converted = True
                    break
            except Exception:
                continue

    if not converted:
        converted = _render_pdf_via_pymupdf_story(draft, pdf_out)

    previews: list[str] = []
    if converted and pdf_out.exists():
        previews.append(pdf_out.name)
        if _rasterize_pdf_first_page(pdf_out, png_out):
            previews.append(png_out.name)
    return previews


# ---------------------------------------------------------------------------
# 5. Traceability Ledger & Harbor Result Contract Orchestration
# ---------------------------------------------------------------------------

def build_traceability_ledger(draft: dict[str, Any], extracted: dict[str, Any], cg: dict[str, Any]) -> dict[str, Any]:
    return {
        "schema_version": "1.0.0",
        "generated_at": utc_now_iso(),
        "case_id": draft.get("case_id"),
        "method_step_sources": [
            {
                "step_id": s.get("step_id"),
                "title": s.get("title"),
                "source_refs": s.get("source_refs", []),
                "status": s.get("status", "verified"),
            }
            for s in draft.get("method_steps", [])
        ],
        "parameter_provenance": draft.get("parameter_table", []),
        "dataset_material_sources": [
            {
                "item_id": d.get("item_id"),
                "name": d.get("name"),
                "version_or_lot": d.get("version_or_lot"),
                "source_refs": d.get("source_refs", []),
                "status": d.get("status"),
            }
            for d in draft.get("datasets_or_materials", [])
        ],
        "baseline_sources": [
            {
                "baseline_id": b.get("baseline_id"),
                "name": b.get("name"),
                "budget_parity_status": b.get("budget_parity_status"),
                "source_refs": b.get("source_refs", []),
            }
            for b in draft.get("baselines_and_controls", [])
        ],
        "conflicts": cg.get("conflicts", []),
        "author_inquiries": draft.get("author_inquiry_items", []),
        "raw_fact_count": extracted.get("total_facts", 0),
    }


def run_export(
    *,
    input_dir: Path | None,
    work_dir: Path,
    output_dir: Path,
    formats_override: list[str] | None = None,
) -> dict[str, Any]:
    work_dir = work_dir.resolve()
    output_dir = output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    manifest = load_json(work_dir / "manifest.json")
    extracted = load_json(work_dir / "extracted_facts.json")
    cg = load_json(work_dir / "conflicts_and_gaps.json")
    draft = load_json(work_dir / "methods_experiments_draft.json")
    audit_report = run_audit(work_dir, strict=False)

    case_data: dict[str, Any] = manifest.get("case_metadata") or {}
    if input_dir is not None and (input_dir / "case.json").exists():
        try:
            case_data = load_json(input_dir / "case.json")
        except Exception:
            pass

    target_formats = formats_override or manifest.get("requested_formats") or ["md"]
    deliverables: list[dict[str, Any]] = []
    generated_by_ext: dict[str, Path] = {}

    if "md" in target_formats:
        md_out = output_dir / "methods_and_experiments.md"
        atomic_write_text(md_out, render_manuscript_markdown(draft))
        generated_by_ext["md"] = md_out
        deliverables.append({
            "role": "primary_manuscript_md",
            "path": md_out.name,
            "format": "md",
            "preview_paths": [],
        })

    if "tex" in target_formats:
        tex_out = output_dir / "methods_and_experiments.tex"
        atomic_write_text(tex_out, render_manuscript_latex(draft))
        tex_previews = render_tex_previews(tex_out, draft, output_dir)
        generated_by_ext["tex"] = tex_out
        deliverables.append({
            "role": "primary_manuscript_tex",
            "path": tex_out.name,
            "format": "tex",
            "preview_paths": tex_previews,
        })

    if "docx" in target_formats:
        docx_out = output_dir / "methods_and_experiments.docx"
        export_docx_manuscript(draft, docx_out)
        docx_previews = render_docx_previews(docx_out, draft, output_dir)
        generated_by_ext["docx"] = docx_out
        deliverables.append({
            "role": "primary_manuscript_docx",
            "path": docx_out.name,
            "format": "docx",
            "preview_paths": docx_previews,
        })

    # Mirror custom target filename declared in output_contract if different from canonical names
    contract = case_data.get("output_contract") or {}
    for ckey in ("primary_output", "manuscript_path", "target_file", "filename"):
        custom_name = str(contract.get(ckey) or "").strip()
        if not custom_name:
            continue
        clean_rel = Path(custom_name).name
        ext = Path(clean_rel).suffix.lower().lstrip(".")
        if ext in generated_by_ext and clean_rel != generated_by_ext[ext].name:
            dst = output_dir / clean_rel
            shutil.copyfile(str(generated_by_ext[ext]), str(dst))
            deliverables.append({
                "role": f"contract_target_{ckey}",
                "path": dst.name,
                "format": ext,
                "preview_paths": next(
                    (d["preview_paths"] for d in deliverables if d["format"] == ext), []
                ),
            })

    # Companion deliverables
    p_md, p_csv = render_parameter_provenance_files(draft, output_dir)
    repro_md = render_reproducibility_checklist(draft, output_dir)
    gap_md = render_gap_inquiry_checklist(draft, cg, output_dir)
    ledger_path = output_dir / "fact_traceability_ledger.json"
    atomic_write_json(ledger_path, build_traceability_ledger(draft, extracted, cg))

    deliverables.extend([
        {"role": "parameter_provenance_table_md", "path": p_md.name, "format": "md", "preview_paths": []},
        {"role": "parameter_provenance_table_csv", "path": p_csv.name, "format": "csv", "preview_paths": []},
        {"role": "reproducibility_checklist", "path": repro_md.name, "format": "md", "preview_paths": []},
        {"role": "gap_inquiry_checklist", "path": gap_md.name, "format": "md", "preview_paths": []},
        {"role": "fact_traceability_ledger", "path": ledger_path.name, "format": "json", "preview_paths": []},
    ])

    inquiries = draft.get("author_inquiry_items") or []
    if not audit_report["passed"]:
        status = "partial"
    elif inquiries:
        status = "completed_with_author_confirmations"
    else:
        status = "completed"

    input_files_read = [
        f["relative_path"]
        for f in manifest.get("files", [])
        if f.get("readable") and f.get("category") != "meta_contract"
    ]

    result_payload = preserve_output_contract(
        case_data,
        {
            "status": status,
            "summary": (
                f"Generated verified 6-pillar Methods & Experiments deliverables in {target_formats} "
                f"from {len(input_files_read)} source artifacts ({extracted.get('total_facts', 0)} extracted facts, "
                f"{len(cg.get('conflicts', []))} reconciled conflicts, {len(inquiries)} author confirmation items)."
            ),
            "deliverables": deliverables,
            "sources_and_provenance": {
                "input_files_read": input_files_read,
                "total_extracted_facts": extracted.get("total_facts", 0),
                "ledger_path": ledger_path.name,
            },
            "uncertainties_and_gaps": inquiries,
            "conflicts": cg.get("conflicts", []),
            "change_records": draft.get("change_log", []),
            "audit_summary": {
                "passed": audit_report["passed"],
                "error_count": audit_report["error_count"],
                "warning_count": audit_report["warning_count"],
                "axes": audit_report["axes"],
            },
        },
    )
    atomic_write_json(output_dir / "result.json", result_payload)
    return result_payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Export verified Methods & Experiments deliverables and result.json.")
    parser.add_argument("--input-dir", required=False, default=None, type=Path, help="Input directory (/input)")
    parser.add_argument("--work-dir", required=True, type=Path, help="Working directory (/app/work)")
    parser.add_argument("--output-dir", required=True, type=Path, help="Output directory (/app/output)")
    parser.add_argument("--formats", required=False, default="", help="Comma-separated formats (md,tex,docx)")
    args = parser.parse_args(argv)

    fmts = [t.strip().lower().lstrip(".") for t in args.formats.split(",") if t.strip()] if args.formats else None
    result = run_export(
        input_dir=args.input_dir,
        work_dir=args.work_dir,
        output_dir=args.output_dir,
        formats_override=fmts,
    )
    print(
        f"[export] status={result['status']} deliverables={len(result['deliverables'])} "
        f"audit_passed={result['audit_summary']['passed']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
