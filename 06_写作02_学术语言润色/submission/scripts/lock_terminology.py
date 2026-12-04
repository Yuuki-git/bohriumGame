#!/usr/bin/env python3
"""Stage 2: Lock full-manuscript terminology, acronyms, spelling standard, and detect glossary conflicts."""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import csv
import re
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from common import (
    SCHEMA_VERSION,
    read_json,
    read_text_with_meta,
    write_json_atomic,
    write_text_atomic,
)


def _normalize_key(s: str) -> str:
    return re.sub(r"\s+", " ", s.strip().lower())


def _parse_markdown_glossary_tables(text: str, source_label: str) -> List[Dict[str, Any]]:
    """Extract glossary rows from Markdown tables in task.md or glossary.md."""
    entries: List[Dict[str, Any]] = []
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        if line.startswith("|") and line.endswith("|") and i + 1 < len(lines):
            sep = lines[i + 1].strip()
            if sep.startswith("|") and re.search(r"---", sep):
                headers = [h.strip().lower() for h in line.strip("|").split("|")]
                # Check if headers look like a glossary table
                header_joined = " ".join(headers)
                if any(
                    kw in header_joined
                    for kw in ("term", "preferred", "glossary", "source", "target", "acronym", "术语", "译法", "规范", "缩写", "禁用")
                ):
                    i += 2
                    while i < len(lines) and lines[i].strip().startswith("|"):
                        cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                        row_map = {headers[idx]: cells[idx] for idx in range(min(len(headers), len(cells)))}
                        src = ""
                        pref = ""
                        acr = ""
                        forb: List[str] = []
                        note = ""
                        for hk, val in row_map.items():
                            if not val or val in ("-", "—", "N/A"):
                                continue
                            if any(w in hk for w in ("source", "concept", "原词", "中文", "概念", "term")):
                                if not src:
                                    src = val
                            if any(w in hk for w in ("preferred", "target", "canonical", "standard", "规范", "译法", "英文")):
                                if not pref:
                                    pref = val
                            if any(w in hk for w in ("acronym", "abbr", "缩写", "简称")):
                                acr = val
                            if any(w in hk for w in ("forbidden", "avoid", "wrong", "variant", "禁用", "避免", "混用")):
                                forb.extend([x.strip() for x in re.split(r"[,;；、|]", val) if x.strip()])
                            if any(w in hk for w in ("note", "remark", "说明", "备注")):
                                note = val
                        if pref or src:
                            entries.append(
                                {
                                    "concept": src or pref,
                                    "preferred_form": pref or src,
                                    "acronym": acr,
                                    "forbidden_variants": forb,
                                    "note": note,
                                    "authority": source_label,
                                }
                            )
                        i += 1
                    continue
        i += 1
    return entries


def _parse_glossary_file(path: Path) -> List[Dict[str, Any]]:
    ext = path.suffix.lower()
    source_label = f"supplied_file:{path.name}"
    if ext == ".json":
        obj = read_json(path)
        return _parse_glossary_object(obj, source_label)
    if ext in (".csv", ".tsv"):
        text, _, _ = read_text_with_meta(path)
        delim = "\t" if ext == ".tsv" else ","
        reader = csv.DictReader(text.splitlines(), delimiter=delim)
        out: List[Dict[str, Any]] = []
        for row in reader:
            low = {k.strip().lower(): (v or "").strip() for k, v in row.items() if k}
            concept = low.get("concept") or low.get("source") or low.get("term") or low.get("zh") or ""
            pref = low.get("preferred") or low.get("preferred_form") or low.get("target") or low.get("en") or concept
            acr = low.get("acronym") or low.get("abbreviation") or ""
            forb_raw = low.get("forbidden") or low.get("forbidden_variants") or low.get("avoid") or ""
            forb = [x.strip() for x in re.split(r"[;；,|]", forb_raw) if x.strip()]
            if pref:
                out.append(
                    {
                        "concept": concept or pref,
                        "preferred_form": pref,
                        "acronym": acr,
                        "forbidden_variants": forb,
                        "note": low.get("note", ""),
                        "authority": source_label,
                    }
                )
        return out
    text, _, _ = read_text_with_meta(path)
    table_entries = _parse_markdown_glossary_tables(text, source_label)
    if table_entries:
        return table_entries
    # Simple key: value or key -> value lines
    entries: List[Dict[str, Any]] = []
    for ln in text.splitlines():
        m = re.match(r"^\s*[-*]?\s*((?:(?!->|=>)[^:=])+?)\s*(?:->|=>|:|=)\s*(.+?)\s*$", ln)
        if m:
            entries.append(
                {
                    "concept": m.group(1).strip(),
                    "preferred_form": m.group(2).strip(),
                    "acronym": "",
                    "forbidden_variants": [],
                    "note": "",
                    "authority": source_label,
                }
            )
    return entries


def _parse_glossary_object(obj: Any, source_label: str) -> List[Dict[str, Any]]:
    entries: List[Dict[str, Any]] = []
    if isinstance(obj, dict):
        if "terms" in obj and isinstance(obj["terms"], list):
            return _parse_glossary_object(obj["terms"], source_label)
        if "glossary" in obj:
            return _parse_glossary_object(obj["glossary"], source_label)
        for k, v in obj.items():
            if isinstance(v, str):
                entries.append(
                    {
                        "concept": str(k).strip(),
                        "preferred_form": v.strip(),
                        "acronym": "",
                        "forbidden_variants": [],
                        "note": "",
                        "authority": source_label,
                    }
                )
            elif isinstance(v, list):
                # Multiple entries for same key signals potential conflict if >1 distinct values
                for item in v:
                    if isinstance(item, str) and item.strip():
                        entries.append(
                            {
                                "concept": str(k).strip(),
                                "preferred_form": item.strip(),
                                "acronym": "",
                                "forbidden_variants": [],
                                "note": "",
                                "authority": source_label,
                            }
                        )
            elif isinstance(v, dict):
                entries.append(
                    {
                        "concept": str(v.get("concept") or k).strip(),
                        "preferred_form": str(v.get("preferred_form") or v.get("preferred") or v.get("target") or k).strip(),
                        "acronym": str(v.get("acronym") or "").strip(),
                        "forbidden_variants": list(v.get("forbidden_variants") or v.get("avoid") or []),
                        "note": str(v.get("note") or "").strip(),
                        "authority": source_label,
                    }
                )
    elif isinstance(obj, list):
        for item in obj:
            if isinstance(item, dict):
                concept = str(item.get("concept") or item.get("source") or item.get("term") or item.get("zh") or "").strip()
                pref = str(
                    item.get("preferred_form")
                    or item.get("preferred")
                    or item.get("target")
                    or item.get("en")
                    or concept
                ).strip()
                acr = str(item.get("acronym") or item.get("abbreviation") or "").strip()
                raw_forb = item.get("forbidden_variants") or item.get("forbidden") or item.get("avoid") or []
                if isinstance(raw_forb, str):
                    forb = [x.strip() for x in re.split(r"[;；,]", raw_forb) if x.strip()]
                else:
                    forb = [str(x).strip() for x in raw_forb if str(x).strip()]
                if pref or concept:
                    entries.append(
                        {
                            "concept": concept or pref,
                            "preferred_form": pref or concept,
                            "acronym": acr,
                            "forbidden_variants": forb,
                            "note": str(item.get("note") or "").strip(),
                            "authority": source_label,
                        }
                    )
    return entries


def lock_terminology(work_dir: Path, overrides_path: Optional[Path] = None) -> Dict[str, Any]:
    manifest = read_json(work_dir / "manifest.json")
    units = read_json(work_dir / "manuscript_units.json")
    diag_doc = read_json(work_dir / "style_and_term_diagnostics.json")
    diagnostics = diag_doc.get("diagnostics", {})

    raw_entries: List[Dict[str, Any]] = []

    # 1. Inline glossary from case.json
    case_data = manifest.get("case_data", {})
    for key in ("glossary", "terminology", "terms"):
        if key in case_data and case_data[key]:
            raw_entries.extend(_parse_glossary_object(case_data[key], f"case.json:{key}"))

    # 2. Markdown glossary tables inside task.md
    if manifest.get("task_text"):
        raw_entries.extend(_parse_markdown_glossary_tables(manifest["task_text"], "task.md"))

    # 3. External glossary files discovered in /input
    for gf_str in manifest.get("glossary_files", []):
        gf = Path(gf_str)
        if gf.is_file():
            raw_entries.extend(_parse_glossary_file(gf))

    # 4. Agent-curated overrides (optional)
    if overrides_path and overrides_path.is_file():
        raw_entries.extend(_parse_glossary_file(overrides_path))

    # Detect conflicts among supplied entries
    conflicts: List[Dict[str, Any]] = []
    concept_groups: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for e in raw_entries:
        concept_groups[_normalize_key(e["concept"])].append(e)

    locked_terms: List[Dict[str, Any]] = []
    seen_preferred: set[str] = set()

    for ckey, group in concept_groups.items():
        distinct_prefs = []
        for g in group:
            pf = g["preferred_form"]
            if pf and pf.lower() not in [d.lower() for d in distinct_prefs]:
                distinct_prefs.append(pf)

        provisional_pref = group[0]["preferred_form"]
        all_forb: List[str] = []
        acronym = ""
        authorities = sorted(set(g["authority"] for g in group))
        notes = [g["note"] for g in group if g.get("note")]
        needs_conf = False

        for g in group:
            if g.get("acronym") and not acronym:
                acronym = g["acronym"]
            for fv in g.get("forbidden_variants", []):
                if fv.lower() != provisional_pref.lower() and fv not in all_forb:
                    all_forb.append(fv)

        if len(distinct_prefs) > 1:
            needs_conf = True
            conflicts.append(
                {
                    "type": "glossary_preferred_form_conflict",
                    "concept": group[0]["concept"],
                    "competing_forms": distinct_prefs,
                    "provisional_choice": provisional_pref,
                    "authorities": authorities,
                    "detail": (
                        f"Supplied glossary maps '{group[0]['concept']}' to competing forms {distinct_prefs}. "
                        f"Provisionally locking '{provisional_pref}' and flagging for author confirmation."
                    ),
                }
            )
            # Treat non-selected competing variants as forbidden during consistency sweep?
            # Keep them as forbidden_variants so output is internally consistent while flagging author confirmation!
            for alt in distinct_prefs[1:]:
                if alt.lower() != provisional_pref.lower() and alt not in all_forb:
                    all_forb.append(alt)

        locked_terms.append(
            {
                "concept": group[0]["concept"],
                "preferred_form": provisional_pref,
                "acronym": acronym,
                "forbidden_variants": sorted(set(all_forb)),
                "authority": ", ".join(authorities),
                "needs_author_confirmation": needs_conf,
                "note": "; ".join(notes),
            }
        )
        seen_preferred.add(provisional_pref.lower())

    # 5. Merge mined hyphenation/compound drift candidates from manuscript
    for drift in diagnostics.get("hyphenation_and_compound_drift", []):
        cand = drift["canonical_candidate"]
        if cand.lower() in seen_preferred:
            continue
        variants = list(drift["variants"].keys())
        forb = [v for v in variants if v.lower() != cand.lower()]
        # Skip if already governed as a forbidden variant of an explicit glossary term
        already_governed = any(
            cand.lower() == t["preferred_form"].lower()
            or any(cand.lower() == fv.lower() for fv in t["forbidden_variants"])
            for t in locked_terms
        )
        if already_governed:
            continue
        locked_terms.append(
            {
                "concept": cand,
                "preferred_form": cand,
                "acronym": "",
                "forbidden_variants": sorted(set(forb)),
                "authority": "manuscript_auto_mined_majority",
                "needs_author_confirmation": False,
                "note": "Unified compound/hyphenation variant based on manuscript majority form.",
            }
        )
        seen_preferred.add(cand.lower())

    # 6. Build locked acronym registry + check conflicting expansions
    acronym_map: Dict[str, Dict[str, Any]] = {}
    # Seed from supplied glossary acronyms
    for t in locked_terms:
        if t.get("acronym"):
            acr = t["acronym"].strip()
            if acr in acronym_map and acronym_map[acr]["expansion"].lower() != t["preferred_form"].lower():
                conflicts.append(
                    {
                        "type": "acronym_expansion_conflict",
                        "acronym": acr,
                        "competing_forms": [acronym_map[acr]["expansion"], t["preferred_form"]],
                        "provisional_choice": acronym_map[acr]["expansion"],
                        "detail": (
                            f"Acronym '{acr}' maps to competing expansions "
                            f"'{acronym_map[acr]['expansion']}' vs '{t['preferred_form']}'."
                        ),
                    }
                )
            else:
                acronym_map[acr] = {
                    "acronym": acr,
                    "expansion": t["preferred_form"],
                    "first_mention_form": f"{t['preferred_form']} ({acr})",
                    "first_def_sent_id": None,
                    "first_use_sent_id": None,
                    "authority": t["authority"],
                    "needs_author_confirmation": t["needs_author_confirmation"],
                }

    # Merge manuscript-mined acronyms
    for ac in diagnostics.get("acronym_candidates", []):
        acr = ac["acronym"]
        all_exps = ac.get("all_expansions", [ac["expansion"]])
        if len(set(e.lower() for e in all_exps)) > 1:
            conflicts.append(
                {
                    "type": "manuscript_acronym_conflict",
                    "acronym": acr,
                    "competing_forms": all_exps,
                    "provisional_choice": ac["expansion"],
                    "detail": f"Manuscript defines acronym '{acr}' inconsistently as {all_exps}.",
                }
            )
        if acr in acronym_map:
            acronym_map[acr]["first_def_sent_id"] = ac["first_def_sent_id"]
            acronym_map[acr]["first_use_sent_id"] = ac["first_use_sent_id"]
            if acronym_map[acr]["expansion"].lower() != ac["expansion"].lower():
                conflicts.append(
                    {
                        "type": "glossary_vs_manuscript_acronym_conflict",
                        "acronym": acr,
                        "competing_forms": [acronym_map[acr]["expansion"], ac["expansion"]],
                        "provisional_choice": acronym_map[acr]["expansion"],
                        "detail": (
                            f"Supplied glossary defines '{acr}' as '{acronym_map[acr]['expansion']}', "
                            f"whereas manuscript uses '{ac['expansion']}'."
                        ),
                    }
                )
                acronym_map[acr]["needs_author_confirmation"] = True
        else:
            acronym_map[acr] = {
                "acronym": acr,
                "expansion": ac["expansion"],
                "first_mention_form": f"{ac['expansion']} ({acr})",
                "first_def_sent_id": ac["first_def_sent_id"],
                "first_use_sent_id": ac["first_use_sent_id"],
                "authority": "manuscript_first_definition",
                "needs_author_confirmation": len(set(e.lower() for e in all_exps)) > 1,
            }

    # Attach first_def_sent_id / first_use_sent_id for glossary acronyms even if not yet defined in text
    sentences = units.get("sentences", [])
    for acr, info in acronym_map.items():
        if not info.get("first_use_sent_id"):
            for s in sentences:
                if acr in s.get("acronyms_used", []):
                    info["first_use_sent_id"] = s["sent_id"]
                    break

    locked_payload: Dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "case_id": manifest["case_id"],
        "target_genre": manifest["target_genre"],
        "spelling_standard": manifest["spelling"].get("standard", "unspecified"),
        "spelling_source": manifest["spelling"].get("source", "none_detected"),
        "terms": locked_terms,
        "acronyms": sorted(acronym_map.values(), key=lambda x: x["acronym"]),
        "conflicts": conflicts,
        "acronym_anomalies_in_source": diagnostics.get("acronym_anomalies", []),
    }

    write_json_atomic(work_dir / "terminology_locked.json", locked_payload)
    write_text_atomic(work_dir / "terminology_registry.md", render_terminology_markdown(locked_payload))
    return locked_payload


def render_terminology_markdown(locked: Dict[str, Any]) -> str:
    lines: List[str] = [
        "# Locked Terminology & Acronym Registry",
        "",
        f"- **Case ID**: `{locked['case_id']}`",
        f"- **Target Genre**: `{locked['target_genre']}`",
        f"- **Spelling Standard**: `{locked['spelling_standard']}` ({locked['spelling_source']})",
        f"- **Locked Terms**: {len(locked['terms'])} | **Locked Acronyms**: {len(locked['acronyms'])} | **Conflicts Flagged**: {len(locked['conflicts'])}",
        "",
    ]

    if locked["conflicts"]:
        lines.append("## Flagged Glossary / Acronym Conflicts (Requires Author Confirmation)")
        lines.append("")
        for idx, c in enumerate(locked["conflicts"], start=1):
            lines.append(
                f"{idx}. **[{c['type']}]** {c['detail']} (Provisional choice: `{c.get('provisional_choice', '')}`)"
            )
        lines.append("")

    lines.append("## Locked Domain Terminology")
    lines.append("")
    if locked["terms"]:
        lines.append("| Concept | Canonical Preferred Form | Acronym | Forbidden / Drifted Variants | Authority | Author Confirm |")
        lines.append("| --- | --- | --- | --- | --- | --- |")
        for t in locked["terms"]:
            forb = ", ".join(f"`{v}`" for v in t["forbidden_variants"]) if t["forbidden_variants"] else "—"
            acr = f"`{t['acronym']}`" if t["acronym"] else "—"
            conf = "YES" if t["needs_author_confirmation"] else "No"
            lines.append(
                f"| {t['concept']} | **{t['preferred_form']}** | {acr} | {forb} | {t['authority']} | {conf} |"
            )
    else:
        lines.append("_No explicit terminology overrides or cross-section compound drifts detected._")
    lines.append("")

    lines.append("## Acronym First-Mention Registry")
    lines.append("")
    if locked["acronyms"]:
        lines.append("| Acronym | Canonical First-Mention Form | First Defined | First Used | Authority | Author Confirm |")
        lines.append("| --- | --- | --- | --- | --- | --- |")
        for a in locked["acronyms"]:
            conf = "YES" if a.get("needs_author_confirmation") else "No"
            lines.append(
                f"| `{a['acronym']}` | {a['first_mention_form']} | `{a.get('first_def_sent_id') or 'MISSING'}` | "
                f"`{a.get('first_use_sent_id') or '—'}` | {a['authority']} | {conf} |"
            )
    else:
        lines.append("_No domain acronyms detected._")
    lines.append("")
    return "\n".join(lines)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Lock full-manuscript terminology and acronyms.")
    parser.add_argument("--work-dir", default="/app/work", type=Path)
    parser.add_argument("--overrides", default=None, type=Path)
    args = parser.parse_args(argv)
    locked = lock_terminology(args.work_dir, args.overrides)
    print(
        f"[lock-terms] case_id={locked['case_id']} terms={len(locked['terms'])} "
        f"acronyms={len(locked['acronyms'])} conflicts={len(locked['conflicts'])}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
