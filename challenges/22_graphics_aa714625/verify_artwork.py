#!/usr/bin/env python3
"""Independent deliverable verifier for exported artwork + v2 preflight.json."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from artwork_common import Invalid, no_links, read_json, sha256
from file_probe import inspect as probe_file


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output_dir", help="Directory containing <file_name> and preflight.json")
    args = parser.parse_args()
    out = Path(args.output_dir).absolute()

    try:
        no_links(out)
        report = read_json(out / "preflight.json")
        fname = report.get("file")
        if not isinstance(fname, str) or not fname or Path(fname).name != fname:
            raise Invalid("preflight.json missing valid top-level 'file' basename")

        checks = report.get("checks")
        if not isinstance(checks, dict) or not checks:
            raise Invalid("preflight.json 'checks' must be a nonempty object")
        for req_key in ("format", "width_mm", "height_mm", "file_size_mb"):
            if req_key not in checks:
                raise Invalid("preflight.json missing mandatory check: " + req_key)
        for name, item in checks.items():
            if (
                not isinstance(item, dict)
                or not all(k in item for k in ("required", "measured", "pass"))
                or type(item["pass"]) is not bool
            ):
                raise Invalid("malformed check entry: " + str(name))

        expected_all_pass = all(v["pass"] is True for v in checks.values())
        if type(report.get("all_pass")) is not bool or report["all_pass"] != expected_all_pass:
            raise Invalid("all_pass disagrees with individual check results")

        artifact = out / fname
        no_links(artifact)
        if not artifact.is_file() or artifact.stat().st_size == 0:
            raise Invalid("exported artwork file missing or empty: " + fname)

        measured_probe = probe_file(artifact)
        if checks["format"]["measured"] != measured_probe["format"] and not str(checks["format"]["measured"]).startswith(measured_probe["format"]):
            raise Invalid("preflight format disagrees with real file magic")

        actual_mb = artifact.stat().st_size / 1_048_576.0
        reported_mb = checks["file_size_mb"]["measured"]
        if not isinstance(reported_mb, (int, float)) or abs(float(reported_mb) - actual_mb) > 0.01:
            raise Invalid("preflight file_size_mb disagrees with real file size on disk")

        if (out / "result.json").is_file():
            res = read_json(out / "result.json")
            if isinstance(res, dict) and "all_pass" in res and res["all_pass"] != report["all_pass"]:
                raise Invalid("result.json all_pass disagrees with preflight.json")

        print(json.dumps({
            "file": fname,
            "format": measured_probe["format"],
            "bytes": artifact.stat().st_size,
            "sha256": sha256(artifact),
            "all_pass": report["all_pass"],
            "failed_checks": [k for k, v in checks.items() if v["pass"] is not True],
        }, ensure_ascii=False))
        return 0 if report["all_pass"] else 2
    except Exception as exc:
        print(json.dumps({"error": type(exc).__name__ + ": " + str(exc)[:600]}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
