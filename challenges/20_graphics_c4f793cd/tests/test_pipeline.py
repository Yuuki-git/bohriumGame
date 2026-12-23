import sys
sys.dont_write_bytecode = True

import csv
import json
import math
import os
import re
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRATCH = Path(os.environ.get('S04_TEST_SCRATCH', str(ROOT.parent.parent / '_scratch' / 'c4f793cd')))
sys.path.insert(0, str(ROOT))

from stat_core import _student_t_ppf, analyze, caption, read_design, sha
from runtime_contract import project_result, read_runtime, validate_schema


NS = '{http://www.w3.org/2000/svg}'
XLINK = '{http://www.w3.org/1999/xlink}'
PT_PER_CM = 72.0 / 2.54


def _run_cli(raw_path, design_path, out_dir):
    env = dict(os.environ)
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    return subprocess.run(
        [sys.executable, '-X', 'utf8', '-u', '-B', str(ROOT / 'make_plot.py'),
         str(raw_path), str(design_path), str(out_dir)],
        env=env, capture_output=True, text=True, encoding='utf-8', errors='replace',
    )


def _svg_pt(val_str):
    m = re.match(r'^\s*([0-9]+(?:\.[0-9]+)?)\s*(pt|px|in|cm|mm)?\s*$', str(val_str))
    assert m, f'Bad SVG length: {val_str!r}'
    v, u = float(m.group(1)), (m.group(2) or 'pt')
    if u in ('pt', 'px'):
        return v
    if u == 'in':
        return v * 72.0
    if u == 'cm':
        return v * PT_PER_CM
    if u == 'mm':
        return v * PT_PER_CM / 10.0
    raise AssertionError(f'Unknown SVG unit: {u}')


def _parse_svg_path_coords(d_str):
    """Extract (x, y) coordinate pairs from simple M/L SVG path commands."""
    tokens = re.findall(r'[MLHVZmlhvz]|[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?', d_str)
    pts = []
    i = 0
    cmd = None
    while i < len(tokens):
        if tokens[i] in 'MLml':
            cmd = tokens[i]
            i += 1
        elif cmd in ('M', 'L') and i + 1 < len(tokens):
            pts.append((float(tokens[i]), float(tokens[i + 1])))
            i += 2
        else:
            i += 1
    return pts


def _svg_text_aabb(tel):
    """Independent conservative SVG <text> AABB parser directly from XML attributes."""
    txt = ''.join(tel.itertext()).strip()
    style = tel.attrib.get('style', '')
    m_fs = re.search(r'font-size:\s*([0-9]+(?:\.[0-9]+)?)\s*(?:px|pt)', style)
    fs = float(m_fs.group(1)) if m_fs else 7.0
    m_anch = re.search(r'text-anchor:\s*(start|middle|end)', style)
    anchor = m_anch.group(1) if m_anch else 'start'

    x = float(tel.attrib['x']) if 'x' in tel.attrib else 0.0
    y = float(tel.attrib['y']) if 'y' in tel.attrib else 0.0
    rot_deg = 0.0
    tf = tel.attrib.get('transform', '')
    m_tr = re.search(r'translate\(\s*([-0-9.]+)\s+([-0-9.]+)\s*\)', tf)
    if m_tr:
        x += float(m_tr.group(1))
        y += float(m_tr.group(2))
    m_rot = re.search(r'rotate\(\s*([-0-9.]+)(?:\s+([-0-9.]+)\s+([-0-9.]+))?\s*\)', tf)
    if m_rot:
        rot_deg = float(m_rot.group(1))

    # Arial average glyph width ~0.52*fs (cap height ~0.72*fs, descent ~0.22*fs)
    w = max(fs * 0.5, sum(0.28 if c == ' ' else (0.32 if c in 'ilI1|.,:;\'()[]/' else (0.76 if c in 'mwMW@%' else 0.54)) for c in txt) * fs)
    asc, desc = 0.78 * fs, 0.22 * fs
    if anchor == 'middle':
        lx0, lx1 = -0.5 * w, 0.5 * w
    elif anchor == 'end':
        lx0, lx1 = -w, 0.0
    else:
        lx0, lx1 = 0.0, w
    ly0, ly1 = -asc, desc  # SVG y increases downward

    rad = math.radians(rot_deg)
    c, s = math.cos(rad), math.sin(rad)
    corners = []
    for dx, dy in ((lx0, ly0), (lx1, ly0), (lx1, ly1), (lx0, ly1)):
        corners.append((x + dx * c - dy * s, y + dx * s + dy * c))
    xs = [p[0] for p in corners]
    ys = [p[1] for p in corners]
    return txt, fs, rot_deg, (min(xs), min(ys), max(xs), max(ys)), corners


def _assert_harbor_svg_and_outputs(
    tc, out_dir, width_cm, expected_ns, expected_centers, expected_intervals,
    expected_points_by_group, scale, paired, error_bar, unit_name, has_technical, y_label,
):
    """Independent replica of the Harbor S04 verifier reading ONLY figure.svg, figure.png, caption.txt."""
    svg_path = out_dir / 'figure.svg'
    png_path = out_dir / 'figure.png'
    cap_path = out_dir / 'caption.txt'
    tc.assertTrue(svg_path.is_file(), 'Missing figure.svg')
    tc.assertTrue(png_path.is_file(), 'Missing figure.png')
    tc.assertTrue(cap_path.is_file(), 'Missing caption.txt')

    # 1. PNG 600 dpi
    from PIL import Image
    with Image.open(png_path) as im:
        tc.assertEqual(im.format, 'PNG')
        dpi = im.info.get('dpi', (0, 0))
        tc.assertTrue(all(abs(x - 600.0) < 0.2 for x in dpi), f'Bad PNG dpi: {dpi}')
        tc.assertGreater(im.width, 0)
        tc.assertGreater(im.height, 0)

    # 2. SVG XML dimensions, vector purity, Arial, 6-8 pt
    root = ET.parse(svg_path).getroot()
    tc.assertEqual(root.tag, f'{NS}svg')
    tc.assertEqual(list(root.iter(f'{NS}image')), [], 'SVG must not embed raster images')
    w_pt = _svg_pt(root.attrib['width'])
    h_pt = _svg_pt(root.attrib['height'])
    w_cm = w_pt / PT_PER_CM
    h_cm = h_pt / PT_PER_CM
    tc.assertLessEqual(abs(w_cm - width_cm), 0.05, f'Width {w_cm:.4f} cm != {width_cm} +/- 0.05 cm')
    tc.assertLessEqual(h_cm, 8.0 + 1e-6, f'Height {h_cm:.4f} cm > 8.0 cm')

    texts = list(root.iter(f'{NS}text'))
    tc.assertTrue(texts, 'No native <text> elements found (svg.fonttype="none" missing)')
    parsed_boxes = []
    all_txt = []
    for tel in texts:
        style = tel.attrib.get('style', '')
        m_fs = re.search(r'font-size:\s*([0-9]+(?:\.[0-9]+)?)\s*(?:px|pt)', style)
        if m_fs:
            fs = float(m_fs.group(1))
            tc.assertTrue(6.0 - 1e-6 <= fs <= 8.0 + 1e-6, f'Font size {fs} outside [6, 8] pt')
        if style:
            tc.assertIn('arial', style.lower(), f'Missing Arial in style: {style}')
        for tsp in tel.iter(f'{NS}tspan'):
            ts_style = tsp.attrib.get('style', '')
            m_tfs = re.search(r'font-size:\s*([0-9]+(?:\.[0-9]+)?)\s*(?:px|pt)', ts_style)
            if m_tfs:
                tfs = float(m_tfs.group(1))
                tc.assertTrue(6.0 - 1e-6 <= tfs <= 8.0 + 1e-6, f'Tspan font size {tfs} outside [6, 8] pt')
        txt, fs, rot, aabb, corners = _svg_text_aabb(tel)
        if txt:
            all_txt.append(txt)
            parsed_boxes.append((txt, rot, aabb, corners))

    # 3. Zero out-of-bounds and zero pairwise text overlap in SVG XML!
    for txt, rot, (x0, y0, x1, y1), _ in parsed_boxes:
        tc.assertGreaterEqual(x0, -0.5, f'Text {txt!r} clips left edge: x0={x0:.2f}')
        tc.assertLessEqual(x1, w_pt + 0.5, f'Text {txt!r} clips right edge: x1={x1:.2f} > {w_pt:.2f}')
        tc.assertGreaterEqual(y0, -0.5, f'Text {txt!r} clips top edge: y0={y0:.2f}')
        tc.assertLessEqual(y1, h_pt + 0.5, f'Text {txt!r} clips bottom edge: y1={y1:.2f} > {h_pt:.2f}')

    for i in range(len(parsed_boxes)):
        for j in range(i + 1, len(parsed_boxes)):
            t1, r1, a1, _ = parsed_boxes[i]
            t2, r2, a2, _ = parsed_boxes[j]
            overlap_x = min(a1[2], a2[2]) - max(a1[0], a2[0])
            overlap_y = min(a1[3], a2[3]) - max(a1[1], a2[1])
            tc.assertFalse(
                overlap_x > 0.5 and overlap_y > 0.5,
                f'SVG text AABB overlap between {t1!r} {a1} and {t2!r} {a2}',
            )

    # 4. Y-axis title and per-group n = <int>
    joined_all = ' '.join(all_txt)
    for token in y_label.split():
        tc.assertIn(token, joined_all, f'Y-label token {token!r} missing from SVG text')
    n_matches = [int(re.fullmatch(r'n\s*=\s*(\d+)', t).group(1)) for t in all_txt if re.fullmatch(r'n\s*=\s*\d+', t)]
    tc.assertEqual(n_matches, expected_ns, f'SVG n labels {n_matches} != expected {expected_ns}')

    # 5. Calibrate y_svg -> y_data from SVG <g id="ytick_*"> elements!
    cal_pts = []
    for g in root.iter(f'{NS}g'):
        gid = g.attrib.get('id', '')
        if re.fullmatch(r'ytick_\d+', gid):
            uses = list(g.iter(f'{NS}use'))
            tels = list(g.iter(f'{NS}text'))
            if uses and tels:
                tick_y_svg = float(uses[0].attrib['y'])
                tick_val = float(''.join(tels[0].itertext()).strip())
                cal_pts.append((tick_y_svg, math.log10(tick_val) if scale == 'log' else tick_val))
    tc.assertGreaterEqual(len(cal_pts), 2, f'Fewer than 2 calibrated y-ticks in SVG: {cal_pts}')
    # Linear fit y_analysis = slope * y_svg + intercept
    y0_svg, z0 = cal_pts[0]
    y1_svg, z1 = cal_pts[-1]
    slope = (z1 - z0) / (y1_svg - y0_svg)
    intercept = z0 - slope * y0_svg

    def svg_y_to_data(y_svg):
        z = slope * y_svg + intercept
        return (10.0 ** z) if scale == 'log' else z

    # 6. Verify gid prefixes AND reverse-engineered coordinates!
    g_by_id = {el.attrib['id']: el for el in root.iter(f'{NS}g') if 'id' in el.attrib}
    for i, exp_n in enumerate(expected_ns):
        if exp_n > 0:
            tc.assertIn(f'pts_{i}', g_by_id, f'Missing pts_{i}')
            uses = list(g_by_id[f'pts_{i}'].iter(f'{NS}use'))
            tc.assertEqual(len(uses), exp_n, f'pts_{i} point count {len(uses)} != {exp_n}')
            got_ys = sorted(svg_y_to_data(float(u.attrib['y'])) for u in uses)
            exp_ys = sorted(expected_points_by_group[i])
            for gval, eval_ in zip(got_ys, exp_ys):
                tc.assertAlmostEqual(gval, eval_, delta=max(1e-3 * abs(eval_), 1e-4))

            tc.assertIn(f'mean_{i}', g_by_id, f'Missing mean_{i}')
            paths = list(g_by_id[f'mean_{i}'].iter(f'{NS}path'))
            tc.assertTrue(paths, f'mean_{i} has no path')
            coords = _parse_svg_path_coords(paths[0].attrib['d'])
            got_mean = svg_y_to_data(coords[0][1])
            tc.assertAlmostEqual(got_mean, expected_centers[i], delta=max(1e-3 * abs(expected_centers[i]), 1e-4))

        if exp_n >= 2 and error_bar != 'none':
            err_bars = [k for k in g_by_id if k.startswith(f'err_bar_{i}')]
            err_caps = [k for k in g_by_id if k.startswith(f'err_cap_{i}')]
            tc.assertTrue(err_bars, f'Missing err_bar_{i}*')
            tc.assertGreaterEqual(len(err_caps), 2, f'Missing err_cap_{i}* caps')
            bpath = list(g_by_id[err_bars[0]].iter(f'{NS}path'))[0]
            bcoords = _parse_svg_path_coords(bpath.attrib['d'])
            got_vals = sorted(svg_y_to_data(p[1]) for p in bcoords)
            exp_lo, exp_hi = expected_intervals[i]
            tc.assertAlmostEqual(got_vals[0], exp_lo, delta=max(2e-3 * abs(exp_lo), 1e-4))
            tc.assertAlmostEqual(got_vals[-1], exp_hi, delta=max(2e-3 * abs(exp_hi), 1e-4))

    pair_ids = sorted(k for k in g_by_id if k.startswith('pair'))
    if paired:
        tc.assertEqual(len(pair_ids), expected_ns[0], f'pair count {len(pair_ids)} != {expected_ns[0]}')
    else:
        tc.assertEqual(len(pair_ids), 0, f'Unpaired plot should not have pair gids: {pair_ids}')

    # 7. Caption contract checks (UNIQUE error-bar type, unit_name, technical, geometric, paired)
    cap = cap_path.read_text(encoding='utf-8')
    has_sd = bool(re.search(r'\bSD\b|standard deviation', cap, re.I))
    has_sem = bool(re.search(r'\bSEM\b|standard error', cap, re.I))
    has_ci = bool(re.search(r'\b95%\s*CI\b|\bCI\s*95\b|confidence interval', cap, re.I))
    if error_bar == 'SD':
        tc.assertTrue(has_sd and not has_sem and not has_ci, f'Caption SD uniqueness failed: {cap}')
    elif error_bar == 'SEM':
        tc.assertTrue(has_sem and not has_sd and not has_ci, f'Caption SEM uniqueness failed: {cap}')
    elif error_bar == 'CI95':
        tc.assertTrue(has_ci and not has_sd and not has_sem, f'Caption CI95 uniqueness failed: {cap}')

    tc.assertIn(unit_name, cap, f'unit_name {unit_name!r} missing from caption')
    if has_technical:
        tc.assertIn('technical', cap.lower(), 'Expected "technical" in caption when technical column present')
    else:
        tc.assertNotIn('technical', cap.lower(), 'Unexpected "technical" in caption when technical=null')
    if scale == 'log':
        tc.assertIn('geometric', cap.lower(), 'Expected "geometric" in caption for log scale')
    else:
        tc.assertNotIn('geometric', cap.lower(), 'Unexpected "geometric" in caption for linear scale')
    if paired:
        tc.assertIn('paired', cap.lower(), 'Expected "paired" in caption for paired design')


class S04OfficialContractTests(unittest.TestCase):
    def _mktemp(self):
        SCRATCH.mkdir(parents=True, exist_ok=True)
        td = tempfile.TemporaryDirectory(dir=SCRATCH)
        self.addCleanup(td.cleanup)
        return Path(td.name)

    def test_01_official_linear_unpaired_sem_bom_extra_group_missing_whitespace(self):
        """Scenario 1: Official Topic #229 design.json, UTF-8 BOM, extra plate col, extra unrequested group, NA/whitespace/sci."""
        root = self._mktemp()
        raw = root / 'raw.csv'
        # Extra group "Sham" must be dropped; whitespace around headers/groups/mouse IDs must merge; NA/ND/"" excluded
        csv_text = '\n'.join([
            ' plate , treatment , mouse , well , IL6_pg_mL ',
            'P1, Vehicle , M1 , W1 , 10.0',
            'P1,Vehicle,M1,W2,14.0',
            'P1,Vehicle,M2,W1,2.0e+1',
            'P1,Vehicle,M2,W2,NA',
            'P2,Vehicle,M3,W1,30',
            'P2,Vehicle,M3,W2,BLQ',
            'P1,LPS,M4,W1,100',
            'P1,LPS,M4,W2,120',
            'P1,LPS,M5,W1,1.3e2',
            'P1,LPS,M5,W2,150',
            'P1,LPS,M6,W1,170',
            'P1,LPS,M6,W2,-',
            'P1,LPS + Dex,M7,W1,40',
            'P1,LPS + Dex,M7,W2,60',
            'P1,LPS + Dex,M8,W1,70',
            'P1,LPS + Dex,M8,W2,',
            'P1,LPS + Dex,M9,W1,90',
            'P1,LPS + Dex,M9,W2,ND',
            'P1,ShamExtra,M99,W1,9999',
        ]) + '\n'
        raw.write_text(csv_text, encoding='utf-8-sig')
        design = {
            'columns': {'group': 'treatment', 'unit': 'mouse', 'technical': 'well', 'value': 'IL6_pg_mL'},
            'groups': ['Vehicle', 'LPS', 'LPS + Dex'],
            'paired': False,
            'error_bar': 'SEM',
            'scale': 'linear',
            'y_label': 'Serum IL-6 (pg/mL)',
            'unit_name': 'mice',
            'width_cm': 8.3,
        }
        dp = root / 'design.json'
        dp.write_text(json.dumps(design), encoding='utf-8')
        out = root / 'out'
        p = _run_cli(raw, dp, out)
        self.assertEqual(p.returncode, 0, p.stderr)

        # Ground truth:
        # Vehicle units: M1=(10+14)/2=12, M2=20, M3=30 -> mean=62/3, sd=sqrt(((12-62/3)^2+(20-62/3)^2+(30-62/3)^2)/2), sem=sd/sqrt(3)
        # LPS units: M4=110, M5=140, M6=170 -> mean=140, sd=30, sem=30/sqrt(3)
        # LPS+Dex units: M7=50, M8=70, M9=90 -> mean=70, sd=20, sem=20/sqrt(3)
        pts_exp = [[12.0, 20.0, 30.0], [110.0, 140.0, 170.0], [50.0, 70.0, 90.0]]
        centers = [sum(v) / 3.0 for v in pts_exp]
        intervals = []
        for vals, mu in zip(pts_exp, centers):
            sd = math.sqrt(sum((x - mu) ** 2 for x in vals) / 2.0)
            sem = sd / math.sqrt(3.0)
            intervals.append((mu - sem, mu + sem))

        _assert_harbor_svg_and_outputs(
            self, out, 8.3, [3, 3, 3], centers, intervals, pts_exp,
            scale='linear', paired=False, error_bar='SEM', unit_name='mice',
            has_technical=True, y_label='Serum IL-6 (pg/mL)',
        )

    def test_02_unpaired_reused_unit_ids_stay_separate_per_group(self):
        """Scenario 2: Unpaired mouse IDs 1, 2, 3, 4 reused across all groups must stay separate per group."""
        root = self._mktemp()
        raw = root / 'raw.csv'
        rows = ['treatment,mouse,well,val']
        # Same IDs 1, 2, 3, 4 in every group
        data = {'Ctrl': [10, 12, 14, 16], 'Low': [20, 24, 28, 32], 'High': [40, 50, 60, 70]}
        for g, vals in data.items():
            for idx, v in enumerate(vals, 1):
                rows.append(f'{g},{idx},W1,{v - 1}')
                rows.append(f'{g},{idx},W2,{v + 1}')
        raw.write_text('\n'.join(rows) + '\n', encoding='utf-8')
        design = {
            'columns': {'group': 'treatment', 'unit': 'mouse', 'technical': 'well', 'value': 'val'},
            'groups': ['Ctrl', 'Low', 'High'],
            'paired': False,
            'error_bar': 'SD',
            'scale': 'linear',
            'y_label': 'Activity (U/L)',
            'unit_name': 'mice',
            'width_cm': 8.5,
        }
        dp = root / 'design.json'
        dp.write_text(json.dumps(design), encoding='utf-8')
        out = root / 'out'
        p = _run_cli(raw, dp, out)
        self.assertEqual(p.returncode, 0, p.stderr)

        pts_exp = [[10.0, 12.0, 14.0, 16.0], [20.0, 24.0, 28.0, 32.0], [40.0, 50.0, 60.0, 70.0]]
        centers = [13.0, 26.0, 55.0]
        intervals = []
        for vals, mu in zip(pts_exp, centers):
            sd = math.sqrt(sum((x - mu) ** 2 for x in vals) / 3.0)
            intervals.append((mu - sd, mu + sd))

        _assert_harbor_svg_and_outputs(
            self, out, 8.5, [4, 4, 4], centers, intervals, pts_exp,
            scale='linear', paired=False, error_bar='SD', unit_name='mice',
            has_technical=True, y_label='Activity (U/L)',
        )

    def test_03_paired_sd_incomplete_unit_excluded_and_extra_group_ignored(self):
        """Scenario 3: Paired SD drops incomplete units across all target groups; ignores unrequested extra group."""
        root = self._mktemp()
        raw = root / 'raw.csv'
        rows = [
            'timepoint,patient,rep,score',
            # Complete patients P1, P2, P3
            'Pre,P1,1,10', 'Pre,P1,2,10', 'Mid,P1,1,20', 'Post,P1,1,30',
            'Pre,P2,1,20', 'Mid,P2,1,40', 'Mid,P2,2,NA', 'Post,P2,1,60',
            'Pre,P3,1,30', 'Mid,P3,1,60', 'Post,P3,1,90',
            # P1 also has an unrequested extra group; P2/P3 do not -> must NOT drop P2/P3!
            'FollowUpExtra,P1,1,999',
            # Incomplete P4 missing Post -> drop completely!
            'Pre,P4,1,500', 'Mid,P4,1,500',
            # Incomplete P5 all NA in Mid -> drop completely!
            'Pre,P5,1,400', 'Mid,P5,1,NA', 'Mid,P5,2,N/A', 'Post,P5,1,400',
        ]
        raw.write_text('\n'.join(rows) + '\n', encoding='utf-8')
        design = {
            'columns': {'group': 'timepoint', 'unit': 'patient', 'technical': 'rep', 'value': 'score'},
            'groups': ['Pre', 'Mid', 'Post'],
            'paired': True,
            'error_bar': 'SD',
            'scale': 'linear',
            'y_label': 'Clinical Score',
            'unit_name': 'patients',
            'width_cm': 9.0,
        }
        dp = root / 'design.json'
        dp.write_text(json.dumps(design), encoding='utf-8')
        out = root / 'out'
        p = _run_cli(raw, dp, out)
        self.assertEqual(p.returncode, 0, p.stderr)

        pts_exp = [[10.0, 20.0, 30.0], [20.0, 40.0, 60.0], [30.0, 60.0, 90.0]]
        centers = [20.0, 40.0, 60.0]
        intervals = [(10.0, 30.0), (20.0, 60.0), (30.0, 90.0)]
        _assert_harbor_svg_and_outputs(
            self, out, 9.0, [3, 3, 3], centers, intervals, pts_exp,
            scale='linear', paired=True, error_bar='SD', unit_name='patients',
            has_technical=True, y_label='Clinical Score',
        )
        cap = (out / 'caption.txt').read_text(encoding='utf-8')
        self.assertIn('2 incomplete paired patients', cap)

    def test_04_log_ci95_technical_nonpositive_and_stdlib_t_accuracy(self):
        """Scenario 4: Log10 CI95 with technical reps, <=0 exclusion, geometric mean, and exact stdlib t-quantile."""
        # Verify pure-stdlib Student-t quantile against exact reference values (accurate to < 1e-12)
        ref_t975 = {
            1: 12.706204736174696,
            2: 4.302652729749462,
            5: 2.5705818356363146,
            10: 2.2281388519862744,
            30: 2.0422724563012378,
        }
        for df, expected_q in ref_t975.items():
            got = _student_t_ppf(0.975, df, force_stdlib=True)
            self.assertAlmostEqual(got, expected_q, places=12)

        root = self._mktemp()
        raw = root / 'raw.csv'
        rows = [
            'group,donor,well,titer',
            # Group A: D1 -> (1, 100) geo=10 (log=1); D2 -> (10, 1000) geo=100 (log=2); D3 -> (1000, 0[excluded]) geo=1000 (log=3)
            # D4 has only -5 -> empty unit excluded!
            'A,D1,1,1', 'A,D1,2,100',
            'A,D2,1,10', 'A,D2,2,1e3',
            'A,D3,1,1000', 'A,D3,2,0',
            'A,D4,1,-5',
            # Group B: D5 -> 100 (log=2); D6 -> 1000 (log=3); D7 -> 10000 (log=4)
            'B,D5,1,100', 'B,D6,1,1000', 'B,D7,1,1e4',
        ]
        raw.write_text('\n'.join(rows) + '\n', encoding='utf-8')
        design = {
            'columns': {'group': 'group', 'unit': 'donor', 'technical': 'well', 'value': 'titer'},
            'groups': ['A', 'B'],
            'paired': False,
            'error_bar': 'CI95',
            'scale': 'log',
            'y_label': 'Antibody Titer',
            'unit_name': 'donors',
            'width_cm': 8.3,
        }
        dp = root / 'design.json'
        dp.write_text(json.dumps(design), encoding='utf-8')
        out = root / 'out'
        p = _run_cli(raw, dp, out)
        self.assertEqual(p.returncode, 0, p.stderr)

        t_crit = _student_t_ppf(0.975, 2, force_stdlib=True)
        # Group A log10=[1, 2, 3]: mu=2, sd=1, sem=1/sqrt(3), ci=t_crit/sqrt(3)
        ci_log = t_crit / math.sqrt(3.0)
        pts_exp = [[10.0, 100.0, 1000.0], [100.0, 1000.0, 10000.0]]
        centers = [100.0, 1000.0]
        intervals = [
            (10.0 ** (2.0 - ci_log), 10.0 ** (2.0 + ci_log)),
            (10.0 ** (3.0 - ci_log), 10.0 ** (3.0 + ci_log)),
        ]
        _assert_harbor_svg_and_outputs(
            self, out, 8.3, [3, 3], centers, intervals, pts_exp,
            scale='log', paired=False, error_bar='CI95', unit_name='donors',
            has_technical=True, y_label='Antibody Titer',
        )

    def test_05_technical_null_does_not_claim_technical_aggregation(self):
        """Scenario 5: technical: null must NOT guess a technical column or mention 'technical' in caption.txt."""
        root = self._mktemp()
        raw = root / 'raw.csv'
        # Intentionally include an irrelevant column named 'well' while design says technical=null!
        rows = [
            'well,arm,dish,mass_mg',
            'X1,Control,D1,5.0', 'X2,Control,D2,7.0', 'X3,Control,D3,9.0',
            'X4,Treated,D4,15.0', 'X5,Treated,D5,18.0', 'X6,Treated,D6,21.0',
        ]
        raw.write_text('\n'.join(rows) + '\n', encoding='utf-8')
        design = {
            'columns': {'group': 'arm', 'unit': 'dish', 'technical': None, 'value': 'mass_mg'},
            'groups': ['Control', 'Treated'],
            'paired': False,
            'error_bar': 'SEM',
            'scale': 'linear',
            'y_label': 'Tumor Mass (mg)',
            'unit_name': 'dishes',
            'width_cm': 8.3,
        }
        dp = root / 'design.json'
        dp.write_text(json.dumps(design), encoding='utf-8')
        out = root / 'out'
        p = _run_cli(raw, dp, out)
        self.assertEqual(p.returncode, 0, p.stderr)

        pts_exp = [[5.0, 7.0, 9.0], [15.0, 18.0, 21.0]]
        centers = [7.0, 18.0]
        intervals = [
            (7.0 - 2.0 / math.sqrt(3.0), 7.0 + 2.0 / math.sqrt(3.0)),
            (18.0 - 3.0 / math.sqrt(3.0), 18.0 + 3.0 / math.sqrt(3.0)),
        ]
        _assert_harbor_svg_and_outputs(
            self, out, 8.3, [3, 3], centers, intervals, pts_exp,
            scale='linear', paired=False, error_bar='SEM', unit_name='dishes',
            has_technical=False, y_label='Tumor Mass (mg)',
        )

    def test_06_hard_overlap_stress_6_long_groups_in_8_3_cm(self):
        """Scenario 6: Hard layout stress test — 6 long group names in width_cm=8.3 must have ZERO overlaps & clipping."""
        root = self._mktemp()
        groups = [
            'Vehicle Control (PBS)',
            'LPS 10 mg/kg + Buffer',
            'LPS + Dexamethasone Low',
            'LPS + Dexamethasone High',
            'LPS + Inhibitor Compound A',
            'LPS + Inhibitor Compound B',
        ]
        rows = ['plate,treatment,mouse,well,IL6_pg_mL']
        pts_exp, centers, intervals = [], [], []
        for gi, g in enumerate(groups):
            g_pts = []
            for m in range(1, 6):
                base = 15.0 * (gi + 1) + m * 3.0
                rows.append(f'P1,{g},M{m},W1,{base - 1.0:.2f}')
                rows.append(f'P1,{g},M{m},W2,{base + 1.0:.2f}')
                g_pts.append(base)
            mu = sum(g_pts) / len(g_pts)
            sd = math.sqrt(sum((v - mu) ** 2 for v in g_pts) / (len(g_pts) - 1))
            sem = sd / math.sqrt(len(g_pts))
            pts_exp.append(g_pts)
            centers.append(mu)
            intervals.append((mu - sem, mu + sem))

        raw = root / 'raw.csv'
        raw.write_text('\n'.join(rows) + '\n', encoding='utf-8')
        design = {
            'columns': {'group': 'treatment', 'unit': 'mouse', 'technical': 'well', 'value': 'IL6_pg_mL'},
            'groups': groups,
            'paired': False,
            'error_bar': 'SEM',
            'scale': 'linear',
            'y_label': 'Serum IL-6 (pg/mL)',
            'unit_name': 'mice',
            'width_cm': 8.3,
        }
        dp = root / 'design.json'
        dp.write_text(json.dumps(design), encoding='utf-8')
        out = root / 'out'
        p = _run_cli(raw, dp, out)
        self.assertEqual(p.returncode, 0, p.stderr)

        _assert_harbor_svg_and_outputs(
            self, out, 8.3, [5] * 6, centers, intervals, pts_exp,
            scale='linear', paired=False, error_bar='SEM', unit_name='mice',
            has_technical=True, y_label='Serum IL-6 (pg/mL)',
        )

        # Also test paired log + 6 long groups + long y-label in 8.3 cm!
        rows_log = ['treatment,mouse,well,val']
        pts_l, centers_l, ivs_l = [], [], []
        for gi, g in enumerate(groups):
            g_pts = []
            for m in range(1, 5):
                lv = 1.0 + 0.45 * gi + 0.12 * m
                v = 10.0 ** lv
                rows_log.append(f'{g},M{m},W1,{v:.6g}')
                g_pts.append(v)
            lvals = [math.log10(x) for x in g_pts]
            mu = sum(lvals) / len(lvals)
            sd = math.sqrt(sum((x - mu) ** 2 for x in lvals) / (len(lvals) - 1))
            pts_l.append(g_pts)
            centers_l.append(10.0 ** mu)
            ivs_l.append((10.0 ** (mu - sd), 10.0 ** (mu + sd)))
        raw2 = root / 'raw_log6.csv'
        raw2.write_text('\n'.join(rows_log) + '\n', encoding='utf-8')
        design2 = {
            'columns': {'group': 'treatment', 'unit': 'mouse', 'technical': 'well', 'value': 'val'},
            'groups': groups,
            'paired': True,
            'error_bar': 'SD',
            'scale': 'log',
            'y_label': 'Serum IL-6 Concentration (pg/mL)',
            'unit_name': 'mice',
            'width_cm': 8.3,
        }
        dp2 = root / 'design_log6.json'
        dp2.write_text(json.dumps(design2), encoding='utf-8')
        out2 = root / 'out_log6'
        p2 = _run_cli(raw2, dp2, out2)
        self.assertEqual(p2.returncode, 0, p2.stderr)
        _assert_harbor_svg_and_outputs(
            self, out2, 8.3, [4] * 6, centers_l, ivs_l, pts_l,
            scale='log', paired=True, error_bar='SD', unit_name='mice',
            has_technical=True, y_label='Serum IL-6 Concentration (pg/mL)',
        )

    def test_07_duplicate_csv_headers_ragged_rows_and_repeated_well_across_plates(self):
        """Scenario 7: Duplicate CSV column headers & repeated well IDs across plates never cause 2D Grouper crash."""
        root = self._mktemp()
        raw = root / 'raw.csv'
        # Duplicate headers: 'plate' twice, 'note' twice, blank trailing header; same well 'A1' on plate 1 and plate 2!
        csv_text = '\n'.join([
            'plate,treatment,mouse,well,IL6_pg_mL,plate,note,note,',
            'P1,Vehicle,M1,A1,10,dup1,a,b,extra',
            'P2,Vehicle,M1,A1,20,dup2,a,b',
            '',
            'P1,Vehicle,M2,A1,30,dup1,a,b',
            'P2,Vehicle,M2,A1,40,dup2,a,b',
            'P1,Drug,M3,A1,50,dup1,a,b',
            'P2,Drug,M3,A1,70,dup2,a,b',
            'P1,Drug,M4,A1,90,dup1,a,b',
            'P2,Drug,M4,A1,110,dup2,a,b',
        ]) + '\n'
        raw.write_text(csv_text, encoding='utf-8-sig')
        design = {
            'columns': {'group': 'treatment', 'unit': 'mouse', 'technical': 'well', 'value': 'IL6_pg_mL'},
            'groups': ['Vehicle', 'Drug'],
            'paired': False,
            'error_bar': 'SD',
            'scale': 'linear',
            'y_label': 'IL-6 (pg/mL)',
            'unit_name': 'mice',
            'width_cm': 8.3,
        }
        dp = root / 'design.json'
        dp.write_text(json.dumps(design), encoding='utf-8')
        out = root / 'out'
        p = _run_cli(raw, dp, out)
        self.assertEqual(p.returncode, 0, p.stderr)

        # Vehicle: M1=15, M2=35 -> mean=25, sd=sqrt(200)
        # Drug: M3=60, M4=100 -> mean=80, sd=sqrt(800)
        sd_v = math.sqrt(200.0)
        sd_d = math.sqrt(800.0)
        _assert_harbor_svg_and_outputs(
            self, out, 8.3, [2, 2], [25.0, 80.0],
            [(25.0 - sd_v, 25.0 + sd_v), (80.0 - sd_d, 80.0 + sd_d)],
            [[15.0, 35.0], [60.0, 100.0]],
            scale='linear', paired=False, error_bar='SD', unit_name='mice',
            has_technical=True, y_label='IL-6 (pg/mL)',
        )

    def test_08_nonempty_outdir_zero_variance_small_n_and_stdlib_schema(self):
        """Scenario 8: Preserve preexisting files in out_dir, handle n=1 & sd=0, and verify stdlib JSON-Schema fallback."""
        root = self._mktemp()
        raw = root / 'raw.csv'
        raw.write_text('\n'.join([
            'grp,unit,val',
            'Const,U1,50', 'Const,U2,50', 'Const,U3,50',
            'Single,U4,75',
        ]) + '\n', encoding='utf-8')
        design = {
            'columns': {'group': 'grp', 'unit': 'unit', 'technical': None, 'value': 'val'},
            'groups': ['Const', 'Single'],
            'paired': False,
            'error_bar': 'SEM',
            'scale': 'linear',
            'y_label': 'Signal (a.u.)',
            'unit_name': 'samples',
            'width_cm': 8.3,
        }
        dp = root / 'design.json'
        dp.write_text(json.dumps(design), encoding='utf-8')
        out = root / 'occupied'
        out.mkdir()
        sentinel = out / 'keep_me.txt'
        sentinel.write_text('untouched', encoding='utf-8')
        p = _run_cli(raw, dp, out)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(sentinel.read_text(encoding='utf-8'), 'untouched')
        _assert_harbor_svg_and_outputs(
            self, out, 8.3, [3, 1], [50.0, 75.0], [(50.0, 50.0), None],
            [[50.0, 50.0, 50.0], [75.0]],
            scale='linear', paired=False, error_bar='SEM', unit_name='samples',
            has_technical=False, y_label='Signal (a.u.)',
        )

        # Pure-stdlib JSON-Schema validation (no jsonschema package required)
        schema = {
            'type': 'object',
            'required': ['id', 'score'],
            'additionalProperties': False,
            'properties': {
                'id': {'type': 'string', 'minLength': 2},
                'score': {'type': 'number', 'minimum': 0, 'maximum': 100},
            },
        }
        self.assertEqual(validate_schema({'id': 's04', 'score': 100}, schema, force_stdlib=True), [])
        self.assertTrue(validate_schema({'id': 'x', 'score': 100}, schema, force_stdlib=True))
        self.assertTrue(validate_schema({'id': 's04', 'score': True}, schema, force_stdlib=True))

    def test_09_legacy_s04_v1_adapter_and_runtime_compatibility(self):
        """Scenario 9: Backward compatibility for explicit s04/v1, hash-bound s04-adapter/v1, and s04-runtime/v1."""
        root = self._mktemp()
        d = {
            'interface': 's04/v1',
            'columns': {'group': ['condition'], 'sample': ['bio'], 'technical': ['tech'], 'pair': [], 'value': 'value'},
            'groups': [{'id': 'A', 'values': ['A'], 'label': 'Cond A'}, {'id': 'B', 'values': ['B'], 'label': 'Cond B'}],
            'pairing': {'enabled': False, 'blocks': []},
            'scale': 'linear', 'technical_aggregate': 'mean', 'error': {'type': 'SD'},
            'invalid': {'measurement': 'exclude_row', 'identity': 'reject'},
            'measure': 'Signal', 'unit': 'a.u.', 'title': 'Legacy Check',
        }
        dp = root / 'design.json'
        original = {'protocol': d}
        dp.write_text(json.dumps(original), encoding='utf-8')
        adapter = {
            'interface': 's04-adapter/v1', 'source_sha256': sha(dp), 'normalized': d,
            'mappings': [{'target': k, 'sources': ['/protocol/' + k], 'interpretation': 'Direct'} for k in d],
            'rationale': 'Legacy adapter check.',
        }
        ap = Path(str(dp) + '.adapter.json')
        ap.write_text(json.dumps(adapter), encoding='utf-8')
        loaded, ev = read_design(dp)
        self.assertEqual(loaded['measure'], 'Signal')
        self.assertEqual(ev['schema_mode'], 's04-adapter/v1')

        raw = root / 'raw.csv'
        raw.write_text('condition,bio,tech,value\nA,a1,1,2\nA,a2,1,4\nB,b1,1,6\nB,b2,1,8\n', encoding='utf-8')
        case = root / 'case.json'
        task = root / 'task.md'
        case.write_text(json.dumps({'case_key': 'c1', 'contract': {'files': ['figure.svg']}}), encoding='utf-8')
        task.write_text('Legacy runtime contract check.', encoding='utf-8')
        rt_cfg = {
            'interface': 's04-runtime/v1', 'case': 'case.json', 'task': 'task.md',
            'inputs': ['case.json', 'task.md', 'raw.csv', 'design.json'], 'resources': [],
            'case_id_pointer': '/case_key', 'output_contract_pointer': '/contract',
            'result_schema': {'type': 'object', 'required': ['case_id', 'status']},
            'schema_explanation': 'Check',
            'status_map': {'completed': 'done', 'partial': 'p', 'blocked': 'b', 'failed': 'f'},
            'result_template': {'case_id': {'$report': '/case_id'}, 'status': {'$report': '/runtime_status'}},
        }
        Path(str(dp) + '.runtime.json').write_text(json.dumps(rt_cfg), encoding='utf-8')
        rt = read_runtime(dp, raw)
        proj = project_result({'case_id': rt['case_id'], 'case_status': 'completed'}, rt)
        self.assertEqual(proj, {'case_id': 'c1', 'status': 'done'})

    def test_10_horizontal_multiline_wrap_4_medium_groups(self):
        """Scenario 10: 4 medium multi-word group labels wrap cleanly onto 2 horizontal lines with zero SVG overlap."""
        root = self._mktemp()
        groups = ['Vehicle Control', 'LPS Low Dose', 'LPS High Dose', 'LPS + Dex 10 mg']
        rows = ['group,mouse,val']
        pts_exp, centers, intervals = [], [], []
        for gi, g in enumerate(groups):
            vals = [10.0 * (gi + 1) + k * 2.0 for k in range(4)]
            for k, v in enumerate(vals, 1):
                rows.append(f'{g},M{gi}_{k},{v}')
            mu = sum(vals) / 4.0
            sd = math.sqrt(sum((x - mu) ** 2 for x in vals) / 3.0)
            sem = sd / 2.0
            pts_exp.append(vals)
            centers.append(mu)
            intervals.append((mu - sem, mu + sem))
        raw = root / 'raw.csv'
        raw.write_text('\n'.join(rows) + '\n', encoding='utf-8')
        design = {
            'columns': {'group': 'group', 'unit': 'mouse', 'technical': None, 'value': 'val'},
            'groups': groups,
            'paired': False,
            'error_bar': 'SEM',
            'scale': 'linear',
            'y_label': 'Response (pg/mL)',
            'unit_name': 'mice',
            'width_cm': 8.3,
        }
        dp = root / 'design.json'
        dp.write_text(json.dumps(design), encoding='utf-8')
        out = root / 'out'
        p = _run_cli(raw, dp, out)
        self.assertEqual(p.returncode, 0, p.stderr)
        _assert_harbor_svg_and_outputs(
            self, out, 8.3, [4, 4, 4, 4], centers, intervals, pts_exp,
            scale='linear', paired=False, error_bar='SEM', unit_name='mice',
            has_technical=False, y_label='Response (pg/mL)',
        )


if __name__ == '__main__':
    unittest.main()
