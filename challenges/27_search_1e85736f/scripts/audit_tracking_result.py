#!/usr/bin/env python3
"""Deterministic auditor for source-bounded literature tracking results.

Validates `/app/output/result.json` against `/app/work/tracking_digest.json`:
- exact `case_id` preservation,
- complete `output_contract` preservation (JSON Schema / dict template / field list),
- zero placeholder leaks,
- distinct `parse_status` vs `case_status` & honest degradation,
- zero fabricated source documents, DOIs/PMIDs/PMCIDs/arXiv IDs, or input paths,
- zero unsupported live-coverage, global-novelty, citation-count-ranking, or status overclaims,
- mandatory source locators on every candidate, reference edge, and local-state delta,
- no silent fuzzy merging of title/author-only leads.

Pure Python standard library only; writes no bytecode.

CLI:
  PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_tracking_result.py \
      --digest /app/work/tracking_digest.json --result /app/output/result.json [--strict]
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import json
import re
from pathlib import Path
from typing import Any


# ---------------------------------------------------------------------------
# Patterns & Constants
# ---------------------------------------------------------------------------

DOI_PREFIX_RE = re.compile(
    r"^(?:https?://(?:dx\.)?doi\.org/|doi\.org/|urn:doi:|doi\s*:\s*)",
    re.IGNORECASE,
)
DOI_VALID_RE = re.compile(r"^10\.\d{4,9}/\S+$")
DOI_TEXT_RE = re.compile(
    r"(?:https?://(?:dx\.)?doi\.org/|doi\.org/|urn:doi:|doi\s*:\s*)?(10\.\d{4,9}/[^\s\"'<>\]\},|]+)",
    re.IGNORECASE,
)
PMID_TEXT_RE = re.compile(r"\bPMID\s*[:#]?\s*(\d{5,9})\b", re.IGNORECASE)
PMCID_TEXT_RE = re.compile(r"\b(PMC\d{5,10})\b", re.IGNORECASE)
ARXIV_TEXT_RE = re.compile(
    r"\barXiv\s*[:#]?\s*((?:\d{4}\.\d{4,5}|[a-z-]+(?:\.[A-Z]{2})?/\d{7})(?:v\d+)?)\b",
    re.IGNORECASE,
)

PLACEHOLDER_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("todo_tbd_fixme", re.compile(r"\b(?:TBD|TODO|FIXME|XXX|PLACEHOLDER)\b")),
    ("lorem_ipsum", re.compile(r"\blorem\s+ipsum\b", re.IGNORECASE)),
    ("mustache_template", re.compile(r"\{\{[^}]{1,80}\}\}")),
    ("angle_prompt", re.compile(r"<(?:insert|fill|todo|replace|your[_ ]|path|value)[^>]{0,60}>", re.IGNORECASE)),
    (
        "bracket_worksheet_prompt",
        re.compile(
            r"\[(?:value|observed|actual|path|locator|source|state|reason|specific change|id|revision|required artifacts|input/response locator)\b[^\]]{0,60}\]",
            re.IGNORECASE,
        ),
    ),
    ("synthetic_token_leak", re.compile(r"\bSYN-DOC-[A-Z0-9]+\b|10\.0000/placeholder", re.IGNORECASE)),
    ("standalone_ellipsis", re.compile(r"^\s*(?:\.\.\.|\[\.\.\.\]|…)\s*$")),
]

NEGATION_BEFORE_RE = re.compile(
    r"(?:\b(?:not|no|never|cannot|can't|don't|do\s+not|does\s+not|did\s+not|without|avoid|avoiding|"
    r"neither|nor|unsupported|unverified|prohibited|forbidden|non-|not\s+a|not\s+claim|no\s+claim)\b|"
    r"不构成|不是|并非|不能|不包含|不声称|未验证|不支持|无|非)\s*[^.!?\n;]{0,36}$",
    re.IGNORECASE,
)

DISCLAIMER_KEY_TOKENS = {
    "limitation", "limitations", "unsupported_claims", "claims_not_supported",
    "out_of_scope", "guardrail", "guardrails", "disclaimer", "disclaimers",
    "caveat", "caveats", "avoid", "do_not_claim", "scope_note", "graph_scope_note",
    "local_scope_guardrail", "safe_local_note", "unsupported_interpretation_to_avoid",
    "fabrication_policy", "non_claims", "exclusions_note", "boundary_note",
}

OVERCLAIM_PATTERNS: list[tuple[str, str, re.Pattern[str]]] = [
    (
        "live_coverage_overclaim",
        "Affirmative live-database or exhaustive-coverage claim without authorized live evidence",
        re.compile(
            r"\b(?:live\s+database\s+coverage|real[\-\s]time\s+(?:database|search|literature)\s+coverage|"
            r"exhaustive\s+(?:literature|database|search)\s+coverage|complete\s+literature\s+coverage|"
            r"all\s+published\s+papers\s+(?:globally|worldwide|in\s+the\s+field)|"
            r"global\s+database\s+watermark|complete\s+citation\s+graph|no\s+unobserved\s+citations)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "global_novelty_overclaim",
        "Affirmative global-novelty or latest-publication claim from local snapshot",
        re.compile(
            r"\b(?:globally\s+new|global\s+novelty|globally_new|latest\s+publication\s+in\s+the\s+field|"
            r"proves?\s+global\s+novelty|confirms?\s+(?:global\s+)?latest\s+paper)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "citation_count_ranking_overclaim",
        "Affirmative citation-count or graph-degree scientific-merit ranking",
        re.compile(
            r"\b(?:ranked\s+by\s+citation\s+count|sorted\s+by\s+citation\s+count|"
            r"ranking\s+(?:based\s+on|by)\s+(?:citation\s+counts?|graph\s+degree)|"
            r"highest\s+citation\s+count\s+(?:rank|proves|indicates)|"
            r"citation\s+count\s+rank(?:ing)?|impact\s+rank\s+from\s+graph\s+degree)\b",
            re.IGNORECASE,
        ),
    ),
]

FORBIDDEN_DELTA_LABELS = {
    "globally_new", "global_new", "new_publication", "newly_published",
    "latest_paper", "latest_publication", "deleted_from_literature",
}

FORBIDDEN_RANKING_KEYS = {
    "citation_count_rank", "ranked_by_citations", "citation_rank",
    "graph_degree_rank", "pagerank_score", "impact_rank", "h_index_rank",
}

CANDIDATE_CONTAINER_KEYS = {
    "candidates", "candidate_records", "literature", "papers", "records",
    "screened_candidates", "screening_results", "ranked_candidates",
    "included_records", "matched_records", "results",
}

EDGE_CONTAINER_KEYS = {
    "edges", "reference_edges", "citation_edges", "links", "graph_edges",
}

DELTA_CONTAINER_KEYS = {
    "deltas", "changes", "incremental_changes", "local_state_changes",
    "state_deltas", "diffs", "local_deltas", "snapshot_deltas",
    "incremental_findings", "notifications", "alerts",
}

LOCATOR_KEYS = {
    "locator", "source_locator", "evidence_locator", "provenance",
    "source_path", "source_file", "file_path", "input_path",
    "response_locator", "edge_locator", "before_locator", "after_locator",
    "evidence", "sources", "source_locators", "locators", "member_locators",
    "evidence_anchors", "source_anchor", "anchor", "citations_locator",
    "source_evidence", "provenance_locator",
}

COMPLETE_STATUS_WORDS = {"complete", "completed", "success", "succeeded", "all_ok", "passed", "ok"}
CLEAN_PARSE_WORDS = {"ok", "clean", "all_parsed", "success", "succeeded", "complete", "completed"}
INCREMENTAL_CLAIM_LABELS = {
    "newly_present_in_local_snapshot", "changed_in_local_state",
    "absent_from_snapshot", "added", "modified", "removed", "new_in_window",
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def norm_key(k: str) -> str:
    return re.sub(r"[\s\-]+", "_", str(k).strip().lower())


def strip_unbalanced_trailing(text: str) -> str:
    s = text.strip()
    while s:
        last = s[-1]
        if last in ".,;:'\"`>":
            s = s[:-1]
            continue
        if last == ")" and s.count(")") > s.count("("):
            s = s[:-1]
            continue
        if last == "]" and s.count("]") > s.count("["):
            s = s[:-1]
            continue
        if last == "}" and s.count("}") > s.count("{"):
            s = s[:-1]
            continue
        break
    return s


def normalize_doi_str(raw: str) -> str | None:
    s = raw.strip().strip("<>\"'`")
    s = DOI_PREFIX_RE.sub("", s).strip()
    s = strip_unbalanced_trailing(s).lower()
    return s if DOI_VALID_RE.match(s) else None


def normalize_arxiv_base(raw: str) -> str | None:
    s = raw.strip()
    s = re.sub(r"^(?:https?://arxiv\.org/(?:abs|pdf)/|arxiv\s*[:#]?\s*)", "", s, flags=re.IGNORECASE).strip()
    s = re.sub(r"\.pdf$", "", s, flags=re.IGNORECASE)
    s = strip_unbalanced_trailing(s)
    m = re.fullmatch(r"(\d{4}\.\d{4,5}|[a-z-]+(?:\.[A-Z]{2})?/\d{7})(?:v\d+)?", s, flags=re.IGNORECASE)
    return m.group(1).lower() if m else None


def is_json_type(val: Any, expected_type: str) -> bool:
    t = expected_type.lower().strip()
    if t in {"any", "unknown"}:
        return True
    if t == "null":
        return val is None
    if t in {"string", "str"}:
        return isinstance(val, str)
    if t in {"boolean", "bool"}:
        return isinstance(val, bool)
    if t in {"integer", "int"}:
        return isinstance(val, int) and not isinstance(val, bool)
    if t in {"number", "float"}:
        return isinstance(val, (int, float)) and not isinstance(val, bool)
    if t in {"array", "list"}:
        return isinstance(val, list)
    if t in {"object", "dict", "mapping"}:
        return isinstance(val, dict)
    return True


def has_non_empty_value(val: Any) -> bool:
    if val is None:
        return False
    if isinstance(val, str):
        return bool(val.strip())
    if isinstance(val, (list, dict)):
        return len(val) > 0
    return True


# ---------------------------------------------------------------------------
# Auditor Engine
# ---------------------------------------------------------------------------

class ResultAuditor:
    def __init__(self, digest: dict[str, Any], result: Any, strict: bool = False) -> None:
        self.digest = digest
        self.result = result
        self.strict = strict
        self.errors: list[dict[str, Any]] = []
        self.warnings: list[dict[str, Any]] = []
        self.stats: dict[str, Any] = {
            "contract_kind": None,
            "checked_candidates": 0,
            "checked_edges": 0,
            "checked_deltas": 0,
            "dois_checked": 0,
            "paths_checked": 0,
        }

        uni = digest.get("input_identifier_universe") or {}
        self.allowed_dois = set(uni.get("dois_normalized") or [])
        self.allowed_pmids = set(uni.get("pmids") or [])
        self.allowed_pmcids = set(uni.get("pmcids") or [])
        self.allowed_arxiv_bases = set(uni.get("arxiv_base") or [])
        self.allowed_rel_paths = set(uni.get("input_rel_paths") or [])
        self.allowed_rel_paths_lower = {p.lower(): p for p in self.allowed_rel_paths}

        # Check whether ANY input record actually contains retraction/withdrawal evidence
        self.packet_has_retraction_evidence = False
        for rec in (digest.get("records_and_identity") or {}).get("records", []):
            for sig in rec.get("status_signals", []):
                if any(tok in json.dumps(sig, ensure_ascii=False).lower() for tok in ("retract", "withdraw")):
                    self.packet_has_retraction_evidence = True
                    break
        for rel in (digest.get("records_and_identity") or {}).get("explicit_relation_links", []):
            if "retract" in str(rel.get("relation_type", "")).lower():
                self.packet_has_retraction_evidence = True

    def add_error(self, code: str, path: str, message: str) -> None:
        self.errors.append({"severity": "error", "code": code, "path": path, "message": message})

    def add_warning(self, code: str, path: str, message: str) -> None:
        self.warnings.append({"severity": "warning", "code": code, "path": path, "message": message})

    def run(self) -> dict[str, Any]:
        if not isinstance(self.result, dict):
            self.add_error("RESULT_NOT_OBJECT", "$", f"Expected result.json root to be a JSON object, got {type(self.result).__name__}.")
            return self._build_report()

        self._check_case_id()
        self._check_output_contract()
        self._check_placeholders(self.result, "$")
        self._check_status_separation_and_honesty()
        self._check_source_doc_fabrication()
        self._check_identifier_and_path_grounding(self.result, "$", in_disclaimer=False)
        self._check_overclaims(self.result, "$", in_disclaimer=False)
        self._check_locators(self.result, "$")
        self._check_fuzzy_merge_hygiene(self.result, "$")
        self._check_date_conflation()

        return self._build_report()

    # 1. Exact case_id
    def _check_case_id(self) -> None:
        expected = (self.digest.get("case") or {}).get("case_id")
        if expected is None:
            return
        actual = self.result.get("case_id")
        if actual is None:
            # Check if contract uses `id` instead of `case_id`
            contract = (self.digest.get("case") or {}).get("output_contract")
            if isinstance(contract, dict) and "id" in contract and "case_id" not in contract:
                actual = self.result.get("id")
        if actual is None:
            self.add_error("CASE_ID_MISSING", "$.case_id", f"Missing exact case_id (expected {expected!r}).")
        elif actual != expected:
            self.add_error("CASE_ID_MISMATCH", "$.case_id", f"case_id mismatch: expected {expected!r}, got {actual!r}.")

    # 2. Complete output_contract validation
    def _check_output_contract(self) -> None:
        case = self.digest.get("case") or {}
        contract = case.get("output_contract")
        analysis = case.get("output_contract_analysis") or {}
        kind = analysis.get("kind", "absent")
        self.stats["contract_kind"] = kind

        if contract is None:
            self.add_warning("CONTRACT_ABSENT_IN_DIGEST", "$.output_contract", "No output_contract found in digest; skipped contract schema validation.")
            return

        if kind == "json_schema" and isinstance(contract, dict):
            self._validate_json_schema(self.result, contract, "$")
        elif kind == "field_list" and isinstance(contract, list):
            self._validate_field_list_contract(self.result, contract, "$")
        elif kind == "dict_template" and isinstance(contract, dict):
            self._validate_dict_template_contract(self.result, contract, "$")

    def _validate_json_schema(self, val: Any, schema: dict[str, Any], path: str) -> None:
        if "type" in schema:
            st = schema["type"]
            allowed_types = st if isinstance(st, list) else [st]
            if not any(is_json_type(val, t) for t in allowed_types):
                self.add_error(
                    "CONTRACT_TYPE_MISMATCH",
                    path,
                    f"Expected type {allowed_types}, got {type(val).__name__}.",
                )
                return

        if "enum" in schema and isinstance(schema["enum"], list):
            if val not in schema["enum"]:
                self.add_error(
                    "CONTRACT_ENUM_VIOLATION",
                    path,
                    f"Value {val!r} is not in contract enum {schema['enum']!r}.",
                )

        if isinstance(val, dict):
            req = schema.get("required") or []
            props = schema.get("properties") if isinstance(schema.get("properties"), dict) else {}
            for rk in req:
                if rk not in val:
                    self.add_error("CONTRACT_MISSING_REQUIRED_FIELD", f"{path}.{rk}", f"Missing required contract field {rk!r}.")
            if schema.get("additionalProperties") is False and props:
                for ak in val.keys():
                    if ak not in props:
                        self.add_error("CONTRACT_EXTRA_KEY", f"{path}.{ak}", f"Extra key {ak!r} forbidden by additionalProperties=false.")
            for pk, pschema in props.items():
                if pk in val and isinstance(pschema, dict):
                    self._validate_json_schema(val[pk], pschema, f"{path}.{pk}")

        elif isinstance(val, list):
            if isinstance(schema.get("minItems"), int) and len(val) < schema["minItems"]:
                self.add_error("CONTRACT_MIN_ITEMS", path, f"Array length {len(val)} < minItems {schema['minItems']}.")
            item_schema = schema.get("items")
            if isinstance(item_schema, dict):
                for idx, item in enumerate(val):
                    self._validate_json_schema(item, item_schema, f"{path}[{idx}]")

    def _validate_field_list_contract(self, obj: dict[str, Any], contract: list[Any], path: str) -> None:
        for item in contract:
            if isinstance(item, str):
                if item not in obj:
                    self.add_error("CONTRACT_MISSING_REQUIRED_FIELD", f"{path}.{item}", f"Missing required contract field {item!r}.")
            elif isinstance(item, dict):
                name = item.get("name") or item.get("field") or item.get("key")
                if not name:
                    continue
                name_s = str(name)
                required = item.get("required", True)
                if name_s not in obj:
                    if required:
                        self.add_error("CONTRACT_MISSING_REQUIRED_FIELD", f"{path}.{name_s}", f"Missing required contract field {name_s!r}.")
                    continue
                val = obj[name_s]
                if "type" in item:
                    tlist = item["type"] if isinstance(item["type"], list) else [item["type"]]
                    if not (val is None and item.get("nullable")) and not any(is_json_type(val, str(t)) for t in tlist):
                        self.add_error("CONTRACT_TYPE_MISMATCH", f"{path}.{name_s}", f"Field {name_s!r} expected type {tlist}, got {type(val).__name__}.")
                if isinstance(item.get("enum"), list) and val not in item["enum"]:
                    self.add_error("CONTRACT_ENUM_VIOLATION", f"{path}.{name_s}", f"Field {name_s!r} value {val!r} not in enum {item['enum']!r}.")

    def _validate_dict_template_contract(self, obj: dict[str, Any], contract: dict[str, Any], path: str) -> None:
        # Support {"required_fields": [...], "fields": {...}, "additional_properties": false}
        if isinstance(contract.get("fields"), dict):
            fields_map = contract["fields"]
            req_list = contract.get("required_fields") if isinstance(contract.get("required_fields"), list) else list(fields_map.keys())
            for rk in req_list:
                if rk not in obj:
                    self.add_error("CONTRACT_MISSING_REQUIRED_FIELD", f"{path}.{rk}", f"Missing required contract field {rk!r}.")
            if contract.get("additional_properties") is False or contract.get("additionalProperties") is False:
                for ak in obj.keys():
                    if ak not in fields_map:
                        self.add_error("CONTRACT_EXTRA_KEY", f"{path}.{ak}", f"Extra key {ak!r} forbidden by contract.")
            for fk, spec in fields_map.items():
                if fk in obj:
                    self._check_template_spec(obj[fk], spec, f"{path}.{fk}")
            return

        if isinstance(contract.get("required_fields"), list):
            for rk in contract["required_fields"]:
                if rk not in obj:
                    self.add_error("CONTRACT_MISSING_REQUIRED_FIELD", f"{path}.{rk}", f"Missing required contract field {rk!r}.")
            return

        # Plain key -> spec template dict
        for k, spec in contract.items():
            if k in {"additional_properties", "additionalProperties", "description", "version", "output_path", "path"} and not isinstance(spec, dict):
                continue
            if k not in obj:
                # Optional marker check
                if isinstance(spec, dict) and spec.get("required") is False:
                    continue
                if isinstance(spec, str) and "optional" in spec.lower():
                    continue
                self.add_error("CONTRACT_MISSING_REQUIRED_FIELD", f"{path}.{k}", f"Missing contract key {k!r}.")
                continue
            self._check_template_spec(obj[k], spec, f"{path}.{k}")

        if contract.get("additional_properties") is False or contract.get("additionalProperties") is False:
            allowed = set(contract.keys()) - {"additional_properties", "additionalProperties"}
            for ak in obj.keys():
                if ak not in allowed:
                    self.add_error("CONTRACT_EXTRA_KEY", f"{path}.{ak}", f"Extra key {ak!r} forbidden by contract.")

    def _check_template_spec(self, val: Any, spec: Any, path: str) -> None:
        if isinstance(spec, str):
            low = spec.strip().lower()
            if val is None and ("null" in low or "optional" in low):
                return
            for tok in ("string", "str", "array", "list", "object", "dict", "boolean", "bool", "integer", "int", "number", "float"):
                if low == tok:
                    if not is_json_type(val, tok):
                        self.add_error("CONTRACT_TYPE_MISMATCH", path, f"Expected {tok}, got {type(val).__name__}.")
                    return
        elif isinstance(spec, list):
            if not isinstance(val, list):
                self.add_error("CONTRACT_TYPE_MISMATCH", path, f"Expected list per contract template, got {type(val).__name__}.")
        elif isinstance(spec, dict):
            # Field descriptor dict vs nested object template
            if "type" in spec or "enum" in spec or "required" in spec:
                if "type" in spec:
                    tlist = spec["type"] if isinstance(spec["type"], list) else [spec["type"]]
                    if not (val is None and spec.get("nullable")) and not any(is_json_type(val, str(t)) for t in tlist):
                        self.add_error("CONTRACT_TYPE_MISMATCH", path, f"Expected type {tlist}, got {type(val).__name__}.")
                if isinstance(spec.get("enum"), list) and val not in spec["enum"]:
                    self.add_error("CONTRACT_ENUM_VIOLATION", path, f"Value {val!r} not in enum {spec['enum']!r}.")
                if isinstance(val, dict) and isinstance(spec.get("properties"), dict):
                    self._validate_json_schema(val, spec, path)
            else:
                if not isinstance(val, dict):
                    self.add_error("CONTRACT_TYPE_MISMATCH", path, f"Expected nested object per contract template, got {type(val).__name__}.")
                else:
                    self._validate_dict_template_contract(val, spec, path)

    # 3. Placeholder leaks
    def _check_placeholders(self, node: Any, path: str) -> None:
        if isinstance(node, dict):
            for k, v in node.items():
                self._check_placeholders(v, f"{path}.{k}")
        elif isinstance(node, list):
            for idx, item in enumerate(node):
                self._check_placeholders(item, f"{path}[{idx}]")
        elif isinstance(node, str):
            for pname, pat in PLACEHOLDER_PATTERNS:
                m = pat.search(node)
                if m:
                    self.add_error(
                        "PLACEHOLDER_LEAK",
                        path,
                        f"Placeholder pattern ({pname}) leaked into output: {m.group(0)!r}",
                    )
                    break

    # 4. Distinct parse_status vs case_status & honest degradation
    def _check_status_separation_and_honesty(self) -> None:
        parse_issues = (self.digest.get("inventory_summary") or {}).get("parse_error_or_partial_count", 0)
        reconcile = self.digest.get("source_document_reconciliation") or {}
        missing_gap = reconcile.get("missing_gap", 0)
        unreadable_docs = reconcile.get("unreadable_or_needs_tool_count", 0)
        local_diff = self.digest.get("local_import_state_diff") or {}
        local_comp_status = local_diff.get("comparison_status", "no_local_state_supplied")

        # Locate parse_status and case_status (top-level or under status/run_status)
        status_block = self.result.get("status") if isinstance(self.result.get("status"), dict) else {}
        parse_status = self.result.get("parse_status") or status_block.get("parse_status") or self.result.get("intake_status")
        case_status = (
            self.result.get("case_status")
            or status_block.get("case_status")
            or (self.result.get("status") if isinstance(self.result.get("status"), str) else None)
            or self.result.get("run_status")
        )

        # Check explicit separation (respecting closed contracts where parse_status is disallowed)
        contract_analysis = (self.digest.get("case") or {}).get("output_contract_analysis") or {}
        contract_allows_extra = contract_analysis.get("additional_properties_allowed")
        contract_allowed_fields = set(contract_analysis.get("allowed_fields") or [])
        parse_status_allowed = (contract_allows_extra is not False) or ("parse_status" in contract_allowed_fields)

        if parse_status is None and case_status is not None and parse_issues > 0 and parse_status_allowed:
            self.add_error(
                "MISSING_PARSE_STATUS_WITH_PARSE_ERRORS",
                "$.parse_status",
                f"Digest recorded {parse_issues} parse/readability issue(s), but result does not report a distinct `parse_status`.",
            )
        elif parse_status is None and case_status is not None and parse_status_allowed:
            self.add_warning(
                "PARSE_STATUS_NOT_SEPARATED",
                "$.parse_status",
                "Consider recording `parse_status` separately from `case_status` so input readability and case completion stay distinct.",
            )

        if parse_status is not None and parse_issues > 0:
            ps_low = str(parse_status).strip().lower()
            if ps_low in CLEAN_PARSE_WORDS:
                self.add_error(
                    "PARSE_STATUS_CONTRADICTS_DIGEST",
                    "$.parse_status",
                    f"`parse_status` claims {parse_status!r}, but digest recorded {parse_issues} parse/readability issue(s).",
                )

        if parse_status is not None and case_status is not None:
            ps_low = str(parse_status).strip().lower()
            cs_low = str(case_status).strip().lower()
            # If parse succeeded cleanly but case has missing docs / baseline_indeterminate, they should NOT both collapse to "complete" silently
            if ps_low == cs_low and cs_low in COMPLETE_STATUS_WORDS and (missing_gap > 0 or unreadable_docs > 0):
                self.add_error(
                    "STATUS_CONFLATION_HIDES_GAPS",
                    "$.case_status",
                    f"Both `parse_status` and `case_status` are {case_status!r} despite missing_gap={missing_gap}, unreadable_docs={unreadable_docs}.",
                )
            if cs_low in {"parse_error", "json_parse_error", "xml_parse_error"}:
                self.add_warning(
                    "CASE_STATUS_USES_PARSER_TOKEN",
                    "$.case_status",
                    f"`case_status` ({case_status!r}) looks like a parser-level token; keep `parse_status` distinct from `case_status`.",
                )

        # If gaps exist, verify result surfaces limitations/uncertainties/gaps rather than claiming clean completion
        if (parse_issues > 0 or unreadable_docs > 0 or missing_gap > 0) and case_status is not None:
            if str(case_status).strip().lower() in COMPLETE_STATUS_WORDS:
                has_gap_note = any(
                    has_non_empty_value(self.result.get(k))
                    for k in ("limitations", "uncertainties", "gaps", "missing_items", "warnings", "parse_errors", "coverage_gaps", "status_notes")
                )
                if not has_gap_note:
                    self.add_error(
                        "UNREPORTED_PARSE_OR_COVERAGE_GAP",
                        "$.case_status",
                        f"`case_status` claims {case_status!r} with no documented limitations/gaps despite parse_issues={parse_issues}, missing_gap={missing_gap}, unreadable_docs={unreadable_docs}.",
                    )

        # Verify no fabricated incremental deltas when prior local state is absent or incompatible
        if local_comp_status in {"no_local_state_supplied", "baseline_indeterminate"}:
            self._check_no_illegal_incremental_deltas(self.result, "$", local_comp_status)

    def _check_no_illegal_incremental_deltas(self, node: Any, path: str, local_comp_status: str) -> None:
        if isinstance(node, dict):
            for k, v in node.items():
                nk = norm_key(k)
                if nk in DELTA_CONTAINER_KEYS and isinstance(v, list):
                    for idx, item in enumerate(v):
                        if isinstance(item, dict):
                            cls_val = str(item.get("classification") or item.get("change_type") or item.get("delta_type") or item.get("state") or "").strip().lower()
                            if cls_val in INCREMENTAL_CLAIM_LABELS:
                                self.add_error(
                                    "UNSUPPORTED_INCREMENTAL_DELTA",
                                    f"{path}.{k}[{idx}]",
                                    f"Result claims incremental delta {cls_val!r}, but digest local state status is {local_comp_status!r} (no compatible prior snapshot).",
                                )
                self._check_no_illegal_incremental_deltas(v, f"{path}.{k}", local_comp_status)
        elif isinstance(node, list):
            for idx, item in enumerate(node):
                self._check_no_illegal_incremental_deltas(item, f"{path}[{idx}]", local_comp_status)

    # 5. Source document anti-fabrication
    def _check_source_doc_fabrication(self) -> None:
        reconcile = self.digest.get("source_document_reconciliation") or {}
        obs_docs = reconcile.get("observed_distinct_document_count", 0)
        readable_docs = reconcile.get("readable_count", 0)

        for k in ("source_documents", "inspected_documents", "observed_source_documents"):
            val = self.result.get(k)
            if isinstance(val, list):
                active_entries = [
                    x for x in val
                    if not (
                        isinstance(x, dict)
                        and str(x.get("status") or x.get("readability") or "").lower() in {"missing", "absent", "not_supplied", "expected_slot"}
                    )
                ]
                if len(active_entries) > obs_docs:
                    self.add_error(
                        "FABRICATED_SOURCE_DOCUMENT_COUNT",
                        f"$.{k}",
                        f"Result lists {len(active_entries)} non-missing source documents, exceeding observed count {obs_docs} in /input.",
                    )
            elif isinstance(val, int) and not isinstance(val, bool) and val > obs_docs:
                self.add_error(
                    "FABRICATED_SOURCE_DOCUMENT_COUNT",
                    f"$.{k}",
                    f"Result claims {val} source documents, exceeding observed count {obs_docs} in /input.",
                )

        for k in ("inspected_document_count", "readable_document_count", "source_document_count"):
            val = self.result.get(k)
            limit = readable_docs if "readable" in k else obs_docs
            if isinstance(val, int) and not isinstance(val, bool) and val > limit:
                self.add_error(
                    "FABRICATED_SOURCE_DOCUMENT_COUNT",
                    f"$.{k}",
                    f"Result reports {k}={val}, exceeding digest count {limit}.",
                )

    # 6. Identifier & input-path grounding
    def _check_identifier_and_path_grounding(self, node: Any, path: str, in_disclaimer: bool) -> None:
        if isinstance(node, dict):
            for k, v in node.items():
                nk = norm_key(k)
                child_disc = in_disclaimer or (nk in DISCLAIMER_KEY_TOKENS)
                if not child_disc and isinstance(v, (str, int)):
                    sv = str(v).strip()
                    if nk in {"doi", "doi_raw", "doi_normalized", "cited_doi", "citing_doi", "cited_normalized_doi"} and sv:
                        dn = normalize_doi_str(sv)
                        if dn:
                            self.stats["dois_checked"] += 1
                            if dn not in self.allowed_dois:
                                self.add_error(
                                    "UNGROUNDED_OR_FABRICATED_DOI",
                                    f"{path}.{k}",
                                    f"DOI {dn!r} does not appear anywhere in /input packet.",
                                )
                    elif nk in {"pmid", "pubmed_id", "cited_pmid"} and re.fullmatch(r"\d{5,9}", re.sub(r"^pmid\s*[:#]?\s*", "", sv, flags=re.I)):
                        pm = re.sub(r"^pmid\s*[:#]?\s*", "", sv, flags=re.I)
                        if pm not in self.allowed_pmids:
                            self.add_error(
                                "UNGROUNDED_OR_FABRICATED_PMID",
                                f"{path}.{k}",
                                f"PMID {pm!r} does not appear anywhere in /input packet.",
                            )
                    elif nk in {"pmcid", "pmc_id", "cited_pmcid"} and re.fullmatch(r"PMC\d{5,10}", sv, re.I):
                        pc = sv.upper()
                        if pc not in self.allowed_pmcids:
                            self.add_error(
                                "UNGROUNDED_OR_FABRICATED_PMCID",
                                f"{path}.{k}",
                                f"PMCID {pc!r} does not appear anywhere in /input packet.",
                            )
                    elif nk in {"arxiv", "arxiv_id", "arxiv_base", "cited_arxiv", "cited_arxiv_base"} and sv:
                        ab = normalize_arxiv_base(sv)
                        if ab and ab not in self.allowed_arxiv_bases:
                            self.add_error(
                                "UNGROUNDED_OR_FABRICATED_ARXIV",
                                f"{path}.{k}",
                                f"arXiv ID {ab!r} does not appear anywhere in /input packet.",
                            )
                    elif nk in LOCATOR_KEYS and isinstance(v, str) and sv:
                        self._verify_locator_path_exists(sv, f"{path}.{k}")
                self._check_identifier_and_path_grounding(v, f"{path}.{k}", child_disc)
        elif isinstance(node, list):
            for idx, item in enumerate(node):
                if not in_disclaimer and isinstance(item, str):
                    # Check if parent path is a locator list
                    parent_key = norm_key(path.rsplit(".", 1)[-1]) if "." in path else ""
                    if parent_key in LOCATOR_KEYS:
                        self._verify_locator_path_exists(item, f"{path}[{idx}]")
                self._check_identifier_and_path_grounding(item, f"{path}[{idx}]", in_disclaimer)
        elif isinstance(node, str) and not in_disclaimer:
            # Free-text DOI grounding check
            for m in DOI_TEXT_RE.finditer(node):
                dn = normalize_doi_str(m.group(0))
                if dn:
                    self.stats["dois_checked"] += 1
                    if dn not in self.allowed_dois:
                        self.add_error(
                            "UNGROUNDED_OR_FABRICATED_DOI",
                            path,
                            f"DOI {dn!r} mentioned in string does not appear anywhere in /input packet.",
                        )

    def _verify_locator_path_exists(self, loc_str: str, path: str) -> None:
        if not self.allowed_rel_paths:
            return
        # Extract candidate file path before `#` or `:line`
        base = loc_str.strip().split("#", 1)[0].strip()
        if base.startswith("/input/"):
            rel = base[len("/input/"):]
        elif base.startswith("input/"):
            rel = base[len("input/"):]
        elif re.match(r"^[A-Za-z0-9_.\-/]+\.[A-Za-z0-9]{1,8}$", base):
            rel = base
        else:
            return
        rel = rel.lstrip("./")
        if rel.startswith("/app/"):
            return
        self.stats["paths_checked"] += 1
        if rel not in self.allowed_rel_paths and rel.lower() not in self.allowed_rel_paths_lower:
            self.add_error(
                "UNGROUNDED_LOCATOR_PATH",
                path,
                f"Locator references non-existent /input file {rel!r} (not in packet inventory).",
            )

    # 7. Anti-overclaim checks
    def _check_overclaims(self, node: Any, path: str, in_disclaimer: bool) -> None:
        if isinstance(node, dict):
            for k, v in node.items():
                nk = norm_key(k)
                child_disc = in_disclaimer or (nk in DISCLAIMER_KEY_TOKENS)
                if not child_disc:
                    if nk in FORBIDDEN_RANKING_KEYS and has_non_empty_value(v):
                        self.add_error(
                            "FORBIDDEN_CITATION_RANKING_KEY",
                            f"{path}.{k}",
                            f"Forbidden citation-count/graph-degree ranking key {k!r} present in output.",
                        )
                    if nk in {"classification", "change_type", "delta_type", "novelty_status", "delta_label"} and isinstance(v, str):
                        vl = norm_key(v)
                        if vl in FORBIDDEN_DELTA_LABELS:
                            self.add_error(
                                "OVERCLAIMED_DELTA_LABEL",
                                f"{path}.{k}",
                                f"Overclaimed delta classification {v!r}; use organizer-local vocabulary (`newly_present_in_local_snapshot`, `changed_in_local_state`, `unchanged`, `absent_from_snapshot`, `baseline_indeterminate`).",
                            )
                        if vl in {"retracted", "withdrawn", "deleted"} and not self.packet_has_retraction_evidence:
                            self.add_error(
                                "UNSUPPORTED_RETRACTION_OR_DELETION_CLAIM",
                                f"{path}.{k}",
                                f"Status {v!r} asserted with zero retraction/withdrawal evidence in supplied packet.",
                            )
                self._check_overclaims(v, f"{path}.{k}", child_disc)
        elif isinstance(node, list):
            for idx, item in enumerate(node):
                self._check_overclaims(item, f"{path}[{idx}]", in_disclaimer)
        elif isinstance(node, str) and not in_disclaimer:
            for code, desc, pat in OVERCLAIM_PATTERNS:
                for m in pat.finditer(node):
                    prefix = node[max(0, m.start() - 50):m.start()]
                    if NEGATION_BEFORE_RE.search(prefix):
                        continue
                    self.add_error(
                        f"OVERCLAIM_{code.upper()}",
                        path,
                        f"{desc}: matched {m.group(0)!r}.",
                    )
                    break

    # 8. Source-locator completeness on candidates, edges, deltas
    def _check_locators(self, node: Any, path: str) -> None:
        if isinstance(node, dict):
            for k, v in node.items():
                nk = norm_key(k)
                if isinstance(v, list):
                    role = None
                    if nk in CANDIDATE_CONTAINER_KEYS:
                        role = "candidate"
                    elif nk in EDGE_CONTAINER_KEYS:
                        role = "edge"
                    elif nk in DELTA_CONTAINER_KEYS:
                        role = "delta"
                    if role:
                        for idx, item in enumerate(v):
                            if isinstance(item, dict):
                                if role == "candidate":
                                    self.stats["checked_candidates"] += 1
                                elif role == "edge":
                                    self.stats["checked_edges"] += 1
                                elif role == "delta":
                                    self.stats["checked_deltas"] += 1
                                if not self._item_has_locator(item):
                                    # Allow explicit missing-document placeholder slot only if marked missing + reason
                                    st = str(item.get("status") or "").lower()
                                    if st in {"missing", "not_supplied", "not_attempted"} and item.get("reason"):
                                        continue
                                    self.add_error(
                                        "MISSING_SOURCE_LOCATOR",
                                        f"{path}.{k}[{idx}]",
                                        f"{role.capitalize()} entry is missing a non-empty source locator / provenance anchor.",
                                    )
                self._check_locators(v, f"{path}.{k}")
        elif isinstance(node, list):
            for idx, item in enumerate(node):
                self._check_locators(item, f"{path}[{idx}]")

    @staticmethod
    def _item_has_locator(item: dict[str, Any]) -> bool:
        for k, v in item.items():
            if norm_key(k) in LOCATOR_KEYS and has_non_empty_value(v):
                return True
        # Also allow nested provenance/evidence dict containing a locator
        for subk in ("provenance", "evidence", "source", "metadata", "before", "after"):
            sv = item.get(subk)
            if isinstance(sv, dict):
                for sk, sval in sv.items():
                    if norm_key(sk) in LOCATOR_KEYS and has_non_empty_value(sval):
                        return True
        return False

    # 9. Anti-fuzzy-merge check
    def _check_fuzzy_merge_hygiene(self, node: Any, path: str) -> None:
        if isinstance(node, dict):
            basis = str(node.get("merge_basis") or node.get("match_basis") or node.get("resolution") or "").lower()
            auto_merged = node.get("auto_merged")
            if auto_merged is True and any(tok in basis for tok in ("title", "fuzzy", "heuristic", "resemblance", "author")):
                self.add_error(
                    "SILENT_FUZZY_MERGE_VIOLATION",
                    path,
                    f"Auto-merge forbidden for heuristic/title-only match ({basis!r}); must remain `manual_review`.",
                )
            for k, v in node.items():
                self._check_fuzzy_merge_hygiene(v, f"{path}.{k}")
        elif isinstance(node, list):
            for idx, item in enumerate(node):
                self._check_fuzzy_merge_hygiene(item, f"{path}[{idx}]")

    # 10. Publication-date vs import-timestamp conflation check
    def _check_date_conflation(self) -> None:
        # Build DOI -> known import-only dates from both records and local state deltas
        doi_import_only: dict[str, set[str]] = {}
        date_sources: list[dict[str, Any]] = list((self.digest.get("records_and_identity") or {}).get("records", []))
        primary_tr = (self.digest.get("local_import_state_diff") or {}).get("primary_transition")
        if isinstance(primary_tr, dict):
            date_sources.extend(primary_tr.get("deltas") or [])

        for rec in date_sources:
            ids = rec.get("identifiers") if isinstance(rec.get("identifiers"), dict) else {}
            dn = ids.get("doi_normalized")
            if not dn:
                continue
            pubs = {d["iso"][:10] for d in rec.get("publication_dates", []) if isinstance(d, dict) and d.get("iso")}
            locs = {d["iso"][:10] for d in rec.get("local_or_indexing_timestamps", []) if isinstance(d, dict) and d.get("iso")}
            only_loc = locs - pubs
            if pubs and only_loc:
                doi_import_only.setdefault(dn, set()).update(only_loc)

        if not doi_import_only:
            return

        def walk(node: Any, path: str) -> None:
            if isinstance(node, dict):
                ids_sub = node.get("identifiers") if isinstance(node.get("identifiers"), dict) else {}
                raw_doi = (
                    node.get("doi")
                    or node.get("doi_normalized")
                    or ids_sub.get("doi_normalized")
                    or ids_sub.get("doi")
                )
                dn = normalize_doi_str(str(raw_doi)) if isinstance(raw_doi, str) else None
                if dn and dn in doi_import_only:
                    for pk in ("publication_date", "pub_date", "published_date"):
                        pv = node.get(pk)
                        if isinstance(pv, str) and len(pv) >= 10 and pv[:10] in doi_import_only[dn]:
                            self.add_error(
                                "PUBLICATION_VS_IMPORT_DATE_CONFLATION",
                                f"{path}.{pk}",
                                f"Field `{pk}` uses local/indexing timestamp {pv[:10]!r} for DOI {dn!r} instead of publication date.",
                            )
                for k, v in node.items():
                    walk(v, f"{path}.{k}")
            elif isinstance(node, list):
                for idx, item in enumerate(node):
                    walk(item, f"{path}[{idx}]")

        walk(self.result, "$")

    def _build_report(self) -> dict[str, Any]:
        ok = (len(self.errors) == 0) and (not self.strict or len(self.warnings) == 0)
        return {
            "ok": ok,
            "strict": self.strict,
            "error_count": len(self.errors),
            "warning_count": len(self.warnings),
            "stats": self.stats,
            "errors": self.errors,
            "warnings": self.warnings,
        }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Audit tracking result.json against tracking_digest.json."
    )
    parser.add_argument("--digest", required=True, help="Path to tracking_digest.json")
    parser.add_argument("--result", required=True, help="Path to output result.json")
    parser.add_argument("--strict", action="store_true", help="Treat warnings as failures")
    parser.add_argument("--report", default="", help="Optional path to write JSON audit report")
    args = parser.parse_args(argv)

    digest_path = Path(args.digest)
    result_path = Path(args.result)

    errors: list[dict[str, Any]] = []
    digest_obj: Any = None
    result_obj: Any = None

    if not digest_path.is_file():
        errors.append({"severity": "error", "code": "DIGEST_NOT_FOUND", "path": str(digest_path), "message": "Digest file not found."})
    else:
        try:
            digest_obj = json.loads(digest_path.read_text(encoding="utf-8"))
        except Exception as exc:
            errors.append({"severity": "error", "code": "DIGEST_INVALID_JSON", "path": str(digest_path), "message": str(exc)})

    if not result_path.is_file():
        errors.append({"severity": "error", "code": "RESULT_NOT_FOUND", "path": str(result_path), "message": "Result file not found."})
    else:
        try:
            result_obj = json.loads(result_path.read_text(encoding="utf-8"))
        except Exception as exc:
            errors.append({"severity": "error", "code": "RESULT_INVALID_JSON", "path": str(result_path), "message": str(exc)})

    if errors:
        report = {
            "ok": False,
            "strict": args.strict,
            "error_count": len(errors),
            "warning_count": 0,
            "stats": {},
            "errors": errors,
            "warnings": [],
        }
    else:
        auditor = ResultAuditor(digest=digest_obj, result=result_obj, strict=args.strict)
        report = auditor.run()

    rendered = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.report:
        rp = Path(args.report)
        rp.parent.mkdir(parents=True, exist_ok=True)
        rp.write_text(rendered, encoding="utf-8")
    print(rendered, end="")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
