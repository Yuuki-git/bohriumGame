#!/usr/bin/env python3
"""make_plot.py <raw.csv> <design.json> <output_dir>; no dependency installation."""
import json
import math
import os
import sys
import tempfile
import textwrap
from pathlib import Path
from stat_core import Unsupported, analyze, caption, load_json, read_design, require, sha
from runtime_contract import project_result, read_runtime


OUTPUTS = ['figure.svg', 'figure.png', 'caption.txt', 'numerical_pool.json']


def atomic_text(path, text):
    fd, tmp = tempfile.mkstemp(prefix='.s04-', dir=str(path.parent))
    try:
        with os.fdopen(fd, 'w', encoding='utf-8', newline='\n') as f:
            f.write(text); f.flush(); os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)


def write_json(path, obj):
    atomic_text(path, json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False) + '\n')


def render(pool, plt):
    from matplotlib.lines import Line2D
    d, groups = pool['design'], pool['groups']
    ng = len(groups)
    fig, ax = plt.subplots(figsize=(max(5.6, 1.15 * ng + 2), 4.6), layout='constrained')
    fig.patch.set_facecolor('white'); ax.set_facecolor('white')
    ax.spines['top'].set_visible(False); ax.spines['right'].set_visible(False)
    ax.spines['left'].set_color('#65717c'); ax.spines['bottom'].set_color('#65717c')
    ax.tick_params(colors='#35414b', labelsize=9)
    ax.yaxis.grid(True, color='#e6eaed', linewidth=.7, zorder=0); ax.set_axisbelow(True)
    positions, geometry = {}, {'points': [], 'segments': [], 'centers': [], 'intervals': []}
    for i, g in enumerate(groups):
        samples = g['samples']
        # Group identity is encoded by position and direct labels, not categorical hues.
        for j, s in enumerate(samples):
            offset = -.13 if len(samples) == 1 else -.27 + .27 * j / (len(samples) - 1)
            positions[(g['id'], tuple(s['sample']))] = i + offset
    if d['pairing']['enabled']:
        pairs = {}
        for g in groups:
            for s in g['samples']:
                pairs.setdefault((s['block'], tuple(s['pair'])), {})[g['id']] = s
        for key, members in sorted(pairs.items()):
            ordered = [g['id'] for g in groups if g['id'] in members]
            require(set(ordered) == set(d['pairing']['blocks'][key[0]]), 'Incomplete pair reached renderer')
            for left, right in zip(ordered, ordered[1:]):
                a, b = members[left], members[right]
                xs = [positions[(left, tuple(a['sample']))], positions[(right, tuple(b['sample']))]]
                ys = [a['value_display'], b['value_display']]
                artist, = ax.plot(xs, ys, color='#9aa4ac', linewidth=.9, zorder=1)
                geometry['segments'].append({'block': key[0], 'pair': list(key[1]),
                                             'x': list(map(float, artist.get_xdata())),
                                             'y': list(map(float, artist.get_ydata()))})
    for i, g in enumerate(groups):
        samples = g['samples']
        if samples:
            art = ax.scatter([positions[(g['id'], tuple(s['sample']))] for s in samples],
                             [s['value_display'] for s in samples], s=32, facecolor='#2878a5',
                             edgecolor='white', linewidth=.55, zorder=3)
            for sample, xy in zip(samples, art.get_offsets()):
                geometry['points'].append({'group': g['id'], 'sample': sample['sample'],
                                            'x': float(xy[0]), 'y': float(xy[1])})
        # Summaries are offset from samples so they do not obscure a real sample.
        sx = i + .23
        if g['center'] is not None:
            art = ax.scatter([sx], [g['center']], marker='D', s=36, facecolor='#17232d',
                             edgecolor='white', linewidth=.6, zorder=5)
            geometry['centers'].append({'group': g['id'], 'x': float(art.get_offsets()[0, 0]),
                                         'y': float(art.get_offsets()[0, 1])})
        if g['lower'] is not None:
            bars = ax.errorbar([sx], [g['center']],
                               yerr=[[g['center'] - g['lower']], [g['upper'] - g['center']]],
                               fmt='none', ecolor='#17232d', elinewidth=1.2, capsize=3, capthick=1, zorder=4)
            line = bars.lines[2][0].get_segments()[0]
            geometry['intervals'].append({'group': g['id'], 'x': float(line[0, 0]),
                                           'lower': float(line[0, 1]), 'upper': float(line[1, 1])})
    labels = ['\n'.join(textwrap.wrap(g['label'], 20, break_long_words=True)) for g in groups]
    ax.set_xticks(range(ng), labels)
    ax.set_xlim(-.60, ng - .40)
    if d['scale'] == 'log10': ax.set_yscale('log', base=10)
    ax.set_ylabel(f"{d['measure']} ({d['unit']})" if d['unit'] else d['measure'], fontsize=10)
    if d['title']:
        ax.set_title('\n'.join(textwrap.wrap(d['title'], max(45, ng*16))), fontsize=11, loc='left', pad=12, color='#17232d')
    extent = [s['value_display'] for g in groups for s in g['samples']]
    extent += [g[k] for g in groups for k in ['center', 'lower', 'upper'] if g[k] is not None]
    z = [math.log10(v) for v in extent] if d['scale'] == 'log10' else extent
    low, high = min(z), max(z)
    margin = max((high-low)*.13, .2) if d['scale'] == 'log10' else max((high-low)*.13, abs(high)*.04, abs(low)*.04, 1e-12)
    inverse = (lambda x: 10.0 ** x) if d['scale'] == 'log10' else (lambda x: x)
    ylims = [inverse(low-margin), inverse(high+2.6*margin)]
    require(all(math.isfinite(x) for x in ylims) and ylims[0] < ylims[1] and
            (d['scale'] != 'log10' or ylims[0] > 0), 'Finite padded axis limits cannot be represented')
    ax.set_ylim(*ylims)
    for i, g in enumerate(groups):
        ax.text(i, inverse(high+1.25*margin), f"n={g['n']}", ha='center', va='bottom', fontsize=8, color='#35414b')
    handles = [Line2D([], [], marker='o', color='none', markerfacecolor='#2878a5', markeredgecolor='white',
                      markersize=6, label='Biological sample'),
               Line2D([], [], marker='D', color='#17232d', linewidth=1, markersize=5,
                      label='Center' + (' and '+d['error']['type'] if d['error']['type'] != 'none' else ''))]
    if d['pairing']['enabled']:
        handles.append(Line2D([], [], color='#9aa4ac', linewidth=.9, label='Matched pair'))
    ax.legend(handles=handles, loc='upper center', bbox_to_anchor=(.5, -.14), ncol=2,
              frameon=False, fontsize=8)
    fig.canvas.draw()
    require(len(geometry['points']) == pool['independent_units'], 'Plot count differs from independent n')
    for k in ['points', 'centers']:
        for p in geometry[k]:
            require(ylims[0] < p['y'] < ylims[1] and -.60 < p['x'] < ng-.40, 'Data point clipped by axis limits')
    for interval in geometry['intervals']:
        require(ylims[0] < interval['lower'] <= interval['upper'] < ylims[1], 'Error interval clipped')
    for g in groups:
        for interval in [v for v in geometry['intervals'] if v['group'] == g['id']]:
            require(math.isclose(interval['lower'], g['lower'], rel_tol=1e-12, abs_tol=1e-14) and
                    math.isclose(interval['upper'], g['upper'], rel_tol=1e-12, abs_tol=1e-14), 'Rendered interval differs from pool')
    geometry['xlim'] = list(map(float, ax.get_xlim())); geometry['ylim'] = list(map(float, ax.get_ylim()))
    geometry['coverage_check'] = 'pass: every sample, center and uncertainty endpoint is inside padded axis limits; segment endpoints are those samples'
    pool['plot_geometry'] = geometry
    return fig


def verify_exports(out, pool, expected_caption):
    from PIL import Image
    import xml.etree.ElementTree as ET
    svg = ET.parse(out/'figure.svg').getroot()
    require(svg.tag == '{http://www.w3.org/2000/svg}svg', 'Not a real SVG')
    require(not list(svg.iter('{http://www.w3.org/2000/svg}image')), 'SVG must not contain embedded raster images')
    with Image.open(out/'figure.png') as im:
        require(im.format == 'PNG', 'Not a real PNG')
        dpi = list(im.info.get('dpi', (0, 0)))
        require(len(dpi) == 2 and all(abs(x-600) < .1 for x in dpi), 'PNG is not 600 dpi')
        require(im.width > 0 and im.height > 0, 'Empty PNG')
        dimensions = [im.width, im.height]
        im.verify()
    require((out/'caption.txt').read_text(encoding='utf-8') == expected_caption, 'Caption does not match pool')
    require(load_json(out/'numerical_pool.json') == pool, 'Saved numeric pool differs from plotted pool')
    return {'svg': 'vector XML, no raster image', 'png_dpi': dpi, 'png_pixels': dimensions,
            'caption_and_saved_pool': 'exact match', 'geometry': pool['plot_geometry']['coverage_check']}


def main(argv):
    if len(argv) != 4:
        print('Usage: make_plot.py <raw.csv> <design.json> <output_dir>', file=sys.stderr); return 2
    raw, dp, out = [Path(p).resolve() for p in argv[1:]]
    # Never write even a failure report into an existing populated directory.
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        print('Unsupported: output directory must be absent or empty; nothing changed', file=sys.stderr); return 1
    package = Path(__file__).resolve().parent
    if out == package or package in out.parents:
        print('Unsupported: output inside the submission package is forbidden', file=sys.stderr); return 1
    out.mkdir(parents=True, exist_ok=True)
    report = {'case_id': None, 'parse_status': 'partial', 'case_status': 'partial',
              'task': 'S04 biological samples and uncertainty', 'inputs': [], 'resources': [],
              'output_contract': None, 'official_contract_available': False,
              'validation': [], 'failure': None, 'change_ledger': [], 'outputs': []}
    runtime_path = Path(str(dp) + '.runtime.json')
    contract_requested = runtime_path.is_file()
    runtime, stage = None, 'input_inventory'
    def checkpoint(final=False):
        write_json(out/'run_report.json', report)
        if contract_requested and runtime is None:
            return
        if runtime is not None and not final:
            # Some real contracts permit only a complete result; keep the honest
            # partial evidence separately rather than force a fabricated result.
            return
        payload = project_result(report, runtime)
        if runtime is not None:
            for check in report['validation']:
                if check['id'] == 'runtime_contract':
                    check['status'] = 'pass'
            payload = project_result(report, runtime)
        write_json(out/'run_report.json', report)
        write_json(out/'result.json', payload)
    try:
        checkpoint()
        require(raw.is_file() and dp.is_file(), 'raw.csv/design.json is not a file')
        report['inputs'] = [{'path': str(p), 'sha256': sha(p)} for p in [raw, dp]]
        stage = 'runtime_contract'
        runtime = read_runtime(dp, raw)
        if runtime is not None:
            report.update({'case_id': runtime['case_id'], 'task': runtime['task'], 'inputs': runtime['inputs'],
                           'resources': runtime['resources'], 'output_contract': runtime['output_contract'],
                           'official_contract_available': True, 'runtime_evidence': runtime})
        stage = 'design_adapter'
        design, evidence = read_design(dp)
        report['design_evidence'] = evidence
        report['parse_status'] = 'ok'
        report['validation'].append({'id': 'design_supported', 'status': 'pass', 'evidence': evidence['source_sha256']})
        stage = 'statistical_analysis'
        pool = analyze(raw, design)
        report['counts'] = {k: pool[k] for k in ['raw_rows', 'valid_measurement_rows', 'included_measurement_rows', 'independent_units']}
        report['exclusions'] = {k: pool[k] for k in ['excluded_rows', 'empty_units', 'dropped_pairs']}
        missing_error = [g['id'] for g in pool['groups'] if not g['n'] or (g['n'] < 2 and design['error']['type'] != 'none')]
        report['missing_information'] = [{'group': g, 'reason': 'No center or requested uncertainty can be estimated with available n'} for g in missing_error]
        checkpoint()
        stage = 'render_and_export'
        # Isolate all matplotlib caches in this runtime output, not user/global settings.
        old_config = os.environ.get('MPLCONFIGDIR')
        try:
            with tempfile.TemporaryDirectory(prefix='.s04-cache-', dir=out) as config:
                os.environ['MPLCONFIGDIR'] = config
                import matplotlib as mpl
                mpl.use('Agg')
                import matplotlib.pyplot as plt
                mpl.rcParams.update({'font.family': 'sans-serif', 'font.sans-serif': ['DejaVu Sans'],
                                     'svg.fonttype': 'none', 'font.size': 9, 'axes.linewidth': .8,
                                     'axes.spines.right': False, 'axes.spines.top': False})
                fig = render(pool, plt)
                try:
                    fig.savefig(out/'figure.svg', format='svg', bbox_inches='tight')
                    fig.savefig(out/'figure.png', format='png', dpi=600, bbox_inches='tight')
                finally:
                    plt.close(fig)
        finally:
            if old_config is None: os.environ.pop('MPLCONFIGDIR', None)
            else: os.environ['MPLCONFIGDIR'] = old_config
        cap = caption(pool)
        atomic_text(out/'caption.txt', cap); write_json(out/'numerical_pool.json', pool)
        stage = 'export_validation'
        evidence_exports = verify_exports(out, pool, cap)
        report['validation'] += [
            {'id': 'numerical_pool_and_geometry', 'status': 'pass', 'evidence': evidence_exports},
            {'id': 'small_n_limits', 'status': 'pass', 'evidence': {'groups_with_undefined_estimates': missing_error}},
            {'id': 'rendered_visual_inspection', 'status': 'not_run', 'evidence': 'Requires runtime viewer; geometry coverage is not a visual collision audit'},
            {'id': 'runtime_contract', 'status': 'pending' if runtime else 'unknown',
             'evidence': 'Explicit runtime projection validated against supplied schema; interpretation preserved' if runtime else 'No official contract supplied; this is a local execution report, not a guessed official schema'}]
        report['case_status'] = 'partial' if missing_error else 'completed'
        report['outputs'] = [{'path': f, 'sha256': sha(out/f), 'bytes': (out/f).stat().st_size} for f in OUTPUTS]
        report['change_ledger'] = [{'file': f, 'action': 'created and verified from common numerical pool'} for f in OUTPUTS]
        stage = 'result_projection'
        checkpoint(final=True)
        return 0
    except Exception as exc:
        # Remove owned partial artifacts so a failed run cannot masquerade as success.
        for f in OUTPUTS:
            p = out/f
            if p.is_file(): p.unlink()
        report['case_status'] = 'blocked' if isinstance(exc, (Unsupported, ImportError)) else 'failed'
        report['failure'] = {'stage': stage, 'type': type(exc).__name__, 'message': str(exc)}
        report['validation'].append({'id': stage, 'status': 'fail', 'evidence': str(exc)})
        report['outputs'] = []
        report['change_ledger'].append({'action': 'removed any owned incomplete data/figure artifacts; retained truthful failure report'})
        write_json(out/'run_report.json', report)
        if not contract_requested or runtime is not None:
            try:
                write_json(out/'result.json', project_result(report, runtime))
            except Exception as projection_error:
                # Do not silently substitute a local object as an official-contract result.
                (out/'result.json').unlink(missing_ok=True)
                report['validation'].append({'id': 'failure_result_projection', 'status': 'fail', 'evidence': str(projection_error)})
                write_json(out/'run_report.json', report)
        else:
            (out/'result.json').unlink(missing_ok=True)
        print(f'{type(exc).__name__} [{stage}]: {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main(sys.argv))
