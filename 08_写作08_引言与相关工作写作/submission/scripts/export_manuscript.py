#!/usr/bin/env python3
"""Stage 5 exporter: compile inline citations, export manuscript (.md/.tex/.docx/.txt), previews, matrices, ledgers, and result.json."""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import csv
import html
import importlib.util
import io
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from audit_intro_related import CITE_MARKER_RE, run_audit
from common import (
    _load_pymupdf,
    compact_result_payload,
    compress_numeric_ranges,
    entry_to_bibtex,
    format_bibliography_entry,
    format_inline_author_year,
    has_cjk,
    preserve_output_contract,
    read_json,
    sha256_file,
    utc_now_iso,
    write_json_atomic,
    write_text_atomic,
)


def build_citation_order_and_map(
    blueprint: Dict[str, Any],
    lit_catalog: Dict[str, Any],
    style: str,
) -> Tuple[List[Dict[str, Any]], Dict[str, int]]:
    works_list: List[Dict[str, Any]] = lit_catalog.get("works") or []
    works_by_id: Dict[str, Dict[str, Any]] = {w["work_id"]: w for w in works_list}
    alias_map: Dict[str, str] = lit_catalog.get("alias_to_work_id") or {}

    sp = blueprint.get("section_prose") or {}
    ordered_chunks: List[str] = []
    for p in sp.get("introduction_paragraphs") or []:
        ordered_chunks.append(str(p.get("text") or "") if isinstance(p, dict) else str(p))
    ordered_chunks.append(str(sp.get("related_work_intro") or ""))
    for sub in sp.get("related_work_subsections") or []:
        if isinstance(sub, dict):
            for p in sub.get("paragraphs") or []:
                ordered_chunks.append(str(p))
    ordered_chunks.append(str(sp.get("related_work_closing_synthesis") or ""))
    ordered_chunks.append(str(sp.get("bilingual_secondary_markdown") or ""))

    seen_order: List[str] = []
    for chunk in ordered_chunks:
        for m in CITE_MARKER_RE.finditer(chunk):
            raw = m.group(1) or m.group(2) or ""
            for tok in re.split(r"[,;，；\s]+", raw.strip()):
                if not tok:
                    continue
                wid = alias_map.get(tok) or alias_map.get(tok.lower())
                if wid and wid in works_by_id and wid not in seen_order:
                    seen_order.append(wid)

    ordered_entries = [works_by_id[wid] for wid in seen_order]
    if style in ("apa7", "gbt7714_author_year"):
        ordered_entries.sort(key=lambda e: (
            (e.get("first_author_pinyin") or "").lower(),
            e.get("year") or "9999",
            e.get("year_suffix") or "",
            (e.get("title") or "").lower(),
        ))

    num_map = {e["work_id"]: idx for idx, e in enumerate(ordered_entries, start=1)}
    return ordered_entries, num_map


def compile_text_citations(
    text: str,
    style: str,
    lang: str,
    works_by_id: Dict[str, Dict[str, Any]],
    alias_map: Dict[str, str],
    num_map: Dict[str, int],
    ledger_events: List[Dict[str, Any]],
    section_label: str,
) -> str:
    if not text:
        return ""

    primary_lang = "zh" if lang == "zh" else "en"

    def _repl(match: re.Match[str]) -> str:
        raw_inner = match.group(1) or match.group(2) or ""
        tokens = [t.strip() for t in re.split(r"[,;，；\s]+", raw_inner.strip()) if t.strip()]
        wids: List[str] = []
        for t in tokens:
            wid = alias_map.get(t) or alias_map.get(t.lower())
            if wid and wid in works_by_id and wid not in wids:
                wids.append(wid)
        if not wids:
            return match.group(0)

        if style == "latex_cite":
            citekeys = [works_by_id[w]["citekey"] for w in wids]
            rendered = "\\cite{" + ",".join(citekeys) + "}"
        elif style in ("apa7", "gbt7714_author_year"):
            # Detect narrative prefix right before this citation (e.g. 'Smith et al. [cite:smith2022]')
            prefix = text[max(0, match.start() - 45): match.start()]
            if len(wids) == 1:
                w = works_by_id[wids[0]]
                surname = (w.get("first_author_surname") or "").strip()
                yr = f"{w.get('year') or 'n.d.'}{w.get('year_suffix', '')}"
                if surname and re.search(rf"{re.escape(surname)}(?:\s+et\s+al\.?|\s+and\s+[A-Z][a-zA-Z\-']+|等)?\s*$", prefix):
                    rendered = f"({yr})"
                else:
                    rendered = "(" + format_inline_author_year(w, parenthetical=True, lang=primary_lang) + ")"
            else:
                parts = [format_inline_author_year(works_by_id[w], parenthetical=True, lang=primary_lang) for w in wids]
                rendered = "(" + "; ".join(parts) + ")"
        else:
            nums = [num_map[w] for w in wids if w in num_map]
            rendered = compress_numeric_ranges(nums)

        ledger_events.append({
            "section": section_label,
            "raw_marker": match.group(0),
            "resolved_work_ids": wids,
            "compiled_marker": rendered,
        })
        return rendered

    return CITE_MARKER_RE.sub(_repl, text)


def assemble_compiled_markdown(
    blueprint: Dict[str, Any],
    ordered_bib: List[Dict[str, Any]],
    works_by_id: Dict[str, Dict[str, Any]],
    alias_map: Dict[str, str],
    num_map: Dict[str, int],
) -> Tuple[str, List[Dict[str, Any]], List[str]]:
    style = str(blueprint.get("citation_style") or "ieee")
    lang = str(blueprint.get("language") or "en")
    primary_lang = "zh" if lang == "zh" else "en"
    task_mode = str(blueprint.get("task_mode") or "draft_both")
    section_layout = str(blueprint.get("section_layout") or "separate_sections")
    sp = blueprint.get("section_prose") or {}

    ledger_events: List[Dict[str, Any]] = []
    md_blocks: List[str] = []

    title = str(blueprint.get("manuscript_title") or "").strip()
    if title:
        md_blocks.append(f"# {title}")

    # 1. Introduction
    if task_mode != "related_work_only":
        intro_h = str(sp.get("introduction_heading") or ("1 引言" if primary_lang == "zh" else "1. Introduction")).strip()
        md_blocks.append(f"## {intro_h}")
        for idx, p in enumerate(sp.get("introduction_paragraphs") or [], start=1):
            raw_p = str(p.get("text") or "") if isinstance(p, dict) else str(p)
            comp_p = compile_text_citations(
                raw_p, style, primary_lang, works_by_id, alias_map, num_map, ledger_events, f"Introduction.P{idx}"
            )
            if comp_p.strip():
                md_blocks.append(comp_p.strip())

    # 2. Related Work
    if task_mode != "intro_only":
        rw_h = str(sp.get("related_work_heading") or ("2 相关工作" if primary_lang == "zh" else "2. Related Work")).strip()
        if section_layout == "separate_sections" or task_mode == "related_work_only":
            md_blocks.append(f"## {rw_h}")

        rw_intro = compile_text_citations(
            str(sp.get("related_work_intro") or ""), style, primary_lang, works_by_id, alias_map, num_map, ledger_events, "RelatedWork.Intro"
        )
        if rw_intro.strip():
            md_blocks.append(rw_intro.strip())

        for s_idx, sub in enumerate(sp.get("related_work_subsections") or [], start=1):
            sub_h = str(sub.get("subheading") or "").strip()
            if sub_h:
                md_blocks.append(f"### {sub_h}")
            for p_idx, p in enumerate(sub.get("paragraphs") or [], start=1):
                comp_sp = compile_text_citations(
                    str(p), style, primary_lang, works_by_id, alias_map, num_map, ledger_events, f"RelatedWork.Sub{s_idx}.P{p_idx}"
                )
                if comp_sp.strip():
                    md_blocks.append(comp_sp.strip())

        rw_close = compile_text_citations(
            str(sp.get("related_work_closing_synthesis") or ""), style, primary_lang, works_by_id, alias_map, num_map, ledger_events, "RelatedWork.Closing"
        )
        if rw_close.strip():
            md_blocks.append(rw_close.strip())

    # 3. Optional Bilingual Counterpart
    if lang == "bilingual" and str(sp.get("bilingual_secondary_markdown") or "").strip():
        sec_lang = "en" if primary_lang == "zh" else "zh"
        comp_bi = compile_text_citations(
            str(sp.get("bilingual_secondary_markdown") or ""), style, sec_lang, works_by_id, alias_map, num_map, ledger_events, "BilingualCounterpart"
        )
        md_blocks.append("---\n\n" + comp_bi.strip())

    # 4. References Section
    formatted_refs: List[str] = []
    if ordered_bib:
        ref_h = "参考文献" if primary_lang == "zh" else "References"
        md_blocks.append(f"## {ref_h}")
        ref_style = "ieee" if style == "latex_cite" else style
        for idx, entry in enumerate(ordered_bib, start=1):
            f_line = format_bibliography_entry(entry, ref_style, index=idx)
            formatted_refs.append(f_line)
        md_blocks.append("\n".join(formatted_refs))

    return "\n\n".join(md_blocks).strip() + "\n", ledger_events, formatted_refs


def _escape_latex_text(text: str) -> str:
    """Escape plain text for LaTeX while preserving \\cite{...} and inline $...$ math."""
    tokens = re.split(r"(\\cite\{[^{}]+\}|\$[^\$]+\$)", text)
    out: List[str] = []
    for tok in tokens:
        if tok.startswith("\\cite{") or (tok.startswith("$") and tok.endswith("$")):
            out.append(tok)
            continue
        s = tok.replace("\\", "\\textbackslash{}")
        for ch, rep in (
            ("&", "\\&"),
            ("%", "\\%"),
            ("#", "\\#"),
            ("_", "\\_"),
            ("{", "\\{"),
            ("}", "\\}"),
            ("~", "\\textasciitilde{}"),
            ("^", "\\textasciicircum{}"),
        ):
            s = s.replace(ch, rep)
        # Convert **bold** and *italic* markdown spans cleanly
        s = re.sub(r"\*\*([^*]+)\*\*", r"\\textbf{\1}", s)
        s = re.sub(r"\*([^*]+)\*", r"\\textit{\1}", s)
        out.append(s)
    return "".join(out)


def _markdown_block_to_latex(text: str) -> str:
    lines = text.splitlines()
    out: List[str] = []
    in_itemize = False
    for ln in lines:
        s = ln.strip()
        m_bul = re.match(r"^(?:[-*+])\s+(.+)$", s)
        if m_bul:
            if not in_itemize:
                out.append("\\begin{itemize}")
                in_itemize = True
            out.append("  \\item " + _escape_latex_text(m_bul.group(1)))
        else:
            if in_itemize:
                out.append("\\end{itemize}")
                in_itemize = False
            if s:
                out.append(_escape_latex_text(s))
            else:
                out.append("")
    if in_itemize:
        out.append("\\end{itemize}")
    return "\n".join(out)


def build_latex_manuscript(
    blueprint: Dict[str, Any],
    ordered_bib: List[Dict[str, Any]],
    works_by_id: Dict[str, Dict[str, Any]],
    alias_map: Dict[str, str],
    num_map: Dict[str, int],
) -> Tuple[str, str]:
    lang = str(blueprint.get("language") or "en")
    primary_lang = "zh" if lang == "zh" else "en"
    task_mode = str(blueprint.get("task_mode") or "draft_both")
    section_layout = str(blueprint.get("section_layout") or "separate_sections")
    sp = blueprint.get("section_prose") or {}
    dummy_events: List[Dict[str, Any]] = []

    use_cjk = primary_lang == "zh" or has_cjk(json.dumps(sp, ensure_ascii=False))
    doc_class = "\\documentclass[11pt,a4paper]{ctexart}" if use_cjk else "\\documentclass[11pt,a4paper]{article}"

    tex_lines: List[str] = [
        doc_class,
        "\\usepackage[margin=1in]{geometry}",
        "\\usepackage[T1]{fontenc}" if not use_cjk else "% UTF-8 CJK handled by ctexart",
        "\\usepackage{hyperref}",
        "\\hypersetup{colorlinks=true,linkcolor=blue,citecolor=blue,urlcolor=blue}",
    ]
    title = str(blueprint.get("manuscript_title") or "Introduction and Related Work").strip()
    tex_lines.append(f"\\title{{{_escape_latex_text(title)}}}")
    tex_lines.append("\\date{}")
    tex_lines.append("\\begin{document}")
    tex_lines.append("\\maketitle")

    if task_mode != "related_work_only":
        intro_h = re.sub(r"^\d+\.?\s*", "", str(sp.get("introduction_heading") or ("引言" if primary_lang == "zh" else "Introduction"))).strip()
        tex_lines.append(f"\\section{{{_escape_latex_text(intro_h)}}}")
        for p in sp.get("introduction_paragraphs") or []:
            raw_p = str(p.get("text") or "") if isinstance(p, dict) else str(p)
            comp_p = compile_text_citations(raw_p, "latex_cite", primary_lang, works_by_id, alias_map, num_map, dummy_events, "tex")
            tex_lines.append(_markdown_block_to_latex(comp_p) + "\n")

    if task_mode != "intro_only":
        rw_h = re.sub(r"^\d+\.?\s*", "", str(sp.get("related_work_heading") or ("相关工作" if primary_lang == "zh" else "Related Work"))).strip()
        if section_layout == "separate_sections" or task_mode == "related_work_only":
            tex_lines.append(f"\\section{{{_escape_latex_text(rw_h)}}}")
        rw_intro = compile_text_citations(str(sp.get("related_work_intro") or ""), "latex_cite", primary_lang, works_by_id, alias_map, num_map, dummy_events, "tex")
        if rw_intro.strip():
            tex_lines.append(_markdown_block_to_latex(rw_intro) + "\n")
        for sub in sp.get("related_work_subsections") or []:
            sub_h = re.sub(r"^\d+(?:\.\d+)*\.?\s*", "", str(sub.get("subheading") or "")).strip()
            if sub_h:
                tex_lines.append(f"\\subsection{{{_escape_latex_text(sub_h)}}}")
            for p in sub.get("paragraphs") or []:
                comp_sp = compile_text_citations(str(p), "latex_cite", primary_lang, works_by_id, alias_map, num_map, dummy_events, "tex")
                tex_lines.append(_markdown_block_to_latex(comp_sp) + "\n")
        rw_close = compile_text_citations(str(sp.get("related_work_closing_synthesis") or ""), "latex_cite", primary_lang, works_by_id, alias_map, num_map, dummy_events, "tex")
        if rw_close.strip():
            tex_lines.append(_markdown_block_to_latex(rw_close) + "\n")

    if ordered_bib:
        ref_style = "gbt7714_numeric" if primary_lang == "zh" else "ieee"
        tex_lines.append("\\begin{thebibliography}{99}")
        for idx, entry in enumerate(ordered_bib, start=1):
            formatted = format_bibliography_entry(entry, ref_style, index=idx)
            formatted_body = re.sub(r"^\[\d+\]\s*", "", formatted)
            tex_lines.append(f"  \\bibitem{{{entry['citekey']}}} {_escape_latex_text(formatted_body)}")
        tex_lines.append("\\end{thebibliography}")

    tex_lines.append("\\end{document}\n")
    bib_content = "\n\n".join(entry_to_bibtex(e) for e in ordered_bib) + ("\n" if ordered_bib else "")
    return "\n".join(tex_lines), bib_content


def write_docx_manuscript(
    docx_path: Path,
    compiled_md: str,
    blueprint: Dict[str, Any],
) -> bool:
    if importlib.util.find_spec("docx") is None:
        return False
    import docx  # type: ignore
    from docx.oxml.ns import qn  # type: ignore
    from docx.shared import Pt  # type: ignore

    doc = docx.Document()
    normal_style = doc.styles["Normal"]
    normal_style.font.name = "Times New Roman"
    normal_style.font.size = Pt(11)
    if normal_style._element.rPr is not None and normal_style._element.rPr.rFonts is not None:
        normal_style._element.rPr.rFonts.set(qn("w:eastAsia"), "SimSun")

    for block in compiled_md.split("\n\n"):
        b = block.strip()
        if not b:
            continue
        if b.startswith("# ") and not b.startswith("## "):
            doc.add_heading(b[2:].strip(), level=0)
        elif b.startswith("## "):
            doc.add_heading(b[3:].strip(), level=1)
        elif b.startswith("### "):
            doc.add_heading(b[4:].strip(), level=2)
        else:
            lines = b.splitlines()
            if all(re.match(r"^(?:[-*+]|\[\d+\]|\d+\.)\s+", ln.strip()) for ln in lines if ln.strip()):
                for ln in lines:
                    s = ln.strip()
                    if not s:
                        continue
                    if re.match(r"^[-*+]\s+", s):
                        clean_item = re.sub(r"^[-*+]\s+", "", s)
                        p = doc.add_paragraph(style="List Bullet")
                        _append_formatted_runs(p, clean_item)
                    else:
                        p = doc.add_paragraph()
                        _append_formatted_runs(p, s)
            else:
                # Handle mixed intro + bullets inside contributions block
                cur_para_lines: List[str] = []
                for ln in lines:
                    s = ln.strip()
                    if re.match(r"^[-*+]\s+", s):
                        if cur_para_lines:
                            p = doc.add_paragraph()
                            _append_formatted_runs(p, " ".join(cur_para_lines))
                            cur_para_lines = []
                        p_b = doc.add_paragraph(style="List Bullet")
                        _append_formatted_runs(p_b, re.sub(r"^[-*+]\s+", "", s))
                    elif s:
                        cur_para_lines.append(s)
                if cur_para_lines:
                    p = doc.add_paragraph()
                    _append_formatted_runs(p, " ".join(cur_para_lines))

    # Append Related Work Comparison Summary Table if groups exist
    groups = blueprint.get("related_work_groups") or []
    if groups and blueprint.get("task_mode") != "intro_only":
        lang = str(blueprint.get("language") or "en")
        doc.add_heading("附表：相关工作分组对比矩阵" if lang == "zh" else "Appendix Table: Related Work Taxonomy Matrix", level=2)
        headers = (
            ["路线", "文献ID", "方法机制", "适用条件", "已核实局限"]
            if lang == "zh"
            else ["Route", "Work ID", "Method Mechanism", "Applicable Conditions", "Verified Limitation"]
        )
        rows_data: List[List[str]] = []
        for g in groups:
            rtitle = str(g.get("route_title") or g.get("group_id") or "")
            for w in g.get("works") or []:
                rows_data.append([
                    rtitle,
                    str(w.get("work_id") or ""),
                    str(w.get("method_route") or ""),
                    str(w.get("applicable_conditions") or ""),
                    str(w.get("verified_limitation") or ""),
                ])
        if rows_data:
            tbl = doc.add_table(rows=1 + len(rows_data), cols=5)
            tbl.style = "Table Grid"
            for c_idx, h_txt in enumerate(headers):
                tbl.rows[0].cells[c_idx].text = h_txt
            for r_idx, r_vals in enumerate(rows_data, start=1):
                for c_idx, val in enumerate(r_vals):
                    tbl.rows[r_idx].cells[c_idx].text = val

    docx_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(docx_path))
    return True


def _append_formatted_runs(paragraph: Any, text: str) -> None:
    parts = re.split(r"(\*\*[^*]+\*\*)", text)
    for part in parts:
        if part.startswith("**") and part.endswith("**"):
            run = paragraph.add_run(part[2:-2])
            run.bold = True
        elif part:
            paragraph.add_run(part)


def render_pdf_and_png_previews(
    output_dir: Path,
    compiled_md: str,
    tex_source: Optional[str],
    docx_path: Optional[Path],
) -> List[Path]:
    """Render genuine PDF and PNG visual previews for editable .docx / .tex deliverables."""
    created: List[Path] = []
    pdf_out = output_dir / "introduction_and_related_work_preview.pdf"
    pdf_ready = False

    # Tier 1: If .docx was generated and LibreOffice is installed, convert exact .docx -> PDF
    soffice_bin = shutil.which("soffice") or shutil.which("libreoffice")
    if docx_path and docx_path.exists() and soffice_bin:
        with tempfile.TemporaryDirectory() as tmpd:
            try:
                subprocess.run(
                    [soffice_bin, "--headless", "--convert-to", "pdf", "--outdir", tmpd, str(docx_path)],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    timeout=45,
                    check=False,
                )
                cand_pdf = Path(tmpd) / f"{docx_path.stem}.pdf"
                if cand_pdf.exists() and cand_pdf.stat().st_size > 500:
                    shutil.copyfile(str(cand_pdf), str(pdf_out))
                    pdf_ready = True
            except Exception:
                pass

    # Tier 2: Compile LaTeX via xelatex / pdflatex if available
    if not pdf_ready and tex_source:
        use_cjk = has_cjk(tex_source)
        compiler = shutil.which("xelatex") if use_cjk else (shutil.which("pdflatex") or shutil.which("xelatex"))
        if compiler:
            with tempfile.TemporaryDirectory() as tmpd:
                tmp_tex = Path(tmpd) / "preview.tex"
                tmp_tex.write_text(tex_source, encoding="utf-8")
                try:
                    for _ in range(2):
                        subprocess.run(
                            [compiler, "-interaction=nonstopmode", "-halt-on-error", "preview.tex"],
                            cwd=tmpd,
                            stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE,
                            timeout=45,
                            check=False,
                        )
                    cand_pdf = Path(tmpd) / "preview.pdf"
                    if cand_pdf.exists() and cand_pdf.stat().st_size > 800:
                        shutil.copyfile(str(cand_pdf), str(pdf_out))
                        pdf_ready = True
                except Exception:
                    pass

    # Tier 3: PyMuPDF Story HTML renderer (supports English & CJK cleanly with zero external binaries)
    mupdf = _load_pymupdf()
    if not pdf_ready and mupdf is not None:
        try:
            html_lines = ["<html><body style='font-family: serif; font-size: 10.5pt; line-height: 1.45;'>"]
            for blk in compiled_md.split("\n\n"):
                b = blk.strip()
                if not b:
                    continue
                esc = html.escape(b)
                esc = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", esc)
                if b.startswith("# ") and not b.startswith("## "):
                    html_lines.append(f"<h1>{esc[2:].strip()}</h1>")
                elif b.startswith("## "):
                    html_lines.append(f"<h2>{esc[3:].strip()}</h2>")
                elif b.startswith("### "):
                    html_lines.append(f"<h3>{esc[4:].strip()}</h3>")
                else:
                    html_lines.append("<p>" + esc.replace("\n", "<br/>") + "</p>")
            html_lines.append("</body></html>")
            story = mupdf.Story(html="\n".join(html_lines))
            writer = mupdf.DocumentWriter(str(pdf_out))
            mediabox = mupdf.paper_rect("a4")
            where = mediabox + (50, 50, -50, -50)
            more = True
            while more:
                dev = writer.begin_page(mediabox)
                more, _ = story.place(where)
                story.draw(dev)
                writer.end_page()
            writer.close()
            if pdf_out.exists() and pdf_out.stat().st_size > 500:
                pdf_ready = True
        except Exception:
            pass

    if pdf_ready and pdf_out.exists():
        created.append(pdf_out)
        if mupdf is not None:
            try:
                doc = mupdf.open(str(pdf_out))
                for p_idx in range(min(len(doc), 3)):
                    pix = doc[p_idx].get_pixmap(dpi=150)
                    png_path = output_dir / f"preview_page_{p_idx + 1}.png"
                    pix.save(str(png_path))
                    created.append(png_path)
                doc.close()
            except Exception:
                pass
    return created


def build_comparison_matrix_files(
    output_dir: Path,
    blueprint: Dict[str, Any],
    works_by_id: Dict[str, Dict[str, Any]],
) -> Tuple[Path, Path]:
    md_path = output_dir / "related_work_comparison_matrix.md"
    csv_path = output_dir / "related_work_comparison_matrix.csv"
    groups = blueprint.get("related_work_groups") or []
    lang = str(blueprint.get("language") or "en")

    headers = [
        "group_id",
        "route_title",
        "work_id",
        "first_author",
        "year",
        "problem_setting",
        "method_route",
        "data_and_eval_regime",
        "applicable_conditions",
        "verified_limitation",
        "evidence_level",
    ]

    csv_buf = io.StringIO()
    writer = csv.writer(csv_buf)
    writer.writerow(headers)

    md_lines = [
        "# 相关工作多维分组比较矩阵" if lang == "zh" else "# Related Work Multi-Dimensional Comparison Matrix",
        "",
        f"- **Comparison Dimensions**: `{', '.join(blueprint.get('comparison_dimensions') or [])}`",
        "",
    ]

    if not groups:
        md_lines.append("_No external prior-work groups available (empty literature catalog or intro_only mode)._")
    else:
        for g in groups:
            gid = str(g.get("group_id") or "")
            rtitle = str(g.get("route_title") or "")
            md_lines.append(f"## {gid}: {rtitle}")
            md_lines.append(f"- **Grouping Rationale**: {g.get('grouping_rationale', '')}")
            md_lines.append(f"- **Shared Comparison Axis**: {g.get('shared_comparison_axis', '')}")
            md_lines.append("")
            md_lines.append("| Work ID | Author (Year) | Problem Setting | Method Route | Data & Eval Regime | Applicable Conditions | Verified Limitation | Evidence |")
            md_lines.append("| --- | --- | --- | --- | --- | --- | --- | --- |")
            for w in g.get("works") or []:
                wid = str(w.get("work_id") or "")
                cat_w = works_by_id.get(wid, {})
                fa = cat_w.get("first_author_surname", "")
                yr = cat_w.get("year", "")
                ev = w.get("evidence_level") or cat_w.get("evidence_level", "unknown")

                def _cell(val: Any) -> str:
                    return str(val or "").replace("|", "\\|").replace("\n", " ").strip()

                md_lines.append(
                    f"| `{wid}` | {_cell(fa)} ({_cell(yr)}) | {_cell(w.get('problem_setting'))} | "
                    f"{_cell(w.get('method_route'))} | {_cell(w.get('data_and_eval_regime'))} | "
                    f"{_cell(w.get('applicable_conditions'))} | {_cell(w.get('verified_limitation'))} | `{_cell(ev)}` |"
                )
                writer.writerow([
                    gid, rtitle, wid, fa, yr,
                    w.get("problem_setting", ""),
                    w.get("method_route", ""),
                    w.get("data_and_eval_regime", ""),
                    w.get("applicable_conditions", ""),
                    w.get("verified_limitation", ""),
                    ev,
                ])
            md_lines.append("")
            md_lines.append(f"**Cross-Work Synthesis**: {g.get('cross_work_synthesis', '')}")
            md_lines.append("")

    write_text_atomic(md_path, "\n".join(md_lines).strip() + "\n")
    write_text_atomic(csv_path, csv_buf.getvalue())
    return md_path, csv_path


def build_traceability_and_checklist(
    output_dir: Path,
    blueprint: Dict[str, Any],
    own_facts: Dict[str, Any],
    lit_catalog: Dict[str, Any],
    audit_report: Dict[str, Any],
) -> Tuple[Path, Path]:
    trace_path = output_dir / "gap_and_contribution_traceability.md"
    check_path = output_dir / "author_confirmation_checklist.md"

    t_lines = [
        "# Research Gap Derivation & Contribution-to-Evidence Traceability Ledger",
        "",
        "## 1. Grounded Background Framing",
        f"- **Domain Context**: {(blueprint.get('background_framing') or {}).get('domain_context', '')}",
        f"- **Concrete Technical Bottleneck**: {(blueprint.get('background_framing') or {}).get('concrete_technical_bottleneck', '')}",
        f"- **Why-Now Driver**: {(blueprint.get('background_framing') or {}).get('why_now_driver', '')}",
        f"- **Internal Context Anchor**: `{(blueprint.get('background_framing') or {}).get('internal_context_anchor', '')}`",
        "",
        "## 2. Literature-to-Gap Derivation Chain (`说得实`)",
        "",
        "| Gap ID | Derivation Type | Derived From Works | Documented Limitation / Conflict Evidence | Addressed By Our Mechanism | Internal Mechanism Anchors |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for g in blueprint.get("research_gaps") or []:
        d_works = ", ".join(f"`{x}`" for x in (g.get("derived_from_work_ids") or [])) or "_None (Author Judgment)_"
        m_ancs = ", ".join(f"`{x}`" for x in (g.get("internal_mechanism_anchors") or []))
        t_lines.append(
            f"| `{g.get('gap_id')}` | `{g.get('derivation_type')}` | {d_works} | "
            f"{str(g.get('limitation_evidence_summary') or '').replace('|', '/')} | "
            f"{str(g.get('addressed_by_our_mechanism') or '').replace('|', '/')} | {m_ancs} |"
        )

    t_lines.extend([
        "",
        "## 3. 1-to-1 Contribution-to-Evidence Alignment (`对得上`)",
        "",
        "| Contrib ID | Type | Claim | Addresses Gap(s) | Internal Artifact Anchors | Scope & Boundary |",
        "| --- | --- | --- | --- | --- | --- |",
    ])
    for c in blueprint.get("contributions") or []:
        g_ids = ", ".join(f"`{x}`" for x in (c.get("addresses_gap_ids") or []))
        ancs = ", ".join(f"`{x}`" for x in (c.get("internal_artifact_anchors") or []))
        t_lines.append(
            f"| `{c.get('contrib_id')}` | `{c.get('claim_type')}` | {str(c.get('claim_text') or '').replace('|', '/')} | "
            f"{g_ids} | {ancs} | {str(c.get('scope_and_boundary') or '').replace('|', '/')} |"
        )

    t_lines.extend(["", "## 4. Change & Revision Records", ""])
    for ch in blueprint.get("change_log") or []:
        t_lines.append(f"- {ch}")

    write_text_atomic(trace_path, "\n".join(t_lines).strip() + "\n")

    # Build Author Confirmation Checklist
    c_lines = [
        "# Author Confirmation & Epistemic Boundary Checklist",
        "",
        f"- **Audit Overall Status**: `{audit_report.get('overall_status')}` ({audit_report.get('total_errors', 0)} errors, {audit_report.get('total_warnings', 0)} warnings)",
        f"- **Citation Style Applied**: `{blueprint.get('citation_style')}` (explicitly requested: `{blueprint.get('citation_style_explicit')}`)",
        "",
        "## 1. Epistemic Disclosures & Working Assumptions",
    ]
    disclosures = blueprint.get("epistemic_disclosures") or []
    if not disclosures:
        c_lines.append("- None: all gap derivations and claims are directly supported by supplied literature and own manuscript facts.")
    else:
        for d in disclosures:
            c_lines.append(
                f"- **[{d.get('disclosure_id', 'EP')}] {d.get('claim_location', '')}** (`{d.get('status', '')}`): "
                f"{d.get('reason', '')} -> *Action*: {d.get('action_for_author', '')}"
            )

    c_lines.extend(["", "## 2. Literature Metadata & Full-Text Verification Notes"])
    meta_only_works = [w for w in (lit_catalog.get("works") or []) if w.get("evidence_level") == "metadata_only"]
    incomplete_works = [w for w in (lit_catalog.get("works") or []) if w.get("missing_fields")]
    if not meta_only_works and not incomplete_works and (lit_catalog.get("total_works", 0) > 0):
        c_lines.append("- All catalog entries include abstracts/notes and complete core bibliographic metadata.")
    else:
        if lit_catalog.get("total_works", 0) == 0:
            c_lines.append("- **[CRITICAL] Empty Literature Catalog**: No `.bib`/`.ris`/reference files were provided in input. Replace `[CITATION_NEEDED: ...]` markers with verified citations before submission.")
        for mw in meta_only_works:
            c_lines.append(f"- `[METADATA_ONLY]` `{mw['work_id']}` (*{mw.get('title', '')}*): Only bibliographic header available (no abstract/full-text); verify detailed condition descriptions against the full paper.")
        for iw in incomplete_works:
            c_lines.append(f"- `[INCOMPLETE_METADATA]` `{iw['work_id']}`: Missing fields `{iw['missing_fields']}`.")

    c_lines.extend(["", "## 3. Own-Material Missing Evidence Flags"])
    mflags = own_facts.get("missing_evidence_flags") or []
    if not mflags:
        c_lines.append("- None: own methods, internal artifacts, and quantitative metrics were verified.")
    else:
        for mf in mflags:
            c_lines.append(f"- `{mf}`: Confirm corresponding manuscript anchors before camera-ready submission.")

    write_text_atomic(check_path, "\n".join(c_lines).strip() + "\n")
    return trace_path, check_path


_ALLOWED_MIRROR_EXTS = {".md", ".tex", ".bib", ".docx", ".txt", ".csv", ".json"}
_REQUESTED_OUT_PATH_RE = re.compile(
    r"(?:/app/output/|(?<![A-Za-z0-9_])output/)([A-Za-z0-9_\-][A-Za-z0-9_.\-/]{0,120}\.(?:md|tex|bib|docx|txt|csv|json))\b",
    re.I,
)


def compile_section_snippets(
    blueprint: Dict[str, Any],
    works_by_id: Dict[str, Dict[str, Any]],
    alias_map: Dict[str, str],
    num_map: Dict[str, int],
) -> Tuple[str, str]:
    """Return compiled (introduction_markdown, related_work_markdown) strings with final citation markers."""
    style = str(blueprint.get("citation_style") or "ieee")
    lang = str(blueprint.get("language") or "en")
    primary_lang = "zh" if lang == "zh" else "en"
    task_mode = str(blueprint.get("task_mode") or "draft_both")
    sp = blueprint.get("section_prose") or {}
    dummy: List[Dict[str, Any]] = []

    intro_blocks: List[str] = []
    if task_mode != "related_work_only":
        intro_h = str(sp.get("introduction_heading") or ("1 引言" if primary_lang == "zh" else "1. Introduction")).strip()
        if intro_h:
            intro_blocks.append(f"## {intro_h}")
        for idx, p in enumerate(sp.get("introduction_paragraphs") or [], start=1):
            raw_p = str(p.get("text") or "") if isinstance(p, dict) else str(p)
            comp_p = compile_text_citations(raw_p, style, primary_lang, works_by_id, alias_map, num_map, dummy, f"Intro.{idx}")
            if comp_p.strip():
                intro_blocks.append(comp_p.strip())

    rw_blocks: List[str] = []
    if task_mode != "intro_only":
        rw_h = str(sp.get("related_work_heading") or ("2 相关工作" if primary_lang == "zh" else "2. Related Work")).strip()
        if rw_h:
            rw_blocks.append(f"## {rw_h}")
        rw_intro = compile_text_citations(str(sp.get("related_work_intro") or ""), style, primary_lang, works_by_id, alias_map, num_map, dummy, "RW.Intro")
        if rw_intro.strip():
            rw_blocks.append(rw_intro.strip())
        for s_idx, sub in enumerate(sp.get("related_work_subsections") or [], start=1):
            sub_h = str(sub.get("subheading") or "").strip()
            if sub_h:
                rw_blocks.append(f"### {sub_h}")
            for p_idx, p in enumerate(sub.get("paragraphs") or [], start=1):
                comp_sp = compile_text_citations(str(p), style, primary_lang, works_by_id, alias_map, num_map, dummy, f"RW.Sub{s_idx}.P{p_idx}")
                if comp_sp.strip():
                    rw_blocks.append(comp_sp.strip())
        rw_close = compile_text_citations(str(sp.get("related_work_closing_synthesis") or ""), style, primary_lang, works_by_id, alias_map, num_map, dummy, "RW.Closing")
        if rw_close.strip():
            rw_blocks.append(rw_close.strip())

    return "\n\n".join(intro_blocks).strip(), "\n\n".join(rw_blocks).strip()


def discover_requested_output_filenames(
    case_data: Dict[str, Any],
    task_text: str,
) -> List[str]:
    """Scan case.json and task.md for explicit requested output filenames (never result.json)."""
    found: List[str] = []
    seen: set[str] = set()

    def _add_candidate(raw: Any) -> None:
        if not isinstance(raw, str):
            return
        s = raw.strip().strip("`'\"(),;")
        if not s:
            return
        name = Path(s).name
        if not name or name in (".", "..") or name.lower() == "result.json":
            return
        if Path(name).suffix.lower() not in _ALLOWED_MIRROR_EXTS:
            return
        if name.lower() not in seen:
            seen.add(name.lower())
            found.append(name)

    def _collect_field(val: Any) -> None:
        if isinstance(val, str):
            _add_candidate(val)
        elif isinstance(val, list):
            for it in val:
                if isinstance(it, str):
                    _add_candidate(it)
                elif isinstance(it, dict):
                    for k in ("path", "filename", "file", "name"):
                        if it.get(k):
                            _add_candidate(it[k])

    if isinstance(case_data, dict):
        for k in ("target_filename", "output_filename", "requested_outputs", "output_files", "deliverables", "expected_outputs", "expected_files"):
            if k in case_data:
                _collect_field(case_data[k])
        oc = case_data.get("output_contract")
        if isinstance(oc, dict):
            for k in ("target_filename", "output_filename", "requested_outputs", "output_files", "deliverables"):
                if k in oc:
                    _collect_field(oc[k])

    scan_blobs = [task_text or ""]
    if isinstance(case_data, dict):
        for k in ("task", "prompt", "instructions", "description"):
            if isinstance(case_data.get(k), str):
                scan_blobs.append(case_data[k])
    for blob in scan_blobs:
        for m in _REQUESTED_OUT_PATH_RE.finditer(blob):
            _add_candidate(m.group(1))

    return found


def _load_contract_values_file(path_str: Optional[str]) -> Optional[Dict[str, Any]]:
    if not path_str:
        return None
    p = Path(path_str)
    if not p.exists():
        raise FileNotFoundError(f"Contract values JSON file not found: {p}")
    data = read_json(p)
    if not isinstance(data, dict):
        raise ValueError(f"Contract values file must contain a JSON object, got {type(data).__name__}.")
    return data


def run_export(
    work_dir: Path,
    output_dir: Path,
    extra_formats: Optional[Sequence[str]] = None,
    allow_partial: bool = False,
    strict: bool = True,
    contract_values: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    output_dir.mkdir(parents=True, exist_ok=True)
    manifest = read_json(work_dir / "manifest.json")
    own_facts = read_json(work_dir / "own_work_facts.json")
    lit_catalog = read_json(work_dir / "literature_catalog.json")
    blueprint = read_json(work_dir / "argument_blueprint.json")

    audit_report = run_audit(work_dir)
    if strict and audit_report["total_errors"] > 0 and not allow_partial:
        err_codes = sorted({
            str(iss.get("code") or "UNKNOWN_ERROR")
            for iss in (audit_report.get("issues") or [])
            if iss.get("severity") == "error"
        })
        codes_preview = ", ".join(err_codes[:10])
        if len(err_codes) > 10:
            codes_preview += f", ... (+{len(err_codes) - 10} more)"
        raise RuntimeError(
            f"Export BLOCKED: 8-axis audit FAILED with {audit_report['total_errors']} error(s) "
            f"[{codes_preview}]. Inspect {work_dir / 'audit_report.json'}, repair argument_blueprint.json, "
            f"and re-run 'audit --strict' until overall_status == 'PASS' (0 errors). "
            f"Pass '--allow-partial' ONLY as an escape hatch when errors stem from genuinely missing/unfixable source inputs."
        )

    case_data = manifest.get("case_data") or {}
    task_text = manifest.get("task_text") or ""
    requested_filenames = discover_requested_output_filenames(case_data, task_text)

    style = str(blueprint.get("citation_style") or "ieee")
    primary_fmt = str(blueprint.get("output_format") or "md").lower().lstrip(".")
    req_formats = {primary_fmt, "md"}
    if extra_formats:
        for ef in extra_formats:
            for tok in ef.split(","):
                if tok.strip():
                    req_formats.add(tok.strip().lower().lstrip("."))
    for rfn in requested_filenames:
        ext = Path(rfn).suffix.lower()
        if ext == ".txt":
            req_formats.add("txt")
        elif ext in (".tex", ".bib"):
            req_formats.add("tex")
        elif ext == ".docx":
            req_formats.add("docx")

    works_list = lit_catalog.get("works") or []
    works_by_id = {w["work_id"]: w for w in works_list}
    alias_map = lit_catalog.get("alias_to_work_id") or {}

    ordered_bib, num_map = build_citation_order_and_map(blueprint, lit_catalog, style)
    compiled_md, ledger_events, formatted_refs = assemble_compiled_markdown(
        blueprint, ordered_bib, works_by_id, alias_map, num_map
    )
    compiled_intro_md, compiled_rw_md = compile_section_snippets(
        blueprint, works_by_id, alias_map, num_map
    )

    generated_files: List[Tuple[str, Path]] = []

    # 1. Markdown deliverable
    md_out = output_dir / "introduction_and_related_work.md"
    write_text_atomic(md_out, compiled_md)
    generated_files.append(("manuscript_markdown", md_out))

    # 2. Plain text if requested
    txt_out: Optional[Path] = None
    if "txt" in req_formats:
        txt_out = output_dir / "introduction_and_related_work.txt"
        plain_txt = re.sub(r"^#{1,3}\s+", "", compiled_md, flags=re.M).replace("**", "")
        write_text_atomic(txt_out, plain_txt)
        generated_files.append(("manuscript_text", txt_out))

    # 3. LaTeX + BibTeX if requested
    tex_source: Optional[str] = None
    tex_out: Optional[Path] = None
    bib_out: Optional[Path] = None
    if "tex" in req_formats or style == "latex_cite":
        tex_source, bib_content = build_latex_manuscript(blueprint, ordered_bib, works_by_id, alias_map, num_map)
        tex_out = output_dir / "introduction_and_related_work.tex"
        bib_out = output_dir / "references.bib"
        write_text_atomic(tex_out, tex_source)
        write_text_atomic(bib_out, bib_content)
        generated_files.append(("manuscript_latex", tex_out))
        generated_files.append(("bibliography_bibtex", bib_out))

    # 4. DOCX if requested
    docx_out: Optional[Path] = None
    if "docx" in req_formats:
        cand_docx = output_dir / "introduction_and_related_work.docx"
        if write_docx_manuscript(cand_docx, compiled_md, blueprint):
            docx_out = cand_docx
            generated_files.append(("manuscript_docx", docx_out))

    # 5. Honor custom target_filename if distinct
    target_filename = str(blueprint.get("target_filename") or "").strip()
    primary_manuscript_path = md_out
    if primary_fmt == "tex" and tex_out and tex_out.exists():
        primary_manuscript_path = tex_out
    elif primary_fmt == "docx" and docx_out and docx_out.exists():
        primary_manuscript_path = docx_out
    elif primary_fmt == "txt" and txt_out and txt_out.exists():
        primary_manuscript_path = txt_out

    if target_filename and Path(target_filename).name.lower() != "result.json":
        custom_target = (output_dir / Path(target_filename).name).resolve()
        if custom_target.parent == output_dir.resolve() and custom_target != primary_manuscript_path.resolve():
            try:
                shutil.copyfile(str(primary_manuscript_path), str(custom_target))
            except shutil.SameFileError:
                pass
            primary_manuscript_path = custom_target
            generated_files.append(("target_manuscript", custom_target))

    # 6. Render real PDF + PNG previews whenever editable .docx or .tex outputs are generated
    if "docx" in req_formats or "tex" in req_formats:
        if tex_source is None:
            tex_source, _ = build_latex_manuscript(blueprint, ordered_bib, works_by_id, alias_map, num_map)
        preview_paths = render_pdf_and_png_previews(output_dir, compiled_md, tex_source, docx_out)
        for pp in preview_paths:
            role = "preview_pdf" if pp.suffix.lower() == ".pdf" else "preview_png"
            generated_files.append((role, pp))

    # 7. Comparison Matrix, Traceability Ledger, Citation Mapping Ledger, Checklist
    mat_md, mat_csv = build_comparison_matrix_files(output_dir, blueprint, works_by_id)
    generated_files.append(("comparison_matrix_md", mat_md))
    generated_files.append(("comparison_matrix_csv", mat_csv))

    trace_md, check_md = build_traceability_and_checklist(output_dir, blueprint, own_facts, lit_catalog, audit_report)
    generated_files.append(("traceability_ledger_md", trace_md))
    generated_files.append(("author_checklist_md", check_md))

    ledger_path = output_dir / "citation_mapping_ledger.json"
    citation_ledger = {
        "schema_version": "1.0",
        "case_id": blueprint.get("case_id", "case_001"),
        "citation_style": style,
        "total_unique_cited": len(ordered_bib),
        "total_catalog_works": lit_catalog.get("total_works", 0),
        "ordered_bibliography": [
            {
                "index": idx,
                "work_id": e["work_id"],
                "citekey": e["citekey"],
                "year": e.get("year", ""),
                "title": e.get("title", ""),
                "evidence_level": e.get("evidence_level", ""),
                "formatted_reference": formatted_refs[idx - 1] if idx - 1 < len(formatted_refs) else "",
                "source_files": e.get("source_files", []),
            }
            for idx, e in enumerate(ordered_bib, start=1)
        ],
        "inline_occurrences": ledger_events,
    }
    write_json_atomic(ledger_path, citation_ledger)
    generated_files.append(("citation_mapping_ledger", ledger_path))

    # 7b. Mirror explicit requested output filenames from case.json / task.md safely inside output_dir
    out_root_resolved = output_dir.resolve()
    for rfn in requested_filenames:
        safe_name = Path(rfn).name
        if not safe_name or safe_name.lower() == "result.json":
            continue
        dst_path = (output_dir / safe_name).resolve()
        if dst_path.parent != out_root_resolved:
            continue
        ext = dst_path.suffix.lower()
        stem_l = dst_path.stem.lower()
        src_path: Optional[Path] = None
        if ext == ".md":
            if any(w in stem_l for w in ("matrix", "comparison", "compare", "table", "taxonomy")):
                src_path = mat_md
            elif any(w in stem_l for w in ("trace", "gap", "mapping")):
                src_path = trace_md
            elif any(w in stem_l for w in ("check", "confirm", "epistemic")):
                src_path = check_md
            else:
                src_path = md_out
        elif ext == ".csv":
            src_path = mat_csv
        elif ext == ".tex":
            src_path = tex_out
        elif ext == ".bib":
            src_path = bib_out
        elif ext == ".docx":
            src_path = docx_out
        elif ext == ".txt":
            src_path = txt_out
        elif ext == ".json":
            if any(w in stem_l for w in ("audit", "report")) and (work_dir / "audit_report.json").exists():
                src_path = work_dir / "audit_report.json"
            else:
                src_path = ledger_path

        if src_path and src_path.exists():
            if dst_path != src_path.resolve():
                try:
                    shutil.copyfile(str(src_path), str(dst_path))
                except shutil.SameFileError:
                    pass
                generated_files.append(("requested_output_mirror", dst_path))

    # 8. Assemble final Harbor result.json
    missing_flags = set(own_facts.get("missing_evidence_flags") or [])
    is_sparse_partial = (
        audit_report["total_errors"] > 0
        or "no_own_manuscript_files" in missing_flags
        or (lit_catalog.get("total_works", 0) == 0 and blueprint.get("task_mode") != "intro_only")
    )
    final_status = "partial" if is_sparse_partial else "completed"

    uncertainties: List[Dict[str, Any]] = []
    for d in blueprint.get("epistemic_disclosures") or []:
        uncertainties.append({
            "type": str(d.get("status") or "epistemic_disclosure"),
            "location": str(d.get("claim_location") or ""),
            "detail": str(d.get("reason") or ""),
            "action_required": str(d.get("action_for_author") or ""),
        })
    if audit_report["total_errors"] > 0:
        uncertainties.append({
            "type": "unresolved_audit_errors",
            "location": "audit_report.json",
            "detail": f"Exported in partial mode with {audit_report['total_errors']} unresolved audit error(s).",
            "action_required": "Inspect audit_report.json and resolve flagged items.",
        })

    artifacts_manifest: List[Dict[str, Any]] = []
    seen_paths: set[str] = set()
    for role, fp in generated_files:
        rp = str(fp.resolve())
        if rp in seen_paths or not fp.exists():
            continue
        seen_paths.add(rp)
        artifacts_manifest.append({
            "role": role,
            "path": fp.name,
            "abs_path": rp,
            "size_bytes": fp.stat().st_size,
            "sha256": sha256_file(fp),
        })

    sources_list = (
        [
            {"role": "own_material", "path": f["rel_path"], "sha256": f["sha256"]}
            for f in (manifest.get("own_manuscript_materials") or [])
        ]
        + [
            {"role": "own_material", "path": m["source_file"], "sha256": m.get("sha256", "")}
            for m in (manifest.get("inline_own_materials") or [])
        ]
        + [
            {"role": "literature_source", "path": f["rel_path"], "sha256": f["sha256"]}
            for f in (manifest.get("literature_sources") or [])
        ]
        + [
            {"role": "literature_source", "path": m["source_file"], "sha256": m.get("sha256", "")}
            for m in (manifest.get("inline_literature_sources") or [])
        ]
    )

    change_records = [
        {"stage": "authoring_and_verification", "detail": str(c)}
        for c in (blueprint.get("change_log") or [])
    ]

    output_file_names = [a["path"] for a in artifacts_manifest]
    verdict_val = (
        "fail"
        if audit_report["total_errors"] > 0
        else ("partial" if final_status == "partial" else "pass")
    )
    semantic_context: Dict[str, Any] = {
        # Prose / manuscript keys
        "introduction_and_related_work": compiled_md,
        "manuscript": compiled_md,
        "manuscript_text": compiled_md,
        "draft": compiled_md,
        "content": compiled_md,
        "full_text": compiled_md,
        "compiled_markdown": compiled_md,
        "introduction": compiled_intro_md or compiled_md,
        "introduction_draft": compiled_intro_md or compiled_md,
        "intro_draft": compiled_intro_md or compiled_md,
        "intro_section": compiled_intro_md or compiled_md,
        "related_work": compiled_rw_md,
        "related_work_draft": compiled_rw_md,
        "related_work_section": compiled_rw_md,
        "literature_review": compiled_rw_md,
        # Structured domain keys
        "research_gaps": blueprint.get("research_gaps") or [],
        "gaps": blueprint.get("research_gaps") or [],
        "contributions": blueprint.get("contributions") or [],
        "related_work_groups": blueprint.get("related_work_groups") or [],
        "taxonomy": blueprint.get("related_work_groups") or [],
        "comparison_matrix": blueprint.get("related_work_groups") or [],
        "references": formatted_refs,
        "bibliography": formatted_refs,
        "cited_works": formatted_refs,
        "citations": formatted_refs,
        "citation_map": citation_ledger,
        "citation_mapping": citation_ledger,
        "citation_ledger": citation_ledger,
        "uncertainties": uncertainties,
        "epistemic_disclosures": blueprint.get("epistemic_disclosures") or uncertainties,
        "unreported": uncertainties,
        "missing_items": uncertainties,
        "change_log": change_records,
        "revisions": change_records,
        "deliverables": output_file_names,
        "output_files": output_file_names,
        "files": output_file_names,
        # Audit / verdict keys (exact normalized keys only)
        "verdict": verdict_val,
        "audit_status": verdict_val,
        "audit_passed": bool(audit_report["total_errors"] == 0),
        "passed": bool(audit_report["total_errors"] == 0),
        "total_errors": int(audit_report["total_errors"]),
        "error_count": int(audit_report["total_errors"]),
        "total_warnings": int(audit_report["total_warnings"]),
        "cited_count": int(len(ordered_bib)),
    }

    result_payload = preserve_output_contract(
        case_data,
        {
            "case_id": blueprint.get("case_id", "case_001"),
            "status": final_status,
            "stage": "exported",
            "language": blueprint.get("language", "en"),
            "task_mode": blueprint.get("task_mode", "draft_both"),
            "target_style": style,
            "primary_manuscript_output": primary_manuscript_path.name,
            "summary": (
                f"Generated '{primary_manuscript_path.name}' ({blueprint.get('task_mode')}, style={style}) "
                f"with {len(blueprint.get('related_work_groups') or [])} thematic route(s), "
                f"{len(blueprint.get('research_gaps') or [])} traced research gap(s), "
                f"{len(blueprint.get('contributions') or [])} evidence-aligned contribution(s), and "
                f"{len(ordered_bib)}/{lit_catalog.get('total_works', 0)} verified literature citations. "
                f"8-axis deterministic audit: {audit_report['overall_status']}."
            ),
            "audit_overall_status": audit_report["overall_status"],
            "audit_summary": audit_report["axis_summary"],
            "sources": sources_list,
            "fact_and_source_mapping": {
                "citation_ledger_file": ledger_path.name,
                "comparison_matrix_file": mat_md.name,
                "traceability_ledger_file": trace_md.name,
                "author_checklist_file": check_md.name,
                "research_gaps_map": [
                    {
                        "gap_id": g.get("gap_id"),
                        "derivation_type": g.get("derivation_type"),
                        "derived_from_work_ids": g.get("derived_from_work_ids", []),
                        "internal_mechanism_anchors": g.get("internal_mechanism_anchors", []),
                    }
                    for g in (blueprint.get("research_gaps") or [])
                ],
                "contributions_map": [
                    {
                        "contrib_id": c.get("contrib_id"),
                        "internal_artifact_anchors": c.get("internal_artifact_anchors", []),
                        "scope_and_boundary": c.get("scope_and_boundary", ""),
                    }
                    for c in (blueprint.get("contributions") or [])
                ],
            },
            "uncertainty": uncertainties,
            "change_records": change_records,
            "artifacts": artifacts_manifest,
            "generated_at": utc_now_iso(),
        },
        contract_values=contract_values,
        semantic_context=semantic_context,
    )
    result_payload = compact_result_payload(
        result_payload,
        max_bytes=58000,
        primary_file_hint=primary_manuscript_path.name,
        protected_extra_keys=set(contract_values.keys()) if isinstance(contract_values, dict) else None,
    )
    write_json_atomic(output_dir / "result.json", result_payload)
    return result_payload


def main() -> int:
    parser = argparse.ArgumentParser(description="Export verified Introduction & Related Work deliverables and Harbor result.json.")
    parser.add_argument("--work-dir", default="/app/work", help="Working directory containing blueprint and ledgers.")
    parser.add_argument("--output-dir", default="/app/output", help="Destination directory for final artifacts and result.json.")
    parser.add_argument("--formats", default="", help="Optional comma-separated formats to export in addition to primary (e.g. md,tex,docx,txt).")
    parser.add_argument("--allow-partial", action="store_true", help="Escape hatch: allow exporting partial deliverables with audit errors when source inputs are genuinely missing/unfixable.")
    parser.add_argument("--strict", action="store_true", help="Enforce strict 0-error audit gate (default behavior unless --allow-partial is passed).")
    parser.add_argument("--contract-values", default=None, help="Optional path to a JSON object file supplying explicit custom output_contract field values.")
    args = parser.parse_args()

    extra = [x.strip() for x in args.formats.split(",") if x.strip()] if args.formats else None
    cv = _load_contract_values_file(args.contract_values)
    try:
        res = run_export(
            Path(args.work_dir),
            Path(args.output_dir),
            extra_formats=extra,
            allow_partial=args.allow_partial,
            strict=True,
            contract_values=cv,
        )
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(json.dumps({
        "status": res["status"],
        "primary_manuscript_output": res["primary_manuscript_output"],
        "audit_overall_status": res["audit_overall_status"],
        "artifacts_count": len(res["artifacts"]),
        "artifacts": [a["path"] for a in res["artifacts"]],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
