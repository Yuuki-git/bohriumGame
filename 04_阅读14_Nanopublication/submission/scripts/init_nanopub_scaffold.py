#!/usr/bin/env python3
"""Stage 1C: Identify ranked candidate claim sentences, build claim_workbench.md, and initialize nanopubs_draft.json."""

from __future__ import annotations

import argparse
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
    NOT_REPORTED,
    SCHEMA_VERSION,
    extract_numeric_tokens,
    load_predicate_vocabulary,
    read_json,
    utc_now_iso,
    write_json_atomic,
    write_text_atomic,
)

# Transparent scientific claim-signal detectors
QUANT_SIGNAL_RE = re.compile(
    r"(?:\b[pP]\s*[<=>]\s*0?\.\d+|\b95%\s*CI\b|±|\d+(?:\.\d+)?\s*%|\d+(?:\.\d+)?-fold|"
    r"\b(?:IC50|EC50|Kd|AUROC|AUC|F1|RMSE|MAE|R2|r\s*=|OR\s*=|HR\s*=|n\s*=\s*\d+))",
    re.IGNORECASE,
)
COMPARATIVE_RE = re.compile(
    r"\b(?:compared\s+(?:with|to)|relative\s+to|versus|vs\.?|outperform(?:s|ed)?|underperform(?:s|ed)?|"
    r"superior\s+to|inferior\s+to|higher\s+than|lower\s+than|greater\s+than|less\s+than|"
    r"exceed(?:s|ed)|surpass(?:es|ed)|baseline|placebo|control\s+group|相比|高于|低于|优于)\b",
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
    r"mutagenesis|in\s+vitro\s+assay|in\s+vivo|directly\s+inhibited|directly\s+activated|annealing|doping|passivation|"
    r"treatment\s+with|treated\s+with|administered|overexpression|silencing|siRNA|shRNA|pharmacological)\b",
    re.IGNORECASE,
)
LIMITATION_RE = re.compile(
    r"\b(?:limitation(?:s)?|caveat(?:s)?|small\s+sample|retrospective|restricted\s+to|limited\s+to|"
    r"only\s+tested|single-center|short\s+follow-up|caution|generalizability|cannot\s+establish\s+causality|"
    r"局限|不足|仅适用于)\b",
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

SECTION_BUCKET_ORDER = [
    ("results", "Results / Experiments / Tables / Captions"),
    ("abstract", "Abstract / Summary / Conclusions"),
    ("discussion", "Discussion / Limitations"),
    ("methods", "Methods / Materials / Experimental Setup"),
    ("other", "Introduction / Background / Other Sections"),
]


def _section_bucket(section_title: str, is_caption: bool = False) -> str:
    s = (section_title or "").lower()
    if is_caption or any(
        k in s for k in ("result", "finding", "experiment", "evaluation", "ablation", "table", "figure", "caption", "结果", "实验")
    ):
        return "results"
    if any(k in s for k in ("abstract", "summary", "conclusion", "摘要", "结论")):
        return "abstract"
    if any(k in s for k in ("discussion", "limitation", "讨论", "局限")):
        return "discussion"
    if any(k in s for k in ("method", "material", "protocol", "setup", "dataset", "方法")):
        return "methods"
    return "other"


def _suggest_predicates(sent: str, vocab: Dict[str, Any]) -> List[str]:
    lower = sent.lower()
    suggestions: List[str] = []

    if NULL_SIGNAL_RE.search(sent):
        suggestions.append("has_no_significant_effect_on")
    if CONFLICT_RE.search(sent):
        suggestions.append("contradicts")

    is_corr_only = bool(CORRELATIONAL_RE.search(sent)) and not bool(INTERVENTIONAL_RE.search(sent))
    if is_corr_only:
        for cp in ("correlates_with", "associated_with"):
            if cp not in suggestions and re.search(
                r"\b(?:correlat|r\s*=|rho\s*=)" if cp == "correlates_with" else r"\b(?:associated|linked|odds\s+ratio|hazard\s+ratio)",
                lower,
            ):
                suggestions.append(cp)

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

    if not suggestions and LIMITATION_RE.search(sent):
        suggestions.append("applicable_to")
    if not suggestions and extract_numeric_tokens(sent):
        suggestions.append("measured_as")
    return suggestions[:4]


def _classify_evidence_hint(sent: str, para: Dict[str, Any]) -> Tuple[str, List[str]]:
    cues: List[str] = []
    if QUANT_SIGNAL_RE.search(sent):
        cues.append("quantitative_signal")
    if COMPARATIVE_RE.search(sent):
        cues.append("comparative_signal")
    if NULL_SIGNAL_RE.search(sent):
        cues.append("null_or_negative_signal")
    if CORRELATIONAL_RE.search(sent):
        cues.append("correlational_language")
    if INTERVENTIONAL_RE.search(sent):
        cues.append("interventional_marker")
    if LIMITATION_RE.search(sent):
        cues.append("limitation_or_scope_caveat")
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
    if (
        para.get("figures_referenced")
        and not extract_numeric_tokens(sent)
        and re.search(r"\b(?:shown\s+in|see|as\s+depicted\s+in)\s+Fig", sent, re.I)
    ):
        cues.append("visual_figure_dependency")
        return "visual_figure_only", cues
    sec_low = para.get("section_title", "").lower()
    if "discussion" in sec_low and not QUANT_SIGNAL_RE.search(sent):
        return "indirect_inference", cues
    return "direct_evidence", cues


def _render_claim_workbench(
    case_id: str,
    source_index: Dict[str, Any],
    candidates_by_doc: Dict[str, List[Dict[str, Any]]],
    vocab: Dict[str, Any],
    char_budget: int = 28000,
) -> str:
    """Build a crisp, token-budgeted Markdown workbench organized by priority section order."""
    # Group controlled predicates by tier for 1-glance reference
    tier_map: Dict[str, List[str]] = defaultdict(list)
    for p in vocab.get("predicates", []):
        tier_map[str(p.get("causality_tier", "other"))].append(p["id"])

    lines: List[str] = [
        f"# Claim Workbench — `{case_id}`",
        "",
        "Use this token-budgeted workbench to decompose high-recall atomic Nanopublications with exact verbatim quotes and verified `(doc_id, section_id, paragraph_id, page)` locators.",
        "",
        "## Controlled Predicate Quick-Reference (28 Canonical IDs)",
        f"- **Causal (interventional/mechanistic ONLY)**: `{'`, `'.join(tier_map.get('causal', []))}`",
        f"- **Directional / Null**: `{'`, `'.join(tier_map.get('directional_effect', []) + tier_map.get('null_effect', []))}`",
        f"- **Associative (observational/correlational)**: `{'`, `'.join(tier_map.get('associative', []))}`",
        f"- **Comparative**: `{'`, `'.join(tier_map.get('comparative', []))}`",
        f"- **Descriptive / Structural / Conditional / Epistemic**: `{'`, `'.join(tier_map.get('descriptive_quantitative', []) + tier_map.get('descriptive', []) + tier_map.get('mechanistic_structural', []) + tier_map.get('conditional', []) + tier_map.get('epistemic', []))}`",
        "",
        "## Document & Section Coverage Map",
    ]

    docs = source_index.get("documents", [])
    for doc in docs:
        prov = doc.get("provenance", {})
        ext = doc.get("extraction", {})
        sec_summary = ", ".join(
            f"`{s['section_id']}` ({s['section_title']}: {len(s['paragraph_ids'])}p)"
            for s in doc.get("sections", [])
            if not s.get("is_reference_section")
        )
        lines.append(
            f"- **`{doc['doc_id']}`** (`{doc['source_locator']}`, status=`{ext.get('extraction_status')}`, "
            f"pages=`{ext.get('page_count')}`, year=`{prov.get('year')}`, id=`{prov.get('identifier')}`, "
            f"license=`{prov.get('license')}`): {sec_summary or 'no non-reference sections'}"
        )
    lines.append("")

    used_chars = sum(len(ln) + 1 for ln in lines)
    per_doc_budget = max(4500, (char_budget - used_chars) // max(len(docs), 1))

    for doc in docs:
        doc_id = doc["doc_id"]
        cands = candidates_by_doc.get(doc_id, [])
        doc_lines: List[str] = [
            f"## `{doc_id}` — {doc.get('provenance', {}).get('title', NOT_REPORTED)}",
            f"Ranked candidates: `{len(cands)}` (ordered Results -> Abstract -> Discussion/Limitations -> Methods -> Introduction)",
            "",
        ]
        doc_chars = sum(len(ln) + 1 for ln in doc_lines)

        if not cands:
            doc_lines.append("_No high-signal claim sentences detected automatically; inspect section files under `/app/work/sections/` if readable._")
            doc_lines.append("")
            lines.extend(doc_lines)
            continue

        by_bucket: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        for c in cands:
            by_bucket[c.get("section_bucket", "other")].append(c)

        truncated_count = 0
        for bkey, blabel in SECTION_BUCKET_ORDER:
            bucket_items = by_bucket.get(bkey, [])
            if not bucket_items:
                continue
            header_block = [f"### {blabel} ({len(bucket_items)} candidate(s))", ""]
            if doc_chars + sum(len(x) + 1 for x in header_block) > per_doc_budget:
                truncated_count += len(bucket_items)
                continue
            doc_lines.extend(header_block)
            doc_chars += sum(len(x) + 1 for x in header_block)

            for item in bucket_items:
                pg_str = f"page={item['page']}" if isinstance(item.get("page"), int) else "page=null"
                anchors: List[str] = []
                if item.get("figures_referenced"):
                    anchors.append("Fig=" + ",".join(item["figures_referenced"][:2]))
                if item.get("tables_referenced"):
                    anchors.append("Tab=" + ",".join(item["tables_referenced"][:2]))
                if item.get("equations_referenced"):
                    anchors.append("Eq=" + ",".join(item["equations_referenced"][:2]))
                anchor_tail = (" | " + " ".join(anchors)) if anchors else ""

                tags: List[str] = []
                cues = set(item.get("detected_cues", []))
                if "quantitative_signal" in cues:
                    tags.append("QUANT")
                if "comparative_signal" in cues:
                    tags.append("COMP")
                if "interventional_marker" in cues:
                    tags.append("INTERV")
                if "correlational_language" in cues and "interventional_marker" not in cues:
                    tags.append("CORR_ONLY-NO_CAUSAL")
                if "null_or_negative_signal" in cues:
                    tags.append("NULL")
                if "limitation_or_scope_caveat" in cues:
                    tags.append("LIMIT")
                if "conflict_signal" in cues:
                    tags.append("CONFLICT")
                if "prior_literature_attribution" in cues:
                    tags.append("CITED_PRIOR")
                if "hedging_hypothesis" in cues:
                    tags.append("HYPOTHESIS")
                if item.get("split_advised"):
                    tags.append("SPLIT")

                pred_str = ", ".join(item.get("suggested_predicates") or []) or "measured_as"
                entry_lines = [
                    f"- **[{doc_id} | `{item['section_id']}` | `{item['paragraph_id']}` | `{pg_str}`{anchor_tail}]** "
                    f"score={item['score']} | type=`{item['suggested_evidence_type']}` | preds=`{pred_str}`"
                    + (f" | tags=`{','.join(tags)}`" if tags else ""),
                    f"  > {item['text']}",
                ]
                entry_len = sum(len(x) + 1 for x in entry_lines)
                if doc_chars + entry_len > per_doc_budget:
                    truncated_count += 1
                    continue
                doc_lines.extend(entry_lines)
                doc_chars += entry_len
            doc_lines.append("")

        if truncated_count > 0:
            doc_lines.append(
                f"_({truncated_count} additional lower-priority candidate(s) omitted from workbench for token budget; "
                f"full list in `candidate_claims.json` and full prose in `sections/`.)_"
            )
            doc_lines.append("")
        lines.extend(doc_lines)

    return "\n".join(lines).rstrip() + "\n"


def build_scaffold(work_dir: Path, max_candidates_per_doc: int = 45) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Produce candidate_claims.json, claim_workbench.md, and pre-seeded nanopubs_draft.json."""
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

        # Rank candidate claim-bearing sentences across all non-reference sections
        scored: List[Dict[str, Any]] = []
        for para in doc.get("paragraphs", []):
            if para.get("is_reference_section"):
                continue
            bucket = _section_bucket(para.get("section_title", ""), is_caption=bool(para.get("is_caption")))
            sec_bonus = {"results": 3, "abstract": 2, "discussion": 2, "methods": 1, "other": 0}[bucket]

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
                if "comparative_signal" in cues:
                    score += 2
                if pred_hints:
                    score += 2
                if "null_or_negative_signal" in cues:
                    score += 2
                if "limitation_or_scope_caveat" in cues:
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
                            "section_bucket": bucket,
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

    workbench_md = _render_claim_workbench(
        case_id=manifest["case_id"],
        source_index=source_index,
        candidates_by_doc=candidates_by_doc,
        vocab=vocab,
    )
    write_text_atomic(work_dir / "claim_workbench.md", workbench_md)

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
                "reason": "Initialized verified provenance registry, claim_workbench.md, and ranked candidates without fabricating assertions.",
                "details": f"Documents={len(provenance_registry)}, RankedCandidates={candidate_report['total_candidates']}",
            }
        ],
    }
    write_json_atomic(work_dir / "nanopubs_draft.json", draft)
    return candidate_report, draft


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Generate candidate_claims.json, claim_workbench.md, and nanopubs_draft.json.")
    parser.add_argument("--work-dir", type=Path, default=Path("/app/work"), help="Working directory.")
    parser.add_argument("--max-candidates", type=int, default=45, help="Max ranked candidates per document.")
    args = parser.parse_args(argv)

    cand, _ = build_scaffold(args.work_dir, max_candidates_per_doc=args.max_candidates)
    print(f"[scaffold] case_id={cand['case_id']} total_candidates={cand['total_candidates']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
