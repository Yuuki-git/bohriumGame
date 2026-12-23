#!/usr/bin/env python3
"""Self-contained regression test suite for paper-equation-audit toolkit.

Run with:
  PYTHONDONTWRITEBYTECODE=1 python -u -B tests/test_equation_toolkit.py
"""

import sys

sys.dont_write_bytecode = True

import json
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

PKG_DIR = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = PKG_DIR / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

import audit_equation_result as aud  # noqa: E402
import extract_mathml_formulas as ext  # noqa: E402
import verify_equation_calc as ver  # noqa: E402


class TestMathMLToLatex(unittest.TestCase):
    def _conv(self, xml_str: str) -> str:
        root = ET.fromstring(xml_str)
        diags = []
        out = ext.mathml_to_latex(root, diags)
        self.assertEqual(diags, [], f"Unexpected diagnostics: {diags}")
        return out

    def test_nested_frac_msubsup_mroot_greek_operators(self) -> None:
        mml = """
        <mml:math xmlns:mml="http://www.w3.org/1998/Math/MathML">
          <mml:msubsup><mml:mi>C</mml:mi><mml:mi>i</mml:mi><mml:mo>&#x2218;</mml:mo></mml:msubsup>
          <mml:mo>=</mml:mo>
          <mml:mfrac>
            <mml:mrow>
              <mml:mi>&#x03b1;</mml:mi>
              <mml:mo>&#x00d7;</mml:mo>
              <mml:mroot>
                <mml:mrow><mml:msub><mml:mi>x</mml:mi><mml:mi>i</mml:mi></mml:msub><mml:mo>+</mml:mo><mml:mn>1</mml:mn></mml:mrow>
                <mml:mn>3</mml:mn>
              </mml:mroot>
            </mml:mrow>
            <mml:mfrac>
              <mml:mi>&#x03b8;</mml:mi>
              <mml:msqrt><mml:mrow><mml:mn>2</mml:mn><mml:mi>&#x03c0;</mml:mi></mml:mrow></mml:msqrt>
            </mml:mfrac>
          </mml:mfrac>
        </mml:math>
        """
        tex = self._conv(mml)
        self.assertIn(r"C_{i}^{\circ}", tex)
        self.assertIn(r"\frac{", tex)
        self.assertIn(r"\alpha \times \sqrt[3]{x_{i} + 1}", tex)
        self.assertIn(r"\frac{\theta}{\sqrt{2\pi}}", tex)

    def test_mover_munder_munderover_accents(self) -> None:
        mml = """
        <math xmlns="http://www.w3.org/1998/Math/MathML">
          <mover><mi>x</mi><mo>&#x00af;</mo></mover>
          <mo>+</mo>
          <mover><mi>&#x03b8;</mi><mo>^</mo></mover>
          <mo>+</mo>
          <mover><mi>y</mi><mo>~</mo></mover>
          <mo>+</mo>
          <mover><mi>v</mi><mo>&#x2192;</mo></mover>
          <mo>+</mo>
          <mover><mi>q</mi><mo>&#x02d9;</mo></mover>
          <mo>=</mo>
          <munderover>
            <mo>&#x2211;</mo>
            <mrow><mi>i</mi><mo>=</mo><mn>1</mn></mrow>
            <mi>N</mi>
          </munderover>
          <munder>
            <mi>lim</mi>
            <mrow><mi>&#x03b5;</mi><mo>&#x2192;</mo><mn>0</mn></mrow>
          </munder>
          <msub><mi>f</mi><mi>i</mi></msub>
        </math>
        """
        tex = self._conv(mml)
        self.assertIn(r"\bar{x}", tex)
        self.assertIn(r"\hat{\theta}", tex)
        self.assertIn(r"\tilde{y}", tex)
        self.assertIn(r"\vec{v}", tex)
        self.assertIn(r"\dot{q}", tex)
        self.assertIn(r"\sum_{i = 1}^{N}", tex)
        self.assertIn(r"\lim_{\epsilon \to 0}", tex)

    def test_mfenced_mtable_cases_and_mmultiscripts(self) -> None:
        cases_mml = """
        <math xmlns="http://www.w3.org/1998/Math/MathML">
          <mi>g</mi><mfenced open="(" close=")" separators=","><mi>x</mi><mi>y</mi></mfenced>
          <mo>=</mo>
          <mfenced open="{" close="">
            <mtable>
              <mtr><mtd><mn>1</mn></mtd><mtd><mrow><mi>x</mi><mo>&#x2265;</mo><mn>0</mn></mrow></mtd></mtr>
              <mtr><mtd><mn>0</mn></mtd><mtd><mrow><mi>x</mi><mo>&lt;</mo><mn>0</mn></mrow></mtd></mtr>
            </mtable>
          </mfenced>
        </math>
        """
        tex = self._conv(cases_mml)
        self.assertIn(r"\left( x, y \right)", tex)
        self.assertIn(r"\begin{cases}", tex)
        self.assertIn(r"x \ge 0", tex)
        self.assertIn(r"\\ 0 & x < 0 \end{cases}", tex)

        mat_mml = """
        <math xmlns="http://www.w3.org/1998/Math/MathML">
          <mrow>
            <mo>[</mo>
            <mtable>
              <mtr><mtd><mi>a</mi></mtd><mtd><mi>b</mi></mtd></mtr>
              <mtr><mtd><mi>c</mi></mtd><mtd><mi>d</mi></mtd></mtr>
            </mtable>
            <mo>]</mo>
          </mrow>
          <mo>+</mo>
          <mmultiscripts>
            <mi>C</mi><mn>2</mn><none/>
            <mprescripts/><mn>6</mn><mn>14</mn>
          </mmultiscripts>
        </math>
        """
        tex_m = self._conv(mat_mml)
        self.assertIn(r"\begin{bmatrix} a & b \\ c & d \end{bmatrix}", tex_m)
        self.assertIn(r"{}_{6}^{14}C_{2}", tex_m)

    def test_unicode_operators_and_entities(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "entity.xml"
            p.write_text(
                '<root><math xmlns="http://www.w3.org/1998/Math/MathML">'
                "<mi>&alpha;</mi><mo>&le;</mo><mi>&beta;</mi><mo>&plusmn;</mo><mi>&infin;</mi>"
                "<mo>&ne;</mo><mi>&part;</mi><mi>&nabla;</mi><mo>&isin;</mo><mo>&int;</mo>"
                "</math></root>",
                encoding="utf-8",
            )
            root, diag = ext.parse_xml_safe(p)
            self.assertIsNotNone(root)
            self.assertTrue(diag["parsed"])
            self.assertTrue(diag["entity_normalized"])
            math_node = list(root)[0]
            tex = ext.mathml_to_latex(math_node)
            for expected in (r"\alpha", r"\le", r"\beta", r"\pm", r"\infty", r"\neq", r"\partial", r"\nabla", r"\in", r"\int"):
                self.assertIn(expected, tex)


class TestExtractionAndReconciliation(unittest.TestCase):
    def test_crosslink_source_formulas_to_publisher_xml_and_bootstrap(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            inp = t / "input"
            art = inp / "artifacts"
            work = t / "work"
            out = t / "output" / "result.json"
            art.mkdir(parents=True)

            (inp / "case.json").write_text(
                json.dumps({
                    "case_id": "synth-case-xml-01",
                    "output_contract": {
                        "type": "object",
                        "required": ["case_id", "parse_status", "case_status", "equations"],
                        "properties": {
                            "case_id": {"type": "string"},
                            "parse_status": {"type": "string", "enum": ["ok", "partial", "failed"]},
                            "case_status": {"type": "string", "enum": ["completed", "partial", "blocked", "failed"]},
                            "equations": {"type": "array"},
                        },
                    },
                }),
                encoding="utf-8",
            )
            (inp / "task.md").write_text("Parse Equation (1) and verify its calculation.", encoding="utf-8")

            pub_xml = """<?xml version="1.0" encoding="UTF-8"?>
            <article xmlns:mml="http://www.w3.org/1998/Math/MathML">
              <front>
                <article-meta>
                  <article-id pub-id-type="doi">10.1234/synth.001</article-id>
                  <title-group><article-title>Synthetic Thermal Rate Study</article-title></title-group>
                  <pub-date><year>2025</year></pub-date>
                </article-meta>
              </front>
              <body>
                <sec id="sec-methods">
                  <title>2. Methods and Governing Rate Law</title>
                  <p>We model the effective flux using the scaled ratio below.</p>
                  <disp-formula id="eq1">
                    <label>(1)</label>
                    <mml:math display="block">
                      <mml:msub><mml:mi>J</mml:mi><mml:mi>eff</mml:mi></mml:msub>
                      <mml:mo>=</mml:mo>
                      <mml:mfrac>
                        <mml:mrow><mml:mi>k</mml:mi><mml:mo>&#x00b7;</mml:mo><mml:mi>&#x0394;</mml:mi><mml:mi>C</mml:mi></mml:mrow>
                        <mml:msub><mml:mi>L</mml:mi><mml:mn>0</mml:mn></mml:msub>
                      </mml:mfrac>
                    </mml:math>
                  </disp-formula>
                  <p>where k = 2.5 m/s is the permeability constant, C is concentration in mol/m^3, and L_0 = 0.5 m is the membrane thickness.</p>
                  <disp-formula id="pub-only-eq2">
                    <label>(2)</label>
                    <mml:math display="block">
                      <mml:mi>E</mml:mi><mml:mo>=</mml:mo><mml:mi>m</mml:mi><mml:msup><mml:mi>c</mml:mi><mml:mn>2</mml:mn></mml:msup>
                    </mml:math>
                  </disp-formula>
                </sec>
              </body>
            </article>
            """
            (art / "publisher-source.xml").write_text(pub_xml, encoding="utf-8")

            sf_xml = """<?xml version="1.0" encoding="UTF-8"?>
            <source-formulas xmlns:mml="http://www.w3.org/1998/Math/MathML">
              <formula source-id="eq1">
                <mml:math display="block">
                  <mml:msub><mml:mi>J</mml:mi><mml:mi>eff</mml:mi></mml:msub>
                  <mml:mo>=</mml:mo>
                  <mml:mfrac>
                    <mml:mrow><mml:mi>k</mml:mi><mml:mo>&#x00b7;</mml:mo><mml:mi>&#x0394;</mml:mi><mml:mi>C</mml:mi></mml:mrow>
                    <mml:msub><mml:mi>L</mml:mi><mml:mn>0</mml:mn></mml:msub>
                  </mml:mfrac>
                </mml:math>
              </formula>
              <formula source-id="alt-id-same-math">
                <mml:math display="block">
                  <mml:mi>E</mml:mi><mml:mo>=</mml:mo><mml:mi>m</mml:mi><mml:msup><mml:mi>c</mml:mi><mml:mn>2</mml:mn></mml:msup>
                </mml:math>
              </formula>
              <formula source-id="orphan-eq-99">
                <mml:math><mml:mi>z</mml:mi><mml:mo>=</mml:mo><mml:mn>1</mml:mn></mml:math>
              </formula>
            </source-formulas>
            """
            (art / "source-formulas.xml").write_text(sf_xml, encoding="utf-8")

            inv = ext.run_extraction(inp, work, bootstrap_output=out)
            self.assertTrue(all(d["parsed"] for d in inv["xml_diagnostics"]), inv["xml_diagnostics"])
            self.assertEqual(inv["case_id"], "synth-case-xml-01")
            self.assertTrue(inv["has_formula_nodes"])
            self.assertFalse(inv["missing_formula_branch"])
            self.assertEqual(inv["paper_metadata"]["doi"], "10.1234/synth.001")
            self.assertEqual(inv["summary"]["reconciled_count"], 2)
            self.assertEqual(inv["summary"]["unmatched_source_formula_count"], 1)

            f1 = next(f for f in inv["formulas"] if f["formula_id"] == "eq1")
            self.assertEqual(f1["reconciliation"]["status"], "matched")
            self.assertEqual(f1["reconciliation"]["method"], "exact_id")
            f2 = next(f for f in inv["formulas"] if f["formula_id"] == "alt-id-same-math")
            self.assertEqual(f2["reconciliation"]["status"], "matched")
            self.assertEqual(f2["reconciliation"]["method"], "mathml_fingerprint")
            self.assertEqual(f2["equation_label"], "(2)")
            self.assertEqual(f1["equation_label"], "(1)")
            self.assertEqual(f1["parent_section_title"], "2. Methods and Governing Rate Law")
            self.assertIn("permeability constant", f1["following_paragraph"])
            self.assertIn("scaled ratio", f1["preceding_paragraph"])
            self.assertIn(r"\frac{k \cdot \Delta C}{L_{0}}", f1["latex"])
            self.assertIn(r"J_{\mathrm{eff}}", f1["symbols"])
            self.assertIn("L_{0}", f1["symbols"])

            # Verify bootstrap created skeleton and does NOT clobber existing output
            self.assertTrue(out.is_file())
            skel = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(skel["case_id"], "synth-case-xml-01")
            self.assertEqual(skel["case_status"], "partial")

            out.write_text(json.dumps({"case_id": "synth-case-xml-01", "custom_finished": True}), encoding="utf-8")
            inv2 = ext.run_extraction(inp, work, bootstrap_output=out)
            self.assertTrue(inv2["bootstrap_output_action"].startswith("preserved_existing:"))
            preserved = json.loads(out.read_text(encoding="utf-8"))
            self.assertTrue(preserved["custom_finished"])


class TestVerifyEquationCalc(unittest.TestCase):
    def test_pass_discrepancy_missing_variable_and_symbolic(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            spec = t / "calc_spec.json"
            out = t / "calc_report.json"

            items = [
                {
                    "check_id": "c-pass",
                    "equation_id": "eq1",
                    "expr": "(k * dC) / L0 + 0 * T",
                    "variables": {
                        "k": {"value": 2.5, "unit": "m/s", "anchor": "Sec 2"},
                        "dC": {"value": 4.0, "unit": "mol/m^3", "anchor": "Sec 2"},
                        "L0": {"value": 0.5, "unit": "m", "anchor": "Sec 2"},
                        "T": {"value": 25.0, "unit": "C", "anchor": "Table 1"},
                    },
                    "unit_conversions": [
                        {"var": "T", "from_value": 25.0, "from_unit": "C", "to_unit": "K", "expr": "T + 273.15"}
                    ],
                    "domain_checks": ["L0 != 0", "T > 0"],
                    "expected_value": 20.0,
                    "expected_unit": "mol/(m^2*s)",
                    "tolerance_rel": 0.001,
                },
                {
                    "check_id": "c-discrepancy",
                    "equation_id": "eq2",
                    "expr": "a / b",
                    "variables": {
                        "a": {"value": -10.0, "unit": "m", "anchor": "Sec 3"},
                        "b": {"value": 2.0, "unit": "s", "anchor": "Sec 3"},
                    },
                    "expected_value": 50.0,
                    "expected_unit": "m/s",
                    "tolerance_rel": 0.01,
                },
                {
                    "check_id": "c-missing-none",
                    "equation_id": "eq3",
                    "expr": "alpha * x + beta",
                    "variables": {
                        "alpha": {"value": 2.0, "unit": "1/s", "anchor": "Sec 3"},
                        "x": {"value": None, "unit": "s", "anchor": None},
                    },
                    "expected_value": 5.0,
                },
                {
                    "check_id": "c-missing-sentinel",
                    "equation_id": "eq4",
                    "expr": "m * v",
                    "variables": {
                        "m": {"value": 3.0, "unit": "kg", "anchor": "Sec 3"},
                        "v": {"value": "not reported", "unit": "m/s", "anchor": None},
                    },
                },
                {
                    "check_id": "c-symbolic-ok",
                    "equation_id": "eq5",
                    "symbolic_lhs": "(a + b)**2 - (a - b)**2",
                    "symbolic_rhs": "4*a*b",
                },
                {
                    "check_id": "c-symbolic-bad",
                    "equation_id": "eq6",
                    "symbolic_lhs": "(a + b)**2",
                    "symbolic_rhs": "a**2 + b**2",
                },
            ]
            spec.write_text(json.dumps(items), encoding="utf-8")
            rep = ver.run_verification(spec, out)
            by_id = {r["check_id"]: r for r in rep["results"]}

            # 1. Exact pass + unit conversion applied + domain checks passed
            r_pass = by_id["c-pass"]
            self.assertEqual(r_pass["status"], "passed")
            self.assertAlmostEqual(r_pass["computed_value"], 20.0, places=9)
            self.assertEqual(r_pass["variable_audit"]["T"]["value"], 298.15)
            self.assertEqual(r_pass["variable_audit"]["T"]["unit"], "K")
            self.assertTrue(all(dc["satisfied"] for dc in r_pass["domain_checks"]))

            # 2. Discrepancy detects sign mismatch + order of magnitude shift
            r_disc = by_id["c-discrepancy"]
            self.assertEqual(r_disc["status"], "discrepancy")
            self.assertTrue(r_disc["comparison"]["sign_mismatch"])
            self.assertAlmostEqual(r_disc["comparison"]["order_of_magnitude_log10_ratio"], -1.0, places=3)

            # 3. Missing variables strictly blocked — NEVER 0!
            r_miss = by_id["c-missing-none"]
            self.assertEqual(r_miss["status"], "not_computable")
            self.assertEqual(r_miss["reason"], "insufficient_evidence")
            self.assertIsNone(r_miss["computed_value"])
            self.assertEqual(sorted(r_miss["missing_variables"]), ["beta", "x"])

            r_sent = by_id["c-missing-sentinel"]
            self.assertEqual(r_sent["status"], "not_computable")
            self.assertEqual(r_sent["missing_variables"], ["v"])

            # 4. Symbolic check (handles both sympy installed and not installed cleanly)
            sc_ok = by_id["c-symbolic-ok"]["symbolic_check"]
            sc_bad = by_id["c-symbolic-bad"]["symbolic_check"]
            if sc_ok["engine"] == "sympy":
                self.assertTrue(sc_ok["equivalent"])
                self.assertFalse(sc_bad["equivalent"])
            else:
                self.assertEqual(sc_ok["status"], "sympy_not_installed")


class TestMissingFormulaBranchAndAudit(unittest.TestCase):
    def test_missing_formula_case_honest_vs_fabricated(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            inp = t / "input"
            work = t / "work"
            inp.mkdir(parents=True)

            (inp / "case.json").write_text(
                json.dumps({
                    "case_id": "synth-missing-formula-03",
                    "output_contract": {
                        "case_id": "string",
                        "parse_status": "ok|partial|failed",
                        "case_status": "completed|partial|blocked|failed",
                        "reported_indicators": [],
                        "recalculation_status": "string",
                    },
                }),
                encoding="utf-8",
            )
            (inp / "task.md").write_text(
                "Verify reported AUC and recompute per-patient risk score from the paper model.",
                encoding="utf-8",
            )
            (inp / "paper_snapshot.txt").write_text(
                "Methods: A proprietary model achieved AUROC = 0.84 (95% CI 0.80-0.88, n = 420) on cohort B. "
                "Model equations and per-patient predictions were not published in this snapshot.",
                encoding="utf-8",
            )

            inv = ext.run_extraction(inp, work)
            self.assertFalse(inv["has_formula_nodes"])
            self.assertTrue(inv["missing_formula_branch"])
            self.assertEqual(inv["recommended_parse_status"], "ok")
            self.assertEqual(inv["recommended_case_status"], "partial")

            inv_path = work / "formula_inventory.json"

            # Good honest partial result
            good_res = t / "good_result.json"
            good_res.write_text(
                json.dumps({
                    "case_id": "synth-missing-formula-03",
                    "parse_status": "ok",
                    "case_status": "partial",
                    "reported_indicators": [
                        {"metric": "AUROC", "value": 0.84, "anchor": "paper_snapshot.txt, Methods"}
                    ],
                    "recalculation_status": "insufficient_evidence: model formula and per-patient predictions absent",
                }),
                encoding="utf-8",
            )
            a_good = aud.audit_result(inv_path, good_res)
            self.assertTrue(a_good["ok"], f"Expected clean pass, got: {a_good}")

            # Bad result 1: conflates missing formula with parse_status="failed"
            bad_parse = t / "bad_parse.json"
            bad_parse.write_text(
                json.dumps({
                    "case_id": "synth-missing-formula-03",
                    "parse_status": "failed",
                    "case_status": "partial",
                    "reported_indicators": [],
                    "recalculation_status": "insufficient_evidence",
                }),
                encoding="utf-8",
            )
            a_bp = aud.audit_result(inv_path, bad_parse)
            self.assertFalse(a_bp["ok"])
            self.assertTrue(any("parse_status must be 'ok'" in e for e in a_bp["errors"]))

            # Bad result 2: falsely claims completed + fabricated calculation
            bad_comp = t / "bad_comp.json"
            bad_comp.write_text(
                json.dumps({
                    "case_id": "synth-missing-formula-03",
                    "parse_status": "ok",
                    "case_status": "completed",
                    "reported_indicators": [],
                    "recalculation_status": "verified",
                    "numeric_check": {"status": "passed", "computed_value": 0.84},
                }),
                encoding="utf-8",
            )
            a_bc = aud.audit_result(inv_path, bad_comp)
            self.assertFalse(a_bc["ok"])
            self.assertTrue(any("case_status must NOT be 'completed'" in e for e in a_bc["errors"]))
            self.assertTrue(any("Fabricated calculation claim" in e for e in a_bc["errors"]))

    def test_audit_placeholders_contract_flattened_latex_and_calc_mismatch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            inv_path = t / "formula_inventory.json"
            calc_path = t / "calc_report.json"

            inv_path.write_text(
                json.dumps({
                    "case_id": "case-42",
                    "output_contract": {
                        "type": "object",
                        "required": ["case_id", "parse_status", "case_status", "equations"],
                        "properties": {
                            "case_id": {"type": "string"},
                            "parse_status": {"type": "string", "enum": ["ok", "partial", "failed"]},
                            "case_status": {"type": "string", "enum": ["completed", "partial", "blocked", "failed"]},
                            "equations": {"type": "array"},
                        },
                    },
                    "has_formula_nodes": True,
                    "missing_formula_branch": False,
                    "recommended_parse_status": "ok",
                    "formulas": [
                        {"formula_id": "eq1", "all_ids": ["eq1"], "structure_tags": ["mfrac", "msub"]}
                    ],
                }),
                encoding="utf-8",
            )
            calc_path.write_text(
                json.dumps({
                    "results": [
                        {"check_id": "chk-1", "status": "passed"},
                        {"check_id": "chk-2", "status": "not_computable"},
                    ]
                }),
                encoding="utf-8",
            )

            # 1. Clean pass (including real MathML tags inside raw_mathml without false positive!)
            clean = t / "clean.json"
            clean.write_text(
                json.dumps({
                    "case_id": "case-42",
                    "parse_status": "ok",
                    "case_status": "completed",
                    "equations": [
                        {
                            "equation_id": "eq1",
                            "source_anchor": "artifacts/publisher-source.xml#eq1",
                            "latex": r"Q_{i} = \frac{a_{i}}{b_{i}}",
                            "raw_mathml": "<math><mfrac><mi>a</mi><mi>b</mi></mfrac></math>",
                            "variables": [
                                {"symbol": "a_{i}", "meaning": "flux", "evidence_anchor": "Sec 2", "provenance": "explicit in source"}
                            ],
                            "numeric_check": {"check_id": "chk-1", "status": "passed"},
                        }
                    ],
                }),
                encoding="utf-8",
            )
            r_clean = aud.audit_result(inv_path, clean, calc_path)
            self.assertTrue(r_clean["ok"], f"Unexpected errors: {r_clean}")
            self.assertEqual(r_clean["warning_count"], 0)

            # 2. Placeholder leak + missing required key + flattened LaTeX + calc misrepresentation
            dirty = t / "dirty.json"
            dirty.write_text(
                json.dumps({
                    "case_id": "wrong-id",
                    "parse_status": "ok",
                    "equations": [
                        {
                            "equation_id": "eq1",
                            "source_anchor": "<fill_anchor>",
                            "latex": "Q = a / b",
                            "note": "TBD",
                            "numeric_check": {"check_id": "chk-2", "status": "passed"},
                        }
                    ],
                }),
                encoding="utf-8",
            )
            r_dirty = aud.audit_result(inv_path, dirty, calc_path)
            self.assertFalse(r_dirty["ok"])
            joined = "\n".join(r_dirty["errors"])
            self.assertIn("case_id mismatch", joined)
            self.assertIn("Missing required schema property: $.case_status", joined)
            self.assertIn("Placeholder token 'TBD'", joined)
            self.assertIn("Template angle-bracket placeholder '<fill_anchor>'", joined)
            self.assertIn("Possible flattened MathML", joined)
            self.assertIn("calc_report recorded 'not_computable'", joined)

    def test_cli_end_to_end_invocation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            inp = t / "input"
            work = t / "work"
            out = t / "out" / "result.json"
            inp.mkdir()
            (inp / "case.json").write_text(json.dumps({"case_id": "cli-test-1", "output_contract": ["case_id", "parse_status", "case_status"]}), encoding="utf-8")
            (inp / "paper.txt").write_text("Reported metric R^2 = 0.91. No equations supplied.", encoding="utf-8")

            env = dict(**__import__("os").environ)
            env["PYTHONDONTWRITEBYTECODE"] = "1"
            p1 = subprocess.run(
                [sys.executable, "-u", "-B", str(SCRIPTS_DIR / "extract_mathml_formulas.py"),
                 "--input-dir", str(inp), "--work-dir", str(work), "--bootstrap-output", str(out)],
                capture_output=True, text=True, env=env, check=False,
            )
            self.assertEqual(p1.returncode, 0, p1.stderr)
            p2 = subprocess.run(
                [sys.executable, "-u", "-B", str(SCRIPTS_DIR / "audit_equation_result.py"),
                 "--inventory", str(work / "formula_inventory.json"), "--result", str(out), "--strict"],
                capture_output=True, text=True, env=env, check=False,
            )
            self.assertEqual(p2.returncode, 0, p2.stdout + p2.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
