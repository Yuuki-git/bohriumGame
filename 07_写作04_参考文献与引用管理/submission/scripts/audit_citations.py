#!/usr/bin/env python3
"""7-axis deterministic citation consistency, deduplication, formatting, metadata, and claim-alignment auditor."""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import json
import re
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from common import (
    PUBLICATION_YEAR_PATTERN,
    author_overlap_score,
    has_cjk,
    is_chinese_record,
    manuscript_has_text,
    normalize_doi,
    normalize_title,
    read_json,
    read_text,
    surname_to_latin_key,
    title_similarity,
    utc_now_iso,
    validate_doi_syntax,
    write_json_atomic,
)
from analyze_manuscript_citations import (
    author_year_surname_key,
    extract_citations_from_text,
    load_manuscript_blocks,
    match_parsed_ref_to_canonical,
    split_sentences_with_spans,
)
from parse_and_dedup_library import parse_bibtex, parse_formatted_reference_line


GBT_TYPE_RE = re.compile(r"\[(J/OL|C/OL|M/OL|D/OL|R/OL|S/OL|P/OL|EB/OL|J|C|M|D|R|S|P|N|Z)\]")
PARENTHETICAL_YEAR_RE = re.compile(rf"\((?:{PUBLICATION_YEAR_PATTERN}[a-z]?|n\.d\.)\)")
UNRESOLVED_TOK_RE = re.compile(r"<<(?:CITE|UNRESOLVED):[^>]*>>")


def _strip_citations_for_prose_check(blocks: Sequence[Dict[str, Any]], is_latex: bool) -> List[str]:
    tokens: List[str] = []
    for b in blocks:
        if b["section_zone"] in ("references", "footnotes") or b["type"] in ("references_heading", "footnote_def"):
            continue
        txt = b["text"]
        # Strip citations cleanly
        cites = extract_citations_from_text(txt, is_latex=is_latex)
        for c in reversed(cites):
            txt = txt[: c["start"]] + " " + txt[c["end"] :]
        txt = UNRESOLVED_TOK_RE.sub(" ", txt)
        # Extract Latin words and CJK characters
        tokens.extend(re.findall(r"[A-Za-z0-9]+|[\u4e00-\u9fff]", txt.lower()))
    return tokens


def _has_uncompressed_numeric_run(spec: str) -> bool:
    """Detect uncompressed contiguous run of >=3 numbers like '1, 2, 3' inside a bracket."""
    raw_items = [p.strip() for p in re.split(r"[,，;]+", spec) if p.strip()]
    singles: List[int] = []
    for it in raw_items:
        if it.isdigit():
            singles.append(int(it))
        else:
            # Flush singles before range
            if _max_consecutive_run(singles) >= 3:
                return True
            singles = []
    return _max_consecutive_run(singles) >= 3


def _max_consecutive_run(nums: Sequence[int]) -> int:
    if not nums:
        return 0
    best = cur = 1
    for i in range(1, len(nums)):
        if nums[i] == nums[i - 1] + 1:
            cur += 1
            best = max(best, cur)
        else:
            cur = 1
    return best


def run_audit(
    work_dir: Path,
    manuscript_path: Optional[Path] = None,
    style_override: Optional[str] = None,
    notation_override: Optional[str] = None,
    strict: bool = False,
) -> Dict[str, Any]:
    work_dir = work_dir.resolve()
    manifest = read_json(work_dir / "manifest.json") if (work_dir / "manifest.json").exists() else {}
    canon_data = read_json(work_dir / "library_canonical.json") if (work_dir / "library_canonical.json").exists() else {"records": []}
    raw_snapshot = read_json(work_dir / "library_raw_snapshot.json") if (work_dir / "library_raw_snapshot.json").exists() else {"records": []}
    dedup_data = read_json(work_dir / "dedup_decisions.json") if (work_dir / "dedup_decisions.json").exists() else {}
    plan = read_json(work_dir / "citation_plan.json") if (work_dir / "citation_plan.json").exists() else {}
    renum = read_json(work_dir / "renumbering_map.json") if (work_dir / "renumbering_map.json").exists() else {}

    canonical_records: List[Dict[str, Any]] = canon_data.get("records", [])
    canon_by_id = {r["canonical_id"]: r for r in canonical_records}
    raw_ids_valid = {r["raw_id"] for r in raw_snapshot.get("records", [])}
    raw_by_id = {r["raw_id"]: r for r in raw_snapshot.get("records", [])}

    # Resolve target manuscript to audit (or gracefully run in bibliography_only mode!)
    bibliography_only = False
    if manuscript_path is None:
        if renum.get("mode") == "bibliography_only" or plan.get("mode") == "bibliography_only":
            bibliography_only = True
        elif renum.get("synced_manuscript") and Path(renum["synced_manuscript"]).exists():
            manuscript_path = Path(renum["synced_manuscript"])
        elif manifest.get("primary_manuscript") and Path(manifest["primary_manuscript"]["path"]).exists():
            manuscript_path = Path(manifest["primary_manuscript"]["path"])
        else:
            bibliography_only = True

    if manuscript_path is not None:
        manuscript_path = manuscript_path.resolve()

    target_style = style_override or renum.get("target_style") or plan.get("target_style") or manifest.get("target_style") or "gbt7714_numeric"
    notation_mode = notation_override or renum.get("notation_mode") or plan.get("notation_mode") or manifest.get("notation_mode") or (
        "standalone_bibliography" if bibliography_only else (
            "latex_cite" if (manuscript_path and manuscript_path.suffix.lower() == ".tex") else (
                "author_year" if target_style in ("apa7", "gbt7714_author_year") else "bracket_numeric"
            )
        )
    )

    if bibliography_only:
        loaded = {"blocks": [], "existing_refs_raw": [], "footnote_entries": [], "is_latex": False}
    else:
        loaded = load_manuscript_blocks(manuscript_path)  # type: ignore[arg-type]
    blocks = loaded["blocks"]
    is_latex = loaded["is_latex"]
    is_author_year = target_style in ("apa7", "gbt7714_author_year") and notation_mode not in ("latex_cite", "footnote")

    errors: List[Dict[str, Any]] = []
    warnings: List[Dict[str, Any]] = []
    manual_items: List[Dict[str, Any]] = []
    checks: Dict[str, Dict[str, Any]] = {}

    def add_issue(axis: str, severity: str, code: str, message: str, detail: Optional[Dict[str, Any]] = None) -> None:
        item = {"axis": axis, "severity": severity, "code": code, "message": message}
        if detail:
            item["detail"] = detail
        if severity == "error":
            errors.append(item)
        else:
            warnings.append(item)

    # Scan in-text citations in strict reading order (body -> appendix)
    scan_blocks = [b for b in blocks if b["section_zone"] == "body"] + [b for b in blocks if b["section_zone"] == "appendix"]
    in_text_occurrences: List[Dict[str, Any]] = []
    for b in scan_blocks:
        if b["type"] in ("code_fence", "code_line"):
            continue
        cites = extract_citations_from_text(b["text"], is_latex=is_latex)
        for c in cites:
            in_text_occurrences.append({"block_id": b["block_id"], "block_type": b["type"], **c})

    # ------------------------------------------------------------------
    # AXIS 1: Bi-Directional 1-to-1 Sync & Continuous Sequential Ordering
    # ------------------------------------------------------------------
    ax1_errors_before = len(errors)
    existing_refs = loaded["existing_refs_raw"]
    footnote_mode = not bibliography_only and notation_mode == "footnote"
    grounding_entries = loaded["footnote_entries"] if footnote_mode else existing_refs
    bib_entries_parsed: List[Dict[str, Any]] = []
    cited_canonical_ids: List[str] = []
    empty_input = not canonical_records and not manuscript_has_text(blocks)
    if empty_input:
        add_issue("bidirectional_sync", "error", "empty_input", "No manuscript text or reference library records are available to audit.")

    if bibliography_only:
        # Load formatted references or canonical records for bibliography-only auditing
        ref_md = work_dir / "references_formatted.md"
        if ref_md.exists():
            for idx, ln in enumerate(read_text(ref_md).splitlines(), 1):
                s = ln.strip()
                if s and not s.startswith("#"):
                    pr = parse_formatted_reference_line(s, ref_md.name, idx)
                    if pr:
                        bib_entries_parsed.append(pr)
        for ent in renum.get("entries") or []:
            if ent.get("canonical_id"):
                cited_canonical_ids.append(ent["canonical_id"])
        if not cited_canonical_ids:
            cited_canonical_ids = [r["canonical_id"] for r in canonical_records]
        checks["bidirectional_sync"] = {
            "passed": not empty_input,
            "applicable": empty_input,
            "mode": "empty_input" if empty_input else "bibliography_only",
            "bibliography_entries_checked": len(bib_entries_parsed) or len(cited_canonical_ids),
        }
    elif notation_mode == "latex_cite":
        cited_keys: List[str] = []
        for occ in in_text_occurrences:
            if occ["notation"] == "latex_cite":
                for k in occ["targets"]:
                    if k not in cited_keys:
                        cited_keys.append(k)
        # Collect bib keys from \bibitem or references_canonical.bib
        bib_keys: List[str] = []
        if existing_refs:
            for er in existing_refs:
                if er.get("key"):
                    bib_keys.append(er["key"])
                    if er.get("parsed"):
                        bib_entries_parsed.append(er["parsed"])
        else:
            bib_path = work_dir / "references_canonical.bib"
            if bib_path.exists():
                bib_recs = parse_bibtex(read_text(bib_path), bib_path.name)
                bib_keys = [r["original_key"] for r in bib_recs]
                bib_entries_parsed = bib_recs

        dangling = [k for k in cited_keys if k not in set(bib_keys)]
        uncited = [k for k in bib_keys if k not in set(cited_keys)]
        if dangling:
            add_issue("bidirectional_sync", "error", "dangling_latex_citations", f"Dangling LaTeX \\cite keys missing from bibliography: {dangling}", {"keys": dangling})
        if uncited:
            add_issue("bidirectional_sync", "error", "uncited_bibliography_entries", f"Uncited bibliography keys in .bib/thebibliography: {uncited}", {"keys": uncited})
        for k in cited_keys:
            for r in canonical_records:
                if k == r["citekey"] or k in (r.get("alias_keys") or []):
                    if r["canonical_id"] not in cited_canonical_ids:
                        cited_canonical_ids.append(r["canonical_id"])
                    break

    elif is_author_year:
        bib_entries_parsed = [er["parsed"] for er in existing_refs if er.get("parsed")]
        if not existing_refs and in_text_occurrences:
            add_issue("bidirectional_sync", "error", "missing_bibliography_section", "In-text author-year citations found, but manuscript has no References section.")
        # Match every in-text author-year clause to bibliography entries (disambiguating single vs multi-author & year suffixes)
        matched_bib_indices: Set[int] = set()
        dangling_ay: List[str] = []
        for occ in in_text_occurrences:
            if occ["notation"] != "author_year":
                continue
            for ay in occ["targets"]:
                first_k = author_year_surname_key(ay["first_author"])
                yr = ay["year"]
                yr_suf = (ay.get("year_suffix") or "").lower()
                adisp = ay.get("author_display") or ""
                has_etal = bool(re.search(r"(?:\bet\s+al\.?|等)\s*$", adisp, re.I))
                second_k = ""
                if not has_etal:
                    p_two = re.split(r"\s+(?:and|&)\s+|和|、", adisp, maxsplit=1, flags=re.I)
                    if len(p_two) == 2 and p_two[1].strip():
                        second_k = author_year_surname_key(p_two[1].strip())

                best_idx: Optional[int] = None
                best_score = -999.0
                for idx, er in enumerate(existing_refs):
                    pr = er.get("parsed") or {}
                    p_yr = pr.get("year")
                    p_auths = pr.get("authors") or []
                    raw_l = er["raw_line"]
                    yr_match = (p_yr == yr) or (yr is not None and str(yr) in raw_l)
                    auth_match = (
                        (p_auths and surname_to_latin_key(p_auths[0]) == first_k and bool(first_k))
                        or (ay["first_author"].lower() in raw_l.lower())
                    )
                    if not (yr_match and auth_match):
                        continue
                    sc = 1.0
                    if yr_suf:
                        if re.search(rf"\b{yr}{re.escape(yr_suf)}\b", raw_l, re.I):
                            sc += 5.0
                        else:
                            sc -= 2.0
                    elif yr is not None and re.search(rf"\b{yr}[a-z]\b", raw_l):
                        sc -= 1.5
                    # Disambiguate single-author Smith (2020) vs two-author Smith & Lee (2020) vs Smith et al. (2020)
                    raw_has_etal = bool(re.search(r"\bet\s+al\.?|等", raw_l, re.I))
                    if has_etal:
                        if len(p_auths) >= 3 or raw_has_etal:
                            sc += 3.0
                        elif len(p_auths) == 2:
                            sc += 1.0
                    elif second_k:
                        if len(p_auths) == 2 and surname_to_latin_key(p_auths[1]) == second_k:
                            sc += 4.0
                        elif len(p_auths) >= 2 and surname_to_latin_key(p_auths[1]) == second_k:
                            sc += 3.0
                        elif second_k in raw_l.lower():
                            sc += 2.0
                    else:
                        if len(p_auths) == 1 and not raw_has_etal:
                            sc += 3.0
                        elif len(p_auths) == 2:
                            sc += 1.0
                    if idx not in matched_bib_indices:
                        sc += 0.25
                    if sc > best_score:
                        best_score = sc
                        best_idx = idx
                if best_idx is not None:
                    matched_bib_indices.add(best_idx)
                else:
                    dangling_ay.append(ay["raw_clause"])
        if dangling_ay:
            add_issue("bidirectional_sync", "error", "dangling_author_year_citations", f"In-text author-year citations missing from References list: {dangling_ay}", {"clauses": dangling_ay})
        uncited_idx = [i + 1 for i in range(len(existing_refs)) if i not in matched_bib_indices]
        if uncited_idx:
            add_issue("bidirectional_sync", "error", "uncited_bibliography_entries", f"Bibliography entries at positions {uncited_idx} are never cited in text.", {"positions": uncited_idx})
        for er in existing_refs:
            cid, _, _ = match_parsed_ref_to_canonical(er.get("parsed") or {}, canonical_records)
            if cid and cid not in cited_canonical_ids:
                cited_canonical_ids.append(cid)

    else:
        # Sequential numeric (bracket, superscript, or footnote)
        first_seen_order: List[int] = []
        bib_nums: List[int] = []
        if footnote_mode:
            cited_keys = list(dict.fromkeys(
                f"footnote:{key}" for occ in in_text_occurrences if occ["notation"] == "footnote"
                for key in occ["targets"]
            ))
            bib_keys = [entry["key"] for entry in grounding_entries]
            for code, keys in (
                ("dangling_footnotes", set(cited_keys) - set(bib_keys)),
                ("uncited_footnote_definitions", set(bib_keys) - set(cited_keys)),
                ("duplicate_footnote_definitions", {key for key, count in Counter(bib_keys).items() if count > 1}),
            ):
                if keys:
                    add_issue("bidirectional_sync", "error", code, f"Footnote sync check {code}: {sorted(keys)}.", {"keys": sorted(keys)})
            for er in grounding_entries:
                parsed = er.get("parsed") or {}
                if parsed:
                    bib_entries_parsed.append(parsed)
                if er["key"] in cited_keys:
                    cid, _, _ = match_parsed_ref_to_canonical(parsed, canonical_records)
                    if cid and cid not in cited_canonical_ids:
                        cited_canonical_ids.append(cid)
            # Compare IDs first. Check numbering separately when the notes use numeric IDs.
            if all(key.removeprefix("footnote:").isdigit() for key in cited_keys + bib_keys):
                first_seen_order = [int(key.removeprefix("footnote:")) for key in cited_keys]
                bib_nums = [int(key.removeprefix("footnote:")) for key in bib_keys]
            bib_nums.sort()
        else:
            first_seen_order = list(dict.fromkeys(
                num for occ in in_text_occurrences
                if occ["notation"] in ("bracket_numeric", "superscript_numeric") for num in occ["targets"]
            ))
            for idx, er in enumerate(existing_refs, 1):
                pr = er.get("parsed")
                if pr:
                    bib_entries_parsed.append(pr)
                m_n = re.match(r"^(?:\[(\d+)\]|(\d+)\.|\((\d+)\))\s+", er["raw_line"])
                if m_n:
                    n_val = int(m_n.group(1) or m_n.group(2) or m_n.group(3))
                    bib_nums.append(n_val)
                else:
                    add_issue("bidirectional_sync", "error", "unnumbered_bibliography_entry", f"Bibliography line lacks sequential number: {er['raw_line'][:80]}")

        cited_set = set(first_seen_order)
        bib_set = set(bib_nums)
        dangling = sorted(cited_set - bib_set)
        uncited = sorted(bib_set - cited_set)
        dup_nums = sorted([n for n, c in Counter(bib_nums).items() if c > 1])

        if dangling and not footnote_mode:
            add_issue("bidirectional_sync", "error", "dangling_in_text_citations", f"Dangling in-text numeric citations not in bibliography: {dangling}", {"numbers": dangling})
        if uncited and not footnote_mode:
            add_issue("bidirectional_sync", "error", "uncited_bibliography_entries", f"Uncited bibliography entries present in reference list: {uncited}", {"numbers": uncited})
        if dup_nums and not footnote_mode:
            add_issue("bidirectional_sync", "error", "duplicate_bibliography_numbers", f"Duplicate bibliography numbers detected: {dup_nums}", {"numbers": dup_nums})
        expected_seq = list(range(1, len(bib_nums) + 1))
        if bib_nums and bib_nums != expected_seq:
            add_issue("bidirectional_sync", "error", "non_continuous_bibliography_numbering", f"Bibliography numbering is not continuous 1..{len(bib_nums)}: {bib_nums}")
        if first_seen_order and first_seen_order != list(range(1, len(first_seen_order) + 1)):
            add_issue("bidirectional_sync", "error", "out_of_order_first_appearance", f"Citations do not appear in continuous 1..N first-appearance order: {first_seen_order}", {"first_seen_order": first_seen_order})

        if not footnote_mode:
            for er in existing_refs:
                cid, _, _ = match_parsed_ref_to_canonical(er.get("parsed") or {}, canonical_records)
                if cid and cid not in cited_canonical_ids:
                    cited_canonical_ids.append(cid)

    if not bibliography_only:
        checks["bidirectional_sync"] = {
            "passed": len(errors) == ax1_errors_before,
            "in_text_markers_checked": len(in_text_occurrences),
            "bibliography_entries_checked": len(grounding_entries),
            "cited_canonical_ids": cited_canonical_ids,
        }

    # ------------------------------------------------------------------
    # AXIS 2: Placement & Notation Quality
    # ------------------------------------------------------------------
    ax2_errors_before = len(errors)
    if bibliography_only:
        checks["placement_and_notation"] = {"passed": True, "applicable": False, "mode": "bibliography_only"}
    else:
        for b in scan_blocks:
            if UNRESOLVED_TOK_RE.search(b["text"]):
                hits = UNRESOLVED_TOK_RE.findall(b["text"])
                add_issue("placement_and_notation", "error", "unresolved_citation_placeholder", f"Unresolved citation marker remains in {b['block_id']}: {hits}", {"block_id": b["block_id"], "markers": hits})
            if b["type"] == "heading":
                hc = extract_citations_from_text(b["text"], is_latex=is_latex)
                if hc:
                    add_issue("placement_and_notation", "warning", "citation_on_heading", f"Citation placed directly on heading {b['block_id']}: {b['text']}")

        for occ in in_text_occurrences:
            if occ["notation"] in ("bracket_numeric", "superscript_numeric"):
                spec = occ.get("spec", "")
                if spec and _has_uncompressed_numeric_run(spec):
                    add_issue("placement_and_notation", "error", "uncompressed_numeric_range", f"Uncompressed contiguous numeric citation '{occ['raw']}' in {occ['block_id']} (3+ consecutive numbers should compress to a range).", {"raw": occ["raw"], "block_id": occ["block_id"]})
                targs = occ["targets"]
                if len(targs) > 1 and targs != sorted(targs):
                    add_issue("placement_and_notation", "error", "unsorted_multi_citation", f"Unsorted multi-citation '{occ['raw']}' in {occ['block_id']}.", {"raw": occ["raw"]})
                if len(targs) != len(set(targs)):
                    add_issue("placement_and_notation", "error", "duplicate_number_in_citation", f"Duplicate reference number inside single citation '{occ['raw']}' in {occ['block_id']}.", {"raw": occ["raw"]})

        # Detect mixed notation when strictly numeric
        if notation_mode in ("bracket_numeric", "superscript_numeric"):
            ay_mixed = [o["raw"] for o in in_text_occurrences if o["notation"] == "author_year" and o.get("form") == "parenthetical"]
            if ay_mixed:
                add_issue("placement_and_notation", "warning", "mixed_citation_notation", f"Parenthetical author-year marker(s) found in a numeric-style manuscript: {ay_mixed[:5]}")

        checks["placement_and_notation"] = {"passed": len(errors) == ax2_errors_before}

    # ------------------------------------------------------------------
    # AXIS 3: Deduplication Integrity & Homonymous-Author Protection
    # ------------------------------------------------------------------
    ax3_errors_before = len(errors)
    # 3a. Verify zero duplicate DOIs / arXiv / titles in final bibliography
    seen_dois: Dict[str, int] = {}
    seen_arxivs: Dict[str, int] = {}
    doi_by_entry: List[str] = []
    for idx, pr in enumerate(bib_entries_parsed, 1):
        dcheck = validate_doi_syntax(pr.get("doi_raw") or pr.get("doi") or "")
        doi_by_entry.append(dcheck["normalized"] if dcheck["valid"] else "")
        if dcheck["valid"]:
            dn = dcheck["normalized"]
            if dn in seen_dois:
                add_issue("deduplication_integrity", "error", "duplicate_doi_in_final_bib", f"Duplicate DOI {dn} at bibliography entries #{seen_dois[dn]} and #{idx}.")
            seen_dois[dn] = idx
        arx = pr.get("arxiv_id") or ""
        if arx:
            if arx in seen_arxivs:
                add_issue("deduplication_integrity", "error", "duplicate_arxiv_in_final_bib", f"Duplicate arXiv ID {arx} at bibliography entries #{seen_arxivs[arx]} and #{idx}.")
            seen_arxivs[arx] = idx

    for i in range(len(bib_entries_parsed)):
        for j in range(i + 1, len(bib_entries_parsed)):
            if doi_by_entry[i] and doi_by_entry[j] and doi_by_entry[i] != doi_by_entry[j]:
                continue
            ti, tj = bib_entries_parsed[i].get("title", ""), bib_entries_parsed[j].get("title", "")
            if ti and tj and title_similarity(ti, tj) >= 0.92 and author_overlap_score(bib_entries_parsed[i].get("authors", []), bib_entries_parsed[j].get("authors", [])) >= 0.5:
                add_issue("deduplication_integrity", "error", "duplicate_title_in_final_bib", f"Near-duplicate titles remain in final bibliography (#{i+1} and #{j+1}): {ti!r}")

    # 3b. Check each complete cluster for conflicting valid DOIs.
    for cl in dedup_data.get("merged_clusters", []):
        raw_members = [raw_by_id[rid] for rid in cl.get("merged_raw_ids", []) if rid in raw_by_id]
        checks_for_members = [validate_doi_syntax(m.get("doi_raw") or m.get("doi") or "") for m in raw_members]
        distinct_dois = {check["normalized"] for check in checks_for_members if check["valid"]}
        if len(distinct_dois) > 1:
            add_issue("deduplication_integrity", "error", "illegal_distinct_doi_merge", f"Cluster {cl['canonical_id']} illegally merged distinct valid DOIs: {sorted(distinct_dois)}")

    checks["deduplication_integrity"] = {
        "passed": len(errors) == ax3_errors_before,
        "merged_clusters_audited": len(dedup_data.get("merged_clusters", [])),
        "rejected_near_duplicates_logged": len(dedup_data.get("rejected_near_duplicates", [])),
    }

    # ------------------------------------------------------------------
    # AXIS 4: Style & Format Conformance
    # ------------------------------------------------------------------
    ax4_errors_before = len(errors)
    ref_lines_to_check = [er["raw_line"] for er in grounding_entries]
    if not ref_lines_to_check and (work_dir / "references_formatted.md").exists():
        ref_lines_to_check = [
            ln.strip()
            for ln in read_text(work_dir / "references_formatted.md").splitlines()
            if ln.strip() and not ln.strip().startswith("#")
        ]

    for idx, line in enumerate(ref_lines_to_check, 1):
        # Strip LaTeX \bibitem{key} prefix if present
        has_bibitem_number = is_latex and line.startswith(r"\bibitem")
        clean_line = re.sub(r"^\\bibitem(?:\[[^\]]*\])?\{[^}]+\}\s*", "", line)
        if target_style in ("gbt7714_numeric", "gbt7714_author_year"):
            if not GBT_TYPE_RE.search(clean_line):
                add_issue("style_conformance", "error", "gbt_missing_type_indicator", f"GB/T 7714 entry #{idx} missing document type indicator ([J]/[C]/[M]/[D]/[EB/OL]): {clean_line[:85]}")
            if target_style == "gbt7714_numeric" and not has_bibitem_number and not re.match(r"^\[\d+\]\s+", clean_line):
                add_issue("style_conformance", "error", "gbt_missing_bracket_number", f"GB/T 7714 numeric entry #{idx} must start with '[n] ': {clean_line[:80]}")
            # Check CN/EN et al vs 等 consistency
            pre_type = clean_line.split("[")[0] if "[" in clean_line else clean_line[:60]
            if re.search(r",\s*等\b", clean_line) and not has_cjk(clean_line.replace("等", "")):
                add_issue("style_conformance", "error", "gbt_wrong_cn_et_al", f"GB/T 7714 English entry #{idx} erroneously uses '等' instead of 'et al': {clean_line[:85]}")
            if re.search(r"\bet\s+al\b", clean_line, re.I) and has_cjk(clean_line):
                # Allow if it's purely in title/bilingual note, flag if in author slot
                author_slot = clean_line.split(".")[0]
                if has_cjk(author_slot) and re.search(r"\bet\s+al\b", author_slot, re.I):
                    add_issue("style_conformance", "error", "gbt_wrong_en_et_al", f"GB/T 7714 Chinese entry #{idx} erroneously uses 'et al' instead of '等': {clean_line[:85]}")
            if re.search(r"\]\s*[。，]|，\s*(?:19|20)\d{2}\b", clean_line):
                add_issue("style_conformance", "warning", "gbt_fullwidth_punctuation", f"GB/T 7714 entry #{idx} contains full-width separator punctuation; standard requires half-width ASCII punctuation.")
        elif target_style == "apa7":
            if not PARENTHETICAL_YEAR_RE.search(clean_line):
                add_issue("style_conformance", "error", "apa_missing_year_parens", f"APA 7th entry #{idx} missing parenthetical year '(YYYY)': {clean_line[:85]}")
            if "DOI:" in clean_line and "https://doi.org/" not in clean_line:
                add_issue("style_conformance", "warning", "apa_non_url_doi", f"APA 7th entry #{idx} should format DOI as https://doi.org/... rather than 'DOI:'.")
        elif target_style == "ieee":
            if not has_bibitem_number and not re.match(r"^\[\d+\]\s+", clean_line):
                add_issue("style_conformance", "error", "ieee_missing_bracket_number", f"IEEE entry #{idx} must start with '[n] ': {clean_line[:80]}")
        elif target_style == "nature":
            if not has_bibitem_number and not re.match(r"^\d+\.\s+", clean_line):
                add_issue("style_conformance", "error", "nature_missing_number", f"Nature entry #{idx} must start with 'n. ': {clean_line[:80]}")
            if not PARENTHETICAL_YEAR_RE.search(clean_line):
                add_issue("style_conformance", "error", "nature_missing_year", f"Nature entry #{idx} missing '(YYYY)': {clean_line[:80]}")
        elif target_style == "vancouver":
            if not has_bibitem_number and not re.match(r"^\d+\.\s+", clean_line):
                add_issue("style_conformance", "error", "vancouver_missing_number", f"Vancouver entry #{idx} must start with 'n. ': {clean_line[:80]}")

    checks["style_conformance"] = {
        "passed": len(errors) == ax4_errors_before,
        "target_style": target_style,
        "entries_checked": len(ref_lines_to_check),
    }

    # ------------------------------------------------------------------
    # AXIS 5: Metadata Completeness & Anti-Fabrication Verification
    # ------------------------------------------------------------------
    ax5_errors_before = len(errors)
    checked_cids_ax5: Set[str] = set()
    # Verify every bibliography entry traces to canonical library -> raw snapshot
    for idx, er in enumerate(grounding_entries, 1):
        cid, score, reason = match_parsed_ref_to_canonical(er.get("parsed") or {}, canonical_records)
        if not cid:
            add_issue("metadata_and_anti_fabrication", "error", "ungrounded_bibliography_entry", f"Bibliography entry #{idx} cannot be traced to any input library record: {er['raw_line'][:90]}")
            continue
        checked_cids_ax5.add(cid)
        rec = canon_by_id[cid]
        raw_links = [rid for rid in (rec.get("merged_raw_ids") or []) if rid in raw_ids_valid]
        if raw_ids_valid and not raw_links:
            add_issue("metadata_and_anti_fabrication", "error", "missing_raw_snapshot_provenance", f"Canonical record {cid} has no traceable raw_id in library_raw_snapshot.json.")
        if rec.get("verification_status") == "suspected_fabricated":
            add_issue("metadata_and_anti_fabrication", "error", "cited_suspected_fabricated_entry", f"Cited reference {cid} ({rec['citekey']}) is flagged as suspected_fabricated!")
        elif rec.get("verification_status") == "incomplete_metadata":
            issue_msgs = [i["detail"] for i in rec.get("metadata_issues") or []]
            add_issue("metadata_and_anti_fabrication", "warning", "cited_incomplete_metadata", f"Cited reference {cid} ({rec['citekey']}) has incomplete metadata in source library: {'; '.join(issue_msgs[:3])}")
            manual_items.append({
                "category": "metadata_confirmation",
                "canonical_id": cid,
                "citekey": rec["citekey"],
                "title": rec.get("title", ""),
                "issues": issue_msgs,
            })

    # Also verify cited_canonical_ids when bibliography lives in external .bib (LaTeX) or footnotes
    for cid in cited_canonical_ids:
        if cid in checked_cids_ax5:
            continue
        rec = canon_by_id.get(cid)
        if not rec:
            add_issue("metadata_and_anti_fabrication", "error", "ungrounded_canonical_id", f"Cited canonical_id {cid} missing from canonical library.")
            continue
        raw_links = [rid for rid in (rec.get("merged_raw_ids") or []) if rid in raw_ids_valid]
        if raw_ids_valid and not raw_links:
            add_issue("metadata_and_anti_fabrication", "error", "missing_raw_snapshot_provenance", f"Canonical record {cid} has no traceable raw_id in library_raw_snapshot.json.")
        if rec.get("verification_status") == "suspected_fabricated":
            sev = "warning" if bibliography_only else "error"
            add_issue("metadata_and_anti_fabrication", sev, "cited_suspected_fabricated_entry", f"Reference {cid} ({rec['citekey']}) is flagged as suspected_fabricated!")
            if bibliography_only:
                manual_items.append({
                    "category": "suspected_fabricated",
                    "canonical_id": cid,
                    "citekey": rec["citekey"],
                    "title": rec.get("title", ""),
                    "issues": [i["detail"] for i in rec.get("metadata_issues") or []],
                })
        elif rec.get("verification_status") == "incomplete_metadata":
            issue_msgs = [i["detail"] for i in rec.get("metadata_issues") or []]
            add_issue("metadata_and_anti_fabrication", "warning", "cited_incomplete_metadata", f"Reference {cid} ({rec['citekey']}) has metadata anomalies/gaps in source library: {'; '.join(issue_msgs[:3])}")
            manual_items.append({
                "category": "metadata_confirmation",
                "canonical_id": cid,
                "citekey": rec["citekey"],
                "title": rec.get("title", ""),
                "issues": issue_msgs,
            })

    # Verify honest offline policy
    for cid in cited_canonical_ids:
        rec = canon_by_id.get(cid)
        if rec and rec.get("external_verification") == "verified_online_fake":
            add_issue("metadata_and_anti_fabrication", "error", "dishonest_verification_claim", f"Record {cid} falsely claims online verification.")

    checks["metadata_and_anti_fabrication"] = {
        "passed": len(errors) == ax5_errors_before,
        "cited_canonical_checked": len(cited_canonical_ids),
        "manual_confirmation_count": len(manual_items),
    }

    # ------------------------------------------------------------------
    # AXIS 6: Claim-to-Reference Alignment Ledger Coverage
    # ------------------------------------------------------------------
    ax6_errors_before = len(errors)
    if bibliography_only:
        checks["claim_alignment_ledger"] = {"passed": True, "applicable": False, "mode": "bibliography_only", "alignment_records": 0, "mismatch_count": 0, "insufficient_library_evidence_count": 0}
    else:
        alignments = plan.get("claim_alignments") or []
        valid_statuses = {"supported", "partial_support", "mismatch", "insufficient_library_evidence"}
        aligned_cids: Set[str] = set()
        mismatch_count = 0
        insufficient_count = 0

        for al in alignments:
            st = al.get("alignment_status")
            cid = al.get("canonical_id")
            if st not in valid_statuses:
                add_issue("claim_alignment_ledger", "error", "invalid_alignment_status", f"Alignment record {al.get('citation_point_id')} has invalid status: {st!r}")
            if not (al.get("evidence_basis") or "").strip():
                add_issue("claim_alignment_ledger", "error", "missing_alignment_evidence_basis", f"Alignment record {al.get('citation_point_id')} lacks evidence_basis.")
            if cid:
                aligned_cids.add(cid)
            if st == "mismatch":
                mismatch_count += 1
                add_issue("claim_alignment_ledger", "error" if strict else "warning", "claim_reference_mismatch", f"Claim alignment mismatch at {al.get('citation_point_id')} ({cid}): {al.get('evidence_basis', '')}")
            elif st == "insufficient_library_evidence":
                insufficient_count += 1
                manual_items.append({
                    "category": "claim_verification",
                    "citation_point_id": al.get("citation_point_id"),
                    "canonical_id": cid,
                    "sentence": (al.get("sentence_text") or "")[:140],
                    "reason": al.get("evidence_basis", ""),
                })

        uncovered_cids = [cid for cid in cited_canonical_ids if cid not in aligned_cids]
        if uncovered_cids:
            add_issue("claim_alignment_ledger", "error", "missing_claim_alignment_coverage", f"Cited canonical references missing from claim_alignments ledger: {uncovered_cids}", {"canonical_ids": uncovered_cids})

        checks["claim_alignment_ledger"] = {
            "passed": len(errors) == ax6_errors_before,
            "alignment_records": len(alignments),
            "mismatch_count": mismatch_count,
            "insufficient_library_evidence_count": insufficient_count,
        }

    # ------------------------------------------------------------------
    # AXIS 7: Editable Manuscript Body Integrity
    # ------------------------------------------------------------------
    ax7_errors_before = len(errors)
    body_preservation_ratio = 1.0
    if bibliography_only:
        checks["manuscript_body_integrity"] = {"passed": True, "applicable": False, "mode": "bibliography_only", "prose_preservation_ratio": 1.0}
    else:
        orig_pm = manifest.get("primary_manuscript")
        if orig_pm and Path(orig_pm["path"]).exists() and manuscript_path and Path(orig_pm["path"]).resolve() != manuscript_path:
            orig_loaded = load_manuscript_blocks(Path(orig_pm["path"]))
            orig_toks = Counter(_strip_citations_for_prose_check(orig_loaded["blocks"], is_latex=orig_loaded["is_latex"]))
            new_toks = Counter(_strip_citations_for_prose_check(blocks, is_latex=is_latex))
            total_orig = sum(orig_toks.values())
            if total_orig > 0:
                preserved = sum((orig_toks & new_toks).values())
                body_preservation_ratio = round(preserved / total_orig, 4)
                if body_preservation_ratio < 0.85:
                    add_issue("manuscript_body_integrity", "error", "body_prose_corrupted", f"Non-citation manuscript prose preservation dropped to {body_preservation_ratio:.2%} (< 85%).")

        checks["manuscript_body_integrity"] = {
            "passed": len(errors) == ax7_errors_before,
            "prose_preservation_ratio": body_preservation_ratio,
        }

    # Overall verdict
    if errors:
        overall_status = "FAIL"
    elif warnings:
        overall_status = "PASS_WITH_WARNINGS"
    else:
        overall_status = "PASS"

    report = {
        "schema_version": "2.0",
        "mode": "empty_input" if empty_input else ("bibliography_only" if bibliography_only else "manuscript_and_library"),
        "generated_at": utc_now_iso(),
        "audited_manuscript": str(manuscript_path) if manuscript_path else None,
        "target_style": target_style,
        "notation_mode": notation_mode,
        "strict_mode": strict,
        "overall_status": overall_status,
        "score_summary": {
            "axes_passed": sum(1 for c in checks.values() if c["passed"]),
            "axes_total": len(checks),
            "error_count": len(errors),
            "warning_count": len(warnings),
            "manual_confirmation_items_count": len(manual_items),
        },
        "checks": checks,
        "errors": errors,
        "warnings": warnings,
        "manual_confirmation_items": manual_items,
    }

    write_json_atomic(work_dir / "citation_audit_report.json", report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Run 7-axis deterministic citation consistency & alignment audit.")
    parser.add_argument("--work-dir", type=Path, default=Path("/app/work"))
    parser.add_argument("--manuscript", type=Path, default=None)
    parser.add_argument("--style", type=str, default=None)
    parser.add_argument("--notation", type=str, default=None)
    parser.add_argument("--strict", action="store_true", help="Exit with code 1 if any error-severity check fails.")
    args = parser.parse_args()

    report = run_audit(
        work_dir=args.work_dir,
        manuscript_path=args.manuscript,
        style_override=args.style,
        notation_override=args.notation,
        strict=args.strict,
    )
    print(json.dumps({
        "overall_status": report["overall_status"],
        "score_summary": report["score_summary"],
        "errors": report["errors"],
        "warnings_count": len(report["warnings"]),
    }, ensure_ascii=False, indent=2))
    if args.strict and report["overall_status"] == "FAIL":
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
