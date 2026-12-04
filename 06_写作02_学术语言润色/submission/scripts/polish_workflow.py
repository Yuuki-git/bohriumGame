#!/usr/bin/env python3
"""Unified CLI orchestrator for the academic-language-polishing Harbor skill.

Subcommands:
  prepare     - Bootstrap case inputs, detect genre/glossary, segment manuscript, scaffold bounded batches, write early partial result.json
  lock-terms  - Merge supplied glossary + mined terms/acronyms, flag internal conflicts, emit terminology_locked.json
  apply-edits - Sparsely patch only modified sent_ids onto no_change scaffolds (preserves untouched sentences verbatim)
  audit       - Run deterministic 9-axis polishing audit (--strict exits 1 on any CRITICAL/ERROR)
  export      - Export clean manuscript, sentence change log, checklist, and compact Harbor result.json (--strict enforces zero-leak verification gate)
  status      - Report current batch completion and audit state
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
from pathlib import Path
from typing import List, Optional

from audit_polishing import audit_polishing
from case_bootstrap import bootstrap_case
from common import compact_result_payload, read_json, write_json_atomic
from export_polished import _should_fail_strict_export, export_polished
from lock_terminology import lock_terminology
from segment_manuscript import segment_manuscript


def apply_sparse_edits(
    work_dir: Path,
    edits_file: Path,
    target_batch: Optional[str] = None,
    materialize_other_batches: bool = True,
) -> dict:
    """Apply sparse sent_id patches onto scaffold-backed batch_*_polished.json files.

    Unmentioned sentences are preserved verbatim as `no_change`, eliminating the need
    for DeepSeek to re-emit unchanged sentences and cutting output tokens by >70%.
    When `--batch` targets one batch on a multi-batch manuscript, any other batch
    that has not yet been materialized is automatically materialized from its
    `no_change` scaffold (unless `materialize_other_batches=False`) so clean
    batches never cause partial export degradation.
    """
    units = read_json(work_dir / "manuscript_units.json")
    raw = read_json(edits_file)

    patch_map: dict = {}
    if isinstance(raw, dict) and isinstance(raw.get("edits"), list):
        for item in raw["edits"]:
            if isinstance(item, dict) and item.get("sent_id"):
                patch_map[str(item["sent_id"]).strip()] = item
    elif isinstance(raw, list):
        for item in raw:
            if isinstance(item, dict) and item.get("sent_id"):
                patch_map[str(item["sent_id"]).strip()] = item
    elif isinstance(raw, dict):
        for sid, val in raw.items():
            if isinstance(val, dict):
                cp = dict(val)
                cp.setdefault("sent_id", str(sid).strip())
                patch_map[str(sid).strip()] = cp
            elif isinstance(val, str):
                patch_map[str(sid).strip()] = {"sent_id": str(sid).strip(), "polished": val}

    known_sids = {s["sent_id"] for s in units.get("sentences", [])}
    unknown_sids = sorted(sid for sid in patch_map if sid not in known_sids)

    batches_updated = 0
    batches_materialized = 0
    patched_count = 0
    total_sents_in_scope = 0

    for binfo in units.get("batch_plan", []):
        bid = binfo["batch_id"]
        scaff_path = Path(binfo["scaffold_path"])
        pol_path = Path(binfo["polished_path"])
        if target_batch and bid != target_batch:
            if materialize_other_batches and not pol_path.is_file() and scaff_path.is_file():
                scaff_doc = read_json(scaff_path)
                scaff_edits = scaff_doc.get("edits", [])
                for entry in scaff_edits:
                    if not entry.get("edit_types"):
                        entry["edit_types"] = ["no_change"]
                    if not entry.get("rationale") and str(entry.get("polished", "")).strip() == str(entry.get("original", "")).strip():
                        entry["rationale"] = "Retained verbatim under minimal-edit policy."
                write_json_atomic(pol_path, {"batch_id": bid, "edits": scaff_edits})
                batches_materialized += 1
            continue
        base_doc = read_json(pol_path) if pol_path.is_file() else read_json(scaff_path)
        edits_list = base_doc.get("edits", [])
        for entry in edits_list:
            total_sents_in_scope += 1
            sid = str(entry.get("sent_id", "")).strip()
            if sid in patch_map:
                p = patch_map[sid]
                orig = str(entry.get("original", ""))
                new_pol = str(p.get("polished", entry.get("polished", orig)))
                entry["polished"] = new_pol
                if "edit_types" in p and isinstance(p["edit_types"], list) and p["edit_types"]:
                    entry["edit_types"] = list(p["edit_types"])
                elif "edit_types" in p and isinstance(p["edit_types"], str) and p["edit_types"].strip():
                    entry["edit_types"] = [p["edit_types"].strip()]
                elif new_pol.strip() == orig.strip():
                    entry["edit_types"] = ["no_change"]
                elif entry.get("edit_types") == ["no_change"]:
                    entry["edit_types"] = []
                if "rationale" in p:
                    entry["rationale"] = str(p["rationale"])
                elif new_pol.strip() == orig.strip() and not entry.get("rationale"):
                    entry["rationale"] = "Retained verbatim under minimal-edit policy."
                if "needs_author_confirmation" in p:
                    entry["needs_author_confirmation"] = bool(p["needs_author_confirmation"])
                if "confirmation_note" in p:
                    entry["confirmation_note"] = str(p["confirmation_note"])
                patched_count += 1
            else:
                # Ensure default clean no_change baseline
                if not entry.get("edit_types"):
                    entry["edit_types"] = ["no_change"]
                if not entry.get("rationale") and str(entry.get("polished", "")).strip() == str(entry.get("original", "")).strip():
                    entry["rationale"] = "Retained verbatim under minimal-edit policy."
        write_json_atomic(pol_path, {"batch_id": bid, "edits": edits_list})
        batches_updated += 1

    return {
        "batches_updated": batches_updated,
        "batches_materialized": batches_materialized,
        "total_sentences_covered": total_sents_in_scope,
        "patched_sentences": patched_count,
        "untouched_no_change_sentences": max(0, total_sents_in_scope - patched_count),
        "unknown_sent_ids": unknown_sids,
    }


def cmd_apply_edits(args: argparse.Namespace) -> int:
    res = apply_sparse_edits(
        args.work_dir,
        args.edits_file,
        args.batch,
        materialize_other_batches=not getattr(args, "no_materialize_other_batches", False),
    )
    extra = f" materialized_other_batches={res['batches_materialized']}" if res["batches_materialized"] else ""
    print(
        f"[apply-edits] batches={res['batches_updated']} covered={res['total_sentences_covered']} "
        f"patched={res['patched_sentences']} untouched_no_change={res['untouched_no_change_sentences']} "
        f"unknown={len(res['unknown_sent_ids'])}{extra}"
    )
    return 0


def cmd_prepare(args: argparse.Namespace) -> int:
    manifest = bootstrap_case(args.input_dir, args.work_dir, args.output_dir)
    units = segment_manuscript(
        args.work_dir,
        max_sents_per_batch=args.max_sents_per_batch,
        max_chars_per_batch=args.max_chars_per_batch,
    )
    locked = lock_terminology(args.work_dir, args.overrides)

    # Enrich early bootstrap checkpoint result.json with full segmented document_structure & state
    res_path = args.output_dir / "result.json"
    if res_path.is_file():
        early_res = read_json(res_path)
        early_res["parse_status"] = units.get("parse_status", manifest.get("parse_status", "ok"))
        early_case_st = units.get("case_status", manifest.get("case_status", "partial"))
        if early_case_st == "completed":
            early_case_st = "partial"
        early_res["case_status"] = early_case_st
        early_res["missing_information"] = units.get("missing_information", manifest.get("missing_information", []))
        if units.get("document_structure"):
            early_res["document_structure"] = units["document_structure"]
        if isinstance(early_res.get("summary_metrics"), dict):
            early_res["summary_metrics"]["total_sentences"] = units["stats"]["total_sentences"]
        early_res, _, _ = compact_result_payload(early_res, max_bytes=58000)
        write_json_atomic(res_path, early_res)

    st = units["stats"]
    state_tag = "BLOCKED" if units.get("case_status") == "blocked" else "READY"
    print(
        f"[prepare] {state_tag} case_id={manifest['case_id']} parse_status={units.get('parse_status')} "
        f"case_status={units.get('case_status')} format={manifest['primary_manuscript']['format']} "
        f"genre={manifest['target_genre']} mode={manifest['polishing_mode']} "
        f"sentences={st['total_sentences']} batches={st['total_batches']} "
        f"locked_terms={len(locked['terms'])} locked_acronyms={len(locked['acronyms'])} "
        f"conflicts={len(locked['conflicts'])}"
    )
    return 0


def cmd_lock_terms(args: argparse.Namespace) -> int:
    locked = lock_terminology(args.work_dir, args.overrides)
    print(
        f"[lock-terms] case_id={locked['case_id']} spelling={locked['spelling_standard']} "
        f"terms={len(locked['terms'])} acronyms={len(locked['acronyms'])} conflicts={len(locked['conflicts'])}"
    )
    return 0


def cmd_audit(args: argparse.Namespace) -> int:
    report = audit_polishing(args.work_dir, args.polished_file)
    s = report["summary"]
    print(
        f"[audit] status={'PASS' if report['passed'] else 'FAIL'} "
        f"covered={s['covered_sentences']}/{s['total_sentences']} "
        f"critical={s['critical_count']} error={s['error_count']} warning={s['warning_count']} "
        f"mean_edit_ratio={s['mean_edit_ratio']:.3f}"
    )
    if args.strict and not report["passed"]:
        return 1
    return 0


def cmd_export(args: argparse.Namespace) -> int:
    res = export_polished(args.work_dir, args.output_dir, args.polished_file, args.allow_partial, args.contract_values)
    deliv = res.get("deliverables")
    ms_out = deliv.get("polished_manuscript") if isinstance(deliv, dict) else (deliv[0] if isinstance(deliv, list) and deliv else deliv)
    aud_s = res.get("audit_summary")
    aud_passed = aud_s.get("passed") if isinstance(aud_s, dict) else res.get("audit_passed")
    ver_st = res.get("verification", {}).get("status", "unknown") if isinstance(res.get("verification"), dict) else "unknown"
    print(
        f"[export] case_id={res['case_id']} status={res['status']} case_status={res.get('case_status')} "
        f"parse_status={res.get('parse_status')} verification={ver_st} "
        f"manuscript={ms_out} audit_passed={aud_passed}"
    )
    if args.strict and _should_fail_strict_export(res):
        return 1
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    work_dir: Path = args.work_dir
    if not (work_dir / "manifest.json").is_file():
        print("[status] Not prepared yet (manifest.json missing).")
        return 0
    manifest = read_json(work_dir / "manifest.json")
    units = read_json(work_dir / "manuscript_units.json") if (work_dir / "manuscript_units.json").is_file() else {}
    plan = units.get("batch_plan", [])
    done_batches = [b["batch_id"] for b in plan if Path(b["polished_path"]).is_file()]
    pending_batches = [b["batch_id"] for b in plan if not Path(b["polished_path"]).is_file()]
    audit_state = "not_run"
    if (work_dir / "audit_report.json").is_file():
        aud = read_json(work_dir / "audit_report.json")
        audit_state = "PASS" if aud.get("passed") else f"FAIL (C={aud['summary']['critical_count']}, E={aud['summary']['error_count']})"
    print(
        f"[status] case_id={manifest['case_id']} genre={manifest['target_genre']} "
        f"batches_done={len(done_batches)}/{len(plan)} pending={pending_batches} audit={audit_state}"
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="polish_workflow.py", description="Academic Language Polishing workflow CLI.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_prep = sub.add_parser("prepare", help="Bootstrap, segment, diagnose, scaffold batches, and pre-lock terminology.")
    p_prep.add_argument("--input-dir", default="/input", type=Path)
    p_prep.add_argument("--work-dir", default="/app/work", type=Path)
    p_prep.add_argument("--output-dir", default="/app/output", type=Path)
    p_prep.add_argument("--overrides", default=None, type=Path)
    p_prep.add_argument("--max-sents-per-batch", default=25, type=int)
    p_prep.add_argument("--max-chars-per-batch", default=4500, type=int)
    p_prep.set_defaults(func=cmd_prepare)

    p_lock = sub.add_parser("lock-terms", help="Rebuild/update locked terminology & acronym registry.")
    p_lock.add_argument("--work-dir", default="/app/work", type=Path)
    p_lock.add_argument("--overrides", default=None, type=Path)
    p_lock.set_defaults(func=cmd_lock_terms)

    p_ap = sub.add_parser("apply-edits", help="Sparsely patch only modified sent_ids onto no_change scaffolds.")
    p_ap.add_argument("--work-dir", default="/app/work", type=Path)
    p_ap.add_argument("--edits-file", required=True, type=Path)
    p_ap.add_argument("--batch", default=None, type=str)
    p_ap.add_argument(
        "--no-materialize-other-batches",
        action="store_true",
        help="When --batch is specified, do not auto-materialize missing sibling batches from no_change scaffolds.",
    )
    p_ap.set_defaults(func=cmd_apply_edits)

    p_aud = sub.add_parser("audit", help="Run deterministic 9-axis polishing audit.")
    p_aud.add_argument("--work-dir", default="/app/work", type=Path)
    p_aud.add_argument("--polished-file", default=None, type=Path)
    p_aud.add_argument("--strict", action="store_true")
    p_aud.set_defaults(func=cmd_audit)

    p_exp = sub.add_parser("export", help="Export clean polished manuscript, change ledger, and Harbor result.json.")
    p_exp.add_argument("--work-dir", default="/app/work", type=Path)
    p_exp.add_argument("--output-dir", default="/app/output", type=Path)
    p_exp.add_argument("--polished-file", default=None, type=Path)
    p_exp.add_argument("--allow-partial", action="store_true")
    p_exp.add_argument("--strict", action="store_true", help="Exit 1 if any output_contract leak or audit/verification check fails.")
    p_exp.add_argument("--contract-values", default=None, type=Path)
    p_exp.set_defaults(func=cmd_export)

    p_st = sub.add_parser("status", help="Display current workflow progress.")
    p_st.add_argument("--work-dir", default="/app/work", type=Path)
    p_st.set_defaults(func=cmd_status)

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
