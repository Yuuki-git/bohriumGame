#!/usr/bin/env python3
"""Stage 4: 8-Dimension Deterministic Knowledge Graph Auditor.

Verifies:
  1. Independent Paper Provenance & Metadata Isolation (no root DOI leak to secondary, no fabricated PDF pages)
  2. Verbatim Quote Grounding against exact (source_id, paragraph_id) in corpus_index.json (+ JATS XML)
  3. Cross-Paper Coverage & Multi-Format Trap Guard (>=2 distinct independent source_ids)
  4. Entity Alignment & Non-Merge Conflict Discipline (merge_decisions + non_merge_decisions + no over-merge)
  5. Controlled Ontology Vocabulary, Attribution & Evidence Strength Integrity
  6. Graph Structural Integrity (unique IDs, zero dangling endpoints, no duplicate edges)
  7. Executed Query Coverage & Evidence Grounding (>=3 real queries when query_results.json provided)
  8. Unreported / Absent-Modality & In-Source Conflict Disclosure

With --strict, exits non-zero (code 1) if ANY ERROR-level violation exists.
"""

import sys

sys.dont_write_bytecode = True

import argparse
import re
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from common import (
    DEFAULT_WORK_DIR,
    canonical_key,
    detect_fabricated_pdf_page_markers,
    load_ontology,
    normalize_whitespace,
    quote_matches_paragraph,
    read_json,
    sha256_file,
    utc_now_iso,
    verify_quantitative_value_traceability,
    write_json,
    write_text_utf8,
)

GENERIC_SCIENTIFIC_STOPWORDS: Set[str] = {
    "the", "of", "and", "for", "with", "in", "on", "at", "by", "from", "to", "a", "an",
    "as", "is", "are", "was", "were", "be", "or", "per", "via", "under", "after", "before",
    "during", "within", "across", "between", "into", "over",
    "sample", "samples", "study", "studies", "paper", "papers", "model", "models",
    "method", "methods", "result", "results", "effect", "effects",
    "buffer", "surface", "phase", "day", "days", "hour", "hours", "minute", "minutes",
    "time", "temp", "temperature", "control", "group", "groups", "test", "tested", "testing",
    "data", "set", "based", "using", "used", "high", "low", "rate", "level", "levels",
    "value", "values", "analysis", "experiment", "experimental", "condition", "conditions",
    "solution", "aqueous", "room", "ambient", "standard", "normal", "baseline", "reference",
    "system", "state", "process", "reaction", "treatment", "protocol", "assay",
    "measure", "measured", "range", "ratio", "concentration", "density", "size", "layer",
    "medium", "media", "type", "form", "mode", "unit", "case",
    "primary", "secondary", "alpha", "beta", "gamma", "delta",
    "pure", "raw", "bulk", "doped", "modified", "bare", "undoped",
    "catalyst", "nanoparticles", "nanotubes", "nanosheets", "material", "materials",
}


def _normalize_evidence_refs(obj: Dict[str, Any]) -> List[Dict[str, Any]]:
    refs = obj.get("evidence_refs")
    if isinstance(refs, list) and refs:
        return [r for r in refs if isinstance(r, dict)]
    # Fallback single-ref shape
    if any(k in obj for k in ("source_id", "paragraph_id", "evidence_quote")):
        return [{
            "source_id": obj.get("source_id"),
            "paragraph_id": obj.get("paragraph_id"),
            "location_type": obj.get("location_type"),
            "evidence_quote": obj.get("evidence_quote"),
            "pdf_page": obj.get("pdf_page", obj.get("page")),
            "location_note": obj.get("location_note"),
        }]
    return []


def _content_tokens(text: str) -> Set[str]:
    return {
        t
        for t in canonical_key(text).split()
        if len(t) >= 3 and t not in GENERIC_SCIENTIFIC_STOPWORDS and not t.isdigit()
    }


def _shared_content_tokens(a: str, b: str) -> Set[str]:
    return _content_tokens(a) & _content_tokens(b)


def run_audit(
    kg_path: Path,
    corpus_index_path: Path,
    work_dir: Path,
    query_results_path: Optional[Path] = None,
    require_queries: bool = False,
) -> Dict[str, Any]:
    kg = read_json(kg_path)
    corpus = read_json(corpus_index_path)
    ontology = load_ontology()

    errors: List[Dict[str, Any]] = []
    warnings: List[Dict[str, Any]] = []
    dim_status: Dict[str, Dict[str, Any]] = {
        "dim1_provenance_and_metadata_isolation": {"errors": 0, "warnings": 0},
        "dim2_verbatim_quote_grounding": {"errors": 0, "warnings": 0},
        "dim3_cross_paper_coverage_and_multiformat_guard": {"errors": 0, "warnings": 0},
        "dim4_alignment_and_non_merge_discipline": {"errors": 0, "warnings": 0},
        "dim5_ontology_attribution_and_evidence_strength": {"errors": 0, "warnings": 0},
        "dim6_graph_structural_integrity": {"errors": 0, "warnings": 0},
        "dim7_query_coverage_and_grounding": {"errors": 0, "warnings": 0},
        "dim8_unreported_and_absent_modality_honesty": {"errors": 0, "warnings": 0},
    }

    def add_issue(
        severity: str,
        dimension: str,
        code: str,
        message: str,
        target_id: Optional[str] = None,
        fix_hint: Optional[str] = None,
    ) -> None:
        item = {
            "severity": severity,
            "dimension": dimension,
            "code": code,
            "target_id": target_id,
            "message": message,
            "fix_hint": fix_hint,
        }
        if severity == "ERROR":
            errors.append(item)
            dim_status[dimension]["errors"] += 1
        else:
            warnings.append(item)
            dim_status[dimension]["warnings"] += 1

    paragraphs_by_key: Dict[str, Dict[str, Any]] = corpus.get("paragraphs_by_key", {})
    corpus_papers: Dict[str, Dict[str, Any]] = corpus.get("papers", {})
    independent_sids: List[str] = list(corpus.get("independent_source_ids", list(corpus_papers.keys())))
    no_pdf_pages: bool = bool(corpus.get("no_pdf_pages", True))
    primary_root_meta: Dict[str, Any] = corpus.get("primary_only_root_metadata") or {}

    # Map each source_id to an independent paper identity key (to prevent multi-format fake cross-paper)
    sid_to_paper_identity: Dict[str, str] = {}
    for sid, pinfo in corpus_papers.items():
        ident = (pinfo.get("doi") or "").strip().lower() or (pinfo.get("source_hash") or "").strip().lower() or sid
        sid_to_paper_identity[sid] = ident

    # =========================================================================
    # DIMENSION 1: Independent Paper Provenance & Metadata Isolation
    # =========================================================================
    kg_papers = kg.get("papers") if isinstance(kg.get("papers"), list) else []
    kg_papers_by_sid: Dict[str, Dict[str, Any]] = {}

    primary_doi = (primary_root_meta.get("doi") or "").strip().lower()
    primary_title = normalize_whitespace(str(primary_root_meta.get("title") or "")).lower()
    primary_sid_expected: Optional[str] = None
    for sid, pinfo in corpus_papers.items():
        if pinfo.get("role") == "primary":
            primary_sid_expected = sid
            if not primary_doi and pinfo.get("doi"):
                primary_doi = str(pinfo["doi"]).strip().lower()
            if not primary_title and pinfo.get("title"):
                primary_title = normalize_whitespace(str(pinfo["title"])).lower()
            break
    if not primary_sid_expected and independent_sids:
        primary_sid_expected = independent_sids[0]

    for p in kg_papers:
        if not isinstance(p, dict):
            continue
        sid = str(p.get("source_id") or "").strip()
        if not sid:
            add_issue(
                "ERROR",
                "dim1_provenance_and_metadata_isolation",
                "PAPER_MISSING_SOURCE_ID",
                "An entry in kg.papers is missing source_id.",
                fix_hint="Set source_id matching corpus_index.json.",
            )
            continue
        kg_papers_by_sid[sid] = p
        if sid not in corpus_papers:
            add_issue(
                "ERROR",
                "dim1_provenance_and_metadata_isolation",
                "UNKNOWN_PAPER_SOURCE_ID",
                f"Paper source_id '{sid}' does not exist in corpus_index.json ({independent_sids}).",
                target_id=sid,
                fix_hint="Use exact source_id values from corpus_index.json.",
            )
            continue

        # Primary root metadata contamination check!
        is_non_primary = (sid != primary_sid_expected) and (str(p.get("role") or "").lower() != "primary")
        if is_non_primary:
            sec_doi = str(p.get("doi") or "").strip().lower()
            sec_title = normalize_whitespace(str(p.get("title") or "")).lower()
            if primary_doi and sec_doi and sec_doi == primary_doi:
                add_issue(
                    "ERROR",
                    "dim1_provenance_and_metadata_isolation",
                    "PRIMARY_METADATA_LEAKED_TO_SECONDARY",
                    f"Secondary paper '{sid}' has the exact same DOI ('{p.get('doi')}') as the primary paper root metadata!",
                    target_id=sid,
                    fix_hint="Root DOI/title/authors in case.json belong ONLY to the primary paper; restore secondary paper metadata from corpus-manifest.json / secondary-publisher.xml.",
                )
            if primary_title and sec_title and sec_title == primary_title:
                add_issue(
                    "ERROR",
                    "dim1_provenance_and_metadata_isolation",
                    "PRIMARY_METADATA_LEAKED_TO_SECONDARY",
                    f"Secondary paper '{sid}' copied the exact title of the primary paper!",
                    target_id=sid,
                    fix_hint="Use the secondary paper's own title from corpus-manifest.json / secondary-material.json / secondary-publisher.xml.",
                )
            # Check primary authors leaked when corpus_index shows distinct secondary authors
            corpus_sec_authors = [normalize_whitespace(a).lower() for a in (corpus_papers[sid].get("authors") or [])]
            corpus_pri_authors = [normalize_whitespace(a).lower() for a in (corpus_papers.get(primary_sid_expected or "", {}).get("authors") or [])]
            kg_sec_authors = [normalize_whitespace(a).lower() for a in (p.get("authors") or [])]
            if corpus_pri_authors and kg_sec_authors and kg_sec_authors == corpus_pri_authors and corpus_sec_authors != corpus_pri_authors:
                add_issue(
                    "ERROR",
                    "dim1_provenance_and_metadata_isolation",
                    "PRIMARY_METADATA_LEAKED_TO_SECONDARY",
                    f"Secondary paper '{sid}' copied the primary paper's author list!",
                    target_id=sid,
                    fix_hint="Restore secondary paper authors from corpus-manifest.json.",
                )

        paper_no_pdf = (
            str(corpus_papers[sid].get("location_type") or "").lower() != "pdf_page"
            if sid in corpus_papers
            else no_pdf_pages
        )
        if paper_no_pdf and str(p.get("location_type") or "").lower() == "pdf_page":
            add_issue(
                "ERROR",
                "dim1_provenance_and_metadata_isolation",
                "FABRICATED_PDF_PAGE_LOCATION_TYPE",
                f"Paper '{sid}' sets location_type='pdf_page', but this paper has no PDF page numbers.",
                target_id=sid,
                fix_hint="Set location_type='jats_paragraph_id' and cite exact JATS paragraph_id.",
            )

    # Check graph_metadata for fabricated PDF page markers
    gm = kg.get("graph_metadata") or {}
    if no_pdf_pages:
        if str(gm.get("location_type") or "").lower() == "pdf_page":
            add_issue(
                "ERROR",
                "dim1_provenance_and_metadata_isolation",
                "FABRICATED_PDF_PAGE_LOCATION_TYPE",
                "graph_metadata.location_type is 'pdf_page' while no_pdf_pages=true.",
                target_id="graph_metadata",
                fix_hint="Set graph_metadata.location_type='jats_paragraph_id'.",
            )
        if gm.get("no_pdf_pages") is False:
            add_issue(
                "ERROR",
                "dim1_provenance_and_metadata_isolation",
                "FALSE_PDF_PAGES_FLAG",
                "graph_metadata.no_pdf_pages is false, contradicting corpus_index.no_pdf_pages=true.",
                target_id="graph_metadata",
            )

    # Helper to check PDF page fabrication on any evidence ref or object
    def check_no_pdf_page_fabrication(obj: Dict[str, Any], tid: str, enforce: Optional[bool] = None) -> None:
        if enforce is None:
            enforce = no_pdf_pages
        if not enforce:
            return
        if str(obj.get("location_type") or "").lower() == "pdf_page":
            add_issue(
                "ERROR",
                "dim1_provenance_and_metadata_isolation",
                "FABRICATED_PDF_PAGE_LOCATION_TYPE",
                f"Object '{tid}' claims location_type='pdf_page' on a bundle without PDF pages.",
                target_id=tid,
                fix_hint="Change location_type to 'jats_paragraph_id' and remove any pdf_page/page fields.",
            )
        for pfield in ("pdf_page", "page", "page_number", "pdf_page_num"):
            if obj.get(pfield) is not None and str(obj.get(pfield)).strip() != "":
                add_issue(
                    "ERROR",
                    "dim1_provenance_and_metadata_isolation",
                    "FABRICATED_PDF_PAGE_FIELD",
                    f"Object '{tid}' sets fabricated '{pfield}={obj.get(pfield)}' on a bundle with no PDF page numbers!",
                    target_id=tid,
                    fix_hint=f"Delete '{pfield}' and anchor strictly using JATS paragraph_id.",
                )
        for tfield in ("paragraph_id", "location_note", "notes", "evidence_note"):
            val = obj.get(tfield)
            if isinstance(val, str) and detect_fabricated_pdf_page_markers(val):
                add_issue(
                    "ERROR",
                    "dim1_provenance_and_metadata_isolation",
                    "FABRICATED_PDF_PAGE_TEXT",
                    f"Object '{tid}' field '{tfield}' contains fabricated PDF page text: '{val[:100]}'.",
                    target_id=tid,
                    fix_hint="Replace fabricated PDF page claims with authentic JATS paragraph_id anchors.",
                )

    # =========================================================================
    # DIMENSION 2 + 5 + 6: Nodes & Edges Verification
    # =========================================================================
    nodes = kg.get("nodes") if isinstance(kg.get("nodes"), list) else []
    edges = kg.get("edges") if isinstance(kg.get("edges"), list) else []

    if not nodes:
        add_issue(
            "ERROR",
            "dim6_graph_structural_integrity",
            "EMPTY_NODES",
            "Knowledge graph contains zero nodes.",
            fix_hint="Extract grounded entities from both papers before auditing.",
        )
    if not edges:
        add_issue(
            "ERROR",
            "dim6_graph_structural_integrity",
            "EMPTY_EDGES",
            "Knowledge graph contains zero edges.",
            fix_hint="Extract evidence-grounded relations between nodes before auditing.",
        )

    valid_entity_types = set(ontology["entity_types"].keys())
    valid_relation_types = set(ontology["relation_types"].keys())
    valid_attributions = set(ontology["attribution_values"])
    valid_strengths = set(ontology["evidence_strength_values"])
    forbidden_strengths = set(ontology.get("forbidden_cooccurrence_strength_values", []))

    nodes_by_id: Dict[str, Dict[str, Any]] = {}
    node_sids: Dict[str, Set[str]] = defaultdict(set)
    node_identities: Dict[str, Set[str]] = defaultdict(set)
    edge_sids: Dict[str, Set[str]] = defaultdict(set)
    covered_sids_nodes: Set[str] = set()
    covered_sids_edges: Set[str] = set()
    node_degree: Dict[str, int] = defaultdict(int)

    absent_modality_patterns = [
        r"\b(?:extracted|inferred|measured|read)\s+from\s+(?:image\s+pixels|figure\s+pixels|supplementary\s+(?:file|table|excel|csv|data)|raw\s+(?:clinical|experimental)\s+data)\b",
        r"从(?:图像像素|图片像素|补充附件|原始临床数据|原始实验数据)(?:中)?(?:推断|读取|测得|提取)",
    ]

    def check_absent_modality(text: str, tid: str) -> None:
        if not text:
            return
        for pat in absent_modality_patterns:
            if re.search(pat, text, flags=re.IGNORECASE):
                add_issue(
                    "ERROR",
                    "dim8_unreported_and_absent_modality_honesty",
                    "ABSENT_MODALITY_FABRICATION",
                    f"Object '{tid}' claims to infer/extract data from absent image pixels, supplementary files, or raw data: '{text[:140]}'.",
                    target_id=tid,
                    fix_hint="Remove ungrounded inferences from absent modalities; document them under unreported_items instead.",
                )

    def verify_refs(obj: Dict[str, Any], tid: str, kind: str) -> Tuple[Set[str], Set[str], List[str]]:
        refs = _normalize_evidence_refs(obj)
        sids_found: Set[str] = set()
        idents_found: Set[str] = set()
        grounded_texts: List[str] = []
        check_no_pdf_page_fabrication(obj, tid)

        if not refs:
            add_issue(
                "ERROR",
                "dim1_provenance_and_metadata_isolation",
                f"{kind.upper()}_MISSING_EVIDENCE_REFS",
                f"{kind.capitalize()} '{tid}' has no evidence_refs binding it to source_id + paragraph_id + evidence_quote.",
                target_id=tid,
                fix_hint="Add at least one evidence_ref with valid source_id, paragraph_id, location_type, and verbatim evidence_quote.",
            )
            return sids_found, idents_found, grounded_texts

        for r_idx, ref in enumerate(refs):
            ref_label = f"{tid}.evidence_refs[{r_idx}]"
            sid = str(ref.get("source_id") or "").strip()
            pid = str(ref.get("paragraph_id") or "").strip()
            quote = str(ref.get("evidence_quote") or "").strip()
            loc_type = str(ref.get("location_type") or "").strip()

            ref_no_pdf = (
                str(corpus_papers[sid].get("location_type") or "").lower() != "pdf_page"
                if sid in corpus_papers
                else no_pdf_pages
            )
            check_no_pdf_page_fabrication(ref, ref_label, enforce=ref_no_pdf)

            if not sid or not pid:
                add_issue(
                    "ERROR",
                    "dim1_provenance_and_metadata_isolation",
                    "INCOMPLETE_PROVENANCE_REF",
                    f"{ref_label} is missing source_id ('{sid}') or paragraph_id ('{pid}').",
                    target_id=tid,
                )
                continue

            if ref_no_pdf and loc_type and loc_type not in ("jats_paragraph_id", "xml_element_id", "markdown_section_paragraph", "plain_text_paragraph"):
                if loc_type == "pdf_page":
                    pass  # Already flagged above
                else:
                    add_issue(
                        "WARNING",
                        "dim1_provenance_and_metadata_isolation",
                        "UNEXPECTED_LOCATION_TYPE",
                        f"{ref_label} uses location_type='{loc_type}' instead of 'jats_paragraph_id'.",
                        target_id=tid,
                    )

            pkey = f"{sid}::{pid}"
            para = paragraphs_by_key.get(pkey)
            if not para:
                add_issue(
                    "ERROR",
                    "dim2_verbatim_quote_grounding",
                    "INVALID_SOURCE_OR_PARAGRAPH_ID",
                    f"{ref_label} points to non-existent (source_id='{sid}', paragraph_id='{pid}') in corpus_index.json.",
                    target_id=tid,
                    fix_hint="Use exact [source_id | paragraph_id] IDs from work/reading/<source_id>.md.",
                )
                continue

            sids_found.add(sid)
            idents_found.add(sid_to_paper_identity.get(sid, sid))
            if quote:
                grounded_texts.append(quote)
            for p_fld in ("text", "xml_plain_text", "xml_marked_text"):
                if para.get(p_fld):
                    grounded_texts.append(str(para[p_fld]))

            ok, match_mode = quote_matches_paragraph(
                quote,
                para.get("text", ""),
                xml_annotated_text=para.get("xml_marked_text"),
                xml_plain_text=para.get("xml_plain_text"),
            )
            if not ok:
                excerpt = (para.get("text") or "")[:180]
                add_issue(
                    "ERROR",
                    "dim2_verbatim_quote_grounding",
                    "UNGROUNDED_EVIDENCE_QUOTE",
                    f"{ref_label} quote ('{quote[:100]}') not found verbatim in [{sid} | {pid}] ({match_mode}). Paragraph excerpt: '{excerpt}'",
                    target_id=tid,
                    fix_hint=f"Replace evidence_quote with an exact verbatim substring from [{sid} | {pid}].",
                )

        return sids_found, idents_found, grounded_texts

    # --- Audit Nodes ---
    for idx, node in enumerate(nodes):
        if not isinstance(node, dict):
            add_issue("ERROR", "dim6_graph_structural_integrity", "INVALID_NODE_OBJECT", f"Node at index {idx} is not an object.")
            continue
        nid = str(node.get("node_id") or "").strip()
        if not nid:
            add_issue("ERROR", "dim6_graph_structural_integrity", "MISSING_NODE_ID", f"Node at index {idx} missing node_id.")
            continue
        if nid in nodes_by_id:
            add_issue("ERROR", "dim6_graph_structural_integrity", "DUPLICATE_NODE_ID", f"Duplicate node_id '{nid}'.", target_id=nid)
        nodes_by_id[nid] = node

        label = str(node.get("canonical_name") or node.get("label") or "").strip()
        if not label:
            add_issue("ERROR", "dim6_graph_structural_integrity", "MISSING_NODE_NAME", f"Node '{nid}' missing canonical_name.", target_id=nid)

        etype = str(node.get("entity_type") or "").strip()
        if etype not in valid_entity_types:
            add_issue(
                "ERROR",
                "dim5_ontology_attribution_and_evidence_strength",
                "INVALID_ENTITY_TYPE",
                f"Node '{nid}' has entity_type='{etype}' not in controlled ontology {sorted(valid_entity_types)}.",
                target_id=nid,
            )

        attr = str(node.get("attribution") or "").strip()
        if attr not in valid_attributions:
            add_issue(
                "ERROR",
                "dim5_ontology_attribution_and_evidence_strength",
                "INVALID_ATTRIBUTION",
                f"Node '{nid}' has attribution='{attr}' not in {sorted(valid_attributions)}.",
                target_id=nid,
            )

        check_absent_modality(str(node.get("notes") or "") + " " + str(node.get("description") or ""), nid)

        sids, idents, _ = verify_refs(node, nid, "node")
        node_sids[nid] = sids
        node_identities[nid] = idents
        covered_sids_nodes.update(sids)

        if node.get("cross_paper") is True and len(idents) < 2:
            add_issue(
                "ERROR",
                "dim3_cross_paper_coverage_and_multiformat_guard",
                "FAKE_CROSS_PAPER_CLAIM",
                f"Node '{nid}' is marked cross_paper=true but cites only {len(idents)} independent paper(s): {sorted(sids)}.",
                target_id=nid,
                fix_hint="Set cross_paper=false unless supported by evidence_refs from >=2 distinct independent source_ids.",
            )

    # --- Audit Edges ---
    edges_by_id: Dict[str, Dict[str, Any]] = {}
    seen_edge_signatures: Set[Tuple[str, str, str, str, str, str, str]] = set()
    quantitative_edges_by_pair: Dict[Tuple[str, str], List[Dict[str, Any]]] = defaultdict(list)
    num_checked_edges = 0
    num_checked_numbers = 0
    num_matched_numbers = 0
    num_unmatched_count = 0
    num_unmatched_details: List[Dict[str, Any]] = []

    for idx, edge in enumerate(edges):
        if not isinstance(edge, dict):
            add_issue("ERROR", "dim6_graph_structural_integrity", "INVALID_EDGE_OBJECT", f"Edge at index {idx} is not an object.")
            continue
        eid = str(edge.get("edge_id") or "").strip()
        if not eid:
            add_issue("ERROR", "dim6_graph_structural_integrity", "MISSING_EDGE_ID", f"Edge at index {idx} missing edge_id.")
            continue
        if eid in edges_by_id:
            add_issue("ERROR", "dim6_graph_structural_integrity", "DUPLICATE_EDGE_ID", f"Duplicate edge_id '{eid}'.", target_id=eid)
        edges_by_id[eid] = edge

        src_nid = str(edge.get("source_node_id") or "").strip()
        tgt_nid = str(edge.get("target_node_id") or "").strip()
        if src_nid not in nodes_by_id:
            add_issue(
                "ERROR",
                "dim6_graph_structural_integrity",
                "DANGLING_EDGE_ENDPOINT",
                f"Edge '{eid}' source_node_id '{src_nid}' does not exist in nodes.",
                target_id=eid,
            )
        else:
            node_degree[src_nid] += 1
        if tgt_nid not in nodes_by_id:
            add_issue(
                "ERROR",
                "dim6_graph_structural_integrity",
                "DANGLING_EDGE_ENDPOINT",
                f"Edge '{eid}' target_node_id '{tgt_nid}' does not exist in nodes.",
                target_id=eid,
            )
        else:
            node_degree[tgt_nid] += 1

        rtype = str(edge.get("relation_type") or "").strip()
        if rtype not in valid_relation_types:
            add_issue(
                "ERROR",
                "dim5_ontology_attribution_and_evidence_strength",
                "INVALID_RELATION_TYPE",
                f"Edge '{eid}' has relation_type='{rtype}' not in controlled ontology {sorted(valid_relation_types)}.",
                target_id=eid,
            )

        attr = str(edge.get("attribution") or "").strip()
        if attr not in valid_attributions:
            add_issue(
                "ERROR",
                "dim5_ontology_attribution_and_evidence_strength",
                "INVALID_ATTRIBUTION",
                f"Edge '{eid}' has attribution='{attr}' not in {sorted(valid_attributions)}.",
                target_id=eid,
            )

        strength = str(edge.get("evidence_strength") or "").strip()
        if strength in forbidden_strengths:
            add_issue(
                "ERROR",
                "dim5_ontology_attribution_and_evidence_strength",
                "COOCCURRENCE_ONLY_RELATION_REJECTED",
                f"Edge '{eid}' uses forbidden evidence_strength='{strength}'; co-occurrence without explicit relation evidence must not be added as a graph edge.",
                target_id=eid,
            )
        elif strength not in valid_strengths:
            add_issue(
                "ERROR",
                "dim5_ontology_attribution_and_evidence_strength",
                "INVALID_EVIDENCE_STRENGTH",
                f"Edge '{eid}' has evidence_strength='{strength}' not in {sorted(valid_strengths)}.",
                target_id=eid,
            )

        if attr == "speculative_hypothesis" and strength in ("direct_experimental", "quantitative_comparison"):
            add_issue(
                "ERROR",
                "dim5_ontology_attribution_and_evidence_strength",
                "SPECULATION_LABELED_AS_DIRECT_EVIDENCE",
                f"Edge '{eid}' has attribution='speculative_hypothesis' but evidence_strength='{strength}'. Speculation cannot be labeled direct experimental/quantitative evidence!",
                target_id=eid,
                fix_hint="Change evidence_strength to 'indirect_inference' or 'qualitative_observation', or verify attribution.",
            )

        if attr == "cited_prior_work" and strength == "direct_experimental":
            add_issue(
                "WARNING",
                "dim5_ontology_attribution_and_evidence_strength",
                "CITED_WORK_LABELED_DIRECT_EXPERIMENTAL",
                f"Edge '{eid}' is attributed to 'cited_prior_work' yet labeled 'direct_experimental'; confirm whether the current paper itself executed the experiment.",
                target_id=eid,
            )

        check_absent_modality(str(edge.get("notes") or "") + " " + str(edge.get("conditions") or ""), eid)

        sids, idents, edge_grounded_texts = verify_refs(edge, eid, "edge")
        edge_sids[eid] = sids
        covered_sids_edges.update(sids)

        # Lightweight numeric traceability check on edge['quantitative_value']
        qval_raw = edge.get("quantitative_value")
        if qval_raw is not None and str(qval_raw).strip() and edge_grounded_texts:
            ok_num, unmatched_toks, checked_cnt = verify_quantitative_value_traceability(qval_raw, edge_grounded_texts)
            if checked_cnt > 0:
                num_checked_edges += 1
                num_checked_numbers += checked_cnt
                num_matched_numbers += checked_cnt - len(unmatched_toks)
                if not ok_num:
                    num_unmatched_count += len(unmatched_toks)
                    num_unmatched_details.append({
                        "edge_id": eid,
                        "quantitative_value": str(qval_raw),
                        "unmatched_tokens": unmatched_toks,
                    })
                    add_issue(
                        "WARNING",
                        "dim2_verbatim_quote_grounding",
                        "UNTRACED_QUANTITATIVE_VALUE",
                        f"Edge '{eid}' quantitative_value='{qval_raw}' contains number(s) {unmatched_toks} not traced to grounded quotes/paragraphs.",
                        target_id=eid,
                        fix_hint="Verify quantitative_value against the cited source paragraph/XML text (scientific notation, rounding, and Unicode minus are supported).",
                    )

        if edge.get("cross_paper") is True and len(idents) < 2:
            add_issue(
                "ERROR",
                "dim3_cross_paper_coverage_and_multiformat_guard",
                "FAKE_CROSS_PAPER_CLAIM",
                f"Edge '{eid}' is marked cross_paper=true but cites only {len(idents)} independent paper(s): {sorted(sids)}.",
                target_id=eid,
                fix_hint="Set cross_paper=false unless grounded in >=2 distinct independent source_ids.",
            )

        cond_str = normalize_whitespace(str(edge.get("conditions") or ""))
        if rtype in valid_relation_types and ontology["relation_types"][rtype].get("requires_condition_when_quantitative"):
            if (edge.get("quantitative_value") or strength == "quantitative_comparison") and not cond_str:
                add_issue(
                    "WARNING",
                    "dim5_ontology_attribution_and_evidence_strength",
                    "MISSING_CONDITION_ON_QUANTITATIVE_EDGE",
                    f"Quantitative '{rtype}' edge '{eid}' lacks explicit 'conditions' (temperature/dataset/cohort/baseline).",
                    target_id=eid,
                )

        # Duplicate edge signature check (includes quantitative_value and attribution to avoid false positives)
        qval_sig = "" if qval_raw is None else normalize_whitespace(str(qval_raw)).lower()
        sig = (src_nid, rtype, tgt_nid, ",".join(sorted(sids)), cond_str.lower(), qval_sig, attr)
        if sig in seen_edge_signatures:
            add_issue(
                "ERROR",
                "dim6_graph_structural_integrity",
                "DUPLICATE_EDGE",
                f"Duplicate edge '{eid}' repeats ({src_nid} -[{rtype}]-> {tgt_nid}) under identical source, conditions, quantitative_value, and attribution.",
                target_id=eid,
            )
        seen_edge_signatures.add(sig)

        if edge.get("quantitative_value") is not None and src_nid and tgt_nid:
            quantitative_edges_by_pair[(src_nid, tgt_nid)].append(edge)

    # Orphan node check
    for nid in nodes_by_id:
        if node_degree[nid] == 0:
            add_issue(
                "WARNING",
                "dim6_graph_structural_integrity",
                "ORPHAN_NODE",
                f"Node '{nid}' has degree 0 (no connected edges).",
                target_id=nid,
            )

    # =========================================================================
    # DIMENSION 3: Independent Multi-Paper Coverage Check
    # =========================================================================
    if len(independent_sids) >= 2:
        for sid in independent_sids:
            if sid not in covered_sids_nodes:
                add_issue(
                    "ERROR",
                    "dim3_cross_paper_coverage_and_multiformat_guard",
                    "MISSING_INDEPENDENT_PAPER_COVERAGE",
                    f"Independent paper '{sid}' has ZERO grounded nodes in the knowledge graph.",
                    target_id=sid,
                    fix_hint=f"Extract entities from paper '{sid}' and bind them with exact source_id='{sid}' and paragraph_id.",
                )
            if sid not in covered_sids_edges:
                add_issue(
                    "ERROR",
                    "dim3_cross_paper_coverage_and_multiformat_guard",
                    "MISSING_INDEPENDENT_PAPER_COVERAGE",
                    f"Independent paper '{sid}' has ZERO grounded edges in the knowledge graph.",
                    target_id=sid,
                    fix_hint=f"Extract evidence-grounded relations from paper '{sid}'.",
                )

    # =========================================================================
    # DIMENSION 4: Entity Alignment (Merge) & Non-Merge Conflict Discipline
    # =========================================================================
    merge_decisions = kg.get("merge_decisions") if isinstance(kg.get("merge_decisions"), list) else []
    non_merge_decisions = kg.get("non_merge_decisions") if isinstance(kg.get("non_merge_decisions"), list) else []
    valid_merge_types = set(ontology["merge_decision_types"])
    valid_non_merge_codes = set(ontology["non_merge_reason_codes"])

    merged_node_ids: Set[str] = set()
    for m_idx, md in enumerate(merge_decisions):
        if not isinstance(md, dict):
            continue
        mid = str(md.get("decision_id") or f"merge_{m_idx + 1}")
        cnid = str(md.get("canonical_node_id") or "").strip()
        if cnid not in nodes_by_id:
            add_issue(
                "ERROR",
                "dim4_alignment_and_non_merge_discipline",
                "INVALID_MERGE_CANONICAL_NODE",
                f"merge_decision '{mid}' references non-existent canonical_node_id '{cnid}'.",
                target_id=mid,
            )
            continue
        merged_node_ids.add(cnid)
        cnode = nodes_by_id[cnid]
        if cnode.get("entity_type") == "Finding_Claim":
            add_issue(
                "ERROR",
                "dim4_alignment_and_non_merge_discipline",
                "UNLAWFUL_OVER_MERGE",
                f"merge_decision '{mid}' unlawfully merges Finding_Claim node '{cnid}'. Findings across papers must NEVER be collapsed into one node!",
                target_id=mid,
            )
        mtype = str(md.get("merge_type") or "").strip()
        if mtype not in valid_merge_types:
            add_issue(
                "ERROR",
                "dim4_alignment_and_non_merge_discipline",
                "INVALID_MERGE_TYPE",
                f"merge_decision '{mid}' has invalid merge_type='{mtype}' (expected one of {sorted(valid_merge_types)}).",
                target_id=mid,
            )
        rationale = normalize_whitespace(str(md.get("rationale") or md.get("merge_basis") or ""))
        if len(rationale) < 10:
            add_issue(
                "ERROR",
                "dim4_alignment_and_non_merge_discipline",
                "MISSING_MERGE_RATIONALE",
                f"merge_decision '{mid}' lacks an explicit merge rationale/basis.",
                target_id=mid,
            )
        msids = [str(s) for s in (md.get("source_ids") or []) if str(s) in corpus_papers]
        m_idents = {sid_to_paper_identity.get(s, s) for s in msids}
        if len(m_idents) < 2 and len(node_identities.get(cnid, set())) < 2:
            add_issue(
                "ERROR",
                "dim3_cross_paper_coverage_and_multiformat_guard",
                "FAKE_CROSS_PAPER_MERGE",
                f"merge_decision '{mid}' claims cross-paper merge on '{cnid}' but has <2 distinct independent papers.",
                target_id=mid,
            )

    # Validate non_merge_decisions and collect guarded pairs
    guarded_node_pairs: Set[Tuple[str, str]] = set()
    guarded_terms: Set[str] = set()
    for nm_idx, nmd in enumerate(non_merge_decisions):
        if not isinstance(nmd, dict):
            continue
        nmid = str(nmd.get("decision_id") or f"non_merge_{nm_idx + 1}")
        rcode = str(nmd.get("reason_code") or "").strip()
        if rcode not in valid_non_merge_codes:
            add_issue(
                "ERROR",
                "dim4_alignment_and_non_merge_discipline",
                "INVALID_NON_MERGE_REASON_CODE",
                f"non_merge_decision '{nmid}' has invalid reason_code='{rcode}' (expected one of {sorted(valid_non_merge_codes)}).",
                target_id=nmid,
            )
        rationale = normalize_whitespace(str(nmd.get("rationale") or nmd.get("reason") or ""))
        if len(rationale) < 10:
            add_issue(
                "ERROR",
                "dim4_alignment_and_non_merge_discipline",
                "MISSING_NON_MERGE_RATIONALE",
                f"non_merge_decision '{nmid}' lacks an explicit rationale explaining why candidates must NOT be merged.",
                target_id=nmid,
            )
        pair_ids = [str(x).strip() for x in (nmd.get("node_ids") or []) if str(x).strip()]
        if len(pair_ids) >= 2:
            if pair_ids[0] == pair_ids[1]:
                add_issue(
                    "ERROR",
                    "dim4_alignment_and_non_merge_discipline",
                    "NON_MERGE_CANDIDATES_COLLAPSED",
                    f"non_merge_decision '{nmid}' lists the SAME node_id '{pair_ids[0]}' twice — candidates were accidentally collapsed!",
                    target_id=nmid,
                )
            for pid_item in pair_ids:
                if pid_item not in nodes_by_id:
                    add_issue(
                        "ERROR",
                        "dim4_alignment_and_non_merge_discipline",
                        "INVALID_NON_MERGE_NODE_ID",
                        f"non_merge_decision '{nmid}' references unknown node_id '{pid_item}'.",
                        target_id=nmid,
                    )
            for i in range(len(pair_ids)):
                for j in range(i + 1, len(pair_ids)):
                    a, b = sorted([pair_ids[i], pair_ids[j]])
                    guarded_node_pairs.add((a, b))
        term_raw = str(nmd.get("shared_surface_term") or "")
        term = canonical_key(term_raw)
        if term:
            guarded_terms.add(term)
            for tok in _content_tokens(term_raw):
                guarded_terms.add(tok)

    # Detect cross-paper instance-sensitive nodes sharing specific terms that lack a non_merge_decision
    instance_types = {k for k, v in ontology["entity_types"].items() if v.get("instance_specific")}
    if len(independent_sids) >= 2:
        node_list = list(nodes_by_id.values())
        detected_unguarded_pairs: List[Tuple[str, str, Set[str], str]] = []
        for i in range(len(node_list)):
            for j in range(i + 1, len(node_list)):
                na, nb = node_list[i], node_list[j]
                etype = str(na.get("entity_type") or "")
                if etype != str(nb.get("entity_type") or ""):
                    continue
                if etype not in instance_types or etype == "Finding_Claim":
                    continue
                ida, idb = str(na["node_id"]), str(nb["node_id"])
                sids_a, sids_b = node_sids.get(ida, set()), node_sids.get(idb, set())
                # Require disjoint paper sets (never compare cross-paper node against single-paper node sharing a paper)
                if not sids_a or not sids_b or not sids_a.isdisjoint(sids_b):
                    continue
                name_a = str(na.get("canonical_name") or "")
                name_b = str(nb.get("canonical_name") or "")
                shared_toks = _shared_content_tokens(name_a, name_b)
                if shared_toks:
                    pair_key = tuple(sorted([ida, idb]))
                    if pair_key not in guarded_node_pairs and not any(tok in guarded_terms for tok in shared_toks):
                        # Hard ERROR for Material/Dataset_Cohort sharing specific domain tokens (and identical Condition names);
                        # WARNING for loose word overlap on Condition pairs.
                        if etype == "Condition" and canonical_key(name_a) != canonical_key(name_b):
                            sev = "WARNING"
                        else:
                            sev = "ERROR"
                        detected_unguarded_pairs.append((ida, idb, shared_toks, sev))

        for ida, idb, toks, sev in detected_unguarded_pairs:
            add_issue(
                sev,
                "dim4_alignment_and_non_merge_discipline",
                "MISSING_NON_MERGE_DECISION",
                f"Cross-paper instance nodes '{ida}' ('{nodes_by_id[ida].get('canonical_name')}') and '{idb}' ('{nodes_by_id[idb].get('canonical_name')}') share core term(s) {sorted(toks)} across disjoint papers but lack an explicit entry in non_merge_decisions.",
                target_id=f"{ida}::{idb}",
                fix_hint="Add a non_merge_decisions entry explaining why these physical samples/datasets/conditions are kept separate.",
            )

        # Also check if corpus had cross-paper non-merge risk candidates but non_merge_decisions is completely empty
        align_path = work_dir / "alignment_candidates.json"
        if align_path.exists() and not non_merge_decisions and not detected_unguarded_pairs:
            align_data = read_json(align_path)
            if align_data.get("non_merge_risk_candidates"):
                add_issue(
                    "WARNING",
                    "dim4_alignment_and_non_merge_discipline",
                    "EMPTY_NON_MERGE_DECISIONS",
                    f"alignment_candidates.json flagged {len(align_data['non_merge_risk_candidates'])} cross-paper non-merge risk candidate(s), yet kg.non_merge_decisions is empty.",
                    fix_hint="Inspect alignment_candidates.json and document explicit non_merge_decisions for any distinct samples, cohorts, or conditions sharing generic terms.",
                )

    # Check quantitative edges collapsing distinct values across papers without separate conditions
    for (sn, tn), qedges in quantitative_edges_by_pair.items():
        if len(qedges) >= 2:
            vals = {str(e.get("quantitative_value")).strip() for e in qedges}
            conds = {normalize_whitespace(str(e.get("conditions") or "")).lower() for e in qedges}
            sids_union = set().union(*(edge_sids.get(str(e.get("edge_id")), set()) for e in qedges))
            if len(vals) >= 2 and len(sids_union) >= 2 and ("" in conds or len(conds) < 2):
                add_issue(
                    "WARNING",
                    "dim4_alignment_and_non_merge_discipline",
                    "CONFLICTING_QUANTITATIVE_VALUES_LACK_CONDITIONS",
                    f"Multiple papers report differing quantitative values {sorted(vals)} between '{sn}' and '{tn}' without distinguishing experimental conditions on each edge.",
                    target_id=f"{sn}->{tn}",
                )

    # =========================================================================
    # DIMENSION 7: Query Coverage & Grounding Audit
    # =========================================================================
    qr_data: Optional[Dict[str, Any]] = None
    if query_results_path and query_results_path.exists():
        qr_data = read_json(query_results_path)
    elif isinstance(kg.get("executed_queries"), list) and kg["executed_queries"]:
        qr_data = {"queries": kg["executed_queries"]}

    if qr_data is not None:
        qlist = qr_data.get("queries") if isinstance(qr_data.get("queries"), list) else []
        if len(qlist) < 3:
            add_issue(
                "ERROR",
                "dim7_query_coverage_and_grounding",
                "INSUFFICIENT_EXECUTED_QUERIES",
                f"Only {len(qlist)} executed query(ies) found; requirement mandates >= 3 real executed queries.",
                fix_hint="Run query_kg.py run-default-suite to execute >= 4 grounded scientific queries.",
            )
        has_gap_honesty = False
        for q in qlist:
            qid = str(q.get("query_id") or "query")
            status = str(q.get("answer_status") or "")
            if status == "undetermined_or_unreported" or q.get("undetermined_or_unreported"):
                has_gap_honesty = True
            sub = q.get("result_subgraph") or {}
            for nid in sub.get("node_ids", []):
                if nid not in nodes_by_id:
                    add_issue(
                        "ERROR",
                        "dim7_query_coverage_and_grounding",
                        "QUERY_REFERENCES_UNKNOWN_NODE",
                        f"Query '{qid}' result_subgraph references non-existent node_id '{nid}'.",
                        target_id=qid,
                    )
            for eid in sub.get("edge_ids", []):
                if eid not in edges_by_id:
                    add_issue(
                        "ERROR",
                        "dim7_query_coverage_and_grounding",
                        "QUERY_REFERENCES_UNKNOWN_EDGE",
                        f"Query '{qid}' result_subgraph references non-existent edge_id '{eid}'.",
                        target_id=qid,
                    )
            if status in ("answered", "partially_answered", "conflicting_evidence"):
                if not q.get("supporting_evidence"):
                    add_issue(
                        "ERROR",
                        "dim7_query_coverage_and_grounding",
                        "QUERY_MISSING_SUPPORTING_EVIDENCE",
                        f"Query '{qid}' status='{status}' but has empty supporting_evidence.",
                        target_id=qid,
                    )
        if not has_gap_honesty:
            add_issue(
                "WARNING",
                "dim7_query_coverage_and_grounding",
                "QUERY_SUITE_NO_UNREPORTED_GAP_NOTES",
                "No executed query explicitly recorded undetermined_or_unreported boundaries.",
            )
    elif require_queries:
        add_issue(
            "ERROR",
            "dim7_query_coverage_and_grounding",
            "MISSING_QUERY_RESULTS",
            "require_queries=True but query_results.json was not found.",
            fix_hint="Run query_kg.py before final strict audit.",
        )

    # =========================================================================
    # DIMENSION 8: Unreported & Conflict Disclosure Completeness
    # =========================================================================
    conflicts_list = kg.get("conflicts_and_uncertainties") or []
    unreported_list = kg.get("unreported_items") or []
    if not conflicts_list and not unreported_list:
        add_issue(
            "WARNING",
            "dim8_unreported_and_absent_modality_honesty",
            "NO_UNCERTAINTY_OR_UNREPORTED_DISCLOSURE",
            "Both conflicts_and_uncertainties and unreported_items are empty; scientific bundles almost always have unreported parameters or absent-modality limits.",
        )

    passed = len(errors) == 0
    kg_sha256 = sha256_file(kg_path) if kg_path.exists() else None
    qr_sha256 = sha256_file(query_results_path) if (query_results_path and query_results_path.exists()) else None
    numeric_traceability: Dict[str, Any] = {
        "status": "pass" if num_unmatched_count == 0 else "fail",
        "checked_edges": num_checked_edges,
        "checked_numbers": num_checked_numbers,
        "matched_numbers": num_matched_numbers,
        "unmatched_count": num_unmatched_count,
        "unmatched_details": num_unmatched_details[:20],
    }
    report: Dict[str, Any] = {
        "schema_version": "1.0.0",
        "audited_at_utc": utc_now_iso(),
        "kg_path": str(kg_path),
        "kg_sha256": kg_sha256,
        "query_results_sha256": qr_sha256,
        "corpus_index_path": str(corpus_index_path),
        "passed": passed,
        "error_count": len(errors),
        "warning_count": len(warnings),
        "summary_metrics": {
            "independent_papers_in_corpus": len(independent_sids),
            "papers_covered_by_nodes": len(covered_sids_nodes),
            "papers_covered_by_edges": len(covered_sids_edges),
            "node_count": len(nodes_by_id),
            "edge_count": len(edges_by_id),
            "merge_decision_count": len(merge_decisions),
            "non_merge_decision_count": len(non_merge_decisions),
            "conflicts_and_uncertainties_count": len(conflicts_list),
            "unreported_items_count": len(unreported_list),
            "no_pdf_pages": no_pdf_pages,
            "numeric_checked_edges": num_checked_edges,
            "numeric_unmatched_count": num_unmatched_count,
        },
        "numeric_traceability": numeric_traceability,
        "dimension_breakdown": dim_status,
        "errors": errors,
        "warnings": warnings,
    }

    write_json(work_dir / "audit_report.json", report)
    write_text_utf8(work_dir / "audit_report.md", _render_audit_markdown(report))
    return report


def _render_audit_markdown(report: Dict[str, Any]) -> str:
    lines: List[str] = [
        "# Knowledge Graph 8-Dimension Deterministic Audit Report",
        "",
        f"- **Status**: `{'PASS' if report['passed'] else 'FAIL'}`",
        f"- **Errors**: `{report['error_count']}` | **Warnings**: `{report['warning_count']}`",
        f"- **Timestamp (UTC)**: `{report['audited_at_utc']}`",
        "",
        "## Summary Metrics",
        "",
        "| Metric | Value |",
        "| --- | --- |",
    ]
    for k, v in report["summary_metrics"].items():
        lines.append(f"| `{k}` | `{v}` |")

    lines.extend(["", "## Dimension Breakdown", "", "| Dimension | Errors | Warnings |", "| --- | --- | --- |"])
    for dim, counts in report["dimension_breakdown"].items():
        lines.append(f"| `{dim}` | `{counts['errors']}` | `{counts['warnings']}` |")

    if report["errors"]:
        lines.extend(["", "## Errors (Must Fix Before Export)", ""])
        for i, err in enumerate(report["errors"], 1):
            lines.append(f"{i}. **`[{err['code']}]`** (`{err['dimension']}`, target=`{err.get('target_id')}`): {err['message']}")
            if err.get("fix_hint"):
                lines.append(f"   - *Fix*: {err['fix_hint']}")

    if report["warnings"]:
        lines.extend(["", "## Warnings (Review Recommended)", ""])
        for i, wrn in enumerate(report["warnings"], 1):
            lines.append(f"{i}. **`[{wrn['code']}]`** (`{wrn['dimension']}`, target=`{wrn.get('target_id')}`): {wrn['message']}")

    return "\n".join(lines) + "\n"


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Run 8-dimension deterministic audit on a Knowledge Graph.")
    parser.add_argument("--kg", type=Path, required=True, help="Path to kg_draft.json or knowledge_graph.json")
    parser.add_argument("--corpus-index", type=Path, default=DEFAULT_WORK_DIR / "corpus_index.json")
    parser.add_argument("--work-dir", type=Path, default=DEFAULT_WORK_DIR)
    parser.add_argument("--query-results", type=Path, default=None)
    parser.add_argument("--require-queries", action="store_true")
    parser.add_argument("--strict", action="store_true", help="Exit with code 1 if any ERROR exists.")
    args = parser.parse_args(argv)

    rep = run_audit(
        kg_path=args.kg,
        corpus_index_path=args.corpus_index,
        work_dir=args.work_dir,
        query_results_path=args.query_results,
        require_queries=args.require_queries,
    )
    print(
        f"[audit] status={'PASS' if rep['passed'] else 'FAIL'} "
        f"errors={rep['error_count']} warnings={rep['warning_count']} "
        f"nodes={rep['summary_metrics']['node_count']} edges={rep['summary_metrics']['edge_count']}"
    )
    for err in rep["errors"][:20]:
        print(f"  [ERROR][{err['code']}] ({err.get('target_id')}): {err['message']}")
    if args.strict and not rep["passed"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
