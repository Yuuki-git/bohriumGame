#!/usr/bin/env python3
"""Stage 5: Pure-Python multi-format Nanopublication exporter & Harbor result.json packer (V2).

Exports:
- nanopubs.trig      (W3C RDF TriG 1.1 with 4 named graphs + CiTO/PAV/PROV/NPX; ZERO rdflib needed!)
- nanopubs.jsonld    (W3C JSON-LD 1.1 with full @context and 4 named @graph blocks)
- nanopubs.jsonl     (Line-delimited JSON records)
- nanopubs_table.csv (Flat UTF-8-BOM spreadsheet table)
- nanopubs_report.md (Human-reviewable traceability & verification report)
- audit_report.json  (Deterministic 7-dimension audit report)
- result.json        (Harbor contract-compliant result with zero null contract fields & anti-bloat)
- Plus automatic mirroring of any explicit output filenames requested in case.json or task.md!
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import re
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

sys.dont_write_bytecode = True

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common import (  # noqa: E402
    GENERATOR_NAME,
    GENERATOR_VERSION,
    NOT_REPORTED,
    SCHEMA_VERSION,
    compute_nanopub_id,
    discover_requested_output_filenames,
    ensure_dir,
    extract_doi_uri,
    find_contract_placeholder_leaks,
    preserve_output_contract,
    read_json,
    read_text,
    utc_now_iso,
    write_json_atomic,
    write_text_atomic,
)

TRIG_PREFIXES = """@prefix np: <http://www.nanopub.org/nschema#> .
@prefix npx: <http://purl.org/nanopub/x/> .
@prefix prov: <http://www.w3.org/ns/prov#> .
@prefix pav: <http://purl.org/pav/> .
@prefix cito: <http://purl.org/spar/cito/> .
@prefix dcterms: <http://purl.org/dc/terms/> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .
@prefix sci: <https://w3id.org/np/vocab/science/> .
"""

_CC_BY_40_IRI = "https://creativecommons.org/licenses/by/4.0/"


class ExportGateError(RuntimeError):
    """Raised when strict audit or output_contract integrity gate fails."""

    def __init__(self, message: str, result: Optional[Dict[str, Any]] = None) -> None:
        super().__init__(message)
        self.result = result


def build_document_structure(source_index: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Build compact top-level document_structure summary from source_index.json (zero raw-text bloat)."""
    docs_out: List[Dict[str, Any]] = []
    for doc in source_index.get("documents", []):
        prov = doc.get("provenance") or {}
        ext = doc.get("extraction") or {}
        paras = doc.get("paragraphs") or []
        para_by_id = {p["paragraph_id"]: p for p in paras if isinstance(p, dict) and p.get("paragraph_id")}

        sections_out: List[Dict[str, Any]] = []
        for sec in doc.get("sections") or []:
            pids = sec.get("paragraph_ids") or []
            sec_pages = [
                para_by_id[pid]["page"]
                for pid in pids
                if pid in para_by_id and isinstance(para_by_id[pid].get("page"), int) and not isinstance(para_by_id[pid].get("page"), bool)
            ]
            sections_out.append(
                {
                    "section_id": str(sec.get("section_id") or ""),
                    "section_title": str(sec.get("section_title") or ""),
                    "start_page": min(sec_pages) if sec_pages else None,
                    "end_page": max(sec_pages) if sec_pages else None,
                    "paragraph_count": len(pids),
                    "is_reference_section": bool(sec.get("is_reference_section", False)),
                }
            )

        figures = sorted({str(f) for p in paras for f in (p.get("figures_referenced") or []) if f})
        tables = sorted({str(t) for p in paras for t in (p.get("tables_referenced") or []) if t})
        equations = sorted({str(eq) for p in paras for eq in (p.get("equations_referenced") or []) if eq})
        citation_marker_count = sum(len(p.get("citation_markers") or []) for p in paras)
        has_references_section = any(s["is_reference_section"] for s in sections_out)

        docs_out.append(
            {
                "doc_id": doc["doc_id"],
                "source_locator": doc["source_locator"],
                "title": prov.get("title", NOT_REPORTED),
                "authors": prov.get("authors", NOT_REPORTED),
                "year": prov.get("year", NOT_REPORTED),
                "identifier": prov.get("identifier", NOT_REPORTED),
                "page_count": ext.get("page_count"),
                "paragraph_count": len(paras),
                "sections": sections_out,
                "figures": figures,
                "tables": tables,
                "equations": equations,
                "citation_marker_count": citation_marker_count,
                "has_references_section": has_references_section,
            }
        )
    return docs_out


def build_verification_ledger(
    audit_report: Dict[str, Any],
    contract_leaks: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Build the 8-item verification ledger (7 audit dimensions + output_contract_integrity)."""
    dim_scores = audit_report.get("dimension_scores") or {}
    dim_order = [
        "atomicity",
        "predicate_direction",
        "evidence_grounding",
        "evidence_discipline",
        "provenance",
        "deduplication",
        "serialization",
    ]
    checks: Dict[str, Dict[str, Any]] = {}
    any_fail = False
    for dim in dim_order:
        sc = dim_scores.get(dim) or {}
        ec = int(sc.get("errors", 0))
        wc = int(sc.get("warnings", 0))
        st = "fail" if ec > 0 else "pass"
        if st == "fail":
            any_fail = True
        checks[dim] = {
            "status": st,
            "errors": ec,
            "warnings": wc,
            "details": f"{ec} error(s), {wc} warning(s)",
        }

    leak_count = len(contract_leaks)
    leaked_fields = [lk["field"] for lk in contract_leaks]
    oci_status = "fail" if leak_count > 0 else "pass"
    if oci_status == "fail":
        any_fail = True
    checks["output_contract_integrity"] = {
        "status": oci_status,
        "errors": leak_count,
        "warnings": 0,
        "leaked_fields": leaked_fields,
        "details": (
            "All required output_contract fields populated without placeholder leaks."
            if leak_count == 0
            else f"{leak_count} output_contract field(s) missing or holding placeholder values: {', '.join(leaked_fields)}."
        ),
    }

    overall_status = "fail" if (any_fail or not audit_report.get("passed", False)) else "pass"
    return {
        "status": overall_status,
        "total_checks": len(checks),
        "passed_checks": sum(1 for c in checks.values() if c["status"] == "pass"),
        "failed_checks": sum(1 for c in checks.values() if c["status"] == "fail"),
        "checks": checks,
    }


def turtle_escape(value: Any) -> str:
    """Safely escape any string for Turtle/TriG double-quoted literals."""
    s = str(value if value is not None else "")
    s = s.replace("\\", "\\\\")
    s = s.replace('"', '\\"')
    s = s.replace("\r", "\\r")
    s = s.replace("\n", "\\n")
    s = s.replace("\t", "\\t")
    s = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", " ", s)
    return f'"{s}"'


def _safe_uri_fragment(raw: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_\-]", "_", str(raw).strip())
    return cleaned or "unknown"


def _license_rdf_object(lic: Any) -> str:
    s = str(lic or "").strip()
    if s.upper().replace(" ", "-") in ("CC-BY-4.0", "CC-BY-4", _CC_BY_40_IRI.upper()):
        return f"<{_CC_BY_40_IRI}>"
    return turtle_escape(s or NOT_REPORTED)


def enrich_nanopublications(
    draft: Dict[str, Any],
    provenance_registry: Optional[Dict[str, Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """Assign deterministic Trusty-style SHA-256 nanopub_id, content_sha256, and pubinfo."""
    registry = provenance_registry or draft.get("provenance_registry") or {}
    now = utc_now_iso()
    enriched: List[Dict[str, Any]] = []

    for idx, raw_np in enumerate(draft.get("nanopublications", []), start=1):
        np_obj = json.loads(json.dumps(raw_np))  # deep copy
        assertion = np_obj.get("assertion") or {}
        evidence = np_obj.get("evidence") or {}
        prov = np_obj.get("provenance") or {}

        # Backfill provenance from registry if omitted on the item
        doc_id = prov.get("doc_id") or evidence.get("doc_id") or ""
        if doc_id and doc_id in registry:
            merged_prov = dict(registry[doc_id])
            for k, v in prov.items():
                if v not in (None, ""):
                    merged_prov[k] = v
            prov = merged_prov
            np_obj["provenance"] = prov

        if not np_obj.get("assertion_id"):
            np_obj["assertion_id"] = f"A{idx:03d}"

        np_id, content_hash = compute_nanopub_id(assertion, evidence, prov)
        np_obj["nanopub_id"] = np_id
        np_obj["content_sha256"] = content_hash

        pubinfo = dict(np_obj.get("pubinfo") or {})
        pubinfo.setdefault("created_at", now)
        pubinfo.setdefault("creator", f"{GENERATOR_NAME}/{GENERATOR_VERSION}")
        pubinfo.setdefault("generator_version", GENERATOR_VERSION)
        pubinfo.setdefault("license", "CC-BY-4.0")
        if np_obj.get("merge_history"):
            pubinfo["derived_from_assertion_ids"] = list(np_obj["merge_history"])
        np_obj["pubinfo"] = pubinfo
        enriched.append(np_obj)

    return enriched


def serialize_nanopub_trig(np_obj: Dict[str, Any]) -> str:
    """Serialize one Nanopublication into standards-compliant 4-named-graph W3C RDF TriG 1.1."""
    np_id = np_obj["nanopub_id"]
    head_iri = f"<{np_id}#Head>"
    assert_iri = f"<{np_id}#assertion>"
    prov_iri = f"<{np_id}#provenance>"
    pub_iri = f"<{np_id}#pubinfo>"
    root_iri = f"<{np_id}>"

    assertion = np_obj.get("assertion") or {}
    evidence = np_obj.get("evidence") or {}
    prov = np_obj.get("provenance") or {}
    pub = np_obj.get("pubinfo") or {}

    pred_slug = _safe_uri_fragment(assertion.get("predicate", "related_to"))
    subj_node = f"<{np_id}#subject>"
    obj_node = f"<{np_id}#object>"
    stmt_node = f"<{np_id}#statement>"
    ev_node = f"<{np_id}#evidence>"
    src_node = f"<{np_id}#source>"
    doi_uri = extract_doi_uri(str(prov.get("identifier", "")))

    lines: List[str] = []

    # 1. Head Graph
    lines.append(f"{head_iri} {{")
    lines.append(f"  {root_iri} a np:Nanopublication ;")
    lines.append(f"    np:hasAssertion {assert_iri} ;")
    lines.append(f"    np:hasProvenance {prov_iri} ;")
    lines.append(f"    np:hasPublicationInfo {pub_iri} .")
    lines.append("}")
    lines.append("")

    # 2. Assertion Graph
    lines.append(f"{assert_iri} {{")
    lines.append(f"  {subj_node} rdfs:label {turtle_escape(assertion.get('subject', ''))} .")
    lines.append(f"  {obj_node} rdfs:label {turtle_escape(assertion.get('object', ''))} .")
    lines.append(f"  {subj_node} sci:{pred_slug} {obj_node} .")

    scope_val = assertion.get("conditions_and_scope", "")
    comment_parts = [f"Scope: {scope_val}"] if scope_val else []
    if assertion.get("falsifiability_note"):
        comment_parts.append(f"Falsifiability: {assertion['falsifiability_note']}")

    stmt_props = [
        f"    sci:assertionId {turtle_escape(np_obj.get('assertion_id', ''))}",
        f"    rdfs:label {turtle_escape(assertion.get('assertion_text', ''))}",
        f"    sci:hasSubject {subj_node}",
        f"    sci:hasPredicate sci:{pred_slug}",
        f"    sci:hasObject {obj_node}",
        f"    sci:polarity {turtle_escape(assertion.get('polarity', ''))}",
        f"    sci:conditionsAndScope {turtle_escape(scope_val)}",
    ]
    if comment_parts:
        stmt_props.append(f"    rdfs:comment {turtle_escape(' | '.join(comment_parts))}")
    if assertion.get("negation_or_caveat"):
        stmt_props.append(f"    sci:negationOrCaveat {turtle_escape(assertion['negation_or_caveat'])}")
    if assertion.get("falsifiability_note"):
        stmt_props.append(f"    sci:falsifiabilityNote {turtle_escape(assertion['falsifiability_note'])}")

    qvals = assertion.get("quantitative_values") or []
    for qidx, _ in enumerate(qvals, start=1):
        stmt_props.append(f"    sci:hasQuantitativeValue <{np_id}#qv{qidx}>")

    lines.append(f"  {stmt_node} a sci:AtomicAssertion ;")
    lines.append(" ;\n".join(stmt_props) + " .")

    for qidx, qv in enumerate(qvals, start=1):
        if not isinstance(qv, dict):
            continue
        q_props = [
            f"    sci:metric {turtle_escape(qv.get('metric', ''))}",
            f"    sci:value {turtle_escape(qv.get('value', ''))}",
        ]
        for k, pred_name in [
            ("unit", "sci:unit"),
            ("comparator_or_baseline", "sci:comparatorOrBaseline"),
            ("uncertainty_or_ci", "sci:uncertaintyOrCI"),
            ("p_value", "sci:pValue"),
            ("sample_size", "sci:sampleSize"),
        ]:
            if qv.get(k) not in (None, ""):
                q_props.append(f"    {pred_name} {turtle_escape(qv[k])}")
        lines.append(f"  <{np_id}#qv{qidx}> a sci:QuantitativeValue ;")
        lines.append(" ;\n".join(q_props) + " .")

    lines.append("}")
    lines.append("")

    # 3. Provenance Graph (W3C PROV + PAV + CiTO)
    lines.append(f"{prov_iri} {{")
    assert_prov_links = [
        f"    prov:wasDerivedFrom {ev_node}",
        f"    prov:hadPrimarySource {src_node}",
        f"    cito:citesAsEvidence {src_node}",
    ]
    if doi_uri:
        assert_prov_links.append(f"    prov:wasDerivedFrom <{doi_uri}>")
        assert_prov_links.append(f"    cito:citesAsEvidence <{doi_uri}>")
    lines.append(f"  {assert_iri}")
    lines.append(" ;\n".join(assert_prov_links) + " .")

    ev_props = [
        f"    sci:docId {turtle_escape(evidence.get('doc_id', ''))}",
        f"    sci:sectionId {turtle_escape(evidence.get('section_id', ''))}",
        f"    sci:paragraphId {turtle_escape(evidence.get('paragraph_id', ''))}",
        f"    sci:evidenceSpan {turtle_escape(evidence.get('evidence_span', ''))}",
        f"    sci:evidenceType {turtle_escape(evidence.get('evidence_type', ''))}",
        f"    sci:confidence {turtle_escape(evidence.get('confidence', ''))}",
        f"    sci:confidenceRationale {turtle_escape(evidence.get('confidence_rationale', ''))}",
    ]
    if evidence.get("section_title"):
        ev_props.append(f"    sci:sectionTitle {turtle_escape(evidence['section_title'])}")
    if isinstance(evidence.get("page"), int) and not isinstance(evidence.get("page"), bool):
        ev_props.append(f'    sci:page "{evidence["page"]}"^^xsd:integer')
    for s_id in evidence.get("sentence_ids") or []:
        ev_props.append(f"    sci:sentenceId {turtle_escape(s_id)}")
    for opt_k, pred_name in [
        ("figure_id", "sci:figureId"),
        ("table_id", "sci:tableId"),
        ("equation_id", "sci:equationId"),
    ]:
        if evidence.get(opt_k) not in (None, ""):
            ev_props.append(f"    {pred_name} {turtle_escape(evidence[opt_k])}")
    for cite in evidence.get("supporting_citations") or []:
        ev_props.append(f"    sci:supportingCitation {turtle_escape(cite)}")

    lines.append(f"  {ev_node} a sci:EvidenceBinding ;")
    lines.append(" ;\n".join(ev_props) + " .")

    src_props = [
        f"    sci:docId {turtle_escape(prov.get('doc_id', ''))}",
        f"    dcterms:title {turtle_escape(prov.get('title', NOT_REPORTED))}",
        f"    dcterms:identifier {turtle_escape(prov.get('identifier', NOT_REPORTED))}",
        f"    pav:version {turtle_escape(prov.get('version', NOT_REPORTED))}",
        f"    sci:sourceLocator {turtle_escape(prov.get('source_locator', NOT_REPORTED))}",
        f"    dcterms:license {_license_rdf_object(prov.get('license', NOT_REPORTED))}",
    ]
    if prov.get("source_id"):
        src_props.append(f"    sci:sourceId {turtle_escape(prov['source_id'])}")
    if prov.get("venue"):
        src_props.append(f"    sci:venue {turtle_escape(prov['venue'])}")
    if prov.get("source_sha256"):
        src_props.append(f"    sci:sourceSha256 {turtle_escape(prov['source_sha256'])}")
    year_val = prov.get("year", NOT_REPORTED)
    if isinstance(year_val, int) and not isinstance(year_val, bool):
        src_props.append(f'    dcterms:issued "{year_val}"^^xsd:gYear')
    else:
        src_props.append(f"    dcterms:issued {turtle_escape(year_val)}")

    authors_val = prov.get("authors", NOT_REPORTED)
    if isinstance(authors_val, list) and authors_val:
        for auth in authors_val:
            src_props.append(f"    pav:authoredBy {turtle_escape(auth)}")
            src_props.append(f"    dcterms:creator {turtle_escape(auth)}")
    else:
        src_props.append(f"    pav:authoredBy {turtle_escape(NOT_REPORTED)}")
        src_props.append(f"    dcterms:creator {turtle_escape(NOT_REPORTED)}")

    lines.append(f"  {src_node} a prov:Entity ;")
    lines.append(" ;\n".join(src_props) + " .")
    lines.append("}")
    lines.append("")

    # 4. PubInfo Graph (W3C Nanopub + DCTerms + PAV + NPX)
    created_at = pub.get("created_at", utc_now_iso())
    creator = pub.get("creator", f"{GENERATOR_NAME}/{GENERATOR_VERSION}")
    lines.append(f"{pub_iri} {{")
    pub_props = [
        f'    dcterms:created {turtle_escape(created_at)}^^xsd:dateTime',
        f'    pav:createdOn {turtle_escape(created_at)}^^xsd:dateTime',
        f"    pav:createdBy {turtle_escape(creator)}",
        f"    pav:authoredBy {turtle_escape(creator)}",
        f"    dcterms:license {_license_rdf_object(pub.get('license', 'CC-BY-4.0'))}",
        f"    npx:introduces {stmt_node}",
        f"    npx:hasNanopubType sci:AtomicAssertion",
        f"    sci:generatorVersion {turtle_escape(pub.get('generator_version', GENERATOR_VERSION))}",
        f"    sci:contentSha256 {turtle_escape(np_obj.get('content_sha256', ''))}",
        f"    rdfs:comment {turtle_escape('Deterministic content-addressed scientific Nanopublication.')}",
    ]
    for merged_id in np_obj.get("merge_history") or []:
        pub_props.append(f"    sci:mergedFrom {turtle_escape(merged_id)}")
    for tag in np_obj.get("tags") or []:
        pub_props.append(f"    sci:tag {turtle_escape(tag)}")

    lines.append(f"  {root_iri}")
    lines.append(" ;\n".join(pub_props) + " .")
    lines.append("}")
    return "\n".join(lines)


def serialize_collection_trig(
    nanopubs: List[Dict[str, Any]],
    case_id: str,
    header_comment: Optional[str] = None,
) -> str:
    """Serialize all Nanopublications into one complete valid W3C RDF TriG 1.1 document."""
    parts = []
    if header_comment:
        for ln in header_comment.splitlines():
            parts.append(f"# {ln}")
    parts.append(f"# Nanopublication W3C RDF TriG 1.1 Export | case_id={case_id} | count={len(nanopubs)}")
    parts.append(TRIG_PREFIXES.rstrip())
    parts.append("")
    for np_obj in nanopubs:
        parts.append(f"# --- {np_obj.get('assertion_id')} ({np_obj.get('nanopub_id')}) ---")
        parts.append(serialize_nanopub_trig(np_obj))
        parts.append("")
    return "\n".join(parts).rstrip() + "\n"


def validate_trig_syntax(trig_text: str, expected_nanopub_count: Optional[int] = None) -> List[str]:
    """Deterministic pure-Python W3C TriG syntax, escaping, IRI, and 4-graph validator."""
    errors: List[str] = []
    lines = trig_text.splitlines()

    for idx, line in enumerate(lines, start=1):
        s = line.strip()
        if s.startswith("@prefix") and not s.endswith("."):
            errors.append(f"Line {idx}: @prefix directive missing trailing period.")

    brace_depth = 0
    in_string = False
    escaped = False
    in_iri = False
    line_num = 1
    i = 0
    n = len(trig_text)

    while i < n:
        ch = trig_text[i]
        if ch == "\n":
            if in_string:
                errors.append(f"Line {line_num}: Unescaped newline inside double-quoted literal.")
                in_string = False
            if in_iri:
                errors.append(f"Line {line_num}: Unclosed IRI '<...>' before newline.")
                in_iri = False
            line_num += 1
            i += 1
            continue

        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
            i += 1
            continue

        if in_iri:
            if ch == ">":
                in_iri = False
            elif ch.isspace() or ch in '<"{}|^`\\':
                errors.append(f"Line {line_num}: Illegal character {ch!r} inside IRI.")
            i += 1
            continue

        if ch == "#":
            while i < n and trig_text[i] != "\n":
                i += 1
            continue
        elif ch == '"':
            in_string = True
        elif ch == "<":
            in_iri = True
        elif ch == "{":
            brace_depth += 1
            if brace_depth > 1:
                errors.append(f"Line {line_num}: Nested '{{' inside named graph block.")
        elif ch == "}":
            brace_depth -= 1
            if brace_depth < 0:
                errors.append(f"Line {line_num}: Unmatched closing '}}'.")
        i += 1

    if in_string:
        errors.append("EOF: Unclosed double-quoted literal.")
    if in_iri:
        errors.append("EOF: Unclosed IRI.")
    if brace_depth != 0:
        errors.append(f"EOF: Unbalanced graph braces (depth={brace_depth}).")

    # Verify 4 named graphs per nanopub
    heads = re.findall(r"<urn:nanopub:sha256:[0-9a-f]+#Head>\s*\{", trig_text)
    asserts = re.findall(r"<urn:nanopub:sha256:[0-9a-f]+#assertion>\s*\{", trig_text)
    provs = re.findall(r"<urn:nanopub:sha256:[0-9a-f]+#provenance>\s*\{", trig_text)
    pubs = re.findall(r"<urn:nanopub:sha256:[0-9a-f]+#pubinfo>\s*\{", trig_text)

    if not (len(heads) == len(asserts) == len(provs) == len(pubs)):
        errors.append(
            f"Named-graph mismatch: Head={len(heads)}, assertion={len(asserts)}, "
            f"provenance={len(provs)}, pubinfo={len(pubs)}."
        )
    if expected_nanopub_count is not None and len(heads) != expected_nanopub_count:
        errors.append(f"Expected {expected_nanopub_count} Nanopublication Head graphs, found {len(heads)}.")

    if len(heads) > 0:
        for required_tok in ("np:Nanopublication", "np:hasAssertion", "np:hasProvenance", "np:hasPublicationInfo", "prov:wasDerivedFrom"):
            if required_tok not in trig_text:
                errors.append(f"Missing required W3C Nanopublication predicate/type: {required_tok}")

    return errors


def serialize_collection_jsonld(
    nanopubs: List[Dict[str, Any]],
    case_id: str,
    is_illustrative_example: bool = False,
) -> Dict[str, Any]:
    """Serialize Nanopublications into standards-aligned W3C JSON-LD 1.1 with 4 named @graph blocks."""
    graph_entries: List[Dict[str, Any]] = []
    for np_obj in nanopubs:
        np_id = np_obj["nanopub_id"]
        assertion = np_obj.get("assertion") or {}
        evidence = np_obj.get("evidence") or {}
        prov = np_obj.get("provenance") or {}
        pub = np_obj.get("pubinfo") or {}
        pred_slug = _safe_uri_fragment(assertion.get("predicate", "related_to"))
        doi_uri = extract_doi_uri(str(prov.get("identifier", "")))

        cites_as_evidence: Any = [{"@id": f"{np_id}#source"}]
        if doi_uri:
            cites_as_evidence.append({"@id": doi_uri})

        created_at = pub.get("created_at")
        creator = pub.get("creator")
        pub_license = pub.get("license", "CC-BY-4.0")
        pub_license_obj: Any = (
            {"@id": _CC_BY_40_IRI} if str(pub_license).upper().replace(" ", "-") == "CC-BY-4.0" else pub_license
        )

        assertion_stmt_node: Dict[str, Any] = {
            "@id": f"{np_id}#statement",
            "@type": "sci:AtomicAssertion",
            "sci:assertionId": np_obj.get("assertion_id"),
            "rdfs:label": assertion.get("assertion_text"),
            "sci:hasSubject": {"@id": f"{np_id}#subject"},
            "sci:hasPredicate": {"@id": f"sci:{pred_slug}", "rdfs:label": assertion.get("predicate")},
            "sci:hasObject": {"@id": f"{np_id}#object"},
            "sci:polarity": assertion.get("polarity"),
            "sci:conditionsAndScope": assertion.get("conditions_and_scope"),
            "sci:quantitativeValues": assertion.get("quantitative_values", []),
        }
        if assertion.get("negation_or_caveat"):
            assertion_stmt_node["sci:negationOrCaveat"] = assertion["negation_or_caveat"]
        if assertion.get("falsifiability_note"):
            assertion_stmt_node["sci:falsifiabilityNote"] = assertion["falsifiability_note"]

        assertion_graph_nodes = [
            {
                "@id": f"{np_id}#subject",
                "rdfs:label": assertion.get("subject"),
                f"sci:{pred_slug}": {"@id": f"{np_id}#object"},
            },
            {
                "@id": f"{np_id}#object",
                "rdfs:label": assertion.get("object"),
            },
            assertion_stmt_node,
        ]

        provenance_graph_nodes = [
            {
                "@id": f"{np_id}#assertion",
                "prov:wasDerivedFrom": [{"@id": f"{np_id}#evidence"}] + ([{"@id": doi_uri}] if doi_uri else []),
                "prov:hadPrimarySource": {"@id": f"{np_id}#source"},
                "cito:citesAsEvidence": cites_as_evidence,
            },
            {
                "@id": f"{np_id}#evidence",
                "@type": "sci:EvidenceBinding",
                **evidence,
            },
            {
                "@id": f"{np_id}#source",
                "@type": "prov:Entity",
                "pav:authoredBy": prov.get("authors", NOT_REPORTED),
                **prov,
            },
        ]

        pubinfo_node: Dict[str, Any] = {
            "@id": np_id,
            "dcterms:created": {"@value": created_at, "@type": "xsd:dateTime"},
            "pav:createdOn": {"@value": created_at, "@type": "xsd:dateTime"},
            "pav:createdBy": creator,
            "pav:authoredBy": creator,
            "dcterms:license": pub_license_obj,
            "npx:introduces": {"@id": f"{np_id}#statement"},
            "npx:hasNanopubType": {"@id": "sci:AtomicAssertion"},
            "sci:generatorVersion": pub.get("generator_version"),
            "sci:contentSha256": np_obj.get("content_sha256"),
        }
        if np_obj.get("merge_history"):
            pubinfo_node["sci:mergeHistory"] = np_obj["merge_history"]
        if np_obj.get("tags"):
            pubinfo_node["sci:tags"] = np_obj["tags"]

        graph_entries.append(
            {
                "@id": np_id,
                "@type": "np:Nanopublication",
                "sci:assertionId": np_obj.get("assertion_id"),
                "sci:contentSha256": np_obj.get("content_sha256"),
                "np:hasHead": {
                    "@id": f"{np_id}#Head",
                    "@graph": [
                        {
                            "@id": np_id,
                            "@type": "np:Nanopublication",
                            "np:hasAssertion": {"@id": f"{np_id}#assertion"},
                            "np:hasProvenance": {"@id": f"{np_id}#provenance"},
                            "np:hasPublicationInfo": {"@id": f"{np_id}#pubinfo"},
                        }
                    ],
                },
                "np:hasAssertion": {
                    "@id": f"{np_id}#assertion",
                    "@type": "sci:AssertionGraph",
                    "@graph": assertion_graph_nodes,
                },
                "np:hasProvenance": {
                    "@id": f"{np_id}#provenance",
                    "@type": "sci:ProvenanceGraph",
                    "@graph": provenance_graph_nodes,
                },
                "np:hasPublicationInfo": {
                    "@id": f"{np_id}#pubinfo",
                    "@type": "sci:PubInfoGraph",
                    "@graph": [pubinfo_node],
                },
            }
        )

    doc: Dict[str, Any] = {
        "@context": {
            "@version": 1.1,
            "np": "http://www.nanopub.org/nschema#",
            "npx": "http://purl.org/nanopub/x/",
            "prov": "http://www.w3.org/ns/prov#",
            "pav": "http://purl.org/pav/",
            "cito": "http://purl.org/spar/cito/",
            "dcterms": "http://purl.org/dc/terms/",
            "rdfs": "http://www.w3.org/2000/01/rdf-schema#",
            "xsd": "http://www.w3.org/2001/XMLSchema#",
            "sci": "https://w3id.org/np/vocab/science/",
        },
        "schema_version": SCHEMA_VERSION,
        "case_id": case_id,
        "count": len(graph_entries),
        "@graph": graph_entries,
    }
    if is_illustrative_example:
        doc["notice"] = "[ILLUSTRATIVE SYNTHETIC EXAMPLE ONLY — NOT A FORMAL CASE OUTPUT]"
    return doc


def serialize_collection_csv(nanopubs: List[Dict[str, Any]]) -> str:
    """Serialize Nanopublications into flat UTF-8-BOM CSV for spreadsheet & DataFrame review."""
    buf = io.StringIO()
    buf.write("\ufeff")
    fieldnames = [
        "nanopub_id",
        "assertion_id",
        "assertion_text",
        "subject",
        "predicate",
        "object",
        "polarity",
        "conditions_and_scope",
        "quantitative_values",
        "evidence_type",
        "confidence",
        "confidence_rationale",
        "doc_id",
        "section_id",
        "page",
        "paragraph_id",
        "figure_id",
        "table_id",
        "equation_id",
        "evidence_span",
        "title",
        "authors",
        "year",
        "identifier",
        "version",
        "source_locator",
        "license",
    ]
    writer = csv.DictWriter(buf, fieldnames=fieldnames)
    writer.writeheader()
    for np_obj in nanopubs:
        a = np_obj.get("assertion") or {}
        e = np_obj.get("evidence") or {}
        p = np_obj.get("provenance") or {}
        authors = p.get("authors", NOT_REPORTED)
        authors_str = "; ".join(authors) if isinstance(authors, list) else str(authors)
        qvs = a.get("quantitative_values") or []
        qv_str = "; ".join(
            f"{q.get('metric', '')}={q.get('value', '')}{(' ' + str(q['unit'])) if q.get('unit') else ''}"
            for q in qvs
            if isinstance(q, dict)
        )
        writer.writerow(
            {
                "nanopub_id": np_obj.get("nanopub_id", ""),
                "assertion_id": np_obj.get("assertion_id", ""),
                "assertion_text": a.get("assertion_text", ""),
                "subject": a.get("subject", ""),
                "predicate": a.get("predicate", ""),
                "object": a.get("object", ""),
                "polarity": a.get("polarity", ""),
                "conditions_and_scope": a.get("conditions_and_scope", ""),
                "quantitative_values": qv_str,
                "evidence_type": e.get("evidence_type", ""),
                "confidence": e.get("confidence", ""),
                "confidence_rationale": e.get("confidence_rationale", ""),
                "doc_id": e.get("doc_id", ""),
                "section_id": e.get("section_id", ""),
                "page": "" if e.get("page") is None else e.get("page"),
                "paragraph_id": e.get("paragraph_id", ""),
                "figure_id": e.get("figure_id") or "",
                "table_id": e.get("table_id") or "",
                "equation_id": e.get("equation_id") or "",
                "evidence_span": e.get("evidence_span", ""),
                "title": p.get("title", NOT_REPORTED),
                "authors": authors_str,
                "year": p.get("year", NOT_REPORTED),
                "identifier": p.get("identifier", NOT_REPORTED),
                "version": p.get("version", NOT_REPORTED),
                "source_locator": p.get("source_locator", NOT_REPORTED),
                "license": p.get("license", NOT_REPORTED),
            }
        )
    return buf.getvalue()


def render_markdown_report(
    case_id: str,
    status: str,
    status_reason: str,
    nanopubs: List[Dict[str, Any]],
    sources: List[Dict[str, Any]],
    uncertainty: List[Dict[str, Any]],
    change_records: List[Dict[str, Any]],
    audit_report: Optional[Dict[str, Any]],
    parse_status: Optional[str] = None,
    case_status: Optional[str] = None,
    verification: Optional[Dict[str, Any]] = None,
) -> str:
    """Generate a clean, reviewer-ready Markdown traceability report."""
    lines: List[str] = [
        f"# Nanopublication Verification Report — `{case_id}`",
        "",
        f"- **Status**: `{status}` — {status_reason}",
        f"- **Generated at**: `{utc_now_iso()}`",
        f"- **Atomic Nanopublications**: `{len(nanopubs)}`",
        f"- **Source Documents**: `{len(sources)}`",
    ]
    if parse_status or case_status:
        lines.append(
            f"- **State**: parse_status=`{parse_status or 'unknown'}` | case_status=`{case_status or status}`"
        )
    if verification:
        lines.append(
            f"- **8-Item Verification Ledger**: status=`{verification.get('status')}` "
            f"({verification.get('passed_checks', 0)}/{verification.get('total_checks', 8)} passed)"
        )
    if audit_report:
        s = audit_report.get("summary", {})
        lines.append(
            f"- **Deterministic Audit**: passed=`{audit_report.get('passed')}` | "
            f"errors=`{s.get('error_count', 0)}` | warnings=`{s.get('warning_count', 0)}` | "
            f"grounded=`{s.get('grounded_ratio', 0):.0%}` | atomic=`{s.get('atomic_ratio', 0):.0%}` | "
            f"vocab=`{s.get('vocabulary_compliance_ratio', 0):.0%}`"
        )
    lines.extend(["", "## 1. Source Provenance Registry", ""])
    lines.append("| doc_id | Source File | Status | Title | Authors | Year | Identifier | Version |")
    lines.append("| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |")
    for src in sources:
        auth = src.get("authors", NOT_REPORTED)
        auth_s = ", ".join(auth[:3]) + (" et al." if len(auth) > 3 else "") if isinstance(auth, list) else str(auth)
        lines.append(
            f"| `{src.get('doc_id')}` | `{src.get('source_locator')}` | `{src.get('extraction_status')}` | "
            f"{str(src.get('title', NOT_REPORTED)).replace('|', '/')} | {auth_s.replace('|', '/')} | "
            f"{src.get('year', NOT_REPORTED)} | `{src.get('identifier', NOT_REPORTED)}` | `{src.get('version', NOT_REPORTED)}` |"
        )

    lines.extend(["", "## 2. Atomic Nanopublications (Grouped by Document & Section)", ""])
    grouped: Dict[Tuple[str, str], List[Dict[str, Any]]] = defaultdict(list)
    for np_obj in nanopubs:
        e = np_obj.get("evidence") or {}
        grouped[(str(e.get("doc_id", "unknown")), str(e.get("section_id", "unknown")))].append(np_obj)

    if not nanopubs:
        lines.append("_No verified Nanopublications emitted. See Uncertainty & Exceptions below._")
        lines.append("")
    else:
        for (doc_id, sec_id), items in grouped.items():
            sec_title = (items[0].get("evidence") or {}).get("section_title") or sec_id
            lines.append(f"### `{doc_id}` / `{sec_id}` ({sec_title})")
            lines.append("")
            for np_obj in items:
                a = np_obj.get("assertion") or {}
                e = np_obj.get("evidence") or {}
                pg = f"p.{e['page']}" if isinstance(e.get("page"), int) else "unpaginated"
                anchors = [f"`{e.get('paragraph_id')}`", f"`{pg}`"]
                for k in ("figure_id", "table_id", "equation_id"):
                    if e.get(k):
                        anchors.append(f"`{e[k]}`")
                lines.append(f"#### `{np_obj.get('assertion_id')}` — `{np_obj.get('nanopub_id')}`")
                lines.append(f"- **Assertion**: {a.get('assertion_text', '')}")
                lines.append(
                    f"- **Structured Triple**: `{a.get('subject')}` — **`{a.get('predicate')}`** → `{a.get('object')}` "
                    f"(polarity: `{a.get('polarity')}`)"
                )
                lines.append(f"- **Conditions & Scope**: {a.get('conditions_and_scope', '')}")
                if a.get("quantitative_values"):
                    q_fmt = "; ".join(
                        f"{q.get('metric')}: {q.get('value')} {q.get('unit', '')}".strip()
                        + (f" ({q['p_value']})" if q.get("p_value") else "")
                        + (f" [CI/err: {q['uncertainty_or_ci']}]" if q.get("uncertainty_or_ci") else "")
                        for q in a["quantitative_values"]
                        if isinstance(q, dict)
                    )
                    lines.append(f"- **Quantitative Values**: {q_fmt}")
                if a.get("negation_or_caveat"):
                    lines.append(f"- **Caveat**: {a['negation_or_caveat']}")
                lines.append(f"- **Evidence Location**: {' | '.join(anchors)}")
                lines.append(f"- **Minimal Verbatim Evidence**: > \"{e.get('evidence_span', '')}\"")
                lines.append(
                    f"- **Epistemic Status**: `{e.get('evidence_type')}` | Confidence: `{e.get('confidence')}` — "
                    f"{e.get('confidence_rationale', '')}"
                )
                if np_obj.get("merge_history"):
                    lines.append(f"- **Deduplicated/Merged From**: {', '.join(np_obj['merge_history'])}")
                lines.append("")

    lines.extend(["## 3. Uncertainty, Limits & Exceptions", ""])
    if not uncertainty:
        lines.append("- None recorded.")
    else:
        for u in uncertainty:
            lines.append(
                f"- **[{u.get('category', 'note')}]** (`{u.get('scope', 'case')}`): "
                f"{u.get('description', '')} — *Handling*: {u.get('handling', '')}"
            )

    lines.extend(["", "## 4. Audit & Change Ledger", ""])
    if not change_records:
        lines.append("- No revisions recorded.")
    else:
        for ch in change_records:
            lines.append(
                f"- `{ch.get('action', 'update')}` on `{ch.get('target', '')}`: {ch.get('reason', '')}"
                + (f" ({ch['details']})" if ch.get("details") else "")
            )
    lines.append("")
    return "\n".join(lines)


def _load_full_task_text(manifest: Dict[str, Any]) -> str:
    input_dir_str = manifest.get("input_dir")
    if input_dir_str:
        for fname in ("task.md", "prompt.md", "instructions.md"):
            p = Path(input_dir_str) / fname
            if p.is_file():
                try:
                    return read_text(p)
                except Exception:
                    pass
    return str(manifest.get("task_excerpt") or "")


def export_all(
    work_dir: Path,
    output_dir: Path,
    draft_path: Optional[Path] = None,
    allow_partial: bool = False,
    strict: bool = False,
    status_override: Optional[str] = None,
    status_reason_override: Optional[str] = None,
    contract_values_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Run deterministic audit + contract integrity gate and export TriG, JSON-LD 1.1, JSONL, CSV, MD, mirrors, and result.json."""
    ensure_dir(output_dir)
    manifest = read_json(work_dir / "manifest.json")
    source_index = read_json(work_dir / "source_index.json")
    draft_file = draft_path or (work_dir / "nanopubs_draft.json")
    draft = read_json(draft_file)
    case_data = manifest.get("case_data") or {}

    contract_values: Dict[str, Any] = {}
    if contract_values_path is not None:
        raw_cv = read_json(contract_values_path)
        if not isinstance(raw_cv, dict):
            raise ValueError(f"--contract-values file must contain a JSON object: {contract_values_path}")
        contract_values = raw_cv

    # Import auditor lazily to avoid circular top-level imports
    import audit_nanopubs  # noqa: E402

    enforce_strict = bool(strict or not allow_partial)

    enriched = enrich_nanopublications(draft, provenance_registry=draft.get("provenance_registry"))
    draft_enriched = dict(draft)
    draft_enriched["nanopublications"] = enriched

    audit_report = audit_nanopubs.audit_collection(
        draft=draft_enriched,
        source_index=source_index,
        case_data=case_data,
        strict=enforce_strict,
    )
    write_json_atomic(work_dir / "audit_report.json", audit_report)
    write_json_atomic(output_dir / "audit_report.json", audit_report)

    if not audit_report["passed"] and enforce_strict:
        raise ExportGateError(
            f"Deterministic strict audit failed with {audit_report['summary']['error_count']} error(s). "
            f"Inspect {work_dir / 'audit_report.json'}, repair defects, or re-run with --allow-partial for an honest partial export."
        )

    case_id = str(manifest.get("case_id") or draft.get("case_id") or "unknown_case")
    is_example = bool(draft.get("is_illustrative_example", False))
    task_text = _load_full_task_text(manifest)

    # Build clean sources summary (strictly bibliographic + diagnostics, zero raw document text bloat!)
    sources_summary: List[Dict[str, Any]] = []
    missing_information: List[Dict[str, Any]] = []
    missing_declared = list(manifest.get("missing_declared_files") or [])
    for mf in missing_declared:
        missing_information.append(
            {
                "category": "missing_declared_file",
                "target": str(mf),
                "description": f"Declared source file '{mf}' was not found under input directory.",
                "action_needed": "Provide the missing file or rely on remaining readable sources.",
            }
        )

    unreadable_docs = 0
    partial_parse_docs = 0
    ok_parse_docs = 0
    for doc in source_index.get("documents", []):
        ext = doc["extraction"]
        prov = doc["provenance"]
        ext_status = ext["extraction_status"]
        if ext_status in ("ok", "ok_ocr"):
            ok_parse_docs += 1
        elif ext_status in ("ocr_partial", "garbled_text_layer"):
            partial_parse_docs += 1
        else:
            unreadable_docs += 1

        scanned_pages = list(ext.get("scanned_pages") or [])
        ocr_pages_set = set(ext.get("ocr_pages") or [])
        unrecovered_scanned = [p for p in scanned_pages if p not in ocr_pages_set]
        if unrecovered_scanned or ext_status == "scanned_or_image_only":
            missing_information.append(
                {
                    "category": "scanned_pages_needing_ocr",
                    "target": doc["source_locator"],
                    "doc_id": doc["doc_id"],
                    "pages": unrecovered_scanned,
                    "description": (
                        f"Document '{doc['source_locator']}' has scanned/image-only page(s) "
                        f"{unrecovered_scanned} needing OCR."
                    ),
                    "action_needed": "Run extract with --ocr or inspect pages visually.",
                }
            )
        elif ext_status not in ("ok", "ok_ocr", "ocr_partial"):
            missing_information.append(
                {
                    "category": ext_status,
                    "target": doc["source_locator"],
                    "doc_id": doc["doc_id"],
                    "description": ext.get("diagnostics") or f"Document '{doc['source_locator']}' failed parsing ({ext_status}).",
                    "action_needed": "Inspect or replace the unreadable source document.",
                }
            )

        src_entry: Dict[str, Any] = {
            "doc_id": doc["doc_id"],
            "source_locator": doc["source_locator"],
            "extraction_status": ext_status,
            "backend": ext["backend"],
            "page_count": ext["page_count"],
            "paragraph_count": len(doc.get("paragraphs", [])),
            "garbled_ratio": ext.get("garbled_ratio", 0.0),
            "diagnostics": ext.get("diagnostics", ""),
            "title": prov.get("title", NOT_REPORTED),
            "authors": prov.get("authors", NOT_REPORTED),
            "year": prov.get("year", NOT_REPORTED),
            "identifier": prov.get("identifier", NOT_REPORTED),
            "version": prov.get("version", NOT_REPORTED),
            "license": prov.get("license", NOT_REPORTED),
            "source_sha256": prov.get("source_sha256", ""),
        }
        if doc.get("source_id"):
            src_entry["source_id"] = doc["source_id"]
        sources_summary.append(src_entry)

    # Decoupled parse_status: "ok" | "partial" | "failed"
    if len(sources_summary) == 0 or (ok_parse_docs == 0 and partial_parse_docs == 0):
        parse_status = "failed"
    elif unreadable_docs > 0 or partial_parse_docs > 0 or missing_declared:
        parse_status = "partial"
    else:
        parse_status = "ok"

    # Compact document_structure from source_index.json
    document_structure = build_document_structure(source_index)

    # Determine honest initial status & case_status
    if status_override:
        status = status_override
        status_reason = status_reason_override or f"Explicit status set to {status}."
    elif len(sources_summary) == 0 or (unreadable_docs == len(sources_summary) and not enriched):
        status = "unverifiable"
        status_reason = "No readable scientific source text was available to ground Nanopublications."
    elif not audit_report["passed"]:
        status = "partial"
        status_reason = (
            f"Exported in partial mode with {audit_report['summary']['error_count']} unresolved audit error(s); "
            "see audit_report.json and uncertainty."
        )
    elif unreadable_docs > 0 or missing_declared:
        status = "partial"
        status_reason = (
            f"Extracted {len(enriched)} verified Nanopublication(s), but "
            f"{unreadable_docs} unreadable source(s) and {len(missing_declared)} missing declared file(s) were noted."
        )
    elif not enriched:
        status = "partial"
        status_reason = "Source documents were indexed, but zero atomic Nanopublications were populated."
    else:
        status = "completed"
        status_reason = (
            f"Successfully built, audited, and exported {len(enriched)} atomic Nanopublication(s) "
            f"from {len(sources_summary)} source document(s) with 0 audit errors."
        )
    case_status = status

    # 1. TriG 1.1 export + strict syntax validation
    header_note = "[ILLUSTRATIVE SYNTHETIC EXAMPLE ONLY — NOT A FORMAL CASE OUTPUT]" if is_example else None
    trig_text = serialize_collection_trig(enriched, case_id=case_id, header_comment=header_note)
    trig_errors = validate_trig_syntax(trig_text, expected_nanopub_count=len(enriched))
    if trig_errors:
        raise RuntimeError(f"Generated TriG failed syntax validation: {trig_errors}")

    # 2. JSON-LD 1.1, JSONL, CSV
    jsonld_obj = serialize_collection_jsonld(enriched, case_id=case_id, is_illustrative_example=is_example)
    jsonl_text = "\n".join(json.dumps(item, ensure_ascii=False) for item in enriched) + ("\n" if enriched else "")
    csv_text = serialize_collection_csv(enriched)

    uncertainty = list(draft.get("uncertainty") or [])
    change_records = list(draft.get("change_records") or [])

    requested_mirrors = discover_requested_output_filenames(case_data, task_text=task_text)
    mirrored_files: List[str] = []
    for art_key, target_names in requested_mirrors.items():
        if art_key in ("trig", "jsonld", "jsonl", "csv", "audit_report", "markdown_report"):
            mirrored_files.extend(target_names)

    artifacts: Dict[str, Any] = {
        "trig": "nanopubs.trig",
        "jsonld": "nanopubs.jsonld",
        "jsonl": "nanopubs.jsonl",
        "csv": "nanopubs_table.csv",
        "markdown_report": "nanopubs_report.md",
        "audit_report": "audit_report.json",
    }
    if mirrored_files:
        artifacts["mirrored_outputs"] = mirrored_files

    # Preliminary audit_summary & provisional verification ledger for contract preservation + leak check
    audit_summary: Dict[str, Any] = {
        "passed": bool(audit_report["passed"]),
        **audit_report["summary"],
    }
    provisional_verification = build_verification_ledger(audit_report, contract_leaks=[])

    def _build_payload(
        cur_status: str,
        cur_case_status: str,
        cur_reason: str,
        cur_verification: Dict[str, Any],
        cur_audit_summary: Dict[str, Any],
    ) -> Dict[str, Any]:
        p: Dict[str, Any] = {
            "case_id": case_id,
            "status": cur_status,
            "case_status": cur_case_status,
            "parse_status": parse_status,
            "status_reason": cur_reason,
            "summary": cur_reason,
            "nanopublications": enriched,
            "sources": sources_summary,
            "document_structure": document_structure,
            "missing_information": missing_information,
            "uncertainty": uncertainty,
            "change_records": change_records,
            "artifacts": artifacts,
            "audit_summary": cur_audit_summary,
            "verification": cur_verification,
        }
        if is_example:
            p["notice"] = "[ILLUSTRATIVE SYNTHETIC EXAMPLE ONLY — NOT A FORMAL CASE OUTPUT]"
        return p

    # Pack contract first and evaluate two-tier placeholder leak gate
    initial_payload = _build_payload(status, case_status, status_reason, provisional_verification, audit_summary)
    final_result = preserve_output_contract(
        case_data,
        initial_payload,
        contract_values=contract_values,
        task_text=task_text,
    )
    contract_leaks = find_contract_placeholder_leaks(final_result, case_data.get("output_contract"))
    verification = build_verification_ledger(audit_report, contract_leaks=contract_leaks)

    # Anti-contradiction handling when output_contract placeholder leaks exist
    if contract_leaks:
        leaked_fields = [lk["field"] for lk in contract_leaks]
        leak_msg = (
            f"Unfilled output_contract field(s) or placeholder leak(s) detected ({len(leaked_fields)}): "
            f"{', '.join(leaked_fields)}."
        )
        if status == "completed":
            status = "partial"
        if case_status == "completed":
            case_status = "partial"
        status_reason = f"{status_reason} {leak_msg}".strip()
        audit_summary = {
            "passed": False,
            **audit_report["summary"],
            "contract_leak_count": len(contract_leaks),
        }
        uncertainty.append(
            {
                "scope": "output_contract",
                "category": "output_contract_placeholder_leak",
                "description": leak_msg,
                "handling": (
                    "Downgraded status/case_status to partial, set verification.output_contract_integrity to fail, "
                    "and set audit_summary.passed=false. Supply verified values via --contract-values."
                ),
                "leaked_fields": leaked_fields,
            }
        )
        for lk in contract_leaks:
            missing_information.append(
                {
                    "category": "unfilled_contract_field",
                    "target": lk["field"],
                    "reason": lk["reason"],
                    "description": f"Output contract field '{lk['field']}' failed placeholder check ({lk['reason']}).",
                    "action_needed": "Supply a verified non-placeholder value via --contract-values.",
                }
            )

        rebuilt_payload = _build_payload(status, case_status, status_reason, verification, audit_summary)
        final_result = preserve_output_contract(
            case_data,
            rebuilt_payload,
            contract_values=contract_values,
            task_text=task_text,
        )
        # Hard anti-contradiction overrides on final_result regardless of contract_values or aliases
        final_result["verification"] = verification
        final_result["audit_summary"] = audit_summary
        final_result["missing_information"] = missing_information
        final_result["uncertainty"] = uncertainty
        final_result["status_reason"] = status_reason
        if "summary" not in contract_values:
            final_result["summary"] = status_reason
        if final_result.get("status") == "completed":
            final_result["status"] = "partial"
        if final_result.get("case_status") == "completed":
            final_result["case_status"] = "partial"
        for bool_alias in ("audit_passed", "passed", "verification_passed"):
            if bool_alias in final_result and isinstance(final_result[bool_alias], bool):
                final_result[bool_alias] = False
    else:
        final_result["verification"] = verification
        if verification["status"] != "pass":
            final_result["audit_summary"]["passed"] = False
            for bool_alias in ("audit_passed", "passed", "verification_passed"):
                if bool_alias in final_result and isinstance(final_result[bool_alias], bool):
                    final_result[bool_alias] = False

    # Record export & mirror change_records (reflecting finalized status_reason)
    if mirrored_files:
        change_records.append(
            {
                "timestamp": utc_now_iso(),
                "action": "mirror_requested_outputs",
                "target": ", ".join(mirrored_files),
                "reason": "Mirrored canonical Nanopublication exports to explicit filenames requested in case.json/task.md.",
                "details": f"mirrored_count={len(mirrored_files)}",
            }
        )

    change_records.append(
        {
            "timestamp": utc_now_iso(),
            "action": "export_nanopublications",
            "target": "nanopubs.trig, nanopubs.jsonld, nanopubs.jsonl, nanopubs_table.csv, nanopubs_report.md, result.json",
            "reason": status_reason,
            "details": (
                f"count={len(enriched)}, audit_errors={audit_report['summary']['error_count']}, "
                f"audit_warnings={audit_report['summary']['warning_count']}, contract_leaks={len(contract_leaks)}"
            ),
        }
    )
    final_result["change_records"] = change_records

    # Render Markdown report using finalized status/verification/uncertainty so all outputs agree 100%
    md_report = render_markdown_report(
        case_id=case_id,
        status=str(final_result.get("status") or status),
        status_reason=status_reason,
        nanopubs=enriched,
        sources=sources_summary,
        uncertainty=uncertainty,
        change_records=change_records,
        audit_report=audit_report,
        parse_status=parse_status,
        case_status=str(final_result.get("case_status") or case_status),
        verification=verification,
    )

    # Write all output artifacts atomically
    write_text_atomic(output_dir / "nanopubs.trig", trig_text)
    write_json_atomic(output_dir / "nanopubs.jsonld", jsonld_obj)
    write_text_atomic(output_dir / "nanopubs.jsonl", jsonl_text)
    write_text_atomic(output_dir / "nanopubs_table.csv", csv_text)
    write_text_atomic(output_dir / "nanopubs_report.md", md_report)

    artifact_contents = {
        "trig": ("text", trig_text),
        "jsonld": ("json", jsonld_obj),
        "jsonl": ("text", jsonl_text),
        "csv": ("text", csv_text),
        "audit_report": ("json", audit_report),
        "markdown_report": ("text", md_report),
    }
    for art_key, target_names in requested_mirrors.items():
        if art_key not in artifact_contents:
            continue
        kind, content = artifact_contents[art_key]
        for fname in target_names:
            target_path = output_dir / fname
            if kind == "json":
                write_json_atomic(target_path, content)
            else:
                write_text_atomic(target_path, str(content))

    write_json_atomic(output_dir / "result.json", final_result)

    if contract_leaks and enforce_strict:
        raise ExportGateError(
            f"Output contract integrity check failed ({len(contract_leaks)} leak(s)): "
            + ", ".join(lk["field"] for lk in contract_leaks)
            + ". Supply verified values via --contract-values or re-run with --allow-partial (without --strict).",
            result=final_result,
        )

    return final_result


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Export verified Nanopublications and Harbor result.json.")
    parser.add_argument("--work-dir", type=Path, default=Path("/app/work"), help="Working directory.")
    parser.add_argument("--output-dir", type=Path, default=Path("/app/output"), help="Final output directory.")
    parser.add_argument("--draft", type=Path, default=None, help="Optional custom draft JSON path.")
    parser.add_argument(
        "--contract-values",
        type=Path,
        default=None,
        help="Optional JSON file providing explicit values for custom output_contract fields.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Fail with exit code 1 if any audit error or output_contract placeholder leak exists (overrides --allow-partial).",
    )
    parser.add_argument(
        "--allow-partial",
        action="store_true",
        help="Allow exporting with honest status='partial' even if audit errors or contract leaks exist (unless --strict is set).",
    )
    parser.add_argument(
        "--status",
        type=str,
        default=None,
        choices=["completed", "partial", "blocked", "unverifiable", "failed"],
    )
    parser.add_argument("--status-reason", type=str, default=None)
    args = parser.parse_args(argv)

    try:
        res = export_all(
            work_dir=args.work_dir,
            output_dir=args.output_dir,
            draft_path=args.draft,
            allow_partial=args.allow_partial,
            strict=args.strict,
            status_override=args.status,
            status_reason_override=args.status_reason,
            contract_values_path=args.contract_values,
        )
    except ExportGateError as exc:
        if isinstance(exc.result, dict):
            r = exc.result
            print(
                f"[export] case_id={r.get('case_id')} status={r.get('status')} "
                f"case_status={r.get('case_status')} parse_status={r.get('parse_status')} "
                f"verification={(r.get('verification') or {}).get('status')} "
                f"status_reason={r.get('status_reason')}"
            )
        print(f"[export] ERROR: {exc}", file=sys.stderr)
        return 1

    print(
        f"[export] case_id={res['case_id']} status={res['status']} "
        f"case_status={res.get('case_status')} parse_status={res.get('parse_status')} "
        f"verification={(res.get('verification') or {}).get('status')} "
        f"nanopublications={len(res['nanopublications'])}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
