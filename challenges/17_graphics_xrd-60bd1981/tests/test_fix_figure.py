#!/usr/bin/env python3
"""Memory-only guard tests: no case fixtures, filesystem writes, or real renderer.

Run: PYTHONDONTWRITEBYTECODE=1 python -u -B tests/test_fix_figure.py
The objects below are synthetic unit-test inputs, NOT organizer schema/examples.
"""

import argparse
import contextlib
import copy
import io
import json
from pathlib import Path
import stat
import struct
import subprocess
import sys
import types
import unittest
from unittest.mock import Mock, patch
import zlib

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import fix_figure as guard


def svg(body="", attributes=""):
    return ('<svg xmlns="' + guard.SVG_NS + '" ' + attributes + '>' + body + '</svg>').encode("utf-8")


def chunk(kind, payload):
    return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF)


def memory_png(width=1, height=1):
    # Only structural bytes, consumed in memory; no picture is ever exported.
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
            + chunk(b"IDAT", zlib.compress(b"\0\0\0\0")) + chunk(b"IEND", b""))


def check(field="text", pointer="/value", identity="label", category="sample_name"):
    return {"category": category, "source_pointer": pointer, "element_id": identity,
            "field": field, "evidence": "Synthetic unit assertion only; not a case mapping"}


def memory_bundle():
    source = Path(guard.__file__).resolve().parent.parent / "__memory_source__"
    payload = b"# Memory-only tool placeholder; never executed\n"
    tool = guard.Resource("tools/svg2png.py", source / "tools" / "svg2png.py",
                          len(payload), guard.digest(payload))
    items = {"tools/svg2png.py": tool}
    for name in ("data.json", "figure.svg", "figure.png"):
        items[name] = guard.Resource(name, source / name, 1, name + "-hash")
    raw_svg = svg('<text id="label">valid</text>')
    return guard.Bundle(source, items, {"value": "valid"}, guard.parse_svg(raw_svg), raw_svg, (1, 1)), payload


class MemoryOnly(unittest.TestCase):
    def setUp(self):
        # An accidental unmocked file read/write, subprocess or temporary-file
        # creation fails the tests rather than making a fake case on disk.
        self.stack = contextlib.ExitStack()
        for name in ("pathlib.Path.open", "builtins.open", "tempfile.mkstemp",
                     "tempfile.TemporaryDirectory", "subprocess.run", "os.fdopen",
                     "pathlib.Path.mkdir", "os.replace", "os.unlink"):
            self.stack.enter_context(patch(name, side_effect=AssertionError("Real I/O forbidden in memory tests")))
        self.addCleanup(self.stack.close)

    def blocked(self, code, function, *args):
        with self.assertRaises(guard.Blocked) as caught:
            function(*args)
        self.assertEqual(caught.exception.code, code)


class JsonAndPointers(MemoryOnly):
    def test_unicode_and_null_preserved(self):
        self.assertEqual(guard.strict_json('{"v":"核验","n":null}'.encode("utf-8")), {"v": "核验", "n": None})

    def test_duplicate_key(self):
        self.blocked("duplicate_json_key", guard.strict_json, '{"v":1,"v":2}')

    def test_nested_duplicate_key(self):
        self.blocked("duplicate_json_key", guard.strict_json, '{"v":{"a":1,"a":2}}')

    def test_nonfinite_and_overflow(self):
        for raw in ('NaN', 'Infinity', '-Infinity', '{"v":1e999}'):
            with self.subTest(raw=raw):
                self.blocked("nonfinite_json", guard.strict_json, raw)

    def test_invalid_json_and_encoding(self):
        for raw in ('{"a":}', b"\xff", '{} trailing'):
            with self.subTest(raw=raw):
                self.blocked("invalid_json", guard.strict_json, raw)

    def test_pointer_root_and_empty_member(self):
        value = {"": "blank"}
        self.assertIs(guard.pointer_get(value, ""), value)
        self.assertEqual(guard.pointer_get(value, "/"), "blank")

    def test_pointer_escaped_members(self):
        self.assertEqual(guard.pointer_get({"a/b": {"~": ["item"]}}, "/a~1b/~0/0"), "item")

    def test_pointer_missing_and_scalar(self):
        self.blocked("missing_pointer", guard.pointer_get, {}, "/missing")
        self.blocked("missing_pointer", guard.pointer_get, {"v": 1}, "/v/child")
        self.blocked("missing_pointer", guard.pointer_get, [1], "/2")

    def test_pointer_invalid_syntax(self):
        for pointer in ("v", "/~", "/~2", 1):
            with self.subTest(pointer=pointer):
                self.blocked("invalid_pointer", guard.pointer_get, {}, pointer)

    def test_pointer_no_negative_or_leading_zero_index(self):
        for pointer in ("/-1", "/01", "/-", "/+0"):
            with self.subTest(pointer=pointer):
                self.blocked("invalid_pointer_index", guard.pointer_get, [1, 2], pointer)

    def test_json_output_disallows_nonfinite(self):
        with self.assertRaises(ValueError):
            guard.json_bytes({"v": float("inf")})


class SvgAndPng(MemoryOnly):
    def test_svg_leaf_and_path_parsing(self):
        root = guard.parse_svg(svg('<path id="curve" d="M0 0 L1 1"/><text id="label">valid</text>'))
        self.assertEqual(len(root), 2)

    def test_svg_duplicate_and_empty_id(self):
        for body in ('<g id="x"/><g id="x"/>', '<g id=""/>'):
            self.blocked("duplicate_svg_id", guard.parse_svg, svg(body))

    def test_svg_non_namespaced_or_not_svg(self):
        self.blocked("unsupported_svg_root", guard.parse_svg, b"<svg/>")
        self.blocked("unsupported_svg_root", guard.parse_svg, b"<html/>")

    def test_svg_bad_xml(self):
        self.blocked("invalid_svg", guard.parse_svg, b"<broken>")

    def test_svg_dtd_entity_refused(self):
        self.blocked("unsafe_xml", guard.parse_svg, b'<!DOCTYPE svg [<!ENTITY x "a">]>' + svg())

    def test_svg_embedded_executable_content(self):
        for body in ('<script/>', '<foreignObject/>', '<g onclick="go()"/>'):
            self.blocked("unsafe_svg", guard.parse_svg, svg(body))

    def test_svg_external_resource_refused(self):
        for body in ('<image href="file:///not-read"/>', '<g fill="url(https://invalid.invalid/x)"/>'):
            self.blocked("external_svg_resource", guard.parse_svg, svg(body))

    def test_svg_local_reference_allowed(self):
        root = guard.parse_svg(svg('<defs><clipPath id="c"/></defs><g clip-path="url(#c)"/>'))
        self.assertEqual(len(root), 2)

    def test_svg_css_import_refused(self):
        self.blocked("external_svg_resource", guard.parse_svg, svg('<style>@import "unused";</style>'))

    def test_signature_detects_path_position_and_text_changes(self):
        root = guard.parse_svg(svg('<g transform="translate(1 2)"><path d="M0 0"/></g><text>ok</text>'))
        baseline = guard.svg_signature(root)
        for modify in (lambda r: r[0].set("transform", "translate(2 2)"),
                       lambda r: r[0][0].set("d", "M9 9"),
                       lambda r: setattr(r[1], "text", "bad")):
            updated = copy.deepcopy(root)
            modify(updated)
            self.assertNotEqual(baseline, guard.svg_signature(updated))

    def test_signature_preserves_comments(self):
        first = guard.parse_svg(svg('<!--first--><g/>'))
        second = guard.parse_svg(svg('<!--second--><g/>'))
        self.assertNotEqual(guard.svg_signature(first), guard.svg_signature(second))

    def test_png_structure_in_memory(self):
        self.assertEqual(guard.png_dimensions(memory_png()), (1, 1))

    def test_png_bad_signature_truncated_and_crc(self):
        data = memory_png()
        damaged = bytearray(data)
        damaged[20] ^= 1
        for raw in (b"", b"not PNG", data[:-2], bytes(damaged), data + b"trailing"):
            with self.subTest(length=len(raw)):
                self.blocked("invalid_png", guard.png_dimensions, raw)

    def test_png_zero_size(self):
        self.blocked("invalid_png", guard.png_dimensions, memory_png(width=0))

    def test_png_missing_idat(self):
        data = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)) + chunk(b"IEND", b"")
        self.blocked("invalid_png", guard.png_dimensions, data)


class DeterministicAudit(MemoryOnly):
    def test_exact_string_match(self):
        root = guard.parse_svg(svg('<text id="label">valid</text>'))
        report = guard.audit_fields({"value": "valid"}, root, [check()])
        self.assertEqual(report[0]["verdict"], "match")
        self.assertEqual(report[0]["repair_status"], "not_attempted")

    def test_mismatch_does_not_change_svg_or_data(self):
        raw = svg('<path id="curve" d="M0 0 L1 1"/><text id="label">wrong</text>')
        root = guard.parse_svg(raw)
        data = {"value": "valid"}
        before = guard.svg_signature(root)
        for category in guard.CATEGORIES:
            report = guard.audit_fields(data, root, [check(category=category)])
            self.assertEqual(report[0]["verdict"], "mismatch")
            self.assertEqual(report[0]["observed"], "wrong")
            self.assertEqual(report[0]["expected"], "valid")
        self.assertEqual(guard.svg_signature(root), before)
        self.assertEqual(data, {"value": "valid"})

    def test_whitespace_not_silently_normalized(self):
        root = guard.parse_svg(svg('<text id="label"> valid </text>'))
        report = guard.audit_fields({"value": "valid"}, root, [check()])
        self.assertEqual(report[0]["verdict"], "mismatch")

    def test_no_numeric_display_rule_guessed(self):
        root = guard.parse_svg(svg('<text id="label">1.0</text>'))
        report = guard.audit_fields({"value": 1}, root, [check(category="peak_label")])
        self.assertEqual(report[0]["verdict"], "uncheckable")
        self.assertEqual(report[0]["reason_code"], "display_format_required")

    def test_nested_text_not_flattened(self):
        root = guard.parse_svg(svg('<text id="label"><tspan>valid</tspan></text>'))
        report = guard.audit_fields({"value": "valid"}, root, [check()])
        self.assertEqual(report[0]["reason_code"], "nested_text_requires_adapter")

    def test_missing_pointer_and_id(self):
        root = guard.parse_svg(svg('<text id="label">valid</text>'))
        first = guard.audit_fields({}, root, [check()])[0]
        second = guard.audit_fields({"value": "valid"}, root, [check(identity="absent")])[0]
        self.assertEqual(first["reason_code"], "missing_pointer")
        self.assertEqual(second["reason_code"], "missing_svg_id")

    def test_color_equivalence_is_literal_not_guess(self):
        root = guard.parse_svg(svg('<path id="label" stroke="#F00" d="M0 0"/>'))
        report = guard.audit_fields({"value": "rgb(255, 0, 0)"}, root,
                                    [check(field="stroke", category="legend_curve")])
        self.assertEqual(report[0]["verdict"], "match")
        self.assertEqual(guard.color_key("red"), guard.color_key("#ff0000"))

    def test_explicit_color_mismatch(self):
        root = guard.parse_svg(svg('<path id="label" stroke="blue" d="M0 0"/>'))
        report = guard.audit_fields({"value": "red"}, root, [check(field="stroke")])
        self.assertEqual(report[0]["verdict"], "mismatch")

    def test_unknown_color_uncheckable(self):
        root = guard.parse_svg(svg('<path id="label" stroke="var(--color)"/>'))
        report = guard.audit_fields({"value": "red"}, root, [check(field="stroke")])
        self.assertEqual(report[0]["reason_code"], "unsupported_color")

    def test_css_and_inherited_color_uncheckable(self):
        for body in ('<path id="label" stroke="red" class="line"/>',
                     '<g stroke="red"><path id="label"/></g>',
                     '<style>path {stroke: blue}</style><path id="label" stroke="red"/>'):
            root = guard.parse_svg(svg(body))
            report = guard.audit_fields({"value": "red"}, root, [check(field="stroke")])
            self.assertEqual(report[0]["reason_code"], "computed_style_required")

    def test_geometry_and_unknown_categories_refused(self):
        root = guard.parse_svg(svg('<text id="label">valid</text>'))
        for item in (check(field="x"), check(field="d"), check(category="new_phase")):
            self.blocked("unsafe_audit_field", guard.audit_fields, {"value": "valid"}, root, [item])

    def test_duplicate_target_refused(self):
        root = guard.parse_svg(svg('<text id="label">valid</text>'))
        self.blocked("duplicate_audit_target", guard.audit_fields, {}, root, [check(), check()])

    def test_malformed_plan_and_empty_checks_refused(self):
        root = guard.parse_svg(svg())
        self.blocked("empty_audit_plan", guard.audit_fields, {}, root, [])
        self.blocked("invalid_audit_plan", guard.audit_fields, {}, root, [{"field": "text"}])
        item = check()
        item["evidence"] = ""
        self.blocked("invalid_audit_plan", guard.audit_fields, {}, root, [item])


class PathsContractsAndPlan(MemoryOnly):
    def test_overlap_includes_both_ancestor_directions(self):
        base = Path(guard.__file__).resolve().parent
        self.assertTrue(guard.overlaps(base, base))
        self.assertTrue(guard.overlaps(base, base / "child"))
        self.assertTrue(guard.overlaps(base / "child", base))
        self.assertFalse(guard.overlaps(base / "one", base / "two"))

    def test_lexical_parent_components_refused(self):
        self.blocked("unsafe_parent_component", guard.absolute_path, "unused/../escape")

    def test_symlink_components_refused(self):
        with patch.object(Path, "is_symlink", return_value=True):
            self.blocked("unsafe_link", guard.no_link_components, Path("memory"))

    def test_windows_reparse_point_recognized(self):
        fake = types.SimpleNamespace(st_mode=stat.S_IFDIR, st_file_attributes=0x400)
        with patch.object(Path, "lstat", return_value=fake):
            self.assertTrue(guard.is_linklike(Path("memory")))

    def test_source_output_overlap_no_writes(self):
        source = Path(guard.__file__).resolve().parent / "__memory_source__"
        with patch.object(guard, "absolute_path", side_effect=[source, source / "out"]), \
                patch.object(Path, "is_dir", return_value=True):
            self.blocked("source_output_overlap", guard.validate_locations, "source", "out")

    def test_nonempty_output_directory_is_allowed_safely(self):
        parent = Path(guard.__file__).resolve().parent.parent
        source, output = parent / "__memory_source__", parent / "__memory_output__"
        with patch.object(guard, "absolute_path", side_effect=[source, output]), \
                patch.object(Path, "is_dir", return_value=True), \
                patch.object(Path, "exists", return_value=True):
            resolved_source, resolved_output = guard.validate_locations("source", "out")
        self.assertEqual(resolved_source, source)
        self.assertEqual(resolved_output, output)

    def test_missing_runtime_contract_is_not_inferred(self):
        self.blocked("runtime_contract_missing", guard.read_runtime_context, None, None, None)

    def test_contract_exact_pointer_and_literals_preserved(self):
        contract = guard.json_bytes({"nested": {"format": {"status": ["WAIT", "DONE"], "key": "EXACT"}}})
        task = b"Actual runtime text represented only in memory."
        with patch.object(guard, "absolute_path", side_effect=lambda p: Path(p)), \
                patch.object(guard, "read_regular", side_effect=[contract, task]):
            context = guard.read_runtime_context("contract", "/nested/format", "task")
        self.assertEqual(context["output_contract"], {"status": ["WAIT", "DONE"], "key": "EXACT"})
        self.assertEqual(context["contract_sha256"], guard.digest(contract))
        self.assertEqual(context["interpretation_status"], "template_adapter_required")

    def test_contract_missing_pointer_or_empty(self):
        for payload, pointer, code in (({}, "/absent", "missing_pointer"),
                                       ({"v": {}}, "/v", "empty_output_contract")):
            with patch.object(guard, "absolute_path", side_effect=lambda p: Path(p)), \
                    patch.object(guard, "read_regular", side_effect=[guard.json_bytes(payload), b"task"]):
                self.blocked(code, guard.read_runtime_context, "contract", pointer, "task")

    def test_plan_hash_bindings_must_match(self):
        bundle, _ = memory_bundle()
        context = {"contract_sha256": "c", "task_sha256": "t"}
        plan = {"plan_version": 1, "bindings": {}, "checks": [check()]}
        plan_path = bundle.source.parent / "__memory_plan__.json"
        output = bundle.source.parent / "__memory_output__"
        with patch.object(guard, "absolute_path", return_value=plan_path), \
                patch.object(guard, "read_regular", return_value=guard.json_bytes(plan)):
            self.blocked("stale_audit_plan", guard.load_audit_plan, plan_path, bundle, context, output)

    def test_valid_plan_remains_read_only_and_adapter_blocked(self):
        bundle, _ = memory_bundle()
        context = {"contract_sha256": "c", "task_sha256": "t"}
        plan = {"plan_version": 1, "bindings": {
            "figure.svg": bundle.inventory["figure.svg"].sha256,
            "data.json": bundle.inventory["data.json"].sha256,
            "contract": "c", "task": "t"}, "checks": [check()]}
        path = bundle.source.parent / "__memory_plan__.json"
        with patch.object(guard, "absolute_path", return_value=path), \
                patch.object(guard, "read_regular", return_value=guard.json_bytes(plan)):
            loaded = guard.load_audit_plan(path, bundle, context, bundle.source.parent / "__memory_output__")
        audit = guard.audit_fields(bundle.data, bundle.svg, loaded["checks"])
        self.assertEqual(audit[0]["verdict"], "match")
        self.blocked("template_adapter_blocked", guard.template_adapter, bundle, context, audit)

    def test_missing_bundle_resources(self):
        self.blocked("missing_input", guard.load_bundle, Path("memory"), {})

    def test_source_changed_is_not_success(self):
        bundle, _ = memory_bundle()
        with patch.object(guard, "inventory", return_value={}):
            self.blocked("source_changed", guard.require_unchanged, bundle.source, bundle.inventory)


class AtomicAndConverterGates(MemoryOnly):
    def test_atomic_write_fsync_and_replace_only_in_output(self):
        root = Path(guard.__file__).resolve().parent.parent / "__memory_output__"
        area = object.__new__(guard.OutputDirectory)
        area.path = root
        handle = Mock()
        handle.__enter__ = Mock(return_value=handle)
        handle.__exit__ = Mock(return_value=False)
        with patch.object(guard, "no_link_components"), \
                patch.object(Path, "exists", return_value=False), \
                patch.object(Path, "is_symlink", return_value=False), \
                patch.object(guard.tempfile, "mkstemp", return_value=(17, str(root / ".xrd-memory"))) as create, \
                patch.object(guard.os, "fdopen", return_value=handle), \
                patch.object(guard.os, "fsync") as sync, \
                patch.object(guard.os, "replace") as replace, \
                patch.object(guard.os.path, "exists", return_value=False):
            area.atomic_write("issues.json", b"{}\n")
        create.assert_called_once_with(prefix=".xrd-", dir=str(root))
        handle.write.assert_called_once_with(b"{}\n")
        sync.assert_called_once()
        replace.assert_called_once_with(str(root / ".xrd-memory"), root / "issues.json")

    def test_atomic_rejects_unknown_file_and_symlink_target(self):
        area = object.__new__(guard.OutputDirectory)
        area.path = Path("memory")
        self.blocked("invalid_output", area.atomic_write, "../escape", b"x")
        with patch.object(guard, "no_link_components"), patch.object(Path, "is_symlink", return_value=True):
            self.blocked("unsafe_link", area.atomic_write, "issues.json", b"{}")

    def test_atomic_failed_replace_cleans_temporary_file(self):
        area = object.__new__(guard.OutputDirectory)
        area.path = Path("memory")
        handle = Mock()
        handle.__enter__ = Mock(return_value=handle)
        handle.__exit__ = Mock(return_value=False)
        with patch.object(guard, "no_link_components"), \
                patch.object(Path, "exists", return_value=False), \
                patch.object(Path, "is_symlink", return_value=False), \
                patch.object(guard.tempfile, "mkstemp", return_value=(17, "memory-temp")), \
                patch.object(guard.os, "fdopen", return_value=handle), \
                patch.object(guard.os, "fsync"), \
                patch.object(guard.os, "replace", side_effect=OSError("memory error")), \
                patch.object(guard.os.path, "exists", return_value=True), \
                patch.object(guard.os, "unlink") as remove:
            with self.assertRaises(OSError):
                area.atomic_write("issues.json", b"{}")
        remove.assert_called_once_with("memory-temp")

    def test_converter_uses_actual_interpreter_and_inventoried_tool(self):
        bundle, payload = memory_bundle()
        with patch.object(guard, "read_regular", return_value=payload):
            command = guard.converter_command(bundle, ["--src", "{svg}", "--dst", "{png}"],
                                               Path("staged.svg"), Path("staged.png"))
        self.assertEqual(command[:4], [sys.executable, "-u", "-B", "-I"])
        self.assertEqual(command[4], str(bundle.inventory["tools/svg2png.py"].path))
        self.assertEqual(command[5:], ["--src", "staged.svg", "--dst", "staged.png"])

    def test_converter_has_no_guessed_cli_default(self):
        bundle, _ = memory_bundle()
        for arguments in ([], ["{svg}"], ["{svg}", "{png}", "{unknown}"], ["{svg}", "{png}", "{png}"]):
            self.blocked("converter_cli_missing", guard.converter_command, bundle, arguments, Path("s"), Path("p"))

    def test_converter_inventory_hash_gate(self):
        bundle, _ = memory_bundle()
        with patch.object(guard, "read_regular", return_value=b"changed"):
            self.blocked("source_changed", guard.converter_command, bundle, ["{svg}", "{png}"], Path("s"), Path("p"))

    def test_render_nonzero_and_timeout_do_not_claim_success(self):
        bundle, _ = memory_bundle()
        area = types.SimpleNamespace(path=bundle.source.parent / "__memory_output__")
        for effect in (types.SimpleNamespace(returncode=7), subprocess.TimeoutExpired("memory", 120)):
            manager = Mock()
            manager.__enter__ = Mock(return_value=str(area.path / "stage"))
            manager.__exit__ = Mock(return_value=False)
            file_handle = io.BytesIO()
            kwargs = {"side_effect": effect} if isinstance(effect, Exception) else {"return_value": effect}
            with patch.object(guard, "require_unchanged"), patch.object(guard, "no_link_components"), \
                    patch.object(guard.tempfile, "TemporaryDirectory", return_value=manager), \
                    patch.object(Path, "open", return_value=file_handle), \
                    patch.object(guard, "converter_command", return_value=[sys.executable, "-u", "-B", "-I", "memory-tool"]), \
                    patch.object(guard.subprocess, "run", **kwargs) as execute:
                self.blocked("converter_failed", guard.export_png, bundle, ["{svg}", "{png}"], bundle.svg_bytes, area)
            self.assertEqual(execute.call_args.kwargs["env"]["PYTHONDONTWRITEBYTECODE"], "1")
            self.assertFalse(execute.call_args.kwargs["shell"])
            self.assertEqual(execute.call_args.kwargs["cwd"], str(area.path / "stage"))

    def test_render_zero_exit_without_png_is_not_success(self):
        bundle, _ = memory_bundle()
        area = types.SimpleNamespace(path=bundle.source.parent / "__memory_output__")
        manager = Mock()
        manager.__enter__ = Mock(return_value=str(area.path / "stage"))
        manager.__exit__ = Mock(return_value=False)
        with patch.object(guard, "require_unchanged"), patch.object(guard, "no_link_components"), \
                patch.object(guard.tempfile, "TemporaryDirectory", return_value=manager), \
                patch.object(Path, "open", return_value=io.BytesIO()), \
                patch.object(guard, "converter_command", return_value=["memory-only"]), \
                patch.object(guard.subprocess, "run", return_value=types.SimpleNamespace(returncode=0)), \
                patch.object(Path, "is_file", return_value=False):
            self.blocked("converter_no_output", guard.export_png, bundle, ["{svg}", "{png}"], bundle.svg_bytes, area)


class BlockedDriver(MemoryOnly):
    def test_cli_advertises_only_implemented_contract_and_audit_flags(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output), self.assertRaises(SystemExit) as caught:
            guard.main(["--help"])
        self.assertEqual(caught.exception.code, 0)
        help_text = output.getvalue()
        for flag in ("--contract", "--contract-pointer", "--task", "--audit-plan"):
            self.assertIn(flag, help_text)
        for unsupported in ("--adapter", "--self-test"):
            self.assertNotIn(unsupported, help_text)
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as rejected:
                guard.main(["source", "output", unsupported])
            self.assertEqual(rejected.exception.code, 2)

    def test_valid_input_and_plan_still_do_not_produce_figures_or_result(self):
        bundle, _ = memory_bundle()
        output_path = bundle.source.parent / "__memory_output__"
        args = argparse.Namespace(source="source", output="output", contract="contract",
                                  contract_pointer="/actual", task="task", audit_plan="plan")
        area = Mock()
        context = {"interpretation_status": "template_adapter_required"}
        with patch.object(guard, "validate_locations", return_value=(bundle.source, output_path)), \
                patch.object(guard, "OutputDirectory", return_value=area), \
                patch.object(guard, "inventory", return_value=bundle.inventory), \
                patch.object(guard, "load_bundle", return_value=bundle), \
                patch.object(guard, "require_unchanged"), \
                patch.object(guard, "read_runtime_context", return_value=context), \
                patch.object(guard, "load_audit_plan", return_value={"checks": [check()]}), \
                contextlib.redirect_stdout(io.StringIO()):
            exit_code = guard.run(args)
        self.assertEqual(exit_code, 2)
        area.atomic_write.assert_called_once()
        name, raw = area.atomic_write.call_args.args
        self.assertEqual(name, "issues.json")
        report = json.loads(raw)
        self.assertEqual(report["execution_status"], "blocked")
        self.assertEqual(report["repairs"], [])
        self.assertEqual(report["checks"][0]["verdict"], "match")
        self.assertEqual(report["artifacts"], ["issues.json"])
        self.assertEqual(report["render_status"], "not_attempted")
        self.assertEqual(report["result_contract_status"], "not_validated")
        self.assertIn("template_adapter_blocked", [item["code"] for item in report["missing_information"]])

    def test_unsafe_path_main_does_not_create_output(self):
        with patch.object(guard, "validate_locations", side_effect=guard.Blocked("source_output_overlap", "unsafe")), \
                patch.object(guard, "OutputDirectory") as output, \
                contextlib.redirect_stderr(io.StringIO()):
            code = guard.main(["source", "output"])
        self.assertEqual(code, 2)
        output.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)
