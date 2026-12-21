#!/usr/bin/env python3
"""Synthetic end-to-end tests for S01 2-arg CLI auto-audit and repair.

All inputs and outputs live inside tempfile.TemporaryDirectory().
Run: PYTHONDONTWRITEBYTECODE=1 python -u -B tests/test_auto_repair_e2e.py
"""
from __future__ import annotations

import hashlib
import json
import os
import struct
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zlib
from pathlib import Path

sys.dont_write_bytecode = True
PKG = Path(__file__).resolve().parents[1]
FIX_SCRIPT = PKG / "fix_figure.py"


def make_png_bytes(width: int = 8, height: int = 4) -> bytes:
    def chunk(kind: bytes, payload: bytes) -> bytes:
        return (
            struct.pack(">I", len(payload))
            + kind
            + payload
            + struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF)
        )

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    raw_scanlines = b"".join(b"\x00" + b"\xff\xff\xff" * width for _ in range(height))
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(raw_scanlines))
        + chunk(b"IEND", b"")
    )


def write_synthetic_converter(path: Path, style: str = "positional") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if style == "positional":
        code = (
            "import hashlib, struct, sys, zlib\n"
            "from pathlib import Path\n"
            "svg_p, png_p = Path(sys.argv[1]), Path(sys.argv[2])\n"
            "raw = svg_p.read_bytes()\n"
            "assert b'<svg' in raw\n"
            "def ch(k, p): return struct.pack('>I', len(p)) + k + p + struct.pack('>I', zlib.crc32(k + p) & 0xFFFFFFFF)\n"
            "ihdr = struct.pack('>IIBBBBB', 4, 2, 8, 2, 0, 0, 0)\n"
            "idat = zlib.compress(b'\\x00' + b'\\x00\\x80\\xff' * 4 + b'\\x00' + b'\\xff\\x80\\x00' * 4)\n"
            "png = b'\\x89PNG\\r\\n\\x1a\\n' + ch(b'IHDR', ihdr) + ch(b'IDAT', idat) + ch(b'IEND', b'')\n"
            "png_p.write_bytes(png)\n"
        )
    else:
        code = (
            "import argparse, struct, zlib\n"
            "from pathlib import Path\n"
            "p = argparse.ArgumentParser()\n"
            "p.add_argument('-i', '--input', required=True)\n"
            "p.add_argument('-o', '--output', required=True)\n"
            "a = p.parse_args()\n"
            "assert b'<svg' in Path(a.input).read_bytes()\n"
            "def ch(k, d): return struct.pack('>I', len(d)) + k + d + struct.pack('>I', zlib.crc32(k + d) & 0xFFFFFFFF)\n"
            "ihdr = struct.pack('>IIBBBBB', 6, 3, 8, 2, 0, 0, 0)\n"
            "idat = zlib.compress(b'\\x00' + b'\\x10\\x20\\x30' * 6 + b'\\x00' + b'\\x10\\x20\\x30' * 6 + b'\\x00' + b'\\x10\\x20\\x30' * 6)\n"
            "Path(a.output).write_bytes(b'\\x89PNG\\r\\n\\x1a\\n' + ch(b'IHDR', ihdr) + ch(b'IDAT', idat) + ch(b'IEND', b''))\n"
        )
    path.write_text(code, encoding="utf-8")


# X-axis mapping in synthetic dual-panel SVG: 2theta in [10, 70] -> x in [100, 700] => x = 10 * 2theta
SYNTHETIC_DUAL_PANEL_SVG = """<?xml version="1.0" encoding="utf-8"?>
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 800 500" width="800" height="500">
  <g id="panel_a">
    <rect id="frame_a" x="100" y="30" width="600" height="240" fill="none" stroke="#000000"/>
    <!-- Experimental XRD curves: MUST remain byte-identical -->
    <path id="curve_s1" d="M 100 240 L 253 235 L 253 150 L 378 232 L 480 180 L 550 235 L 700 240" fill="none" stroke="#1f77b4" stroke-width="1.5"/>
    <polyline id="curve_s2" points="100,140 253,136 274,70 361,132 480,120 543,80 700,140" fill="none" stroke="#d62728" stroke-width="1.5"/>
    <!-- Inline curve labels: s2 intentionally misspelled/confused -->
    <text id="sample_label_s1" x="620" y="232" fill="#1f77b4">TiO2-400C</text>
    <text id="sample_label_s2" x="620" y="132" fill="#d62728">TiO2-400C-wrong</text>
    <!-- Legend box: swatch for s2 has wrong color (#2ca02c instead of #d62728) -->
    <g id="legend">
      <g id="leg_item_1">
        <line id="legend_swatch_s1" x1="560" y1="55" x2="590" y2="55" stroke="#1f77b4" stroke-width="2"/>
        <text id="legend_text_s1" x="598" y="59">TiO2-400C</text>
      </g>
      <g id="leg_item_2">
        <line id="legend_swatch_s2" x1="560" y1="75" x2="590" y2="75" stroke="#2ca02c" stroke-width="2"/>
        <text id="legend_text_s2" x="598" y="79">TiO2-700C</text>
      </g>
    </g>
    <!-- Peak labels: peak 1 wrong 2theta, peak 2 wrong (hkl), peak 3 correct -->
    <text id="peak_1" x="253" y="140">26.8° (101)</text>
    <text id="peak_2" x="274" y="60">27.4° (200)</text>
    <text id="peak_3" x="480" y="168">48.0° (200)</text>
    <!-- X-axis tick labels -->
    <text x="100" y="290">10</text>
    <text x="200" y="290">20</text>
    <text x="300" y="290">30</text>
    <text x="400" y="290">40</text>
    <text x="500" y="290">50</text>
    <text x="600" y="290">60</text>
    <text x="700" y="290">70</text>
    <text x="400" y="310">2θ (deg)</text>
  </g>
  <g id="panel_b">
    <rect id="frame_b" x="100" y="330" width="600" height="120" fill="none" stroke="#000000"/>
    <!-- Stick pattern lines -->
    <line x1="253" y1="450" x2="253" y2="360" stroke="#1f77b4"/>
    <line x1="274" y1="450" x2="274" y2="365" stroke="#d62728"/>
    <!-- PDF standard card labels: card 1 has typo 21-1276 -> 21-1272; card 2 is correct -->
    <text id="pdf_label_1" x="520" y="365">Anatase TiO2 (PDF# 21-1276)</text>
    <text id="pdf_label_2" x="520" y="395">Rutile TiO2 (PDF# 21-1276-ok)</text>
  </g>
</svg>
"""


class AutoRepairE2ETests(unittest.TestCase):
    def _run_cli(self, *cli_args: str) -> subprocess.CompletedProcess:
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        return subprocess.run(
            [sys.executable, "-u", "-B", str(FIX_SCRIPT), *cli_args],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            env=env, timeout=60,
        )

    def _build_pkg(self, root: Path, svg_text: str, data_obj: dict, converter_style: str | None = "positional") -> Path:
        pkg = root / "pkg"
        pkg.mkdir(parents=True, exist_ok=True)
        (pkg / "figure.svg").write_text(svg_text, encoding="utf-8")
        (pkg / "figure.png").write_bytes(make_png_bytes())
        (pkg / "data.json").write_text(json.dumps(data_obj, ensure_ascii=False, indent=2), encoding="utf-8")
        if converter_style is not None:
            write_synthetic_converter(pkg / "tools" / "svg2png.py", style=converter_style)
        return pkg

    def test_standard_2arg_cli_fixes_all_four_categories_and_preserves_curves(self):
        with tempfile.TemporaryDirectory(prefix="xrd-e2e-") as tmp:
            root = Path(tmp)
            svg_text = SYNTHETIC_DUAL_PANEL_SVG.replace("21-1276-ok", "65-0192")
            data_obj = {
                "instrument_metadata": {"source": "Cu K-alpha", "extra_ignored": 42},
                "two_theta_range": [10, 70],
                "samples": [
                    {"id": "s1", "name": "TiO2-400C", "color": "#1f77b4", "y_offset": 0},
                    {"id": "s2", "name": "TiO2-700C", "color": "#d62728", "y_offset": 100},
                ],
                "peaks": [
                    {"two_theta": 25.3, "hkl": "(101)", "phase": "Anatase"},
                    {"two_theta": 27.4, "hkl": "(110)", "phase": "Rutile"},
                    {"two_theta": 48.0, "hkl": "(200)", "phase": "Anatase"},
                ],
                "pdf_cards": [
                    {"phase": "Anatase TiO2", "card_number": "21-1272"},
                    {"phase": "Rutile TiO2", "card_number": "65-0192"},
                ],
            }
            pkg = self._build_pkg(root, svg_text, data_obj, converter_style="positional")
            out = root / "out"
            before_hashes = {
                str(p.relative_to(pkg)): hashlib.sha256(p.read_bytes()).hexdigest()
                for p in pkg.rglob("*") if p.is_file()
            }

            proc = self._run_cli(str(pkg), str(out))
            self.assertEqual(proc.returncode, 0, f"stdout={proc.stdout}\nstderr={proc.stderr}")

            for name in ("figure.svg", "figure.png", "issues.json", "result.json"):
                self.assertTrue((out / name).is_file(), f"Missing output artifact: {name}")

            # Verify all 4 categories repaired cleanly & correct items untouched
            repaired_root = ET.parse(out / "figure.svg").getroot()
            by_id = {el.attrib["id"]: el for el in repaired_root.iter() if "id" in el.attrib}
            self.assertEqual(by_id["peak_1"].text, "25.3° (101)")
            self.assertEqual(by_id["peak_2"].text, "27.4° (110)")
            self.assertEqual(by_id["peak_3"].text, "48.0° (200)")
            self.assertEqual(by_id["sample_label_s1"].text, "TiO2-400C")
            self.assertEqual(by_id["sample_label_s2"].text, "TiO2-700C")
            self.assertEqual(by_id["legend_swatch_s1"].attrib["stroke"], "#1f77b4")
            self.assertEqual(by_id["legend_swatch_s2"].attrib["stroke"], "#d62728")
            self.assertEqual(by_id["pdf_label_1"].text, "Anatase TiO2 (PDF# 21-1272)")
            self.assertEqual(by_id["pdf_label_2"].text, "Rutile TiO2 (PDF# 65-0192)")

            # Strict experimental curve immutability
            orig_root = ET.parse(pkg / "figure.svg").getroot()
            orig_by_id = {el.attrib["id"]: el for el in orig_root.iter() if "id" in el.attrib}
            self.assertEqual(by_id["curve_s1"].attrib["d"], orig_by_id["curve_s1"].attrib["d"])
            self.assertEqual(by_id["curve_s2"].attrib["points"], orig_by_id["curve_s2"].attrib["points"])

            # Verify issues.json and result.json
            issues = json.loads((out / "issues.json").read_text(encoding="utf-8"))
            self.assertEqual(issues["execution_status"], "completed")
            self.assertTrue(issues["curve_integrity"]["verified"])
            self.assertTrue(issues["curve_integrity"]["all_curves_identical"])
            self.assertEqual(issues["curve_integrity"]["curve_count"], 2)
            self.assertIn("instrument_metadata", issues["data_summary"]["ignored_keys"])
            repaired_cats = {r["category"] for r in issues["repairs"]}
            self.assertEqual(repaired_cats, {"peak_label", "sample_name", "pdf_card", "legend_curve"})
            self.assertEqual(len(issues["repairs"]), 5)

            result = json.loads((out / "result.json").read_text(encoding="utf-8"))
            self.assertEqual(result["status"], "completed")
            self.assertEqual(result["case_status"], "completed")
            self.assertEqual(result["parse_status"], "ok")
            self.assertEqual(result["summary"]["repairs_applied"], 5)
            self.assertTrue(result["summary"]["curve_integrity_verified"])
            self.assertTrue(result["summary"]["svg_png_consistent"])

            # Source hashes strictly unchanged
            after_hashes = {
                str(p.relative_to(pkg)): hashlib.sha256(p.read_bytes()).hexdigest()
                for p in pkg.rglob("*") if p.is_file()
            }
            self.assertEqual(before_hashes, after_hashes)

    def test_nonempty_output_dir_and_flag_converter_and_idempotency(self):
        with tempfile.TemporaryDirectory(prefix="xrd-e2e-flags-") as tmp:
            root = Path(tmp)
            svg_text = SYNTHETIC_DUAL_PANEL_SVG.replace("21-1276-ok", "65-0192")
            data_obj = {
                "panels": {
                    "panel_a": {
                        "curves": [
                            {"id": "s1", "label": "TiO2-400C", "stroke": "#1f77b4"},
                            {"id": "s2", "label": "TiO2-700C", "stroke": "#d62728"},
                        ],
                        "hkl_labels": [
                            {"2theta": 25.3, "miller": "101"},
                            {"2theta": 27.4, "miller": "110"},
                            {"2theta": 48.0, "miller": "200"},
                        ],
                    },
                    "panel_b": {
                        "jcpds": [
                            {"name": "Anatase TiO2", "jcpds_number": "21-1272"},
                            {"name": "Rutile TiO2", "jcpds_number": "65-0192"},
                        ],
                    },
                },
                "custom_organizer_tag": "should_be_ignored_gracefully",
            }
            pkg = self._build_pkg(root, svg_text, data_obj, converter_style="flags")
            out = root / "existing_out"
            out.mkdir()
            sentinel = out / "keep_me.txt"
            sentinel.write_text("do not delete", encoding="utf-8")

            proc = self._run_cli(str(pkg), str(out))
            self.assertEqual(proc.returncode, 0, f"stdout={proc.stdout}\nstderr={proc.stderr}")
            self.assertEqual(sentinel.read_text(encoding="utf-8"), "do not delete")

            # Feed repaired figure.svg back in -> idempotent (0 repairs)
            pkg2 = root / "pkg2"
            pkg2.mkdir()
            (pkg2 / "figure.svg").write_bytes((out / "figure.svg").read_bytes())
            (pkg2 / "figure.png").write_bytes((out / "figure.png").read_bytes())
            (pkg2 / "data.json").write_bytes((pkg / "data.json").read_bytes())
            write_synthetic_converter(pkg2 / "tools" / "svg2png.py", style="flags")

            proc2 = self._run_cli(str(pkg2), str(out))
            self.assertEqual(proc2.returncode, 0, proc2.stderr)
            issues2 = json.loads((out / "issues.json").read_text(encoding="utf-8"))
            self.assertEqual(issues2["repairs"], [])

    def test_inline_style_tspan_doctype_and_audit_only_mode(self):
        with tempfile.TemporaryDirectory(prefix="xrd-e2e-css-") as tmp:
            root = Path(tmp)
            svg_text = (
                '<?xml version="1.0" encoding="utf-8"?>\n'
                '<!DOCTYPE svg PUBLIC "-//W3C//DTD SVG 1.1//EN" "http://www.w3.org/Graphics/SVG/1.1/DTD/svg11.dtd">\n'
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 800 400">\n'
                '  <g id="panel_a">\n'
                '    <path id="c1" d="M 100 200 L 200 180 L 300 90 L 400 190 L 500 195 L 600 200" style="fill: none; stroke: #0055aa; stroke-width: 1.5"/>\n'
                '    <g id="legend">\n'
                '      <g id="leg1">\n'
                '        <line id="sw1" x1="500" y1="50" x2="530" y2="50" style="stroke: #cc0000; stroke-width: 2"/>\n'
                '        <text id="lt1" x="540" y="54"><tspan>Sample-Alpha-typo</tspan></text>\n'
                '      </g>\n'
                '    </g>\n'
                '    <text id="pk1" x="300" y="80"><tspan>31.2° (111)</tspan></text>\n'
                '    <text x="100" y="250">10</text><text x="300" y="250">30</text><text x="500" y="250">50</text>\n'
                '  </g>\n'
                '  <g id="panel_b">\n'
                '    <text id="card1" x="450" y="340"><tspan>JCPDS 04-0789</tspan></text>\n'
                '  </g>\n'
                '</svg>\n'
            )
            data_obj = {
                "samples": [{"id": "c1", "name": "Sample-Alpha", "color": "#0055aa"}],
                "peaks": [{"two_theta": 30.0, "hkl": "(111)"}],
                "standards": [{"card_number": "04-0783"}],
            }
            pkg = self._build_pkg(root, svg_text, data_obj, converter_style="positional")

            # Audit-only mode: rc=0, only issues.json written
            out_audit = root / "out_audit"
            proc_a = self._run_cli(str(pkg), str(out_audit), "--audit-only")
            self.assertEqual(proc_a.returncode, 0, proc_a.stderr)
            self.assertEqual({p.name for p in out_audit.iterdir()}, {"issues.json"})
            audit_rep = json.loads((out_audit / "issues.json").read_text(encoding="utf-8"))
            self.assertEqual(audit_rep["execution_status"], "audited")
            self.assertTrue(any(c["verdict"] == "mismatch" for c in audit_rep["checks"]))

            # Repair mode: fixes inline style color, tspan text, and preserves DOCTYPE-free valid SVG
            out_rep = root / "out_rep"
            proc_r = self._run_cli(str(pkg), str(out_rep))
            self.assertEqual(proc_r.returncode, 0, proc_r.stderr)
            rep_root = ET.parse(out_rep / "figure.svg").getroot()
            by_id = {el.attrib["id"]: el for el in rep_root.iter() if "id" in el.attrib}
            self.assertIn("#0055aa", by_id["sw1"].attrib["style"])
            self.assertEqual("".join(by_id["lt1"].itertext()), "Sample-Alpha")
            self.assertEqual("".join(by_id["pk1"].itertext()), "30.0° (111)")
            self.assertEqual("".join(by_id["card1"].itertext()), "JCPDS 04-0783")


if __name__ == "__main__":
    unittest.main(verbosity=2)
