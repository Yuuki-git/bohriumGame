"""Synthetic-only tests; all inputs/outputs live in a disposable temp directory."""
import json
import os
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
from export_artwork import audit_source
from file_probe import inspect


def _run_cli(script, *args, cwd):
    return subprocess.run(
        [sys.executable, "-u", "-B", "-I", str(ROOT / script), *map(str, args)],
        cwd=cwd,
        env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
    )


class SyntheticTests(unittest.TestCase):
    def test_safe_basename(self):
        self.assertEqual(safe_name("clean.eps"), "clean.eps")
        for name in ("../x.tif", "C:evil.tif", "bad/name.pdf", "CON.tif", "x.tif "):
            with self.subTest(name=name), self.assertRaises(Invalid):
                safe_name(name)

    def test_requirements_flexible_aliases_and_unknown_keys(self):
        spec = normalize({
            "file_name": "a.tif",
            "size": {"width": 9, "height": 6, "unit": "cm"},
            "dpi": 300,
            "color_mode": "RGB",
            "compression": "LZW",
            "transparency": "opaque",
            "line_width": {"min_pt": 0.4},
            "file_size": {"max_bytes": 100000},
            "mystery_organizer_key": "ignored-safely",
            "extra_flag": True,
        })
        self.assertEqual(spec["format"], "TIFF")
        self.assertAlmostEqual(spec["width_mm"], 90.0)
        self.assertEqual(spec["compression"], "lzw")
        self.assertEqual(spec["ignored_keys"], ["extra_flag", "mystery_organizer_key"])

        spec2 = normalize({
            "file_name": "fig2.pdf",
            "size_in": [3.5, 2.5],
            "min_dpi": 300,
            "colorspace": "Grayscale",
            "allow_transparency": False,
            "min_line_width_pt": 0.5,
            "max_size_mb": 5,
            "embed_fonts": True,
            "vector_text": True,
        })
        self.assertEqual(spec2["format"], "PDF")
        self.assertAlmostEqual(spec2["width_mm"], 88.9)
        self.assertEqual(spec2["color_mode"], "L")
        self.assertEqual(spec2["transparency"], "flatten")
        self.assertTrue(spec2["dpi_is_min"])
        self.assertTrue(spec2["font"]["embedded"])
        self.assertTrue(spec2["font"]["vector_text"])

        with self.assertRaises(Invalid):
            normalize({"file_name": "a.pdf", "format": "TIFF", "width": 9, "height": 6, "unit": "mm", "dpi": 300, "color_mode": "RGB"})

    def test_contract_schema_and_evidence_mapping(self):
        contract = {
            "output_contract": {
                "result_schema": {
                    "type": "object",
                    "required": ["status", "contract_status", "checksum"],
                    "additionalProperties": False,
                    "properties": {
                        "status": {"type": "string", "enum": ["completed", "partial"]},
                        "contract_status": {"type": "string", "enum": ["verified", "not-provided"]},
                        "checksum": {"type": "string", "pattern": "^[0-9a-f]{8}$"},
                    },
                }
            }
        }
        schema = find_schema(contract)
        bindings = [
            {"target": "/status", "source": "derived.case_status"},
            {"target": "/contract_status", "source": "derived.contract_status"},
            {"target": "/checksum", "source": "report.artifact.sha"},
        ]
        report = {"artifact": {"sha": "0123abcd"}}
        value = apply_bindings(bindings, contract, report, {"source_executed": True, "checks_pass": False, "contract_valid": False})
        validate_schema(value, schema)
        self.assertEqual(value, {"status": "partial", "contract_status": "not-provided", "checksum": "0123abcd"})

        underscore_contract = {
            "output_contract": {
                "result_schema": {
                    "type": "object",
                    "required": ["contract_status"],
                    "properties": {"contract_status": {"type": "string", "enum": ["verified", "not_validated"]}},
                }
            }
        }
        underscore_schema = find_schema(underscore_contract)
        mapped = apply_bindings(
            [{"target": "/contract_status", "source": "derived.contract_status"}],
            underscore_contract, {}, {"contract_valid": False}, underscore_schema,
        )
        validate_schema(mapped, underscore_schema)
        self.assertEqual(mapped["contract_status"], "not_validated")
        with self.assertRaises(Invalid):
            validate_schema({"status": "fake", "contract_status": "not-provided", "checksum": "bad"}, schema)

    def test_source_audit_rejects_write_primitive_and_allows_default_args(self):
        with tempfile.TemporaryDirectory(prefix="s06-source-") as td:
            path = Path(td) / "plot.py"
            path.write_text("import matplotlib.pyplot as plt\ndef make_figure(dpi=150):\n return plt.figure(dpi=dpi)\n", encoding="utf-8")
            before = sha256(path)
            info = audit_source(path)
            self.assertEqual(before, info["sha256"])
            path.write_text("import os\ndef make_figure():\n return os.system('echo bad')\n", encoding="utf-8")
            with self.assertRaises(Invalid):
                audit_source(path)

    def test_probe_is_read_only_and_rejects_wrong_magic(self):
        with tempfile.TemporaryDirectory(prefix="s06-probe-") as td:
            root = Path(td)
            bad = root / "dishonest.pdf"
            bad.write_bytes(b"not pdf")
            before = sha256(bad)
            with self.assertRaises(ValueError):
                inspect(bad)
            self.assertEqual(sha256(bad), before)

    def test_standard_3arg_cli_tiff_rgb_and_cmyk_lzw_with_unknown_keys_and_nonempty_outdir(self):
        if not __import__("importlib.util").util.find_spec("matplotlib"):
            self.skipTest("matplotlib is not installed")
        for color_mode, comp, fname in (("RGB", "DEFLATE", "fig_rgb.tif"), ("CMYK", "LZW", "fig_cmyk.tiff")):
            with self.subTest(color_mode=color_mode, comp=comp), tempfile.TemporaryDirectory(prefix="s06-tiff-") as td:
                root = Path(td)
                src = root / "plot.py"
                req = root / "requirements.json"
                out = root / "out"
                out.mkdir()
                sentinel = out / "preexisting.txt"
                sentinel.write_text("keep-me", encoding="utf-8")

                src.write_text(
                    "import matplotlib.pyplot as plt\n"
                    "def make_figure():\n"
                    "    fig, ax = plt.subplots(figsize=(6, 4))\n"
                    "    ax.plot([0, 1, 2], [0, 1, 0.5], color='#1f77b4', linewidth=0.25)\n"
                    "    ax.set_xlabel('Time (s)')\n"
                    "    ax.set_ylabel('Intensity (a.u.)')\n"
                    "    return fig\n",
                    encoding="utf-8",
                )
                req.write_text(json.dumps({
                    "file_name": fname,
                    "format": "TIFF",
                    "width_mm": 85,
                    "height_mm": 60,
                    "dpi": 300,
                    "color_mode": color_mode,
                    "compression": comp,
                    "allow_transparency": False,
                    "min_line_width_pt": 0.5,
                    "max_file_size_mb": 10,
                    "organizer_case_note": "synthetic-test",
                }), encoding="utf-8")
                before = sha256(src)
                proc = _run_cli("export_artwork.py", req, src, out, cwd=td)
                self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
                self.assertEqual(sentinel.read_text(encoding="utf-8"), "keep-me")
                self.assertFalse((out / ".qa").exists())
                self.assertEqual(sha256(src), before)

                preflight = json.loads((out / "preflight.json").read_text(encoding="utf-8"))
                result = json.loads((out / "result.json").read_text(encoding="utf-8"))
                self.assertTrue(preflight["all_pass"], str(preflight))
                self.assertEqual(preflight["failed_checks"], [])
                self.assertIn("organizer_case_note", preflight["ignored_keys"])
                self.assertEqual(preflight["checks"]["color_mode"]["measured"]["sample_mode"], color_mode)
                self.assertEqual(preflight["checks"]["compression"]["measured"], comp.lower())
                self.assertGreaterEqual(preflight["checks"]["min_line_width"]["measured"]["minimum_artist_linewidth_pt"], 0.5)
                self.assertEqual(result["status"], "completed")
                self.assertEqual(result["case_status"], "completed")
                self.assertEqual(result["parse_status"], "ok")

                vproc = _run_cli("verify_artwork.py", out, cwd=td)
                self.assertEqual(vproc.returncode, 0, vproc.stdout + vproc.stderr)
                verified = json.loads((out / "preflight.json").read_text(encoding="utf-8"))
                self.assertTrue(verified["all_pass"], str(verified))

    def test_standard_3arg_cli_pdf_vector_fonts_flatten_and_clipping_remediation(self):
        if not __import__("importlib.util").util.find_spec("matplotlib"):
            self.skipTest("matplotlib is not installed")
        with tempfile.TemporaryDirectory(prefix="s06-pdf-") as td:
            root = Path(td)
            src = root / "plot.py"
            req = root / "req.json"
            out = root / "out"
            # Intentionally create translucent fill_between, thin stroke, tiny font, and un-tight margins
            src.write_text(
                "import matplotlib.pyplot as plt\n"
                "def make_figure():\n"
                "    fig, ax = plt.subplots(figsize=(8, 6))\n"
                "    x = [0, 1, 2, 3]\n"
                "    ax.plot(x, [0, 1, 0.5, 1.2], linewidth=0.2, color='#d62728')\n"
                "    ax.fill_between(x, [0, 0.2, 0.1, 0.3], [0.4, 0.9, 0.6, 1.0], color='#1f77b4', alpha=0.3)\n"
                "    ax.set_xlabel('Elapsed Time (seconds)', fontsize=5)\n"
                "    ax.set_ylabel('Normalized Signal Amplitude', fontsize=5)\n"
                "    ax.set_title('Synthetic PDF Vector Test', fontsize=6)\n"
                "    return fig\n",
                encoding="utf-8",
            )
            req.write_text(json.dumps({
                "file_name": "vector_fig.pdf",
                "format": "PDF",
                "size_mm": [90, 65],
                "color_mode": "RGB",
                "embed_fonts": True,
                "font_type": 42,
                "vector_text": True,
                "min_font_size_pt": 7,
                "min_line_width_pt": 0.5,
                "flatten_transparency": True,
                "preserve_vector": True,
                "max_size_mb": 5,
                "unknown_extra_field": {"nested": 123},
            }), encoding="utf-8")
            proc = _run_cli("export_artwork.py", req, src, out, cwd=td)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            preflight = json.loads((out / "preflight.json").read_text(encoding="utf-8"))
            result = json.loads((out / "result.json").read_text(encoding="utf-8"))
            self.assertTrue(preflight["all_pass"], str(preflight))
            self.assertEqual(result["case_status"], "completed")
            self.assertEqual(result["parse_status"], "ok")
            self.assertIn("unknown_extra_field", preflight["ignored_keys"])
            # Real probed PDF properties
            self.assertFalse(preflight["checks"]["transparency"]["measured"]["has_transparency"])
            self.assertGreater(preflight["checks"]["vector_primitives"]["measured"]["drawing_count"], 0)
            self.assertTrue(all(f["embedded"] for f in preflight["checks"]["fonts"]["measured"]["pdf_fonts"]))
            self.assertGreaterEqual(preflight["checks"]["fonts"]["measured"]["min_text_span_pt"], 6.95)
            self.assertGreaterEqual(preflight["checks"]["min_line_width"]["measured"]["minimum_pdf_path_width_pt"], 0.499)
            self.assertEqual(preflight["checks"]["edge_clipping"]["measured"]["outside_count"], 0)
            self.assertAlmostEqual(preflight["checks"]["physical_size"]["measured"]["width_mm"], 90.0, delta=0.15)
            self.assertAlmostEqual(preflight["checks"]["physical_size"]["measured"]["height_mm"], 65.0, delta=0.15)

    def test_standard_3arg_cli_eps_vector_grayscale_and_no_transparency(self):
        if not __import__("importlib.util").util.find_spec("matplotlib"):
            self.skipTest("matplotlib is not installed")
        with tempfile.TemporaryDirectory(prefix="s06-eps-") as td:
            root = Path(td)
            src = root / "plot.py"
            req = root / "req.json"
            out = root / "out"
            src.write_text(
                "import matplotlib.pyplot as plt\n"
                "def make_figure():\n"
                "    fig, ax = plt.subplots(figsize=(5, 3.5))\n"
                "    ax.plot([0, 1, 2], [0.1, 0.9, 0.4], color='#2ca02c', linewidth=0.3)\n"
                "    ax.fill_between([0, 1, 2], [0, 0.2, 0.1], [0.1, 0.5, 0.3], color='#ff7f0e', alpha=0.4)\n"
                "    ax.set_xlabel('X Axis')\n"
                "    ax.set_ylabel('Y Axis')\n"
                "    return fig\n",
                encoding="utf-8",
            )
            req.write_text(json.dumps({
                "file_name": "vector_fig.eps",
                "format": "EPS",
                "width_cm": 8.5,
                "height_cm": 6.0,
                "colorspace": "Grayscale",
                "embed_fonts": True,
                "preserve_vector": True,
                "allow_transparency": False,
                "min_linewidth_pt": 0.5,
                "extra_tag": "eps-check",
            }), encoding="utf-8")
            proc = _run_cli("export_artwork.py", req, src, out, cwd=td)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            preflight = json.loads((out / "preflight.json").read_text(encoding="utf-8"))
            result = json.loads((out / "result.json").read_text(encoding="utf-8"))
            self.assertTrue(preflight["all_pass"], str(preflight))
            self.assertEqual(result["case_status"], "completed")
            self.assertEqual(preflight["checks"]["color_mode"]["measured"]["chromatic_rgbcolor_commands"], 0)
            self.assertEqual(preflight["checks"]["color_mode"]["measured"]["cmykcolor_commands"], 0)
            self.assertFalse(preflight["checks"]["transparency"]["measured"]["alpha_operators_present"])
            self.assertGreater(preflight["checks"]["vector_primitives"]["measured"]["vector_ops"], 0)
            self.assertGreaterEqual(preflight["checks"]["min_line_width"]["measured"]["minimum_eps_setlinewidth_pt"], 0.499)

            vproc = _run_cli("verify_artwork.py", out, cwd=td)
            self.assertEqual(vproc.returncode, 0, vproc.stdout + vproc.stderr)

    def test_negative_real_constraint_failure_reports_honest_false(self):
        """When a real technical constraint fails (file exceeds max_file_size_bytes), all_pass MUST be False and rc=2."""
        if not __import__("importlib.util").util.find_spec("matplotlib"):
            self.skipTest("matplotlib is not installed")
        with tempfile.TemporaryDirectory(prefix="s06-neg-") as td:
            root = Path(td)
            src = root / "plot.py"
            req = root / "req.json"
            out = root / "out"
            src.write_text(
                "import matplotlib.pyplot as plt\n"
                "def make_figure():\n"
                "    fig, ax = plt.subplots()\n"
                "    ax.plot([0, 1], [0, 1])\n"
                "    return fig\n",
                encoding="utf-8",
            )
            req.write_text(json.dumps({
                "file_name": "too_big.pdf",
                "format": "PDF",
                "width_mm": 80,
                "height_mm": 60,
                "color_mode": "RGB",
                "max_file_size_bytes": 100,
            }), encoding="utf-8")
            proc = _run_cli("export_artwork.py", req, src, out, cwd=td)
            self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
            preflight = json.loads((out / "preflight.json").read_text(encoding="utf-8"))
            result = json.loads((out / "result.json").read_text(encoding="utf-8"))
            self.assertFalse(preflight["all_pass"])
            self.assertIn("file_size", preflight["failed_checks"])
            self.assertFalse(preflight["checks"]["file_size"]["pass"])
            self.assertGreater(preflight["checks"]["file_size"]["measured"], 100)
            self.assertNotEqual(result["case_status"], "completed")


if __name__ == "__main__":
    unittest.main(verbosity=2)
