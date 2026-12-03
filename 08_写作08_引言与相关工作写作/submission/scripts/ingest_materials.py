#!/usr/bin/env python3
"""Stage 2 ingestion: extract own_work_facts.json and literature_catalog.json without hallucination."""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from common import (
    canonicalize_artifact_ref,
    compact_result_payload,
    extract_artifact_mentions_from_text,
    extract_document_text_and_tables,
    extract_inline_literature_entries,
    extract_inline_own_materials,
    extract_markdown_tables,
    extract_numbers_with_context,
    normalize_whitespace,
    parse_bibtex_text,
    parse_formatted_ref_list,
    parse_literature_file,
    preserve_output_contract,
    read_json,
    split_sentences,
    utc_now_iso,
    write_json_atomic,
)

INTRO_RW_HEADING_RE = re.compile(
    r"^(?:\d+(?:\.\d+)*\.?\s*)?(?:introduction|related\s+works?|literature\s+review|prior\s+work|引言|相关工作|研究现状|文献综述)\b",
    re.I,
)
REF_HEADING_RE = re.compile(
    r"^(?:\d+(?:\.\d+)*\.?\s*)?(?:references|bibliography|works\s+cited|参考文献)\s*$",
    re.I,
)
METHOD_HEADING_RE = re.compile(
    r"(?:method|methodology|approach|framework|architecture|model|algorithm|proposed|design|formulation|方法|模型|框架|算法|架构|机制|设计)",
    re.I,
)
EXP_HEADING_RE = re.compile(
    r"(?:experiment|evaluation|result|ablation|benchmark|performance|empirical|validation|dataset|实验|评估|结果|消融|验证|性能|数据集)",
    re.I,
)
LIMIT_SENT_RE = re.compile(
    r"(?:\b(?:limit\w*|however|struggle\w*|assum\w+|requir\w+|overhead|bottleneck\w*|fail\w*|degrad\w*|restrict\w*|cannot|unable|expensive|sensitive|lack\w*|ignore\w*|neglect\w*|only\s+applicable)\b|"
    r"(?:局限|受限|难以|然而|不足|瓶颈|依赖|假设|开销|退化|无法|忽略|仅适用于|代价))",
    re.I,
)


def split_into_sections(text: str, source_name: str) -> List[Dict[str, Any]]:
    lines = text.splitlines()
    sections: List[Dict[str, Any]] = []
    cur_heading = "Document Preamble / Notes"
    cur_level = 0
    cur_start = 1
    cur_lines: List[str] = []

    def flush(end_line: int) -> None:
        body = "\n".join(cur_lines).strip()
        if body or cur_level > 0:
            sections.append({
                "heading": cur_heading,
                "level": cur_level,
                "source_file": source_name,
                "line_start": cur_start,
                "line_end": max(cur_start, end_line),
                "body": body,
            })

    for idx, ln in enumerate(lines, start=1):
        s = ln.strip()
        m_md = re.match(r"^(#{1,4})\s+(.+)$", s)
        m_tex = re.match(r"^\\(section|subsection|subsubsection)\*?\{([^{}]+)\}", s)
        if m_md:
            flush(idx - 1)
            cur_level = len(m_md.group(1))
            cur_heading = m_md.group(2).strip()
            cur_start = idx
            cur_lines = []
        elif m_tex:
            flush(idx - 1)
            lvl_map = {"section": 1, "subsection": 2, "subsubsection": 3}
            cur_level = lvl_map.get(m_tex.group(1), 2)
            cur_heading = m_tex.group(2).strip()
            cur_start = idx
            cur_lines = []
        else:
            cur_lines.append(ln)
    flush(len(lines))
    return sections


def compute_table_numeric_deltas(tables: List[Dict[str, Any]], source_file: str) -> List[Dict[str, Any]]:
    """Extract all table cell numbers plus exact pairwise column deltas involving 'Ours'/'Proposed'/'本文'."""
    metrics: List[Dict[str, Any]] = []
    for tbl in tables:
        rows = tbl.get("rows") or []
        label = tbl.get("label") or f"Table {tbl.get('table_index', 1)}"
        if len(rows) < 2:
            continue
        headers = rows[0]
        col_vals: Dict[int, List[Tuple[str, float, str]]] = {}
        for r in rows[1:]:
            row_name = r[0] if r else ""
            for c_idx, cell in enumerate(r):
                for m in re.finditer(r"([+\-]?\d+(?:\.\d+)?)\s*(%|×|x\b|ms\b|s\b|dB\b)?", cell):
                    try:
                        val = float(m.group(1))
                    except ValueError:
                        continue
                    unit = (m.group(2) or "").strip()
                    col_head = headers[c_idx] if c_idx < len(headers) else f"col_{c_idx}"
                    metrics.append({
                        "raw": f"{m.group(1)}{unit}",
                        "numeric_value": val,
                        "unit": unit.lower(),
                        "is_percent": unit == "%",
                        "is_multiplier": unit.lower() in ("x", "×"),
                        "has_decimal": "." in m.group(1),
                        "metric_kind": "table_cell",
                        "source_file": source_file,
                        "artifact_ref": label,
                        "context_sentence": f"{label} [{row_name} | {col_head}]: {cell}",
                    })
                    col_vals.setdefault(c_idx, []).append((row_name, val, unit))

        # Compute exact differences between an 'Ours'/'Proposed'/'本文' row and baseline rows in the same column
        for c_idx, entries in col_vals.items():
            ours_rows = [
                (rn, v, u) for (rn, v, u) in entries
                if re.search(r"(?:\bours\b|\bproposed\b|本文|本研究|\bfull\s+model\b)", rn, re.I)
            ]
            other_rows = [
                (rn, v, u) for (rn, v, u) in entries
                if not re.search(r"(?:\bours\b|\bproposed\b|本文|本研究|\bfull\s+model\b)", rn, re.I)
            ]
            if not ours_rows or not other_rows:
                continue
            col_head = headers[c_idx] if c_idx < len(headers) else f"col_{c_idx}"
            for orn, ov, ou in ours_rows:
                for brn, bv, bu in other_rows:
                    diff = round(abs(ov - bv), 4)
                    if diff > 0:
                        metrics.append({
                            "raw": f"{diff:g}{ou or bu}",
                            "numeric_value": diff,
                            "unit": (ou or bu).lower(),
                            "is_percent": (ou or bu) == "%",
                            "is_multiplier": False,
                            "has_decimal": True,
                            "metric_kind": "derived_table_delta",
                            "source_file": source_file,
                            "artifact_ref": label,
                            "context_sentence": f"Derived delta in {label} [{col_head}]: |{orn} ({ov}) - {brn} ({bv})| = {diff:g}",
                        })
                    if bv > 0:
                        rel_pct = round(abs(ov - bv) / bv * 100.0, 2)
                        ratio = round(ov / bv, 2) if ov >= bv else round(bv / ov, 2)
                        metrics.append({
                            "raw": f"{rel_pct:g}%",
                            "numeric_value": rel_pct,
                            "unit": "%",
                            "is_percent": True,
                            "is_multiplier": False,
                            "has_decimal": True,
                            "metric_kind": "derived_relative_delta",
                            "source_file": source_file,
                            "artifact_ref": label,
                            "context_sentence": f"Derived relative change in {label} [{col_head}]: |{ov}-{bv}|/{bv} = {rel_pct:g}%",
                        })
                        if 1.1 <= ratio <= 50.0:
                            metrics.append({
                                "raw": f"{ratio:g}x",
                                "numeric_value": ratio,
                                "unit": "x",
                                "is_percent": False,
                                "is_multiplier": True,
                                "has_decimal": True,
                                "metric_kind": "derived_speedup_or_ratio",
                                "source_file": source_file,
                                "artifact_ref": label,
                                "context_sentence": f"Derived ratio in {label} [{col_head}]: {orn} vs {brn} = {ratio:g}x",
                            })
    return metrics


def _collect_known_file_refs(manifest: Dict[str, Any]) -> Set[str]:
    refs: Set[str] = {"case.json", "task.md", "resources.yaml"}
    for key in ("own_manuscript_materials", "literature_sources", "other_files"):
        for rec in manifest.get(key) or []:
            if isinstance(rec, dict):
                if rec.get("rel_path"):
                    refs.add(str(rec["rel_path"]))
                if rec.get("name"):
                    refs.add(str(rec["name"]))
    return refs


def extract_own_work_facts(manifest: Dict[str, Any]) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    own_files = manifest.get("own_manuscript_materials") or []
    case_data = manifest.get("case_data") or {}
    task_text = manifest.get("task_text") or ""
    input_dir = Path(manifest["input_dir"]) if manifest.get("input_dir") else None
    known_file_refs = _collect_known_file_refs(manifest)

    study_title = str(
        case_data.get("manuscript_title")
        or case_data.get("paper_title")
        or case_data.get("title")
        or ""
    ).strip()

    all_sections: List[Dict[str, Any]] = []
    existing_draft_blocks: List[Dict[str, Any]] = []
    embedded_ref_entries: List[Dict[str, Any]] = []
    artifacts_map: Dict[str, Dict[str, Any]] = {}
    method_components: List[Dict[str, Any]] = []
    datasets_and_settings: List[Dict[str, Any]] = []
    verified_metrics: List[Dict[str, Any]] = []
    scope_and_limitations: List[Dict[str, Any]] = []
    problem_context_snippets: List[Dict[str, str]] = []

    own_docs: List[Tuple[str, str, str, List[Dict[str, Any]]]] = []
    for f in own_files:
        p = Path(f["path"])
        txt, tables = extract_document_text_and_tables(p)
        own_docs.append((f["rel_path"], f.get("subrole", "own_facts_source"), txt, tables))

    inline_own_records = extract_inline_own_materials(
        case_data, input_dir=input_dir, known_files=known_file_refs
    )
    for rec in inline_own_records:
        txt = rec["text"]
        own_docs.append((
            rec["source_file"],
            rec.get("subrole", "own_facts_source"),
            txt,
            extract_markdown_tables(txt),
        ))

    for src_name, subrole, txt, tables in own_docs:
        if not txt.strip():
            continue

        secs = split_into_sections(txt, src_name)
        if not study_title:
            for s in secs:
                if s["level"] == 1 and not INTRO_RW_HEADING_RE.match(s["heading"]) and not METHOD_HEADING_RE.search(s["heading"]):
                    study_title = s["heading"]
                    break

        # Register extracted structured tables
        for tbl in tables:
            lbl = tbl.get("label") or f"Table {tbl.get('table_index', 1)}"
            canon = canonicalize_artifact_ref(lbl) or f"table:{tbl.get('table_index', 1)}"
            artifacts_map.setdefault(canon, {
                "canonical_id": canon,
                "kind": "table",
                "label": lbl,
                "caption_or_context": tbl.get("caption") or lbl,
                "source_file": src_name,
            })
        verified_metrics.extend(compute_table_numeric_deltas(tables, src_name))

        for s_idx, sec in enumerate(secs, start=1):
            heading = sec["heading"]
            body = sec["body"]
            sec_id = f"SEC_{len(all_sections) + 1:02d}"

            # Check if this section is a References block inside an existing draft/manuscript
            if REF_HEADING_RE.match(heading):
                if "@" in body and "{" in body:
                    embedded_ref_entries.extend(parse_bibtex_text(body, src_name))
                else:
                    embedded_ref_entries.extend(parse_formatted_ref_list(body, src_name))
                continue

            is_intro_or_rw = bool(INTRO_RW_HEADING_RE.match(heading)) or (subrole == "existing_draft" and len(secs) == 1)
            all_sections.append({
                "section_id": sec_id,
                "heading": heading,
                "level": sec["level"],
                "source_file": src_name,
                "line_range": f"{sec['line_start']}-{sec['line_end']}",
                "is_existing_intro_or_rw": is_intro_or_rw,
                "summary_snippet": normalize_whitespace(body[:450]),
            })

            # Register numbered section if heading starts with e.g. '3.2 ...'
            m_secnum = re.match(r"^(\d+(?:\.\d+)*)\b", heading)
            if m_secnum:
                c_sec = f"section:{m_secnum.group(1)}"
                artifacts_map.setdefault(c_sec, {
                    "canonical_id": c_sec,
                    "kind": "section",
                    "label": f"Section {m_secnum.group(1)}",
                    "caption_or_context": heading,
                    "source_file": src_name,
                })

            if is_intro_or_rw:
                existing_draft_blocks.append({
                    "heading": heading,
                    "source_file": src_name,
                    "body": body,
                })
                # Do NOT treat existing unverified Related Work / Intro draft claims as ground-truth own experiment metrics
                # UNLESS this is the ONLY file provided and has no separate Method/Experiments sections!
                continue

            # Extract artifact mentions from factual sections
            for ment in extract_artifact_mentions_from_text(heading + "\n" + body):
                artifacts_map.setdefault(ment["canonical_id"], {
                    "canonical_id": ment["canonical_id"],
                    "kind": ment["kind"],
                    "label": ment["raw_label"],
                    "caption_or_context": ment["context"],
                    "source_file": src_name,
                })

            # Extract numbers from factual own sections
            for n_item in extract_numbers_with_context(body):
                verified_metrics.append({
                    **n_item,
                    "metric_kind": "prose_fact",
                    "source_file": src_name,
                    "artifact_ref": sec_id,
                })

            # Extract problem / background motivation snippets
            if re.search(r"(?:abstract|problem|motivation|background|overview|summary|note|摘要|问题|背景|动机|概述|说明)", heading, re.I) or sec["level"] <= 1:
                for sent in split_sentences(body)[:6]:
                    if len(sent) >= 25:
                        problem_context_snippets.append({
                            "source_file": src_name,
                            "section": heading,
                            "sentence": sent,
                        })

            # Extract method components from Method headings, subsections, or bolded bullet definitions
            if METHOD_HEADING_RE.search(heading) or sec["level"] >= 2:
                if METHOD_HEADING_RE.search(heading) and sec["level"] >= 2:
                    mc_id = f"MC{len(method_components) + 1}"
                    method_components.append({
                        "component_id": mc_id,
                        "name": heading,
                        "description": normalize_whitespace(body[:360]),
                        "source_file": src_name,
                        "section_id": sec_id,
                    })
                for ln in body.splitlines():
                    m_bul = re.match(r"^\s*(?:[-*+]|\d+\.)\s+\*\*([^*]{3,90})\*\*\s*[:：\-—]?\s*(.+)$", ln)
                    if m_bul:
                        bname = m_bul.group(1).strip()
                        bdesc = m_bul.group(2).strip()
                        if not EXP_HEADING_RE.search(bname):
                            mc_id = f"MC{len(method_components) + 1}"
                            method_components.append({
                                "component_id": mc_id,
                                "name": bname,
                                "description": normalize_whitespace(bdesc[:320]),
                                "source_file": src_name,
                                "section_id": sec_id,
                            })

            # Extract datasets & settings
            if EXP_HEADING_RE.search(heading) or re.search(r"(?:dataset|benchmark|数据集|基准)", body, re.I):
                for sent in split_sentences(body):
                    if re.search(r"(?:dataset|benchmark|corpus|split|evaluat|train|test|metric|accuracy|f1|rmse|auc|数据集|基准|评测|指标|准确率)", sent, re.I):
                        datasets_and_settings.append({
                            "source_file": src_name,
                            "section": heading,
                            "detail": sent[:320],
                        })
                        if len(datasets_and_settings) >= 20:
                            break

            # Extract scope & limitations of own work
            if re.search(r"(?:limitation|scope|assumption|boundary|discussion|future|局限|适用范围|假设|边界|讨论)", heading, re.I):
                for sent in split_sentences(body)[:6]:
                    scope_and_limitations.append({
                        "source_file": src_name,
                        "section": heading,
                        "detail": sent[:320],
                    })
            else:
                for sent in split_sentences(body):
                    if re.search(r"(?:\bour\s+(?:method|approach|model)\s+(?:assumes|is\s+limited\s+to|currently\s+focuses\s+on|requires)\b|(?:本文方法(?:假设|局限于|仅针对|目前聚焦于)))", sent, re.I):
                        scope_and_limitations.append({
                            "source_file": src_name,
                            "section": heading,
                            "detail": sent[:320],
                        })

    # Fallback: if ONLY an existing draft or task.md was provided without separate method/experiment sections,
    # extract factual cues from existing_draft_blocks / task_text so revise_and_verify still has baseline anchors.
    if not verified_metrics and existing_draft_blocks:
        for blk in existing_draft_blocks:
            for ment in extract_artifact_mentions_from_text(blk["body"]):
                artifacts_map.setdefault(ment["canonical_id"], {
                    "canonical_id": ment["canonical_id"],
                    "kind": ment["kind"],
                    "label": ment["raw_label"],
                    "caption_or_context": ment["context"],
                    "source_file": blk["source_file"],
                })
            for n_item in extract_numbers_with_context(blk["body"]):
                if re.search(r"(?:\bwe\b|\bour\b|\bpropose\b|本文|本研究|我们)", n_item["context_sentence"], re.I):
                    verified_metrics.append({
                        **n_item,
                        "metric_kind": "existing_draft_self_claim",
                        "source_file": blk["source_file"],
                        "artifact_ref": "existing_draft",
                    })

    if not method_components and task_text:
        for ln in task_text.splitlines():
            m_bul = re.match(r"^\s*(?:[-*+]|\d+\.)\s+\*\*([^*]{3,80})\*\*\s*[:：\-—]?\s*(.+)$", ln)
            if m_bul:
                mc_id = f"MC{len(method_components) + 1}"
                method_components.append({
                    "component_id": mc_id,
                    "name": m_bul.group(1).strip(),
                    "description": normalize_whitespace(m_bul.group(2).strip()[:300]),
                    "source_file": "task.md",
                    "section_id": "TASK",
                })

    missing_flags: List[str] = []
    if not own_files and not inline_own_records:
        missing_flags.append("no_own_manuscript_files")
    if not method_components and not any(not s["is_existing_intro_or_rw"] for s in all_sections):
        missing_flags.append("no_explicit_method_details")
    if not verified_metrics:
        missing_flags.append("no_verified_experimental_metrics")
    if not artifacts_map:
        missing_flags.append("no_explicit_tables_figures_equations")

    # Build valid internal anchor lookup list
    valid_anchor_ids: List[str] = sorted(
        list(artifacts_map.keys())
        + [s["section_id"].lower() for s in all_sections if not s["is_existing_intro_or_rw"]]
        + [m["component_id"].lower() for m in method_components]
    )

    own_facts = {
        "schema_version": "1.0",
        "case_id": manifest.get("case_id", "case_001"),
        "extracted_at": utc_now_iso(),
        "study_title": study_title,
        "problem_context_snippets": problem_context_snippets[:15],
        "sections": all_sections,
        "method_components": method_components,
        "datasets_and_settings": datasets_and_settings[:20],
        "artifacts": list(artifacts_map.values()),
        "verified_metrics": verified_metrics,
        "scope_and_limitations": scope_and_limitations[:12],
        "existing_draft_blocks": existing_draft_blocks,
        "valid_internal_anchor_ids": valid_anchor_ids,
        "missing_evidence_flags": missing_flags,
    }
    return own_facts, embedded_ref_entries


def merge_and_deduplicate_literature(raw_entries: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    deduped: List[Dict[str, Any]] = []
    by_doi: Dict[str, int] = {}
    by_title_year: Dict[Tuple[str, str], int] = {}
    used_work_ids: Set[str] = set()

    for entry in raw_entries:
        doi_norm = (entry.get("doi") or "").strip().lower()
        title_norm = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", (entry.get("title") or "").lower())
        year_norm = (entry.get("year") or "").strip()

        existing_idx: Optional[int] = None
        if doi_norm and doi_norm in by_doi:
            existing_idx = by_doi[doi_norm]
        elif title_norm and len(title_norm) >= 8 and (title_norm, year_norm) in by_title_year:
            existing_idx = by_title_year[(title_norm, year_norm)]

        if existing_idx is not None:
            target = deduped[existing_idx]
            # Merge richer fields without overwriting good existing ones
            for fld in ("venue", "volume", "issue", "pages", "doi", "url", "year", "problem_setting_hint", "method_route_hint", "limitations_hint", "applicable_conditions_hint", "data_and_eval_hint"):
                if not target.get(fld) and entry.get(fld):
                    target[fld] = entry[fld]
            if not target.get("authors") and entry.get("authors"):
                target["authors"] = entry["authors"]
                target["first_author_surname"] = entry.get("first_author_surname", "")
                target["first_author_pinyin"] = entry.get("first_author_pinyin", "")
            if entry.get("abstract_or_notes") and entry["abstract_or_notes"] not in (target.get("abstract_or_notes") or ""):
                target["abstract_or_notes"] = "\n".join(filter(None, [target.get("abstract_or_notes", ""), entry["abstract_or_notes"]]))
            if entry.get("evidence_level") == "full_text":
                target["evidence_level"] = "full_text"
            elif entry.get("evidence_level") == "abstract_or_notes" and target.get("evidence_level") == "metadata_only":
                target["evidence_level"] = "abstract_or_notes"
            target["reported_numbers"] = (target.get("reported_numbers") or []) + (entry.get("reported_numbers") or [])
            for sf in entry.get("source_files", []):
                if sf not in target["source_files"]:
                    target["source_files"].append(sf)
            target["missing_fields"] = [
                f for f in ("authors", "year", "title", "venue")
                if not target.get(f if f != "authors" else "authors")
            ]
            continue

        # Ensure unique work_id
        base_id = entry["work_id"]
        cand_id = base_id
        suffix_num = 2
        while cand_id.lower() in used_work_ids:
            cand_id = f"{base_id}_{suffix_num}"
            suffix_num += 1
        entry["work_id"] = cand_id
        entry["citekey"] = cand_id
        used_work_ids.add(cand_id.lower())

        new_idx = len(deduped)
        deduped.append(entry)
        if doi_norm:
            by_doi[doi_norm] = new_idx
        if title_norm and len(title_norm) >= 8:
            by_title_year[(title_norm, year_norm)] = new_idx

    # Compute recent-work flags, author-year disambiguation suffixes, and limitation sentences
    years_int = [int(e["year"]) for e in deduped if (e.get("year") or "").isdigit()]
    max_year = max(years_int) if years_int else 2025
    min_year = min(years_int) if years_int else max_year
    recent_cutoff = (max_year - 1) if (max_year - min_year >= 3) else (max_year - 2)

    author_year_groups: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    for idx, e in enumerate(deduped, start=1):
        e["catalog_index"] = f"W{idx:02d}"
        yr = int(e["year"]) if (e.get("year") or "").isdigit() else 0
        e["is_recent"] = bool(yr >= recent_cutoff)

        # Extract limitation cues strictly from the entry's own abstract/notes/hints
        lim_cues: List[str] = []
        if e.get("limitations_hint"):
            lim_cues.append(e["limitations_hint"])
        for sent in split_sentences(e.get("abstract_or_notes") or ""):
            if LIMIT_SENT_RE.search(sent):
                lim_cues.append(sent)
        e["extracted_limitation_cues"] = lim_cues[:5]

        ay_key = ((e.get("first_author_surname") or "").lower(), e.get("year") or "")
        if ay_key[0] and ay_key[1]:
            author_year_groups.setdefault(ay_key, []).append(e)

    for _, grp in author_year_groups.items():
        if len(grp) > 1:
            for s_idx, item in enumerate(grp):
                item["year_suffix"] = chr(ord("a") + (s_idx % 26))
        else:
            grp[0]["year_suffix"] = ""

    return deduped


def run_ingest(work_dir: Path, output_dir: Path) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    manifest_path = work_dir / "manifest.json"
    if not manifest_path.exists():
        raise FileNotFoundError(f"manifest.json not found at {manifest_path}. Run case_bootstrap.py first.")
    manifest = read_json(manifest_path)

    own_facts, embedded_refs = extract_own_work_facts(manifest)

    raw_lit_entries: List[Dict[str, Any]] = []
    for lf in manifest.get("literature_sources") or []:
        p = Path(lf["path"])
        if p.exists():
            raw_lit_entries.extend(parse_literature_file(p, lf.get("format_hint", "")))

    input_dir = Path(manifest["input_dir"]) if manifest.get("input_dir") else None
    inline_lit_entries = extract_inline_literature_entries(
        manifest.get("case_data") or {},
        input_dir=input_dir,
        known_files=_collect_known_file_refs(manifest),
    )
    if inline_lit_entries:
        raw_lit_entries.extend(inline_lit_entries)

    if embedded_refs:
        raw_lit_entries.extend(embedded_refs)

    deduped_entries = merge_and_deduplicate_literature(raw_lit_entries)

    alias_map: Dict[str, str] = {}
    for e in deduped_entries:
        wid = e["work_id"]
        alias_map[wid] = wid
        alias_map[wid.lower()] = wid
        alias_map[e["catalog_index"]] = wid
        alias_map[e["catalog_index"].lower()] = wid

    lit_catalog = {
        "schema_version": "1.0",
        "case_id": manifest.get("case_id", "case_001"),
        "extracted_at": utc_now_iso(),
        "total_works": len(deduped_entries),
        "recent_works_count": sum(1 for e in deduped_entries if e.get("is_recent")),
        "metadata_only_count": sum(1 for e in deduped_entries if e.get("evidence_level") == "metadata_only"),
        "works": deduped_entries,
        "alias_to_work_id": alias_map,
    }

    write_json_atomic(work_dir / "own_work_facts.json", own_facts)
    write_json_atomic(work_dir / "literature_catalog.json", lit_catalog)

    # Update checkpoint result.json with ingested counts
    res_path = output_dir / "result.json"
    if res_path.exists():
        try:
            cur_res = read_json(res_path)
        except Exception:
            cur_res = {}
    else:
        cur_res = {}

    cur_res["stage"] = "ingested"
    cur_res["summary"] = (
        f"Ingested own facts ({len(own_facts['method_components'])} method components, "
        f"{len(own_facts['artifacts'])} internal artifacts, {len(own_facts['verified_metrics'])} metric anchors) "
        f"and {lit_catalog['total_works']} verified prior works ({lit_catalog['recent_works_count']} recent)."
    )
    updated_res = preserve_output_contract(manifest.get("case_data") or {}, cur_res)
    updated_res = compact_result_payload(updated_res, max_bytes=58000)
    write_json_atomic(res_path, updated_res)

    return own_facts, lit_catalog


def main() -> int:
    parser = argparse.ArgumentParser(description="Ingest own manuscript facts and verified literature catalog.")
    parser.add_argument("--work-dir", default="/app/work", help="Working directory containing manifest.json.")
    parser.add_argument("--output-dir", default="/app/output", help="Output directory for checkpoint updates.")
    args = parser.parse_args()

    own_facts, lit_catalog = run_ingest(Path(args.work_dir), Path(args.output_dir))
    print(json.dumps({
        "status": "ok",
        "study_title": own_facts["study_title"],
        "method_components": len(own_facts["method_components"]),
        "internal_artifacts": len(own_facts["artifacts"]),
        "verified_metrics": len(own_facts["verified_metrics"]),
        "missing_evidence_flags": own_facts["missing_evidence_flags"],
        "total_literature_works": lit_catalog["total_works"],
        "recent_works_count": lit_catalog["recent_works_count"],
        "metadata_only_count": lit_catalog["metadata_only_count"],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
