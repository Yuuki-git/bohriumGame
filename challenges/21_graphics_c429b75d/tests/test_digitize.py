import csv
import json
import math
import os
from pathlib import Path
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True

from PIL import Image, ImageDraw

PKG = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PKG))
import digitize


def base_meta(y_type='linear'):
    yaxis = {'type': y_type, 'label': 'Signal'}
    if y_type == 'linear':
        yaxis['ticks'] = [{'pixel': 90, 'value': 0, 'label': '0'}, {'pixel': 10, 'value': 8, 'label': '8'}]
    elif y_type == 'log':
        yaxis['ticks'] = [{'pixel': 90, 'value': 1, 'label': '1'}, {'pixel': 10, 'value': 100, 'label': '100'}]
    else:
        yaxis['height_range'] = [0, 8]
        yaxis['ticks'] = [{'pixel': 90, 'value': 0, 'label': '0'}, {'pixel': 10, 'value': 8, 'label': '8'}]
    return {
        'schema': digitize.SCHEMA, 'case_id': 'synthetic-pixels-only', 'plot': [10, 10, 110, 90],
        'x_axis': {'type': 'linear', 'label': 'Time', 'ticks': [{'pixel': 10, 'value': 0, 'label': '0'}, {'pixel': 110, 'value': 10, 'label': '10'}]},
        'y_axis': yaxis,
        'series': [{'name': 'A', 'color': '#ff0000', 'type': 'line', 'tolerance_rgb': 25}],
        'provenance': {'mapping': {'plot': 'synthetic ROI', 'x_axis': 'synthetic anchors', 'y_axis': 'synthetic anchors', 'series': 'synthetic stroke'}},
    }


def image_with_line():
    im = Image.new('RGB', (121, 101), 'white')
    d = ImageDraw.Draw(im)
    d.line([(20, 70), (40, 60), (60, 50), (80, 40), (100, 30)], fill='#ff0000', width=3)
    return im


def runtime_paths(root):
    inputs = root / 'input'
    inputs.mkdir(exist_ok=True)
    return inputs / 'source.png', inputs / 'meta.json', root / 'out'


def _read_csv_by_series(csv_path):
    by_series = {}
    with csv_path.open(encoding='utf-8', newline='') as f:
        reader = csv.reader(f)
        header = next(reader)
        for row in reader:
            s, x, y = row[0], float(row[1]), float(row[2])
            by_series.setdefault(s, []).append((x, y))
    return header, by_series


def _make_mpl_fig():
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    return plt


class DigitizeTests(unittest.TestCase):
    def test_linear_y_reversed_and_pixel_uncertainty(self):
        m, xa, ya = digitize.validate_meta(base_meta(), 121, 101)
        rows, reports, geoms = digitize.extract(image_with_line(), m, xa, ya)
        self.assertEqual(len(rows), 81)
        self.assertEqual(rows[0]['pixel'][0], 20)
        self.assertAlmostEqual(rows[0]['y'], 2.0, places=5)
        self.assertAlmostEqual(rows[-1]['y'], 6.0, places=5)
        self.assertGreater(rows[0]['y_interval'][1], rows[0]['y'])
        self.assertEqual(len(geoms[0]), 1)

    def test_linear_x_calibration(self):
        _, xa, _ = digitize.validate_meta(base_meta(), 121, 101)
        self.assertAlmostEqual(xa.value(60), 5)

    def test_log_y_calibration(self):
        _, _, ya = digitize.validate_meta(base_meta('log'), 121, 101)
        self.assertAlmostEqual(ya.value(50), 10)
        self.assertAlmostEqual(ya.pixel(10), 50)
        self.assertEqual(ya.report['pixel_direction'], 'decreases_with_pixel')
        self.assertEqual(ya.report['value_domain'], 'positive_values_only')
        self.assertEqual(ya.report['pixel_to_value_formula'], '10^(slope*pixel+intercept)')

    def test_height_y_calibration(self):
        _, _, ya = digitize.validate_meta(base_meta('height'), 121, 101)
        self.assertAlmostEqual(ya.value(50), 4)

    def test_linear_calibration_residual_rejects_bad_ticks(self):
        m = base_meta()
        m['y_axis']['ticks'].append({'pixel': 50, 'value': 4})
        m['y_axis']['ticks'][1]['pixel'] = 20
        with self.assertRaisesRegex(ValueError, 'residual'):
            digitize.validate_meta(m, 121, 101)

    def test_log_requires_positive(self):
        m = base_meta('log')
        m['y_axis']['ticks'][0]['value'] = 0
        with self.assertRaises(ValueError):
            digitize.validate_meta(m, 121, 101)

    def test_flexible_schema_accepts_unknown_keys_and_rejects_empty_meta(self):
        m = base_meta()
        m['schema'] = 'organizer-meta/v1'
        m['extra_organizer_note'] = 'keep-calm'
        norm, xa, ya = digitize.validate_meta(m, 121, 101)
        self.assertEqual(norm['meta_layout'], 'flexible')
        self.assertIn('extra_organizer_note', norm['ignored_keys'])
        self.assertAlmostEqual(xa.value(60), 5.0)
        self.assertAlmostEqual(ya.value(50), 4.0)
        with self.assertRaises(ValueError):
            digitize.validate_meta({'plot': [10, 10, 110, 90]}, 121, 101)

    def test_two_series_keep_identity(self):
        m = base_meta()
        m['series'].append({'name': 'B', 'color': '#0000ff', 'type': 'line', 'tolerance_rgb': 25})
        im = image_with_line()
        ImageDraw.Draw(im).line([(20, 25), (100, 65)], fill='#0000ff', width=3)
        norm, xa, ya = digitize.validate_meta(m, 121, 101)
        _, reports, geoms = digitize.extract(im, norm, xa, ya)
        self.assertEqual([r['name'] for r in reports], ['A', 'B'])
        self.assertEqual([len(g) for g in geoms], [2, 1])
        self.assertTrue(any('gaps' in x for x in reports[0]['issues']))

    def test_unique_color_candidate_survives_ineligible_nearer_series(self):
        m = base_meta()
        m['series'] = [
            {'name': 'qualified-red', 'color': '#640000', 'type': 'line', 'tolerance_rgb': 10},
            {'name': 'ineligible-nearer', 'color': '#690000', 'type': 'line', 'tolerance_rgb': 1},
        ]
        im = Image.new('RGB', (121, 101), 'white')
        ImageDraw.Draw(im).line([(20, 40), (100, 40)], fill=(100, 0, 0), width=3)
        norm, xa, ya = digitize.validate_meta(m, 121, 101)
        _, reports, geoms = digitize.extract(im, norm, xa, ya)
        self.assertEqual(reports[0]['rows'], 81)
        self.assertEqual(reports[1]['rows'], 0)
        self.assertEqual(len(geoms[0]), 1)
        self.assertTrue(any('No uniquely recoverable data' in issue for issue in reports[1]['issues']))

    def test_gap_is_not_interpolated(self):
        im = Image.new('RGB', (121, 101), 'white')
        d = ImageDraw.Draw(im)
        d.line([(20, 40), (45, 40)], fill='#ff0000', width=3)
        d.line([(65, 40), (90, 40)], fill='#ff0000', width=3)
        m = base_meta()
        norm, xa, ya = digitize.validate_meta(m, 121, 101)
        _, reports, geoms = digitize.extract(im, norm, xa, ya)
        self.assertEqual(len(geoms[0]), 2)
        self.assertTrue(any('gaps' in x for x in reports[0]['issues']))

    def test_color_overlap_is_unresolved(self):
        m = base_meta()
        m['series'] = [
            {'name': 'red', 'color': '#ff0000', 'type': 'line', 'tolerance_rgb': 30},
            {'name': 'near-red', 'color': '#ff0500', 'type': 'line', 'tolerance_rgb': 30},
        ]
        norm, xa, ya = digitize.validate_meta(m, 121, 101)
        _, reports, _ = digitize.extract(image_with_line(), norm, xa, ya)
        self.assertTrue(all(r['ambiguous_color_pixels'] > 0 for r in reports))
        self.assertTrue(all(r['rows'] == 0 for r in reports))

    def test_vertical_bar_is_vector_candidate(self):
        m = base_meta()
        m['series'] = [{
            'name': 'bar', 'color': '#008000', 'type': 'bar', 'tolerance_rgb': 30,
            'baseline_pixel': 80, 'baseline': {'source': 'explicit synthetic coordinate'}, 'min_height_px': 3,
        }]
        im = Image.new('RGB', (121, 101), 'white')
        ImageDraw.Draw(im).rectangle((35, 40, 48, 80), fill='#008000')
        m['y_axis']['ticks'] = [{'pixel': 90, 'value': 0}, {'pixel': 10, 'value': 8}]
        norm, xa, ya = digitize.validate_meta(m, 121, 101)
        _, reports, geoms = digitize.extract(im, norm, xa, ya)
        self.assertEqual(reports[0]['rows'], 1)
        self.assertEqual(geoms[0][0]['type'], 'bar')

    def test_exclusion_requires_provenance_and_masks_pixels(self):
        m = base_meta()
        m['exclusions'] = [{'box': [48, 40, 52, 60], 'reason': 'declared legend overlap', 'source': 'meta legend bbox'}]
        norm, xa, ya = digitize.validate_meta(m, 121, 101)
        _, reports, geoms = digitize.extract(image_with_line(), norm, xa, ya)
        self.assertGreater(reports[0]['rows'], 0)
        self.assertEqual(len(geoms[0]), 2)

    def test_cli_path_isolation_guards_traversal_and_collisions(self):
        with tempfile.TemporaryDirectory(prefix='s05-paths-') as tmp:
            root = Path(tmp)
            inputs = root / 'inputs'
            work = root / 'work'
            inputs.mkdir()
            work.mkdir()
            image = inputs / 'source.png'
            meta = work / 'meta.json'
            image.write_bytes(b'synthetic image placeholder')
            meta.write_text('{}', encoding='utf-8')

            with self.assertRaisesRegex(ValueError, 'parent traversal'):
                digitize._validate_cli_paths(image, meta, root / '..' / 'outside')
            with self.assertRaisesRegex(ValueError, 'distinct files'):
                digitize._validate_cli_paths(image, image, root / 'out')
            with self.assertRaisesRegex(ValueError, 'aliases an input'):
                digitize._validate_cli_paths(image, meta, meta)
            # Distinct image/meta directories sharing root with output MUST succeed
            output = root / 'out'
            self.assertEqual(
                digitize._validate_cli_paths(image, meta, output),
                (image.resolve(), meta.resolve(), output.resolve()),
            )

    def test_end_to_end_artifacts_contract_and_source_preservation(self):
        with tempfile.TemporaryDirectory(prefix='s05-e2e-') as tmp:
            d = Path(tmp)
            ip, mp, op = runtime_paths(d)
            image_with_line().save(ip)
            mp.write_text(json.dumps(base_meta()), encoding='utf-8')
            before = (ip.read_bytes(), mp.read_bytes())
            rc = digitize.execute(ip, mp, op)
            self.assertEqual(rc, 0)
            self.assertEqual((ip.read_bytes(), mp.read_bytes()), before)
            with (op / 'data.csv').open(encoding='utf-8', newline='') as f:
                self.assertEqual(next(csv.reader(f)), ['series', 'x', 'y'])
            svg = (op / 'figure.svg').read_text(encoding='utf-8')
            self.assertIn('<text', svg)
            self.assertNotIn('<image', svg)
            self.assertIn('data-series-0-object-0', svg)
            report = json.loads((op / 'result.json').read_text(encoding='utf-8'))
            self.assertEqual(report['case_id'], 'synthetic-pixels-only')
            self.assertEqual(report['status'], 'completed')
            self.assertEqual(report['case_status'], 'completed')
            self.assertEqual(report['parse_status'], 'ok')
            self.assertIn('sha256', report['artifacts']['figure.svg'])
            self.assertTrue(all(v['status'] == 'pass' for v in report['verification']))

    def test_supplied_output_contract_is_preserved_without_defaults(self):
        with tempfile.TemporaryDirectory(prefix='s05-contract-') as tmp:
            d = Path(tmp)
            ip, mp, op = runtime_paths(d)
            image_with_line().save(ip)
            contract = {
                'required_files': ['data.csv', 'figure.svg', 'result.json'],
                'status_literals': ['case-specific-complete', 'case-specific-partial'],
                'nested': {'required_key': 'keep exact synthetic literal', 'flag': False, 'limit': 0},
            }
            raw = {'case_id': 'synthetic-pixels-only', 'output_contract': contract, 'digitizer_input': base_meta()}
            mp.write_text(json.dumps(raw), encoding='utf-8')
            self.assertEqual(digitize.execute(ip, mp, op), 0)
            report = json.loads((op / 'result.json').read_text(encoding='utf-8'))
            self.assertEqual(report['case_id'], raw['case_id'])
            self.assertEqual(report['output_contract'], contract)
            self.assertEqual(report['status'], 'completed')
            self.assertEqual(report['case_status'], 'completed')
            self.assertEqual(report['calibration']['x']['pixel_direction'], 'increases_with_pixel')
            self.assertEqual(report['calibration']['y']['pixel_direction'], 'decreases_with_pixel')

    def test_validation_failure_retains_case_id_and_contract(self):
        with tempfile.TemporaryDirectory(prefix='s05-fail-') as tmp:
            d = Path(tmp)
            ip, mp, op = runtime_paths(d)
            image_with_line().save(ip)
            raw = base_meta()
            raw['output_contract'] = {'required': ['data.csv', 'figure.svg'], 'literal': 'synthetic partial contract'}
            del raw['y_axis']['ticks']
            mp.write_text(json.dumps(raw), encoding='utf-8')
            before = (ip.read_bytes(), mp.read_bytes())
            self.assertEqual(digitize.execute(ip, mp, op), 2)
            report = json.loads((op / 'result.json').read_text(encoding='utf-8'))
            self.assertEqual(report['case_id'], raw['case_id'])
            self.assertEqual(report['output_contract'], raw['output_contract'])
            self.assertEqual(report['case_status'], 'partial')
            self.assertEqual((ip.read_bytes(), mp.read_bytes()), before)
            self.assertFalse((op / 'data.csv').exists())

    def test_conflicting_case_ids_stop_instead_of_using_normalized_id(self):
        with tempfile.TemporaryDirectory(prefix='s05-conflict-') as tmp:
            d = Path(tmp)
            ip, mp, op = runtime_paths(d)
            image_with_line().save(ip)
            raw = {
                'case_id': 'synthetic-envelope-id', 'digitizer_input': base_meta(),
                'output_contract': {'literal': 'synthetic identity conflict'},
            }
            mp.write_text(json.dumps(raw), encoding='utf-8')
            self.assertEqual(digitize.execute(ip, mp, op), 2)
            report = json.loads((op / 'result.json').read_text(encoding='utf-8'))
            self.assertEqual(report['case_id'], raw['case_id'])
            self.assertEqual(report['output_contract'], raw['output_contract'])
            self.assertEqual(report['case_status'], 'partial')
            self.assertTrue(any('case_id' in item for item in report['missing_information']))
            self.assertFalse((op / 'figure.svg').exists())

    def test_palette_png_transparency_is_not_data_color(self):
        with tempfile.TemporaryDirectory(prefix='s05-pal-') as tmp:
            d = Path(tmp)
            ip, mp, op = runtime_paths(d)
            im = Image.new('P', (121, 101), 0)
            im.putpalette([255, 0, 0, 255, 0, 0, 255, 255, 255] + [0] * 759)
            ImageDraw.Draw(im).line([(20, 70), (40, 60), (60, 50), (80, 40), (100, 30)], fill=1, width=3)
            im.save(ip, transparency=0)
            mp.write_text(json.dumps(base_meta()), encoding='utf-8')
            before = ip.read_bytes()
            self.assertEqual(digitize.execute(ip, mp, op), 0)
            report = json.loads((op / 'result.json').read_text(encoding='utf-8'))
            self.assertEqual(len(report['point_evidence']), 81)
            self.assertAlmostEqual(report['point_evidence'][0]['y'], 2.0)
            self.assertEqual(ip.read_bytes(), before)

    def test_nonempty_output_allowed_and_preserves_unrelated_files(self):
        with tempfile.TemporaryDirectory(prefix='s05-nonempty-') as tmp:
            d = Path(tmp)
            ip, mp, op = runtime_paths(d)
            image_with_line().save(ip)
            mp.write_text(json.dumps(base_meta()), encoding='utf-8')
            op.mkdir()
            sentinel = op / 'keep.txt'
            sentinel.write_text('keep', encoding='utf-8')
            rc = digitize.execute(ip, mp, op)
            self.assertEqual(rc, 0)
            self.assertEqual(sentinel.read_text(encoding='utf-8'), 'keep')
            self.assertTrue((op / 'data.csv').is_file())
            self.assertTrue((op / 'figure.svg').is_file())
            self.assertTrue((op / 'result.json').is_file())

    def test_auto_roi_boxed_linear_two_curves_plain_meta(self):
        """Plain organizer meta.json WITHOUT schema or plot ROI on a 4-spine boxed matplotlib PNG."""
        plt = _make_mpl_fig()
        with tempfile.TemporaryDirectory(prefix='s05-boxed-') as tmp:
            d = Path(tmp)
            ip, mp, op = runtime_paths(d)
            fig, ax = plt.subplots(figsize=(6.4, 4.2), dpi=110)
            xs = [0.0, 2.0, 4.0, 6.0, 8.0, 10.0]
            y1 = [10.0, 26.0, 42.0, 58.0, 74.0, 90.0]   # y = 8*x + 10
            y2 = [85.0, 73.0, 61.0, 49.0, 37.0, 25.0]   # y = 85 - 6*x
            ax.plot(xs, y1, color='#d62728', linewidth=2.2)
            ax.plot(xs, y2, color='#1f77b4', linewidth=2.2)
            ax.set_xlim(0, 10)
            ax.set_ylim(0, 100)
            ax.set_xticks([0, 2, 4, 6, 8, 10])
            ax.set_yticks([0, 20, 40, 60, 80, 100])
            ax.set_xlabel('Time (s)')
            ax.set_ylabel('Signal (mV)')
            ax.set_title('Synthetic Boxed Curves')
            ax.grid(True, color='#cccccc', alpha=0.5, linestyle='--')
            fig.tight_layout()
            fig.savefig(ip, dpi=110)
            plt.close(fig)

            # Plain organizer meta.json: NO schema, NO provenance, NO plot ROI, extra unknown keys!
            meta = {
                'title': 'Synthetic Boxed Curves',
                'chart_type': 'line',
                'x_axis': {'label': 'Time (s)', 'scale': 'linear', 'range': [0, 10], 'ticks': [0, 2, 4, 6, 8, 10]},
                'y_axis': {'label': 'Signal (mV)', 'scale': 'linear', 'range': [0, 100], 'ticks': [0, 20, 40, 60, 80, 100]},
                'series': [
                    {'name': 'Rising', 'color': '#d62728'},
                    {'name': 'Falling', 'color': '#1f77b4'},
                ],
                'organizer_benchmark_tag': 'synthetic-v2',
                'unused_hint': 42,
            }
            mp.write_text(json.dumps(meta), encoding='utf-8')
            # Also add a sibling case.json to verify output_contract preservation
            (ip.parent / 'case.json').write_text(
                json.dumps({'case_id': 'boxed-case-01', 'output_contract': {'deliverables': ['data.csv', 'figure.svg']}}),
                encoding='utf-8',
            )
            rc = digitize.execute(ip, mp, op)
            self.assertEqual(rc, 0)
            report = json.loads((op / 'result.json').read_text(encoding='utf-8'))
            self.assertEqual(report['status'], 'completed')
            self.assertEqual(report['case_status'], 'completed')
            self.assertEqual(report['parse_status'], 'ok')
            self.assertEqual(report['case_id'], 'boxed-case-01')
            self.assertEqual(report['output_contract'], {'deliverables': ['data.csv', 'figure.svg']})
            self.assertEqual(report['plot_roi_info']['spines'], 'box')
            self.assertIn('organizer_benchmark_tag', report['ignored_keys'])
            self.assertIn('unused_hint', report['ignored_keys'])

            header, by_s = _read_csv_by_series(op / 'data.csv')
            self.assertEqual(header, ['series', 'x', 'y'])
            self.assertIn('Rising', by_s)
            self.assertIn('Falling', by_s)
            self.assertGreater(len(by_s['Rising']), 200)
            self.assertGreater(len(by_s['Falling']), 200)
            # Verify sorted by x and numeric accuracy (< 1.5% full scale)
            for sname, fn in (('Rising', lambda x: 8.0 * x + 10.0), ('Falling', lambda x: 85.0 - 6.0 * x)):
                pts = by_s[sname]
                self.assertEqual([p[0] for p in pts], sorted(p[0] for p in pts))
                errs = [abs(y - fn(x)) for x, y in pts]
                self.assertLess(sum(errs) / len(errs), 1.0, f'{sname} MAE too high')
                self.assertLess(max(errs), 3.0, f'{sname} max error too high')

            svg = (op / 'figure.svg').read_text(encoding='utf-8')
            self.assertIn('<text', svg)
            self.assertNotIn('<image', svg)
            self.assertIn('<path', svg)
            self.assertIn('Synthetic Boxed Curves', svg)

    def test_auto_roi_l_shaped_jpeg_named_colors_flat_keys(self):
        """2-spine L-shaped JPEG chart with named colors ('blue'/'red') mapped onto tab:blue/tab:red."""
        plt = _make_mpl_fig()
        with tempfile.TemporaryDirectory(prefix='s05-lshape-') as tmp:
            d = Path(tmp)
            ip = d / 'input' / 'chart.jpg'
            ip.parent.mkdir()
            mp = d / 'input' / 'meta.json'
            op = d / 'out'
            fig, ax = plt.subplots(figsize=(6.0, 4.0), dpi=110)
            xs = [0.0, 2.5, 5.0, 7.5, 10.0]
            y_blue = [2.0, 3.5, 5.0, 6.5, 8.0]   # y = 0.6*x + 2
            y_red = [7.5, 7.0, 6.5, 6.0, 5.5]    # y = 7.5 - 0.2*x
            ax.plot(xs, y_blue, color='tab:blue', linewidth=2.5)
            ax.plot(xs, y_red, color='tab:red', linewidth=2.5)
            ax.set_xlim(0, 10)
            ax.set_ylim(0, 10)
            ax.spines['top'].set_visible(False)
            ax.spines['right'].set_visible(False)
            ax.set_xlabel('Distance')
            ax.set_ylabel('Response')
            fig.tight_layout()
            fig.savefig(ip, dpi=110, pil_kwargs={'quality': 88})
            plt.close(fig)

            # Flat keys + generic color names 'blue' / 'red'
            meta = {
                'plot_type': 'curve',
                'x_label': 'Distance', 'x_min': 0, 'x_max': 10, 'x_ticks': [0, 2, 4, 6, 8, 10],
                'y_label': 'Response', 'ylim': [0, 10], 'y_ticks': [0, 2, 4, 6, 8, 10],
                'curves': [
                    {'label': 'BlueCurve', 'colour': 'blue'},
                    {'label': 'RedCurve', 'colour': 'red'},
                ],
            }
            mp.write_text(json.dumps(meta), encoding='utf-8')
            rc = digitize.execute(ip, mp, op)
            self.assertEqual(rc, 0)
            report = json.loads((op / 'result.json').read_text(encoding='utf-8'))
            self.assertEqual(report['status'], 'completed')
            self.assertEqual(report['plot_roi_info']['spines'], 'L')
            _, by_s = _read_csv_by_series(op / 'data.csv')
            self.assertGreater(len(by_s['BlueCurve']), 150)
            self.assertGreater(len(by_s['RedCurve']), 150)
            err_b = [abs(y - (0.6 * x + 2.0)) for x, y in by_s['BlueCurve']]
            err_r = [abs(y - (7.5 - 0.2 * x)) for x, y in by_s['RedCurve']]
            self.assertLess(sum(err_b) / len(err_b), 0.15)
            self.assertLess(sum(err_r) / len(err_r), 0.15)
            svg = (op / 'figure.svg').read_text(encoding='utf-8')
            self.assertIn('<text', svg)
            self.assertNotIn('<image', svg)

    def test_auto_roi_log10_y_axis(self):
        """Log10 y-axis chart without schema or plot ROI."""
        plt = _make_mpl_fig()
        with tempfile.TemporaryDirectory(prefix='s05-log-') as tmp:
            d = Path(tmp)
            ip, mp, op = runtime_paths(d)
            fig, ax = plt.subplots(figsize=(6.0, 4.0), dpi=110)
            xs = [0.0, 1.0, 2.0, 3.0, 4.0, 5.0]
            ys = [10.0 ** (0.4 * x + 0.5) for x in xs]
            ax.semilogy(xs, ys, color='#2ca02c', linewidth=2.2)
            ax.set_xlim(0, 5)
            ax.set_ylim(1, 1000)
            ax.set_xlabel('Cycle')
            ax.set_ylabel('Concentration')
            fig.tight_layout()
            fig.savefig(ip, dpi=110)
            plt.close(fig)

            meta = {
                'type': 'line',
                'x_axis': {'label': 'Cycle', 'range': [0, 5], 'ticks': [0, 1, 2, 3, 4, 5]},
                'y_axis': {'label': 'Concentration', 'scale': 'log10', 'range': [1, 1000], 'ticks': [1, 10, 100, 1000]},
                'series': [{'name': 'Decay', 'color': 'green'}],
            }
            mp.write_text(json.dumps(meta), encoding='utf-8')
            rc = digitize.execute(ip, mp, op)
            self.assertEqual(rc, 0)
            report = json.loads((op / 'result.json').read_text(encoding='utf-8'))
            self.assertEqual(report['status'], 'completed')
            self.assertEqual(report['calibration']['y']['type'], 'log')
            _, by_s = _read_csv_by_series(op / 'data.csv')
            pts = by_s['Decay']
            self.assertGreater(len(pts), 150)
            # Check relative error in log10 space (< 0.04 decade)
            log_errs = [abs(math.log10(y) - (0.4 * x + 0.5)) for x, y in pts]
            self.assertLess(sum(log_errs) / len(log_errs), 0.04)

    def test_auto_roi_relative_height_ratio_y_axis(self):
        """Relative coordinate-box height-ratio y-axis without explicit y_range."""
        plt = _make_mpl_fig()
        with tempfile.TemporaryDirectory(prefix='s05-height-') as tmp:
            d = Path(tmp)
            ip, mp, op = runtime_paths(d)
            fig, ax = plt.subplots(figsize=(6.0, 4.0), dpi=110)
            xs = [0.0, 5.0, 10.0]
            ys = [0.25, 0.50, 0.75]
            ax.plot(xs, ys, color='purple', linewidth=2.2)
            ax.set_xlim(0, 10)
            ax.set_ylim(0, 1)
            ax.set_yticks([])
            ax.set_xlabel('Wavelength')
            ax.set_ylabel('Relative Intensity')
            fig.tight_layout()
            fig.savefig(ip, dpi=110)
            plt.close(fig)

            meta = {
                'kind': 'xy',
                'x_axis': {'label': 'Wavelength', 'min': 0, 'max': 10},
                'y_axis': {'label': 'Relative Intensity', 'scale': 'box_height_ratio'},
                'traces': [{'id': 'NormSpec', 'color': 'purple'}],
            }
            mp.write_text(json.dumps(meta), encoding='utf-8')
            rc = digitize.execute(ip, mp, op)
            self.assertEqual(rc, 0)
            report = json.loads((op / 'result.json').read_text(encoding='utf-8'))
            self.assertEqual(report['status'], 'completed')
            self.assertEqual(report['calibration']['y']['type'], 'height')
            _, by_s = _read_csv_by_series(op / 'data.csv')
            pts = by_s['NormSpec']
            self.assertGreater(len(pts), 150)
            errs = [abs(y - (0.25 + 0.05 * x)) for x, y in pts]
            self.assertLess(sum(errs) / len(errs), 0.015)

    def test_auto_roi_vertical_bar_chart_plain_meta(self):
        """Vertical bar chart without schema, plot ROI, or baseline_pixel."""
        plt = _make_mpl_fig()
        with tempfile.TemporaryDirectory(prefix='s05-bars-') as tmp:
            d = Path(tmp)
            ip, mp, op = runtime_paths(d)
            fig, ax = plt.subplots(figsize=(6.0, 4.0), dpi=110)
            x_pos = [1.0, 2.0, 3.0, 4.0]
            h_a = [2.5, 5.0, 3.5, 7.0]
            h_b = [4.0, 3.0, 6.0, 4.5]
            ax.bar([x - 0.18 for x in x_pos], h_a, width=0.32, color='#1f77b4')
            ax.bar([x + 0.18 for x in x_pos], h_b, width=0.32, color='#ff7f0e')
            ax.set_xlim(0, 5)
            ax.set_ylim(0, 8)
            ax.set_xlabel('Group')
            ax.set_ylabel('Yield')
            fig.tight_layout()
            fig.savefig(ip, dpi=110)
            plt.close(fig)

            meta = {
                'chart_type': 'bar',
                'x_axis': {'label': 'Group', 'range': [0, 5], 'ticks': [1, 2, 3, 4]},
                'y_axis': {'label': 'Yield', 'range': [0, 8], 'ticks': [0, 2, 4, 6, 8]},
                'datasets': [
                    {'name': 'Method A', 'color': 'tab:blue'},
                    {'name': 'Method B', 'color': 'tab:orange'},
                ],
            }
            mp.write_text(json.dumps(meta), encoding='utf-8')
            rc = digitize.execute(ip, mp, op)
            self.assertEqual(rc, 0)
            report = json.loads((op / 'result.json').read_text(encoding='utf-8'))
            self.assertEqual(report['status'], 'completed')
            _, by_s = _read_csv_by_series(op / 'data.csv')
            self.assertEqual(len(by_s['Method A']), 4)
            self.assertEqual(len(by_s['Method B']), 4)
            for (_, rec_y), exp_y in zip(by_s['Method A'], h_a):
                self.assertAlmostEqual(rec_y, exp_y, delta=0.2)
            for (_, rec_y), exp_y in zip(by_s['Method B'], h_b):
                self.assertAlmostEqual(rec_y, exp_y, delta=0.2)
            svg = (op / 'figure.svg').read_text(encoding='utf-8')
            self.assertIn('<text', svg)
            self.assertNotIn('<image', svg)
            self.assertIn('data-series-0-object-0', svg)
            self.assertIn('data-series-1-object-3', svg)


if __name__ == '__main__':
    unittest.main(verbosity=2)
