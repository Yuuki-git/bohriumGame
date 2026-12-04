#!/usr/bin/env python3
"""Unified CLI for the Nanopublication Builder Harbor Skill (V2).

Subcommands:
  prepare          Turn-1 single-command pipeline: bootstrap -> extract -> scaffold (claim_workbench.md)
  bootstrap        Discover polymorphic case inputs and save early partial result.json checkpoint
  extract          Layout-aware multi-backend extraction into source_index.json & section chunks
  scaffold         Build claim_workbench.md, candidate_claims.json, and nanopubs_draft.json
  normalize-draft  Snap minor quote drift (>=0.92), map predicate aliases, sync anchors & Trusty URIs
  snap-quotes      Alias for normalize-draft
  dedupe           Merge exact duplicate assertions into highest-specificity empirical record
  audit            Run deterministic 7-dimension auditor (--strict exits 1 on errors)
  export           Audit-gated multi-format export (W3C TriG, JSON-LD 1.1, JSONL, CSV, MD, result.json)
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import List, Optional

sys.dont_write_bytecode = True

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import audit_nanopubs  # noqa: E402
import case_bootstrap  # noqa: E402
import export_nanopubs  # noqa: E402
import extract_source  # noqa: E402
import init_nanopub_scaffold  # noqa: E402
from common import read_json, write_json_atomic  # noqa: E402


def cmd_prepare(args: argparse.Namespace) -> int:
    manifest = case_bootstrap.bootstrap_case(args.input_dir, args.work_dir, args.output_dir)
    source_index = extract_source.extract_all(args.work_dir, enable_ocr=args.ocr)
    candidates, _ = init_nanopub_scaffold.build_scaffold(
        args.work_dir, max_candidates_per_doc=args.max_candidates
    )
    total_paras = sum(len(d["paragraphs"]) for d in source_index["documents"])
    print(
        f"[prepare] case_id={manifest['case_id']} docs={len(manifest['documents'])} "
        f"paragraphs={total_paras} candidates={candidates['total_candidates']}"
    )
    print(
        f"[prepare] Next: read {args.work_dir / 'claim_workbench.md'} and {args.work_dir / 'source_overview.md'}"
    )
    return 0


def cmd_bootstrap(args: argparse.Namespace) -> int:
    manifest = case_bootstrap.bootstrap_case(args.input_dir, args.work_dir, args.output_dir)
    print(f"[bootstrap] case_id={manifest['case_id']} docs={len(manifest['documents'])}")
    return 0


def cmd_extract(args: argparse.Namespace) -> int:
    idx = extract_source.extract_all(args.work_dir, enable_ocr=args.ocr)
    total_paras = sum(len(d["paragraphs"]) for d in idx["documents"])
    print(f"[extract] case_id={idx['case_id']} docs={len(idx['documents'])} paragraphs={total_paras}")
    return 0


def cmd_scaffold(args: argparse.Namespace) -> int:
    cand, _ = init_nanopub_scaffold.build_scaffold(args.work_dir, max_candidates_per_doc=args.max_candidates)
    print(f"[scaffold] case_id={cand['case_id']} candidates={cand['total_candidates']}")
    return 0


def cmd_normalize_draft(args: argparse.Namespace) -> int:
    draft_path = args.draft or (args.work_dir / "nanopubs_draft.json")
    draft = read_json(draft_path)
    source_index = read_json(args.work_dir / "source_index.json")
    normalized, stats = audit_nanopubs.normalize_draft(
        draft=draft,
        source_index=source_index,
        snap_threshold=args.snap_threshold,
    )
    write_json_atomic(draft_path, normalized)
    print(
        f"[normalize-draft] nanopubs={len(normalized['nanopublications'])} "
        f"quotes_snapped={stats['quotes_snapped']} predicates_normalized={stats['predicates_normalized']} "
        f"anchors_synced={stats['anchors_synced']} ids_assigned={stats['ids_assigned']}"
    )
    return 0


def cmd_audit(args: argparse.Namespace) -> int:
    argv = ["--work-dir", str(args.work_dir)]
    if args.draft:
        argv.extend(["--draft", str(args.draft)])
    if args.strict:
        argv.append("--strict")
    return audit_nanopubs.main(argv)


def cmd_dedupe(args: argparse.Namespace) -> int:
    draft_path = args.draft or (args.work_dir / "nanopubs_draft.json")
    draft = read_json(draft_path)
    source_index = read_json(args.work_dir / "source_index.json")
    cleaned, merged_count = audit_nanopubs.deduplicate_draft(draft, source_index)
    write_json_atomic(draft_path, cleaned)
    print(f"[dedupe] merged={merged_count} remaining={len(cleaned['nanopublications'])}")
    return 0


def cmd_export(args: argparse.Namespace) -> int:
    try:
        res = export_nanopubs.export_all(
            work_dir=args.work_dir,
            output_dir=args.output_dir,
            draft_path=args.draft,
            allow_partial=args.allow_partial,
            strict=args.strict,
            status_override=args.status,
            status_reason_override=args.status_reason,
            contract_values_path=args.contract_values,
        )
    except export_nanopubs.ExportGateError as exc:
        if isinstance(exc.result, dict):
            r = exc.result
            print(
                f"[export] case_id={r.get('case_id')} status={r.get('status')} "
                f"case_status={r.get('case_status')} parse_status={r.get('parse_status')} "
                f"verification={(r.get('verification') or {}).get('status')} "
                f"status_reason={r.get('status_reason')} output={args.output_dir}"
            )
        print(f"[export] ERROR: {exc}", file=sys.stderr)
        return 1

    print(
        f"[export] case_id={res['case_id']} status={res['status']} "
        f"case_status={res.get('case_status')} parse_status={res.get('parse_status')} "
        f"verification={(res.get('verification') or {}).get('status')} "
        f"nanopublications={len(res['nanopublications'])} output={args.output_dir}"
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="nanopub_workflow.py",
        description="Nanopublication construction, deterministic verification, and multi-format export CLI (V2).",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # prepare
    p_prep = sub.add_parser("prepare", help="Run bootstrap + extract + scaffold in one Turn-1 command.")
    p_prep.add_argument("--input-dir", type=Path, default=Path("/input"))
    p_prep.add_argument("--work-dir", type=Path, default=Path("/app/work"))
    p_prep.add_argument("--output-dir", type=Path, default=Path("/app/output"))
    p_prep.add_argument("--ocr", action="store_true", help="Enable OCR fallback on scanned PDF pages.")
    p_prep.add_argument("--max-candidates", type=int, default=45)
    p_prep.set_defaults(func=cmd_prepare)

    # bootstrap
    p_boot = sub.add_parser("bootstrap", help="Discover polymorphic inputs and save early partial result.json.")
    p_boot.add_argument("--input-dir", type=Path, default=Path("/input"))
    p_boot.add_argument("--work-dir", type=Path, default=Path("/app/work"))
    p_boot.add_argument("--output-dir", type=Path, default=Path("/app/output"))
    p_boot.set_defaults(func=cmd_bootstrap)

    # extract
    p_ext = sub.add_parser("extract", help="Extract & index all sources into source_index.json.")
    p_ext.add_argument("--work-dir", type=Path, default=Path("/app/work"))
    p_ext.add_argument("--ocr", action="store_true")
    p_ext.set_defaults(func=cmd_extract)

    # scaffold
    p_scaf = sub.add_parser("scaffold", help="Generate claim_workbench.md, candidate_claims.json, and nanopubs_draft.json.")
    p_scaf.add_argument("--work-dir", type=Path, default=Path("/app/work"))
    p_scaf.add_argument("--max-candidates", type=int, default=45)
    p_scaf.set_defaults(func=cmd_scaffold)

    # normalize-draft + snap-quotes alias
    for cmd_name in ("normalize-draft", "snap-quotes"):
        p_norm = sub.add_parser(
            cmd_name,
            help="Snap minor quote drift (>=0.92 overlap in cited paragraph), map predicate aliases, sync anchors & Trusty URIs.",
        )
        p_norm.add_argument("--work-dir", type=Path, default=Path("/app/work"))
        p_norm.add_argument("--draft", type=Path, default=None)
        p_norm.add_argument("--snap-threshold", type=float, default=0.92)
        p_norm.set_defaults(func=cmd_normalize_draft)

    # dedupe
    p_dup = sub.add_parser("dedupe", help="Merge exact duplicate assertions into highest-specificity records.")
    p_dup.add_argument("--work-dir", type=Path, default=Path("/app/work"))
    p_dup.add_argument("--draft", type=Path, default=None)
    p_dup.set_defaults(func=cmd_dedupe)

    # audit
    p_aud = sub.add_parser("audit", help="Run 7-dimension deterministic auditor.")
    p_aud.add_argument("--work-dir", type=Path, default=Path("/app/work"))
    p_aud.add_argument("--draft", type=Path, default=None)
    p_aud.add_argument("--strict", action="store_true")
    p_aud.set_defaults(func=cmd_audit)

    # export
    p_exp = sub.add_parser("export", help="Run audit & contract-integrity gates and export W3C TriG/JSON-LD 1.1/JSONL/CSV/MD/result.json.")
    p_exp.add_argument("--work-dir", type=Path, default=Path("/app/work"))
    p_exp.add_argument("--output-dir", type=Path, default=Path("/app/output"))
    p_exp.add_argument("--draft", type=Path, default=None)
    p_exp.add_argument(
        "--contract-values",
        type=Path,
        default=None,
        help="Optional JSON file supplying explicit values for custom output_contract fields.",
    )
    p_exp.add_argument(
        "--strict",
        action="store_true",
        help="Exit 1 on any audit error or output_contract placeholder leak (overrides --allow-partial).",
    )
    p_exp.add_argument("--allow-partial", action="store_true")
    p_exp.add_argument(
        "--status",
        type=str,
        default=None,
        choices=["completed", "partial", "blocked", "unverifiable", "failed"],
    )
    p_exp.add_argument("--status-reason", type=str, default=None)
    p_exp.set_defaults(func=cmd_export)

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
