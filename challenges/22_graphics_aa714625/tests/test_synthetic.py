"""Comprehensive synthetic test suite covering all official v2 formats, traps, and honesty checks."""
from __future__ import annotations

import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from artwork_common import Invalid, normalize, safe_name, sha256
from contract_adapter import apply_bindings, find_schema, validate_schema
from file_probe import inspect as probe_file


def _run_cli(script, *args, cwd):
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return subprocess.run(
        [sys.executable, "-X", "utf8", "-u", "-B", str(ROOT / script), *map(str, args)],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
    )


class V2ArtworkTests(unittest.TestCase):
    def test_safe_basename_and_v2_spec_normalization(self):
        self.assertEqual(safe_name("Fig2.pdf"), "Fig2.pdf")
        for bad in ("../x.tif", "C:evil.tif", "bad/name.pdf", "CON.tif", "x.tif "):
            with self.subTest(bad=bad), self.assertRaises(Invalid):
                safe_name(bad)

        spec_a = normalize({
            "journal": "Journal of Example Electrochemistry",
            "file_name": "Figure2.tif",
            "format": "TIFF",
            "width_mm": 85,
            "max_height_mm": 230,
            "dpi": 600,
            "color_mode": "RGB",
            "compression": "LZW",
            "transparency_allowed": False,
            "fonts": None,
            "min_line_width_pt": None,
            "max_file_size_mb": 20,
        })
        self.assertEqual(spec_a["format"], "TIFF")
        self.assertEqual(spec_a["width_mm"], 85.0)
        self.assertEqual(spec_a["max_height_mm"], 230.0)
        self.assertIsNone(spec_a["height_mm"])
        self.assertEqual(spec_a["dpi"], 600.0)
        self.assertEqual(spec_a["color_mode"], "RGB")
        self.assertEqual(spec_a["compression"], "LZW")
        self.assertFalse(spec_a["transparency_allowed"])

        spec_b = normalize({
            "journal": "Example Energy Letters",
            "file_name": "Fig2.pdf",
            "format": "PDF",
            "width_mm": 89,
            "max_height_mm": 240,
            "dpi": 300,
            "color_mode": "RGB",
            "compression": None,
            "transparency_allowed": False,
            "fonts": "outline",
            "min_line_width_pt": 0.5,
            "max_file_size_mb": 5,
        })
        self.assertEqual(spec_b["fonts"], "outline")
        self.assertEqual(spec_b["min_line_width_pt"], 0.5)
        self.assertIsNone(spec_b["compression"])

        with self.assertRaises(Invalid):
            normalize({"file_name": "a.pdf", "format": "TIFF", "width_mm": 85, "max_height_mm": 200})

    def test_contract_adapter_and_probe_readonly(self):
        contract = {
            "output_contract": {
                "result_schema": {
                    "type": "object",
                    "required": ["status", "checksum"],
                    "additionalProperties": False,
                    "properties": {
                        "status": {"type": "string", "enum": ["completed", "partial"]},
                        "checksum": {"type": "string", "pattern": "^[0-9a-f]{8}$"},
                    },
                }
            }
        }
        schema = find_schema(contract)
        mapped = apply_bindings(
            [
                {"target": "/status", "source": "derived.case_status"},
                {"target": "/checksum", "source": "report.artifact.sha"},
            ],
            contract,
            {"artifact": {"sha": "0123abcd"}},
            {"source_executed": True, "checks_pass": True, "contract_valid": True},
            schema,
        )
        validate_schema(mapped, schema)
        self.assertEqual(mapped, {"status": "completed", "checksum": "0123abcd"})

        with tempfile.TemporaryDirectory(prefix="s06-bad-") as td:
            bad = Path(td) / "fake.pdf"
            bad.write_bytes(b"not a pdf")
            with self.assertRaises(ValueError):
                probe_file(bad)

    def test_1_tiff_rgb_600dpi_lzw_official_style(self):
        if not importlib.util.find_spec("matplotlib"):
            self.skipTest("matplotlib missing")
        with tempfile.TemporaryDirectory(prefix="s06-t1-") as td:
            root = Path(td)
            src = root / "fig_cycles.py"
            req = root / "req.json"
            out = root / "out"
            out.mkdir()
            sentinel = out / "keep_existing.txt"
            sentinel.write_text("ok", encoding="utf-8")

            src.write_text(
                "import numpy as np\n"
                "import matplotlib.pyplot as plt\n"
                "def make_figure():\n"
                "    rng = np.random.default_rng(7)\n"
                "    cycles = np.arange(1, 201)\n"
                "    fig, ax = plt.subplots(figsize=(6.4, 4.2))\n"
                "    for name, color, q0, k in [('Sample A', 'tab:blue', 162.0, 0.0011), ('Sample B', 'tab:red', 158.0, 0.00035)]:\n"
                "        runs = np.array([q0 * np.exp(-k * cycles) + rng.normal(0, 1.2, cycles.size) for _ in range(3)])\n"
                "        mean, std = runs.mean(0), runs.std(0) + 0.8\n"
                "        ax.plot(cycles, mean, color=color, lw=1.2, label=name)\n"
                "        ax.fill_between(cycles, mean - std, mean + std, color=color, alpha=0.2, lw=0)\n"
                "    ax.set_xlabel('Cycle number')\n"
                "    ax.set_ylabel('Discharge capacity (mAh g$^{-1}$)')\n"
                "    ax.grid(True, lw=0.3, ls='--', color='0.6')\n"
                "    ax.legend(loc='lower left')\n"
                "    fig.tight_layout()\n"
                "    return fig\n"
                "if __name__ == '__main__':\n"
                "    make_figure().savefig('preview.png', dpi=100)\n",
                encoding="utf-8",
            )
            req.write_text(json.dumps({
                "journal": "Journal of Example Electrochemistry",
                "file_name": "Figure2.tif",
                "format": "TIFF",
                "width_mm": 85,
                "max_height_mm": 230,
                "dpi": 600,
                "color_mode": "RGB",
                "compression": "LZW",
                "transparency_allowed": False,
                "fonts": None,
                "min_line_width_pt": None,
                "max_file_size_mb": 20,
            }), encoding="utf-8")

            src_before = sha256(src)
            proc = _run_cli("export_artwork.py", req, src, out, cwd=td)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertEqual(sha256(src), src_before)
            self.assertEqual(sentinel.read_text(encoding="utf-8"), "ok")
            self.assertFalse((out / ".qa").exists())
            self.assertFalse((root / "preview.png").exists())

            pf = json.loads((out / "preflight.json").read_text(encoding="utf-8"))
            self.assertEqual(pf["file"], "Figure2.tif")
            self.assertTrue(pf["all_pass"], str(pf))
            self.assertEqual(pf["checks"]["format"]["measured"], "TIFF")
            self.assertAlmostEqual(pf["checks"]["width_mm"]["measured"], 85.0, delta=0.5)
            self.assertLessEqual(pf["checks"]["height_mm"]["measured"], 230.0)
            self.assertAlmostEqual(pf["checks"]["dpi"]["measured"], 600.0, delta=1.0)
            self.assertEqual(pf["checks"]["color_mode"]["measured"], "RGB")
            self.assertEqual(pf["checks"]["compression"]["measured"], "LZW")
            self.assertEqual(pf["checks"]["transparency"]["measured"], "none")

            vproc = _run_cli("verify_artwork.py", out, cwd=td)
            self.assertEqual(vproc.returncode, 0, vproc.stdout + vproc.stderr)

    def test_2_tiff_cmyk_uncompressed_and_grayscale_600dpi_lzw(self):
        if not importlib.util.find_spec("matplotlib"):
            self.skipTest("matplotlib missing")
        cases = [
            ("CMYK", 300, None, "fig_cmyk.tif", 170),
            ("Grayscale", 600, "LZW", "fig_gray.tiff", 85),
        ]
        for color_mode, dpi, comp, fname, width_mm in cases:
            with self.subTest(color_mode=color_mode, dpi=dpi), tempfile.TemporaryDirectory(prefix="s06-t2-") as td:
                root = Path(td)
                src = root / "plot.py"
                req = root / "req.json"
                out = root / "out"
                src.write_text(
                    "import numpy as np\n"
                    "import matplotlib.pyplot as plt\n"
                    "plt.rcParams['savefig.bbox'] = 'tight'\n"
                    "def make_figure():\n"
                    "    fig, ax = plt.subplots(figsize=(7.0, 4.5))\n"
                    "    x = np.linspace(0, 10, 100)\n"
                    "    ax.plot(x, np.sin(x), color='tab:orange', lw=1.5)\n"
                    "    ax.fill_between(x, np.sin(x)-0.2, np.sin(x)+0.2, color='tab:orange', alpha=0.3)\n"
                    "    ax.set_xlabel('Wavelength (nm)')\n"
                    "    ax.set_ylabel('Absorbance')\n"
                    "    return fig\n",
                    encoding="utf-8",
                )
                req.write_text(json.dumps({
                    "journal": "Color & Grayscale Test",
                    "file_name": fname,
                    "format": "TIFF",
                    "width_mm": width_mm,
                    "max_height_mm": 220,
                    "dpi": dpi,
                    "color_mode": color_mode,
                    "compression": comp,
                    "transparency_allowed": False,
                    "fonts": None,
                    "min_line_width_pt": None,
                    "max_file_size_mb": 30,
                }), encoding="utf-8")

                proc = _run_cli("export_artwork.py", req, src, out, cwd=td)
                self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
                pf = json.loads((out / "preflight.json").read_text(encoding="utf-8"))
                self.assertTrue(pf["all_pass"], str(pf))
                self.assertEqual(pf["checks"]["color_mode"]["measured"], color_mode)
                self.assertAlmostEqual(pf["checks"]["width_mm"]["measured"], width_mm, delta=0.5)
                self.assertAlmostEqual(pf["checks"]["dpi"]["measured"], dpi, delta=1.0)
                self.assertEqual(pf["checks"]["transparency"]["measured"], "none")
                if comp == "LZW":
                    self.assertEqual(pf["checks"]["compression"]["measured"], "LZW")

    def test_3_pdf_embed_rcparams_trap_thin_lines_alpha_imshow_and_mathtext(self):
        if not importlib.util.find_spec("matplotlib"):
            self.skipTest("matplotlib missing")
        import pymupdf

        with tempfile.TemporaryDirectory(prefix="s06-t3-") as td:
            root = Path(td)
            src = root / "plot_traps.py"
            req = root / "req.json"
            out = root / "out"
            src.write_text(
                "import numpy as np\n"
                "import matplotlib.pyplot as plt\n"
                "# Deliberate import-time rcParams mutations\n"
                "plt.rcParams['savefig.bbox'] = 'tight'\n"
                "plt.rcParams['savefig.dpi'] = 72\n"
                "plt.rcParams['pdf.fonttype'] = 3\n"
                "plt.rcParams['image.composite_image'] = False\n"
                "def make_figure():\n"
                "    rng = np.random.default_rng(42)\n"
                "    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(7.2, 3.8))\n"
                "    x = np.linspace(0, 10, 50)\n"
                "    ax1.plot(x, np.sin(x), color='tab:blue', lw=0.3, label='Signal')\n"
                "    ax1.fill_between(x, np.sin(x)-0.25, np.sin(x)+0.25, color='tab:blue', alpha=0.2, lw=0)\n"
                "    ax1.errorbar([2, 5, 8], [0.5, -0.3, 0.4], yerr=0.15, elinewidth=0.3, capsize=2.5, capthick=0.3, fmt='o', ms=3, mew=0.3)\n"
                "    ax1.bar([1, 4, 7], [0.3, 0.6, 0.2], width=0.5, linewidth=0.3, edgecolor='black', alpha=0.4)\n"
                "    ax1.grid(True, lw=0.3, alpha=0.4)\n"
                "    ax1.minorticks_on()\n"
                "    ax1.tick_params(which='both', width=0.3)\n"
                "    ax1.set_xlabel('Time (s)')\n"
                "    ax1.set_ylabel('Capacity (mAh g$^{-1}$)')\n"
                "    ax1.legend(loc='upper right')\n"
                "    grid = rng.random((16, 16))\n"
                "    grid[0, 0] = np.nan\n"
                "    im = ax2.imshow(grid, interpolation='none', cmap='viridis', alpha=0.7)\n"
                "    cb = fig.colorbar(im, ax=ax2)\n"
                "    cb.outline.set_linewidth(0.25)\n"
                "    ax2.set_title('Map ($\\\\Delta G$)')\n"
                "    fig.tight_layout()\n"
                "    return fig\n",
                encoding="utf-8",
            )
            req.write_text(json.dumps({
                "journal": "Example Energy Letters",
                "file_name": "Fig3_embed.pdf",
                "format": "PDF",
                "width_mm": 89,
                "max_height_mm": 240,
                "dpi": 300,
                "color_mode": "RGB",
                "compression": None,
                "transparency_allowed": False,
                "fonts": "embed",
                "min_line_width_pt": 0.5,
                "max_file_size_mb": 5,
            }), encoding="utf-8")

            proc = _run_cli("export_artwork.py", req, src, out, cwd=td)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            pf = json.loads((out / "preflight.json").read_text(encoding="utf-8"))
            self.assertTrue(pf["all_pass"], str(pf))
            self.assertAlmostEqual(pf["checks"]["width_mm"]["measured"], 89.0, delta=0.5)
            self.assertEqual(pf["checks"]["fonts"]["measured"], "TrueType")
            self.assertGreaterEqual(pf["checks"]["min_line_width_pt"]["measured"], 0.5)
            self.assertEqual(pf["checks"]["transparency"]["measured"], "none")
            self.assertIn("dpi", pf["checks"])
            self.assertGreaterEqual(pf["checks"]["dpi"]["measured"], 300.0)

            # Independent PyMuPDF verification of real PDF content
            doc = pymupdf.open(str(out / "Fig3_embed.pdf"))
            try:
                page = doc[0]
                self.assertEqual(doc.page_count, 1)
                self.assertGreater(len(page.get_fonts(full=True)), 0)
                self.assertTrue(all("Type3" not in f[2] for f in page.get_fonts(full=True)))
                self.assertIn("Time", page.get_text("text"))
                self.assertGreater(len(page.get_images(full=True)), 0)
            finally:
                doc.close()

    def test_4_pdf_outline_zero_fonts_zero_text_exact_width_nonblank(self):
        if not importlib.util.find_spec("matplotlib"):
            self.skipTest("matplotlib missing")
        import numpy as np
        import pymupdf

        with tempfile.TemporaryDirectory(prefix="s06-t4-") as td:
            root = Path(td)
            src = root / "plot_outline.py"
            req = root / "req.json"
            out = root / "out"
            src.write_text(
                "import numpy as np\n"
                "import matplotlib.pyplot as plt\n"
                "plt.rcParams['savefig.bbox'] = 'tight'\n"
                "def make_figure():\n"
                "    fig, ax = plt.subplots(figsize=(6.5, 4.2))\n"
                "    x = np.linspace(0, 5, 100)\n"
                "    ax.plot(x, np.exp(-0.4 * x), color='tab:blue', lw=1.0, label='Decay')\n"
                "    ax.fill_between(x, 0, np.exp(-0.4 * x), color='tab:blue', alpha=0.25, lw=0)\n"
                "    ax.annotate('Peak', xy=(0.5, 0.8), xytext=(1.5, 0.85), arrowprops=dict(arrowstyle='->', lw=0.3, alpha=0.5))\n"
                "    ax.set_xlabel('Time $t$ (ms)')\n"
                "    ax.set_ylabel('Capacity (mAh g$^{-1}$)')\n"
                "    ax.set_title('Outline Mode Validation')\n"
                "    ax.grid(True, lw=0.25)\n"
                "    ax.legend()\n"
                "    fig.tight_layout()\n"
                "    return fig\n",
                encoding="utf-8",
            )
            req.write_text(json.dumps({
                "journal": "Outline Press",
                "file_name": "Fig4_outline.pdf",
                "format": "PDF",
                "width_mm": 85,
                "max_height_mm": 200,
                "dpi": 300,
                "color_mode": "RGB",
                "compression": None,
                "transparency_allowed": False,
                "fonts": "outline",
                "min_line_width_pt": 0.5,
                "max_file_size_mb": 5,
            }), encoding="utf-8")

            proc = _run_cli("export_artwork.py", req, src, out, cwd=td)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            pf = json.loads((out / "preflight.json").read_text(encoding="utf-8"))
            self.assertTrue(pf["all_pass"], str(pf))
            self.assertEqual(pf["checks"]["fonts"]["measured"], "outline")
            self.assertAlmostEqual(pf["checks"]["width_mm"]["measured"], 85.0, delta=0.5)
            self.assertGreaterEqual(pf["checks"]["min_line_width_pt"]["measured"], 0.5)
            self.assertEqual(pf["checks"]["transparency"]["measured"], "none")

            doc = pymupdf.open(str(out / "Fig4_outline.pdf"))
            try:
                page = doc[0]
                self.assertEqual(page.get_fonts(full=True), [])
                self.assertEqual(page.get_text("text").strip(), "")
                pix = page.get_pixmap(dpi=150, alpha=False)
                arr = np.frombuffer(pix.samples, dtype=np.uint8)
                # Confirm rendered output is genuinely non-blank (contains dark ink pixels)
                self.assertGreater(int(np.sum(arr < 200)), 5000)
            finally:
                doc.close()

    def test_5_eps_embed_and_outline_min_lw_and_no_transparency(self):
        if not importlib.util.find_spec("matplotlib"):
            self.skipTest("matplotlib missing")
        for font_mode in ("embed", "outline"):
            with self.subTest(fonts=font_mode), tempfile.TemporaryDirectory(prefix="s06-t5-") as td:
                root = Path(td)
                src = root / "plot_eps.py"
                req = root / "req.json"
                out = root / "out"
                src.write_text(
                    "import numpy as np\n"
                    "import matplotlib.pyplot as plt\n"
                    "plt.rcParams['ps.fonttype'] = 3\n"
                    "def make_figure():\n"
                    "    fig, ax = plt.subplots(figsize=(6.0, 4.0))\n"
                    "    x = np.linspace(0, 6, 60)\n"
                    "    ax.plot(x, np.cos(x), color='tab:green', lw=0.3, label='Cosine')\n"
                    "    ax.fill_between(x, np.cos(x)-0.15, np.cos(x)+0.15, color='tab:green', alpha=0.3, lw=0)\n"
                    "    ax.grid(True, lw=0.25)\n"
                    "    ax.set_xlabel('Phase (rad)')\n"
                    "    ax.set_ylabel('Response (mV cm$^{-2}$)')\n"
                    "    ax.legend()\n"
                    "    return fig\n",
                    encoding="utf-8",
                )
                req.write_text(json.dumps({
                    "journal": "EPS Vector Journal",
                    "file_name": f"Fig5_{font_mode}.eps",
                    "format": "EPS",
                    "width_mm": 89,
                    "max_height_mm": 220,
                    "dpi": 300,
                    "color_mode": "RGB",
                    "compression": None,
                    "transparency_allowed": False,
                    "fonts": font_mode,
                    "min_line_width_pt": 0.5,
                    "max_file_size_mb": 5,
                }), encoding="utf-8")

                proc = _run_cli("export_artwork.py", req, src, out, cwd=td)
                self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
                pf = json.loads((out / "preflight.json").read_text(encoding="utf-8"))
                self.assertTrue(pf["all_pass"], str(pf))
                self.assertEqual(pf["checks"]["format"]["measured"], "EPS")
                self.assertAlmostEqual(pf["checks"]["width_mm"]["measured"], 89.0, delta=0.5)
                self.assertGreaterEqual(pf["checks"]["min_line_width_pt"]["measured"], 0.5)
                self.assertEqual(pf["checks"]["transparency"]["measured"], "none")
                raw_eps = (out / f"Fig5_{font_mode}.eps").read_text(encoding="latin1")
                if font_mode == "outline":
                    self.assertEqual(pf["checks"]["fonts"]["measured"], "outline")
                    self.assertEqual(re.findall(r"/FontName\b", raw_eps), [])
                    self.assertEqual(re.findall(r"\bselectfont\b", raw_eps), [])
                else:
                    self.assertEqual(pf["checks"]["fonts"]["measured"], "TrueType")
                    self.assertGreater(len(re.findall(r"/FontType\s+42\b", raw_eps)), 0)

                vproc = _run_cli("verify_artwork.py", out, cwd=td)
                self.assertEqual(vproc.returncode, 0, vproc.stdout + vproc.stderr)

    def test_6_negative_honesty_impossible_max_file_size(self):
        if not importlib.util.find_spec("matplotlib"):
            self.skipTest("matplotlib missing")
        with tempfile.TemporaryDirectory(prefix="s06-t6-") as td:
            root = Path(td)
            src = root / "plot.py"
            req = root / "req.json"
            out = root / "out"
            src.write_text(
                "import matplotlib.pyplot as plt\n"
                "def make_figure():\n"
                "    fig, ax = plt.subplots(figsize=(6, 4))\n"
                "    ax.plot([0, 1, 2], [0, 1, 0.5])\n"
                "    ax.set_xlabel('X')\n"
                "    ax.set_ylabel('Y')\n"
                "    return fig\n",
                encoding="utf-8",
            )
            req.write_text(json.dumps({
                "journal": "Tiny Size Limit Test",
                "file_name": "too_big.pdf",
                "format": "PDF",
                "width_mm": 85,
                "max_height_mm": 200,
                "dpi": 300,
                "color_mode": "RGB",
                "compression": None,
                "transparency_allowed": False,
                "fonts": "embed",
                "min_line_width_pt": 0.5,
                "max_file_size_mb": 0.0001,
            }), encoding="utf-8")

            proc = _run_cli("export_artwork.py", req, src, out, cwd=td)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            pf = json.loads((out / "preflight.json").read_text(encoding="utf-8"))
            self.assertFalse(pf["all_pass"])
            self.assertFalse(pf["checks"]["file_size_mb"]["pass"])
            self.assertGreater(pf["checks"]["file_size_mb"]["measured"], 0.0001)
            # Independent verifier must exit 2 when all_pass is False
            vproc = _run_cli("verify_artwork.py", out, cwd=td)
            self.assertEqual(vproc.returncode, 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
