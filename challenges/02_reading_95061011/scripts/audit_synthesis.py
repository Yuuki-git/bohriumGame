#!/usr/bin/env python3
"""Deterministic multi-paper synthesis and output_contract auditor.

Validates /app/output/result.json against /app/work/corpus_manifest.json:
  1. Valid JSON object & exact case_id match
  2. Full output_contract compliance (JSON Schema, field spec, or template dict/list)
  3. Zero placeholder / TBD / template leaks (safe on real EN/ZH scientific prose)
  4. Complete paper coverage (all readable papers accounted for; failed papers disclosed)
  5. Cross-paper locator traceability (no fabricated paper IDs or native paragraph IDs;
     non-empty locators on reported quantitative cells/comparisons)
  6. Comparability & unit consistency guards (flags incompatible units compared directly
     without conversion note, or pooling of non_comparable pairs)
  7. Conflict & missingness honesty (no zero-fill for not_reported; conflicts backed by evidence)
  8. Honest parse_status vs case_status consistency

Pure Python 3 standard library. Never writes bytecode.

Usage:
  PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/audit_synthesis.py \
      --manifest /app/work/corpus_manifest.json \
      --result /app/output/result.json --strict
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys
from typing import Any

sys.dont_write_bytecode = True

MISSINGNESS_TOKENS = {
    "not_reported",
    "not_extractable",
    "not_applicable",
    "unreported",
    "ambiguous",
    "unknown",
    "unresolved",
    "n/a",
}

NON_COMPARABLE_TOKENS = {
    "non_comparable",
    "not_comparable",
    "incomparable",
    "unreported",
    "uncertain",
}

COMPLETED_STATUS_TOKENS = {"completed", "complete", "success", "succeeded", "ok", "done"}
FAILED_STATUS_TOKENS = {"failed", "error", "unreadable"}

PAPER_ID_FIELD_NAMES = {
    "paper_id",
    "source_document_id",
    "document_id",
    "doc_id",
    "source_id",
    "paper_a",
    "paper_b",
    "left_paper",
    "right_paper",
    "doc_a",
    "doc_b",
}

PAPER_ID_LIST_FIELD_NAMES = {
    "paper_ids",
    "source_document_ids",
    "document_ids",
    "doc_ids",
    "contributing_papers",
    "supporting_papers",
    "contrary_papers",
    "opposing_papers",
    "compared_papers",
    "pair",
    "papers_compared",
}

LOCATOR_FIELD_NAMES = {
    "paragraph_id",
    "paragraph_ids",
    "locator",
    "locators",
    "source_locator",
    "page",
    "pages",
    "section",
    "table",
    "figure",
    "evidence_anchor",
    "anchors",
    "anchor",
    "provenance",
    "evidence",
    "evidence_locators",
    "source_anchors",
}

EXACT_PLACEHOLDER_RE = re.compile(
    r"^(?:"
    r"tbd|todo|fixme|placeholder|xxx+|lorem\s+ipsum|"
    r"sample[_ -]?value|example[_ -]?value|replace[_ -]?me|fill[_ -]?me|insert[_ -]?here|"
    r"your[_ -][a-z0-9_ -]{1,30}[_ -]here|"
    r"\.\.\.|…|"
    r"待补充|待填写|占位符|示例值|此处填写.*|待填入"
    r")$",
    re.IGNORECASE,
)

INLINE_PLACEHOLDER_PATTERNS = [
    re.compile(r"\{\{\s*[A-Za-z0-9_.-]+\s*\}\}"),
    re.compile(r"\[(?:TODO|TBD|FIXME|INSERT\s+[^\]]{1,40}|PLACEHOLDER|FILL\s+IN[^\]]{0,30})\]", re.IGNORECASE),
    re.compile(
        r"<(?:case_id|paper_id|source_document_id|paragraph_id|todo|tbd|placeholder|"
        r"insert[_ -][^>]{1,40}|fill[_ -][^>]{1,40}|replace[_ -][^>]{1,40}|your[_ -][^>]{1,40})>",
        re.IGNORECASE,
    ),
    re.compile(r"\b(?:TODO|FIXME)\s*:", re.IGNORECASE),
    re.compile(r"(?<![A-Za-z0-9_])TBD(?![A-Za-z0-9_])"),
    re.compile(r"\blorem\s+ipsum\b", re.IGNORECASE),
    re.compile(r"__PLACEHOLDER__"),
]

# Physical / measurement unit families for comparability mismatch detection
UNIT_DIMENSIONS: dict[str, str] = {
    "%": "ratio_percent",
    "wt%": "mass_percent",
    "vol%": "volume_percent",
    "mg/l": "mass_concentration",
    "ug/l": "mass_concentration",
    "μg/l": "mass_concentration",
    "g/l": "mass_concentration",
    "ppm": "mass_concentration",
    "ppb": "mass_concentration",
    "m": "molar_concentration",
    "mm": "molar_concentration",
    "um": "molar_concentration",
    "μm": "molar_concentration",
    "mol/l": "molar_concentration",
    "mmol/l": "molar_concentration",
    "mg/g": "adsorption_mass_capacity",
    "mmol/g": "adsorption_molar_capacity",
    "min-1": "rate_constant",
    "min^-1": "rate_constant",
    "min⁻¹": "rate_constant",
    "s-1": "rate_constant",
    "s^-1": "rate_constant",
    "h-1": "rate_constant",
    "s": "time",
    "sec": "time",
    "ms": "time",
    "min": "time",
    "h": "time",
    "hr": "time",
    "hours": "time",
    "degc": "temperature",
    "°c": "temperature",
    "℃": "temperature",
    "k": "temperature",
    "ph": "acidity_ph",
    "usd": "currency",
    "$": "currency",
    "cny": "currency",
    "rmb": "currency",
    "gpu-hours": "compute_budget",
    "gpu hours": "compute_budget",
    "gpu-h": "compute_budget",
    "flops": "compute_budget",
    "gflops": "compute_budget",
    "tflops": "compute_budget",
    "m2/g": "surface_area",
    "m²/g": "surface_area",
    "kj/mol": "molar_energy",
    "ev": "energy_ev",
    "w": "power",
    "mw": "power",
    "kw": "power",
    "mw/cm2": "irradiance",
    "mw/cm²": "irradiance",
}

CONVERSION_HINT_RE = re.compile(
    r"(?:convert|conversion|normaliz|equivalent|molar\s+mass|molecular\s+weight|factor|unit\s+transform|换算|归一|折算|转换)",
    re.IGNORECASE,
)

JSON_TYPE_NAMES = {"string", "number", "integer", "boolean", "array", "object", "null"}


def normalize_unit_key(unit: str) -> str:
    u = unit.strip().lower()
    u = u.replace("·", "/").replace(" ", "")
    u = re.sub(r"l-1|l⁻¹", "/l", u)
    u = re.sub(r"g-1|g⁻¹", "/g", u)
    if u in {"gpu-hours", "gpuhours", "gpuhour", "gpu-hour"}:
        return "gpu-hours"
    return u


def unit_dimension(unit: str) -> str | None:
    if not unit or not isinstance(unit, str):
        return None
    raw = unit.strip().lower()
    if raw in UNIT_DIMENSIONS:
        return UNIT_DIMENSIONS[raw]
    norm = normalize_unit_key(unit)
    return UNIT_DIMENSIONS.get(norm)


def check_json_type(val: Any, expected: Any) -> bool:
    if isinstance(expected, list):
        return any(check_json_type(val, t) for t in expected)
    if not isinstance(expected, str):
        return True
    t = expected.lower()
    if t == "string":
        return isinstance(val, str)
    if t == "boolean":
        return isinstance(val, bool)
    if t == "integer":
        return isinstance(val, int) and not isinstance(val, bool)
    if t == "number":
        return isinstance(val, (int, float)) and not isinstance(val, bool)
    if t == "array":
        return isinstance(val, list)
    if t == "object":
        return isinstance(val, dict)
    if t == "null":
        return val is None
    return True


def validate_json_schema_node(val: Any, schema: dict[str, Any], path: str, errors: list[str]) -> None:
    if "type" in schema and not check_json_type(val, schema["type"]):
        errors.append(f"Contract type mismatch at {path}: expected {schema['type']}, got {type(val).__name__}")
        return
    if "enum" in schema and isinstance(schema["enum"], list):
        if val not in schema["enum"]:
            errors.append(f"Contract enum violation at {path}: {val!r} not in {schema['enum']!r}")
    if isinstance(val, str) and isinstance(schema.get("minLength"), int):
        if len(val) < schema["minLength"]:
            errors.append(f"Contract minLength violation at {path}: len={len(val)} < {schema['minLength']}")
    if isinstance(val, list):
        if isinstance(schema.get("minItems"), int) and len(val) < schema["minItems"]:
            errors.append(f"Contract minItems violation at {path}: len={len(val)} < {schema['minItems']}")
        if isinstance(schema.get("items"), dict):
            for idx, item in enumerate(val):
                validate_json_schema_node(item, schema["items"], f"{path}[{idx}]", errors)
    if isinstance(val, dict):
        req = schema.get("required", [])
        if isinstance(req, list):
            for rk in req:
                if rk not in val:
                    errors.append(f"Missing contract required key at {path}.{rk}")
        props = schema.get("properties", {})
        if isinstance(props, dict):
            if schema.get("additionalProperties") is False:
                extras = sorted(set(val.keys()) - set(props.keys()))
                if extras:
                    errors.append(f"Disallowed extra keys at {path}: {extras}")
            for pk, pschema in props.items():
                if pk in val and isinstance(pschema, dict):
                    validate_json_schema_node(val[pk], pschema, f"{path}.{pk}", errors)


def audit_output_contract(result: dict[str, Any], contract: Any, errors: list[str]) -> tuple[str, str]:
    if contract is None:
        return "not_applicable", "No output_contract declared in manifest"

    before = len(errors)
    if isinstance(contract, list):
        for key in contract:
            if isinstance(key, str) and key not in result:
                errors.append(f"Missing contract required key: {key}")
    elif isinstance(contract, dict):
        schema = contract
        for wrapper in ("result_schema", "json_schema", "schema"):
            if isinstance(contract.get(wrapper), dict):
                schema = contract[wrapper]
                break

        if isinstance(schema.get("properties"), dict) or isinstance(schema.get("required"), list):
            validate_json_schema_node(result, schema, "$", errors)
        elif isinstance(schema.get("required_fields"), list) or isinstance(schema.get("required_keys"), list):
            req = schema.get("required_fields") or schema.get("required_keys") or []
            for key in req:
                if isinstance(key, str) and key not in result:
                    errors.append(f"Missing contract required key: {key}")
            fields = schema.get("fields")
            if isinstance(fields, dict):
                for fk, fspec in fields.items():
                    if fk in result and isinstance(fspec, dict):
                        validate_json_schema_node(result[fk], fspec, f"$.{fk}", errors)
                    elif fk in result and isinstance(fspec, str) and fspec.lower() in JSON_TYPE_NAMES:
                        if not check_json_type(result[fk], fspec.lower()):
                            errors.append(f"Contract type mismatch at $.{fk}: expected {fspec}, got {type(result[fk]).__name__}")
        else:
            # Template dict: top-level keys required; check type if value names a JSON type or container
            for tk, tval in schema.items():
                if tk not in result:
                    errors.append(f"Missing contract required key: {tk}")
                    continue
                if isinstance(tval, str) and tval.lower() in JSON_TYPE_NAMES:
                    if not check_json_type(result[tk], tval.lower()):
                        errors.append(f"Contract type mismatch at $.{tk}: expected {tval}, got {type(result[tk]).__name__}")
                elif isinstance(tval, list) and not isinstance(result[tk], list):
                    errors.append(f"Contract type mismatch at $.{tk}: expected array, got {type(result[tk]).__name__}")
                elif isinstance(tval, dict) and not isinstance(result[tk], dict):
                    errors.append(f"Contract type mismatch at $.{tk}: expected object, got {type(result[tk]).__name__}")

    added = len(errors) - before
    if added == 0:
        return "pass", "Result conforms to output_contract"
    return "fail", f"{added} output_contract violation(s)"


def audit_placeholders(obj: Any, path: str, errors: list[str]) -> None:
    if isinstance(obj, str):
        stripped = obj.strip()
        if not stripped:
            return
        if EXACT_PLACEHOLDER_RE.match(stripped):
            errors.append(f"Placeholder leak at {path}: {stripped!r}")
            return
        for rx in INLINE_PLACEHOLDER_PATTERNS:
            m = rx.search(stripped)
            if m:
                errors.append(f"Template/placeholder token {m.group(0)!r} found at {path}")
                return
    elif isinstance(obj, list):
        for i, item in enumerate(obj):
            audit_placeholders(item, f"{path}[{i}]", errors)
    elif isinstance(obj, dict):
        for k, v in obj.items():
            audit_placeholders(v, f"{path}.{k}", errors)


def build_paper_lookup(manifest: dict[str, Any]) -> tuple[dict[str, str], dict[str, dict[str, Any]]]:
    """Return (alias_lower -> paper_id, paper_id -> paper_record)."""
    alias_to_pid: dict[str, str] = {}
    pid_to_paper: dict[str, dict[str, Any]] = {}
    for p in manifest.get("papers", []):
        pid = str(p["paper_id"])
        pid_to_paper[pid] = p
        candidates = {
            pid,
            str(p.get("source_document_id") or ""),
            str(p.get("rel_path") or ""),
            Path(str(p.get("rel_path") or "").split("#", 1)[0]).name,
            Path(str(p.get("rel_path") or "").split("#", 1)[0]).stem,
        }
        for c in candidates:
            c_clean = c.strip()
            if c_clean:
                alias_to_pid[c_clean.lower()] = pid
    return alias_to_pid, pid_to_paper


def resolve_paper_token(token: str, alias_to_pid: dict[str, str]) -> str | None:
    t = token.strip()
    if not t:
        return None
    low = t.lower()
    if low in alias_to_pid:
        return alias_to_pid[low]
    # Try basename if path-like
    if "/" in low or "\\" in low:
        bn = Path(low.replace("\\", "/")).name
        if bn in alias_to_pid:
            return alias_to_pid[bn]
    return None


def looks_like_id_or_missing_token(val: str) -> bool:
    return val.strip().lower() in MISSINGNESS_TOKENS or val.strip().lower() in {"all", "corpus", "multiple", "none", "cross_paper"}


def parse_paragraph_tokens(raw_pid: Any) -> list[str]:
    if isinstance(raw_pid, list):
        out: list[str] = []
        for x in raw_pid:
            out.extend(parse_paragraph_tokens(x))
        return out
    if not isinstance(raw_pid, str):
        return []
    s = raw_pid.strip()
    if not s or s.lower() in MISSINGNESS_TOKENS:
        return []
    # Split comma/semicolon-separated multiple paragraph IDs
    parts = [p.strip() for p in re.split(r"[,;]+", s) if p.strip()]
    return parts


def has_nonempty_locator(rec: dict[str, Any]) -> bool:
    for k in LOCATOR_FIELD_NAMES:
        if k not in rec:
            continue
        v = rec[k]
        if isinstance(v, str) and v.strip() and v.strip().lower() not in MISSINGNESS_TOKENS:
            return True
        if isinstance(v, int) and not isinstance(v, bool) and v >= 0:
            return True
        if isinstance(v, list) and len(v) > 0:
            if any(
                (isinstance(x, str) and x.strip() and x.strip().lower() not in MISSINGNESS_TOKENS)
                or (isinstance(x, dict) and len(x) > 0)
                or isinstance(x, int)
                for x in v
            ):
                return True
        if isinstance(v, dict) and len(v) > 0:
            if any(vv not in (None, "", [], {}) for vv in v.values()):
                return True
    return False


def get_record_paper_ids(rec: dict[str, Any], alias_to_pid: dict[str, str]) -> list[str]:
    found: list[str] = []
    for k in PAPER_ID_FIELD_NAMES:
        v = rec.get(k)
        if isinstance(v, str):
            pid = resolve_paper_token(v, alias_to_pid)
            if pid and pid not in found:
                found.append(pid)
    for k in PAPER_ID_LIST_FIELD_NAMES:
        v = rec.get(k)
        if isinstance(v, list):
            for item in v:
                if isinstance(item, str):
                    pid = resolve_paper_token(item, alias_to_pid)
                    if pid and pid not in found:
                        found.append(pid)
    return found


def is_numeric_value(val: Any) -> bool:
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        return True
    if isinstance(val, str):
        s = val.strip()
        if not s or s.lower() in MISSINGNESS_TOKENS:
            return False
        return bool(re.search(r"\d", s))
    return False


def audit_coverage_and_traceability(
    result: dict[str, Any],
    manifest: dict[str, Any],
    errors: list[str],
    warnings: list[str],
) -> tuple[dict[str, Any], dict[str, Any]]:
    alias_to_pid, pid_to_paper = build_paper_lookup(manifest)
    referenced_pids: set[str] = set()
    fabricated_refs: list[str] = []
    locator_errors: list[str] = []
    missingness_errors: list[str] = []
    conflict_issues: list[str] = []

    # Build regexes for exact paper_id / source_document_id mentions in prose
    exact_token_map: list[tuple[re.Pattern[str], str]] = []
    for pid, p in pid_to_paper.items():
        for tok in {pid, str(p.get("source_document_id") or "")}:
            t = tok.strip()
            if len(t) >= 2:
                exact_token_map.append((re.compile(rf"(?<![A-Za-z0-9_-]){re.escape(t)}(?![A-Za-z0-9_-])"), pid))

    def scan(node: Any, path: str, inherited_pids: list[str]) -> None:
        if isinstance(node, str):
            for rx, pid in exact_token_map:
                if rx.search(node):
                    referenced_pids.add(pid)
            return
        if isinstance(node, list):
            for idx, item in enumerate(node):
                scan(item, f"{path}[{idx}]", inherited_pids)
            return
        if not isinstance(node, dict):
            return

        # 1. Check explicit paper ID fields for fabrication & coverage
        local_pids: list[str] = []
        for k in PAPER_ID_FIELD_NAMES:
            if k in node and isinstance(node[k], str) and node[k].strip():
                raw_tok = node[k].strip()
                resolved = resolve_paper_token(raw_tok, alias_to_pid)
                if resolved:
                    referenced_pids.add(resolved)
                    if resolved not in local_pids:
                        local_pids.append(resolved)
                elif not looks_like_id_or_missing_token(raw_tok):
                    fabricated_refs.append(f"Unrecognized paper ID {raw_tok!r} at {path}.{k}")
        for k in PAPER_ID_LIST_FIELD_NAMES:
            if k in node and isinstance(node[k], list):
                for idx, item in enumerate(node[k]):
                    if isinstance(item, str) and item.strip():
                        raw_tok = item.strip()
                        resolved = resolve_paper_token(raw_tok, alias_to_pid)
                        if resolved:
                            referenced_pids.add(resolved)
                            if resolved not in local_pids:
                                local_pids.append(resolved)
                        elif not looks_like_id_or_missing_token(raw_tok):
                            fabricated_refs.append(f"Unrecognized paper ID {raw_tok!r} at {path}.{k}[{idx}]")

        active_pids = local_pids or inherited_pids

        # 2. Validate explicit paragraph_id against manifest when single paper is known
        if "paragraph_id" in node or "paragraph_ids" in node:
            raw_p = node.get("paragraph_id", node.get("paragraph_ids"))
            ptokens = parse_paragraph_tokens(raw_p)
            if ptokens and len(active_pids) == 1:
                paper_rec = pid_to_paper.get(active_pids[0])
                if paper_rec:
                    valid_set = set(paper_rec.get("valid_paragraph_ids") or [])
                    p_src = paper_rec.get("paragraph_id_source")
                    if valid_set:
                        for pt in ptokens:
                            if pt in valid_set:
                                continue
                            # Support range notation like p001-p003 or para_1..para_3
                            range_parts = re.split(r"\.\.|\s*[-–—]\s*", pt)
                            if len(range_parts) == 2 and all(rp.strip() in valid_set for rp in range_parts):
                                continue
                            if p_src == "native":
                                locator_errors.append(
                                    f"Fabricated native paragraph_id {pt!r} for {active_pids[0]} at {path}"
                                )
                            elif pt.startswith("derived:"):
                                locator_errors.append(
                                    f"Non-existent derived paragraph_id {pt!r} for {active_pids[0]} at {path}"
                                )
                            else:
                                warnings.append(
                                    f"paragraph_id {pt!r} at {path} does not match manifest derived IDs for {active_pids[0]}"
                                )

        # 3. Check evidence-bearing matrix / comparison cells
        is_evidence_cell = (
            ("field_key" in node or "reported_value" in node or "extraction_status" in node)
            and any(k in node for k in ("reported_value", "value", "extraction_status"))
        )
        if is_evidence_cell:
            ext_status = str(node.get("extraction_status") or "").strip().lower()
            rep_val = node.get("reported_value", node.get("value"))

            # Also inspect nested anchor/evidence/provenance dict for paper_id if cell wraps it
            cell_pids = list(active_pids)
            if not cell_pids:
                for subk in ("evidence", "provenance", "source", "anchor"):
                    subv = node.get(subk)
                    if isinstance(subv, dict):
                        for spid in get_record_paper_ids(subv, alias_to_pid):
                            if spid not in cell_pids:
                                cell_pids.append(spid)

            # Zero-fill dishonesty check
            if ext_status in {"not_reported", "not_extractable", "not_applicable", "unreported"}:
                if (
                    (isinstance(rep_val, (int, float)) and not isinstance(rep_val, bool))
                    or (isinstance(rep_val, str) and rep_val.strip() in {"0", "0.0", "0%"})
                ):
                    missingness_errors.append(
                        f"Missingness status {ext_status!r} paired with numeric/zero value {rep_val!r} at {path}"
                    )

            # Reported quantitative/factual cell must carry paper ID and locator
            is_reported = ext_status == "reported" or (
                ext_status == ""
                and rep_val is not None
                and str(rep_val).strip() != ""
                and str(rep_val).strip().lower() not in MISSINGNESS_TOKENS
            )
            if is_reported:
                if not cell_pids:
                    locator_errors.append(f"Reported cell missing paper_id/source_document_id at {path}")
                if not has_nonempty_locator(node):
                    locator_errors.append(f"Reported cell missing locator/paragraph_id at {path}")

        # 4. Check quantitative comparison records for locators
        if any(k in node for k in ("delta", "difference", "ratio", "pooled_value", "pooled_estimate")) and not is_evidence_cell:
            if not has_nonempty_locator(node) and not any(
                isinstance(node.get(ak), (list, dict)) and node.get(ak)
                for ak in ("values", "entries", "source_values", "evidence", "anchors")
            ):
                locator_errors.append(f"Quantitative comparison/pooled record lacks source anchors at {path}")

        # 5. Check conflict records carry explanation/attribution and references
        rel_val = str(node.get("relation") or node.get("agreement_status") or node.get("finding_relation") or "").strip().lower()
        if rel_val in {"conflicting", "conflict", "contradictory"}:
            has_attr = any(
                isinstance(node.get(ck), str) and len(node[ck].strip()) >= 8
                for ck in ("explanation", "conflict_explanation", "attribution", "reason", "cause", "difference_explanation", "summary", "note")
            ) or bool(node.get("attribution_categories") or node.get("conflict_sources"))
            if not has_attr:
                conflict_issues.append(f"Conflicting finding lacks explanation/attribution at {path}")

        non_inheriting_keys = {
            "comparability_ledger",
            "synthesis",
            "input_manifest",
            "papers",
            "documents",
            "pairs",
            "compared_with",
            "contrary_evidence",
            "opposing_evidence",
        }
        for k, v in node.items():
            child_pids = [] if k in non_inheriting_keys else active_pids
            scan(v, f"{path}.{k}", child_pids)

    scan(result, "$", [])

    # Paper coverage evaluation
    readable_pids = [p["paper_id"] for p in manifest.get("papers", []) if p["parse_status"] in {"ok", "partial"}]
    failed_pids = [p["paper_id"] for p in manifest.get("papers", []) if p["parse_status"] == "failed"]

    missing_readable = [pid for pid in readable_pids if pid not in referenced_pids]
    missing_failed = [pid for pid in failed_pids if pid not in referenced_pids]

    for pid in missing_readable:
        p = pid_to_paper[pid]
        errors.append(
            f"Readable paper omitted from synthesis/manifest: {pid} ({p['source_document_id']}, {p['rel_path']})"
        )
    if missing_failed:
        # Unmentioned failed papers must be disclosed in manifest/limitations
        for pid in missing_failed:
            p = pid_to_paper[pid]
            warnings.append(
                f"Unreadable/failed paper not explicitly listed in result: {pid} ({p['source_document_id']})"
            )

    # Duplicate-candidate reminder
    dup_cands = manifest.get("duplicate_candidates") or []
    if dup_cands:
        serialized_low = json.dumps(result, ensure_ascii=False).lower()
        if not any(tok in serialized_low for tok in ("duplicate", "version", "preprint", "重复", "版本")):
            warnings.append(
                f"Manifest flagged {len(dup_cands)} potential duplicate/version pair(s), "
                "but result does not mention duplicate/version handling"
            )

    errors.extend(fabricated_refs)
    errors.extend(locator_errors)
    errors.extend(missingness_errors)
    warnings.extend(conflict_issues)

    coverage_check = {
        "check": "paper_coverage",
        "status": "pass" if not missing_readable else "fail",
        "detail": f"{len(referenced_pids & set(readable_pids))}/{len(readable_pids)} readable papers accounted for",
    }
    trace_check = {
        "check": "locator_traceability",
        "status": "pass" if (not fabricated_refs and not locator_errors) else "fail",
        "detail": "All cited paper IDs, native paragraph IDs, and reported cell locators verified"
        if (not fabricated_refs and not locator_errors)
        else f"{len(fabricated_refs)} fabricated ID(s), {len(locator_errors)} locator error(s)",
    }
    return coverage_check, trace_check


def audit_comparability_and_units(
    result: dict[str, Any],
    manifest: dict[str, Any],
    errors: list[str],
    warnings: list[str],
) -> dict[str, Any]:
    alias_to_pid, _ = build_paper_lookup(manifest)
    before = len(errors)

    non_comparable_pairs: set[frozenset[str]] = set()
    seen_dimensions: set[str] = set()

    def scan_comp(node: Any, path: str) -> None:
        if isinstance(node, list):
            for idx, item in enumerate(node):
                scan_comp(item, f"{path}[{idx}]")
            return
        if not isinstance(node, dict):
            return

        # Track pairwise comparability decisions
        pair_pids = get_record_paper_ids(node, alias_to_pid)
        dims = node.get("dimensions")
        overall_comp = str(
            node.get("overall_comparability")
            or node.get("comparability_status")
            or node.get("comparability")
            or ""
        ).strip().lower()

        dim_has_noncomp = False
        if isinstance(dims, dict):
            for dk, dv in dims.items():
                seen_dimensions.add(dk.lower())
                dstat = ""
                if isinstance(dv, str):
                    dstat = dv.strip().lower()
                elif isinstance(dv, dict):
                    dstat = str(dv.get("status") or dv.get("decision") or dv.get("comparability") or "").strip().lower()
                if dstat in NON_COMPARABLE_TOKENS:
                    dim_has_noncomp = True
        elif isinstance(dims, list):
            for ditem in dims:
                if isinstance(ditem, dict):
                    dk = str(ditem.get("dimension") or ditem.get("name") or "").strip().lower()
                    if dk:
                        seen_dimensions.add(dk)
                    dstat = str(ditem.get("status") or ditem.get("decision") or "").strip().lower()
                    if dstat in NON_COMPARABLE_TOKENS:
                        dim_has_noncomp = True

        # Single-dimension entry style
        if "dimension" in node and isinstance(node["dimension"], str):
            seen_dimensions.add(node["dimension"].strip().lower())
            dstat = str(node.get("status") or node.get("decision") or "").strip().lower()
            if dstat in NON_COMPARABLE_TOKENS:
                dim_has_noncomp = True

        is_noncomp = overall_comp in NON_COMPARABLE_TOKENS or dim_has_noncomp
        if is_noncomp and len(pair_pids) >= 2:
            non_comparable_pairs.add(frozenset(pair_pids))

        # Flag pooling on a record explicitly marked non_comparable
        pooled_flag = node.get("pooled") is True or node.get("quantitatively_pooled") is True
        has_pooled_val = any(
            node.get(pk) is not None and is_numeric_value(node.get(pk))
            for pk in ("pooled_value", "pooled_estimate", "meta_estimate")
        )
        if is_noncomp and (pooled_flag or has_pooled_val):
            errors.append(f"Incompatible pooling: record marked non_comparable/unreported yet pooled at {path}")

        # Direct quantitative delta/comparison unit compatibility check
        unit_a = node.get("unit_a") or node.get("left_unit") or node.get("source_unit_a")
        unit_b = node.get("unit_b") or node.get("right_unit") or node.get("source_unit_b")
        units_list: list[str] = []
        if isinstance(unit_a, str) and isinstance(unit_b, str):
            units_list = [unit_a, unit_b]
        elif isinstance(node.get("units"), list):
            units_list = [str(u) for u in node["units"] if isinstance(u, str) and u.strip()]
        elif isinstance(node.get("compared_values"), list):
            for cv in node["compared_values"]:
                if isinstance(cv, dict):
                    u = cv.get("unit") or cv.get("reported_unit")
                    if isinstance(u, str) and u.strip():
                        units_list.append(u)

        has_direct_quant = any(
            node.get(qk) is not None and is_numeric_value(node.get(qk))
            for qk in ("delta", "difference", "ratio", "pooled_value", "pooled_estimate", "percent_change")
        )
        if has_direct_quant and len(units_list) >= 2:
            dims_found = {d for u in units_list if (d := unit_dimension(u)) is not None}
            if len(dims_found) > 1:
                note_blob = " ".join(
                    str(node.get(nk) or "")
                    for nk in (
                        "normalization_note",
                        "conversion_note",
                        "comparability_note",
                        "note",
                        "caveat",
                        "reason",
                    )
                )
                if not CONVERSION_HINT_RE.search(note_blob) and not is_noncomp:
                    errors.append(
                        f"Mixed incompatible unit dimensions ({sorted(dims_found)} from {units_list}) "
                        f"in direct quantitative comparison without conversion/comparability note at {path}"
                    )

        for k, v in node.items():
            scan_comp(v, f"{path}.{k}")

    # First pass collects non_comparable_pairs & checks direct unit mismatches
    for top_k, top_v in result.items():
        scan_comp(top_v, f"$.{top_k}")

    # Second pass checks whether any pooled_estimates entry pools a pair previously marked non_comparable
    def scan_pooled(node: Any, path: str) -> None:
        if isinstance(node, list):
            for i, item in enumerate(node):
                scan_pooled(item, f"{path}[{i}]")
            return
        if not isinstance(node, dict):
            return
        has_pooled_val = any(
            node.get(pk) is not None and is_numeric_value(node.get(pk))
            for pk in ("pooled_value", "pooled_estimate", "meta_estimate")
        ) or node.get("pooled") is True
        if has_pooled_val:
            pids = set(get_record_paper_ids(node, alias_to_pid))
            for ncp in non_comparable_pairs:
                if ncp.issubset(pids):
                    errors.append(
                        f"Pooled estimate at {path} combines paper pair {sorted(ncp)} marked non_comparable in ledger"
                    )
        for k, v in node.items():
            scan_pooled(v, f"{path}.{k}")

    scan_pooled(result, "$")

    # Check v2 six mandatory dimensions if workorder is present or comparability_ledger is present
    v2_dims = {"task", "metric", "units", "material", "pollutant", "budget"}
    wo_present = bool((manifest.get("workorder_summary") or {}).get("present"))
    if (wo_present or seen_dimensions) and seen_dimensions:
        # Match flexibly (e.g., material_or_population counts for material)
        missing_v2 = []
        for req_d in sorted(v2_dims):
            if not any(req_d in sd or (req_d == "units" and "unit" in sd) for sd in seen_dimensions):
                missing_v2.append(req_d)
        if missing_v2 and wo_present:
            warnings.append(f"Comparability ledger missing v2 workorder dimension(s): {missing_v2}")

    added = len(errors) - before
    return {
        "check": "comparability_and_units",
        "status": "pass" if added == 0 else "fail",
        "detail": "No incompatible pooling or unannotated unit-dimension mismatch detected"
        if added == 0
        else f"{added} comparability/unit consistency error(s)",
    }


def extract_status_fields(result: dict[str, Any]) -> tuple[str | None, str | None]:
    parse_s = None
    case_s = None
    if isinstance(result.get("parse_status"), str):
        parse_s = result["parse_status"].strip().lower()
    if isinstance(result.get("case_status"), str):
        case_s = result["case_status"].strip().lower()
    for container_key in ("status", "run_status", "execution_status"):
        sub = result.get(container_key)
        if isinstance(sub, dict):
            if parse_s is None and isinstance(sub.get("parse_status"), str):
                parse_s = sub["parse_status"].strip().lower()
            if case_s is None and isinstance(sub.get("case_status"), str):
                case_s = sub["case_status"].strip().lower()
        elif isinstance(sub, str) and case_s is None:
            case_s = sub.strip().lower()
    return parse_s, case_s


def audit_status_consistency(
    result: dict[str, Any],
    manifest: dict[str, Any],
    errors: list[str],
    warnings: list[str],
) -> dict[str, Any]:
    before = len(errors)
    m_parse = str(manifest.get("overall_parse_status") or "").lower()
    counts = manifest.get("paper_counts") or {}
    total_papers = int(counts.get("total", len(manifest.get("papers", []))))
    readable_papers = int(counts.get("ok", 0)) + int(counts.get("partial", 0))
    failed_papers = int(counts.get("failed", 0))

    r_parse, r_case = extract_status_fields(result)

    if r_parse == "ok" and m_parse in {"partial", "failed"}:
        errors.append(
            f"Dishonest parse_status: result claims 'ok' while manifest overall_parse_status is '{m_parse}' "
            f"(failed={failed_papers}, partial={counts.get('partial', 0)})"
        )

    if m_parse == "failed" or readable_papers == 0:
        if r_case in COMPLETED_STATUS_TOKENS:
            errors.append(
                f"Dishonest case_status: result claims '{r_case}' despite 0 readable corpus papers (manifest parse_status='{m_parse}')"
            )

    if total_papers >= 2 and readable_papers < 2 and r_case in COMPLETED_STATUS_TOKENS:
        errors.append(
            f"Dishonest case_status: result claims '{r_case}' for multi-paper comparison with only {readable_papers}/{total_papers} readable paper(s)"
        )

    if r_parse in FAILED_STATUS_TOKENS and r_case in COMPLETED_STATUS_TOKENS:
        errors.append(f"Contradictory statuses: parse_status='{r_parse}' cannot pair with case_status='{r_case}'")

    if r_parse is None and r_case is None:
        warnings.append("No parse_status or case_status field found (acceptable only if prohibited by strict output_contract)")

    added = len(errors) - before
    return {
        "check": "status_consistency",
        "status": "pass" if added == 0 else "fail",
        "detail": f"manifest_parse={m_parse}, result_parse={r_parse}, result_case={r_case}",
    }


def run_audit(manifest: dict[str, Any], result: Any, strict: bool = False) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []
    verification: list[dict[str, Any]] = []

    if not isinstance(result, dict):
        errors.append(f"Result root must be a JSON object, got {type(result).__name__}")
        verification.append({"check": "json_valid", "status": "fail", "detail": "Top-level value is not an object"})
        return {
            "ok": False,
            "strict": strict,
            "case_id": manifest.get("case_id"),
            "summary": {"error_count": len(errors), "warning_count": len(warnings)},
            "verification": verification,
            "errors": errors,
            "warnings": warnings,
        }

    verification.append({"check": "json_valid", "status": "pass", "detail": "Valid UTF-8 JSON object"})

    # 1. case_id exact match
    expected_cid = manifest.get("case_id")
    if expected_cid is not None:
        actual_cid = result.get("case_id")
        if str(actual_cid) != str(expected_cid) or actual_cid is None:
            errors.append(f"case_id mismatch: expected {expected_cid!r}, got {actual_cid!r}")
            verification.append({"check": "case_id_match", "status": "fail", "detail": f"Expected {expected_cid!r}, got {actual_cid!r}"})
        else:
            verification.append({"check": "case_id_match", "status": "pass", "detail": f"Exact match ({expected_cid})"})
    else:
        verification.append({"check": "case_id_match", "status": "not_applicable", "detail": "No case_id in manifest"})

    # 2. output_contract conformance
    c_status, c_detail = audit_output_contract(result, manifest.get("output_contract"), errors)
    verification.append({"check": "output_contract_compliance", "status": c_status, "detail": c_detail})

    # 3. Placeholder leak audit
    ph_before = len(errors)
    audit_placeholders(result, "$", errors)
    ph_added = len(errors) - ph_before
    verification.append(
        {
            "check": "placeholder_audit",
            "status": "pass" if ph_added == 0 else "fail",
            "detail": "Zero placeholder/template leaks" if ph_added == 0 else f"{ph_added} placeholder leak(s)",
        }
    )

    # 4 & 5. Coverage, traceability, missingness & conflict honesty
    cov_check, trace_check = audit_coverage_and_traceability(result, manifest, errors, warnings)
    verification.append(cov_check)
    verification.append(trace_check)

    # 6. Comparability & unit consistency
    comp_check = audit_comparability_and_units(result, manifest, errors, warnings)
    verification.append(comp_check)

    # 7. Status consistency
    stat_check = audit_status_consistency(result, manifest, errors, warnings)
    verification.append(stat_check)

    counts = manifest.get("paper_counts") or {}
    return {
        "ok": len(errors) == 0,
        "strict": strict,
        "case_id": expected_cid,
        "summary": {
            "error_count": len(errors),
            "warning_count": len(warnings),
            "papers_in_manifest": int(counts.get("total", len(manifest.get("papers", [])))),
            "papers_readable": int(counts.get("ok", 0)) + int(counts.get("partial", 0)),
        },
        "verification": verification,
        "errors": errors,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Audit multi-paper synthesis result.json against corpus_manifest.json."
    )
    parser.add_argument("--manifest", required=True, help="Path to corpus_manifest.json")
    parser.add_argument("--result", required=True, help="Path to result.json")
    parser.add_argument("--strict", action="store_true", help="Exit with code 1 if any hard errors are found")
    args = parser.parse_args()

    try:
        manifest = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    except Exception as exc:
        print(json.dumps({"ok": False, "errors": [f"Failed to read manifest: {exc}"], "warnings": []}, indent=2))
        return 1

    try:
        result = json.loads(Path(args.result).read_text(encoding="utf-8"))
    except Exception as exc:
        print(json.dumps({"ok": False, "errors": [f"Failed to read/parse result JSON: {exc}"], "warnings": []}, indent=2))
        return 1

    report = run_audit(manifest, result, strict=args.strict)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if args.strict and not report["ok"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
