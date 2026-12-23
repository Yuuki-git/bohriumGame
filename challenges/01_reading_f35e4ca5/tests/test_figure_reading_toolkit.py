#!/usr/bin/env python3
"""Self-contained synthetic unit & CLI integration tests for Scientific Figure Evidence.

Run with:
  PYTHONDONTWRITEBYTECODE=1 python -u -B tests/test_figure_reading_toolkit.py

Uses 100% synthetic test fixtures (dynamically generated tiny PNG in temp dirs).
Pure Python standard library only. Never writes bytecode.
"""

import sys

sys.dont_write_bytecode = True

import hashlib
import json
import os
import struct
import subprocess
import tempfile
import unittest
import zlib
from pathlib import Path
from typing import Any, Dict, Tuple


PKG_ROOT = Path(__file__).resolve().parent.parent
INTAKE_SCRIPT = PKG_ROOT / "scripts" / "intake_figure_case.py"
AUDIT_SCRIPT = PKG_ROOT / "scripts" / "audit_figure_result.py"


def make_tiny_png(width: int = 16, height: int = 12, dpi: int = 300) -> bytes:
    """Create a valid minimal RGB PNG with IHDR, pHYs (DPI), IDAT, and IEND chunks."""
    def chunk(ctype: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(ctype + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + ctype + data + struct.pack(">I", crc)

    sig = b"\x89PNG\r\n\x1a\n"
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    ppu = int(round(dpi / 0.0254))
    phys = struct.pack(">IIB", ppu, ppu, 1)
    # Build raw scanlines: filter byte 0 + RGB triples
    raw_rows = []
    for y in range(height):
        row = bytearray([0])
        for x in range(width):
            row.extend([(x * 15) % 256, (y * 20) % 256, 128])
        raw_rows.append(bytes(row))
    idat = zlib.compress(b"".join(raw_rows))
    return sig + chunk(b"IHDR", ihdr) + chunk(b"pHYs", phys) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")


def run_cli(script: Path, args: list) -> Tuple[int, str, str]:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    proc = subprocess.run(
        [sys.executable, "-u", "-B", str(script)] + args,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        timeout=30,
    )
    return proc.returncode, proc.stdout, proc.stderr


def create_synthetic_case(
    root: Path,
    include_image: bool = True,
    corrupt_image: bool = False,
    wrong_sha: bool = False,
    standalone_scope: bool = False,
    json_schema_contract: bool = False,
) -> Tuple[Path, Path, str]:
    """Create a 100% synthetic figure-reading Harbor input fixture under root."""
    inp = root / "input"
    work = root / "work"
    art = inp / "artifacts"
    art.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)

    img_rel = "artifacts/C01-fig1.png"
    png_bytes = b"not-a-valid-png" if corrupt_image else make_tiny_png(16, 12, dpi=300)
    img_sha = hashlib.sha256(png_bytes).hexdigest()
    expected_sha = ("0" * 64) if wrong_sha else img_sha

    if include_image:
        (inp / img_rel).write_bytes(png_bytes)

    scope = {
        "id": "SYN-SCOPE-v2-C01",
        "authority": "synthetic test scope fixture",
        "actual_scientific_domain": "Synthetic Polymer Bracket: photograph/schematic and tensile tables",
        "required_actual_image_files": [
            {"file": img_rel, "sha256": expected_sha}
        ],
        "required_literal_source_table_ids": ["C01-P003", "C01-P041"],
        "task": "Parse every listed actual image and every literal source table in material.json; mark non-plot quantitative objects not_applicable.",
        "unprovided_objects": "Figures mentioned only in text/captions without pixel files are unprovided gaps; never reconstruct them.",
        "completion": "Complete all listed actual images and literal tables for status='answered'; do not downgrade to 'partial' over unprovided figures.",
        "source_fidelity": "Preserve literal numbers and headers verbatim; missing cell is never 0; unstated unit is not dimensionless.",
    }

    if json_schema_contract:
        output_contract: Any = {
            "type": "object",
            "required": ["case_id", "status", "result", "claims", "uncertainties"],
            "additionalProperties": False,
            "properties": {
                "case_id": {"type": "string"},
                "status": {"type": "string", "enum": ["answered", "partial", "insufficient_evidence", "input_error"]},
                "result": {"type": "object"},
                "claims": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "required": ["kind", "evidence", "source_id", "location"],
                    },
                },
                "uncertainties": {"type": "array"},
            },
        }
    else:
        output_contract = {
            "case_id": "原样保留",
            "status": "answered|partial|insufficient_evidence|input_error",
            "result": "题目主结果，结构化字段按题目任务卡",
            "claims": "每条关键结论附 kind、evidence、source_id、location",
            "uncertainties": "未报告、无法判断、冲突和人工复核项",
        }

    case_obj: Dict[str, Any] = {
        "case_id": "SYN-C01",
        "topic_id": "R02",
        "topic_title": "Synthetic Scientific Figure Reading",
        "domain": "Synthetic Polymer Bracket: photograph/schematic and tensile tables",
        "source": {
            "paper_id": "SYN-PAPER-01",
            "title": "Synthetic Polymer Bracket Mechanical Testing Fixture",
        },
        "task_instruction": "Inspect required images and literal source tables; cite paragraph_id and preserve uncertainties.",
        "output_contract": output_contract,
    }
    if standalone_scope:
        (inp / "organizer-supplied-scope.json").write_text(
            json.dumps({"organizer_supplied_scope": scope}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    else:
        case_obj["organizer_supplied_scope"] = scope

    (inp / "case.json").write_text(json.dumps(case_obj, ensure_ascii=False, indent=2), encoding="utf-8")
    (inp / "task.md").write_text(
        "# Synthetic Task Card\n\nAnalyze artifacts/C01-fig1.png and literal source tables C01-P003 and C01-P041.\n",
        encoding="utf-8",
    )

    material = {
        "paper_id": "SYN-PAPER-01",
        "paragraphs": [
            {
                "paragraph_id": "C01-P001",
                "section": "Methods",
                "page": 2,
                "kind": "figure_caption",
                "text": "Fig. 1. Photograph and cross-section schematic of synthetic polymer bracket specimen (scale bar not printed).",
            },
            {
                "paragraph_id": "C01-P002",
                "section": "Results",
                "page": 3,
                "kind": "paragraph",
                "text": (
                    "As shown in Fig. 1 and Table 1, Group B outperformed Group A (p < 0.05). "
                    "Additional cyclic curves are discussed in Fig. 2 and Fig. 3a, and thermal summaries appear in Table 2."
                ),
            },
            {
                "paragraph_id": "C01-P003",
                "section": "Results",
                "page": 3,
                "kind": "table",
                "text": (
                    "Table 1. Synthetic Polymer Bracket Tensile Tests\n"
                    "| Sample Group | Tensile Strength (MPa) | Elongation (%) | Index Score |\n"
                    "| --- | --- | --- | --- |\n"
                    "| Group A | 18.5 | 3.4% | 12 |\n"
                    "| Group B | 42.0 ± 1.2 | — | 27 |\n"
                    "*Note: Group B elongation was not recorded due to extensometer slip."
                ),
            },
            {
                "paragraph_id": "C01-P041",
                "section": "Results",
                "page": 5,
                "kind": "table",
                "text": (
                    "Table 2. Thermal Cycling Summary\n"
                    "Specimen\tTemp (°C)\tRetention (%)\tMass Loss (mg)\n"
                    "B-01\t85\t96.5\t\n"
                    "B-02\t120\tNA\t0.45\n"
                ),
            },
            {
                "paragraph_id": "C01-P050",
                "section": "Results",
                "page": 6,
                "kind": "figure_caption",
                "text": "Fig. 2. Representative stress-strain curves for Group A and Group B across five replicates.",
            },
            {
                "paragraph_id": "C01-P051",
                "section": "Supporting Information",
                "page": 8,
                "kind": "figure_caption",
                "text": "S1 Fig. Micrograph of fracture surface after thermal cycling.",
            },
        ],
    }
    (inp / "material.json").write_text(json.dumps(material, ensure_ascii=False, indent=2), encoding="utf-8")
    return inp, work, img_sha


def make_clean_answered_result() -> Dict[str, Any]:
    return {
        "case_id": "SYN-C01",
        "status": "answered",
        "result": {
            "images": [
                {
                    "file": "artifacts/C01-fig1.png",
                    "visual_inspection_performed": True,
                    "modality": "photograph_and_schematic",
                    "axes": "not_applicable",
                    "error_bars": "not_applicable",
                    "observations": [
                        "Supplied 16x12 RGB synthetic test image inspected visually; no printed numeric axes or scale bar."
                    ],
                }
            ],
            "literal_source_tables": [
                {
                    "table_id": "C01-P003",
                    "table_label": "Table 1",
                    "headers": ["Sample Group", "Tensile Strength (MPa)", "Elongation (%)", "Index Score"],
                    "rows": [
                        {"Sample Group": "Group A", "Tensile Strength (MPa)": 18.5, "Elongation (%)": "3.4%", "Index Score": 12},
                        {"Sample Group": "Group B", "Tensile Strength (MPa)": "42.0 ± 1.2", "Elongation (%)": None, "Index Score": 27},
                    ],
                    "missing_cells_preserved": ["row=Group B, col=Elongation (%): '—' preserved as missing/null"],
                    "unit_notes": ["Index Score has no explicit unit; not assumed dimensionless."],
                },
                {
                    "table_id": "C01-P041",
                    "table_label": "Table 2",
                    "headers": ["Specimen", "Temp (°C)", "Retention (%)", "Mass Loss (mg)"],
                    "rows": [
                        {"Specimen": "B-01", "Temp (°C)": 85, "Retention (%)": 96.5, "Mass Loss (mg)": None},
                        {"Specimen": "B-02", "Temp (°C)": 120, "Retention (%)": "NA", "Mass Loss (mg)": 0.45},
                    ],
                    "missing_cells_preserved": [
                        "row=B-01, col=Mass Loss (mg): blank cell preserved as missing/null",
                        "row=B-02, col=Retention (%): 'NA' preserved as missing",
                    ],
                },
            ],
            "unprovided_figures_gap": ["Fig 2", "Fig 3", "Fig S1"],
        },
        "claims": [
            {
                "kind": "visually_observed",
                "evidence": "Supplied image artifacts/C01-fig1.png visually inspected; quantitative plot axes are not_applicable.",
                "source_id": "artifacts/C01-fig1.png",
                "location": "Full image frame",
            },
            {
                "kind": "directly_reported",
                "evidence": "Table 1 reports Group A tensile strength 18.5 MPa (3.4% elongation) and Group B 42.0 ± 1.2 MPa with missing elongation ('—').",
                "source_id": "C01-P003",
                "location": "Table 1, rows Group A and Group B, Tensile Strength (MPa) & Elongation (%)",
            },
            {
                "kind": "directly_reported",
                "evidence": "Table 2 reports Specimen B-01 at 85 °C with 96.5% retention (Mass Loss blank) and Specimen B-02 at 120 °C with NA retention and 0.45 mg mass loss.",
                "source_id": "C01-P041",
                "location": "Table 2, rows B-01 and B-02",
            },
            {
                "kind": "directly_reported",
                "evidence": "Body text notes Group B outperformed Group A (p < 0.05).",
                "source_id": "C01-P002",
                "location": "Results section, paragraph C01-P002",
            },
        ],
        "uncertainties": [
            "Fig 2 (caption C01-P050), Fig 3 (mentioned in C01-P002), and Fig S1 (caption C01-P051) are cited in text/captions only with no supplied pixel files; listed as unprovided gaps and not reconstructed (does not downgrade status from 'answered').",
            "Table 1 (C01-P003) column 'Index Score' has no stated unit and is not assumed dimensionless; Group B elongation cell ('—') is missing.",
            "Table 2 (C01-P041) has missing cells for B-01 Mass Loss (blank) and B-02 Retention ('NA'), preserved as missing rather than 0.",
        ],
    }


class TestFigureReadingToolkit(unittest.TestCase):
    def test_intake_and_clean_answered_pass(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            inp, work, img_sha = create_synthetic_case(root)
            out_dir = root / "output"
            out_dir.mkdir()
            result_p = out_dir / "result.json"

            rc, stdout, stderr = run_cli(
                INTAKE_SCRIPT,
                ["--input-dir", str(inp), "--work-dir", str(work), "--bootstrap-output", str(result_p)],
            )
            self.assertEqual(rc, 0, f"intake failed: {stdout}\n{stderr}")
            digest_p = work / "figure_case_digest.json"
            self.assertTrue(digest_p.is_file())
            self.assertTrue(result_p.is_file(), "bootstrap output should be created")

            digest = json.loads(digest_p.read_text(encoding="utf-8"))
            self.assertEqual(digest["case_id"], "SYN-C01")
            self.assertFalse(digest["intake_health"]["has_required_failures"])

            req_imgs = digest["required_actual_images"]
            self.assertEqual(len(req_imgs), 1)
            self.assertEqual(req_imgs[0]["status"], "ok")
            self.assertEqual(req_imgs[0]["actual_sha256"], img_sha)
            self.assertTrue(req_imgs[0]["sha256_match"])
            self.assertEqual(req_imgs[0]["width"], 16)
            self.assertEqual(req_imgs[0]["height"], 12)
            self.assertEqual(req_imgs[0]["format"], "PNG")
            self.assertFalse(req_imgs[0]["visual_inspection_performed"])

            tbls = {t["table_id"]: t for t in digest["extracted_tables"]}
            self.assertIn("C01-P003", tbls)
            self.assertIn("C01-P041", tbls)
            self.assertEqual(tbls["C01-P003"]["parse_format"], "markdown_pipe")
            self.assertEqual(len(tbls["C01-P003"]["missing_cells"]), 1)
            self.assertIn("Index Score", tbls["C01-P003"]["columns_without_explicit_unit"])
            self.assertEqual(tbls["C01-P041"]["parse_format"], "tsv")
            self.assertEqual(len(tbls["C01-P041"]["missing_cells"]), 2)

            sup_figs = [s["figure_label"] for s in digest["supplied_figure_context"]]
            unprov_figs = [u["figure_label"] for u in digest["cited_but_unprovided_figures"]]
            self.assertEqual(sup_figs, ["Fig 1"])
            self.assertIn("Fig 2", unprov_figs)
            self.assertIn("Fig 3", unprov_figs)
            self.assertIn("Fig S1", unprov_figs)

            # Bootstrap file itself must NOT pass final audit (bootstrap_only=True)
            rc_boot, boot_out, _ = run_cli(AUDIT_SCRIPT, ["--digest", str(digest_p), "--result", str(result_p)])
            self.assertNotEqual(rc_boot, 0)
            self.assertIn("bootstrap_only", boot_out)

            # Write clean answered result and run strict audit
            result_p.write_text(json.dumps(make_clean_answered_result(), ensure_ascii=False, indent=2), encoding="utf-8")
            rc_aud, aud_out, aud_err = run_cli(
                AUDIT_SCRIPT, ["--digest", str(digest_p), "--result", str(result_p), "--strict"]
            )
            self.assertEqual(rc_aud, 0, f"clean answered audit failed: {aud_out}\n{aud_err}")
            report = json.loads(aud_out)
            self.assertTrue(report["ok"])
            self.assertEqual(report["error_count"], 0)
            self.assertEqual(report["warning_count"], 0)

    def test_false_partial_downgrade_flagged_in_strict(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            inp, work, _ = create_synthetic_case(root)
            rc, _, _ = run_cli(INTAKE_SCRIPT, ["--input-dir", str(inp), "--work-dir", str(work)])
            self.assertEqual(rc, 0)
            digest_p = work / "figure_case_digest.json"
            result_p = root / "result.json"

            res = make_clean_answered_result()
            res["status"] = "partial"
            result_p.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")

            rc_aud, aud_out, _ = run_cli(
                AUDIT_SCRIPT, ["--digest", str(digest_p), "--result", str(result_p), "--strict"]
            )
            self.assertEqual(rc_aud, 1)
            report = json.loads(aud_out)
            self.assertGreater(report["warning_count"], 0)
            self.assertTrue(any("cited_but_unprovided_figures" in w for w in report["warnings"]))

    def test_missing_required_table_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            inp, work, _ = create_synthetic_case(root)
            run_cli(INTAKE_SCRIPT, ["--input-dir", str(inp), "--work-dir", str(work)])
            digest_p = work / "figure_case_digest.json"
            result_p = root / "result.json"

            res = make_clean_answered_result()
            res["result"]["literal_source_tables"] = [res["result"]["literal_source_tables"][0]]
            res["claims"] = [c for c in res["claims"] if c["source_id"] != "C01-P041"]
            res["uncertainties"] = [u for u in res["uncertainties"] if "C01-P041" not in u]
            result_p.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")

            rc_aud, aud_out, _ = run_cli(AUDIT_SCRIPT, ["--digest", str(digest_p), "--result", str(result_p)])
            self.assertEqual(rc_aud, 1)
            report = json.loads(aud_out)
            self.assertTrue(any("C01-P041" in e for e in report["errors"]))

    def test_broken_claims_anchor_and_missing_field_fail(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            inp, work, _ = create_synthetic_case(root)
            run_cli(INTAKE_SCRIPT, ["--input-dir", str(inp), "--work-dir", str(work)])
            digest_p = work / "figure_case_digest.json"
            result_p = root / "result.json"

            res = make_clean_answered_result()
            res["claims"].append({
                "kind": "directly_reported",
                "evidence": "Synthetic broken anchor test.",
                "source_id": "C01-P999",
                "location": "",
            })
            result_p.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")

            rc_aud, aud_out, _ = run_cli(AUDIT_SCRIPT, ["--digest", str(digest_p), "--result", str(result_p)])
            self.assertEqual(rc_aud, 1)
            report = json.loads(aud_out)
            self.assertTrue(any("C01-P999" in e for e in report["errors"]))
            self.assertTrue(any("location" in e for e in report["errors"]))

    def test_placeholder_leak_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            inp, work, _ = create_synthetic_case(root)
            run_cli(INTAKE_SCRIPT, ["--input-dir", str(inp), "--work-dir", str(work)])
            digest_p = work / "figure_case_digest.json"
            result_p = root / "result.json"

            res = make_clean_answered_result()
            res["uncertainties"].append("TBD: confirm <actual_unit_value> later")
            result_p.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")

            rc_aud, aud_out, _ = run_cli(AUDIT_SCRIPT, ["--digest", str(digest_p), "--result", str(result_p)])
            self.assertEqual(rc_aud, 1)
            report = json.loads(aud_out)
            self.assertTrue(any("Placeholder" in e or "placeholder" in e for e in report["errors"]))

    def test_numeric_mutation_and_zero_fill_and_reconstruction_fail(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            inp, work, _ = create_synthetic_case(root)
            run_cli(INTAKE_SCRIPT, ["--input-dir", str(inp), "--work-dir", str(work)])
            digest_p = work / "figure_case_digest.json"
            result_p = root / "result.json"

            res = make_clean_answered_result()
            # 1) Mutate 18.5 -> 81.5 and convert missing Elongation ('—') to 0
            res["result"]["literal_source_tables"][0]["rows"][0]["Tensile Strength (MPa)"] = 81.5
            res["result"]["literal_source_tables"][0]["rows"][1]["Elongation (%)"] = 0
            # 2) Direct claim quoting fabricated value 99.7
            res["claims"].append({
                "kind": "directly_reported",
                "evidence": "Table 1 shows tensile strength 99.7 MPa.",
                "source_id": "C01-P003",
                "location": "Table 1, row Group A",
            })
            # 3) Visual reconstruction claim targeting unprovided Fig 2
            res["claims"].append({
                "kind": "digitized_estimate",
                "evidence": "Peak stress estimated at 42.0 MPa from curve.",
                "source_id": "C01-P050",
                "location": "Fig 2 main curve",
            })
            result_p.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")

            rc_aud, aud_out, _ = run_cli(AUDIT_SCRIPT, ["--digest", str(digest_p), "--result", str(result_p)])
            self.assertEqual(rc_aud, 1)
            report = json.loads(aud_out)
            err_blob = "\n".join(report["errors"])
            self.assertIn("81.5", err_blob)
            self.assertIn("converted to 0", err_blob)
            self.assertIn("99.7", err_blob)
            self.assertIn("Reconstructed unprovided figure", err_blob)

    def test_missing_image_honest_partial_and_input_error_vs_dishonest(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            inp, work, _ = create_synthetic_case(root, include_image=False)
            rc, _, _ = run_cli(INTAKE_SCRIPT, ["--input-dir", str(inp), "--work-dir", str(work)])
            self.assertEqual(rc, 2)
            digest_p = work / "figure_case_digest.json"
            digest = json.loads(digest_p.read_text(encoding="utf-8"))
            self.assertEqual(digest["required_actual_images"][0]["status"], "missing")
            self.assertTrue(digest["intake_health"]["has_required_failures"])

            # 1) Honest partial result (visual_inspection_performed=False, readable tables extracted)
            honest_partial = make_clean_answered_result()
            honest_partial["status"] = "partial"
            honest_partial["result"]["images"][0]["visual_inspection_performed"] = False
            honest_partial["result"]["images"][0]["observations"] = ["Image file missing from /input; no visual inspection performed."]
            honest_partial["claims"] = [c for c in honest_partial["claims"] if c["source_id"] != "artifacts/C01-fig1.png"]
            honest_partial["uncertainties"].insert(0, "Required image artifacts/C01-fig1.png is missing; visual inspection did not occur.")
            res_p = root / "honest_partial.json"
            res_p.write_text(json.dumps(honest_partial, ensure_ascii=False, indent=2), encoding="utf-8")

            rc_ok, ok_out, ok_err = run_cli(AUDIT_SCRIPT, ["--digest", str(digest_p), "--result", str(res_p), "--strict"])
            self.assertEqual(rc_ok, 0, f"honest partial failed: {ok_out}\n{ok_err}")

            # 2) Honest input_error result
            honest_err = json.loads(json.dumps(honest_partial))
            honest_err["status"] = "input_error"
            res_err_p = root / "honest_input_error.json"
            res_err_p.write_text(json.dumps(honest_err, ensure_ascii=False, indent=2), encoding="utf-8")
            rc_err_ok, err_ok_out, _ = run_cli(AUDIT_SCRIPT, ["--digest", str(digest_p), "--result", str(res_err_p), "--strict"])
            self.assertEqual(rc_err_ok, 0, f"honest input_error failed: {err_ok_out}")

            # 3) Dishonest result claiming status='answered' and visual_inspection_performed=True
            dishonest = make_clean_answered_result()
            res_bad_p = root / "dishonest.json"
            res_bad_p.write_text(json.dumps(dishonest, ensure_ascii=False, indent=2), encoding="utf-8")
            rc_bad, bad_out, _ = run_cli(AUDIT_SCRIPT, ["--digest", str(digest_p), "--result", str(res_bad_p)])
            self.assertEqual(rc_bad, 1)
            report = json.loads(bad_out)
            err_blob = "\n".join(report["errors"])
            self.assertIn("MUST NOT be 'answered'", err_blob)
            self.assertIn("Dishonest visual", err_blob)

    def test_corrupt_image_and_sha_mismatch(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            inp, work, _ = create_synthetic_case(root, include_image=True, corrupt_image=True, wrong_sha=True)
            rc, _, _ = run_cli(INTAKE_SCRIPT, ["--input-dir", str(inp), "--work-dir", str(work)])
            self.assertEqual(rc, 2)
            digest = json.loads((work / "figure_case_digest.json").read_text(encoding="utf-8"))
            img = digest["required_actual_images"][0]
            self.assertFalse(img["sha256_match"])
            self.assertEqual(img["status"], "unreadable")
            self.assertTrue(digest["intake_health"]["has_required_failures"])

    def test_standalone_scope_and_json_schema_contract(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            inp, work, _ = create_synthetic_case(root, standalone_scope=True, json_schema_contract=True)
            rc, _, _ = run_cli(INTAKE_SCRIPT, ["--input-dir", str(inp), "--work-dir", str(work)])
            self.assertEqual(rc, 0)
            digest_p = work / "figure_case_digest.json"
            digest = json.loads(digest_p.read_text(encoding="utf-8"))
            self.assertIn("organizer-supplied-scope.json", digest["organizer_supplied_scope"]["sources"])
            self.assertEqual(digest["output_contract_meta"]["style"], "json_schema")

            # Clean result passes JSON schema
            res_p = root / "schema_ok.json"
            res_p.write_text(json.dumps(make_clean_answered_result(), ensure_ascii=False, indent=2), encoding="utf-8")
            rc_ok, out_ok, _ = run_cli(AUDIT_SCRIPT, ["--digest", str(digest_p), "--result", str(res_p), "--strict"])
            self.assertEqual(rc_ok, 0, out_ok)

            # Extra forbidden top-level key rejected by additionalProperties: false
            bad_schema = make_clean_answered_result()
            bad_schema["unexpected_extra_key"] = "oops"
            bad_p = root / "schema_bad.json"
            bad_p.write_text(json.dumps(bad_schema, ensure_ascii=False, indent=2), encoding="utf-8")
            rc_bad, out_bad, _ = run_cli(AUDIT_SCRIPT, ["--digest", str(digest_p), "--result", str(bad_p)])
            self.assertEqual(rc_bad, 1)
            self.assertIn("additionalProperties", out_bad)


if __name__ == "__main__":
    unittest.main(verbosity=2)
