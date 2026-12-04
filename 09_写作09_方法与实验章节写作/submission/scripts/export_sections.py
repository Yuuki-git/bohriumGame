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

from audit_methods_experiments import render_audit_report_markdown, run_audit
from common import (
    _enforce_compact_result_json,
    atomic_write_json,
    atomic_write_text,
    build_document_structure,
    build_verification,
    extract_explicit_output_filenames,
    find_contract_placeholder_leaks,
    import_pymupdf_safe,
    input_parse_status,
    load_json,
    normalize_output_path,
    preserve_output_contract,
    read_text_resilient,
    synchronize_audit_aliases,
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


def render_parameter_provenance_files(
    draft: dict[str, Any],
    output_dir: Path,
    audit_report: dict[str, Any] | None = None,
) -> tuple[Path, Path]:
    """Write parameter_provenance_table.md and parameter_provenance_table.csv."""
    md_path = output_dir / "parameter_provenance_table.md"
    csv_path = output_dir / "parameter_provenance_table.csv"
    rows = draft.get("parameter_table", [])

    failed_param_codes: dict[int, list[str]] = {}
    if isinstance(audit_report, dict):
        for finding in audit_report.get("findings", []):
            if (
                finding.get("severity") in ("CRITICAL", "ERROR")
                and finding.get("axis") == "ZERO_FABRICATED_PARAMETERS_AND_PROVENANCE"
            ):
                m_idx = re.match(r"^parameter_table\[(\d+)\]", str(finding.get("location") or ""))
                if m_idx:
                    failed_param_codes.setdefault(int(m_idx.group(1)), []).append(
                        str(finding.get("code") or "AUDIT_ERROR")
                    )

    exported_rows: list[dict[str, Any]] = []
    for idx, r in enumerate(rows):
        row_out = dict(r)
        if idx in failed_param_codes and row_out.get("status") == "verified":
            codes_str = ", ".join(dict.fromkeys(failed_param_codes[idx]))
            row_out["status"] = "unverified_audit_failed"
            existing_note = str(row_out.get("notes") or "").strip()
            audit_note = f"[AUDIT_FAILED: {codes_str}]"
            row_out["notes"] = f"{existing_note} {audit_note}".strip() if existing_note else audit_note
        exported_rows.append(row_out)

    headers = [
        "param_id", "canonical_key", "name", "symbol", "value",
        "unit", "target_scope", "fact_id", "source_locator", "conflict_id", "status", "notes",
    ]
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(headers)
    for r in exported_rows:
        writer.writerow([r.get(h, "") for h in headers])
    atomic_write_text(csv_path, buf.getvalue())

    md_lines = [
        "# Parameter & Provenance Table",
        "",
        "| ID | Canonical Key | Name | Symbol | Value | Unit | Scope | Fact ID | Source Locator | Conflict ID | Status | Notes |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for r in exported_rows:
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
    normal_style._element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), "SimSun")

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
        pymupdf = import_pymupdf_safe()
        with pymupdf.open(str(pdf_path)) as doc:
            if not doc:
                return False
            pix = doc[0].get_pixmap(dpi=150)
            pix.save(str(png_path))
        return png_path.exists() and png_path.stat().st_size > 0
    except Exception:
        return False


def _render_pdf_via_pymupdf_story(draft: dict[str, Any], pdf_path: Path) -> bool:
    try:
        pymupdf = import_pymupdf_safe()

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

        with pymupdf.open("pdf", bio.getvalue()) as doc:
            if hasattr(doc, "subset_fonts"):
                doc.subset_fonts()
            doc.save(str(pdf_path), deflate=True)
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


def _build_methods_and_experiments_slices(draft: dict[str, Any], full_md: str) -> tuple[str, str, list[dict[str, Any]]]:
    """Build clean methods_draft, experiments_draft, and structured sections summary for semantic output_contract mapping."""
    prose = draft.get("prose_sections") or {}
    is_zh = draft.get("language") == "zh"
    L = _labels(is_zh)

    m_lines = [f"## {L['sec1']}", "", str(prose.get("methods_overview_and_steps") or "").strip(), ""]
    for step in draft.get("method_steps", []):
        m_lines.append(
            f"- **{step.get('step_id', '')}: {step.get('title', '')}** — "
            f"{step.get('inputs', '')} -> {step.get('operation', '')} -> {step.get('outputs', '')} "
            f"[{step.get('criterion_or_check', '')}]"
        )
    methods_draft = "\n".join(m_lines).strip()

    e_parts = [
        f"## {L['sec2']}\n\n{str(prose.get('experimental_setup_and_regimes') or '').strip()}",
        f"## {L['sec4']}\n\n{str(prose.get('datasets_or_materials_description') or '').strip()}",
        f"## {L['sec5']}\n\n{str(prose.get('baselines_metrics_and_protocol') or '').strip()}",
        f"## {L['sec6']}\n\n{str(prose.get('reproducibility_and_limitations_prose') or '').strip()}",
    ]
    experiments_draft = "\n\n".join(p for p in e_parts if p).strip()

    section_inputs = (
        ("sec1", "methods_overview_and_steps", len(draft.get("method_steps", []))),
        ("sec2", "experimental_setup_and_regimes", 3),
        ("sec3", "parameter_table", len(draft.get("parameter_table", []))),
        ("sec4", "datasets_or_materials_description", len(draft.get("datasets_or_materials", []))),
        ("sec5", "baselines_metrics_and_protocol", len(draft.get("baselines_and_controls", []))),
        ("sec6", "reproducibility_and_limitations_prose",
         len((draft.get("reproducibility_and_limitations") or {}).get("concrete_limitations") or [])),
        ("sec7", "author_inquiry_items", len(draft.get("author_inquiry_items", []))),
    )
    headings = {L[section_id]: (section_id, key, count) for section_id, key, count in section_inputs}
    heading_re = re.compile(r"^## (" + "|".join(map(re.escape, headings)) + r")[ \t]*$", re.MULTILINE)
    positions = list(heading_re.finditer(full_md))
    sections = []
    for index, match in enumerate(positions):
        title = match.group(1)
        section_id, prose_key, item_count = headings[title]
        end = positions[index + 1].start() if index + 1 < len(positions) else len(full_md)
        body = full_md[match.end():end].strip()
        sections.append({
            "section_id": section_id,
            "title": title,
            "prose_key": prose_key,
            "item_count": item_count,
            "char_count": len(body),
            "word_count": len(re.findall(r"[\u4e00-\u9fff]|[A-Za-z0-9]+(?:[-'][A-Za-z0-9]+)*", body)),
        })
    return methods_draft, experiments_draft, sections


def _load_optional_json(path: Path, default: Any) -> Any:
    if path.exists():
        try:
            return load_json(path)
        except Exception:
            return default
    return default


def run_export(
    *,
    input_dir: Path | None,
    work_dir: Path,
    output_dir: Path,
    formats_override: list[str] | None = None,
    contract_values_path: Path | None = None,
) -> dict[str, Any]:
    """Non-blocking exporter: ALWAYS writes real deliverables, audit_report.md, and compact contract-valid result.json."""
    work_dir = work_dir.resolve()
    output_dir = output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    manifest = _load_optional_json(work_dir / "manifest.json", {"case_id": "unknown_case", "files": [], "requested_formats": ["md"]})
    extracted = _load_optional_json(work_dir / "extracted_facts.json", {"total_facts": 0, "facts": []})
    cg = _load_optional_json(work_dir / "conflicts_and_gaps.json", {"conflicts": [], "missing_gaps": [], "conflict_count": 0, "gap_count": 0})
    draft = load_json(work_dir / "methods_experiments_draft.json")
    audit_report = run_audit(work_dir, strict=False, input_dir=input_dir)

    case_data: dict[str, Any] = manifest.get("case_metadata") or {}
    task_text: str = str(manifest.get("task_instructions") or "")
    if input_dir is not None:
        if (input_dir / "case.json").exists():
            current_case = _load_optional_json(input_dir / "case.json", None)
            if isinstance(current_case, dict):
                case_data = current_case
        if (input_dir / "task.md").exists():
            decoded_task, _, _ = read_text_resilient(input_dir / "task.md")
            if decoded_task:
                task_text = decoded_task

    # Load optional --contract-values JSON (or work_dir/contract_values.json fallback)
    contract_values: dict[str, Any] | None = None
    cv_source = contract_values_path if contract_values_path is not None else (work_dir / "contract_values.json")
    if cv_source.exists():
        loaded_cv = _load_optional_json(cv_source, None)
        if isinstance(loaded_cv, dict):
            contract_values = loaded_cv

    input_file_names = {f["relative_path"] for f in manifest.get("files", [])}
    explicit_filenames = extract_explicit_output_filenames(case_data, task_text, excluded_names=input_file_names)

    target_formats = list(formats_override or manifest.get("requested_formats") or ["md"])
    for fname in explicit_filenames:
        ext = Path(fname).suffix.lower().lstrip(".")
        if ext in ("md", "tex", "docx") and ext not in target_formats:
            target_formats.append(ext)
    if "md" not in target_formats:
        # Always keep canonical Markdown manuscript available as human-readable & compact fallback reference
        target_formats.insert(0, "md")

    deliverables: list[dict[str, Any]] = []
    registered_paths: set[str] = set()
    export_warnings: list[dict[str, str]] = []

    def _register_deliverable(role: str, path_name: str, fmt: str, previews: list[str] | None = None) -> None:
        if path_name in registered_paths:
            return
        registered_paths.add(path_name)
        deliverables.append({
            "role": role,
            "path": path_name,
            "format": fmt,
            "preview_paths": list(previews or []),
        })

    generated_by_ext: dict[str, Path] = {}
    full_md_text = render_manuscript_markdown(draft)

    if "md" in target_formats:
        md_out = output_dir / "methods_and_experiments.md"
        atomic_write_text(md_out, full_md_text)
        generated_by_ext["md"] = md_out
        _register_deliverable("primary_manuscript_md", md_out.name, "md")

    if "tex" in target_formats:
        tex_out = output_dir / "methods_and_experiments.tex"
        atomic_write_text(tex_out, render_manuscript_latex(draft))
        tex_previews = render_tex_previews(tex_out, draft, output_dir)
        generated_by_ext["tex"] = tex_out
        _register_deliverable("primary_manuscript_tex", tex_out.name, "tex", tex_previews)

    if "docx" in target_formats:
        docx_out = output_dir / "methods_and_experiments.docx"
        try:
            export_docx_manuscript(draft, docx_out)
            docx_previews = render_docx_previews(docx_out, draft, output_dir)
            generated_by_ext["docx"] = docx_out
            _register_deliverable("primary_manuscript_docx", docx_out.name, "docx", docx_previews)
        except Exception as exc:
            export_warnings.append({
                "category": "export_fallback",
                "severity": "warning",
                "description": f"DOCX export fallback triggered: {exc}",
            })

    # Companion deliverables (always emitted non-blockingly)
    p_md, p_csv = render_parameter_provenance_files(draft, output_dir, audit_report=audit_report)
    repro_md = render_reproducibility_checklist(draft, output_dir)
    gap_md = render_gap_inquiry_checklist(draft, cg, output_dir)
    audit_md_out = output_dir / "audit_report.md"
    atomic_write_text(audit_md_out, render_audit_report_markdown(audit_report, cg=cg))
    ledger_path = output_dir / "fact_traceability_ledger.json"
    atomic_write_json(ledger_path, build_traceability_ledger(draft, extracted, cg))

    _register_deliverable("parameter_provenance_table_md", p_md.name, "md")
    _register_deliverable("parameter_provenance_table_csv", p_csv.name, "csv")
    _register_deliverable("reproducibility_checklist", repro_md.name, "md")
    _register_deliverable("gap_inquiry_checklist", gap_md.name, "md")
    _register_deliverable("audit_report_md", audit_md_out.name, "md")
    _register_deliverable("fact_traceability_ledger", ledger_path.name, "json")

    # Mirror EVERY explicit deliverable filename requested in case.json or task.md
    for req_name in explicit_filenames:
        clean_rel = normalize_output_path(req_name)
        if clean_rel is None or clean_rel in registered_paths:
            continue
        low = Path(clean_rel).stem.lower()
        ext = Path(clean_rel).suffix.lower().lstrip(".")
        dst = output_dir / clean_rel
        if not dst.resolve().is_relative_to(output_dir):
            export_warnings.append({"file": clean_rel, "reason": "Requested mirror resolves outside the output directory."})
            continue
        src_path: Path | None = None
        previews_for_mirror: list[str] = []

        if ext == "md":
            if any(k in low for k in ("repro", "复现")):
                src_path = repro_md
            elif any(k in low for k in ("gap", "inquir", "confirm", "缺口", "追问", "确认")):
                src_path = gap_md
            elif (
                any(k in low for k in ("param", "参数"))
                and (
                    any(k in low for k in ("table", "provenance", "表"))
                    or not re.search(r"(?:^|[^a-z])(?:methods?|experiments?)(?:[^a-z]|$)|方法|实验", low)
                )
            ):
                src_path = p_md
            elif any(k in low for k in ("audit", "审计", "核验")):
                src_path = audit_md_out
            else:
                src_path = generated_by_ext.get("md")
        elif ext in ("tex", "docx"):
            src_path = generated_by_ext.get(ext)
            previews_for_mirror = next((d["preview_paths"] for d in deliverables if d["format"] == ext), [])
        elif ext == "csv":
            src_path = p_csv
        elif ext == "json":
            if any(k in low for k in ("audit", "审计")):
                src_path = work_dir / "audit_report.json"
            else:
                src_path = ledger_path

        if src_path is not None and src_path.exists():
            try:
                if src_path.resolve() != dst.resolve():
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(src_path, dst)
            except OSError as exc:
                export_warnings.append({"file": clean_rel, "reason": f"Requested mirror could not be written: {exc}"})
            else:
                _register_deliverable(f"requested_target_{ext}", clean_rel, ext, previews_for_mirror)

    inquiries = draft.get("author_inquiry_items") or []
    hard_findings = [f for f in audit_report.get("findings", []) if f.get("severity") in ("CRITICAL", "ERROR")]
    input_files_read = list(dict.fromkeys([
        f["relative_path"] for f in manifest.get("files", [])
        if f.get("readable") and f.get("category") != "meta_contract"
    ] + [f["source_file"] for f in extracted.get("facts", []) if f.get("source_file")]))
    parse_status = extracted.get("parse_status") or input_parse_status(
        bool(input_files_read), cg.get("extraction_warnings", []),
    )

    if not audit_report["passed"]:
        status = "partial"
    elif parse_status == "failed":
        status = "blocked"
    elif inquiries or cg.get("missing_gaps") or export_warnings:
        status = "completed_with_author_confirmations"
    else:
        status = "completed"

    manual_review_items: list[dict[str, Any]] = list(inquiries)
    for hf in hard_findings:
        manual_review_items.append({
            "category": "unresolved_audit_finding",
            "severity": hf.get("severity", "ERROR").lower(),
            "code": hf.get("code", ""),
            "location": hf.get("location", ""),
            "description": hf.get("message", ""),
            "question_for_author": hf.get("remediation", ""),
        })
    manual_review_items.extend(export_warnings)

    summary_text = (
        f"Exported 6-pillar Methods & Experiments deliverables in {target_formats} "
        f"from {len(input_files_read)} source artifacts ({extracted.get('total_facts', 0)} extracted facts, "
        f"{len(cg.get('conflicts', []))} reconciled conflicts, {len(inquiries)} author confirmation items; "
        f"audit errors={audit_report['error_count']}, warnings={audit_report['warning_count']})."
    )
    audit_summary_obj = {
        "passed": audit_report["passed"],
        "critical_count": audit_report.get("critical_count", 0),
        "error_count": audit_report["error_count"],
        "warning_count": audit_report["warning_count"],
        "four_pillar_summary": audit_report.get("four_pillar_summary", {}),
        "axes": audit_report["axes"],
    }
    sources_obj = {
        "input_files_read": input_files_read,
        "total_extracted_facts": extracted.get("total_facts", 0),
        "ledger_path": ledger_path.name,
    }

    methods_draft, experiments_draft, sections_meta = _build_methods_and_experiments_slices(draft, full_md_text)
    rl_block = draft.get("reproducibility_and_limitations") or {}
    verdict_val = "pass" if audit_report["passed"] else "fail"
    document_structure = build_document_structure(
        input_files_read,
        sections=sections_meta,
        aligned_hyperparameter_count=audit_report["aligned_hyperparameter_count"],
        conflict_count=len(cg.get("conflicts", [])),
        gap_count=len(cg.get("missing_gaps", [])),
    )
    missing_information = [
        f"{gap['gap_id']}: {gap['description']}" for gap in cg.get("missing_gaps", [])
    ] + [item["description"] for item in manual_review_items if item.get("description")]
    missing_information.extend(f"{item['file']}: {item['reason']}" for item in export_warnings)
    if parse_status == "failed":
        missing_information.append("No source material could be parsed.")

    contract = case_data.get("output_contract")
    primary_hint = (contract.get("primary_output") if isinstance(contract, dict) else None) or case_data.get("primary_output")
    primary_name = normalize_output_path(primary_hint) if isinstance(primary_hint, str) else None
    if primary_name not in registered_paths:
        primary_name = next(d["path"] for d in deliverables if d["role"].startswith("primary_manuscript"))
    verification = build_verification(audit_report)

    evidence_locations: list[dict[str, Any]] = []
    seen_ev_locs: set[str] = set()
    for fact in extracted.get("facts", []):
        loc = str(fact.get("locator") or fact.get("source_file") or "").strip()
        if not loc or loc in seen_ev_locs:
            continue
        seen_ev_locs.add(loc)
        evidence_locations.append({
            "fact_id": fact.get("fact_id", ""),
            "source_id": fact.get("source_file", ""),
            "locator": loc,
            "location_type": fact.get("location_type", ""),
            "page": fact.get("page"),
            "quote": str(fact.get("snippet") or fact.get("value") or "")[:200],
        })
        if len(evidence_locations) >= 30:
            break
    if not evidence_locations:
        for row in draft.get("parameter_table", []):
            loc = str(row.get("source_locator") or "").strip()
            if loc and loc not in seen_ev_locs:
                seen_ev_locs.add(loc)
                evidence_locations.append({
                    "param_id": row.get("param_id", ""),
                    "source_id": loc.split(":", 1)[0].split("#", 1)[0],
                    "locator": loc,
                    "quote": f"{row.get('name', '')}={row.get('value', '')} {row.get('unit', '')}".strip(),
                })

    param_table_rows = draft.get("parameter_table", [])
    unreported_items = inquiries if inquiries else list(cg.get("missing_gaps", []))

    semantic_pool: dict[str, Any] = {
        "methods_draft": methods_draft,
        "experiments_draft": experiments_draft,
        "manuscript": full_md_text,
        "sections": sections_meta,
        "method_steps": draft.get("method_steps", []),
        "experimental_setup": draft.get("experimental_setup", {}),
        "parameter_table": param_table_rows,
        "parameters": param_table_rows,
        "parameter_count": len(param_table_rows),
        "fact_count": int(extracted.get("total_facts", 0)),
        "datasets": draft.get("datasets_or_materials", []),
        "baselines": draft.get("baselines_and_controls", []),
        "reproducibility_checklist": rl_block.get("reproducibility_checklist") or {},
        "limitations": rl_block.get("concrete_limitations") or [],
        "gap_inquiries": inquiries,
        "gaps": inquiries,
        "unreported": unreported_items,
        "manual_review_items": manual_review_items,
        "uncertainty": manual_review_items,
        "conflicts": cg.get("conflicts", []),
        "audit_summary": audit_summary_obj,
        "audit_passed": bool(audit_report["passed"]),
        "verdict": verdict_val,
        "deliverables": deliverables,
        "artifacts": deliverables,
        "output_files": [d["path"] for d in deliverables],
        "primary_output": primary_name,
        "output_contract_integrity": verification["output_contract_integrity"],
        "verification_status": verification["status"],
        "evidence_locations": evidence_locations,
        "sources": sources_obj,
        "change_records": draft.get("change_log", []),
        "summary": summary_text,
    }

    result_payload = preserve_output_contract(
        case_data,
        {
            "case_id": manifest["case_id"],
            "status": status,
            "case_status": status,
            "parse_status": parse_status,
            "missing_information": list(dict.fromkeys(missing_information)),
            "verification": verification,
            "document_structure": document_structure,
            "summary": summary_text,
            "deliverables": deliverables,
            "sources_and_provenance": sources_obj,
            "uncertainty": manual_review_items,
            "manual_review_items": manual_review_items,
            "uncertainties_and_gaps": inquiries,
            "conflicts": cg.get("conflicts", []),
            "change_records": draft.get("change_log", []),
            "audit_summary": audit_summary_obj,
            "audit_passed": audit_report["passed"],
        },
        contract_values=contract_values,
        semantic_pool=semantic_pool,
    )
    contract_leaks = find_contract_placeholder_leaks(case_data, result_payload)
    contract_leaks.extend(
        f"Requested deliverable was not exported: {name}" for name in explicit_filenames if name not in registered_paths
    )
    verification = build_verification(audit_report, contract_leaks)
    result_payload["verification"] = verification
    result_payload["audit_summary"]["contract_placeholder_leaks"] = contract_leaks
    result_payload["missing_information"].extend(contract_leaks)
    if verification["status"] == "fail":
        result_payload.update(status="partial", case_status="partial")
        result_payload["audit_summary"]["passed"] = False
    synchronize_audit_aliases(case_data, result_payload)
    result_payload = _enforce_compact_result_json(result_payload)
    atomic_write_json(output_dir / "result.json", result_payload)
    return result_payload


def add_export_validation_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--strict", action="store_true", help="Exit 1 on hard audit or output contract failure")
    parser.add_argument("--allow-partial", action="store_true", help="Keep exit 0 for a partial export")


def export_exit_code(result: dict[str, Any], args: argparse.Namespace) -> int:
    return int(args.strict and not args.allow_partial and result["verification"]["status"] == "fail")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Non-blocking exporter for Methods & Experiments deliverables and result.json.")
    parser.add_argument("--input-dir", required=False, default=None, type=Path, help="Input directory (/input)")
    parser.add_argument("--work-dir", required=True, type=Path, help="Working directory (/app/work)")
    parser.add_argument("--output-dir", required=True, type=Path, help="Output directory (/app/output)")
    parser.add_argument("--formats", required=False, default="", help="Comma-separated formats (md,tex,docx)")
    parser.add_argument(
        "--contract-values",
        required=False,
        default=None,
        type=Path,
        help="Optional JSON file overriding bespoke output_contract top-level fields",
    )
    add_export_validation_args(parser)
    args = parser.parse_args(argv)

    fmts = [t.strip().lower().lstrip(".") for t in args.formats.split(",") if t.strip()] if args.formats else None
    result = run_export(
        input_dir=args.input_dir,
        work_dir=args.work_dir,
        output_dir=args.output_dir,
        formats_override=fmts,
        contract_values_path=args.contract_values,
    )
    print(
        f"[export] status={result['status']} deliverables={len(result['deliverables'])} "
        f"audit_passed={result['audit_summary']['passed']}"
    )
    return export_exit_code(result, args)


if __name__ == "__main__":
    raise SystemExit(main())
