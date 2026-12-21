#!/usr/bin/env python3
"""Read-only case material inventory & work-level deduplication helper.

Usage:
  PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/inventory_case.py <path/to/input.json> [--extra-dir <dir>]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

sys.dont_write_bytecode = True

DECLARED_PATH_FIELDS = (
    "source_index",
    "instructions",
    "output_requirements",
    "existing_library",
    "evidence_file",
    "change_requests",
    "brief",
    "provenance",
    "source_cards",
    "manifest",
)

LIMITED_ACCESS_HINTS = (
    "abstract",
    "excerpt",
    "metadata",
    "access_failed",
    "unavailable",
    "paywall",
    "restricted",
    "unread",
    "missing",
    "partial",
    "未取得全文",
    "仅摘要",
    "摘录",
)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def normalize_doi(raw: Any) -> str:
    if not isinstance(raw, str):
        return ""
    s = raw.strip().lower()
    if not s:
        return ""
    s = re.sub(r"^https?://(dx\.)?doi\.org/", "", s)
    s = re.sub(r"^doi:\s*", "", s)
    s = s.strip().rstrip(".,;")
    if s.startswith("10.") or any(p in s for p in ("isbn", "issn", "gb/t", "iso ", "iupac")):
        return s
    return ""


def normalize_title(raw: Any) -> str:
    if not isinstance(raw, str):
        return ""
    cleaned = re.sub(r"[^0-9a-zA-Z\u4e00-\u9fff]+", "", raw.lower())
    return cleaned if len(cleaned) >= 6 else ""


def safe_load_json(path: Path) -> tuple[Any | None, str | None]:
    try:
        return json.loads(path.read_text(encoding="utf-8")), None
    except Exception as exc:
        return None, f"{type(exc).__name__}: {exc}"


def extract_list(data: Any, candidate_keys: tuple[str, ...]) -> list[Any]:
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for key in candidate_keys:
            val = data.get(key)
            if isinstance(val, list):
                return val
    return []


def parse_source_card_text(text: str, rel_path: str) -> dict[str, Any]:
    """Extract lightweight metadata fields from a Markdown/YAML/TXT source card."""
    meta: dict[str, Any] = {
        "origin": "source_card",
        "path": rel_path,
        "source_id": "",
        "work_id": "",
        "title": "",
        "identifier": "",
        "url": "",
        "read_scope": "",
        "read_status": "",
    }
    patterns = {
        "source_id": r"(?im)^\s*(?:[-*]\s*)?(?:\*\*)?source_id(?:\*\*)?\s*[:：]\s*`?([^`\r\n]+?)`?\s*$",
        "work_id": r"(?im)^\s*(?:[-*]\s*)?(?:\*\*)?work_id(?:\*\*)?\s*[:：]\s*`?([^`\r\n]+?)`?\s*$",
        "title": r"(?im)^\s*(?:[-*]\s*)?(?:\*\*)?(?:title|标题)(?:\*\*)?\s*[:：]\s*(.+?)\s*$",
        "identifier": r"(?im)^\s*(?:[-*]\s*)?(?:\*\*)?(?:identifier|doi|文献标识)(?:\*\*)?\s*[:：]\s*`?([^`\r\n]+?)`?\s*$",
        "url": r"(?im)^\s*(?:[-*]\s*)?(?:\*\*)?(?:url|link|链接)(?:\*\*)?\s*[:：]\s*<?(https?://[^\s>]+)>?\s*$",
        "read_scope": r"(?im)^\s*(?:[-*]\s*)?(?:\*\*)?(?:read_scope|阅读范围)(?:\*\*)?\s*[:：]\s*`?([^`\r\n]+?)`?\s*$",
        "read_status": r"(?im)^\s*(?:[-*]\s*)?(?:\*\*)?(?:read_status|读取状态|访问状态)(?:\*\*)?\s*[:：]\s*`?([^`\r\n]+?)`?\s*$",
    }
    for key, pat in patterns.items():
        m = re.search(pat, text)
        if m:
            meta[key] = m.group(1).strip().strip("\"'")

    if not meta["title"]:
        m_h1 = re.search(r"(?m)^#\s+(.+?)\s*$", text)
        if m_h1:
            meta["title"] = m_h1.group(1).strip()

    if not meta["identifier"]:
        m_doi = re.search(r"(10\.\d{4,9}/[^\s\"'<>`]+)", text)
        if m_doi:
            meta["identifier"] = m_doi.group(1).rstrip(".,;)")

    return meta


def parse_source_card_file(path: Path, case_dir: Path) -> list[dict[str, Any]]:
    rel = path.relative_to(case_dir).as_posix()
    if path.suffix.lower() == ".json":
        data, err = safe_load_json(path)
        if err or data is None:
            return [{"origin": "source_card", "path": rel, "parse_error": err}]
        items = extract_list(data, ("sources", "cards", "items")) if isinstance(data, (list, dict)) else []
        if not items and isinstance(data, dict):
            items = [data]
        records = []
        for idx, item in enumerate(items):
            if not isinstance(item, dict):
                continue
            records.append(
                {
                    "origin": "source_card",
                    "path": rel if len(items) == 1 else f"{rel}[{idx}]",
                    "source_id": str(item.get("source_id") or item.get("id") or "").strip(),
                    "work_id": str(item.get("work_id") or "").strip(),
                    "title": str(item.get("title") or "").strip(),
                    "identifier": str(item.get("identifier") or item.get("doi") or "").strip(),
                    "url": str(item.get("url") or "").strip(),
                    "read_scope": str(item.get("read_scope") or "").strip(),
                    "read_status": str(item.get("read_status") or "").strip(),
                }
            )
        return records
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        return [{"origin": "source_card", "path": rel, "parse_error": f"{type(exc).__name__}: {exc}"}]
    return [parse_source_card_text(text, rel)]


def detect_duplicate_works(records: list[dict[str, Any]]) -> tuple[int, list[dict[str, Any]]]:
    """Cluster source index entries and source cards pointing to the same underlying work."""
    n = len(records)
    if n == 0:
        return 0, []

    parent = list(range(n))
    reasons: dict[tuple[int, int], set[str]] = {}

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(i: int, j: int, reason: str) -> None:
        a, b = (i, j) if i < j else (j, i)
        reasons.setdefault((a, b), set()).add(reason)
        ri, rj = find(i), find(j)
        if ri != rj:
            parent[rj] = ri

    buckets_work_id: dict[str, list[int]] = {}
    buckets_source_id: dict[str, list[int]] = {}
    buckets_doi: dict[str, list[int]] = {}
    buckets_title: dict[str, list[int]] = {}

    for idx, rec in enumerate(records):
        wid = str(rec.get("work_id") or "").strip().lower()
        sid = str(rec.get("source_id") or "").strip().lower()
        doi = normalize_doi(rec.get("identifier") or "") or normalize_doi(rec.get("url") or "")
        ttl = normalize_title(rec.get("title") or "")
        if wid:
            buckets_work_id.setdefault(wid, []).append(idx)
        if sid:
            buckets_source_id.setdefault(sid, []).append(idx)
        if doi:
            buckets_doi.setdefault(doi, []).append(idx)
        if ttl:
            buckets_title.setdefault(ttl, []).append(idx)

    for label, buckets in (
        ("work_id", buckets_work_id),
        ("source_id", buckets_source_id),
        ("doi_or_identifier", buckets_doi),
        ("normalized_title", buckets_title),
    ):
        for members in buckets.values():
            if len(members) > 1:
                first = members[0]
                for other in members[1:]:
                    union(first, other, label)

    clusters_map: dict[int, list[int]] = {}
    for idx in range(n):
        clusters_map.setdefault(find(idx), []).append(idx)

    duplicate_clusters: list[dict[str, Any]] = []
    for members in clusters_map.values():
        if len(members) <= 1:
            continue
        member_recs = [records[i] for i in members]
        index_count = sum(1 for r in member_recs if r.get("origin") == "source_index")
        card_count = sum(1 for r in member_recs if r.get("origin") == "source_card")
        if index_count > 1 and card_count > 0:
            kind = "alternate_entrance_and_source_card"
        elif index_count > 1:
            kind = "alternate_entrance_same_work"
        elif index_count == 1 and card_count >= 1:
            kind = "source_card_dual_view"
        else:
            kind = "duplicate_source_cards"

        matched_by: set[str] = set()
        for i_pos in range(len(members)):
            for j_pos in range(i_pos + 1, len(members)):
                pair = (min(members[i_pos], members[j_pos]), max(members[i_pos], members[j_pos]))
                matched_by.update(reasons.get(pair, set()))

        duplicate_clusters.append(
            {
                "cluster_kind": kind,
                "matched_by": sorted(matched_by),
                "source_index_entries": index_count,
                "source_card_entries": card_count,
                "members": [
                    {
                        "origin": r.get("origin"),
                        "path": r.get("path"),
                        "source_id": r.get("source_id") or None,
                        "work_id": r.get("work_id") or None,
                        "identifier": r.get("identifier") or None,
                        "title": r.get("title") or None,
                        "url": r.get("url") or None,
                    }
                    for r in member_recs
                ],
            }
        )

    return len(clusters_map), duplicate_clusters


def is_access_limited(rec: dict[str, Any]) -> bool:
    combined = f"{rec.get('read_scope', '')} {rec.get('read_status', '')}".lower()
    return any(hint in combined for hint in LIMITED_ACCESS_HINTS)


def build_inventory(input_json_path: Path, extra_dirs: list[Path] | None = None) -> dict[str, Any]:
    input_json_path = input_json_path.resolve()
    case_dir = input_json_path.parent
    cfg, err = safe_load_json(input_json_path)
    if err or not isinstance(cfg, dict):
        return {
            "ok": False,
            "error": f"Failed to parse input.json ({input_json_path}): {err or 'top-level JSON must be an object'}",
        }

    declared_files: dict[str, dict[str, Any]] = {}
    for key in DECLARED_PATH_FIELDS:
        if key not in cfg:
            continue
        val = cfg.get(key)
        if val is None or val == "":
            declared_files[key] = {"declared": None, "status": "not_applicable"}
            continue
        if not isinstance(val, str):
            declared_files[key] = {"declared": val, "status": "invalid_type"}
            continue
        resolved = (case_dir / val).resolve()
        if resolved.is_file():
            declared_files[key] = {
                "declared": val,
                "resolved_path": resolved.as_posix(),
                "status": "present",
                "size_bytes": resolved.stat().st_size,
                "sha256": sha256_file(resolved),
            }
        elif resolved.is_dir():
            child_files = sorted(p for p in resolved.rglob("*") if p.is_file())
            declared_files[key] = {
                "declared": val,
                "resolved_path": resolved.as_posix(),
                "status": "present_dir",
                "file_count": len(child_files),
            }
        else:
            declared_files[key] = {
                "declared": val,
                "resolved_path": resolved.as_posix(),
                "status": "missing",
            }

    discovered: list[dict[str, Any]] = []
    seen_paths: set[Path] = set()
    scan_roots: list[Path] = []
    materials_dir = case_dir / "materials"
    if materials_dir.is_dir():
        scan_roots.append(materials_dir)
    for extra in extra_dirs or []:
        ep = extra.resolve()
        if ep.is_dir():
            scan_roots.append(ep)

    for sibling in ("task.md", "case.json", "README.md"):
        sp = (case_dir / sibling).resolve()
        if sp.is_file() and sp not in seen_paths:
            seen_paths.add(sp)
            discovered.append(
                {
                    "relative_path": sp.relative_to(case_dir).as_posix(),
                    "status": "present",
                    "size_bytes": sp.stat().st_size,
                    "sha256": sha256_file(sp),
                }
            )

    for root in scan_roots:
        for p in sorted(root.rglob("*")):
            if not p.is_file():
                continue
            rp = p.resolve()
            if rp in seen_paths:
                continue
            seen_paths.add(rp)
            try:
                rel = rp.relative_to(case_dir).as_posix()
            except ValueError:
                rel = rp.as_posix()
            discovered.append(
                {
                    "relative_path": rel,
                    "status": "present",
                    "size_bytes": rp.stat().st_size,
                    "sha256": sha256_file(rp),
                }
            )

    material_summary: dict[str, Any] = {}

    def resolve_optional(declared_key: str, fallback_rel: str) -> Path | None:
        val = cfg.get(declared_key)
        if isinstance(val, str) and val.strip():
            cand = (case_dir / val).resolve()
            if cand.is_file():
                return cand
        fb = (case_dir / fallback_rel).resolve()
        return fb if fb.is_file() else None

    lib_path = resolve_optional("existing_library", "materials/existing-library.json")
    if lib_path:
        data, lerr = safe_load_json(lib_path)
        if lerr:
            material_summary["existing_library"] = {"path": lib_path.as_posix(), "parse_error": lerr}
        else:
            terms = extract_list(data, ("terms", "entries", "items"))
            term_ids = [
                str(t.get("term_id") or t.get("id") or "")
                for t in terms
                if isinstance(t, dict) and (t.get("term_id") or t.get("id"))
            ]
            material_summary["existing_library"] = {
                "path": lib_path.as_posix(),
                "term_count": len(terms),
                "term_ids": term_ids,
            }

    ev_path = resolve_optional("evidence_file", "materials/existing-evidence.json")
    if ev_path:
        data, eerr = safe_load_json(ev_path)
        if eerr:
            material_summary["existing_evidence"] = {"path": ev_path.as_posix(), "parse_error": eerr}
        else:
            ev_rows = extract_list(data, ("evidence", "records", "items"))
            material_summary["existing_evidence"] = {
                "path": ev_path.as_posix(),
                "evidence_count": len(ev_rows),
            }

    cr_path = resolve_optional("change_requests", "materials/change-requests.json")
    if cr_path:
        data, cerr = safe_load_json(cr_path)
        if cerr:
            material_summary["change_requests"] = {"path": cr_path.as_posix(), "parse_error": cerr}
        else:
            reqs = extract_list(data, ("change_requests", "requests", "items"))
            req_ids = [
                str(r.get("request_id") or r.get("id") or "")
                for r in reqs
                if isinstance(r, dict) and (r.get("request_id") or r.get("id"))
            ]
            material_summary["change_requests"] = {
                "path": cr_path.as_posix(),
                "request_count": len(reqs),
                "request_ids": req_ids,
            }

    brief_path = resolve_optional("brief", "materials/brief.json")
    if brief_path:
        data, berr = safe_load_json(brief_path)
        if berr:
            material_summary["brief"] = {"path": brief_path.as_posix(), "parse_error": berr}
        else:
            topics = extract_list(data, ("topics", "concepts", "candidate_concepts", "themes", "items"))
            material_summary["brief"] = {
                "path": brief_path.as_posix(),
                "topic_count": len(topics),
            }

    source_records: list[dict[str, Any]] = []
    source_index_count = 0
    src_path = resolve_optional("source_index", "materials/sources.json")
    if src_path:
        data, serr = safe_load_json(src_path)
        if serr:
            material_summary["sources_index"] = {"path": src_path.as_posix(), "parse_error": serr}
        else:
            entries = extract_list(data, ("sources", "items", "works"))
            source_index_count = len(entries)
            for idx, entry in enumerate(entries):
                if not isinstance(entry, dict):
                    continue
                excerpts = entry.get("excerpts") if isinstance(entry.get("excerpts"), list) else []
                source_records.append(
                    {
                        "origin": "source_index",
                        "path": f"{src_path.relative_to(case_dir).as_posix()}[{idx}]",
                        "source_id": str(entry.get("source_id") or entry.get("id") or "").strip(),
                        "work_id": str(entry.get("work_id") or "").strip(),
                        "title": str(entry.get("title") or "").strip(),
                        "identifier": str(entry.get("identifier") or entry.get("doi") or "").strip(),
                        "url": str(entry.get("url") or "").strip(),
                        "read_scope": str(entry.get("read_scope") or "").strip(),
                        "read_status": str(entry.get("read_status") or "").strip(),
                        "excerpt_count": len(excerpts),
                    }
                )
            material_summary["sources_index"] = {
                "path": src_path.as_posix(),
                "entry_count": source_index_count,
            }

    source_card_count = 0
    cards_dir = case_dir / "materials" / "source-cards"
    if cards_dir.is_dir():
        card_files = sorted(p for p in cards_dir.rglob("*") if p.is_file())
        source_card_count = len(card_files)
        for cf in card_files:
            source_records.extend(parse_source_card_file(cf, case_dir))
        material_summary["source_cards"] = {
            "path": cards_dir.as_posix(),
            "file_count": source_card_count,
        }

    distinct_work_estimate, duplicate_work_clusters = detect_duplicate_works(source_records)
    access_limited = [
        {
            "origin": r.get("origin"),
            "path": r.get("path"),
            "source_id": r.get("source_id") or None,
            "work_id": r.get("work_id") or None,
            "read_scope": r.get("read_scope") or None,
            "read_status": r.get("read_status") or None,
        }
        for r in source_records
        if is_access_limited(r)
    ]

    missing_declared = [
        {"field": k, "declared": v.get("declared")}
        for k, v in declared_files.items()
        if v.get("status") == "missing"
    ]

    return {
        "ok": True,
        "input_json": {
            "path": input_json_path.as_posix(),
            "sha256": sha256_file(input_json_path),
            "schema_version": cfg.get("schema_version"),
            "case_id": cfg.get("case_id"),
            "title": cfg.get("title"),
            "mode": cfg.get("mode"),
            "domain": cfg.get("domain"),
            "subfield": cfg.get("subfield"),
            "scope": cfg.get("scope"),
            "target_term_count": cfg.get("target_term_count"),
            "network_policy": cfg.get("network_policy"),
            "output_directory": cfg.get("output_directory"),
            "has_output_contract": "output_contract" in cfg and cfg.get("output_contract") is not None,
        },
        "declared_files": declared_files,
        "missing_declared_files": missing_declared,
        "discovered_files": discovered,
        "material_summary": material_summary,
        "deduplication": {
            "source_index_count": source_index_count,
            "source_card_count": source_card_count,
            "total_representations": len(source_records),
            "distinct_work_estimate": distinct_work_estimate,
            "duplicate_work_clusters": duplicate_work_clusters,
        },
        "access_limited_sources": access_limited,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Inventory mounted case materials, compute SHA-256 hashes, and flag duplicate works."
    )
    parser.add_argument("input_json", help="Path to case input.json")
    parser.add_argument(
        "--extra-dir",
        action="append",
        default=[],
        help="Optional extra directory to scan for mounted materials",
    )
    args = parser.parse_args()

    result = build_inventory(
        Path(args.input_json),
        extra_dirs=[Path(d) for d in args.extra_dir],
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
