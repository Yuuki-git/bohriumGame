#!/usr/bin/env python3
"""Unified CLI wrapper for the literature-structured-notes workflow.

Subcommands:
- prepare   : Run Stages 1-3 (bootstrap + index + scaffold) in a single turn
- bootstrap : Stage 1 — input discovery & early honest result.json checkpoint
- index     : Stage 2 — layout-aware extraction & section-faithful indexing
- scaffold  : Stage 3 — structure-locked notes_draft.json generation
- verify    : Stage 4 — deterministic 5-axis grounding & consistency audit
- export    : Stage 5 — Markdown/JSON/JSONL/CSV & Harbor result.json export
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Optional, Sequence

sys.dont_write_bytecode = True

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from case_bootstrap import run_bootstrap  # noqa: E402
from common import read_json, write_json, write_text_utf8  # noqa: E402
from export_notes import export_all  # noqa: E402
from index_paper import build_paper_index  # noqa: E402
from init_notes_scaffold import build_notes_scaffold  # noqa: E402
from verify_notes import render_verification_markdown, snap_quotes, verify_notes  # noqa: E402


def apply_incremental_patch(notes: dict, patch: dict) -> dict:
    """Incrementally merge partial section/card/item updates into notes_draft.json."""
    stats = {
        "paper_card_updated": 0,
        "sections_updated": 0,
        "condition_boundaries_upserted": 0,
        "knowledge_items_upserted": 0,
        "task_answers_upserted": 0,
        "uncertainties_upserted": 0,
    }

    if isinstance(patch.get("metadata"), dict):
        notes.setdefault("metadata", {}).update(patch["metadata"])

    if isinstance(patch.get("paper_card"), dict):
        pc = notes.setdefault("paper_card", {})
        for fkey, fval in patch["paper_card"].items():
            if isinstance(fval, dict) and isinstance(pc.get(fkey), dict):
                pc[fkey].update(fval)
            else:
                pc[fkey] = fval
            stats["paper_card_updated"] += 1

    if isinstance(patch.get("section_summaries"), list):
        sec_list = notes.setdefault("section_summaries", [])
        idx_map = {s.get("section_id"): i for i, s in enumerate(sec_list) if isinstance(s, dict)}
        for ps in patch["section_summaries"]:
            if not isinstance(ps, dict):
                continue
            sid = ps.get("section_id")
            if sid in idx_map:
                sec_list[idx_map[sid]].update(ps)
            else:
                sec_list.append(ps)
                idx_map[sid] = len(sec_list) - 1
            stats["sections_updated"] += 1

    def _upsert_list(field: str, id_key: str, stat_key: str, drop_todo_stubs: bool = False) -> None:
        if not isinstance(patch.get(field), list):
            return
        cur = notes.setdefault(field, [])
        # Drop untouched synthetic scaffold TODO stubs only when non-empty replacement entries arrive
        if drop_todo_stubs and patch[field]:
            cur = [x for x in cur if not (isinstance(x, dict) and any(str(v).startswith("TODO:") for v in x.values()))]
            notes[field] = cur
        by_id = {x.get(id_key): i for i, x in enumerate(cur) if isinstance(x, dict) and x.get(id_key)}
        for item in patch[field]:
            if not isinstance(item, dict):
                continue
            iid = item.get(id_key)
            if iid and iid in by_id:
                cur[by_id[iid]].update(item)
            else:
                cur.append(item)
                if iid:
                    by_id[iid] = len(cur) - 1
            stats[stat_key] += 1

    _upsert_list("condition_boundaries", "boundary_id", "condition_boundaries_upserted", drop_todo_stubs=True)
    _upsert_list("knowledge_items", "item_id", "knowledge_items_upserted", drop_todo_stubs=True)
    _upsert_list("task_specific_answers", "question_id", "task_answers_upserted", drop_todo_stubs=False)
    _upsert_list("uncertainty_and_conflicts", "issue_id", "uncertainties_upserted", drop_todo_stubs=False)
    return stats


def cmd_patch(args: argparse.Namespace) -> int:
    notes = read_json(args.notes)
    patch_data = read_json(args.patch_file)
    if not isinstance(patch_data, dict):
        print(json.dumps({"error": "patch-file must contain a JSON object."}, ensure_ascii=False))
        return 1
    stats = apply_incremental_patch(notes, patch_data)
    write_json(args.notes, notes)
    print(json.dumps({"stage": "patch", "notes_path": str(args.notes), "stats": stats}, ensure_ascii=False, indent=2))
    return 0


def cmd_snap_quotes(args: argparse.Namespace) -> int:
    paper_index = read_json(args.index)
    notes = read_json(args.notes)
    res = snap_quotes(paper_index, notes)
    write_json(args.notes, notes)
    print(json.dumps({"stage": "snap-quotes", "notes_path": str(args.notes), **res}, ensure_ascii=False, indent=2))
    return 0


def cmd_prepare(args: argparse.Namespace) -> int:
    """Run Stages 1 + 2 + 3 sequentially to save DeepSeek Harness turns."""
    input_dir = args.input_dir if (args.input_dir and args.input_dir.exists()) else None
    boot = run_bootstrap(
        input_dir=input_dir,
        work_dir=args.work_dir,
        output_dir=args.output_dir,
        case_file=args.case_file,
        task_file=args.task_file,
        explicit_sources=args.source,
    )
    manifest_path = Path(boot["manifest_path"])
    manifest = read_json(manifest_path)

    if not manifest.get("source_files"):
        print(
            json.dumps(
                {
                    "stage": "prepare",
                    "status": "failed",
                    "bootstrap": boot,
                    "error": "No supported source documents discovered; stopping before indexing.",
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 1

    idx_summary = build_paper_index(
        source_entries=manifest["source_files"],
        work_dir=args.work_dir,
        ocr_fallback=not args.no_ocr_fallback,
        render_problem_pages=args.render_problem_pages,
    )
    paper_index = read_json(Path(idx_summary["index_path"]))

    scaffold = build_notes_scaffold(paper_index, manifest)
    draft_path = args.work_dir / "notes_draft.json"
    write_json(draft_path, scaffold)

    print(
        json.dumps(
            {
                "stage": "prepare",
                "status": "ready_for_authoring",
                "case_id": boot["case_id"],
                "output_language": boot["output_language"],
                "manifest_path": str(manifest_path),
                "index_path": idx_summary["index_path"],
                "outline_path": idx_summary["outline_path"],
                "sections_text_dir": idx_summary["sections_text_dir"],
                "notes_draft_path": str(draft_path),
                "early_result_path": boot["result_path"],
                "diagnostics": idx_summary["diagnostics"],
                "next_steps": [
                    f"1. Read {idx_summary['outline_path']} to inspect native sections, diagnostics, and reading batches.",
                    f"2. Read section files under {idx_summary['sections_text_dir']} and populate {draft_path}.",
                    "3. Run `notes_workflow.py verify` and fix any reported errors until errors_count == 0.",
                    "4. Run `notes_workflow.py export` to generate final /app/output deliverables and result.json.",
                ],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def cmd_bootstrap(args: argparse.Namespace) -> int:
    input_dir = args.input_dir if (args.input_dir and args.input_dir.exists()) else None
    summary = run_bootstrap(
        input_dir=input_dir,
        work_dir=args.work_dir,
        output_dir=args.output_dir,
        case_file=args.case_file,
        task_file=args.task_file,
        explicit_sources=args.source,
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


def cmd_index(args: argparse.Namespace) -> int:
    manifest = read_json(args.manifest) if (args.manifest and args.manifest.exists()) else {}
    sources = list(manifest.get("source_files") or [])
    for idx, p in enumerate(args.input, start=len(sources) + 1):
        rp = p.resolve()
        sources.append({"doc_id": f"d{idx}", "filename": rp.name, "path": str(rp)})
    if not sources:
        print(json.dumps({"error": "No source files supplied."}, ensure_ascii=False))
        return 1
    summary = build_paper_index(
        source_entries=sources,
        work_dir=args.work_dir,
        ocr_fallback=not args.no_ocr_fallback,
        render_problem_pages=args.render_problem_pages,
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


def cmd_scaffold(args: argparse.Namespace) -> int:
    paper_index = read_json(args.index)
    manifest = read_json(args.manifest) if (args.manifest and args.manifest.exists()) else None
    scaffold = build_notes_scaffold(paper_index, manifest)
    write_json(args.output, scaffold)
    print(
        json.dumps(
            {
                "scaffold_path": str(args.output),
                "section_summaries_seeded": len(scaffold["section_summaries"]),
                "paper_card_fields": len(scaffold["paper_card"]),
                "task_questions_seeded": len(scaffold["task_specific_answers"]),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def cmd_verify(args: argparse.Namespace) -> int:
    paper_index = read_json(args.index)
    notes = read_json(args.notes)
    snap_info = None
    if getattr(args, "snap_quotes", False):
        snap_info = snap_quotes(paper_index, notes)
        write_json(args.notes, notes)
    report = verify_notes(paper_index, notes)
    write_json(args.report_json, report)
    write_text_utf8(args.report_md, render_verification_markdown(report))
    print(
        json.dumps(
            {
                "passed": report["passed"],
                "report_json": str(args.report_json),
                "report_md": str(args.report_md),
                "snap_quotes": snap_info,
                "summary_metrics": report["summary_metrics"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    if args.strict and not report["passed"]:
        return 1
    return 0


def cmd_export(args: argparse.Namespace) -> int:
    summary = export_all(
        notes_path=args.notes,
        index_path=args.index,
        output_dir=args.output_dir,
        verification_path=args.verification,
        manifest_path=args.manifest,
        contract_values_path=args.contract_values,
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Unified CLI for literature-structured-notes skill.")
    sub = parser.add_subparsers(dest="command", required=True)

    # prepare
    p_prep = sub.add_parser("prepare", help="Run bootstrap + index + scaffold in one step.")
    p_prep.add_argument("--input-dir", type=Path, default=Path("/input"))
    p_prep.add_argument("--work-dir", type=Path, default=Path("/app/work"))
    p_prep.add_argument("--output-dir", type=Path, default=Path("/app/output"))
    p_prep.add_argument("--case-file", type=Path, default=None)
    p_prep.add_argument("--task-file", type=Path, default=None)
    p_prep.add_argument("--source", type=Path, action="append", default=[])
    p_prep.add_argument("--no-ocr-fallback", action="store_true")
    p_prep.add_argument("--render-problem-pages", action="store_true")
    p_prep.set_defaults(func=cmd_prepare)

    # bootstrap
    p_boot = sub.add_parser("bootstrap", help="Stage 1: Bootstrap & early checkpoint.")
    p_boot.add_argument("--input-dir", type=Path, default=Path("/input"))
    p_boot.add_argument("--work-dir", type=Path, default=Path("/app/work"))
    p_boot.add_argument("--output-dir", type=Path, default=Path("/app/output"))
    p_boot.add_argument("--case-file", type=Path, default=None)
    p_boot.add_argument("--task-file", type=Path, default=None)
    p_boot.add_argument("--source", type=Path, action="append", default=[])
    p_boot.set_defaults(func=cmd_bootstrap)

    # index
    p_idx = sub.add_parser("index", help="Stage 2: Extract & index paper.")
    p_idx.add_argument("--manifest", type=Path, default=Path("/app/work/bootstrap_manifest.json"))
    p_idx.add_argument("--input", type=Path, action="append", default=[])
    p_idx.add_argument("--work-dir", type=Path, default=Path("/app/work"))
    p_idx.add_argument("--no-ocr-fallback", action="store_true")
    p_idx.add_argument("--render-problem-pages", action="store_true")
    p_idx.set_defaults(func=cmd_index)

    # scaffold
    p_scaf = sub.add_parser("scaffold", help="Stage 3: Generate notes_draft.json scaffold.")
    p_scaf.add_argument("--index", type=Path, default=Path("/app/work/paper_index.json"))
    p_scaf.add_argument("--manifest", type=Path, default=Path("/app/work/bootstrap_manifest.json"))
    p_scaf.add_argument("--output", type=Path, default=Path("/app/work/notes_draft.json"))
    p_scaf.set_defaults(func=cmd_scaffold)

    # patch
    p_pat = sub.add_parser("patch", help="Incrementally merge partial section/card/item updates into notes_draft.json.")
    p_pat.add_argument("--notes", type=Path, default=Path("/app/work/notes_draft.json"))
    p_pat.add_argument("--patch-file", type=Path, required=True)
    p_pat.set_defaults(func=cmd_patch)

    # snap-quotes
    p_snap = sub.add_parser("snap-quotes", help="Deterministically snap >=0.92 quotes and align anchor metadata.")
    p_snap.add_argument("--index", type=Path, default=Path("/app/work/paper_index.json"))
    p_snap.add_argument("--notes", type=Path, default=Path("/app/work/notes_draft.json"))
    p_snap.set_defaults(func=cmd_snap_quotes)

    # verify
    p_ver = sub.add_parser("verify", help="Stage 4: Run 5-axis grounding & consistency audit.")
    p_ver.add_argument("--index", type=Path, default=Path("/app/work/paper_index.json"))
    p_ver.add_argument("--notes", type=Path, default=Path("/app/work/notes_draft.json"))
    p_ver.add_argument("--report-json", type=Path, default=Path("/app/work/verification_report.json"))
    p_ver.add_argument("--report-md", type=Path, default=Path("/app/work/verification_report.md"))
    p_ver.add_argument("--snap-quotes", action="store_true")
    p_ver.add_argument("--strict", action="store_true")
    p_ver.set_defaults(func=cmd_verify)

    # export
    p_exp = sub.add_parser("export", help="Stage 5: Export reusable notes & Harbor result.json.")
    p_exp.add_argument("--notes", type=Path, default=Path("/app/work/notes_draft.json"))
    p_exp.add_argument("--index", type=Path, default=Path("/app/work/paper_index.json"))
    p_exp.add_argument("--verification", type=Path, default=Path("/app/work/verification_report.json"))
    p_exp.add_argument("--manifest", type=Path, default=Path("/app/work/bootstrap_manifest.json"))
    p_exp.add_argument("--output-dir", type=Path, default=Path("/app/output"))
    p_exp.add_argument("--contract-values", type=Path, default=None)
    p_exp.set_defaults(func=cmd_export)

    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
