#!/usr/bin/env python3
"""Unified CLI entry point for the Literature Knowledge Graph Construction skill.

Commands:
  prepare       Run bootstrap + ingest + alignment brief + scaffold in one budget-saving command
  bootstrap     Stage 1: inspect inputs, isolate primary root metadata, write partial result.json
  ingest        Stage 2: polymorphic multi-paper corpus ingest, dedup, JATS XML check, alignment_brief.md
  verify-xml    Inspect JATS XML sub/sup/inline-formula/table verification findings
  scaffold      Stage 3: initialize kg_draft.json with ontology and cross-paper review queue
  merge-patch   Merge per-paper partial JSON patches cleanly into kg_draft.json
  normalize-kg  Snap minor quote drift (>=0.90), canonicalize aliases, tag XML refs, deduplicate edges
  snap-quotes   Alias for normalize-kg
  add-entity    Add/update a single grounded node JSON object
  add-edge      Add/update a single grounded edge JSON object
  add-decision  Add/update a merge or non-merge decision JSON object
  audit         Stage 4: run 8-dimension deterministic auditor (--strict exits 1 on errors)
  query         Stage 5: run pure-Python deterministic graph query engine (6-query default suite)
  update        Stage 5b: incrementally merge a new paper subgraph preserving 100% base node IDs
  export        Stage 6: export JSON/CSV/GraphML/Mermaid/MD/CJK-PNG + contract-populated result.json
"""

import sys

sys.dont_write_bytecode = True

import argparse
from pathlib import Path
from typing import List, Optional

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from audit_kg import run_audit
from case_bootstrap import run_bootstrap
from common import DEFAULT_INPUT_DIR, DEFAULT_OUTPUT_DIR, DEFAULT_WORK_DIR, parse_jats_xml, read_json
from export_kg import run_export
from incremental_update import run_incremental_update
from ingest_corpus import run_ingest
from init_kg_scaffold import run_scaffold
from kg_authoring import add_decision_cli, add_edge_cli, add_entity_cli, merge_patch, normalize_kg
from query_kg import (
    GraphIndex,
    query_attribution_and_evidence,
    query_conflicts_and_conditions,
    query_cross_paper_compare,
    query_gap_honesty,
    query_hubs_and_communities,
    query_neighbors,
    query_paths,
    query_pattern,
    run_default_suite,
)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="kg_workflow.py",
        description="Unified CLI for Evidence-Grounded Multi-Paper Literature Knowledge Graph Construction.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # prepare (bootstrap + ingest + scaffold)
    p_prep = sub.add_parser("prepare", help="Run bootstrap + ingest + scaffold in one step.")
    p_prep.add_argument("--input-dir", type=Path, default=DEFAULT_INPUT_DIR)
    p_prep.add_argument("--work-dir", type=Path, default=DEFAULT_WORK_DIR)
    p_prep.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    p_prep.add_argument("--overwrite-scaffold", action="store_true")

    # bootstrap
    p_boot = sub.add_parser("bootstrap")
    p_boot.add_argument("--input-dir", type=Path, default=DEFAULT_INPUT_DIR)
    p_boot.add_argument("--work-dir", type=Path, default=DEFAULT_WORK_DIR)
    p_boot.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)

    # ingest
    p_ing = sub.add_parser("ingest")
    p_ing.add_argument("--input-dir", type=Path, default=DEFAULT_INPUT_DIR)
    p_ing.add_argument("--work-dir", type=Path, default=DEFAULT_WORK_DIR)

    # verify-xml
    p_xml = sub.add_parser("verify-xml", help="Print JATS XML formula/subscript/superscript verification summary.")
    p_xml.add_argument("--work-dir", type=Path, default=DEFAULT_WORK_DIR)
    p_xml.add_argument("--xml-file", type=Path, default=None)

    # scaffold
    p_sc = sub.add_parser("scaffold")
    p_sc.add_argument("--work-dir", type=Path, default=DEFAULT_WORK_DIR)
    p_sc.add_argument("--overwrite", action="store_true")

    # normalize-kg (alias: snap-quotes)
    for norm_cmd in ("normalize-kg", "snap-quotes"):
        p_norm = sub.add_parser(norm_cmd, help="Snap minor quote drift (>=0.90 in exact paragraph), canonicalize aliases, link JATS XML, and deduplicate exact edges.")
        p_norm.add_argument("--kg", type=Path, required=True)
        p_norm.add_argument("--corpus-index", type=Path, default=None)
        p_norm.add_argument("--work-dir", type=Path, default=DEFAULT_WORK_DIR)
        p_norm.add_argument("--out", type=Path, default=None)
        p_norm.add_argument("--min-ratio", type=float, default=0.90)

    # merge-patch
    p_mp = sub.add_parser("merge-patch", help="Merge a partial per-paper JSON patch cleanly into kg_draft.json.")
    p_mp.add_argument("--kg", type=Path, required=True)
    p_mp.add_argument("--patch", type=Path, required=True)
    p_mp.add_argument("--out", type=Path, default=None)
    p_mp.add_argument("--overwrite-existing", action="store_true")

    # add-entity / add-edge / add-decision
    p_ae = sub.add_parser("add-entity", help="Add or update a single grounded entity JSON object.")
    p_ae.add_argument("--kg", type=Path, required=True)
    p_ae.add_argument("--json", required=True)

    p_aed = sub.add_parser("add-edge", help="Add or update a single grounded edge JSON object.")
    p_aed.add_argument("--kg", type=Path, required=True)
    p_aed.add_argument("--json", required=True)

    p_ad = sub.add_parser("add-decision", help="Add or update a merge or non-merge decision JSON object.")
    p_ad.add_argument("--kg", type=Path, required=True)
    p_ad.add_argument("--kind", choices=["merge", "non-merge"], required=True)
    p_ad.add_argument("--json", required=True)

    # audit
    p_aud = sub.add_parser("audit")
    p_aud.add_argument("--kg", type=Path, required=True)
    p_aud.add_argument("--corpus-index", type=Path, default=None)
    p_aud.add_argument("--work-dir", type=Path, default=DEFAULT_WORK_DIR)
    p_aud.add_argument("--query-results", type=Path, default=None)
    p_aud.add_argument("--require-queries", action="store_true")
    p_aud.add_argument("--strict", action="store_true")

    # query
    p_q = sub.add_parser("query")
    p_q.add_argument("--kg", type=Path, required=True)
    p_q.add_argument("--work-dir", type=Path, default=DEFAULT_WORK_DIR)
    p_q.add_argument("--mode", choices=["default-suite", "neighbors", "path", "cross-paper", "conflicts", "attribution", "hubs", "pattern", "gap-check"], default="default-suite")
    p_q.add_argument("--custom-spec", type=Path, default=None)
    p_q.add_argument("--seed", default=None)
    p_q.add_argument("--hops", type=int, default=1)
    p_q.add_argument("--source", default=None)
    p_q.add_argument("--target", default=None)
    p_q.add_argument("--max-hops", type=int, default=4)
    p_q.add_argument("--top-k", type=int, default=6)
    p_q.add_argument("--subject-type", default=None)
    p_q.add_argument("--relation-type", default=None)
    p_q.add_argument("--object-type", default=None)
    p_q.add_argument("--source-id", default=None)

    # update
    p_up = sub.add_parser("update")
    p_up.add_argument("--base-kg", type=Path, required=True)
    p_up.add_argument("--delta-kg", type=Path, required=True)
    p_up.add_argument("--out-kg", type=Path, default=None)
    p_up.add_argument("--work-dir", type=Path, default=DEFAULT_WORK_DIR)

    # export
    p_exp = sub.add_parser("export")
    p_exp.add_argument("--kg", type=Path, required=True)
    p_exp.add_argument("--input-dir", type=Path, default=DEFAULT_INPUT_DIR)
    p_exp.add_argument("--work-dir", type=Path, default=DEFAULT_WORK_DIR)
    p_exp.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    p_exp.add_argument("--query-results", type=Path, default=None)
    p_exp.add_argument("--audit-report", type=Path, default=None)
    p_exp.add_argument("--contract-values", type=Path, default=None)
    p_exp.add_argument("--allow-partial", action="store_true")
    p_exp.add_argument("--no-preview", action="store_true")

    args = parser.parse_args(argv)

    if args.command == "prepare":
        bm = run_bootstrap(args.input_dir, args.work_dir, args.output_dir)
        ci = run_ingest(args.input_dir, args.work_dir)
        sc = run_scaffold(args.work_dir, overwrite=args.overwrite_scaffold)
        print(
            f"[prepare] case_id={bm.get('case_id')} papers={ci['independent_paper_count']} ({', '.join(ci['independent_source_ids'])}) "
            f"paragraphs={ci['total_paragraphs']} no_pdf_pages={ci['no_pdf_pages']} "
            f"xml_formulas={ci['jats_xml_summary']['formula_enriched_count']} reading_packs={len(ci['reading_pack_files'])} "
            f"contract_keys={bm.get('output_contract_keys', [])}"
        )
        print(f"[prepare] Alignment brief: {ci.get('alignment_brief_file')}")
        print(f"[prepare] Next: inspect alignment_brief.md & reading packs in {args.work_dir / 'reading'}, then populate {args.work_dir / 'kg_draft.json'} via merge-patch.")
        return 0

    if args.command == "bootstrap":
        bm = run_bootstrap(args.input_dir, args.work_dir, args.output_dir)
        print(f"[bootstrap] case_id={bm.get('case_id')} mode={bm['bundle_mode']} no_pdf_pages={bm['no_pdf_pages']}")
        return 0

    if args.command == "ingest":
        ci = run_ingest(args.input_dir, args.work_dir)
        print(f"[ingest] papers={ci['independent_paper_count']} paragraphs={ci['total_paragraphs']} xml_formulas={ci['jats_xml_summary']['formula_enriched_count']}")
        return 0

    if args.command == "verify-xml":
        if args.xml_file:
            rep = parse_jats_xml(args.xml_file)
            print(f"[verify-xml] file={rep['xml_file']} ok={rep['parsed_ok']} paras={len(rep['paragraphs_ordered'])} formula_paras={rep['formula_paragraph_count']} tables={len(rep['tables'])}")
            for p in rep["paragraphs_ordered"]:
                if p["has_formula_or_script"]:
                    print(f"  [{p['paragraph_id']}] {p['marked_text'][:220]}")
        else:
            vpath = args.work_dir / "jats_xml_verification.json"
            if not vpath.exists():
                print(f"[verify-xml] No verification file found at {vpath}; run ingest first.")
                return 1
            ver = read_json(vpath)
            print(f"[verify-xml] matched={ver['matched_paragraphs']} formula_enriched={len(ver['formula_enriched_paragraphs'])} tables={len(ver['tables_extracted'])}")
            for fp in ver["formula_enriched_paragraphs"]:
                print(f"  [{fp['source_id']} | {fp['paragraph_id']}] JSON: {fp['json_linearized_excerpt'][:110]}")
                print(f"       XML : {fp['xml_marked_excerpt'][:110]}")
        return 0

    if args.command == "scaffold":
        sc = run_scaffold(args.work_dir, overwrite=args.overwrite)
        print(f"[scaffold] papers={len(sc['papers'])} draft={args.work_dir / 'kg_draft.json'}")
        return 0

    if args.command in ("normalize-kg", "snap-quotes"):
        cpath = args.corpus_index or (args.work_dir / "corpus_index.json")
        log = normalize_kg(args.kg, cpath, args.work_dir, out_path=args.out, min_ratio=args.min_ratio)
        print(
            f"[normalize-kg] snapped_quotes={len(log['quotes_snapped'])} unsnapped={len(log['quotes_unsnapped_below_threshold'])} "
            f"rel_aliases={len(log['relation_types_canonicalized'])} ent_aliases={len(log['entity_types_canonicalized'])} "
            f"dup_edges_removed={len(log['duplicate_edges_removed'])} xml_tagged={log['xml_verified_refs_tagged']}"
        )
        return 0

    if args.command == "merge-patch":
        st = merge_patch(args.kg, args.patch, out_path=args.out, overwrite_existing=args.overwrite_existing)
        print(f"[merge-patch] {st}")
        return 0

    if args.command == "add-entity":
        print(f"[add-entity] {add_entity_cli(args.kg, args.json)}")
        return 0

    if args.command == "add-edge":
        print(f"[add-edge] {add_edge_cli(args.kg, args.json)}")
        return 0

    if args.command == "add-decision":
        print(f"[add-decision] {add_decision_cli(args.kg, args.kind, args.json)}")
        return 0

    if args.command == "audit":
        cpath = args.corpus_index or (args.work_dir / "corpus_index.json")
        rep = run_audit(
            kg_path=args.kg,
            corpus_index_path=cpath,
            work_dir=args.work_dir,
            query_results_path=args.query_results,
            require_queries=args.require_queries,
        )
        print(f"[audit] status={'PASS' if rep['passed'] else 'FAIL'} errors={rep['error_count']} warnings={rep['warning_count']}")
        for err in rep["errors"][:25]:
            print(f"  [ERROR][{err['code']}] ({err.get('target_id')}): {err['message']}")
        return 1 if (args.strict and not rep["passed"]) else 0

    if args.command == "query":
        if args.mode == "default-suite":
            res = run_default_suite(args.kg, args.work_dir, custom_spec_path=args.custom_spec)
            print(f"[query] executed {res['total_queries_executed']} queries -> {args.work_dir / 'query_results.json'}")
            return 0
        g = GraphIndex(read_json(args.kg))
        if args.mode == "neighbors":
            out = query_neighbors(g, args.seed or "", hops=args.hops)
        elif args.mode == "path":
            out = query_paths(g, args.source or "", args.target or "", max_hops=args.max_hops)
        elif args.mode == "cross-paper":
            out = query_cross_paper_compare(g)
        elif args.mode == "conflicts":
            out = query_conflicts_and_conditions(g)
        elif args.mode == "attribution":
            out = query_attribution_and_evidence(g)
        elif args.mode == "hubs":
            out = query_hubs_and_communities(g, top_k=args.top_k)
        elif args.mode == "pattern":
            out = query_pattern(g, args.subject_type, args.relation_type, args.object_type, args.source_id)
        else:
            out = query_gap_honesty(g)
        print(f"[query:{args.mode}] status={out['answer_status']} summary={out['summary']}")
        return 0

    if args.command == "update":
        out_kg = args.out_kg or (args.work_dir / "updated_kg.json")
        log = run_incremental_update(args.base_kg, args.delta_kg, out_kg, args.work_dir)
        print(
            f"[update] preserved_base_nodes={log['preserved_base_node_ids_count']} "
            f"added_nodes={len(log['added_nodes'])} merged={len(log['merged_aliases'])} "
            f"non_merge_guarded={len(log['non_merge_guarded'])} conflicts={len(log['conflicting_edges'])}"
        )
        return 0

    if args.command == "export":
        res = run_export(
            kg_path=args.kg,
            input_dir=args.input_dir,
            work_dir=args.work_dir,
            output_dir=args.output_dir,
            query_results_path=args.query_results,
            audit_report_path=args.audit_report,
            contract_values_path=args.contract_values,
            render_preview=not args.no_preview,
            allow_partial=args.allow_partial,
        )
        print(f"[export] status={res['status']} artifacts={res['artifacts']}")
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
