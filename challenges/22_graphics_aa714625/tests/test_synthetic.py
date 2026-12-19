"""Synthetic-only tests; all inputs/outputs live in a disposable temp directory."""
import json, os, subprocess, sys, tempfile, unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from artwork_common import Invalid, normalize, safe_name, sha256
from contract_adapter import find_schema, apply_bindings, validate_schema
from file_probe import inspect
from export_artwork import audit_source

class SyntheticTests(unittest.TestCase):
    def test_safe_basename(self):
        self.assertEqual(safe_name("clean.eps"),"clean.eps")
        for name in ("../x.tif", "C:evil.tif", "bad/name.pdf", "CON.tif", "x.tif "):
            with self.subTest(name=name), self.assertRaises(Invalid): safe_name(name)

    def test_requirements_are_strict_and_normalized(self):
        spec=normalize({"file_name":"a.tif","size":{"width":9,"height":6,"unit":"cm"},
                        "dpi":300,"color_mode":"RGB","compression":"LZW","transparency":"opaque",
                        "line_width":{"min_pt":0.4},"file_size":{"max_bytes":100000}})
        self.assertEqual(spec["format"],"TIFF")
        self.assertAlmostEqual(spec["width_mm"],90)
        self.assertEqual(spec["compression"],"lzw")
        with self.assertRaises(Invalid): normalize({"file_name":"a.pdf","width":9,"height":6,"unit":"mm","dpi":300,"color_mode":"RGB","mystery":1})
        with self.assertRaises(Invalid): normalize({"file_name":"a.pdf","format":"TIFF","width":9,"height":6,"unit":"mm","dpi":300,"color_mode":"RGB"})

    def test_contract_schema_and_evidence_mapping(self):
        contract={"output_contract":{"result_schema":{"type":"object","required":["status","contract_status","checksum"],
            "additionalProperties":False,"properties":{"status":{"type":"string","enum":["completed","partial"]},
            "contract_status":{"type":"string","enum":["verified","not-provided"]},
            "checksum":{"type":"string","pattern":"^[0-9a-f]{8}$"}}}}}
        schema=find_schema(contract)
        bindings=[{"target":"/status","source":"derived.case_status"},
                  {"target":"/contract_status","source":"derived.contract_status"},
                  {"target":"/checksum","source":"report.artifact.sha"}]
        report={"artifact":{"sha":"0123abcd"}}
        value=apply_bindings(bindings,contract,report,{"source_executed":True,"checks_pass":False,"contract_valid":False})
        validate_schema(value,schema)
        self.assertEqual(value,{"status":"partial","contract_status":"not-provided","checksum":"0123abcd"})
        # Runtime contracts may use an alternate enum spelling for the same
        # truthful local state. Bindings must follow the target field schema.
        underscore_contract={"output_contract":{"result_schema":{"type":"object","required":["contract_status"],
            "properties":{"contract_status":{"type":"string","enum":["verified","not_validated"]}}}}}
        underscore_schema=find_schema(underscore_contract)
        mapped=apply_bindings([{"target":"/contract_status","source":"derived.contract_status"}],
            underscore_contract,{}, {"contract_valid":False}, underscore_schema)
        validate_schema(mapped,underscore_schema)
        self.assertEqual(mapped["contract_status"],"not_validated")
        with self.assertRaises(Invalid):
            validate_schema({"status":"fake","contract_status":"not-provided","checksum":"bad"},schema)

    def test_source_audit_rejects_write_primitive(self):
        with tempfile.TemporaryDirectory(prefix="s06-source-") as td:
            path=Path(td)/"plot.py"
            path.write_text("import matplotlib.pyplot as plt\ndef make_figure():\n return plt.figure()\n",encoding="utf-8")
            before=sha256(path); info=audit_source(path)
            self.assertEqual(before,info["sha256"])
            path.write_text("import os\ndef make_figure():\n return os.system('echo bad')\n",encoding="utf-8")
            with self.assertRaises(Invalid): audit_source(path)

    def test_probe_is_read_only_and_rejects_wrong_magic(self):
        with tempfile.TemporaryDirectory(prefix="s06-probe-") as td:
            root=Path(td); bad=root/"dishonest.pdf"; bad.write_bytes(b"not pdf")
            before=sha256(bad)
            with self.assertRaises(ValueError): inspect(bad)
            self.assertEqual(sha256(bad),before)

    def test_end_to_end_synthetic_tiff_export(self):
        if not __import__("importlib.util").util.find_spec("matplotlib"):
            self.skipTest("matplotlib is not installed")
        with tempfile.TemporaryDirectory(prefix="s06-e2e-") as td:
            root=Path(td); source_dir=root/"source"; req_dir=root/"req"; out=root/"out"
            source_dir.mkdir(); req_dir.mkdir(); out.mkdir()
            source=source_dir/"synthetic_plot.py"
            source.write_text("import matplotlib.pyplot as plt\ndef make_figure():\n fig, ax=plt.subplots(constrained_layout=True)\n ax.plot([0,1,2],[0,1,0],linewidth=0.8)\n ax.set_xlabel('synthetic x')\n ax.set_ylabel('synthetic y')\n return fig\n",encoding="utf-8")
            req=req_dir/"requirements.json"
            req.write_text(json.dumps({"file_name":"synthetic.tif","format":"TIFF","size":{"width":76.2,"height":50.8,"unit":"mm"},
                "dpi":100,"color_mode":"RGB","compression":"DEFLATE","transparency":"opaque","layout":"constrained","file_size":{"max_bytes":1000000}}),encoding="utf-8")
            before=sha256(source)
            proc=subprocess.run([sys.executable,"-u","-B","-I",str(ROOT/"export_artwork.py"),str(req),str(source),str(out)],
                cwd=td,env={**os.environ,"PYTHONDONTWRITEBYTECODE":"1"},capture_output=True,text=True,timeout=120)
            self.assertEqual(proc.returncode,2,proc.stdout+proc.stderr)
            artifact=out/"synthetic.tif"; preflight=json.loads((out/"preflight.json").read_text(encoding="utf-8"))
            self.assertTrue(artifact.is_file(),str(preflight))
            self.assertFalse(preflight["all_pass"])
            self.assertIn("result_contract",preflight["failed_checks"])
            self.assertIn("manual_visual_review",preflight["failed_checks"],str(preflight))
            self.assertEqual(preflight["file_probe"]["format"],"TIFF")
            self.assertEqual(preflight["checks"]["color_mode"]["measured"]["sample_mode"],"RGB")
            self.assertEqual(sha256(source),before)
            self.assertTrue((out/".qa"/"synthetic-page-1.png").is_file())
            verify=subprocess.run([sys.executable,"-u","-B","-I",str(ROOT/"verify_artwork.py"),str(out)],
                cwd=td,env={**os.environ,"PYTHONDONTWRITEBYTECODE":"1"},capture_output=True,text=True,timeout=30)
            self.assertEqual(verify.returncode,2,verify.stdout+verify.stderr)
            verified=json.loads((out/"preflight.json").read_text(encoding="utf-8"))
            self.assertEqual(verified["artifact"]["sha256"],sha256(artifact))
            self.assertFalse(verified["all_pass"])

    def test_end_to_end_synthetic_pdf_and_eps(self):
        if not __import__("importlib.util").util.find_spec("matplotlib"):
            self.skipTest("matplotlib is not installed")
        for fmt, suffix in (("PDF", ".pdf"), ("EPS", ".eps")):
            with self.subTest(fmt=fmt), tempfile.TemporaryDirectory(prefix="s06-vector-") as td:
                root=Path(td); srcdir=root/"src"; reqdir=root/"req"; out=root/"out"
                srcdir.mkdir(); reqdir.mkdir(); out.mkdir()
                source=srcdir/"plot.py"
                source.write_text("import matplotlib.pyplot as plt\ndef make_figure():\n fig, ax=plt.subplots(constrained_layout=True)\n ax.plot([0,1],[0,1],linewidth=0.8)\n return fig\n",encoding="utf-8")
                req=reqdir/"requirements.json"
                req.write_text(json.dumps({"file_name":"synthetic"+suffix,"format":fmt,"width_mm":50.8,"height_mm":38.1,"dpi":100,
                    "color_mode":"RGB","compression":"NONE","transparency":"opaque","layout":"constrained"}),encoding="utf-8")
                proc=subprocess.run([sys.executable,"-u","-B","-I",str(ROOT/"export_artwork.py"),str(req),str(source),str(out)],
                    cwd=td,env={**os.environ,"PYTHONDONTWRITEBYTECODE":"1"},capture_output=True,text=True,timeout=120)
                preflight=json.loads((out/"preflight.json").read_text(encoding="utf-8"))
                self.assertNotIn("NameError",proc.stdout+proc.stderr)
                self.assertEqual(proc.returncode,2,proc.stdout+proc.stderr)
                self.assertTrue((out/("synthetic"+suffix)).is_file(),str(preflight))
                self.assertEqual(preflight["file_probe"]["format"],fmt,str(preflight))
                if fmt=="PDF":
                    self.assertTrue(preflight.get("rendering",{}).get("performed",False),str(preflight))
                    self.assertGreater(preflight["measurement"]["color"]["rgb_ops"],0,str(preflight))
                    self.assertTrue((out/".qa"/"synthetic-page-1.png").is_file())
                else:
                    self.assertFalse(preflight["checks"]["deep_read_and_render"]["pass"])
                    self.assertEqual(preflight["checks"]["deep_read_and_render"]["status"],"not-assessable")

if __name__=="__main__": unittest.main(verbosity=2)
