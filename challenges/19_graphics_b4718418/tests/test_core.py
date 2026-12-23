"""Synthetic verification suite for S03 fluorescence microscopy plate generator.

Uses only stdlib, Pillow (PIL.Image), NumPy, and Matplotlib (no tifffile or scikit-image).
All temporary inputs and outputs are created inside tempfile.TemporaryDirectory().
"""
import sys
sys.dont_write_bytecode = True

import base64
import io
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET

import numpy as np
from PIL import Image, TiffImagePlugin

PKG_DIR = Path(__file__).resolve().parents[1]
if str(PKG_DIR) not in sys.path:
    sys.path.insert(0, str(PKG_DIR))

import imaging
import make_figure


def _write_multipage_tiff(path: Path, pages: list[np.ndarray], description: str | None = None) -> None:
    imgs = [Image.fromarray(p.astype(np.uint16)) for p in pages]
    opts = {'save_all': True, 'append_images': imgs[1:], 'compression': 'raw'}
    if description is not None:
        tags = TiffImagePlugin.ImageFileDirectory_v2()
        tags[270] = description
        opts['tiffinfo'] = tags
    imgs[0].save(path, **opts)


def _write_be_single_tiff(path: Path, arr: np.ndarray) -> None:
    """Write a minimal big-endian (MM / I;16B) 16-bit grayscale TIFF."""
    h, w = arr.shape
    pixel_bytes = arr.astype('>u2').tobytes()
    entries = [
        (256, 4, 1, w),
        (257, 4, 1, h),
        (258, 3, 1, 16 << 16),
        (259, 3, 1, 1 << 16),
        (262, 3, 1, 1 << 16),
        (273, 4, 1, 134),
        (277, 3, 1, 1 << 16),
        (278, 4, 1, h),
        (279, 4, 1, len(pixel_bytes)),
        (339, 3, 1, 1 << 16),
    ]
    buf = bytearray(b'MM' + struct.pack('>HI', 42, 8) + struct.pack('>H', len(entries)))
    for tag, typ, cnt, val in entries:
        buf += struct.pack('>HHII', tag, typ, cnt, val)
    buf += struct.pack('>I', 0) + pixel_bytes
    path.write_bytes(bytes(buf))


def _make_ome_xml(
    size_x: int,
    size_y: int,
    phys_x: float,
    channels: list[tuple[str, float]],
    phys_unit: str | None = '&#181;m',
    sig_bits: int | None = 12,
    tiff_data_map: list[tuple[int, int]] | None = None,
) -> str:
    unit_attr = f' PhysicalSizeXUnit="{phys_unit}" PhysicalSizeYUnit="{phys_unit}"' if phys_unit is not None else ''
    bits_attr = f' SignificantBits="{sig_bits}"' if sig_bits is not None else ''
    ch_xml = ''.join(
        f'<Channel ID="Channel:0:{idx}" Name="{name}" SamplesPerPixel="1" '
        f'EmissionWavelength="{em}" EmissionWavelengthUnit="nm"/>'
        for idx, (name, em) in enumerate(channels)
    )
    if tiff_data_map is None:
        td_xml = ''.join(
            f'<TiffData FirstC="{idx}" FirstT="0" FirstZ="0" IFD="{idx}" PlaneCount="1"/>'
            for idx in range(len(channels))
        )
    else:
        td_xml = ''.join(
            f'<TiffData FirstC="{fc}" FirstT="0" FirstZ="0" IFD="{ifd}" PlaneCount="1"/>'
            for fc, ifd in tiff_data_map
        )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<OME xmlns="http://www.openmicroscopy.org/Schemas/OME/2016-06">'
        '<Image ID="Image:0" Name="Sample">'
        f'<Pixels ID="Pixels:0" DimensionOrder="XYCZT" Type="uint16"{bits_attr} '
        f'SizeX="{size_x}" SizeY="{size_y}" SizeC="{len(channels)}" SizeZ="1" SizeT="1" '
        f'PhysicalSizeX="{phys_x}" PhysicalSizeY="{phys_x}"{unit_attr}>'
        f'{ch_xml}{td_xml}'
        '</Pixels></Image></OME>'
    )


def _synth_channel(h: int, w: int, seed: int, peak: int, bg: int = 100) -> np.ndarray:
    rng = np.random.default_rng(seed)
    img = rng.normal(loc=bg, scale=12.0, size=(h, w))
    yy, xx = np.indices((h, w))
    # Draw asymmetric bright blobs + corner fiducial so flips/crops are caught immediately.
    cy1, cx1 = int(h * 0.30), int(w * 0.32)
    cy2, cx2 = int(h * 0.68), int(w * 0.72)
    r1 = max(8, min(h, w) // 10)
    r2 = max(6, min(h, w) // 14)
    img += peak * np.exp(-((yy - cy1) ** 2 + (xx - cx1) ** 2) / (2.0 * (r1 ** 2)))
    img += (peak * 0.7) * np.exp(-((yy - cy2) ** 2 + (xx - cx2) ** 2) / (2.0 * (r2 ** 2)))
    img[2:8, 2:8] = peak  # top-left fiducial
    return np.clip(np.round(img), 0, 65535).astype(np.uint16)


def _parse_svg_audit(svg_path: Path) -> dict:
    root = ET.parse(svg_path).getroot()
    w_pt = float(root.attrib['width'].replace('pt', ''))
    h_pt = float(root.attrib['height'].replace('pt', ''))
    by_id = {}
    all_texts = []
    for el in root.iter():
        eid = el.attrib.get('id')
        if eid:
            by_id[eid] = el
        if el.tag.endswith('text'):
            m_sz = re.search(r'font-size:\s*([\d.]+)px', el.attrib.get('style', ''))
            all_texts.append({
                'text': el.text or '',
                'font_pt': float(m_sz.group(1)) if m_sz else None,
            })

    tiles = {}
    for eid, el in by_id.items():
        if eid.startswith('img-') or eid.startswith('merge-'):
            m = re.match(r'matrix\(([^)]+)\)', el.attrib['transform'])
            a, _b, _c, d, tx, ty = [float(x) for x in m.group(1).split()]
            iw, ih = float(el.attrib['width']), float(el.attrib['height'])
            disp_w, disp_h = abs(a) * iw, abs(d) * ih
            href = el.attrib.get('{http://www.w3.org/1999/xlink}href', el.attrib.get('href', ''))
            dec = np.array(Image.open(io.BytesIO(base64.b64decode(href.split(',', 1)[1]))).convert('RGB'))
            tiles[eid] = {
                'bbox': (tx, ty, tx + disp_w, ty + disp_h),
                'disp_w': disp_w,
                'disp_h': disp_h,
                'scale_x': a,
                'scale_y': d,
                'pixels': dec,
            }
    return {
        'w_pt': w_pt,
        'h_pt': h_pt,
        'w_cm': w_pt / 72.0 * 2.54,
        'h_cm': h_pt / 72.0 * 2.54,
        'by_id': by_id,
        'tiles': tiles,
        'all_texts': all_texts,
    }


def _scalebar_path_bbox(el) -> tuple[float, float, float, float, str]:
    paths = [c for c in el if c.tag.endswith('path')]
    assert len(paths) == 1, f'Expected 1 path in scalebar, found {len(paths)}'
    p = paths[0]
    nums = [float(x) for x in re.findall(r'[-+]?\d*\.?\d+', p.attrib['d'])]
    xs, ys = nums[0::2], nums[1::2]
    return min(xs), min(ys), max(xs), max(ys), p.attrib.get('style', '')


class TestFluorescenceFigureV2(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix='s03-v2-test-')
        self.work = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def _assert_common_invariants(self, audit: dict, target_width_cm: float) -> None:
        self.assertLessEqual(abs(audit['w_cm'] - target_width_cm), 0.05)
        # All SVG texts strictly 6-8 pt
        self.assertTrue(len(audit['all_texts']) > 0)
        for t in audit['all_texts']:
            self.assertIsNotNone(t['font_pt'])
            self.assertGreaterEqual(t['font_pt'], 6.0)
            self.assertLessEqual(t['font_pt'], 8.0)

        # Pairwise non-overlap & canvas containment of all image tiles
        gids = list(audit['tiles'].keys())
        for gid in gids:
            tx0, ty0, tx1, ty1 = audit['tiles'][gid]['bbox']
            self.assertGreaterEqual(tx0, -1e-3)
            self.assertGreaterEqual(ty0, -1e-3)
            self.assertLessEqual(tx1, audit['w_pt'] + 1e-3)
            self.assertLessEqual(ty1, audit['h_pt'] + 1e-3)
            # Upright positive scales, aspect error < 0.1%
            self.assertGreater(audit['tiles'][gid]['scale_x'], 0)
            self.assertGreater(audit['tiles'][gid]['scale_y'], 0)
            px_h, px_w = audit['tiles'][gid]['pixels'].shape[:2]
            aspect_err = abs((audit['tiles'][gid]['disp_w'] / audit['tiles'][gid]['disp_h']) - (px_w / px_h)) / (px_w / px_h)
            self.assertLess(aspect_err, 0.001, f'Aspect distortion on {gid}: {aspect_err}')

        for idx_a in range(len(gids)):
            for idx_b in range(idx_a + 1, len(gids)):
                ax0, ay0, ax1, ay1 = audit['tiles'][gids[idx_a]]['bbox']
                bx0, by0, bx1, by1 = audit['tiles'][gids[idx_b]]['bbox']
                overlaps = (ax0 < bx1 - 1e-3 and bx0 < ax1 - 1e-3 and ay0 < by1 - 1e-3 and by0 < ay1 - 1e-3)
                self.assertFalse(overlaps, f'Tiles overlap: {gids[idx_a]} vs {gids[idx_b]}')

    def test_01_ome_and_mixedcase_json_swapped_pages_diff_sizes(self):
        in_dir = self.work / 'in1'
        out_dir = self.work / 'out1'
        in_dir.mkdir()
        out_dir.mkdir()
        keep = out_dir / 'unrelated.txt'
        keep.write_text('keep-intact', encoding='utf-8')

        # Sample 1: 240x320 OME-TIFF with &#181;m unit, channels in page order [568, DAPI, 488]
        s1_dapi = _synth_channel(240, 320, seed=1, peak=1600)
        s1_488 = _synth_channel(240, 320, seed=2, peak=2100)
        s1_568 = _synth_channel(240, 320, seed=3, peak=1800)
        ome_xml = _make_ome_xml(
            320, 240, 0.108,
            [('Alexa Fluor 568', 603), ('DAPI', 461), ('Alexa Fluor 488', 519)],
            phys_unit='&#181;m', sig_bits=12,
        )
        _write_multipage_tiff(in_dir / 'ctrl.ome.tif', [s1_568, s1_dapi, s1_488], description=ome_xml)

        # Sample 2: 512x512 plain TIFF with ImageJ tag 270 + mixed-case JSON (nm unit, omitted SignificantBits -> 16)
        # Channels in page order [488, 568, DAPI]
        s2_dapi = _synth_channel(512, 512, seed=4, peak=1700)
        s2_488 = _synth_channel(512, 512, seed=5, peak=900)
        s2_568 = _synth_channel(512, 512, seed=6, peak=1950)
        _write_multipage_tiff(in_dir / 'treated.tif', [s2_488, s2_568, s2_dapi], description='ImageJ=1.54f\nimages=3\n')
        (in_dir / 'treated.json').write_text(json.dumps({
            'PHYSICALSIZEX': 250,
            'physicalSizeXUnit': 'nm',
            'CHANNELS': [
                {'NAME': 'Alexa Fluor 488', 'emissionWavelength': 519},
                {'name': 'Alexa Fluor 568', 'EMISSIONWAVELENGTH': 603},
                {'Name': 'DAPI', 'emissionwavelength': 461},
            ],
        }), encoding='utf-8')

        (in_dir / 'figure.json').write_text(json.dumps({
            'width_cm': 17.1,
            'samples': [
                {'name': 'Control', 'file': 'ctrl.ome.tif'},
                {'name': 'Treated', 'file': 'treated.tif'},
            ],
        }), encoding='utf-8')

        info = make_figure.build_figure(in_dir, out_dir)
        self.assertEqual(keep.read_text(encoding='utf-8'), 'keep-intact')
        for fn in ('figure.svg', 'figure.pdf', 'figure.png', 'figure_info.json'):
            self.assertTrue((out_dir / fn).is_file(), f'Missing {fn}')

        # Verify figure_info.json exact schema & wavelength ordering
        self.assertEqual([s['name'] for s in info['samples']], ['Control', 'Treated'])
        self.assertAlmostEqual(info['samples'][0]['pixel_size_um'], 0.108)
        self.assertAlmostEqual(info['samples'][1]['pixel_size_um'], 0.25)
        self.assertEqual(info['samples'][0]['bit_depth'], 12)
        self.assertEqual(info['samples'][1]['bit_depth'], 16)
        self.assertEqual([c['name'] for c in info['samples'][0]['channels']], ['DAPI', 'Alexa Fluor 488', 'Alexa Fluor 568'])
        self.assertEqual(info['samples'][0]['channels'], info['samples'][1]['channels'])

        # Verify display_min <= pooled median and display_max >= pooled p99
        raw_by_sample = [
            {'DAPI': s1_dapi, 'Alexa Fluor 488': s1_488, 'Alexa Fluor 568': s1_568},
            {'DAPI': s2_dapi, 'Alexa Fluor 488': s2_488, 'Alexa Fluor 568': s2_568},
        ]
        for ch_rec in info['samples'][0]['channels']:
            pooled = np.concatenate([r[ch_rec['name']].ravel() for r in raw_by_sample])
            self.assertLessEqual(ch_rec['display_min'], float(np.median(pooled)))
            self.assertGreaterEqual(ch_rec['display_max'], float(np.percentile(pooled, 99)))
            self.assertGreater(ch_rec['display_max'], ch_rec['display_min'])

        # Audit SVG structure, gids, bit-exact pixels, scale bars
        audit = _parse_svg_audit(out_dir / 'figure.svg')
        self._assert_common_invariants(audit, 17.1)
        expected_gids = [
            'img-1-1', 'img-1-2', 'img-1-3', 'merge-1',
            'img-2-1', 'img-2-2', 'img-2-3', 'merge-2',
            'chlabel-1', 'chlabel-2', 'chlabel-3', 'chlabel-merge',
            'name-1', 'name-2', 'scalebar-1', 'scalebar-2', 'scalelabel-1', 'scalelabel-2',
        ]
        for gid in expected_gids:
            self.assertIn(gid, audit['by_id'], f'Missing gid {gid}')

        # Verify native embedded resolutions and exact linear grayscale + Blue/Green/Magenta Merge pixels
        colors = [(0.0, 0.0, 1.0), (0.0, 1.0, 0.0), (1.0, 0.0, 1.0)]
        expected_shapes = [(240, 320), (512, 512)]
        for i in (1, 2):
            ch_list = info['samples'][i - 1]['channels']
            acc = np.zeros((*expected_shapes[i - 1], 3), dtype=np.float64)
            for k, ch_rec in enumerate(ch_list, start=1):
                raw = raw_by_sample[i - 1][ch_rec['name']]
                norm = np.clip((raw.astype(np.float64) - ch_rec['display_min']) / (ch_rec['display_max'] - ch_rec['display_min']), 0, 1)
                g_u8 = np.floor(norm * 255.0 + 0.5).astype(np.uint8)
                exp_gray = np.stack([g_u8, g_u8, g_u8], axis=-1)
                got_gray = audit['tiles'][f'img-{i}-{k}']['pixels']
                self.assertEqual(got_gray.shape[:2], expected_shapes[i - 1])
                np.testing.assert_array_equal(got_gray, exp_gray)
                for c_idx in range(3):
                    acc[:, :, c_idx] += norm * colors[k - 1][c_idx]
            exp_merge = np.floor(np.clip(acc, 0, 1) * 255.0 + 0.5).astype(np.uint8)
            np.testing.assert_array_equal(audit['tiles'][f'merge-{i}']['pixels'], exp_merge)

            # Verify sample i's independent scale bar accuracy (< 0.2%)
            sb_x0, sb_y0, sb_x1, sb_y1, style = _scalebar_path_bbox(audit['by_id'][f'scalebar-{i}'])
            self.assertNotIn('stroke-width', style)
            sb_w_pt = sb_x1 - sb_x0
            tx0, ty0, tx1, ty1 = audit['tiles'][f'merge-{i}']['bbox']
            self.assertGreaterEqual(sb_x0, tx0)
            self.assertLessEqual(sb_x1, tx1)
            self.assertGreaterEqual(sb_y0, ty0)
            self.assertLessEqual(sb_y1, ty1)
            sl_text = ''.join(audit['by_id'][f'scalelabel-{i}'].itertext()).strip()
            self.assertNotIn('um', sl_text)
            m_lbl = re.match(r'^(\d+)\s*(\u00b5m|nm)$', sl_text)
            self.assertIsNotNone(m_lbl, f'Bad scale label: {sl_text!r}')
            val_um = float(m_lbl.group(1)) * (1.0 if m_lbl.group(2) == '\u00b5m' else 1e-3)
            px_um = info['samples'][i - 1]['pixel_size_um']
            w_px = expected_shapes[i - 1][1]
            expected_sb_w_pt = (val_um / px_um) / w_px * (tx1 - tx0)
            rel_err = abs(sb_w_pt - expected_sb_w_pt) / expected_sb_w_pt
            self.assertLess(rel_err, 0.002)
            ratio = sb_w_pt / (tx1 - tx0)
            self.assertGreaterEqual(ratio, 0.08)
            self.assertLessEqual(ratio, 0.40)

        # PNG 300 dpi and PDF header
        with Image.open(out_dir / 'figure.png') as pim:
            self.assertTrue(all(abs(v - 300.0) < 0.1 for v in pim.info['dpi']))
        self.assertTrue((out_dir / 'figure.pdf').read_bytes().startswith(b'%PDF-'))

    def test_02_single_channel_no_merge_column(self):
        in_dir = self.work / 'in2'
        out_dir = self.work / 'out2'
        in_dir.mkdir()

        arr = _synth_channel(300, 400, seed=10, peak=2500)
        ome_xml = _make_ome_xml(400, 300, 0.16, [('GFP', 510)], phys_unit=None, sig_bits=None)
        _write_multipage_tiff(in_dir / 'only.ome.tif', [arr], description=ome_xml)
        (in_dir / 'figure.json').write_text(json.dumps({
            'width_cm': 8.3,
            'samples': [{'name': 'WT', 'file': 'only.ome.tif'}],
        }), encoding='utf-8')

        info = make_figure.build_figure(in_dir, out_dir)
        self.assertEqual(info['samples'][0]['bit_depth'], 16)
        self.assertAlmostEqual(info['samples'][0]['pixel_size_um'], 0.16)

        audit = _parse_svg_audit(out_dir / 'figure.svg')
        self._assert_common_invariants(audit, 8.3)
        self.assertIn('img-1-1', audit['by_id'])
        self.assertIn('chlabel-1', audit['by_id'])
        self.assertIn('name-1', audit['by_id'])
        self.assertIn('scalebar-1', audit['by_id'])
        self.assertIn('scalelabel-1', audit['by_id'])
        self.assertNotIn('merge-1', audit['by_id'])
        self.assertNotIn('chlabel-merge', audit['by_id'])

        # Scalebar lies inside img-1-1
        sb_x0, sb_y0, sb_x1, sb_y1, _ = _scalebar_path_bbox(audit['by_id']['scalebar-1'])
        tx0, ty0, tx1, ty1 = audit['tiles']['img-1-1']['bbox']
        self.assertGreaterEqual(sb_x0, tx0)
        self.assertLessEqual(sb_x1, tx1)
        self.assertGreaterEqual(sb_y0, ty0)
        self.assertLessEqual(sb_y1, ty1)

    def test_03_four_channels_four_samples_all_pseudocolors_narrow_and_wide(self):
        in_dir = self.work / 'in3'
        in_dir.mkdir()

        shapes = [(256, 640), (640, 256), (384, 384), (320, 480)]
        px_sizes = [0.065, 0.15, 0.30, 0.50]
        names = ['Control', 'siRNA #1', 'Drug A', 'Drug A+B']
        ch_defs = [
            ('DAPI', 461),
            ('Alexa Fluor 488', 519),
            ('Alexa Fluor 568', 603),
            ('Alexa Fluor 647', 665),
        ]

        samples_cfg = []
        raw_map = []
        for idx, ((h, w), px_um, sname) in enumerate(zip(shapes, px_sizes, names)):
            chs = {cname: _synth_channel(h, w, seed=100 + idx * 10 + j, peak=1500 + j * 300)
                   for j, (cname, _) in enumerate(ch_defs)}
            raw_map.append(chs)
            # Rotate channel page order per sample
            rot = ch_defs[idx:] + ch_defs[:idx]
            pages = [chs[cname] for cname, _ in rot]
            fname = f's{idx + 1}.tif'
            _write_multipage_tiff(in_dir / fname, pages)
            (in_dir / f's{idx + 1}.json').write_text(json.dumps({
                'physicalSizeX': px_um,
                'physicalSizeXUnit': '\u03bcm' if idx % 2 == 0 else 'um',
                'significantBits': 14,
                'channels': [{'name': cn, 'emissionWavelength': em} for cn, em in rot],
            }), encoding='utf-8')
            samples_cfg.append({'name': sname, 'file': fname})

        for width_cm in (8.3, 17.1):
            out_dir = self.work / f'out3_{width_cm}'
            (in_dir / 'figure.json').write_text(json.dumps({
                'width_cm': width_cm,
                'samples': samples_cfg,
            }), encoding='utf-8')
            info = make_figure.build_figure(in_dir, out_dir)
            audit = _parse_svg_audit(out_dir / 'figure.svg')
            self._assert_common_invariants(audit, width_cm)

            for i in range(1, 5):
                self.assertIn(f'name-{i}', audit['by_id'])
                self.assertIn(f'merge-{i}', audit['by_id'])
                self.assertIn(f'scalebar-{i}', audit['by_id'])
                self.assertIn(f'scalelabel-{i}', audit['by_id'])
                for k in range(1, 5):
                    self.assertIn(f'img-{i}-{k}', audit['by_id'])
                    self.assertEqual(audit['tiles'][f'img-{i}-{k}']['pixels'].shape[:2], shapes[i - 1])

                # Verify 4-band additive merge (Blue + Green + Magenta + White/Gray)
                h, w = shapes[i - 1]
                acc = np.zeros((h, w, 3), dtype=np.float64)
                band_rgbs = [(0.0, 0.0, 1.0), (0.0, 1.0, 0.0), (1.0, 0.0, 1.0), (1.0, 1.0, 1.0)]
                for ch_rec, rgb in zip(info['samples'][i - 1]['channels'], band_rgbs):
                    arr = raw_map[i - 1][ch_rec['name']]
                    norm = np.clip((arr.astype(np.float64) - ch_rec['display_min']) / (ch_rec['display_max'] - ch_rec['display_min']), 0, 1)
                    for c_i in range(3):
                        acc[:, :, c_i] += norm * rgb[c_i]
                exp_merge = np.floor(np.clip(acc, 0, 1) * 255.0 + 0.5).astype(np.uint8)
                np.testing.assert_array_equal(audit['tiles'][f'merge-{i}']['pixels'], exp_merge)

                # Verify scalebar accuracy
                sb_x0, sb_y0, sb_x1, sb_y1, _ = _scalebar_path_bbox(audit['by_id'][f'scalebar-{i}'])
                tx0, ty0, tx1, ty1 = audit['tiles'][f'merge-{i}']['bbox']
                sl_txt = ''.join(audit['by_id'][f'scalelabel-{i}'].itertext()).strip()
                m_lbl = re.match(r'^(\d+)\s*(\u00b5m|nm)$', sl_txt)
                self.assertIsNotNone(m_lbl)
                val_um = float(m_lbl.group(1)) * (1.0 if m_lbl.group(2) == '\u00b5m' else 1e-3)
                exp_w = (val_um / px_sizes[i - 1]) / shapes[i - 1][1] * (tx1 - tx0)
                self.assertLess(abs((sb_x1 - sb_x0) - exp_w) / exp_w, 0.002)

    def test_04_scalebar_nm_and_um_and_ome_tiffdata_and_bigendian(self):
        # Test nm formatting for small FOV & um formatting across spec bounds
        for w_px, px_um, expected_unit in [
            (256, 0.010, 'nm'),    # 2.56 um FOV -> 500 nm
            (256, 0.065, '\u00b5m'),  # 16.64 um FOV -> 2 or 5 um
            (512, 0.108, '\u00b5m'),  # 55.3 um FOV -> 10 um
            (1024, 0.500, '\u00b5m'), # 512 um FOV -> 100 um
        ]:
            val_um, length_px, label = imaging.choose_scale_bar(w_px, px_um)
            self.assertTrue(label.endswith(expected_unit), f'{label} does not end with {expected_unit}')
            self.assertNotIn('um', label)
            ratio = length_px / w_px
            self.assertGreaterEqual(ratio, 0.08)
            self.assertLessEqual(ratio, 0.40)
            self.assertAlmostEqual(length_px * px_um, val_um, places=9)

        # Test explicit swapped TiffData IFD in OME-XML
        in_dir = self.work / 'in4'
        in_dir.mkdir()
        p_dapi = _synth_channel(256, 256, seed=41, peak=1400)
        p_gfp = _synth_channel(256, 256, seed=42, peak=2400)
        # Channel 0 is DAPI (mapped to IFD 1), Channel 1 is GFP (mapped to IFD 0)
        ome_xml = _make_ome_xml(
            256, 256, 0.065,
            [('DAPI', 461), ('GFP', 510)],
            tiff_data_map=[(0, 1), (1, 0)],
        )
        _write_multipage_tiff(in_dir / 'swapped.ome.tif', [p_gfp, p_dapi], description=ome_xml)
        s = imaging.read_tiff_sample(in_dir / 'swapped.ome.tif', 'Swapped')
        np.testing.assert_array_equal(s['channels_by_exact']['DAPI']['array'], p_dapi)
        np.testing.assert_array_equal(s['channels_by_exact']['GFP']['array'], p_gfp)

        # Test big-endian I;16B TIFF reading
        be_arr = _synth_channel(64, 80, seed=43, peak=35000)
        _write_be_single_tiff(in_dir / 'be.tif', be_arr)
        (in_dir / 'be.json').write_text(json.dumps({
            'physicalsizex': 100,
            'physicalsizexunit': 'nm',
            'channels': [{'name': 'Cy5', 'emissionwavelength': 670}],
        }), encoding='utf-8')
        s_be = imaging.read_tiff_sample(in_dir / 'be.tif', 'BE')
        np.testing.assert_array_equal(s_be['channels_by_exact']['Cy5']['array'], be_arr)

    def test_05_wavelength_boundaries_and_degenerate_display_ranges(self):
        self.assertEqual(imaging.wavelength_to_rgb(489.9), (0.0, 0.0, 1.0))
        self.assertEqual(imaging.wavelength_to_rgb(490.0), (0.0, 1.0, 0.0))
        self.assertEqual(imaging.wavelength_to_rgb(559.9), (0.0, 1.0, 0.0))
        self.assertEqual(imaging.wavelength_to_rgb(560.0), (1.0, 0.0, 1.0))
        self.assertEqual(imaging.wavelength_to_rgb(639.9), (1.0, 0.0, 1.0))
        self.assertEqual(imaging.wavelength_to_rgb(640.0), (1.0, 1.0, 1.0))

        # Sparse puncta where 99.95% pixels are constant 100 and 0.05% are 3000
        sparse = np.full((100, 100), 100, dtype=np.uint16)
        sparse[0, :5] = 3000
        flat = np.full((64, 64), 250, dtype=np.uint16)
        ch_list = [
            {'name': 'Sparse', 'key_lower': 'sparse', 'emission_nm': 520.0, 'rgb': (0.0, 1.0, 0.0)},
            {'name': 'Flat', 'key_lower': 'flat', 'emission_nm': 600.0, 'rgb': (1.0, 0.0, 1.0)},
        ]
        fake_samples = [{
            'name': 'S1',
            'channels_by_exact': {
                'Sparse': {'array': sparse},
                'Flat': {'array': flat},
            },
            'channels_by_lower': {
                'sparse': {'array': sparse},
                'flat': {'array': flat},
            },
        }]
        ranges = imaging.compute_shared_display_ranges(ch_list, fake_samples)
        self.assertLessEqual(ranges['Sparse'][0], 100)
        self.assertGreaterEqual(ranges['Sparse'][1], 3000)
        self.assertLessEqual(ranges['Flat'][0], 250)
        self.assertGreater(ranges['Flat'][1], ranges['Flat'][0])

    def test_06_cli_invocation_from_different_cwd(self):
        in_dir = self.work / 'cli_in'
        out_dir = self.work / 'cli_out'
        in_dir.mkdir()
        a0 = _synth_channel(256, 320, seed=60, peak=1800)
        a1 = _synth_channel(256, 320, seed=61, peak=2200)
        ome_xml = _make_ome_xml(320, 256, 0.12, [('DAPI', 461), ('AF488', 519)])
        _write_multipage_tiff(in_dir / 'sample.ome.tif', [a0, a1], description=ome_xml)
        (in_dir / 'figure.json').write_text(json.dumps({
            'width_cm': 17.1,
            'samples': [{'name': 'Sample 1', 'file': 'sample.ome.tif'}],
        }), encoding='utf-8')

        env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1')
        proc = subprocess.run(
            [sys.executable, '-X', 'utf8', '-u', '-B', str(PKG_DIR / 'make_figure.py'), str(in_dir), str(out_dir)],
            cwd=str(self.work),
            env=env,
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        for fn in ('figure.svg', 'figure.pdf', 'figure.png', 'figure_info.json'):
            self.assertTrue((out_dir / fn).is_file(), f'CLI missing {fn}')


if __name__ == '__main__':
    unittest.main(verbosity=2)
