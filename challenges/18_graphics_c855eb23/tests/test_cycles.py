"""Synthetic-only integration tests; never reads official or user case files."""
from __future__ import annotations

import copy
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from decimal import Decimal
from pathlib import Path

import sys
sys.dont_write_bytecode = True

PKG = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PKG))
from _battery import Blocked, compute, unit_to_specific, from_specific
from _contract import Context, _StdlibSchemaValidator, exact_json, loads, read_json


class Fixture:
    def __init__(self, root):
        self.root = Path(root)
        self.inputs = self.root / "inputs"
        self.inputs.mkdir()
        self.output = self.root / "out"
        (self.inputs / "task.md").write_text("Synthetic test task only; explicit test contract.\n", encoding="utf-8")
        schema = {"type": "object", "required": ["parse_status", "case_status", "figure", "capacity"], "properties": {"parse_status": {"enum": ["ok", "partial", "failed"]}, "case_status": {"enum": ["completed", "partial", "blocked", "failed"]}, "figure": {"type": "object", "required": ["file", "width_mm"], "properties": {"file": {"const": "figure.svg"}, "width_mm": {"type": "number"}}, "additionalProperties": False}, "capacity": {"type": "array", "items": {"type": "object"}}}, "additionalProperties": False}
        case = {"output_contract": {"schema": schema, "figure": "figure.svg", "result": "result.json"}, "resources": [{"kind": "tool", "name": "synthetic_test_only"}]}
        design = {"mass": {"value": 2, "unit": "mg"}, "cycles": {"include": [0, 1]}, "figures": {"width_mm": 120}}
        case["case_id"] = "SYNTHETIC-BATTERY-CASE"
        schema["required"].append("case_id")
        schema["properties"]["case_id"] = {"type": ["string", "integer"]}
        self.case_path = self.inputs / "case.json"
        self.case_path.write_text(json.dumps(case), encoding="utf-8")
        self.design_path = self.inputs / "design.json"
        self.design_path.write_text(json.dumps(design), encoding="utf-8")
        self.csv_path = self.inputs / "synthetic.csv"
        self.write_csv()
        evidence = {}
        for section in ("csv", "columns", "identity", "steps", "stages", "completion", "capacity", "mass", "cycles", "retention", "efficiency", "plot"):
            evidence[section] = {"source": "design", "pointer": "", "explanation": "Synthetic test fixture declares this explicitly; not a platform mapping."}
        self.cfg = {
            "schema_version": "battery-cycles/1",
            "csv": {"encoding": "utf-8", "delimiter": ",", "decimal": ".", "missing": ["", "NA"], "trim": True},
            "columns": {"cycle": "Cycle", "step": "Step", "voltage": {"column": "Voltage", "unit": "V"}, "series": None, "stage": None, "segment": None, "complete": None, "sequence": "Sequence", "capacity": {"column": "Capacity", "unit": "mAh"}},
            "identity": {"kind": "single_cell", "single_series": "synthetic-cell", "no_hidden_replicates": True},
            "steps": {"charge": ["CC Charge"], "discharge": ["CC Discharge"], "ignore": ["Rest"]},
            "stages": None,
            "completion": {"mode": "declared_complete", "complete_values": [], "incomplete_values": []},
            "capacity": {"layout": "shared", "recording": "phase_counter", "sign": {"charge": 1, "discharge": 1}, "phase_metric": "last_minus_first", "segment_merge": "reject_multiple", "curve_origin": "subtract_first"},
            "mass": {"value": 2, "unit": "mg"},
            "cycles": {"include": [0, 1], "counter": {"mode": "offset", "offset": 1, "order": "numeric", "ordinal_start": 1}, "targets": [2], "target_space": "display", "validity": "both_phases", "incomplete": "omit_metrics"},
            "retention": {"phase": "discharge", "baseline_raw": 0, "factor": 100, "unit": "%"},
            "efficiency": {"numerator": "discharge", "denominator": "charge", "factor": 100, "unit": "%"},
            "plot": {"width_mm": 120, "panels": ["curves", "capacity", "retention", "efficiency"], "capacity_phases": ["charge", "discharge"], "capacity_unit": "mAh/g", "curve_capacity_unit": "mAh/g", "voltage_unit": "V", "precision": 4, "title": "Synthetic test only — not measured data", "font_family": "DejaVu Sans"},
            "runtime": {"input_root": str(self.inputs), "case": str(self.case_path), "task": str(self.inputs / "task.md"), "design": str(self.design_path), "resources_pointer": "/resources", "resource_bindings": {"/resources/0": {"paths": [], "review": "Synthetic tool declaration; no data resource.", "available": True}}},
            "contract": {"source_pointer": "/output_contract", "schema_pointer": "/schema", "figure_pointer": "/figure", "result_pointer": "/result", "fields": {"/parse_status": {"report": "/parse_status"}, "/case_status": {"report": "/case_status"}, "/figure/file": {"report": "/figure/file"}, "/figure/width_mm": {"report": "/figure/width_mm"}, "/capacity": {"report": "/audit/metrics"}}},
            "adaptation": {"design_coverage": {k: "Synthetic fixture declares this key for an isolated test; never a platform inference." for k in design}, "evidence": evidence},
        }
        self.cfg["contract"]["fields"]["/case_id"] = {"report": "/case_id"}
        self.cfg_path = self.root / "requirements.json"
        self.write_config()

    def write_config(self):
        self.cfg_path.write_text(json.dumps(self.cfg, ensure_ascii=False), encoding="utf-8")

    def write_csv(self, final_discharge="16"):
        rows = ["Cycle,Step,Voltage,Capacity,Sequence"]
        n = 0
        for cycle, phase, records in ((0, "CC Charge", ("0", "10", "20")), (0, "CC Discharge", ("0", "8", "16")), (1, "CC Charge", ("0", "10", "20")), (1, "CC Discharge", ("0", "8", final_discharge))):
            for i, value in enumerate(records):
                n += 1
                voltage = ("3.0", "3.7", "4.2")[i] if phase == "CC Charge" else ("4.2", "3.6", "2.8")[i]
                rows.append(f"{cycle},{phase},{voltage},{value},{n}")
        self.csv_path.write_text("\n".join(rows) + "\n", encoding="utf-8")

    def config_context(self):
        return Context(copy.deepcopy(self.cfg), self.csv_path, self.cfg_path, self.output)


class BatteryCycleTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="battery-synthetic-")
        self.fixture = Fixture(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def test_full_cli_output_is_contract_bound_and_exact(self):
        f = self.fixture
        before = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in f.inputs.iterdir() if p.is_file()}
        f.output.mkdir()  # Real runtimes may pre-create an empty output mount.
        command = [sys.executable, "-u", "-B", str(PKG / "plot_cycles.py"), str(f.csv_path), str(f.cfg_path), str(f.output)]
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        proc = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", env=env, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual({p.name for p in f.output.iterdir()}, {"figure.svg", "result.json"})
        result = json.loads((f.output / "result.json").read_text(encoding="utf-8"), parse_float=Decimal)
        self.assertEqual(result["case_id"], "SYNTHETIC-BATTERY-CASE")
        self.assertEqual(result["parse_status"], "ok")
        self.assertEqual(result["case_status"], "completed")
        self.assertEqual(result["capacity"][1]["display_cycle"], 2)
        self.assertEqual(result["capacity"][1]["phases"]["charge"]["capacity_mAh_g"], Decimal("10000"))
        self.assertEqual(result["capacity"][1]["phases"]["discharge"]["capacity_mAh_g"], Decimal("8000"))
        self.assertEqual(result["capacity"][1]["retention"]["value"], Decimal("100"))
        self.assertEqual(result["capacity"][1]["efficiency"]["value"], Decimal("80"))
        svg = ET.parse(f.output / "figure.svg").getroot()
        self.assertEqual(svg.tag.rsplit("}", 1)[-1], "svg")
        all_text = " ".join(x.text or "" for x in svg.iter())
        self.assertIn("source_row_ledger", all_text)
        self.assertIn("not_performed_by_script", all_text)
        after = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in f.inputs.iterdir() if p.is_file()}
        self.assertEqual(before, after)

    def test_missing_actual_case_id_is_not_fabricated(self):
        f = self.fixture
        case = json.loads(f.case_path.read_text(encoding="utf-8"))
        del case["case_id"]
        f.case_path.write_text(json.dumps(case), encoding="utf-8")
        with self.assertRaisesRegex(Blocked, "case_id is missing"):
            f.config_context()

    def test_integer_case_id_type_is_preserved(self):
        f = self.fixture
        case = json.loads(f.case_path.read_text(encoding="utf-8"))
        case["case_id"] = 731
        f.case_path.write_text(json.dumps(case), encoding="utf-8")
        report = compute(f.csv_path, f.cfg)
        report["figure"] = {"file": "figure.svg", "width_mm": Decimal(120)}
        result = f.config_context().bind(report)
        self.assertEqual(result["case_id"], 731)
        self.assertIs(type(result["case_id"]), int)

    def test_mismatching_report_case_id_is_rejected(self):
        f = self.fixture
        report = compute(f.csv_path, f.cfg)
        report["case_id"] = "wrong-synthetic-case"
        with self.assertRaisesRegex(Blocked, "case_id does not match"):
            f.config_context().bind(report)

    def test_case_id_binding_must_be_present(self):
        f = self.fixture
        del f.cfg["contract"]["fields"]["/case_id"]
        report = compute(f.csv_path, f.cfg)
        report["figure"] = {"file": "figure.svg", "width_mm": Decimal(120)}
        with self.assertRaisesRegex(Blocked, "bind the actual case_id"):
            f.config_context().bind(report)

    def test_missing_endpoint_is_not_interpolated_and_status_is_partial(self):
        f = self.fixture
        f.write_csv(final_discharge="NA")
        report = compute(f.csv_path, f.cfg)
        self.assertEqual(len(report["audit"]["metrics"]), 2)
        cycle = next(e for e in report["audit"]["metrics"] if e["raw_cycle"] == 1)
        self.assertIsNone(cycle["phases"]["discharge"]["capacity_mAh_g"])
        self.assertIsNone(cycle["efficiency"]["value"])
        self.assertEqual(report["case_status"], "partial")
        self.assertTrue(any(i["code"] == "missing_measurement" for i in report["issues"]))

    def test_cycle_id_reappearance_is_blocked_not_joined(self):
        f = self.fixture
        f.csv_path.write_text("Cycle,Step,Voltage,Capacity,Sequence\n0,CC Charge,3,0,1\n1,CC Charge,3,0,2\n0,CC Discharge,3,0,3\n", encoding="utf-8")
        with self.assertRaisesRegex(Blocked, "reappears"):
            compute(f.csv_path, f.cfg)

    def test_unknown_config_key_is_recorded_in_ignored_keys(self):
        f = self.fixture
        extra = copy.deepcopy(f.cfg)
        extra["capacity"]["guess_reset"] = True
        extra["organizer_meta"] = "preserved"
        report = compute(f.csv_path, extra)
        self.assertIn("capacity.guess_reset", report["ignored_keys"])
        self.assertIn("organizer_meta", report["ignored_keys"])
        self.assertEqual(report["case_status"], "completed")

    def test_output_inside_input_tree_is_rejected_and_no_input_changed(self):
        f = self.fixture
        before = hashlib.sha256(f.csv_path.read_bytes()).hexdigest()
        with self.assertRaisesRegex(Blocked, "inside inputs"):
            Context(copy.deepcopy(f.cfg), f.csv_path, f.cfg_path, f.inputs / "out")
        self.assertEqual(hashlib.sha256(f.csv_path.read_bytes()).hexdigest(), before)

    def test_nonempty_output_directory_preserves_unrelated_files(self):
        f = self.fixture
        f.output.mkdir()
        sentinel = f.output / "keep.txt"
        sentinel.write_text("existing", encoding="utf-8")
        command = [sys.executable, "-u", "-B", str(PKG / "plot_cycles.py"), str(f.csv_path), str(f.cfg_path), str(f.output)]
        proc = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"), timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(sentinel.read_text(encoding="utf-8"), "existing")
        self.assertTrue((f.output / "figure.svg").is_file())
        self.assertTrue((f.output / "result.json").is_file())

    def test_decimal_json_keeps_exact_number_token(self):
        rendered = exact_json({"x": Decimal("1.2345678901234567890123")})
        self.assertIn("1.2345678901234567890123", rendered)
        self.assertEqual(json.loads(rendered, parse_float=Decimal)["x"], Decimal("1.2345678901234567890123"))


    def metric(self, raw=1, cfg=None):
        report = compute(self.fixture.csv_path, cfg or self.fixture.cfg)
        return next(e for e in report["audit"]["metrics"] if e["raw_cycle"] == raw)

    def edit_csv(self, transform):
        import csv
        f = self.fixture
        with f.csv_path.open(encoding="utf-8", newline="") as handle:
            records = list(csv.DictReader(handle))
        headers, records = transform(list(records[0]), records)
        with f.csv_path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=headers)
            writer.writeheader()
            writer.writerows(records)

    def test_all_supported_capacity_unit_algebra_round_trips(self):
        pairs = [("mAh", "20", "10000"), ("Ah", "0.02", "10000"), ("C", "72", "10000"), ("mAh/g", "10", "10"), ("Ah/kg", "10", "10"), ("Ah/g", "0.01", "10"), ("mAh/mg", "0.01", "10"), ("C/g", "36", "10")]
        for unit, raw, expected in pairs:
            with self.subTest(unit=unit):
                observed = unit_to_specific(Decimal(raw), unit, Decimal("0.002"))
                self.assertEqual(observed, Decimal(expected))
                self.assertEqual(from_specific(observed, unit, Decimal("0.002")), Decimal(raw))

    def test_specific_capacity_is_not_normalized_by_mass_twice(self):
        f = self.fixture
        f.cfg["columns"]["capacity"]["unit"] = "mAh/g"
        self.assertEqual(self.metric()["phases"]["charge"]["capacity_mAh_g"], Decimal(20))
        self.assertEqual(self.metric()["phases"]["charge"]["capacity_mAh"], Decimal("0.04"))

    def test_microgram_mass_and_millivolt_mapping(self):
        f = self.fixture
        f.cfg["mass"] = {"value": 2000, "unit": "ug"}
        f.cfg["columns"]["voltage"]["unit"] = "mV"
        def change(headers, records):
            for row in records:
                row["Voltage"] = str(Decimal(row["Voltage"]) * 1000)
            return headers, records
        self.edit_csv(change)
        report = compute(f.csv_path, f.cfg)
        self.assertEqual(report["audit"]["mass_g"], Decimal("0.002"))
        self.assertEqual(report["audit"]["segments"][0]["points"][0]["voltage_V"], Decimal(3))
        self.assertEqual(self.metric()["phases"]["charge"]["capacity_mAh_g"], Decimal(10000))

    def test_charge_over_discharge_fraction_is_not_replaced_or_clipped(self):
        f = self.fixture
        f.cfg["efficiency"] = {"numerator": "charge", "denominator": "discharge", "factor": 1, "unit": "fraction"}
        self.assertEqual(self.metric()["efficiency"]["value"], Decimal("1.25"))

    def test_requested_retention_baseline_is_not_first_valid_cycle(self):
        f = self.fixture
        f.write_csv(final_discharge="8")
        f.cfg["retention"]["baseline_raw"] = 1
        self.assertEqual(self.metric(0)["retention"]["value"], Decimal(200))
        self.assertEqual(self.metric(1)["retention"]["value"], Decimal(100))

    def test_zero_baseline_is_missing_ratio_not_zero_measurement(self):
        def change(headers, records):
            records[5]["Capacity"] = "0"
            records[4]["Capacity"] = "0"
            return headers, records
        self.edit_csv(change)
        m = self.metric(0)
        self.assertEqual(m["phases"]["discharge"]["capacity_mAh_g"], 0)
        self.assertEqual(m["efficiency"]["value"], 0)
        self.assertIsNone(self.metric(1)["retention"]["value"])

    def test_available_phase_policy_preserves_measured_charge(self):
        f = self.fixture
        f.write_csv(final_discharge="NA")
        f.cfg["cycles"]["validity"] = "available_phases"
        self.assertEqual(self.metric()["phases"]["charge"]["capacity_mAh_g"], 10000)
        self.assertIsNone(self.metric()["phases"]["discharge"]["capacity_mAh_g"])

    def test_incremental_capacity_sum_and_missing_increment_propagation(self):
        f = self.fixture
        f.cfg["capacity"].update(recording="incremental", phase_metric="sum", curve_origin="recorded")
        self.assertEqual(self.metric()["phases"]["charge"]["capacity_mAh_g"], 15000)
        def change(headers, records):
            records[10]["Capacity"] = "NA"
            return headers, records
        self.edit_csv(change)
        report = compute(f.csv_path, f.cfg)
        discharge = [g for g in report["audit"]["segments"] if g["raw_cycle"] == 1 and g["phase"] == "discharge"][0]
        self.assertIsNone(discharge["points"][-1]["q_mAh_g"])
        self.assertIsNone(discharge["metric_mAh_g"])

    def test_run_counter_uses_previous_record_without_invented_zero(self):
        f = self.fixture
        f.cfg["capacity"].update(recording="run_counter", phase_metric="last_minus_previous", curve_origin="previous_record")
        f.cfg["retention"]["baseline_raw"] = 1
        values = [0, 10, 20, 20, 28, 36, 36, 46, 56, 56, 64, 72]
        def change(headers, records):
            for row, value in zip(records, values):
                row["Capacity"] = str(value)
            return headers, records
        self.edit_csv(change)
        self.assertEqual(self.metric(1)["phases"]["charge"]["capacity_mAh_g"], 10000)
        self.assertEqual(self.metric(1)["efficiency"]["value"], 80)
        self.assertIsNone(self.metric(0)["phases"]["charge"]["capacity_mAh_g"])

    def test_phase_counter_reset_is_not_hidden_by_max(self):
        f = self.fixture
        f.cfg["capacity"].update(phase_metric="max", curve_origin="recorded")
        def change(headers, records):
            records[2]["Capacity"] = "5"
            return headers, records
        self.edit_csv(change)
        with self.assertRaisesRegex(Blocked, "reset"):
            compute(f.csv_path, f.cfg)














    def test_separate_signed_columns_preserve_phase_identity(self):
        f = self.fixture
        f.cfg["capacity"]["layout"] = "separate"
        f.cfg["capacity"]["sign"]["discharge"] = -1
        f.cfg["columns"].pop("capacity")
        f.cfg["columns"].update(charge_capacity={"column": "Qcharge", "unit": "mAh"}, discharge_capacity={"column": "Qdischarge", "unit": "mAh"})
        def change(headers, records):
            headers.remove("Capacity")
            headers += ["Qcharge", "Qdischarge"]
            for row in records:
                q = row.pop("Capacity")
                row["Qcharge"] = q if row["Step"] == "CC Charge" else "inactive"
                row["Qdischarge"] = str(-Decimal(q)) if row["Step"] == "CC Discharge" else "inactive"
            return headers, records
        self.edit_csv(change)
        self.assertEqual(self.metric()["phases"]["discharge"]["capacity_mAh_g"], 8000)
        self.assertEqual(self.metric()["efficiency"]["value"], 80)

    def test_technical_replicates_are_separate_series_not_cycles(self):
        f = self.fixture
        f.cfg["columns"]["series"] = "Cell"
        f.cfg["identity"] = {"kind": "technical_replicates", "single_series": None, "no_hidden_replicates": True}
        def change(headers, records):
            result = []
            for sid, scale in (("replicate-A", 1), ("replicate-B", 2)):
                for row in records:
                    r = dict(row, Cell=sid)
                    r["Capacity"] = str(Decimal(r["Capacity"]) * scale)
                    result.append(r)
            return headers + ["Cell"], result
        self.edit_csv(change)
        report = compute(f.csv_path, f.cfg)
        self.assertEqual(len(report["audit"]["metrics"]), 4)
        self.assertEqual(report["audit"]["series"], ["replicate-A", "replicate-B"])
        self.assertEqual(report["audit"]["metrics"][0]["phases"]["charge"]["capacity_mAh_g"], 10000)
        self.assertEqual(report["audit"]["metrics"][2]["phases"]["charge"]["capacity_mAh_g"], 20000)

    def test_formation_exclusion_is_explicit_and_row_conserving(self):
        f = self.fixture
        f.cfg["columns"]["stage"] = "Stage"
        f.cfg["stages"] = {"include": ["cycling"], "exclude": ["formation"]}
        def change(headers, records):
            result = [dict(row, Stage="cycling") for row in records]
            formation = dict(result[0], Cycle="99", Sequence="0", Stage="formation")
            return headers + ["Stage"], [formation] + result
        self.edit_csv(change)
        report = compute(f.csv_path, f.cfg)
        self.assertEqual(report["audit"]["row_count"], 13)
        self.assertEqual(report["audit"]["included_rows"], 12)
        self.assertEqual(report["audit"]["excluded_rows"], 1)
        self.assertEqual(report["audit"]["row_decisions"][0]["decision"], "stage_excluded")
        self.assertEqual(self.metric()["display_cycle"], 2)

    def test_explicit_completion_marker_excludes_incomplete_metrics(self):
        f = self.fixture
        f.cfg["columns"]["complete"] = "Complete"
        f.cfg["completion"] = {"mode": "column", "complete_values": ["yes"], "incomplete_values": ["no"]}
        def change(headers, records):
            for row in records:
                row["Complete"] = "yes"
            records[-1]["Complete"] = "no"
            return headers + ["Complete"], records
        self.edit_csv(change)
        self.assertIsNone(self.metric()["phases"]["discharge"]["capacity_mAh_g"])
        f.cfg["cycles"]["incomplete"] = "use_recorded"
        self.assertEqual(self.metric()["phases"]["discharge"]["capacity_mAh_g"], 8000)
        self.assertFalse(self.metric()["phases"]["discharge"]["complete"])

    def test_explicit_step_instances_are_aggregated_without_curve_joining(self):
        f = self.fixture
        f.cfg["columns"]["segment"] = "Segment"
        f.cfg["capacity"]["segment_merge"] = "sum"
        f.cfg["cycles"].update(include=[0], targets=[1])
        f.csv_path.write_text("Cycle,Step,Voltage,Capacity,Sequence,Segment\n0,CC Charge,3,0,1,A\n0,CC Charge,4,5,2,A\n0,CC Charge,4,0,3,B\n0,CC Charge,4.2,7,4,B\n0,CC Discharge,4.2,0,5,C\n0,CC Discharge,3,8,6,C\n", encoding="utf-8")
        report = compute(f.csv_path, f.cfg)
        self.assertEqual(len(report["audit"]["segments"]), 3)
        self.assertEqual(report["audit"]["metrics"][0]["phases"]["charge"]["capacity_mAh_g"], 6000)
        f.cfg["capacity"]["segment_merge"] = "reject_multiple"
        with self.assertRaisesRegex(Blocked, "Multiple step segments"):
            compute(f.csv_path, f.cfg)

    def test_unknown_step_and_duplicate_header_are_blocked(self):
        f = self.fixture
        original = f.csv_path.read_text(encoding="utf-8")
        f.csv_path.write_text(original.replace("CC Charge", "ambiguous", 1), encoding="utf-8")
        with self.assertRaisesRegex(Blocked, "Unknown charge/discharge"):
            compute(f.csv_path, f.cfg)
        f.csv_path.write_text(original.replace("Voltage,Capacity", "Voltage,Voltage", 1), encoding="utf-8")
        with self.assertRaisesRegex(Blocked, "duplicated"):
            compute(f.csv_path, f.cfg)

    def test_ordinal_counter_and_display_target_are_exact(self):
        f = self.fixture
        f.cfg["cycles"]["counter"] = {"mode": "ordinal", "offset": 0, "order": "configured", "ordinal_start": 10}
        f.cfg["cycles"].update(include=[1, 0], targets=[10])
        report = compute(f.csv_path, f.cfg)
        self.assertEqual(report["audit"]["target_raw"], [1])
        self.assertEqual(report["audit"]["cycle_map"], [{"raw": 1, "display": 10}, {"raw": 0, "display": 11}])

    def test_decimal_comma_and_column_name_variants_need_explicit_mapping(self):
        f = self.fixture
        original = f.csv_path.read_text(encoding="utf-8").splitlines()
        rows = [line.replace(",", ";").replace(".", ",") for line in original]
        rows[0] = rows[0].replace("Capacity", "specific q")
        f.csv_path.write_text("\n".join(rows) + "\n", encoding="utf-8")
        f.cfg["csv"].update(delimiter=";", decimal=",")
        f.cfg["columns"]["capacity"]["column"] = "specific q"
        self.assertEqual(self.metric()["efficiency"]["value"], 80)

    def test_all_input_json_is_read_not_only_named_files(self):
        f = self.fixture
        (f.inputs / "unused-resource.json").write_text('{"broken":', encoding="utf-8")
        with self.assertRaisesRegex(Blocked, "Invalid JSON"):
            f.config_context()

    def test_resources_must_be_accounted_for_and_available(self):
        f = self.fixture
        f.cfg["runtime"]["resource_bindings"]["/resources/0"]["available"] = False
        with self.assertRaisesRegex(Blocked, "unavailable"):
            f.config_context()
        f.cfg["runtime"]["resource_bindings"] = {}
        with self.assertRaisesRegex(Blocked, "Every actual resource"):
            f.config_context()

    def test_actual_contract_required_fields_are_not_auto_filled(self):
        f = self.fixture
        case = json.loads(f.case_path.read_text(encoding="utf-8"))
        case["output_contract"]["schema"]["required"].append("measurements")
        case["output_contract"]["schema"]["properties"]["measurements"] = {"type": "integer"}
        f.case_path.write_text(json.dumps(case), encoding="utf-8")
        context = f.config_context()
        report = compute(f.csv_path, f.cfg)
        report["figure"] = {"file": "figure.svg", "width_mm": Decimal(120)}
        with self.assertRaisesRegex(Blocked, "does not satisfy"):
            context.bind(report)

    def test_input_hash_snapshot_detects_mutation(self):
        f = self.fixture
        context = f.config_context()
        self.assertTrue(context.unchanged())
        f.csv_path.write_text(f.csv_path.read_text(encoding="utf-8") + "\n", encoding="utf-8")
        self.assertFalse(context.unchanged())

    def test_duplicate_json_keys_nonfinite_and_remote_schema_are_blocked(self):
        for raw in ('{"x":1,"x":2}', '{"x":NaN}', '{"x":Infinity}'):
            with self.subTest(raw=raw), self.assertRaises(Blocked):
                loads(raw)
        f = self.fixture
        case = json.loads(f.case_path.read_text(encoding="utf-8"))
        case["output_contract"]["schema"]["$ref"] = "https://invalid.example/schema.json"
        f.case_path.write_text(json.dumps(case), encoding="utf-8")
        with self.assertRaisesRegex(Blocked, "External JSON Schema"):
            f.config_context()


    def test_binary_nul_input_is_blocked_without_corrupting_source(self):
        f = self.fixture
        (f.inputs / "invalid-text.txt").write_bytes(b"not-text" + bytes([0]))
        with self.assertRaisesRegex(Blocked, "Binary NUL"):
            f.config_context()
        for path in PKG.rglob("*.py"):
            self.assertNotIn(bytes([0]), path.read_bytes())

    def test_excluded_stage_still_supplies_previous_physical_run_counter(self):
        f = self.fixture
        f.cfg["columns"]["stage"] = "Stage"
        f.cfg["stages"] = {"include": ["cycling"], "exclude": ["formation"]}
        f.cfg["capacity"].update(recording="run_counter", phase_metric="last_minus_previous", curve_origin="previous_record")
        def change(headers, records):
            result = [dict(r, Stage="cycling") for r in records[:6]]
            for row, value in zip(result, (0, 10, 20, 20, 28, 36)):
                row["Capacity"] = str(value)
            result.append({"Cycle": "0", "Step": "Rest", "Voltage": "NA", "Capacity": "38", "Sequence": "7", "Stage": "formation"})
            for index, (r, value) in enumerate(zip(records[6:], (38, 48, 58, 58, 66, 74)), start=8):
                row = dict(r, Stage="cycling", Sequence=str(index), Capacity=str(value))
                result.append(row)
            return headers + ["Stage"], result
        self.edit_csv(change)
        self.assertEqual(self.metric()["phases"]["charge"]["capacity_mAh_g"], Decimal("10000"))

    def test_missing_voltage_breaks_actual_requested_curve(self):
        from plot_cycles import draw
        f = self.fixture
        f.cfg["plot"]["panels"] = ["curves"]
        self.edit_csv(lambda h, rs: (h, [dict(r, Voltage=("NA" if r["Sequence"] == "8" else r["Voltage"])) for r in rs]))
        report = compute(f.csv_path, f.cfg)
        target = Path(self.temp.name) / "missing-voltage.svg"
        draw(report, f.cfg, target)
        self.assertEqual(report["case_status"], "partial")
        self.assertEqual(report["verification"]["finite_points"], 5)
        group = next(n for n in ET.parse(target).getroot().iter() if n.attrib.get("id") == "battery-line-1")
        data_paths = [n.attrib["d"] for n in group.iter() if n.tag.endswith("path") and "clip-path" in n.attrib]
        self.assertTrue(data_paths)
        self.assertTrue(all("L" not in d for d in data_paths), data_paths)

    def test_unfittable_title_stays_blocked_instead_of_disabling_bounds(self):
        from plot_cycles import draw
        f = self.fixture
        f.cfg["plot"]["panels"] = ["capacity"]
        f.cfg["plot"]["title"] = "Synthetic excessively long title " * 20
        report = compute(f.csv_path, f.cfg)
        target = Path(self.temp.name) / "must-not-exist.svg"
        with self.assertRaisesRegex(Blocked, "exceeds figure canvas"):
            draw(report, f.cfg, target)
        self.assertFalse(target.exists())
        import matplotlib.pyplot as plt
        plt.close("all")

    def test_flexible_req_json_with_unknown_keys_and_nonempty_outdir(self):
        root = Path(self.temp.name) / "flex_case"
        root.mkdir()
        csv_p = root / "cycler.csv"
        csv_p.write_text(
            "Cycle_Index,Step_Type,Voltage (V),Capacity (mAh),Test_Time (s)\n"
            "1,CC Charge,3.0,0.0,0\n"
            "1,CC Charge,4.2,0.5,100\n"
            "1,Rest,4.18,0.0,110\n"
            "1,CC Discharge,4.15,0.0,120\n"
            "1,CC Discharge,2.8,0.45,220\n"
            "2,CC Charge,3.0,0.0,230\n"
            "2,CC Charge,4.2,0.46,330\n"
            "2,CC Discharge,4.15,0.0,340\n"
            "2,CC Discharge,2.8,0.44,440\n",
            encoding="utf-8",
        )
        req_p = root / "requirements.json"
        req_p.write_text(json.dumps({
            "active_mass_mg": 2.5,
            "target_cycles": [1, 2],
            "retention_base_cycle": 1,
            "capacity_type": "specific_discharge",
            "ce_definition": "discharge/charge",
            "figure_width_mm": 160,
            "png_preview": True,
            "organizer_notes": "unknown metadata must be ignored cleanly",
            "experiment_batch": "B-01",
        }), encoding="utf-8")
        out = root / "out"
        out.mkdir()
        (out / "preexisting.txt").write_text("keep", encoding="utf-8")

        command = [sys.executable, "-u", "-B", str(PKG / "plot_cycles.py"), str(csv_p), str(req_p), str(out)]
        proc = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"), timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual((out / "preexisting.txt").read_text(encoding="utf-8"), "keep")
        self.assertTrue((out / "figure.svg").is_file())
        self.assertTrue((out / "figure.png").is_file())
        res = json.loads((out / "result.json").read_text(encoding="utf-8"), parse_float=Decimal)
        self.assertEqual(res["status"], "completed")
        self.assertEqual(res["case_status"], "completed")
        self.assertEqual(res["parse_status"], "ok")
        self.assertIn("organizer_notes", res["ignored_keys"])
        self.assertIn("experiment_batch", res["ignored_keys"])
        # Cycle 1: 0.5 mAh / 0.0025 g = 200 mAh/g charge; 0.45 / 0.0025 = 180 mAh/g discharge; CE = 90%
        self.assertEqual(res["metrics"][0]["phases"]["charge"]["capacity_mAh_g"], Decimal("200"))
        self.assertEqual(res["metrics"][0]["phases"]["discharge"]["capacity_mAh_g"], Decimal("180"))
        self.assertEqual(res["metrics"][0]["efficiency"]["value"], Decimal("90"))
        self.assertEqual(res["metrics"][0]["retention"]["value"], Decimal("100"))

    def test_chinese_csv_columns_and_header_units_and_reverse_ce(self):
        root = Path(self.temp.name) / "cn_case"
        root.mkdir()
        csv_p = root / "battery_cn.csv"
        csv_p.write_text(
            "圈数,工步,电压(mV),充电容量(uAh),放电容量(uAh),时间(s)\n"
            "1,恒流充电,3000,0,0,0\n"
            "1,恒流充电,4200,400,0,100\n"
            "1,静置,4190,0,0,120\n"
            "1,恒流放电,4150,0,0,130\n"
            "1,恒流放电,2800,0,320,230\n"
            "2,恒流充电,3000,0,0,240\n"
            "2,恒流充电,4200,360,0,340\n"
            "2,恒流放电,4150,0,0,350\n"
            "2,恒流放电,2800,0,320,450\n",
            encoding="utf-8-sig",
        )
        req_p = root / "req.json"
        req_p.write_text(json.dumps({
            "mass_g": 0.002,
            "selected_cycles": [1, 2],
            "baseline_cycle": 1,
            "capacity_type": "discharge",
            "coulombic_efficiency_definition": "charge/discharge",
            "width_cm": 15,
            "title": "CN Synthetic Battery Cycling",
        }), encoding="utf-8")
        out = root / "out"
        command = [sys.executable, "-u", "-B", str(PKG / "plot_cycles.py"), str(csv_p), str(req_p), str(out)]
        proc = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"), timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        res = json.loads((out / "result.json").read_text(encoding="utf-8"), parse_float=Decimal)
        self.assertEqual(res["status"], "completed")
        # 400 uAh = 0.4 mAh / 0.002 g = 200 mAh/g; 320 uAh = 0.32 mAh / 0.002 g = 160 mAh/g; charge/discharge = 125%
        self.assertEqual(res["metrics"][0]["phases"]["charge"]["capacity_mAh_g"], Decimal("200"))
        self.assertEqual(res["metrics"][0]["phases"]["discharge"]["capacity_mAh_g"], Decimal("160"))
        self.assertEqual(res["metrics"][0]["efficiency"]["value"], Decimal("125"))

    def test_flexible_missing_cycle_and_missing_half_cycle_handled_honestly(self):
        root = Path(self.temp.name) / "gap_case"
        root.mkdir()
        csv_p = root / "gaps.csv"
        # Cycle 3 is completely missing; Cycle 4 is missing discharge; header already in mAh g-1
        csv_p.write_text(
            "Cycle,State,Potential (V),Specific_Capacity (mAh g-1)\n"
            "1,Charge,3.0,0\n"
            "1,Charge,4.2,200\n"
            "1,Discharge,4.2,0\n"
            "1,Discharge,2.8,190\n"
            "2,Charge,3.0,0\n"
            "2,Charge,4.2,195\n"
            "2,Discharge,4.2,0\n"
            "2,Discharge,2.8,185\n"
            "4,Charge,3.0,0\n"
            "4,Charge,4.2,188\n"
            "5,Charge,3.0,0\n"
            "5,Charge,4.2,182\n"
            "5,Discharge,4.2,0\n"
            "5,Discharge,2.8,175\n",
            encoding="utf-8",
        )
        req_p = root / "req.json"
        req_p.write_text(json.dumps({
            "active_material_mass": 1.5,
            "mass_unit": "mg",
            "charge_discharge_cycles": [1, 3, 5],
            "reference_cycle": 1,
            "capacity_type": "discharge",
            "ce_definition": "discharge/charge",
            "width_in": 6.0,
        }), encoding="utf-8")
        out = root / "out"
        command = [sys.executable, "-u", "-B", str(PKG / "plot_cycles.py"), str(csv_p), str(req_p), str(out)]
        proc = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"), timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        res = json.loads((out / "result.json").read_text(encoding="utf-8"), parse_float=Decimal)
        self.assertEqual(res["status"], "completed")
        self.assertEqual(res["case_status"], "partial")
        self.assertEqual(res["missing_cycles"], [3])
        codes = {i["code"] for i in res["issues"]}
        self.assertIn("cycle_missing", codes)
        self.assertIn("target_cycle_missing", codes)
        # Specific capacity must NOT be divided by mass again
        self.assertEqual(res["metrics"][0]["phases"]["discharge"]["capacity_mAh_g"], Decimal("190"))
        # Cycle 4 discharge must be null, never fabricated
        cyc4 = next(m for m in res["metrics"] if m["raw_cycle"] == 4)
        self.assertIsNone(cyc4["phases"]["discharge"]["capacity_mAh_g"])
        self.assertIsNone(cyc4["efficiency"]["value"])

    def test_stdlib_json_schema_validator_subset_without_jsonschema(self):
        schema = {
            "type": "object",
            "required": ["name", "score", "tags"],
            "properties": {
                "name": {"type": "string", "minLength": 2},
                "score": {"type": "number", "minimum": 0, "maximum": 100},
                "tags": {"type": "array", "minItems": 1, "items": {"enum": ["a", "b"]}},
            },
            "additionalProperties": False,
        }
        v = _StdlibSchemaValidator(schema)
        self.assertEqual(list(v.iter_errors({"name": "ok", "score": Decimal("99.5"), "tags": ["a"]})), [])
        self.assertTrue(list(v.iter_errors({"name": "x", "score": 50, "tags": ["a"]})))
        self.assertTrue(list(v.iter_errors({"name": "ok", "score": True, "tags": ["a"]})))
        self.assertTrue(list(v.iter_errors({"name": "ok", "score": 101, "tags": ["a"]})))
        self.assertTrue(list(v.iter_errors({"name": "ok", "score": 50, "tags": []})))
        self.assertTrue(list(v.iter_errors({"name": "ok", "score": 50, "tags": ["a"], "extra": 1})))


if __name__ == "__main__":
    unittest.main(verbosity=2)
