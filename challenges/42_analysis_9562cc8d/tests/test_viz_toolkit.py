#!/usr/bin/env python3
"""Synthetic unit tests for Ch42 Scientific Data Visualization toolkit."""
from __future__ import annotations

import json
import pathlib
import sqlite3
import struct
import sys
import tempfile
import unittest
import zlib

sys.dont_write_bytecode = True

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import profile_plot_data as ppd  # noqa: E402
import audit_chart_artifact as aca  # noqa: E402


def _make_minimal_png(path: pathlib.Path, w: int = 100, h: int = 80, dpi: int = 300) -> None:
    def chunk(ctype: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + ctype + data + struct.pack(">I", zlib.crc32(ctype + data) & 0xFFFFFFFF)
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    ppm = int(round(dpi / 0.0254))
    phys = struct.pack(">IIB", ppm, ppm, 1)
    raw_scan = b"".join(b"\x00" + b"\xff\xff\xff" * w for _ in range(h))
    idat = zlib.compress(raw_scan)
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"pHYs", phys) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")
    path.write_bytes(png)


class VizToolkitTests(unittest.TestCase):
    def _make_case(self, tmp: pathlib.Path) -> pathlib.Path:
        inp = tmp / "input"
        inp.mkdir()
        (inp / "case.json").write_text(json.dumps({
            "case_id": "synth-viz-001",
            "output_contract": {
                "case_id": "synth-viz-001",
                "parse_status": "ok|partial|failed",
                "render_status": "ok|failed|not_started",
                "visual_qa_status": "inspected|not_performed",
                "case_status": "completed|partial|blocked|failed",
                "summary": "Brief figure summary",
                "required_files": ["figure1.svg", "plot_figure1.py"],
            },
        }, indent=2), encoding="utf-8")
        (inp / "task.md").write_text("Produce SVG and 300 dpi PNG group comparison using Python matplotlib.", encoding="utf-8")
        (inp / "measurements.csv").write_text(
            "sample_id,group,conc_ug_ml\nS1,SYN-A,12.4\nS2,SYN-A,14.1\nS3,SYN-B,NA\nS4,SYN-B,0.0\n",
            encoding="utf-8",
        )
        db = inp / "records.sqlite"
        conn = sqlite3.connect(str(db))
        conn.execute("CREATE TABLE obs (id TEXT, grp TEXT, val REAL)")
        conn.executemany("INSERT INTO obs VALUES (?, ?, ?)", [("1", "A", 1.5), ("2", "B", 2.5)])
        conn.commit()
        conn.close()
        return inp

    def test_profiler_reads_csv_and_readonly_sqlite(self):
        with tempfile.TemporaryDirectory() as td:
            inp = self._make_case(pathlib.Path(td))
            prof = ppd.profile_input_dir(inp)
            self.assertEqual(prof["parse_status"], "ok")
            self.assertEqual(prof["contract"]["case_id"], "synth-viz-001")
            self.assertEqual(prof["export_hints"]["mentioned_dpi"], 300)
            self.assertEqual(prof["export_hints"]["mentioned_backend"], "python")
            csv_tbl = prof["datasets"]["measurements.csv"][0]
            self.assertEqual(csv_tbl["row_count"], 4)
            conc = [c for c in csv_tbl["columns"] if c["name"] == "conc_ug_ml"][0]
            self.assertEqual(conc["missing_or_sentinel"], 1)
            self.assertTrue(conc["has_zero_or_negative"])
            self.assertIn("records.sqlite", prof["datasets"])
            self.assertEqual(prof["datasets"]["records.sqlite"][0]["total_rows_in_db"], 2)

    def test_auditor_validates_svg_png_and_flags_bad_code_or_leaks(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = pathlib.Path(td)
            inp = self._make_case(tmp)
            out = tmp / "output"
            out.mkdir()
            prof = ppd.profile_input_dir(inp)

            svg_p = out / "figure1.svg"
            svg_p.write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" width="400" height="300" viewBox="0 0 400 300">'
                '<rect x="10" y="10" width="50" height="80" fill="#2b5c8f"/>'
                '<text x="20" y="290">SYN-A (ug/mL)</text></svg>',
                encoding="utf-8",
            )
            png_p = out / "figure1.png"
            _make_minimal_png(png_p, 120, 90, 300)
            code_p = out / "plot_figure1.py"
            code_p.write_text("import matplotlib.pyplot as plt\n# clean palette viridis\n", encoding="utf-8")

            clean_res = {
                "case_id": "synth-viz-001",
                "parse_status": "ok",
                "render_status": "ok",
                "visual_qa_status": "not_performed",
                "case_status": "completed",
                "summary": "Generated dot plot for SYN-A vs SYN-B in ug/mL (n=3 non-missing; 1 NA excluded).",
                "required_files": ["figure1.svg", "plot_figure1.py"],
            }
            rep = aca.audit_chart_deliverables(prof, clean_res, out, [svg_p, png_p], [code_p])
            self.assertTrue(rep["passed"], msg=json.dumps(rep, indent=2))
            self.assertEqual(rep["checks"]["artifact_export"]["artifacts"]["figure1.png"]["dpi_x"], 300.0)

            # Now introduce dual-axis warning + tofu glyph + placeholder leak
            svg_bad = out / "bad.svg"
            svg_bad.write_text('<svg xmlns="http://www.w3.org/2000/svg"><text>Bad \ufffd label</text></svg>', encoding="utf-8")
            code_bad = out / "bad_plot.py"
            code_bad.write_text("ax2 = ax.twinx()\nplt.imshow(x, cmap='jet')\n", encoding="utf-8")
            bad_res = dict(clean_res, summary="TBD")
            rep_bad = aca.audit_chart_deliverables(prof, bad_res, out, [svg_bad], [code_bad])
            self.assertFalse(rep_bad["passed"])
            self.assertIn("tofu", json.dumps(rep_bad["errors"]).lower())
            self.assertIn("placeholder", json.dumps(rep_bad["errors"]).lower())
            self.assertGreaterEqual(rep_bad["warning_count"], 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
