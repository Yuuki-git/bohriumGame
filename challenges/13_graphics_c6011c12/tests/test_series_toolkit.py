#!/usr/bin/env python3
"""End-to-end synthetic tests for harmonize_svg_series.py and audit_svg_series.py."""
from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HARM_SCRIPT = ROOT / "scripts" / "harmonize_svg_series.py"
AUDIT_SCRIPT = ROOT / "scripts" / "audit_svg_series.py"


def _run_py(script: Path, args: list[str]) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    return subprocess.run(
        [sys.executable, "-u", "-B", str(script), *args],
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


def _write_case(inp: Path) -> None:
    sdir = inp / "series"
    sdir.mkdir(parents=True, exist_ok=True)
    case = {
        "case_id": "SYN-G01-01",
        "output_contract": {
            "required": ["case_id", "status", "outputs", "style_config"],
        },
    }
    (inp / "case.json").write_text(json.dumps(case, indent=2), encoding="utf-8")
    (inp / "task.md").write_text("# Task\nHarmonize series_a.svg and series_b.svg using style.json and terms.csv.\n", encoding="utf-8")
    (sdir / "style.json").write_text(json.dumps({
        "font_family": "Arial",
        "font_size": "8pt",
        "stroke_width": "1.2",
        "color_map": {"#ff0000": "#1f77b4", "#00ff00": "#2ca02c"},
    }, indent=2), encoding="utf-8")
    (sdir / "terms.csv").write_text("source,canonical\nSample Tube A,Sample Tube\n", encoding="utf-8")
    svg_a = (
        '<svg xmlns="http://www.w3.org/2000/svg" width="200" height="120" viewBox="0 0 200 120">'
        '<g id="node-tube"><rect x="10" y="10" width="60" height="40" fill="#ff0000" stroke="#111111" stroke-width="2"/>'
        '<text x="15" y="35" font-family="Times New Roman" font-size="11pt">Sample Tube A</text></g></svg>'
    )
    svg_b = (
        '<svg xmlns="http://www.w3.org/2000/svg" width="200" height="120" viewBox="0 0 200 120">'
        '<g id="node-reader"><rect x="10" y="10" width="60" height="40" fill="#00ff00" stroke="#111111" stroke-width="0.5"/>'
        '<text x="15" y="35" font-family="Helvetica" font-size="9pt">Plate Reader</text></g></svg>'
    )
    (sdir / "series_a.svg").write_text(svg_a, encoding="utf-8")
    (sdir / "series_b.svg").write_text(svg_b, encoding="utf-8")


class TestSeriesToolkit(unittest.TestCase):
    def test_01_harmonize_unifies_fonts_colors_terms_and_passes_strict_audit(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            inp, work, out = base / "input", base / "work", base / "output"
            _write_case(inp)
            cp = _run_py(
                HARM_SCRIPT,
                ["--mode", "harmonize", "--input-dir", str(inp), "--work-dir", str(work), "--output-dir", str(out), "--no-png"],
            )
            self.assertEqual(cp.returncode, 0, msg=cp.stderr)
            a_txt = (out / "series_a.svg").read_text(encoding="utf-8")
            b_txt = (out / "series_b.svg").read_text(encoding="utf-8")
            self.assertIn("Arial", a_txt)
            self.assertIn("Arial", b_txt)
            self.assertIn("#1f77b4", a_txt)
            self.assertIn("#2ca02c", b_txt)
            self.assertIn("Sample Tube", a_txt)
            self.assertNotIn("Sample Tube A", a_txt)

            res_p = out / "result.json"
            res_p.write_text(json.dumps({
                "case_id": "SYN-G01-01",
                "status": "completed",
                "outputs": ["series_a.svg", "series_b.svg"],
                "style_config": "reusable_style_config.json",
            }, indent=2), encoding="utf-8")
            aud = _run_py(
                AUDIT_SCRIPT,
                ["--inventory", str(work / "series_inventory.json"), "--output-dir", str(out), "--result", str(res_p), "--strict"],
            )
            self.assertEqual(aud.returncode, 0, msg=aud.stdout + aud.stderr)
            self.assertTrue(json.loads(aud.stdout)["ok"])

    def test_02_catches_dropped_group_id_and_font_drift_strict(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            inp, work, out = base / "input", base / "work", base / "output"
            out.mkdir(parents=True, exist_ok=True)
            _write_case(inp)
            self.assertEqual(_run_py(HARM_SCRIPT, ["--mode", "inspect", "--input-dir", str(inp), "--work-dir", str(work)]).returncode, 0)
            # Write defective SVGs (dropped node-tube group id + mismatched fonts)
            (out / "series_a.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg"><text font-family="Courier">X</text></svg>', encoding="utf-8")
            (out / "series_b.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg"><g id="node-reader"><text font-family="Arial">Y</text></g></svg>', encoding="utf-8")
            res_p = out / "result.json"
            res_p.write_text(json.dumps({
                "case_id": "SYN-G01-01",
                "status": "completed",
                "outputs": ["series_a.svg", "series_b.svg"],
                "style_config": "TBD",
            }, indent=2), encoding="utf-8")
            aud = _run_py(
                AUDIT_SCRIPT,
                ["--inventory", str(work / "series_inventory.json"), "--output-dir", str(out), "--result", str(res_p), "--strict"],
            )
            self.assertEqual(aud.returncode, 1)
            rep = json.loads(aud.stdout)
            self.assertFalse(rep["ok"])
            self.assertFalse(rep["verification"]["scientific_preservation"])
            self.assertFalse(rep["verification"]["series_style_consistency"])
            self.assertFalse(rep["verification"]["no_placeholder_leaks"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
