#!/usr/bin/env python3
"""make_figure.py <input_directory> <output_directory>; see INPUT_INTERFACE.md."""
import argparse
import base64
import copy
import hashlib
import importlib.util
import io
import json
import math
import os
from pathlib import Path
import sys
import tempfile
import xml.etree.ElementTree as ET

from imaging import (Blocked, require, sha, source, read_json, number, um,
                     load_sample, display_ranges, colorize, compose)

ARTIFACTS = ('figure.svg', 'figure.pdf', 'figure.png')
RECORDS = ('figure_info.json', 'result.json')


def atomic_json(path, value):
    p = Path(str(path) + '.tmp')
    p.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + '\n', encoding='utf-8')
    os.replace(p, path)


def keys(obj, allowed, required, name):
    require(isinstance(obj, dict), f'{name} must be an object')
    require(not (set(obj) - set(allowed)), f'Unknown {name} fields: {set(obj) - set(allowed)}')
    require(set(required) <= set(obj), f'Missing {name} fields: {set(required) - set(obj)}')


def text(value, name):
    require(isinstance(value, str) and value.strip() and '\n' not in value
            and all(ord(c) >= 32 for c in value), f'{name} must be nonempty single-line text')


def validate_plan(plan, root):
    fields = ('format', 'case_id', 'samples', 'channels', 'panels', 'scale_bar', 'layout', 'provenance')
    keys(plan, fields, set(fields) - {'layout'}, 'plan')
    require(plan['format'] == 'local-fluorescence-v1',
            'Unknown figure schema: runtime Agent must map actual fields; see INPUT_INTERFACE.md')
    require(isinstance(plan['case_id'], (str, int)) and not isinstance(plan['case_id'], bool)
            and plan['case_id'] != '', 'Preserve nonempty actual case_id (string or integer)')
    for key in ('samples', 'channels', 'panels'):
        require(isinstance(plan[key], list) and plan[key], f'{key} must be nonempty list')
    for ch in plan['channels']:
        keys(ch, ('id', 'rgb', 'range', 'gamma'), ('id', 'rgb', 'range'), 'channel')
        text(ch['id'], 'channel id')
        require(isinstance(ch['rgb'], list) and len(ch['rgb']) == 3, 'rgb requires three values')
        require(all(0 <= number(v, 'RGB') <= 1 for v in ch['rgb']) and any(ch['rgb']),
                'RGB must be normalized 0..1, not all zero')
        number(ch.get('gamma', 1), 'gamma', True)
        if isinstance(ch['range'], dict):
            rule = ch['range']
            required = ('policy', 'percentiles') if rule.get('policy') == 'pooled_percentile' else ('policy',)
            keys(rule, required, required, 'display rule')
    ids = [c['id'] for c in plan['channels']]
    require(len(ids) == len(set(ids)), 'Duplicate channel ids')
    for sample in plan['samples']:
        keys(sample, ('id', 'label', 'file', 'planes', 'metadata_file', 'metadata', 'metadata_sources'),
             ('id', 'file', 'planes'), 'sample')
        text(sample['id'], 'sample id')
        text(sample.get('label', sample['id']), 'sample label')
        require(isinstance(sample['planes'], dict) and set(sample['planes']) == set(ids),
                'Each sample must explicitly map exactly the selected channels')
        require(not ('metadata' in sample and 'metadata_file' in sample), 'Choose one sidecar adapter path')
    sids = [s['id'] for s in plan['samples']]
    require(len(sids) == len(set(sids)), 'Duplicate sample ids')
    for panel in plan['panels']:
        keys(panel, ('label', 'channels', 'mode'), ('label', 'channels', 'mode'), 'panel')
        text(panel['label'], 'panel label')
        require(isinstance(panel['channels'], list) and panel['channels']
                and len(panel['channels']) == len(set(panel['channels']))
                and set(panel['channels']) <= set(ids), 'Invalid panel channel subset')
        require(panel['mode'] in ('single', 'add_clip', 'max'), 'Unsupported merge rule')
        require(panel['mode'] != 'single' or len(panel['channels']) == 1, 'single requires one channel')
    require(set(ids) == {c for p in plan['panels'] for c in p['channels']},
            'Selected channel omitted from all panels')
    bar = plan['scale_bar']
    keys(bar, ('length', 'unit', 'color', 'location'), ('length', 'unit', 'color', 'location'), 'scale_bar')
    um(bar['length'], bar['unit'])
    require(bar['color'] in ('white', 'black'), 'Bar color must be explicit white or black')
    require(bar['location'] in ('lower right', 'lower left', 'upper right', 'upper left'),
            'Unsupported bar location')
    layout = plan.get('layout', {})
    keys(layout, ('cell_width_in', 'cell_height_in', 'font_pt', 'row_label_width_in'), (), 'layout')
    for k, v in layout.items():
        number(v, k, True)
    require(layout.get('font_pt', 8) >= 5, 'Font must be at least 5 pt')
    refs = plan['provenance']
    require(isinstance(refs, list) and refs, 'Plan needs real source provenance')
    require({'case_id', 'samples', 'channels', 'panels', 'scale_bar'} <= {r['field'] for r in refs},
            'Provenance must cover case_id, samples, channels, panels, scale_bar')
    evidence = []
    for ref in refs:
        text(ref['field'], 'provenance field')
        text(ref['anchor'], 'provenance anchor')
        path = source(root, ref['path'])
        # For JSON anchors verify that the claimed pointer exists, not just its file.
        if path.suffix.lower() == '.json' and ref['anchor'].startswith('/'):
            value = read_json(path)
            try:
                for token in ref['anchor'][1:].split('/'):
                    token = token.replace('~1', '/').replace('~0', '~')
                    value = value[int(token)] if isinstance(value, list) else value[token]
            except (KeyError, IndexError, ValueError, TypeError) as exc:
                raise Blocked(f'Unresolved source pointer {path}#{ref["anchor"]}') from exc
        evidence.append({**ref, 'path': str(path), 'sha256': sha(path)})
    return evidence


def adapter_module(path):
    spec = importlib.util.spec_from_file_location('runtime_figure_adapter', path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def mark(report, name, evidence):
    report['verification'].append({'check': name, 'status': 'pass', 'evidence': evidence})


def render(plan, arrays, samples, ranges, output, report, np, Image, mpl, plt):
    # Fixed physical canvas: images fit inside cells without crop or unequal scaling.
    cfg = plan.get('layout', {})
    cw, ch = cfg.get('cell_width_in', 1.8), cfg.get('cell_height_in', 1.8)
    font = cfg.get('font_pt', 8)
    left, top, gap, bottom = cfg.get('row_label_width_in', .85), .38, .14, .16
    rows, cols = len(arrays), len(plan['panels'])
    width, height = left + cols * cw + (cols - 1) * gap + .16, top + rows * ch + (rows - 1) * gap + bottom
    require(width <= 80 and height <= 80 and width * height * 300 ** 2 <= 120_000_000,
            'Canvas too large for bounded renderer; adapt layout/budget explicitly')
    mpl.rcParams.update({'svg.fonttype': 'none', 'pdf.fonttype': 42,
                         'font.family': 'DejaVu Sans', 'font.size': font,
                         'text.usetex': False, 'text.parse_math': False,
                         'image.composite_image': False, 'savefig.transparent': False})
    fig = plt.figure(figsize=(width, height), dpi=300, facecolor='white')
    report['figure'] = {'size_inches': [width, height], 'png_dpi': 300,
                        'layout': 'sample_rows_panel_columns', 'full_field': True,
                        'pixel_aspect_preserved': True, 'panels': []}
    labels, bars = [], []
    for col, panel in enumerate(plan['panels']):
        tx = fig.text((left + col * (cw + gap) + cw / 2) / width,
                      1 - .16 / height, panel['label'], ha='center', va='top', fontsize=font)
        labels.append((tx, ((left + col * (cw + gap)) * 300,
                            (height - top) * 300, cw * 300, top * 300), 'column label'))
    bar_um = um(plan['scale_bar']['length'], plan['scale_bar']['unit'])
    location = plan['scale_bar']['location']
    bar_label = f"{plan['scale_bar']['length']:g} {plan['scale_bar']['unit']}"
    for row, (data, sample) in enumerate(zip(arrays, samples)):
        h, w = next(iter(data.values())).shape
        ybase = height - top - row * (ch + gap) - ch
        label = plan['samples'][row].get('label', sample['id'])
        tx = fig.text((left - .10) / width, (ybase + ch / 2) / height, label,
                      ha='right', va='center', fontsize=font)
        labels.append((tx, (0, ybase * 300, (left - .04) * 300, ch * 300), 'sample label'))
        rgb_channels = {cid: colorize(arr, ranges[cid], np) for cid, arr in data.items()}
        length_px = bar_um / sample['pixel_size_um'][0]
        require(length_px <= .8 * w, f'Scale bar too long for sample {sample["id"]}')
        for col, panel in enumerate(plan['panels']):
            scale = min(cw / w, ch / h)
            wi, he = w * scale, h * scale
            xbase = left + col * (cw + gap) + (cw - wi) / 2
            yy = ybase + (ch - he) / 2
            ax = fig.add_axes([xbase / width, yy / height, wi / width, he / height])
            rgb = compose(rgb_channels, panel, np)
            ax.imshow(rgb, extent=(0, w, h, 0), origin='upper', aspect='equal', interpolation='none')
            ax.set_xlim(0, w)
            ax.set_ylim(h, 0)
            ax.set_axis_off()
            x0 = w * .07 if 'left' in location else w * .93 - length_px
            x1 = x0 + length_px
            # Bar/text offsets in actual display points, never deform raw pixel geometry.
            px_per_pt = 1 / (scale * 72)
            y = (font * 2.5 * px_per_pt) if 'upper' in location else h - font * 1.2 * px_per_pt
            label_y = y - font * .55 * px_per_pt
            require(y > font * 2 * px_per_pt and y < h, 'Panel too short for scale bar text')
            line, = ax.plot([x0, x1], [y, y], color=plan['scale_bar']['color'],
                            linewidth=2, solid_capstyle='butt', clip_on=True)
            label_x = x0 if 'left' in location else x1
            tx = ax.text(label_x, label_y, bar_label, color=plan['scale_bar']['color'],
                         ha='left' if 'left' in location else 'right', va='bottom',
                         fontsize=font, clip_on=False)
            bars.append((ax, line, tx, length_px, bar_um, sample['pixel_size_um'][0]))
            info = {'sample_id': sample['id'], 'label': panel['label'],
                    'channels': panel['channels'], 'mode': panel['mode'], 'shape_yx': [h, w],
                    'extent_raw_px': [0, w, h, 0], 'axes_inches': [xbase, yy, wi, he],
                    'display_px_per_raw_px': scale * 300,
                    'rgb_u8_sha256': hashlib.sha256(rgb.tobytes()).hexdigest(),
                    'scale_bar': {'length_original': plan['scale_bar']['length'],
                                  'unit_original': plan['scale_bar']['unit'], 'length_um': bar_um,
                                  'length_raw_px': length_px, 'x0_raw_px': x0, 'x1_raw_px': x1,
                                  'y_raw_px': y, 'length_points': length_px * scale * 72,
                                  'label': bar_label, 'capstyle': 'butt'},
                    'display_ranges': {c: ranges[c]['range'] for c in panel['channels']}}
            report['figure']['panels'].append(info)
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    from matplotlib.transforms import Bbox
    for tx, (x, y, w, h), role in labels:
        bbox = tx.get_window_extent(renderer)
        require(Bbox.from_bounds(x, y, w, h).contains(bbox.x0, bbox.y0)
                and Bbox.from_bounds(x, y, w, h).contains(bbox.x1, bbox.y1),
                f'{role} does not fit; enlarge layout (text is never truncated)')
    for ax, line, tx, length_px, length_um, physical in bars:
        bounds = ax.get_window_extent(renderer)
        bbox = tx.get_window_extent(renderer)
        require(bounds.contains(bbox.x0, bbox.y0) and bounds.contains(bbox.x1, bbox.y1),
                'Scale-bar label does not fit full-field panel; enlarge layout')
        points = ax.transData.transform(np.column_stack([line.get_xdata(), line.get_ydata()]))
        actual = float(abs(points[1, 0] - points[0, 0]))
        expected = length_px * bounds.width / abs(ax.get_xlim()[1] - ax.get_xlim()[0])
        require(math.isclose(actual, expected, rel_tol=1e-10)
                and math.isclose(length_px * physical, length_um, rel_tol=1e-12), 'Bar transform mismatch')
        hraw, wraw = ax.images[0].get_array().shape[:2]
        require(math.isclose(bounds.width / bounds.height, wraw / hraw, rel_tol=1e-10),
                'Image aspect ratio changed')
    mark(report, 'full_field_aspect_and_bar_geometry', {'panel_count': len(bars), 'fractional_pixels': True})
    mark(report, 'text_bounds_fit', 'Measured labels against panel/row/column bounds; not a visual audit')
    with tempfile.TemporaryDirectory(prefix='.render-', dir=output) as temp:
        stage = Path(temp)
        for ext in ('svg', 'pdf', 'png'):
            fig.savefig(stage / f'figure.{ext}', dpi=300, facecolor='white')
        svg = ET.parse(stage / 'figure.svg').getroot()
        images = svg.findall('.//{http://www.w3.org/2000/svg}image')
        texts = svg.findall('.//{http://www.w3.org/2000/svg}text')
        require(len(images) == len(bars) and texts, 'SVG must contain one bitmap per panel and editable text')
        # Decode exported SVG bitmaps and compare actual full native arrays to expected hashes.
        for element, info in zip(images, report['figure']['panels']):
            href = element.attrib.get('{http://www.w3.org/1999/xlink}href', element.attrib.get('href', ''))
            require(href.startswith('data:image/png;base64,'), 'SVG bitmap must be embedded PNG')
            with Image.open(io.BytesIO(base64.b64decode(href.split(',', 1)[1]))) as embedded:
                pixels = np.asarray(embedded.convert('RGB'))
            require(list(pixels.shape[:2]) == info['shape_yx']
                    and hashlib.sha256(pixels.tobytes()).hexdigest() == info['rgb_u8_sha256'],
                    'SVG image pixels changed or full-field dimensions lost')
        with Image.open(stage / 'figure.png') as png:
            dpi = png.info.get('dpi', (0, 0))
            require(all(abs(v - 300) < .02 for v in dpi), f'PNG DPI is not 300: {dpi}')
            expected = (int(width * 300), int(height * 300))
            require(all(abs(a - b) <= 1 for a, b in zip(png.size, expected)), 'PNG canvas size mismatch')
            report['figure']['png_size_px'] = list(png.size)
            report['figure']['png_dpi_actual'] = list(dpi)
        require((stage / 'figure.pdf').read_bytes().startswith(b'%PDF-'), 'Invalid PDF header')
        mark(report, 'svg_editable_text_and_native_bitmap_integrity', {'images': len(images), 'text_nodes': len(texts)})
        mark(report, 'png_300dpi_and_pdf_export', {'png_dpi': list(dpi), 'pdf_header': '%PDF-'})
        for name in ARTIFACTS:
            os.replace(stage / name, output / name)
    plt.close(fig)


def write_info(report, output, adapter):
    info = report
    if adapter is not None and hasattr(adapter, 'make_figure_info'):
        require(hasattr(adapter, 'validate_figure_info'),
                'Mapped figure_info requires actual validate_figure_info')
        info = adapter.make_figure_info(copy.deepcopy(report))
        require(isinstance(info, dict), 'figure_info must be JSON object')
        json.dumps(info, allow_nan=False)
        require(adapter.validate_figure_info(info) is not False, 'figure_info validation returned false')
    atomic_json(output / 'figure_info.json', info)


def result_case_id(result, path):
    require(isinstance(path, (list, tuple)) and path,
            'Runtime adapter must declare nonempty CASE_ID_PATH for the real result schema')
    value = result
    try:
        for token in path:
            value = value[token]
    except (KeyError, IndexError, TypeError) as exc:
        raise Blocked(f'CASE_ID_PATH does not resolve in actual runtime result: {path!r}') from exc
    return value


def finalize(report, output, adapter, root):
    # The internal scientific record is local; output schemas are explicitly adapted.
    report['official_contract_verified'] = False
    write_info(report, output, adapter)
    if adapter is not None and hasattr(adapter, 'make_result'):
        require(hasattr(adapter, 'validate_result') and hasattr(adapter, 'CONTRACT_SOURCE')
                and hasattr(adapter, 'CASE_ID_PATH'),
                'Result adapter needs validate_result, actual CONTRACT_SOURCE and CASE_ID_PATH')
        contract = source(root, adapter.CONTRACT_SOURCE)
        report['contract_source'] = {'path': str(contract), 'sha256': sha(contract)}
        candidate_report = copy.deepcopy(report)
        candidate_report['official_contract_verified'] = True
        result = adapter.make_result(candidate_report)
        require(isinstance(result, dict), 'Official result must be JSON object')
        json.dumps(result, allow_nan=False)
        mapped_case_id = result_case_id(result, adapter.CASE_ID_PATH)
        require(type(mapped_case_id) is type(report['case_id']) and mapped_case_id == report['case_id'],
                'Mapped runtime result does not preserve the exact source case_id')
        require(adapter.validate_result(result) is not False, 'Runtime result validation returned false')
        report['official_contract_verified'] = True
        mark(report, 'runtime_output_contract', report['contract_source'])
    else:
        result = copy.deepcopy(report)
        result['schema_kind'] = 'local_runtime_report_not_official'
    write_info(report, output, adapter)
    atomic_json(output / 'result.json', result)


def run(input_dir, output_dir):
    root, output = Path(input_dir).resolve(), Path(output_dir).resolve()
    package = Path(__file__).resolve().parent
    require(root.is_dir(), 'Input directory does not exist')
    require(not output.is_relative_to(root) and not root.is_relative_to(output),
            'Input/output roots must be separate, not nested')
    require(not output.is_relative_to(package), 'Do not write runtime artifacts inside the submission package')
    output.mkdir(parents=True, exist_ok=True)
    require(not any((output / n).exists() for n in ARTIFACTS + RECORDS),
            'Output contains previous deliverables; choose a fresh output directory (no stale success)')
    report = {'schema_kind': 'local_scientific_record_not_official', 'case_id': None,
              'input_dir': str(root), 'output_dir': str(output), 'parse_status': 'failed',
              'case_status': 'partial', 'official_contract_verified': False,
              'visual_review': 'not_performed', 'missing_information': [],
              'verification': [], 'artifacts': {}, 'samples': []}
    checkpoint = copy.deepcopy(report)
    checkpoint['schema_kind'] = 'local_runtime_checkpoint_not_official'
    atomic_json(output / 'result.json', checkpoint)
    adapter = None
    try:
        # All actual figure inputs are retained; adapter is never imported from input.
        figure = source(root, 'figure.json')
        raw = read_json(figure)
        report['figure_source'] = {'path': str(figure), 'sha256': sha(figure)}
        case = root / 'case.json'
        if case.is_file():
            real_case = read_json(case)
            report['case_source'] = {'path': str(case), 'sha256': sha(case)}
            if isinstance(real_case, dict) and 'case_id' in real_case:
                report['case_id'] = real_case['case_id']
        ap = output / 'runtime_adapter.py'
        if ap.is_file():
            adapter = adapter_module(ap)
            report['adapter_source'] = {'path': str(ap), 'sha256': sha(ap)}
        if adapter is not None and hasattr(adapter, 'normalize'):
            plan = adapter.normalize(root)
        else:
            plan = raw
        if isinstance(plan, dict) and 'case_id' in plan:
            require(report['case_id'] is None or report['case_id'] == plan['case_id'], 'Actual case_id mismatch')
            report['case_id'] = plan['case_id']
        report['provenance'] = validate_plan(plan, root)
        report['normalized_plan'] = plan
        report['parse_status'] = 'ok'
        mark(report, 'plan_and_source_anchors', report['provenance'])
        try:
            import numpy as np
            import PIL
            from PIL import Image
            import matplotlib as mpl
            mpl.use('Agg')
            import matplotlib.pyplot as plt
        except ImportError as exc:
            raise Blocked(f'Required local library unavailable: {exc}; no automatic install') from exc
        report['versions'] = {'python': sys.version.split()[0], 'numpy': np.__version__,
                              'Pillow': PIL.__version__, 'matplotlib': mpl.__version__}
        used, arrays = set(), []
        for spec in plan['samples']:
            data, info = load_sample(root, spec, used, np, Image)
            arrays.append(data)
            report['samples'].append(info)
            mark(report, f'sample_mapping_metadata_uint16:{spec["id"]}', info)
        ranges = display_ranges(plan['channels'], arrays, np)
        report['channels'] = ranges
        for data, info in zip(arrays, report['samples']):
            for plane in info['planes']:
                cid = plane['channel']
                lo, hi = ranges[cid]['range']
                plane['display_range'] = [lo, hi]
                plane['clipped_low_fraction'] = float(np.mean(data[cid] < lo))
                plane['clipped_high_fraction'] = float(np.mean(data[cid] > hi))
        mark(report, 'shared_display_ranges', ranges)
        render(plan, arrays, report['samples'], ranges, output, report, np, Image, mpl, plt)
        for name in ARTIFACTS:
            report['artifacts'][name] = {'path': str(output / name), 'sha256': sha(output / name),
                                          'bytes': (output / name).stat().st_size}
        checked = [report['figure_source']] + report['provenance']
        checked += [s for sample in report['samples'] for s in sample['sources']]
        for evidence in checked:
            require(sha(evidence['path']) == evidence['sha256'],
                    f'Input changed during computation: {evidence["path"]}')
        mark(report, 'input_hashes_unchanged', {'source_records_checked': len(checked)})
        report['case_status'] = 'completed'
        finalize(report, output, adapter, root)
        return 0
    except Exception as exc:
        expected = isinstance(exc, (Blocked, KeyError, TypeError, ValueError, AttributeError, IndexError))
        report['case_status'] = 'blocked' if expected else 'failed'
        report['missing_information'].append(f'{type(exc).__name__}: {exc}')
        report['verification'].append({'check': 'runtime_completion', 'status': 'fail',
                                       'evidence': report['missing_information'][-1]})
        # Try official failure mapping too, but never lose a truthful record if adapter fails.
        try:
            finalize(report, output, adapter, root)
        except Exception as mapping_error:
            report['official_contract_verified'] = False
            report['missing_information'].append(f'Result adapter failure: {type(mapping_error).__name__}: {mapping_error}')
            atomic_json(output / 'figure_info.json', report)
            failure = copy.deepcopy(report)
            failure['schema_kind'] = 'local_failure_not_official'
            atomic_json(output / 'result.json', failure)
        print(report['missing_information'][0], file=sys.stderr)
        return 2 if report['case_status'] == 'blocked' else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input_directory')
    parser.add_argument('output_directory')
    args = parser.parse_args()
    try:
        return run(args.input_directory, args.output_directory)
    except (Blocked, OSError) as exc:
        # Unsafe/unwritable/pre-existing outputs cannot receive a new checkpoint.
        print(f'Cannot start safely: {exc}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
