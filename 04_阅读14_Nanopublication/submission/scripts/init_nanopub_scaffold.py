#!/usr/bin/env python3
"""Stage 1C: Identify ranked candidate claim sentences and initialize nanopubs_draft.json."""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

sys.dont_write_bytecode = True

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common import (  # noqa: E402
    NOT_REPORTED,
    SCHEMA_VERSION,
    extract_numeric_tokens,
    load_predicate_vocabulary,
    read_json,
    utc_now_iso,
    write_json_atomic,
)

# Transparent scientific claim-signal detectors
QUANT_SIGNAL_RE = re.compile(
    r"(?:\b[pP]\s*[<=>]\s*0?\.\d+|\b95%\s*CI\b|±|\d+(?:\.\d+)?\s*%|\d+(?:\.\d+)?-fold|"
    r"\b(?:IC50|EC50|Kd|AUROC|AUC|F1|RMSE|MAE|R2|r\s*=|OR\s*=|HR\s*=|n\s*=\s*\d+))",
    re.IGNORECASE,
)
NULL_SIGNAL_RE = re.compile(
    r"\b(?:no\s+significant(?:\s+difference|\s+effect|\s+change|\s+association)?|did\s+not\s+(?:significantly\s+)?(?:alter|change|increase|decrease|affect|improve)|"
    r"failed\s+to\s+(?:improve|inhibit|reduce|increase|replicate)|unchanged|comparable\s+to|non-inferior|无显著差异|没有显著影响)\b",
    re.IGNORECASE,
)
CORRELATIONAL_RE = re.compile(
    r"\b(?:associated\s+with|correlat(?:ed|es|ion)\s+with|linked\s+to|covaried\s+with|co-occurred\s+with|"
    r"odds\s+ratio|hazard\s+ratio|observational|cross-sectional|r\s*=\s*-?0?\.\d+|相关|关联)\b",
    re.IGNORECASE,
)
INTERVENTIONAL_RE = re.compile(
    r"\b(?:randomized|knockout|knockdown|CRISPR|ablation|interventional|controlled\s+trial|placebo|"
    r"mutagenesis|in\s+vitro\s+assay|directly\s+inhibited|directly\s+activated|annealing|doping|passivation|treatment\s+with)\b",
    re.IGNORECASE,
)
CITED_PRIOR_RE = re.compile(
    r"(?:\b(?:previously\s+(?:reported|shown|demonstrated)|prior\s+(?:work|studies)|earlier\s+studies|et\s+al\.|according\s+to)\b|"
    r"\[\s*\d+(?:\s*[-,]\s*\d+)*\s*\])",
    re.IGNORECASE,
)
HYPOTHESIS_RE = re.compile(
    r"\b(?:we\s+hypothesize|hypothesized|speculate|may\s+suggest|might\s+indicate|could\s+potentially|"
    r"remains\s+to\s+be\s+(?:tested|determined|verified)|possible\s+explanation|推测|可能表明)\b",
    re.IGNORECASE,
)
CONFLICT_RE = re.compile(
    r"\b(?:contradicts?|conflicts?\s+with|in\s+contrast\s+to|contrary\s+to|inconsistent\s+with|failed\s+to\s+replicate|相反|矛盾)\b",
    re.IGNORECASE,
)
COMPOUND_SPLIT_RE = re.compile(
    r"(?:;\s|\b(?:whereas|while\s+(?:the|in|at)|however,|in\s+contrast,|conversely,|furthermore,|moreover,)\b)",
    re.IGNORECASE,
)


def _suggest_predicates(sent: str, vocab: Dict[str, Any]) -> List[str]:
    lower = sent.lower()
    suggestions: List[str] = []

    if NULL_SIGNAL_RE.search(sent):
        suggestions.append("has_no_significant_effect_on")
    if CONFLICT_RE.search(sent):
        suggestions.append("contradicts")

    is_corr_only = bool(CORRELATIONAL_RE.search(sent)) and not bool(INTERVENTIONAL_RE.search(sent))

    for entry in vocab.get("predicates", []):
        pid = entry["id"]
        if pid in suggestions:
            continue
        # Guardrail: do not suggest causal predicates on purely correlational sentences
        if is_corr_only and entry.get("causality_tier") == "causal":
            continue
        terms = [pid.replace("_", " "), entry.get("label", "")] + [a.replace("_", " ") for a in entry.get("aliases", [])]
        for term in terms:
            if not term or len(term) < 4:
                continue
            if re.search(rf"\b{re.escape(term.lower())}\b", lower):
                suggestions.append(pid)
                break
        if len(suggestions) >= 4:
            break

    if not suggestions and extract_numeric_tokens(sent):
        suggestions.append("measured_as")
    return suggestions[:4]


def _classify_evidence_hint(sent: str, para: Dict[str, Any]) -> Tuple[str, List[str]]:
    cues: List[str] = []
    if QUANT_SIGNAL_RE.search(sent):
        cues.append("quantitative_signal")
    if NULL_SIGNAL_RE.search(sent):
        cues.append("null_or_negative_signal")
    if CORRELATIONAL_RE.search(sent):
        cues.append("correlational_language")
    if INTERVENTIONAL_RE.search(sent):
        cues.append("interventional_marker")
    if COMPOUND_SPLIT_RE.search(sent):
        cues.append("compound_clause_split_candidate")
    if para.get("figures_referenced") or para.get("tables_referenced"):
        cues.append("figure_or_table_reference")

    if CONFLICT_RE.search(sent):
        cues.append("conflict_signal")
        return "conflicting_evidence", cues
    if HYPOTHESIS_RE.search(sent):
        cues.append("hedging_hypothesis")
        return "author_hypothesis", cues
    if CITED_PRIOR_RE.search(sent):
        cues.append("prior_literature_attribution")
        return "cited_prior_work", cues
    if (para.get("figures_referenced") and not extract_numeric_tokens(sent) and re.search(r"\b(?:shown\s+in|see|as\s+depicted\s+in)\s+Fig", sent, re.I)):
        cues.append("visual_figure_dependency")
        return "visual_figure_only", cues
    sec_low = para.get("section_title", "").lower()
    if "discussion" in sec_low and not QUANT_SIGNAL_RE.search(sent):
        return "indirect_inference", cues
    return "direct_evidence", cues


def build_scaffold(work_dir: Path, max_candidates_per_doc: int = 40) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Produce candidate_claims.json and pre-seeded nanopubs_draft.json."""
    manifest = read_json(work_dir / "manifest.json")
    source_index = read_json(work_dir / "source_index.json")
    vocab = load_predicate_vocabulary()

    provenance_registry: Dict[str, Dict[str, Any]] = {}
    uncertainty_seed: List[Dict[str, Any]] = list(manifest.get("bootstrap_warnings", []))
    candidates_by_doc: Dict[str, List[Dict[str, Any]]] = {}

    for doc in source_index.get("documents", []):
        doc_id = doc["doc_id"]
        prov = doc["provenance"]
        provenance_registry[doc_id] = prov
        ext_info = doc["extraction"]

        # Record honest extraction & provenance uncertainty items upfront
        if ext_info["extraction_status"] not in ("ok", "ok_ocr"):
            uncertainty_seed.append(
                {
                    "scope": doc_id,
                    "category": ext_info["extraction_status"],
                    "description": ext_info.get("diagnostics", "Non-standard extraction status."),
                    "handling": "Do not fabricate missing text; restrict claims strictly to verified extracted spans.",
                    "source_locator": doc["source_locator"],
                }
            )
        elif ext_info.get("ocr_pages"):
            uncertainty_seed.append(
                {
                    "scope": doc_id,
                    "category": "ocr_derived_text",
                    "description": f"Pages {ext_info['ocr_pages']} were extracted via OCR.",
                    "handling": "Verify numeric values carefully and cap confidence appropriately.",
                    "source_locator": doc["source_locator"],
                }
            )

        missing_bib = [
            f
            for f in ("title", "authors", "year", "identifier", "version", "license")
            if prov.get(f) == NOT_REPORTED
        ]
        if missing_bib:
            uncertainty_seed.append(
                {
                    "scope": doc_id,
                    "category": "missing_provenance_metadata",
                    "description": f"Document '{doc['source_locator']}' does not report bibliographic field(s): {', '.join(missing_bib)}.",
                    "handling": "Recorded explicitly as 'not_reported'; never fabricated.",
                    "source_locator": doc["source_locator"],
                }
            )

        # Rank candidate claim-bearing sentences
        scored: List[Dict[str, Any]] = []
        for para in doc.get("paragraphs", []):
            if para.get("is_reference_section"):
                continue
            sec_low = para.get("section_title", "").lower()
            sec_bonus = 0
            if any(k in sec_low for k in ("result", "finding", "experiment", "evaluation", "ablation", "结果")):
                sec_bonus = 3
            elif any(k in sec_low for k in ("abstract", "summary", "conclusion", "摘要", "结论")):
                sec_bonus = 2
            elif any(k in sec_low for k in ("discussion", "method", "讨论", "方法")):
                sec_bonus = 1

            for sent_obj in para.get("sentences", []):
                stxt = sent_obj["text"]
                if sent_obj["word_count"] < 6:
                    continue
                ev_hint, cues = _classify_evidence_hint(stxt, para)
                pred_hints = _suggest_predicates(stxt, vocab)
                nums = extract_numeric_tokens(stxt)

                score = sec_bonus
                if "quantitative_signal" in cues:
                    score += 3
                elif nums:
                    score += 1
                if pred_hints:
                    score += 2
                if "null_or_negative_signal" in cues:
                    score += 2
                if "conflict_signal" in cues:
                    score += 2
                if "compound_clause_split_candidate" in cues:
                    score += 1
                if para.get("is_caption"):
                    score += 1

                if score >= 3:
                    scored.append(
                        {
                            "score": score,
                            "doc_id": doc_id,
                            "section_id": para["section_id"],
                            "section_title": para["section_title"],
                            "page": para["page"],
                            "paragraph_id": para["paragraph_id"],
                            "sentence_id": sent_obj["sentence_id"],
                            "text": stxt,
                            "numbers": nums,
                            "figures_referenced": para["figures_referenced"],
                            "tables_referenced": para["tables_referenced"],
                            "equations_referenced": para["equations_referenced"],
                            "detected_cues": cues,
                            "suggested_evidence_type": ev_hint,
                            "suggested_predicates": pred_hints,
                            "split_advised": "compound_clause_split_candidate" in cues or len(nums) >= 4,
                        }
                    )

        scored.sort(key=lambda item: (-item["score"], item["paragraph_id"], item["sentence_id"]))
        candidates_by_doc[doc_id] = scored[:max_candidates_per_doc]

    candidate_report = {
        "schema_version": SCHEMA_VERSION,
        "case_id": manifest["case_id"],
        "generated_at": utc_now_iso(),
        "total_candidates": sum(len(v) for v in candidates_by_doc.values()),
        "controlled_predicates": [p["id"] for p in vocab.get("predicates", [])],
        "candidates_by_doc": candidates_by_doc,
    }
    write_json_atomic(work_dir / "candidate_claims.json", candidate_report)

    draft = {
        "schema_version": SCHEMA_VERSION,
        "case_id": manifest["case_id"],
        "is_illustrative_example": False,
        "provenance_registry": provenance_registry,
        "nanopublications": [],
        "uncertainty": uncertainty_seed,
        "change_records": [
            {
                "timestamp": utc_now_iso(),
                "action": "scaffold_initialized",
                "target": "nanopubs_draft.json",
                "reason": "Initialized verified provenance registry and ranked claim candidates without fabricating assertions.",
                "details": f"Documents={len(provenance_registry)}, RankedCandidates={candidate_report['total_candidates']}",
            }
        ],
    }
    write_json_atomic(work_dir / "nanopubs_draft.json", draft)
    return candidate_report, draft


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Generate candidate_claims.json and nanopubs_draft.json scaffold.")
    parser.add_argument("--work-dir", type=Path, default=Path("/app/work"), help="Working directory.")
    parser.add_argument("--max-candidates", type=int, default=40, help="Max ranked candidates per document.")
    args = parser.parse_args(argv)

    cand, _ = build_scaffold(args.work_dir, max_candidates_per_doc=args.max_candidates)
    print(f"[scaffold] case_id={cand['case_id']} total_candidates={cand['total_candidates']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
