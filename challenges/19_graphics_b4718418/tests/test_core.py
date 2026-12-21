"""Independent synthetic checks. All pixel fixtures/exports are outside the package."""
import sys
sys.dont_write_bytecode = True

import base64
import contextlib
import copy
import hashlib
import io
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

PACKAGE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PACKAGE))
import numpy as np
from PIL import Image, TiffImagePlugin
import imaging as core
import make_figure as app

SCRATCH = PACKAGE.parents[1] / '_scratch'
SCRATCH.mkdir(exist_ok=True)


def dump(path, obj):
    Path(path).write_text(json.dumps(obj, ensure_ascii=False), encoding='utf-8')


def tiff(path, pages, xml=None):
    images = [Image.fromarray(p) for p in pages]
    opts = {'save_all': True, 'append_images': images[1:], 'compression': 'raw'}
    if xml is not None:
        tags = TiffImagePlugin.ImageFileDirectory_v2()
        tags[270] = xml
        opts['tiffinfo'] = tags
    images[0].save(path, **opts)


def ome(swapped=False, z=1):
    mapping = '<TiffData/>' if not swapped else (
        '<TiffData IFD="0" FirstC="1" PlaneCount="1"/>'
        '<TiffData IFD="1" FirstC="0" PlaneCount="1"/>')
    return (f'<OME xmlns="http://www.openmicroscopy.org/Schemas/OME/2016-06">'
            '<Image ID="Image:0" Name="A"><Pixels ID="Pixels:0" DimensionOrder="XYCZT" '
            f'Type="uint16" SizeX="64" SizeY="40" SizeC="2" SizeZ="{z}" SizeT="1" '
            'PhysicalSizeX="0.2" PhysicalSizeY="0.3" SignificantBits="12">'
            '<Channel ID="Channel:0" Name="Blue" SamplesPerPixel="1"/>'
            '<Channel ID="Channel:1" Name="Red" SamplesPerPixel="1"/>'
            f'{mapping}</Pixels></Image></OME>')


def fixture(root):
    root.mkdir(exist_ok=True)
    pages = {}
    specs = []
    for i, sid in enumerate(('A', 'B')):
        h, w = (40, 64) if i == 0 else (32, 72)
        yy, xx = np.indices((h, w))
        blue = ((xx * 47 + yy * 31 + i * 120) % 4096).astype(np.uint16)
        red = ((xx * 13 + yy * 79 + i * 800) % 4096).astype(np.uint16)
        # Distinct edge fiducials expose flips/crops and true 16-bit range.
        blue[0, 0], blue[-1, -1], red[0, -1], red[-1, 0] = 4095, 23, 4000, 1234
        order = [blue, red] if i == 0 else [red, blue]
        mapping = {'Blue': 0, 'Red': 1} if i == 0 else {'Blue': 1, 'Red': 0}
        tiff(root / f'{sid}.tif', order)
        metadata = {'sample_id': sid, 'bit_depth': 12,
                    'physical_pixel_size': {'x': 200, 'y': 300, 'unit': 'nm'} if i == 0 else
                                           {'x': .0004, 'y': .0006, 'unit': 'mm'},
                    'planes': [{'page': p, 'channel': c, 'sample_id': sid} for c, p in mapping.items()]}
        dump(root / f'{sid}.json', metadata)
        specs.append({'id': sid, 'file': f'{sid}.tif', 'planes': mapping})
        pages[sid] = {'Blue': blue, 'Red': red}
    plan = {'format': 'local-fluorescence-v1', 'case_id': 'synthetic-not-official',
            'samples': specs,
            'channels': [{'id': 'Blue', 'rgb': [0, 0, 1],
                          'range': {'policy': 'pooled_percentile', 'percentiles': [5, 95]}},
                         {'id': 'Red', 'rgb': [1, 0, 0], 'range': [0, 4095]}],
            'panels': [{'label': 'Blue', 'channels': ['Blue'], 'mode': 'single'},
                       {'label': 'Red', 'channels': ['Red'], 'mode': 'single'},
                       {'label': 'Merge', 'channels': ['Blue', 'Red'], 'mode': 'add_clip'}],
            'scale_bar': {'length': 2, 'unit': 'um', 'color': 'white', 'location': 'lower right'},
            'layout': {'cell_width_in': 1.5, 'cell_height_in': 1.25, 'font_pt': 8},
            'provenance': [{'field': k, 'path': 'figure.json', 'anchor': '/' + k}
                           for k in ('case_id', 'samples', 'channels', 'panels', 'scale_bar')]}
    dump(root / 'figure.json', plan)
    return plan, pages


class ScientificCore(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='fluorescence-test-', dir=SCRATCH)
        self.work = Path(self.temp.name)
        self.input = self.work / 'input'
        self.output = self.work / 'output'
        self.plan, self.pages = fixture(self.input)

    def tearDown(self):
        self.temp.cleanup()

    def save(self):
        dump(self.input / 'figure.json', self.plan)

    def run_core(self, expected=0):
        self.save()
        with contextlib.redirect_stderr(io.StringIO()):
            code = app.run(self.input, self.output)
        self.assertEqual(code, expected)
        self.report = json.loads((self.output / 'figure_info.json').read_text(encoding='utf-8'))
        return self.report

    def load(self, index=0, used=None):
        return core.load_sample(self.input, self.plan['samples'][index], used if used is not None else set(), np, Image)

    def test_01_unit_conversions(self):
        for value, unit, expected in ((200, 'nm', .2), (.0004, 'mm', .4),
                                      (1, 'µm', 1), (2, 'μm', 2), (1e-6, 'm', 1),
                                      (10000, 'Å', 1), (1e6, 'pm', 1)):
            self.assertAlmostEqual(core.um(value, unit), expected)

    def test_02_unknown_or_zero_units_block(self):
        for value, unit in ((0, 'um'), (1, 'pixel'), (float('nan'), 'um')):
            with self.assertRaises(core.Blocked):
                core.um(value, unit)

    def test_03_real_uint16_multipage_swapped_mapping(self):
        for i, sid in enumerate(('A', 'B')):
            data, record = self.load(i)
            self.assertEqual(record['frame_count'], 2)
            for cid in ('Blue', 'Red'):
                np.testing.assert_array_equal(data[cid], self.pages[sid][cid])
                self.assertEqual(data[cid].dtype, np.dtype('uint16'))
                self.assertGreater(int(data[cid].max()), 255)

    def test_04_mismatched_page_rejected(self):
        self.plan['samples'][0]['planes'] = {'Blue': 1, 'Red': 0}
        with self.assertRaisesRegex(core.Blocked, 'Channel/page mismatch'):
            self.load()

    def test_05_missing_metadata_blocked_with_actual_result(self):
        (self.input / 'A.json').unlink()
        report = self.run_core(2)
        self.assertEqual(report['case_status'], 'blocked')
        self.assertEqual(report['case_id'], self.plan['case_id'])
        self.assertTrue(report['missing_information'])
        self.assertFalse((self.output / 'figure.svg').exists())
        self.assertTrue((self.output / 'result.json').is_file())

    def test_06_sample_mismatch(self):
        meta = core.read_json(self.input / 'A.json')
        meta['sample_id'] = 'wrong'
        dump(self.input / 'A.json', meta)
        with self.assertRaisesRegex(core.Blocked, 'sample_id mismatch'):
            self.load()

    def test_07_8bit_not_promoted_to_16bit(self):
        tiff(self.input / 'A.tif', [np.zeros((40, 64), np.uint8)] * 2)
        with self.assertRaisesRegex(core.Blocked, 'unsigned 16-bit'):
            self.load()

    def test_08_meaningful_bit_depth(self):
        meta = core.read_json(self.input / 'A.json')
        meta['bit_depth'] = 8
        dump(self.input / 'A.json', meta)
        with self.assertRaisesRegex(core.Blocked, 'exceed declared'):
            self.load()

    def test_09_channel_shape_mismatch(self):
        tiff(self.input / 'A.tif', [np.ones((40, 64), np.uint16), np.ones((41, 64), np.uint16)])
        with self.assertRaisesRegex(core.Blocked, 'share shape'):
            self.load()

    def test_10_duplicate_raw_page_not_reused(self):
        used = set()
        self.load(0, used)
        with self.assertRaisesRegex(core.Blocked, 'Duplicate raw page'):
            self.load(0, used)

    def test_11_ome_xml_default_planes(self):
        (self.input / 'A.json').unlink()
        tiff(self.input / 'A.tif', [self.pages['A']['Blue'], self.pages['A']['Red']], ome())
        data, info = self.load()
        np.testing.assert_array_equal(data['Blue'], self.pages['A']['Blue'])
        self.assertEqual(info['pixel_size_um'], [.2, .3])
        self.assertTrue(any(s['kind'] == 'OME-XML' for s in info['sources']))

    def test_12_ome_explicit_swapped_ifds(self):
        (self.input / 'A.json').unlink()
        self.plan['samples'][0]['planes'] = {'Blue': 1, 'Red': 0}
        tiff(self.input / 'A.tif', [self.pages['A']['Red'], self.pages['A']['Blue']], ome(True))
        data, _ = self.load()
        np.testing.assert_array_equal(data['Blue'], self.pages['A']['Blue'])

    def test_13_ome_sidecar_conflict(self):
        tiff(self.input / 'A.tif', [self.pages['A']['Blue'], self.pages['A']['Red']], ome())
        meta = core.read_json(self.input / 'A.json')
        meta['physical_pixel_size']['x'] = 201
        dump(self.input / 'A.json', meta)
        with self.assertRaisesRegex(core.Blocked, 'Conflicting OME'):
            self.load()

    def test_14_ome_no_silent_z_projection(self):
        with self.assertRaisesRegex(core.Blocked, 'Z/T >1'):
            core.ome_metadata(ome(z=2))

    def test_15_shared_histogram_percentile_independent_numpy_oracle(self):
        arrays = [self.load(i)[0] for i in range(2)]
        ranges = core.display_ranges(self.plan['channels'], arrays, np)
        oracle = np.percentile(np.concatenate([a['Blue'].ravel() for a in arrays]), [5, 95])
        np.testing.assert_allclose(ranges['Blue']['range'], oracle, rtol=0, atol=1e-10)
        self.assertEqual(ranges['Red']['range'], [0, 4095])
        self.assertNotEqual(float(np.percentile(arrays[0]['Blue'], 5)), oracle[0])

    def test_16_histogram_linear_quantiles_with_ties(self):
        x = np.array([0, 0, 0, 2, 255, 65535], np.uint16)
        hist = np.bincount(x, minlength=65536)
        for q in (0, 1, 25, 50, 75, 99, 100):
            self.assertAlmostEqual(core.histogram_percentile(hist, q, np), float(np.percentile(x, q)))

    def test_17_float_gamma_and_merge_no_intermediate_round(self):
        arr = np.array([[0, 25, 50, 100]], np.uint16)
        p = {'range': [0, 100], 'gamma': 2, 'rgb': [1, .5, 0]}
        actual = core.colorize(arr, p, np)
        oracle = np.sqrt(arr / 100)[:, :, None] * np.array([1, .5, 0])
        np.testing.assert_allclose(actual, oracle)
        for mode, value in (('add_clip', np.minimum(oracle * 2, 1)), ('max', oracle)):
            result = core.compose({'a': actual, 'b': actual}, {'channels': ['a', 'b'], 'mode': mode}, np)
            np.testing.assert_array_equal(result, np.floor(value * 255 + .5).astype(np.uint8))

    def test_18_constant_range_blocks(self):
        for c in self.plan['channels']:
            c['range'] = {'policy': 'pooled_minmax'}
        data = [{'Blue': np.zeros((2, 2), np.uint16), 'Red': np.zeros((2, 2), np.uint16)}]
        with self.assertRaisesRegex(core.Blocked, 'Degenerate'):
            core.display_ranges(self.plan['channels'], data, np)

    def test_19_full_end_to_end_artifacts_and_trace(self):
        before = {p.name: core.sha(p) for p in self.input.iterdir()}
        report = self.run_core()
        after = {p.name: core.sha(p) for p in self.input.iterdir()}
        self.assertEqual(before, after)
        self.assertEqual(report['case_status'], 'completed')
        self.assertEqual(report['parse_status'], 'ok')
        self.assertFalse(report['official_contract_verified'])
        local_result = core.read_json(self.output / 'result.json')
        self.assertEqual(local_result['case_id'], self.plan['case_id'])
        self.assertEqual(local_result['schema_kind'], 'local_runtime_report_not_official')
        self.assertEqual(report['visual_review'], 'not_performed')
        self.assertTrue(all(v['status'] == 'pass' for v in report['verification']))
        self.assertEqual(report['samples'][0]['sources'][0]['sha256'], before['A.tif'])
        for name in app.ARTIFACTS + app.RECORDS:
            self.assertTrue((self.output / name).is_file())

    def test_20_fractional_bar_anisotropic_and_aspect(self):
        self.plan['scale_bar']['length'] = 2.3
        report = self.run_core()
        for info in report['figure']['panels']:
            xum = .2 if info['sample_id'] == 'A' else .4
            self.assertAlmostEqual(info['scale_bar']['length_raw_px'], 2.3 / xum)
            self.assertAlmostEqual(info['scale_bar']['x1_raw_px'] - info['scale_bar']['x0_raw_px'], 2.3 / xum)
            h, w = info['shape_yx']
            self.assertAlmostEqual(info['axes_inches'][2] / info['axes_inches'][3], w / h)
        self.assertEqual(report['samples'][0]['pixel_size_um'], [.2, .3])

    def test_21_svg_actual_pixels_and_editable_text(self):
        report = self.run_core()
        root = ET.parse(self.output / 'figure.svg').getroot()
        images = root.findall('.//{http://www.w3.org/2000/svg}image')
        self.assertEqual(len(images), 6)
        texts = ''.join(''.join(t.itertext()) for t in root.findall('.//{http://www.w3.org/2000/svg}text'))
        self.assertIn('Merge', texts)
        self.assertIn('2 um', texts)
        low, high = report['channels']['Blue']['range']
        for el, info in zip(images, report['figure']['panels']):
            href = el.attrib['{http://www.w3.org/1999/xlink}href']
            with Image.open(io.BytesIO(base64.b64decode(href.split(',')[1]))) as image:
                pixels = np.asarray(image.convert('RGB'))
            sid = info['sample_id']
            blue = np.clip((self.pages[sid]['Blue'].astype(float) - low) / (high - low), 0, 1)
            red = self.pages[sid]['Red'].astype(float) / 4095
            expected = np.zeros((*blue.shape, 3))
            if 'Blue' in info['channels']:
                expected[..., 2] = blue
            if 'Red' in info['channels']:
                expected[..., 0] = red
            np.testing.assert_array_equal(pixels, np.floor(expected * 255 + .5).astype(np.uint8))

    def test_22_png_actual_300dpi(self):
        report = self.run_core()
        with Image.open(self.output / 'figure.png') as im:
            self.assertEqual(list(im.size), report['figure']['png_size_px'])
            self.assertTrue(all(abs(v - 300) < .02 for v in im.info['dpi']))

    def test_23_long_bar_blocks_without_changed_length(self):
        self.plan['scale_bar']['length'] = 100
        report = self.run_core(2)
        self.assertIn('too long', report['missing_information'][0])
        self.assertFalse((self.output / 'figure.svg').exists())

    def test_24_unknown_schema_not_fake_official(self):
        dump(self.input / 'figure.json', {'official_unknown_shape': True})
        with contextlib.redirect_stderr(io.StringIO()):
            code = app.run(self.input, self.output)
        self.assertEqual(code, 2)
        result = core.read_json(self.output / 'result.json')
        self.assertFalse(result['official_contract_verified'])
        self.assertIn('local', result['schema_kind'])

    def test_25_preserve_actual_case_id(self):
        dump(self.input / 'case.json', {'case_id': 'real-id-must-not-be-replaced'})
        report = self.run_core(2)
        self.assertEqual(report['case_id'], 'real-id-must-not-be-replaced')

    def test_26_non_empty_output_dir_safe_overwrite(self):
        self.output.mkdir()
        keep = self.output / 'keep.txt'
        keep.write_text('do-not-delete', encoding='utf-8')
        old = self.output / 'figure.png'
        old.write_bytes(b'old-stale-png')
        report = self.run_core(0)
        self.assertEqual(report['status'], 'completed')
        self.assertEqual(report['case_status'], 'completed')
        self.assertEqual(report['parse_status'], 'ok')
        self.assertEqual(keep.read_text(encoding='utf-8'), 'do-not-delete')
        self.assertTrue(old.read_bytes().startswith(b'\x89PNG'))
        self.assertIn('keep.txt', report['diagnostics']['output_dir_preexisting_files'])

    def test_27_json_duplicate_and_nonfinite(self):
        p = self.input / 'bad.json'
        for value in ('{"x":1,"x":2}', '{"x":NaN}'):
            p.write_text(value, encoding='utf-8')
            with self.assertRaises(core.Blocked):
                core.read_json(p)

    def test_28_input_path_escape(self):
        with self.assertRaisesRegex(core.Blocked, 'escapes'):
            core.source(self.input, '../outside.tif')

    def test_29_actual_cli_two_positional_arguments(self):
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1', MPLBACKEND='Agg')
        cmd = [sys.executable, '-u', '-B', str(PACKAGE / 'make_figure.py'), str(self.input), str(self.output)]
        result = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=90)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(core.read_json(self.output / 'result.json')['case_status'], 'completed')

    def test_30_runtime_result_adapter_validated_against_synthetic_contract(self):
        # This is a deliberately different TEST contract, never an official-schema claim.
        self.output.mkdir()
        dump(self.input / 'test_contract.json', {'required': ['identifier', 'outcome', 'files']})
        code = '''CONTRACT_SOURCE = 'test_contract.json'
CASE_ID_PATH = ['identifier']
def make_result(report):
    return {'identifier': report['case_id'],
            'outcome': 'done' if report['case_status'] == 'completed' else 'error',
            'files': [x['path'] for x in report['artifacts'].values()]}
def validate_result(result):
    assert set(result) == {'identifier', 'outcome', 'files'}
    assert isinstance(result['identifier'], str)
    assert result['outcome'] in ('done', 'error')
    from pathlib import Path
    assert all(Path(p).is_file() for p in result['files'])
'''
        (self.output / 'runtime_adapter.py').write_text(code, encoding='utf-8')
        report = self.run_core()
        self.assertTrue(report['official_contract_verified'])
        result = core.read_json(self.output / 'result.json')
        self.assertEqual(set(result), {'identifier', 'outcome', 'files'})
        self.assertEqual(result['outcome'], 'done')

    def test_31_result_adapter_must_preserve_exact_case_id(self):
        self.output.mkdir()
        dump(self.input / 'case.json', {'case_id': 'source-case-17'})
        self.plan['case_id'] = 'source-case-17'
        dump(self.input / 'test_contract.json', {'required': ['identifier', 'outcome', 'files']})
        code = '''CONTRACT_SOURCE = 'test_contract.json'
CASE_ID_PATH = ['identifier']
def make_result(report):
    return {'identifier': 'wrong-case', 'outcome': 'done', 'files': []}
def validate_result(result):
    return True
'''
        (self.output / 'runtime_adapter.py').write_text(code, encoding='utf-8')
        report = self.run_core(2)
        self.assertEqual(report['case_id'], 'source-case-17')
        self.assertFalse(report['official_contract_verified'])
        self.assertIn('does not preserve', report['missing_information'][0])
        local_result = core.read_json(self.output / 'result.json')
        self.assertEqual(local_result['case_id'], 'source-case-17')
        self.assertIn('local', local_result['schema_kind'])

    def test_32_unfamiliar_input_schema_normalized_at_runtime(self):
        self.output.mkdir()
        actual = {'case_token': self.plan['case_id'], 'request': copy.deepcopy(self.plan)}
        # Source pointers must reference actual new nesting.
        for ref in actual['request']['provenance']:
            ref['anchor'] = '/request' + ref['anchor']
        dump(self.input / 'figure.json', actual)
        (self.output / 'runtime_adapter.py').write_text(
            "import json\ndef normalize(input_dir):\n"
            "    return json.loads((input_dir / 'figure.json').read_text(encoding='utf-8'))['request']\n",
            encoding='utf-8')
        with contextlib.redirect_stderr(io.StringIO()):
            code = app.run(self.input, self.output)
        self.assertEqual(code, 0)
        self.assertEqual(core.read_json(self.output / 'result.json')['case_status'], 'completed')

    def test_33_failed_contract_adapter_does_not_claim_success(self):
        self.output.mkdir()
        dump(self.input / 'test_contract.json', {'required': ['test_only']})
        (self.output / 'runtime_adapter.py').write_text(
            "CONTRACT_SOURCE='test_contract.json'\ndef make_result(report):\n    return {}\n"
            "def validate_result(result):\n    raise ValueError('missing test_only')\n", encoding='utf-8')
        report = self.run_core(2)
        self.assertEqual(report['case_status'], 'blocked')
        self.assertFalse(report['official_contract_verified'])
        self.assertTrue((self.output / 'figure.svg').is_file())

    def test_34_ambiguous_sidecar(self):
        dump(self.input / 'A.tif.json', core.read_json(self.input / 'A.json'))
        with self.assertRaisesRegex(core.Blocked, 'Ambiguous'):
            self.load()

    def test_35_unknown_merge_and_layout_rejected(self):
        for bad in ('mode', 'layout'):
            p = copy.deepcopy(self.plan)
            if bad == 'mode':
                p['panels'][0]['mode'] = 'screen'
            else:
                p['layout']['crop'] = True
            with self.assertRaises(core.Blocked):
                app.validate_plan(p, self.input)

    def test_36_unresolved_provenance(self):
        self.plan['provenance'][0]['anchor'] = '/not_real'
        with self.assertRaisesRegex(core.Blocked, 'Unresolved'):
            app.validate_plan(self.plan, self.input)

    def test_37_plain_organizer_figure_json_sidecar_and_ome_nonempty_outdir(self):
        org_in = self.work / 'organizer_in'
        org_out = self.work / 'organizer_out'
        org_in.mkdir()
        org_out.mkdir()
        sentinel = org_out / 'preexisting_note.txt'
        sentinel.write_text('keep-me', encoding='utf-8')
        (org_out / 'result.json').write_text('{"status": "stale"}\n', encoding='utf-8')

        yy1, xx1 = np.indices((48, 80))
        dapi_wt = ((xx1 * 37 + yy1 * 29 + 100) % 4096).astype(np.uint16)
        gfp_wt = ((xx1 * 19 + yy1 * 53 + 200) % 4096).astype(np.uint16)
        tiff(org_in / 'wt.tif', [dapi_wt, gfp_wt])
        dump(org_in / 'wt.json', {
            'pixel_size': 250,
            'unit': 'nm',
            'bit_depth': 12,
            'channels': ['DAPI', 'GFP'],
        })

        yy2, xx2 = np.indices((40, 60))
        dapi_ko = ((xx2 * 41 + yy2 * 23 + 400) % 4096).astype(np.uint16)
        gfp_ko = ((xx2 * 17 + yy2 * 67 + 900) % 4096).astype(np.uint16)
        ome_ko = (
            '<OME xmlns="http://www.openmicroscopy.org/Schemas/OME/2016-06">'
            '<Image ID="Image:0" Name="KO"><Pixels ID="Pixels:0" DimensionOrder="XYCZT" '
            'Type="uint16" SizeX="60" SizeY="40" SizeC="2" SizeZ="1" SizeT="1" '
            'PhysicalSizeX="0.5" PhysicalSizeY="0.5" PhysicalSizeXUnit="&#181;m" PhysicalSizeYUnit="&#181;m" '
            'SignificantBits="12">'
            '<Channel ID="Channel:0" Name="GFP" SamplesPerPixel="1"/>'
            '<Channel ID="Channel:1" Name="DAPI" SamplesPerPixel="1"/>'
            '<TiffData/>'
            '</Pixels></Image></OME>'
        )
        # Note swapped page order in KO: IFD 0 = GFP, IFD 1 = DAPI
        tiff(org_in / 'ko.tif', [gfp_ko, dapi_ko], ome_ko)

        # Plain real organizer figure.json (no local-fluorescence-v1, no provenance, plus unknown keys)
        dump(org_in / 'figure.json', {
            'title': 'WT vs KO Immunofluorescence',
            'samples': [
                {'id': 'WT', 'label': 'Wild Type', 'file': 'wt.tif'},
                {'id': 'KO', 'label': 'Knockout', 'file': 'ko.tif'},
            ],
            'channels': [
                {'name': 'DAPI', 'color': '#0000FF'},
                {'name': 'GFP', 'color': 'green'},
            ],
            'panels': ['DAPI', 'GFP', 'Merge'],
            'display_range': {'policy': 'pooled_percentile', 'percentiles': [2, 98]},
            'scale_bar': {'length': 10, 'unit': 'um', 'position': 'bottom_right', 'color': 'white'},
            'experiment_notes': 'synthetic organizer test metadata',
            'microscope_model': 'Confocal-SIM',
        })

        env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1', MPLBACKEND='Agg')
        cmd = [sys.executable, '-u', '-B', str(PACKAGE / 'make_figure.py'), str(org_in), str(org_out)]
        proc = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=90)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(sentinel.read_text(encoding='utf-8'), 'keep-me')
        for fname in app.ARTIFACTS + app.RECORDS:
            self.assertTrue((org_out / fname).is_file(), f'Missing output: {fname}')

        res = core.read_json(org_out / 'result.json')
        info = core.read_json(org_out / 'figure_info.json')
        self.assertEqual(res['status'], 'completed')
        self.assertEqual(res['case_status'], 'completed')
        self.assertEqual(res['parse_status'], 'ok')
        self.assertEqual(info['diagnostics']['schema_mode'], 'organizer_auto')
        self.assertIn('/experiment_notes', info['diagnostics']['ignored_keys'])
        self.assertIn('/microscope_model', info['diagnostics']['ignored_keys'])

        # Verify shared display ranges match independent pooled NumPy percentiles across WT + KO
        oracle_dapi = np.percentile(np.concatenate([dapi_wt.ravel(), dapi_ko.ravel()]), [2, 98])
        oracle_gfp = np.percentile(np.concatenate([gfp_wt.ravel(), gfp_ko.ravel()]), [2, 98])
        np.testing.assert_allclose(info['channels']['DAPI']['range'], oracle_dapi, rtol=0, atol=1e-10)
        np.testing.assert_allclose(info['channels']['GFP']['range'], oracle_gfp, rtol=0, atol=1e-10)
        self.assertTrue(info['channels']['DAPI']['shared_across_samples'])
        self.assertTrue(info['channels']['GFP']['shared_across_samples'])

        # Verify exact physical scale-bar pixel lengths and consistent ranges on every panel
        wt_panels = [p for p in info['figure']['panels'] if p['sample_id'] == 'WT']
        ko_panels = [p for p in info['figure']['panels'] if p['sample_id'] == 'KO']
        self.assertEqual(len(wt_panels), 3)
        self.assertEqual(len(ko_panels), 3)
        for p in wt_panels:
            self.assertAlmostEqual(p['scale_bar']['length_raw_px'], 10.0 / 0.25)
            self.assertEqual(p['shape_yx'], [48, 80])
        for p in ko_panels:
            self.assertAlmostEqual(p['scale_bar']['length_raw_px'], 10.0 / 0.5)
            self.assertEqual(p['shape_yx'], [40, 60])

        # Verify SVG editable text + native embedded PNGs + 300 dpi PNG + PDF header
        svg = ET.parse(org_out / 'figure.svg').getroot()
        self.assertEqual(len(svg.findall('.//{http://www.w3.org/2000/svg}image')), 6)
        svg_text = ''.join(''.join(t.itertext()) for t in svg.findall('.//{http://www.w3.org/2000/svg}text'))
        self.assertIn('Wild Type', svg_text)
        self.assertIn('Knockout', svg_text)
        self.assertIn('Merge', svg_text)
        self.assertIn('10 um', svg_text)
        with Image.open(org_out / 'figure.png') as im:
            self.assertTrue(all(abs(v - 300) < 0.02 for v in im.info['dpi']))
        self.assertTrue((org_out / 'figure.pdf').read_bytes().startswith(b'%PDF-'))

    def test_38_plain_organizer_auto_discover_and_schema_key_alias(self):
        auto_in = self.work / 'auto_in'
        auto_out = self.work / 'auto_out'
        auto_in.mkdir()
        yy, xx = np.indices((36, 48))
        c0 = ((xx * 50 + yy * 20 + 50) % 4096).astype(np.uint16)
        c1 = ((xx * 20 + yy * 60 + 80) % 4096).astype(np.uint16)
        tiff(auto_in / 's1.tif', [c0, c1])
        tiff(auto_in / 's2.tif', [c0 // 2 + 10, c1 // 2 + 20])
        dump(auto_in / 'figure.json', {
            'channels': ['DAPI', 'RFP'],
            'pixel_size_um': 0.2,
            'bit_depth': 12,
            'display_ranges': {'DAPI': [0, 4095], 'RFP': {'vmin': 0, 'vmax': 4095}},
            'scale_bar_um': 2,
        })
        with contextlib.redirect_stderr(io.StringIO()):
            rc = app.run(auto_in, auto_out)
        self.assertEqual(rc, 0)
        res = core.read_json(auto_out / 'result.json')
        self.assertEqual(res['status'], 'completed')
        self.assertEqual(len(res['samples']), 2)
        self.assertEqual([p['label'] for p in res['normalized_plan']['panels']], ['DAPI', 'RFP', 'Merge'])

        # Also test schema='local-fluorescence-v1' alias
        alias_plan = copy.deepcopy(self.plan)
        alias_plan.pop('format')
        alias_plan['schema'] = 'local-fluorescence-v1'
        dump(self.input / 'figure.json', alias_plan)
        with contextlib.redirect_stderr(io.StringIO()):
            rc2 = app.run(self.input, self.work / 'alias_out')
        self.assertEqual(rc2, 0)


if __name__ == '__main__':
    unittest.main(verbosity=2)
