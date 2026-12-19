#!/usr/bin/env python3
"""Synthetic, memory-only repair tests; no official case, files or renderer."""
import argparse
import contextlib
import copy
import io
import json
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import fix_figure as guard


def xml():
    return guard.parse_svg(('''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 40 20">
      <g transform="translate(1 1)"><path id="curve" d="M0 0 L1 2" stroke="blue"/></g>
      <text id="peak" x="2" y="3">wrong</text>
      <text id="sample" x="4" y="5">sample-ok</text>
      <text id="card">old-card</text>
    </svg>''').encode())


def checks():
    return [dict(category=category, source_pointer="/" + name, element_id=target,
                 field=field, evidence="Synthetic mapping, not official case evidence")
            for category, name, target, field in (
                ("peak_label", "peak", "peak", "text"),
                ("sample_name", "sample", "sample", "text"),
                ("pdf_card", "card", "card", "text"),
                ("legend_curve", "color", "curve", "stroke"))]


def data():
    return dict(peak="24.3", sample="sample-ok", card="synthetic-card", color="red")


class RepairTests(unittest.TestCase):
    def test_repairs_only_proven_mismatches(self):
        root = xml()
        original = guard.svg_signature(root)
        raw, changes, findings = guard.repair_fields(data(), root, checks())
        self.assertEqual(len(changes), 3)
        self.assertEqual(guard.svg_signature(root), original)
        self.assertEqual([x['verdict'] for x in findings], ['mismatch', 'match', 'mismatch', 'mismatch'])
        self.assertEqual([x['repair_status'] for x in findings], ['repaired', 'unchanged', 'repaired', 'repaired'])
        revised = guard.parse_svg(raw)
        self.assertTrue(all(x['verdict'] == 'match' for x in guard.audit_fields(data(), revised, checks())))

    def test_curve_geometry_and_parent_transform_preserved(self):
        root = xml()
        raw, _, _ = guard.repair_fields(data(), root, checks())
        edited = guard.parse_svg(raw)
        self.assertEqual(edited[0].attrib, root[0].attrib)
        self.assertEqual(edited[0][0].get('d'), root[0][0].get('d'))
        self.assertEqual(edited.get('viewBox'), root.get('viewBox'))
        self.assertEqual(edited[1].get('x'), root[1].get('x'))
        self.assertEqual(edited[1].get('y'), root[1].get('y'))

    def test_correct_label_kept_verbatim_and_not_in_change_log(self):
        raw, changes, _ = guard.repair_fields(data(), xml(), checks())
        self.assertNotIn('sample', [x['element_id'] for x in changes])
        self.assertEqual(guard.parse_svg(raw)[2].text, 'sample-ok')

    def test_repair_is_idempotent(self):
        raw, _, _ = guard.repair_fields(data(), xml(), checks())
        second, changes, _ = guard.repair_fields(data(), guard.parse_svg(raw), checks())
        self.assertEqual(changes, [])
        self.assertEqual(guard.svg_signature(guard.parse_svg(raw)), guard.svg_signature(guard.parse_svg(second)))

    def test_unknown_mapping_blocks_all_changes(self):
        root = xml()
        baseline = guard.svg_signature(root)
        plan = checks()
        plan[0]['source_pointer'] = '/absent'
        with self.assertRaises(guard.Blocked) as error:
            guard.repair_fields(data(), root, plan)
        self.assertEqual(error.exception.code, 'uncheckable_repair')
        self.assertEqual(guard.svg_signature(root), baseline)

    def test_geometry_target_remains_forbidden(self):
        plan = checks()
        plan[0]['field'] = 'x'
        with self.assertRaises(guard.Blocked) as error:
            guard.repair_fields(data(), xml(), plan)
        self.assertEqual(error.exception.code, 'unsafe_audit_field')

    def test_color_equivalence_is_not_spurious_change(self):
        values = data()
        values['color'] = '#0000ff'
        _, changes, _ = guard.repair_fields(values, xml(), checks())
        self.assertNotIn('curve', [x['element_id'] for x in changes])

    def test_empty_text_restored_in_preservation_proof(self):
        root = xml()
        root[1].text = None
        raw, changes, _ = guard.repair_fields(data(), root, checks())
        self.assertIsNone(root[1].text)
        self.assertIsNone(next(x for x in changes if x['element_id'] == 'peak')['before'])
        self.assertEqual(guard.parse_svg(raw)[1].text, '24.3')

    def test_explicit_numeric_display_format(self):
        plan = checks()
        plan[0]['number_format'] = dict(decimals=2, prefix='', suffix=' deg')
        values = data()
        values['peak'] = 24.375
        raw, _, _ = guard.repair_fields(values, xml(), plan)
        self.assertEqual(guard.parse_svg(raw)[1].text, '24.38 deg')

    def test_numeric_display_without_rule_is_blocked(self):
        values = data()
        values['peak'] = 24.3
        with self.assertRaises(guard.Blocked) as error:
            guard.repair_fields(values, xml(), checks())
        self.assertEqual(error.exception.code, 'uncheckable_repair')

    def test_invalid_display_format_not_used(self):
        plan = checks()
        plan[0]['number_format'] = dict(decimals=True, prefix='', suffix='')
        values = data()
        values['peak'] = 24.3
        with self.assertRaises(guard.Blocked):
            guard.repair_fields(values, xml(), plan)

    def test_apply_requires_all_four_categories(self):
        bundle = types.SimpleNamespace(data=data(), svg=xml())
        with self.assertRaises(guard.Blocked) as error:
            guard.apply_plan(bundle, {'output_contract': {}}, {'checks': checks()[:1]}, [], Mock())
        self.assertEqual(error.exception.code, 'repair_coverage_missing')

    def test_conversion_failure_publishes_neither_figure(self):
        bundle = types.SimpleNamespace(data=data(), svg=xml(), source=Path('synthetic'), inventory={})
        output = Mock()
        with patch.object(guard, 'require_unchanged'), patch.object(guard, 'export_png', side_effect=guard.Blocked('converter_failed', 'synthetic')):
            with self.assertRaises(guard.Blocked):
                guard.apply_plan(bundle, {'output_contract': {}}, {'checks': checks()}, [], output)
        output.atomic_write.assert_not_called()

    def test_apply_publishes_only_real_converter_returned_bytes(self):
        bundle = types.SimpleNamespace(data=data(), svg=xml(), source=Path('synthetic'), inventory={})
        output = Mock()
        with patch.object(guard, 'require_unchanged'), patch.object(guard, 'export_png', return_value=(b'synthetic-converter-result', {'visual_inspection': 'not_performed'})):
            changes, _, exported = guard.apply_plan(bundle, {'output_contract': {}}, {'checks': checks()}, [], output)
        self.assertEqual([call.args[0] for call in output.atomic_write.call_args_list], ['figure.svg', 'figure.png'])
        self.assertEqual(output.atomic_write.call_args_list[1].args[1], b'synthetic-converter-result')
        self.assertEqual(exported['visual_inspection'], 'not_performed')
        self.assertEqual(len(changes), 3)


if __name__ == '__main__':
    unittest.main(verbosity=2)
