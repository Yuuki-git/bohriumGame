#!/usr/bin/env python3
"""Export matplotlib make_figure() to spec-compliant TIFF/PDF/EPS and run real-file preflight."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from artwork_common import Invalid, no_links, normalize, read_json, sha256, write_json
from artwork_preflight import run_preflight
from artwork_remediate import render_and_export
from file_probe import ProbeError

VERSION = "3.0.0"


def _read_optional_sibling_case(reqpath):
    cand = reqpath.parent / "case.json"
    if cand == reqpath or not cand.is_file():
        return {}
    try:
        obj = read_json(cand)
        return obj if isinstance(obj, dict) else {}
    except Exception:
        return {}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("requirements", help="Path to requirements JSON file")
    parser.add_argument("plot_script", help="Path to Python plotting script providing make_figure()")
    parser.add_argument("output_dir", help="Target directory for exported figure and preflight.json")
    parser.add_argument("--contract", help="Optional platform contract JSON")
    parser.add_argument("--result-map", help="Optional JSON-pointer binding map for --contract")
    args = parser.parse_args()

    reqpath = Path(args.requirements).absolute()
    source = Path(args.plot_script).absolute()
    out = Path(args.output_dir).absolute()

    try:
        for p in (reqpath, source, out):
            no_links(p)
        if not reqpath.is_file():
            raise Invalid("requirements file not found: " + str(reqpath))
        if not source.is_file():
            raise Invalid("plot script not found: " + str(source))
        if out.resolve() in (reqpath.resolve(), source.resolve()):
            raise Invalid("output_dir cannot alias an input file")

        out.mkdir(parents=True, exist_ok=True)
        if not out.is_dir():
            raise Invalid("output_dir must be a directory")

        raw_req = read_json(reqpath)
        spec = normalize(raw_req)
        target = out / spec["file_name"]
        no_links(target)
        for deliverable in (target, out / "preflight.json", out / "result.json"):
            if deliverable.resolve() in (reqpath.resolve(), source.resolve()):
                raise Invalid("deliverable path collides with an input file")

        # Validate optional ICC profile path if provided
        if spec.get("icc_profile"):
            prof = Path(spec["icc_profile"]).absolute()
            no_links(prof)
            if not prof.is_file():
                raise Invalid("ICC profile file not found: " + str(prof))

        # Step 1: Load plot script, remediate figure, and export target file
        export_info = render_and_export(source, target, spec)

        # Step 2: Independently measure the real exported file on disk
        has_text_hint = export_info.get("visible_text_count", 0) > 0
        report, probe_details = run_preflight(target, spec, has_text_hint=has_text_hint)

        # Step 3: Write official v2 preflight.json
        write_json(out / "preflight.json", report)

        # Step 4: Write clean result.json (supporting optional --contract / --result-map)
        failed_checks = [k for k, v in report["checks"].items() if v.get("pass") is not True]
        artifact_meta = {
            "file_name": target.name,
            "bytes": target.stat().st_size,
            "sha256": sha256(target),
            "format": probe_details.get("file_probe", {}).get("format", spec["format"]),
        }
        sibling_case = _read_optional_sibling_case(reqpath)
        case_id = spec.get("case_id") or sibling_case.get("case_id")
        output_contract = spec.get("output_contract") or sibling_case.get("output_contract")

        result = None
        if args.contract and args.result_map:
            from contract_adapter import apply_bindings, find_schema, validate_schema

            contract_path = Path(args.contract).absolute()
            map_path = Path(args.result_map).absolute()
            no_links(contract_path)
            no_links(map_path)
            contract = read_json(contract_path)
            bindings = read_json(map_path)
            schema = find_schema(contract)
            if schema is None:
                raise Invalid("no result schema found in contract")
            evidence = {
                "source_executed": True,
                "file_exported": True,
                "checks_pass": report["all_pass"],
                "contract_valid": True,
                "outputs": [artifact_meta],
                "all_pass": report["all_pass"],
                "failed_checks": failed_checks,
            }
            report_ctx = {**report, "artifact": artifact_meta}
            result = apply_bindings(bindings, contract, report_ctx, evidence, schema)
            validate_schema(result, schema)

        if result is None:
            all_ok = bool(report["all_pass"])
            result = {
                "schema": "local_result_v3",
                "status": "completed" if all_ok else "failed",
                "parse_status": "ok",
                "case_status": "completed" if all_ok else "partial",
                "all_pass": all_ok,
                "failed_checks": failed_checks,
                "outputs": [artifact_meta],
                "artifacts": {
                    "artwork": target.name,
                    "preflight": "preflight.json",
                    "result": "result.json",
                },
                "verification": {
                    "status": "complete" if all_ok else "partial",
                    "all_pass": all_ok,
                    "failed_checks": failed_checks,
                    "preflight_sha256": sha256(out / "preflight.json"),
                },
            }
            if case_id:
                result["case_id"] = case_id
            if output_contract is not None:
                result["output_contract"] = output_contract

        write_json(out / "result.json", result)

        print(json.dumps({
            "file": report["file"],
            "all_pass": report["all_pass"],
            "failed_checks": failed_checks,
            "outside_text_count": export_info.get("outside_count", 0),
        }, ensure_ascii=False))
        return 0

    except (Invalid, ProbeError, OSError, ValueError, TypeError, KeyError, RuntimeError) as exc:
        reason = type(exc).__name__ + ": " + str(exc)
        print(json.dumps({"error": reason[:800], "all_pass": False}, ensure_ascii=False), file=sys.stderr)
        return 2
    except Exception as exc:
        reason = type(exc).__name__ + ": " + str(exc)
        print(json.dumps({"error": reason[:800], "all_pass": False}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
