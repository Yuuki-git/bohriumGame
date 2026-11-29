#!/usr/bin/env python3
"""Stage 4: Budget-aware semantic chunk planner with Quick Single-Batch mode & protected spans.

- Short/medium documents (<= 30 units and <= 9000 chars by default) automatically use
  the Quick Single-Batch Path (1 single batch_01.json) to minimize LLM turn friction.
- Long papers (> 30 units or > 9000 chars) are split into section-coherent batches
  tuned for the DeepSeek Harness budget (64 requests / 900s / 16384 tokens/response),
  carrying sliding context, locked glossary constraints, and PDFMathTranslate-style
  {v0}/{v1} protected-span tables.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from build_glossary import term_matches_text
from common import build_protected_spans, ensure_dir, read_json, utc_now_iso, write_json


def _unit_glossary_matches(unit: Dict[str, Any], locked_entries: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    if unit.get("unit_type") in ("image_only", "reference"):
        return []
    txt = unit.get("source_text", "")
    matched: List[Dict[str, Any]] = []
    for entry in locked_entries:
        patterns = [entry["source_term"]] + list(entry.get("aliases") or [])
        if any(term_matches_text(p, txt) for p in patterns if p):
            matched.append({
                "term_id": entry.get("term_id"),
                "source_term": entry["source_term"],
                "aliases": entry.get("aliases") or [],
                "target_term": entry.get("target_term", ""),
                "target_aliases": entry.get("target_aliases") or [],
                "do_not_translate": bool(entry.get("do_not_translate", False)),
                "priority": entry.get("priority", "high"),
                "notes": entry.get("notes", ""),
            })
    return matched


def plan_batches(
    units_doc: Dict[str, Any],
    glossary_doc: Optional[Dict[str, Any]],
    max_chars: int = 5200,
    max_units: int = 18,
    max_batches: int = 18,
    context_window: int = 2,
    single_batch_max_units: int = 30,
    single_batch_max_chars: int = 9000,
    protect_tokens: bool = False,
) -> Dict[str, Any]:
    in_scope = [u for u in units_doc.get("units", []) if u.get("in_scope", True)]
    all_entries = (glossary_doc or {}).get("entries", [])
    locked_entries = [e for e in all_entries if e.get("locked") and (e.get("target_term") or e.get("do_not_translate"))]

    total_chars = sum(u.get("char_count", len(u.get("source_text", ""))) for u in in_scope)
    eff_max_chars = max_chars
    eff_max_units = max_units
    budget_adjusted = False
    planning_mode = "multi_batch"

    use_quick_single = (
        len(in_scope) > 0
        and len(in_scope) <= single_batch_max_units
        and total_chars <= single_batch_max_chars
    )

    raw_batches: List[List[Dict[str, Any]]] = []
    if use_quick_single:
        planning_mode = "quick_single_batch"
        raw_batches = [list(in_scope)]
    else:
        if in_scope and max_batches > 0:
            est_batches = max(
                math.ceil(total_chars / max(1, eff_max_chars)),
                math.ceil(len(in_scope) / max(1, eff_max_units)),
            )
            if est_batches > max_batches:
                budget_adjusted = True
                eff_max_chars = min(11000, max(eff_max_chars, math.ceil(total_chars / max_batches * 1.15)))
                eff_max_units = min(40, max(eff_max_units, math.ceil(len(in_scope) / max_batches * 1.15)))

        cur: List[Dict[str, Any]] = []
        cur_chars = 0

        for u in in_scope:
            u_chars = u.get("char_count", len(u.get("source_text", "")))
            utype = u.get("unit_type", "paragraph")

            avoid_orphan = (
                utype in ("heading", "table_caption")
                and cur
                and (cur_chars >= eff_max_chars * 0.60 or len(cur) >= max(2, int(eff_max_units * 0.70)))
            )

            is_table_cont = (
                utype in ("table_header", "table_row")
                and cur
                and cur[-1].get("unit_type") in ("table_caption", "table_header", "table_row")
                and cur_chars + u_chars <= eff_max_chars * 1.25
                and len(cur) < eff_max_units + 4
            )

            would_exceed = cur and (cur_chars + u_chars > eff_max_chars or len(cur) >= eff_max_units)

            if (avoid_orphan or would_exceed) and not is_table_cont:
                raw_batches.append(cur)
                cur = []
                cur_chars = 0

            cur.append(u)
            cur_chars += u_chars

        if cur:
            raw_batches.append(cur)

    # Enrich each batch with sliding context, active glossary slice, and protected-span tables
    batches_out: List[Dict[str, Any]] = []
    prev_units: List[Dict[str, Any]] = []

    for b_idx, batch_units in enumerate(raw_batches, start=1):
        batch_id = f"batch_{b_idx:02d}"
        context_before = [
            {
                "unit_id": pu["unit_id"],
                "unit_type": pu["unit_type"],
                "section_path": pu["section_path"],
                "source_excerpt": pu["source_text"][:320],
            }
            for pu in prev_units[-context_window:]
        ]

        active_map: Dict[str, Dict[str, Any]] = {}
        enriched_units: List[Dict[str, Any]] = []
        for u in batch_units:
            matched_terms = _unit_glossary_matches(u, locked_entries)
            for mt in matched_terms:
                active_map[mt["source_term"].lower()] = mt

            masked_src, computed_spans = build_protected_spans(u.get("source_text", ""))
            spans = u.get("protected_spans") if u.get("protected_spans") is not None else computed_spans

            hints: List[str] = []
            if "image_only" in (u.get("quality_flags") or []):
                hints.append("IMAGE_ONLY: Do NOT fabricate text; preserve [IMAGE_ONLY] tag and state manual inspection is needed.")
            elif "ocr_low_confidence" in (u.get("quality_flags") or []):
                hints.append("OCR_LOW_CONFIDENCE: Translate faithfully and append [OCR_LOW_CONFIDENCE] / [MANUAL_REVIEW].")
            elif "do_not_translate_verbatim" in (u.get("quality_flags") or []):
                hints.append("VERBATIM_EQUATION: Keep mathematical expression and equation tag intact.")
            elif u.get("unit_type") == "reference":
                hints.append("REFERENCE: Keep bibliographic citation intact verbatim unless task explicitly requires translating reference titles.")
            if u.get("polarity_cues", {}).get("negation"):
                hints.append(f"NEGATION_GUARD: Preserve negation cues {u['polarity_cues']['negation'][:4]}.")
            if u.get("polarity_cues", {}).get("limitation"):
                hints.append(f"LIMITATION_GUARD: Preserve restrictive cues {u['polarity_cues']['limitation'][:4]}.")
            if spans and u.get("unit_type") not in ("reference", "image_only"):
                span_preview = ", ".join(f"{sp['id']}={sp['text']}" for sp in spans[:6])
                hints.append(
                    f"PROTECTED_SPANS: Keep verbatim OR use exact placeholders [{span_preview}] (auto-restored during audit/export)."
                )

            include_masked = bool(
                spans
                and u.get("unit_type") not in ("reference", "image_only")
                and (protect_tokens or any(sp.get("kind") == "formula" for sp in spans))
            )

            unit_entry: Dict[str, Any] = {
                "unit_id": u["unit_id"],
                "order": u["order"],
                "unit_type": u["unit_type"],
                "section_path": u["section_path"],
                "section_bucket": u["section_bucket"],
                "page": u["page"],
                "pages": u["pages"],
                "source_text": u["source_text"],
                "sentence_count": u["sentence_count"],
                "protected_tokens": u["protected_tokens"],
                "protected_spans": spans,
                "polarity_cues": u["polarity_cues"],
                "quality_flags": u["quality_flags"],
                "required_glossary": [
                    f"{mt['source_term']} => {mt['target_term']}" for mt in matched_terms
                ],
                "translation_hints": hints,
            }
            if include_masked:
                unit_entry["masked_source_text"] = masked_src
            enriched_units.append(unit_entry)

        batches_out.append({
            "schema_version": "2.0",
            "batch_id": batch_id,
            "batch_index": b_idx,
            "total_batches": len(raw_batches),
            "planning_mode": planning_mode,
            "translation_direction": units_doc.get("translation_direction", "en->zh"),
            "source_lang": units_doc.get("source_lang", "en"),
            "target_lang": units_doc.get("target_lang", "zh"),
            "unit_count": len(enriched_units),
            "total_chars": sum(len(u["source_text"]) for u in enriched_units),
            "est_tokens": sum(u.get("est_tokens", 0) for u in batch_units),
            "context_before": context_before,
            "active_glossary": list(active_map.values()),
            "units": enriched_units,
        })
        prev_units.extend(batch_units)

    plan = {
        "schema_version": "2.0",
        "created_at": utc_now_iso(),
        "planning_mode": planning_mode,
        "translation_direction": units_doc.get("translation_direction", "en->zh"),
        "total_in_scope_units": len(in_scope),
        "total_chars": total_chars,
        "locked_glossary_count": len(locked_entries),
        "batch_count": len(batches_out),
        "protect_tokens_mode": bool(protect_tokens),
        "settings": {
            "requested_max_chars": max_chars,
            "requested_max_units": max_units,
            "max_batches_budget": max_batches,
            "single_batch_max_units": single_batch_max_units,
            "single_batch_max_chars": single_batch_max_chars,
            "effective_max_chars": eff_max_chars,
            "effective_max_units": eff_max_units,
            "budget_adjusted": budget_adjusted,
        },
        "batches": [
            {
                "batch_id": b["batch_id"],
                "unit_count": b["unit_count"],
                "unit_ids": [u["unit_id"] for u in b["units"]],
                "total_chars": b["total_chars"],
                "est_tokens": b["est_tokens"],
                "active_glossary_count": len(b["active_glossary"]),
            }
            for b in batches_out
        ],
    }
    return {"plan": plan, "batch_docs": batches_out}


def build_batch_scaffold(batch_doc: Dict[str, Any]) -> Dict[str, Any]:
    """Build a ready-to-fill translation output scaffold enforcing exact unit_id bijection."""
    items = []
    for u in batch_doc["units"]:
        flags = list(u.get("quality_flags") or [])
        prefill_target = ""
        prefill_uncertainty: List[str] = []
        prefill_rationale = ""
        if "image_only" in flags:
            prefill_target = (
                f"[IMAGE_ONLY] 第 {u['page']} 页无可供提取的文本层，需人工对照原始 PDF 图像核验或执行 OCR。"
                if batch_doc.get("target_lang") == "zh"
                else f"[IMAGE_ONLY] Page {u['page']} has no extractable text layer; manual inspection or OCR required."
            )
            prefill_uncertainty = ["[IMAGE_ONLY]", "[MANUAL_REVIEW]"]
            prefill_rationale = "Page contains raster image(s) without extractable text layer; not fabricated."
        elif "do_not_translate_verbatim" in flags:
            prefill_target = u["source_text"]
            prefill_rationale = "Pure mathematical equation preserved verbatim with original tag."
        elif u.get("unit_type") == "reference":
            prefill_target = u["source_text"]
            prefill_rationale = "Bibliographic reference preserved verbatim."

        items.append({
            "unit_id": u["unit_id"],
            "target_text": prefill_target,
            "glossary_applied": [
                {"source_term": g["source_term"], "target_term": g["target_term"]}
                for g in batch_doc.get("active_glossary", [])
                if any(f"{g['source_term']} =>" in r for r in u.get("required_glossary", []))
            ],
            "rationale": prefill_rationale,
            "uncertainty_flags": prefill_uncertainty,
        })

    return {
        "schema_version": "2.0",
        "batch_id": batch_doc["batch_id"],
        "translation_direction": batch_doc["translation_direction"],
        "translations": items,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Plan bounded semantic translation batches.")
    parser.add_argument("--units", type=Path, required=True, help="Input units.json")
    parser.add_argument("--glossary", type=Path, default=None, help="Locked glossary JSON (glossary_locked.json)")
    parser.add_argument("--out-dir", type=Path, required=True, help="Output directory for chunk files & chunk_plan.json")
    parser.add_argument("--max-chars", type=int, default=5200, help="Target max source characters per batch (multi-batch mode)")
    parser.add_argument("--max-units", type=int, default=18, help="Target max units per batch (multi-batch mode)")
    parser.add_argument("--max-batches", type=int, default=18, help="Soft request-budget cap for batches")
    parser.add_argument("--single-batch-max-units", type=int, default=30, help="Quick Single-Batch unit ceiling")
    parser.add_argument("--single-batch-max-chars", type=int, default=9000, help="Quick Single-Batch character ceiling")
    parser.add_argument("--context-window", type=int, default=2, help="Preceding units carried for coreference")
    parser.add_argument("--protect-tokens", action="store_true", help="Always emit PDFMathTranslate-style {v0}/{v1} masked_source_text")
    args = parser.parse_args()

    units_doc = read_json(args.units)
    glossary_doc = read_json(args.glossary) if (args.glossary and args.glossary.is_file()) else None

    ensure_dir(args.out_dir)
    # Remove stale batch files from earlier plans
    for old_f in args.out_dir.glob("batch_*.json"):
        try:
            old_f.unlink()
        except OSError:
            pass

    planned = plan_batches(
        units_doc=units_doc,
        glossary_doc=glossary_doc,
        max_chars=args.max_chars,
        max_units=args.max_units,
        max_batches=args.max_batches,
        context_window=args.context_window,
        single_batch_max_units=args.single_batch_max_units,
        single_batch_max_chars=args.single_batch_max_chars,
        protect_tokens=args.protect_tokens,
    )

    write_json(args.out_dir / "chunk_plan.json", planned["plan"])
    for bdoc in planned["batch_docs"]:
        bid = bdoc["batch_id"]
        write_json(args.out_dir / f"{bid}.json", bdoc)
        write_json(args.out_dir / f"{bid}_scaffold.json", build_batch_scaffold(bdoc))

    print(json.dumps({
        "chunk_plan": str(args.out_dir / "chunk_plan.json"),
        "planning_mode": planned["plan"]["planning_mode"],
        "batch_count": planned["plan"]["batch_count"],
        "total_in_scope_units": planned["plan"]["total_in_scope_units"],
        "budget_adjusted": planned["plan"]["settings"]["budget_adjusted"],
        "protect_tokens_mode": planned["plan"]["protect_tokens_mode"],
        "batches": [b["batch_id"] for b in planned["plan"]["batches"]],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
