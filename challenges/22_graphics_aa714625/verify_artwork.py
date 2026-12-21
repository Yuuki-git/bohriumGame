#!/usr/bin/env python3
"""Independent standard-library manifest/hash/report verifier and optional review registrar."""
import argparse
import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent))
from artwork_common import Invalid, check, no_links, read_json, sha256, summarize, write_json
from file_probe import inspect as probe_file


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("output_dir")
    p.add_argument("--visual", help="optional hash-bound human review JSON")
    p.add_argument("--contract")
    p.add_argument("--result-map")
    a = p.parse_args()
    out = Path(a.output_dir).absolute()
    try:
        no_links(out)
        report = read_json(out / "preflight.json")
        result = read_json(out / "result.json")
        checks = report.get("checks")
        if not isinstance(checks, dict) or not checks:
            raise Invalid("preflight checks must be a nonempty object")
        for name, item in checks.items():
            if not isinstance(item, dict) or not all(k in item for k in ("required", "measured", "pass")) or type(item["pass"]) is not bool:
                raise Invalid("malformed check: " + str(name))
        artifact = report.get("artifact")
        if artifact:
            name = artifact.get("file_name")
            if not isinstance(name, str) or Path(name).name != name:
                raise Invalid("unsafe artifact name in manifest")
            path = out / name
            no_links(path)
            if not path.is_file():
                raise Invalid("manifest artifact missing")
            observed = {"file_name": path.name, "bytes": path.stat().st_size, "sha256": sha256(path)}
            if observed["bytes"] != artifact.get("bytes") or observed["sha256"] != artifact.get("sha256"):
                raise Invalid("artifact file changed since preflight")
            measured_probe = probe_file(path)
            if measured_probe.get("format") != report.get("file_probe", {}).get("format"):
                raise Invalid("artifact format signature disagrees with its preflight manifest")
            fmt_meas = checks.get("format", {}).get("measured")
            probed_fmt = fmt_meas.get("probed_format") if isinstance(fmt_meas, dict) else fmt_meas
            if probed_fmt != measured_probe.get("format"):
                raise Invalid("format check disagrees with independently probed artifact")
            if checks.get("file_size", {}).get("measured") != observed["bytes"]:
                raise Invalid("file-size check disagrees with actual artifact byte count")

        if a.visual:
            visual_path = Path(a.visual).absolute()
            no_links(visual_path)
            if not visual_path.is_file() or visual_path.parent == out:
                raise Invalid("visual review must be a separate existing file")
            review = read_json(visual_path)
            if not artifact:
                raise Invalid("cannot review without a measured artifact")
            if review.get("artifact_sha256") != artifact.get("sha256"):
                raise Invalid("visual review is bound to a different output file")
            previews = report.get("rendering", {}).get("previews", [])
            preview_hashes = {}
            for rel in previews:
                ppath = out / rel
                no_links(ppath)
                if not ppath.is_file():
                    raise Invalid("rendered preview missing: " + rel)
                preview_hashes[rel] = sha256(ppath)
            if previews and review.get("preview_sha256s") != preview_hashes:
                raise Invalid("visual review preview hashes do not match current previews")
            panels = review.get("panels")
            if not isinstance(panels, list) or not panels:
                raise Invalid("visual review requires nonempty panel-by-panel records")
            for i, panel in enumerate(panels):
                if not isinstance(panel, dict) or panel.get("reviewed") is not True or panel.get("complete") is not True:
                    raise Invalid("panel " + str(i) + " is not explicitly reviewed and complete")
                if not all(k in panel for k in ("panel", "text", "edge_clearance", "clipping", "overlap")):
                    raise Invalid("panel review requires panel/text/edge_clearance/clipping/overlap fields")
                if any(panel[k] not in ("pass", "none", "clear", "no") for k in ("text", "edge_clearance", "clipping", "overlap")):
                    raise Invalid("panel " + str(i) + " has a failed or ambiguous visual finding")
            report["visual_review"] = {
                "status": "human-reviewed",
                "pass": True,
                "review_file": Path(a.visual).name,
                "artifact_sha256": artifact["sha256"],
                "preview_sha256s": preview_hashes,
                "panel_count": len(panels),
                "reviewed_at": review.get("reviewed_at"),
            }
            report["checks"]["manual_visual_review"] = check(
                "every final-size panel reviewed against exact artifact hash",
                {"panel_count": len(panels), "artifact_sha256": artifact["sha256"]},
                True,
                "reviewer-provided human checklist cross-checked against current files",
            )

        summarize(report)

        if a.contract and a.result_map:
            cp = Path(a.contract).absolute()
            mp = Path(a.result_map).absolute()
            no_links(cp)
            no_links(mp)
            if not cp.is_file() or not mp.is_file():
                raise Invalid("contract and result-map must be existing files")
            contract = read_json(cp)
            bindings = read_json(mp)
            from contract_adapter import apply_bindings, find_schema, validate_schema
            schema = find_schema(contract)
            if schema is None:
                raise Invalid("no result schema found in contract")
            evidence = {
                "source_executed": True,
                "file_exported": bool(artifact),
                "checks_pass": all(x.get("pass") is True for k, x in checks.items() if k != "result_contract"),
                "contract_valid": True,
                "outputs": [artifact] if artifact else [],
                "all_pass": report["all_pass"],
                "failed_checks": report["failed_checks"],
            }
            try:
                mapped = apply_bindings(bindings, contract, report, evidence, schema)
                validate_schema(mapped, schema)
                report["checks"]["result_contract"] = check(
                    "real contract schema; every required field explicitly bound",
                    {"validated": True, "fields": sorted(mapped)},
                    True,
                    "explicit evidence bindings and supported schema validation",
                )
                report["contract"] = {**report.get("contract", {}), "status": "verified", "schema_fields": sorted(schema.get("properties", {}))}
                result = mapped
            except Exception as exc:
                report["checks"]["result_contract"] = check(
                    "real contract schema", "invalid", False, "explicit evidence-bound runtime adapter", str(exc)[:500]
                )
        summarize(report)

        if isinstance(result, dict) and result.get("schema") in ("local_result_v1", "local_result_v2"):
            all_ok = report["all_pass"]
            result.update({
                "status": "completed" if all_ok else "failed",
                "case_status": "completed" if all_ok else "partial",
                "all_pass": all_ok,
                "failed_checks": report["failed_checks"],
                "outputs": [artifact] if artifact else [],
                "verification": {
                    "status": "complete" if all_ok else "partial",
                    "all_pass": all_ok,
                    "failed_checks": report["failed_checks"],
                },
            })
        elif isinstance(result, dict) and isinstance(result.get("verification"), dict):
            result["verification"].update({"all_pass": report["all_pass"], "failed_checks": report["failed_checks"]})

        write_json(out / "preflight.json", report)
        if isinstance(result, dict) and isinstance(result.get("verification"), dict):
            result["verification"]["preflight_sha256"] = sha256(out / "preflight.json")
        write_json(out / "result.json", result)

        print(json.dumps({
            "artifact": artifact.get("file_name") if artifact else None,
            "all_pass": report["all_pass"],
            "failed_checks": report["failed_checks"],
        }, ensure_ascii=False))
        return 0 if report["all_pass"] else 2
    except Exception as exc:
        print(json.dumps({"error": type(exc).__name__ + ": " + str(exc)[:600]}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
