#!/usr/bin/env python3
"""Pixel estimates, not recovered measurements. Local adapter: digitize-input/1."""
import csv
import hashlib
import importlib.metadata
import json
import math
import os
from pathlib import Path
import sys
import time
import xml.etree.ElementTree as ET

VERSION = '1.0.1'
SCHEMA = 'digitize-input/1'


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def number(v):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise ValueError('Expected finite numeric value')
    return float(v)


def runs(values):
    groups = []
    for v in values:
        v = int(v)
        if not groups or v != groups[-1][-1] + 1:
            groups.append([v])
        else:
            groups[-1].append(v)
    return groups


class Axis:
    def __init__(self, spec, lo, hi, name):
        self.kind, self.name = spec['type'], spec['label']
        if name == 'x' and self.kind != 'linear':
            raise ValueError('Only linear x supported')
        if self.kind not in ('linear', 'log', 'height'):
            raise ValueError('Unsupported axis type')
        if self.kind == 'height':
            low, high = map(number, spec['height_range'])
            calibration = [{'pixel': hi, 'value': low}, {'pixel': lo, 'value': high}]
            self.ticks = spec.get('ticks', [])
            if low == high:
                raise ValueError('Degenerate height range')
        else:
            calibration = spec['ticks']
            self.ticks = calibration
        pairs = sorted((number(t['pixel']), self.forward(number(t['value']))) for t in calibration)
        if len(pairs) < 2 or len({p for p, _ in pairs}) != len(pairs):
            raise ValueError('Need two distinct tick pixel anchors')
        if any(not lo <= p <= hi for p, _ in pairs):
            raise ValueError('Tick outside plot ROI')
        diffs = [b[1]-a[1] for a, b in zip(pairs, pairs[1:])]
        if not (all(d > 0 for d in diffs) or all(d < 0 for d in diffs)):
            raise ValueError('Tick values must be strictly monotonic with pixel position')
        pm = sum(p for p, v in pairs)/len(pairs)
        vm = sum(v for p, v in pairs)/len(pairs)
        self.a = sum((p-pm)*(v-vm) for p, v in pairs)/sum((p-pm)**2 for p, v in pairs)
        self.b = vm-self.a*pm
        self.residual = max(abs((self.a*p+self.b-v)/self.a) for p, v in pairs)
        limit = number(spec.get('max_residual_px', 2))
        if limit < 0 or self.residual > limit:
            raise ValueError('Inconsistent tick calibration exceeds residual tolerance')
        self.anchor_error = number(spec.get('anchor_uncertainty_px', 1))
        if self.anchor_error < 0:
            raise ValueError('Negative anchor uncertainty')
        self.report = {'type': self.kind, 'label': self.name,
                       'pixel_to_value_formula': '10^(slope*pixel+intercept)' if self.kind == 'log' else 'slope*pixel+intercept',
                       'fit': 'log10-space' if self.kind == 'log' else 'value-space',
                       'slope': self.a, 'intercept': self.b,
                       'pixel_direction': 'increases_with_pixel' if self.a > 0 else 'decreases_with_pixel',
                       'value_domain': 'positive_values_only' if self.kind == 'log' else 'all_finite_real_values',
                       'anchors': calibration, 'max_residual_px': self.residual,
                       'anchor_uncertainty_px': self.anchor_error,
                       'plot_endpoint_values': [self.value(lo), self.value(hi)]}
        for t in self.ticks:
            p, v = number(t['pixel']), number(t['value'])
            if not lo <= p <= hi or abs(self.pixel(v)-p) > limit:
                raise ValueError('Display tick inconsistent with calibration')

    def forward(self, v):
        if self.kind == 'log':
            if v <= 0:
                raise ValueError('Log ticks must be positive')
            return math.log10(v)
        return v

    def value(self, p):
        v = self.a*p+self.b
        return 10**v if self.kind == 'log' else v

    def pixel(self, v):
        return (self.forward(v)-self.b)/self.a

    def interval(self, p, error):
        d = error+self.residual+self.anchor_error
        return sorted([self.value(p-d), self.value(p+d)])


def fmt(value, interval):
    u = max(abs(value-interval[0]), abs(interval[1]-value))
    place = math.floor(math.log10(u))-1 if u > 0 else -6
    v = round(value, -place)
    if abs(v) >= 1e9 or (0 < abs(value) < 1e-6):
        return format(v, '.8g')
    return format(v, f'.{max(0, min(12, -place))}f')


def validate_meta(raw, width, height):
    from PIL import ImageColor
    m = raw.get('digitizer_input', raw)
    if m.get('schema') != SCHEMA:
        raise ValueError('Unknown meta layout: runtime Agent must map real meta to digitize-input/1; see ADAPTER.md')
    if not isinstance(m.get('case_id'), str) or not m['case_id'].strip():
        raise ValueError('A real case_id required')
    p = m.get('provenance', {}).get('mapping', {})
    if not all(p.get(k) for k in ('plot', 'x_axis', 'y_axis', 'series')):
        raise ValueError('Need provenance.mapping source anchors: plot/x_axis/y_axis/series')
    plot = m['plot']
    if len(plot) != 4 or any(isinstance(p, bool) or not isinstance(p, int) for p in plot):
        raise ValueError('plot needs four integer image coordinates')
    l, t, r, b = plot
    if not (0 <= l < r < width and 0 <= t < b < height):
        raise ValueError('Invalid inclusive plot ROI')
    xa, ya = Axis(m['x_axis'], l, r, 'x'), Axis(m['y_axis'], t, b, 'y')
    ss = m['series']
    if not ss or len({s['name'] for s in ss}) != len(ss):
        raise ValueError('Series names must be unique')
    for s in ss:
        if not isinstance(s['name'], str) or not s['name'].strip():
            raise ValueError('Missing series name')
        if s['type'] not in ('line', 'bar') or len(ImageColor.getrgb(s['color'])) != 3:
            raise ValueError('Need line/bar and RGB color')
        if not 0 < number(s.get('tolerance_rgb', 65)) <= 150:
            raise ValueError('Invalid RGB tolerance')
        if s.get('max_run_px', 12) < 1 or s.get('sample_step_px', 1) < 1:
            raise ValueError('Invalid sampling/stroke settings')
        if not isinstance(s.get('sample_step_px', 1), int):
            raise ValueError('sample_step_px must be integer')
        if s['type'] == 'bar':
            if not t <= number(s['baseline_pixel']) <= b or not s.get('baseline', {}).get('source'):
                raise ValueError('Bar baseline needs in-ROI pixel position and provenance')
    for e in m.get('exclusions', []):
        if not e.get('reason') or not e.get('source') or len(e['box']) != 4:
            raise ValueError('Exclusion needs box/reason/source')
        a, c, d, f = e['box']
        if not all(isinstance(v, int) for v in e['box']) or not (0 <= a <= d < width and 0 <= c <= f < height):
            raise ValueError('Exclusion outside image')
    return m, xa, ya


def point(name, px, py, xerr, yerr, xa, ya):
    x, y = xa.value(px), ya.value(py)
    xi, yi = xa.interval(px, xerr), ya.interval(py, yerr)
    return {'series': name, 'pixel': [px, py], 'x': x, 'y': y, 'x_interval': xi, 'y_interval': yi,
            'csv_x': fmt(x, xi), 'csv_y': fmt(y, yi)}


def extract(image, m, xa, ya):
    import numpy as np
    from PIL import ImageColor
    rgb = np.asarray(image, dtype=float)
    l, t, r, b = m['plot']
    crop, ss = rgb[t:b+1, l:r+1], m['series']
    distances = np.stack([np.linalg.norm(crop-np.array(ImageColor.getrgb(s['color'])), axis=2) for s in ss])
    valid = np.zeros(crop.shape[:2], dtype=bool)
    inset = m.get('inset_px', 1)
    if not isinstance(inset, int) or not 0 <= inset < min(r-l, b-t)/2:
        raise ValueError('Invalid axis inset')
    valid[inset:valid.shape[0]-inset if inset else None, inset:valid.shape[1]-inset if inset else None] = True
    for e in m.get('exclusions', []):
        a, c, d, f = e['box']
        if max(a,l) <= min(d,r) and max(c,t) <= min(f,b):
            valid[max(c,t)-t:min(f,b)-t+1, max(a,l)-l:min(d,r)-l+1] = False
    tolerances = np.array([s.get('tolerance_rgb', 65) for s in ss])[:, None, None]
    candidates = distances <= tolerances
    eligible_distances = np.where(candidates, distances, np.inf)
    nearest = eligible_distances.argmin(axis=0)
    best = eligible_distances.min(axis=0)
    margin = number(m.get('color_margin_rgb', 8))
    if margin < 0:
        raise ValueError('Negative color margin')
    shared = (candidates & (distances <= best[None,:,:]+margin)).sum(axis=0) > 1
    records, reports, geometries = [], [], []
    for i, s in enumerate(ss):
        mask = candidates[i] & (nearest == i) & valid & ~shared
        ambiguous = candidates[i] & shared & valid
        rows, geometry, issues = [], [], []
        report = {'name':s['name'], 'type':s['type'], 'color':s['color'],
                  'candidate_pixels':int((candidates[i] & valid).sum()), 'assigned_pixels':int(mask.sum()),
                  'ambiguous_color_pixels':int(ambiguous.sum()), 'issues':issues}
        if ambiguous.any():
            issues.append('Some color evidence cannot be uniquely assigned')
        if s['type'] == 'line':
            samples, gaps = [], []
            for cx in range(mask.shape[1]):
                groups = runs(np.flatnonzero(mask[:,cx]))
                if len(groups) == 1 and len(groups[0]) <= s.get('max_run_px',12) and not ambiguous[:,cx].any():
                    g = groups[0]
                    samples.append((cx+l, float(np.median(g))+t, max(0.5,(len(g)-1)/2)))
                else:
                    samples.append(None)
                    if groups:
                        gaps.append({'pixel_x':cx+l, 'reason':'multiple runs/thick stroke/color ambiguity',
                                     'candidate_y_runs':[[g[0]+t,g[-1]+t] for g in groups]})
            segments, seg = [], []
            for sample in samples:
                if sample is None:
                    if seg:
                        segments.append(seg)
                        seg = []
                else:
                    if seg and abs(sample[1]-seg[-1][1]) > s.get('max_jump_px',18):
                        segments.append(seg)
                        seg = []
                        issues.append('Abrupt pixel jump: split, not joined')
                    seg.append(sample)
            if seg:
                segments.append(seg)
            if len(segments) > 1:
                issues.append('Visible trace has gaps; never interpolate missing columns')
            for sid, seg in enumerate(segments):
                selected = list(range(0,len(seg),s.get('sample_step_px',1)))
                if selected[-1] != len(seg)-1:
                    selected.append(len(seg)-1)
                geom = []
                for j in selected:
                    px, py, err = seg[j]
                    row = point(s['name'],px,py,0.5,err,xa,ya)
                    row['segment'] = sid
                    rows.append(row)
                    geom.append((px,py))
                geometry.append({'type':'line','points':geom})
            report.update({'segments':len(segments), 'ambiguous_columns':gaps,
                           'unobserved_column_runs':[[g[0]+l,g[-1]+l] for g in runs([j for j,v in enumerate(samples) if v is None])],
                           'method':'per-column contiguous-color centerline; not original sampling'})
            if gaps:
                issues.append('Some columns have ambiguous pixel geometry')
        else:
            base, mh = s['baseline_pixel']-t, s.get('min_height_px',3)
            components = runs([cx for cx in range(mask.shape[1]) if mask[:,cx].sum() >= mh])
            report['bar_candidate_column_runs'] = [[c[0]+l,c[-1]+l] for c in components]
            for cols in components:
                if len(cols) < s.get('min_width_px',3):
                    issues.append('Narrow component omitted, not assumed bar')
                    continue
                tops, direction, reason = [], None, None
                for cx in cols:
                    groups = runs(np.flatnonzero(mask[:,cx]))
                    if len(groups) != 1 or ambiguous[:,cx].any():
                        reason = 'Disconnected/overlapped bar column'
                        break
                    g, tol = groups[0], s.get('baseline_tolerance_px',2)
                    if abs(g[-1]-base) <= tol and g[0] < base-mh:
                        d, endpoint = -1, g[0]
                    elif abs(g[0]-base) <= tol and g[-1] > base+mh:
                        d, endpoint = 1, g[-1]
                    else:
                        reason = 'Component not connected to declared baseline'
                        break
                    if direction is not None and direction != d:
                        reason = 'Mixed baseline sides'
                        break
                    direction = d
                    tops.append(endpoint)
                if reason or (tops and max(tops)-min(tops) > s.get('flatness_px',2)):
                    issues.append(reason or 'Nonflat bar top: touching bars or occlusion unresolved')
                    continue
                if not tops:
                    continue
                px, py = (cols[0]+cols[-1])/2+l, float(np.median(tops))+t
                row = point(s['name'],px,py,1,max(0.5,(max(tops)-min(tops))/2),xa,ya)
                row['bar_pixel_box'] = [cols[0]+l,min(py,base+t),cols[-1]+l,max(py,base+t)]
                rows.append(row)
                geometry.append({'type':'bar','box':row['bar_pixel_box']})
            report.update({'bars_recovered':len(rows), 'method':'contiguous filled bar columns with observed baseline connection',
                           'count_boundary':'Visible components only; hidden/zero-height/equal-height touching bars cannot be counted'})
        if not rows:
            issues.append('No uniquely recoverable data for this series')
        if m.get('unresolved_regions'):
            issues.append('Runtime reported unresolved regions')
        report['rows'] = len(rows)
        records.extend(rows)
        geometries.append(geometry)
        reports.append(report)
    return records,reports,geometries


def render(m, xa, ya, geometries, out):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.lines import Line2D
    from matplotlib.patches import Rectangle
    matplotlib.rcParams.update({'svg.fonttype':'none', 'font.size':9, 'text.usetex':False,
                                'font.family':'DejaVu Sans', 'axes.linewidth':0.8})
    l,t,r,b = m['plot']
    width = max(6.0,min(14.0,(r-l)/85))
    fig, ax = plt.subplots(figsize=(width,max(4.2,width*(b-t)/(r-l))),layout='constrained')
    ax.set_xlim(l,r)
    ax.set_ylim(b,t)
    ax.set_xlabel(xa.name,parse_math=False)
    ax.set_ylabel(ya.name,parse_math=False)
    for axis,obj in ((ax.xaxis,xa),(ax.yaxis,ya)):
        axis.set_ticks([v['pixel'] for v in obj.ticks])
        axis.set_ticklabels([str(v.get('label',v['value'])) for v in obj.ticks],parse_math=False)
    handles = []
    for idx,(s,objects) in enumerate(zip(m['series'],geometries)):
        for j,obj in enumerate(objects):
            gid = f'data-series-{idx}-object-{j}'
            if obj['type'] == 'line':
                xs,ys = zip(*obj['points'])
                artist, = ax.plot(xs,ys,color=s['color'],linewidth=s.get('stroke_width_px',1.5),
                                  marker='.' if len(xs)==1 else None,markersize=2)
                artist.set_gid(gid)
            else:
                a,c,d,f = obj['box']
                artist = Rectangle((a,c),d-a+1,f-c,color=s['color'],linewidth=0)
                artist.set_gid(gid)
                ax.add_patch(artist)
        handles.append(Line2D([],[],color=s['color'],linewidth=2,label=s['name']))
    legend = ax.legend(handles=handles,loc='upper left',bbox_to_anchor=(1.01,1),frameon=False)
    for label in legend.get_texts():
        label.set_parse_math(False)
    fig.savefig(out/'figure.svg',metadata={'Description':'Pixel digitization estimates, not original measurements'})
    fig.savefig(out/'preview.png',dpi=130)
    plt.close(fig)


def svg_checks(path):
    root = ET.parse(path).getroot()
    tags = [e.tag.rsplit('}',1)[-1] for e in root.iter()]
    data = [e for e in root.iter() if e.attrib.get('id','').startswith('data-series-')]
    return {'svg_parse':True, 'svg_native_text':'text' in tags,
            'svg_no_raster':'image' not in tags and 'foreignObject' not in tags, 'svg_data_objects':len(data)}


def _is_reparse_point(path):
    # Path.is_junction() was added after the Python version used by the local
    # runner.  Windows junctions are still reparse points, so inspect the
    # portable stat result when that newer helper is unavailable.
    try:
        attributes = getattr(path.stat(), "st_file_attributes", 0)
    except OSError:
        return False
    return bool(attributes & 0x0400)  # FILE_ATTRIBUTE_REPARSE_POINT


def _safe_cli_path(raw, label):
    supplied = Path(raw)
    if ".." in supplied.parts:
        raise ValueError(label + " path must not contain parent traversal")
    absolute = Path(os.path.abspath(os.fspath(supplied)))
    for component in (absolute, *absolute.parents):
        if component.is_symlink():
            raise ValueError(label + " path contains a symlink")
        if component.exists() and (_is_reparse_point(component) or
                                   getattr(component, "is_junction", lambda: False)()):
            raise ValueError(label + " path contains a junction")
    return absolute.resolve()


def _validate_cli_paths(image_arg, meta_arg, output_arg):
    # Check lexical filesystem paths before resolve, which otherwise erases a
    # symlink alias and makes an input write boundary harder to detect.
    image_path = _safe_cli_path(image_arg, "image")
    meta_path = _safe_cli_path(meta_arg, "metadata")
    output = _safe_cli_path(output_arg, "output")
    if image_path == meta_path:
        raise ValueError("Image and metadata inputs must be distinct files")
    if not image_path.is_file() or not meta_path.is_file():
        raise ValueError("Image and metadata must be existing regular files")
    try:
        if os.path.samefile(image_path, meta_path):
            raise ValueError("Image and metadata inputs must be distinct files")
    except (OSError, NotImplementedError):
        pass
    try:
        input_root = Path(os.path.commonpath([str(image_path.parent), str(meta_path.parent)]))
    except ValueError as exc:
        raise ValueError("Image and metadata must share an input volume") from exc
    if output == input_root or input_root in output.parents or output in input_root.parents:
        raise ValueError("Output directory must be separate from the common input tree")
    if output in (image_path, meta_path):
        raise ValueError("Output path aliases an input file")
    return image_path, meta_path, output


def execute(image_path, meta_path, out):
    start = time.monotonic()
    image_path, meta_path, out = _validate_cli_paths(image_path, meta_path, out)
    package = Path(__file__).resolve().parent
    if out == package or package in out.parents:
        raise ValueError('Runtime outputs must not enter submission package')
    if out.exists() and any(out.iterdir()):
        raise ValueError('Output directory must be empty; inputs and previous outputs are never overwritten')
    if image_path == meta_path or out in (image_path,meta_path):
        raise ValueError('Input/output path collision')
    out.mkdir(parents=True,exist_ok=True)
    result = {'schema':'digitize-runtime/1','tool_version':VERSION,'case_id':None,
              'parse_status':'failed','case_status':'partial','official_contract_status':'unmapped',
              'scientific_boundary':'Pixel estimates only; not original measurement records. No hidden-data reconstruction.',
              'verification':[],'missing_information':[],'artifacts':{}}
    def save():
        result['elapsed_seconds'] = round(time.monotonic()-start,4)
        (out/'result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf-8')
    save()
    try:
        raw = json.loads(meta_path.read_text(encoding='utf-8-sig'))
        if not isinstance(raw, dict):
            raise ValueError('Metadata must be a JSON object')
        local = raw.get('digitizer_input', raw)
        case_id = raw.get('case_id', local.get('case_id') if isinstance(local, dict) else None)
        if isinstance(case_id, str) and case_id.strip():
            result['case_id'] = case_id
        if 'output_contract' in raw:
            result['output_contract'] = raw['output_contract']
        save()
        if not isinstance(local, dict):
            raise ValueError('digitizer_input must be a JSON object')
        if 'digitizer_input' in raw and 'case_id' in raw and raw['case_id'] != local.get('case_id'):
            raise ValueError('case_id conflict between runtime envelope and normalized input')
        os.environ['MPLCONFIGDIR'] = str(out/'.mplconfig')
        from PIL import Image
        import numpy
        result['dependencies'] = {n:importlib.metadata.version(n) for n in ('Pillow','numpy','matplotlib')}
        result['sources'] = {'image':{'path':str(image_path),'sha256':sha(image_path)},
                             'meta':{'path':str(meta_path),'sha256':sha(meta_path)},'engine_sha256':sha(__file__)}
        with Image.open(image_path) as im:
            if im.format not in ('PNG','JPEG'):
                raise ValueError('Only PNG/JPG supported')
            if 'A' in im.getbands() or 'transparency' in im.info:
                image = Image.alpha_composite(Image.new('RGBA',im.size,'white'),im.convert('RGBA')).convert('RGB')
            else:
                image = im.convert('RGB')
        m,xa,ya = validate_meta(raw,*image.size)
        result.update({'case_id':m['case_id'],'parse_status':'ok','normalized_input':m,
                       'calibration':{'x':xa.report,'y':ya.report},
                       'precision':{'model':'Conservative pixel intervals, NOT statistical confidence intervals',
                                    'confidence_interpretation':'No statistical confidence level is assigned',
                                    'uncertainty_fields':'point_evidence[].x_interval and point_evidence[].y_interval',
                                    'rule':'stroke half-thickness + anchor uncertainty + max calibration residual',
                                    'csv':'rounded at one tenth of pixel uncertainty; no interpolation'}})
        save()
        records,reports,geometries = extract(image,m,xa,ya)
        result.update({'series':reports,'point_evidence':records})
        with (out/'data.csv').open('w',newline='',encoding='utf-8') as f:
            writer = csv.writer(f)
            writer.writerow(['series','x','y'])
            writer.writerows((p['series'],p['csv_x'],p['csv_y']) for p in records)
        render(m,xa,ya,geometries,out)
        checks = svg_checks(out/'figure.svg')
        checks.update({'csv_header':(out/'data.csv').read_text(encoding='utf-8').splitlines()[0]=='series,x,y',
                       'finite_data':all(math.isfinite(p[k]) for p in records for k in ('x','y')),
                       'all_series_have_data':all(s['rows']>0 for s in reports), 'has_data':bool(records),
                       'inputs_unchanged':all(sha(p)==result['sources'][k]['sha256'] for p,k in ((image_path,'image'),(meta_path,'meta')))})
        checks['svg_data_count'] = checks['svg_data_objects']==sum(len(g) for g in geometries)
        result['verification'] = [{'check':k,'status':'pass' if v else 'fail','observed':v}
                                  for k,v in checks.items() if k!='svg_data_objects']
        result['verification'].append({'check':'visual_review_performed','status':'not_run','observed':False})
        structural = all(v for k,v in checks.items() if k not in ('svg_data_objects','all_series_have_data','has_data'))
        result['case_status'] = 'partial' if any(s['issues'] for s in reports) or not checks['all_series_have_data'] else 'completed'
        if not structural:
            result['case_status'] = 'failed'
        result['artifacts'] = {n:{'path':n,'sha256':sha(out/n)} for n in ('data.csv','figure.svg','preview.png')}
        result['official_contract_status'] = 'unmapped; runtime Agent must validate actual output_contract'
        result['missing_information'] = ['Actual platform output_contract not interpreted by local core',
                                         'Rendered preview requires runtime visual inspection']
        save()
        return 0 if structural and records else 2
    except Exception as exc:
        result['case_status'] = 'partial'
        result['missing_information'].append(f'{type(exc).__name__}: {exc}')
        result['verification'].append({'check':'execution','status':'fail','observed':type(exc).__name__})
        save()
        return 2


def main():
    if len(sys.argv)!=4:
        print('Usage: digitize.py <PNG/JPG> <meta.json> <output-directory>',file=sys.stderr)
        return 2
    try:
        return execute(*sys.argv[1:])
    except (OSError,ValueError) as exc:
        print(str(exc),file=sys.stderr)
        return 2


if __name__=='__main__':
    raise SystemExit(main())
