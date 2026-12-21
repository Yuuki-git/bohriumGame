#!/usr/bin/env python3
"""Deterministic validator for scientific bilingual terminology library deliverables.

Validates all 7 required files (terms.json, pending.json, sources.json, evidence.json,
changes.json, run-log.json, summary.md), cross-file referential integrity, verbatim quote
consistency against source excerpts, work_id deduplication, existing term_id preservation,
change-request coverage, offline network compliance, and optional result.json bridge.

Usage:
  PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/validate_terminology.py <output_dir> \
      [--input-json <input.json>] [--existing-library <old.json>] \
      [--change-requests <cr.json>] [--result-json <result.json>] [--strict]
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

sys.dont_write_bytecode = True

REQUIRED_FILES = (
    "terms.json",
    "pending.json",
    "sources.json",
    "evidence.json",
    "changes.json",
    "run-log.json",
    "summary.md",
)

REQUIRED_TERM_KEYS = (
    "term_id",
    "zh",
    "en",
    "subfield",
    "definition",
    "usage_boundary",
    "aliases",
    "evidence_ids",
    "status",
    "status_reason",
)

REQUIRED_EVIDENCE_KEYS = (
    "evidence_id",
    "term_id",
    "source_id",
    "excerpt_id",
    "quote",
    "locator",
    "support_type",
    "concept_note",
)

REQUIRED_CHANGE_KEYS = (
    "change_id",
    "action",
    "target_term_id",
    "before",
    "after",
    "reason",
    "evidence_ids",
    "actor",
)

VALID_SUPPORT_TYPES = {"term_usage", "definition", "bilingual_mapping"}
VALID_MODES = {"audit", "build", "maintain"}

# Careful: do NOT match math comparisons like "< 2 nm" or "> 50 nm".
PLACEHOLDER_TOKEN_RE = re.compile(
    r"(\bTODO\b|\bTBD\b|\bFIXME\b|\bBLOCKED_STUB\b|\bNOT_IMPLEMENTED\b|__PLACEHOLDER__|"
    r"<[a-zA-Z][a-zA-Z0-9_-]{2,40}>|记录实际运行模型与版本，不预设)"
)


def load_json_file(path: Path) -> tuple[Any | None, str | None]:
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as exc:
        return None, f"Cannot read {path.name}: {exc}"
    except UnicodeDecodeError as exc:
        return None, f"Non-UTF-8 file {path.name}: {exc}"
    try:
        return json.loads(raw), None
    except json.JSONDecodeError as exc:
        return None, f"Invalid JSON in {path.name}: {exc}"


def extract_list(data: Any, keys: tuple[str, ...]) -> list[Any]:
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for k in keys:
            val = data.get(k)
            if isinstance(val, list):
                return val
    return []


def normalize_quote(text: str) -> str:
    s = text.replace("\u201c", '"').replace("\u201d", '"').replace("\u2018", "'").replace("\u2019", "'")
    s = re.sub(r"\s+", " ", s).strip()
    return s


def normalize_doi(raw: Any) -> str:
    if not isinstance(raw, str):
        return ""
    s = raw.strip().lower()
    if not s:
        return ""
    s = re.sub(r"^https?://(dx\.)?doi\.org/", "", s)
    s = re.sub(r"^doi:\s*", "", s)
    s = s.strip().rstrip(".,;")
    return s if s.startswith("10.") else ""


def normalize_term_key(text: Any) -> str:
    if not isinstance(text, str):
        return ""
    return re.sub(r"[^0-9a-zA-Z\u4e00-\u9fff]+", "", text.lower())


def is_non_empty_str(val: Any) -> bool:
    return isinstance(val, str) and bool(val.strip())


def scan_placeholders(obj: Any, path_prefix: str = "") -> list[str]:
    hits: list[str] = []
    if isinstance(obj, str):
        m = PLACEHOLDER_TOKEN_RE.search(obj)
        if m:
            hits.append(f"{path_prefix or '<root>'}: matched placeholder '{m.group(0)}'")
    elif isinstance(obj, dict):
        for k, v in obj.items():
            sub = f"{path_prefix}.{k}" if path_prefix else str(k)
            hits.extend(scan_placeholders(v, sub))
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            hits.extend(scan_placeholders(item, f"{path_prefix}[{idx}]"))
    return hits


def validate_outputs(
    output_dir: Path,
    input_json_path: Path | None = None,
    existing_library_path: Path | None = None,
    change_requests_path: Path | None = None,
    result_json_path: Path | None = None,
    strict: bool = False,
) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []

    output_dir = output_dir.resolve()
    if not output_dir.is_dir():
        return {
            "ok": False,
            "output_dir": output_dir.as_posix(),
            "stats": {},
            "errors": [f"Output directory does not exist: {output_dir.as_posix()}"],
            "warnings": [],
        }

    # Optional input.json context
    input_cfg: dict[str, Any] | None = None
    if input_json_path is not None:
        ic_data, ic_err = load_json_file(input_json_path.resolve())
        if ic_err or not isinstance(ic_data, dict):
            errors.append(f"Failed to load --input-json: {ic_err or 'not a JSON object'}")
        else:
            input_cfg = ic_data

    # 1. Check required 7 files
    loaded: dict[str, Any] = {}
    for fname in REQUIRED_FILES:
        fpath = output_dir / fname
        if not fpath.is_file():
            errors.append(f"Missing required deliverable: {fname}")
            continue
        if fname.endswith(".json"):
            data, err = load_json_file(fpath)
            if err:
                errors.append(err)
            elif not isinstance(data, dict):
                errors.append(f"{fname} top-level JSON must be an object")
            else:
                loaded[fname] = data
        else:
            try:
                md_text = fpath.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError) as exc:
                errors.append(f"Cannot read {fname} as UTF-8: {exc}")
                continue
            if not md_text.strip():
                errors.append(f"{fname} must not be empty")
            else:
                loaded[fname] = md_text
                for ph in scan_placeholders(md_text, fname):
                    errors.append(f"Unresolved placeholder in {ph}")

    # Check raw/ snapshot
    raw_dir = output_dir / "raw"
    raw_snapshot_present = raw_dir.is_dir() and all((raw_dir / f).is_file() for f in REQUIRED_FILES)
    if not raw_snapshot_present:
        warnings.append("raw/ snapshot directory does not contain all 7 automated baseline files")

    # 2. Validate sources.json
    sources_by_id: dict[str, dict[str, Any]] = {}
    excerpts_by_source: dict[str, dict[str, dict[str, Any]]] = {}
    work_id_to_sids: dict[str, list[str]] = {}
    doi_to_work_ids: dict[str, set[str]] = {}

    sources_obj = loaded.get("sources.json")
    if isinstance(sources_obj, dict):
        sources_list = sources_obj.get("sources")
        if not isinstance(sources_list, list):
            errors.append("sources.json must contain a 'sources' list")
        else:
            for idx, src in enumerate(sources_list):
                loc = f"sources.json.sources[{idx}]"
                if not isinstance(src, dict):
                    errors.append(f"{loc} must be an object")
                    continue
                for ph in scan_placeholders(src, loc):
                    errors.append(f"Unresolved placeholder in {ph}")

                sid = src.get("source_id")
                wid = src.get("work_id")
                if not is_non_empty_str(sid):
                    errors.append(f"{loc}.source_id must be a non-empty string")
                    continue
                sid = sid.strip()
                if sid in sources_by_id:
                    errors.append(f"Duplicate source_id '{sid}' in sources.json")
                else:
                    sources_by_id[sid] = src

                if not is_non_empty_str(wid):
                    errors.append(f"{loc} ({sid}): missing non-empty work_id")
                else:
                    wid_s = wid.strip()
                    work_id_to_sids.setdefault(wid_s, []).append(sid)
                    doi_norm = normalize_doi(src.get("identifier")) or normalize_doi(src.get("url"))
                    if doi_norm:
                        doi_to_work_ids.setdefault(doi_norm, set()).add(wid_s)

                for req_s in ("title", "language", "read_scope"):
                    if not is_non_empty_str(src.get(req_s)):
                        errors.append(f"{loc} ({sid}): missing non-empty '{req_s}'")

                if not is_non_empty_str(src.get("identifier")) and not is_non_empty_str(src.get("url")):
                    warnings.append(f"{loc} ({sid}): both 'identifier' and 'url' are missing/empty")

                excerpts = src.get("excerpts")
                ex_map: dict[str, dict[str, Any]] = {}
                if not isinstance(excerpts, list):
                    errors.append(f"{loc} ({sid}): 'excerpts' must be a list")
                else:
                    for eidx, ex in enumerate(excerpts):
                        eloc = f"{loc}.excerpts[{eidx}]"
                        if not isinstance(ex, dict):
                            errors.append(f"{eloc} must be an object")
                            continue
                        exid = ex.get("excerpt_id")
                        if not is_non_empty_str(exid):
                            errors.append(f"{eloc}: missing non-empty excerpt_id")
                            continue
                        exid = exid.strip()
                        if exid in ex_map:
                            errors.append(f"{loc} ({sid}): duplicate excerpt_id '{exid}'")
                        else:
                            ex_map[exid] = ex
                        if not is_non_empty_str(ex.get("quote")):
                            errors.append(f"{eloc} ({exid}): missing non-empty quote")
                        if not is_non_empty_str(ex.get("locator")):
                            errors.append(f"{eloc} ({exid}): missing non-empty locator")
                excerpts_by_source[sid] = ex_map

            for wid, sids in work_id_to_sids.items():
                if len(sids) > 1:
                    explicitly_linked = any(
                        bool(
                            sources_by_id[s].get("duplicate_of")
                            or sources_by_id[s].get("same_work_as")
                            or sources_by_id[s].get("is_alternate_entrance")
                        )
                        for s in sids
                    )
                    if not explicitly_linked:
                        errors.append(
                            f"Duplicate work_id '{wid}' across sources {sids}: consolidate alternate entrances "
                            "into one canonical work record per work_id"
                        )
                    else:
                        warnings.append(
                            f"work_id '{wid}' appears in multiple source rows {sids}; prefer consolidating "
                            "alternate_entrances onto one canonical record"
                        )

            for doi_norm, wids in doi_to_work_ids.items():
                if len(wids) > 1:
                    errors.append(
                        f"Identical DOI '{doi_norm}' split across distinct work_ids {sorted(wids)}: "
                        "unify alternate entrances under one work_id"
                    )

    # 3. Validate terms.json and pending.json
    all_terms_by_id: dict[str, tuple[str, dict[str, Any]]] = {}
    formal_terms: list[dict[str, Any]] = []
    pending_terms: list[dict[str, Any]] = []

    terms_obj = loaded.get("terms.json")
    if isinstance(terms_obj, dict):
        if not is_non_empty_str(terms_obj.get("library_version")):
            errors.append("terms.json must contain a non-empty string 'library_version'")
        t_list = terms_obj.get("terms")
        if not isinstance(t_list, list):
            errors.append("terms.json must contain a 'terms' list")
        else:
            seen_en: dict[str, str] = {}
            seen_zh: dict[str, str] = {}
            for idx, term in enumerate(t_list):
                loc = f"terms.json.terms[{idx}]"
                if not isinstance(term, dict):
                    errors.append(f"{loc} must be an object")
                    continue
                formal_terms.append(term)
                for ph in scan_placeholders(term, loc):
                    errors.append(f"Unresolved placeholder in {ph}")

                for key in REQUIRED_TERM_KEYS:
                    if key not in term:
                        errors.append(f"{loc}: missing required field '{key}'")

                tid = term.get("term_id")
                if not is_non_empty_str(tid):
                    errors.append(f"{loc}: term_id must be a non-empty string")
                else:
                    tid = tid.strip()
                    if tid in all_terms_by_id:
                        errors.append(f"Duplicate term_id '{tid}' across terms.json / pending.json")
                    else:
                        all_terms_by_id[tid] = ("terms.json", term)

                for str_field in ("zh", "en", "subfield", "definition", "usage_boundary", "status_reason"):
                    if str_field in term and not is_non_empty_str(term.get(str_field)):
                        errors.append(f"{loc} ({tid}): formal term field '{str_field}' must be a non-empty string")

                if term.get("status") != "collected":
                    errors.append(
                        f"{loc} ({tid}): formal term in terms.json must have status='collected', got {term.get('status')!r}"
                    )

                aliases = term.get("aliases")
                if not isinstance(aliases, list) or not all(isinstance(a, str) for a in aliases):
                    errors.append(f"{loc} ({tid}): 'aliases' must be a list of strings")

                ev_ids = term.get("evidence_ids")
                if not isinstance(ev_ids, list) or len(ev_ids) == 0 or not all(is_non_empty_str(x) for x in ev_ids):
                    errors.append(
                        f"{loc} ({tid}): formal term in terms.json MUST have non-empty string 'evidence_ids'"
                    )

                en_norm = normalize_term_key(term.get("en"))
                zh_norm = normalize_term_key(term.get("zh"))
                if en_norm:
                    if en_norm in seen_en and is_non_empty_str(tid):
                        warnings.append(
                            f"Potential duplicate normalized English expression in terms.json: "
                            f"{seen_en[en_norm]} and {tid} ({term.get('en')!r})"
                        )
                    elif is_non_empty_str(tid):
                        seen_en[en_norm] = tid
                if zh_norm:
                    if zh_norm in seen_zh and is_non_empty_str(tid):
                        warnings.append(
                            f"Potential duplicate normalized Chinese expression in terms.json: "
                            f"{seen_zh[zh_norm]} and {tid} ({term.get('zh')!r})"
                        )
                    elif is_non_empty_str(tid):
                        seen_zh[zh_norm] = tid

    pending_obj = loaded.get("pending.json")
    if isinstance(pending_obj, dict):
        p_list = pending_obj.get("terms")
        if not isinstance(p_list, list):
            errors.append("pending.json must contain a 'terms' list")
        else:
            for idx, term in enumerate(p_list):
                loc = f"pending.json.terms[{idx}]"
                if not isinstance(term, dict):
                    errors.append(f"{loc} must be an object")
                    continue
                pending_terms.append(term)
                for ph in scan_placeholders(term, loc):
                    errors.append(f"Unresolved placeholder in {ph}")

                for key in REQUIRED_TERM_KEYS:
                    if key not in term:
                        errors.append(f"{loc}: missing required field '{key}'")

                tid = term.get("term_id")
                if not is_non_empty_str(tid):
                    errors.append(f"{loc}: term_id must be a non-empty string")
                else:
                    tid = tid.strip()
                    if tid in all_terms_by_id:
                        errors.append(f"Duplicate term_id '{tid}' across terms.json / pending.json")
                    else:
                        all_terms_by_id[tid] = ("pending.json", term)

                if term.get("status") != "pending":
                    errors.append(
                        f"{loc} ({tid}): entry in pending.json must have status='pending', got {term.get('status')!r}"
                    )
                if not is_non_empty_str(term.get("status_reason")):
                    errors.append(f"{loc} ({tid}): pending entry must provide non-empty 'status_reason'")

                for opt_str in ("zh", "en", "subfield", "definition", "usage_boundary"):
                    val = term.get(opt_str)
                    if val is not None and not isinstance(val, str):
                        errors.append(f"{loc} ({tid}): '{opt_str}' must be string or null")
                if not is_non_empty_str(term.get("zh")) and not is_non_empty_str(term.get("en")):
                    warnings.append(f"{loc} ({tid}): both 'zh' and 'en' are blank/null in pending entry")

                aliases = term.get("aliases")
                if not isinstance(aliases, list) or not all(isinstance(a, str) for a in aliases):
                    errors.append(f"{loc} ({tid}): 'aliases' must be a list of strings")

                ev_ids = term.get("evidence_ids")
                if not isinstance(ev_ids, list) or not all(is_non_empty_str(x) for x in ev_ids):
                    errors.append(f"{loc} ({tid}): 'evidence_ids' must be a list of strings (may be empty)")

    # 4. Validate evidence.json and cross-references
    evidence_by_id: dict[str, dict[str, Any]] = {}
    evidence_obj = loaded.get("evidence.json")
    if isinstance(evidence_obj, dict):
        ev_list = evidence_obj.get("evidence")
        if not isinstance(ev_list, list):
            errors.append("evidence.json must contain an 'evidence' list")
        else:
            for idx, ev in enumerate(ev_list):
                loc = f"evidence.json.evidence[{idx}]"
                if not isinstance(ev, dict):
                    errors.append(f"{loc} must be an object")
                    continue
                for ph in scan_placeholders(ev, loc):
                    errors.append(f"Unresolved placeholder in {ph}")

                for key in REQUIRED_EVIDENCE_KEYS:
                    if key not in ev:
                        errors.append(f"{loc}: missing required field '{key}'")

                eid = ev.get("evidence_id")
                if not is_non_empty_str(eid):
                    errors.append(f"{loc}: evidence_id must be a non-empty string")
                    continue
                eid = eid.strip()
                if eid in evidence_by_id:
                    errors.append(f"Duplicate evidence_id '{eid}' in evidence.json")
                else:
                    evidence_by_id[eid] = ev

                tid = ev.get("term_id")
                if not is_non_empty_str(tid) or tid.strip() not in all_terms_by_id:
                    errors.append(f"{loc} ({eid}): term_id {tid!r} does not resolve in terms.json or pending.json")

                sid = ev.get("source_id")
                exid = ev.get("excerpt_id")
                quote = ev.get("quote")
                if not is_non_empty_str(sid) or sid.strip() not in sources_by_id:
                    errors.append(f"{loc} ({eid}): source_id {sid!r} does not resolve in sources.json")
                else:
                    sid_s = sid.strip()
                    ex_map = excerpts_by_source.get(sid_s, {})
                    if not is_non_empty_str(exid) or exid.strip() not in ex_map:
                        errors.append(
                            f"{loc} ({eid}): excerpt_id {exid!r} not found under source '{sid_s}' in sources.json"
                        )
                    else:
                        src_quote = ex_map[exid.strip()].get("quote", "")
                        if not is_non_empty_str(quote):
                            errors.append(f"{loc} ({eid}): quote must be a non-empty verbatim string")
                        elif isinstance(src_quote, str) and src_quote.strip():
                            q_norm = normalize_quote(quote)
                            s_norm = normalize_quote(src_quote)
                            if q_norm != s_norm and q_norm not in s_norm:
                                errors.append(
                                    f"{loc} ({eid}): quote does not verbatim-match excerpt '{exid}' of source '{sid_s}' "
                                    "(possible paraphrase or fabricated quote)"
                                )

                if not is_non_empty_str(ev.get("locator")):
                    errors.append(f"{loc} ({eid}): locator must be a non-empty string")

                stype = ev.get("support_type")
                if stype not in VALID_SUPPORT_TYPES:
                    errors.append(
                        f"{loc} ({eid}): invalid support_type {stype!r}; must be one of {sorted(VALID_SUPPORT_TYPES)}"
                    )

                if not is_non_empty_str(ev.get("concept_note")):
                    errors.append(f"{loc} ({eid}): concept_note must be a non-empty string")

    # Verify term -> evidence_ids links & support_type depth
    for tid, (origin_file, term) in all_terms_by_id.items():
        ev_ids = term.get("evidence_ids")
        if not isinstance(ev_ids, list):
            continue
        support_types_seen: set[str] = set()
        for eid in ev_ids:
            if not is_non_empty_str(eid):
                continue
            eid_s = eid.strip()
            ev_rec = evidence_by_id.get(eid_s)
            if ev_rec is None:
                errors.append(f"{origin_file} ({tid}): evidence_id '{eid_s}' does not exist in evidence.json")
            else:
                if str(ev_rec.get("term_id", "")).strip() != tid:
                    errors.append(
                        f"{origin_file} ({tid}): linked evidence '{eid_s}' points to term_id "
                        f"{ev_rec.get('term_id')!r} instead of '{tid}'"
                    )
                if isinstance(ev_rec.get("support_type"), str):
                    support_types_seen.add(ev_rec["support_type"])
        if origin_file == "terms.json" and support_types_seen == {"term_usage"}:
            warnings.append(
                f"terms.json ({tid}): formal term only has 'term_usage' evidence; verify definition/bilingual_mapping backing"
            )

    # 5. Validate changes.json
    changes_list: list[dict[str, Any]] = []
    accounted_old_ids: set[str] = set()
    handled_request_ids: set[str] = set()
    has_human_actor_change = False

    changes_obj = loaded.get("changes.json")
    if isinstance(changes_obj, dict):
        c_list = changes_obj.get("changes")
        if not isinstance(c_list, list):
            errors.append("changes.json must contain a 'changes' list")
        else:
            seen_change_ids: set[str] = set()
            for idx, ch in enumerate(c_list):
                loc = f"changes.json.changes[{idx}]"
                if not isinstance(ch, dict):
                    errors.append(f"{loc} must be an object")
                    continue
                changes_list.append(ch)
                for ph in scan_placeholders(ch, loc):
                    errors.append(f"Unresolved placeholder in {ph}")

                for key in REQUIRED_CHANGE_KEYS:
                    if key not in ch:
                        errors.append(f"{loc}: missing required field '{key}'")

                cid = ch.get("change_id")
                if not is_non_empty_str(cid):
                    errors.append(f"{loc}: change_id must be a non-empty string")
                else:
                    cid_s = cid.strip()
                    if cid_s in seen_change_ids:
                        errors.append(f"Duplicate change_id '{cid_s}' in changes.json")
                    seen_change_ids.add(cid_s)

                action = str(ch.get("action") or "").strip()
                if not action:
                    errors.append(f"{loc} ({cid}): action must be a non-empty string")
                if not is_non_empty_str(ch.get("reason")):
                    errors.append(f"{loc} ({cid}): reason must be a non-empty string")
                actor = str(ch.get("actor") or "").strip()
                if not actor:
                    errors.append(f"{loc} ({cid}): actor must be a non-empty string")
                elif actor.lower() == "human":
                    has_human_actor_change = True

                ev_ids = ch.get("evidence_ids")
                if not isinstance(ev_ids, list) or not all(is_non_empty_str(x) for x in ev_ids):
                    errors.append(f"{loc} ({cid}): evidence_ids must be a list of strings")
                else:
                    for eid in ev_ids:
                        if eid.strip() not in evidence_by_id:
                            errors.append(f"{loc} ({cid}): evidence_id '{eid.strip()}' not found in evidence.json")

                target_tid = ch.get("target_term_id")
                if is_non_empty_str(target_tid):
                    t_s = target_tid.strip()
                    if ch.get("before") is not None and is_non_empty_str(ch.get("reason")):
                        accounted_old_ids.add(t_s)

                req_id = ch.get("request_id")
                if is_non_empty_str(req_id):
                    handled_request_ids.add(req_id.strip())

                if action == "merge":
                    merged_into = ch.get("merged_into_term_id")
                    if not is_non_empty_str(merged_into) and isinstance(ch.get("after"), dict):
                        merged_into = ch["after"].get("merged_into_term_id") or ch["after"].get("term_id")
                    if not is_non_empty_str(merged_into):
                        errors.append(f"{loc} ({cid}): action='merge' requires non-empty 'merged_into_term_id'")
                    elif merged_into.strip() not in all_terms_by_id:
                        errors.append(
                            f"{loc} ({cid}): merged_into_term_id '{merged_into.strip()}' does not exist in terms.json/pending.json"
                        )
                    if ch.get("before") is None:
                        errors.append(f"{loc} ({cid}): action='merge' must preserve 'before' state")
                elif action in {"update", "move_to_pending", "retire"}:
                    if ch.get("before") is None:
                        errors.append(f"{loc} ({cid}): action='{action}' must preserve 'before' state")

    # 6. Validate run-log.json
    run_log = loaded.get("run-log.json")
    has_human_revisions = False
    if isinstance(run_log, dict):
        for ph in scan_placeholders(run_log, "run-log.json"):
            errors.append(f"Unresolved placeholder in {ph}")

        for req_rl in (
            "mode",
            "model",
            "tools",
            "network_used",
            "started_at",
            "finished_at",
            "human_revisions",
            "known_limitations",
        ):
            if req_rl not in run_log:
                errors.append(f"run-log.json missing required field '{req_rl}'")

        rl_mode = run_log.get("mode")
        if rl_mode not in VALID_MODES:
            errors.append(f"run-log.json.mode must be one of {sorted(VALID_MODES)}, got {rl_mode!r}")
        elif input_cfg and input_cfg.get("mode") and rl_mode != input_cfg.get("mode"):
            errors.append(
                f"run-log.json.mode ({rl_mode!r}) does not match input.json mode ({input_cfg.get('mode')!r})"
            )

        for s_field in ("model", "started_at", "finished_at"):
            if s_field in run_log and not is_non_empty_str(run_log.get(s_field)):
                errors.append(f"run-log.json.{s_field} must be a non-empty string")

        for l_field in ("tools", "human_revisions", "known_limitations"):
            if l_field in run_log and not isinstance(run_log.get(l_field), list):
                errors.append(f"run-log.json.{l_field} must be a list")

        if isinstance(run_log.get("human_revisions"), list) and len(run_log["human_revisions"]) > 0:
            has_human_revisions = True

        net_used = run_log.get("network_used")
        if not isinstance(net_used, bool):
            errors.append("run-log.json.network_used must be a boolean")
        else:
            offline_required = False
            if run_log.get("network_policy") == "offline_materials_only":
                offline_required = True
            if input_cfg:
                if input_cfg.get("network_policy") == "offline_materials_only":
                    offline_required = True
                rp = input_cfg.get("run_profile")
                if isinstance(rp, dict) and rp.get("network") is False:
                    offline_required = True
            if offline_required and net_used is True:
                errors.append("Offline policy violation: network_policy is offline_materials_only but network_used=true")

        if "parse_status" in run_log and not is_non_empty_str(run_log.get("parse_status")):
            errors.append("run-log.json.parse_status must be a non-empty string when present")
        if "case_status" in run_log and not is_non_empty_str(run_log.get("case_status")):
            errors.append("run-log.json.case_status must be a non-empty string when present")

    # Check review_status='verified' without human review
    for tid, (_, term) in all_terms_by_id.items():
        if str(term.get("review_status") or "").strip().lower() == "verified":
            if not has_human_revisions and not has_human_actor_change:
                errors.append(
                    f"term '{tid}' claims review_status='verified' with no human review recorded in run-log.json or changes.json"
                )

    # 7. Existing library ID preservation check (audit / maintain)
    resolved_existing_lib = existing_library_path
    if resolved_existing_lib is None and input_cfg and input_json_path is not None:
        rel_lib = input_cfg.get("existing_library")
        if is_non_empty_str(rel_lib):
            cand = (input_json_path.resolve().parent / rel_lib).resolve()
            if cand.is_file():
                resolved_existing_lib = cand

    if resolved_existing_lib is not None:
        old_data, old_err = load_json_file(resolved_existing_lib.resolve())
        if old_err:
            errors.append(f"Failed to read existing library ({resolved_existing_lib}): {old_err}")
        else:
            old_terms = extract_list(old_data, ("terms", "entries", "items"))
            for old_t in old_terms:
                if not isinstance(old_t, dict):
                    continue
                old_id = str(old_t.get("term_id") or old_t.get("id") or "").strip()
                if not old_id:
                    continue
                if old_id not in all_terms_by_id and old_id not in accounted_old_ids:
                    errors.append(
                        f"Silent deletion: existing term_id '{old_id}' is absent from terms.json, pending.json, "
                        "and has no merge/retire trace with 'before' in changes.json"
                    )

    # 8. Change requests coverage check (maintain)
    resolved_cr = change_requests_path
    if resolved_cr is None and input_cfg and input_json_path is not None:
        rel_cr = input_cfg.get("change_requests")
        if is_non_empty_str(rel_cr):
            cand = (input_json_path.resolve().parent / rel_cr).resolve()
            if cand.is_file():
                resolved_cr = cand

    if resolved_cr is not None:
        cr_data, cr_err = load_json_file(resolved_cr.resolve())
        if cr_err:
            errors.append(f"Failed to read change requests ({resolved_cr}): {cr_err}")
        else:
            reqs = extract_list(cr_data, ("change_requests", "requests", "items"))
            for req in reqs:
                if not isinstance(req, dict):
                    continue
                rid = str(req.get("request_id") or req.get("id") or "").strip()
                if rid and rid not in handled_request_ids:
                    errors.append(
                        f"Unhandled change request '{rid}' from {resolved_cr.name} is missing from changes.json"
                    )

    # 9. Optional runtime result.json validation
    if result_json_path is not None:
        rj_data, rj_err = load_json_file(result_json_path.resolve())
        if rj_err or not isinstance(rj_data, dict):
            errors.append(f"Invalid --result-json ({result_json_path}): {rj_err or 'not a JSON object'}")
        else:
            if not is_non_empty_str(rj_data.get("parse_status")):
                errors.append("result.json missing non-empty string 'parse_status'")
            if not is_non_empty_str(rj_data.get("case_status")):
                errors.append("result.json missing non-empty string 'case_status'")
            for ph in scan_placeholders(rj_data, "result.json"):
                errors.append(f"Unresolved placeholder leak in {ph}")
            if input_cfg and "output_contract" in input_cfg and input_cfg["output_contract"] is not None:
                if rj_data.get("output_contract") != input_cfg["output_contract"]:
                    errors.append("result.json 'output_contract' does not exactly preserve input.json output_contract")

    ok = len(errors) == 0 and (not strict or len(warnings) == 0)
    return {
        "ok": ok,
        "output_dir": output_dir.as_posix(),
        "stats": {
            "formal_terms": len(formal_terms),
            "pending_terms": len(pending_terms),
            "source_records": len(sources_by_id),
            "distinct_works": len(work_id_to_sids),
            "evidence_records": len(evidence_by_id),
            "change_records": len(changes_list),
            "raw_snapshot_present": raw_snapshot_present,
        },
        "errors": errors,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Deterministically validate terminology library outputs against output-requirements.md."
    )
    parser.add_argument("output_dir", help="Directory containing the 7 case deliverable files")
    parser.add_argument("--input-json", default=None, help="Optional path to case input.json")
    parser.add_argument("--existing-library", default=None, help="Optional path to existing-library.json")
    parser.add_argument("--change-requests", default=None, help="Optional path to change-requests.json")
    parser.add_argument("--result-json", default=None, help="Optional path to runtime /app/output/result.json")
    parser.add_argument("--strict", action="store_true", help="Fail if any warning is emitted")
    args = parser.parse_args()

    report = validate_outputs(
        output_dir=Path(args.output_dir),
        input_json_path=Path(args.input_json) if args.input_json else None,
        existing_library_path=Path(args.existing_library) if args.existing_library else None,
        change_requests_path=Path(args.change_requests) if args.change_requests else None,
        result_json_path=Path(args.result_json) if args.result_json else None,
        strict=args.strict,
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
