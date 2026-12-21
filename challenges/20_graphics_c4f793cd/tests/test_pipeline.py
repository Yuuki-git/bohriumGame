import sys
sys.dont_write_bytecode = True

import csv
import json
import math
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRATCH = Path(os.environ.get('S04_TEST_SCRATCH', str(ROOT.parent.parent / '_scratch' / 'c4f793cd')))
sys.path.insert(0, str(ROOT))
os.environ.setdefault('MPLCONFIGDIR', str(SCRATCH / 'mpl-cache'))
from stat_core import analyze, caption, read_design


class PipelineTests(unittest.TestCase):
    def fixture(self, paired=False, scale='linear', error='SD'):
        SCRATCH.mkdir(parents=True, exist_ok=True)
        td = tempfile.TemporaryDirectory(dir=SCRATCH)
        self.addCleanup(td.cleanup)
        root = Path(td.name)
        design = {
            'interface': 's04/v1',
            'columns': {'group': ['condition'], 'sample': ['bio'], 'technical': ['tech'],
                        'pair': ['pair'] if paired else [], 'value': 'value'},
            'groups': [{'id': 'A', 'values': ['A'], 'label': 'Condition A'},
                       {'id': 'B', 'values': ['B'], 'label': 'Condition B'}],
            'pairing': {'enabled': paired, 'blocks': [['A', 'B']] if paired else []},
            'scale': scale, 'technical_aggregate': 'mean',
            'error': {'type': error},
            'invalid': {'measurement': 'exclude_row', 'identity': 'reject'},
            'measure': 'Signal', 'unit': 'a.u.', 'title': 'Signal by condition'}
        dpath = root / 'design.json'; dpath.write_text(json.dumps(design), encoding='utf-8')
        return root, design, dpath

    def write_rows(self, root, rows, paired=False):
        path = root / 'raw.csv'
        headers = ['condition', 'bio', 'tech'] + (['pair'] if paired else []) + ['value']
        with path.open('w', encoding='utf-8', newline='') as f:
            w = csv.DictWriter(f, fieldnames=headers); w.writeheader(); w.writerows(rows)
        return path

    def test_different_technical_counts_count_independent_samples(self):
        root, d, dp = self.fixture()
        rows = [{'condition':'A','bio':'a1','tech':str(i),'value':str(v)} for i,v in enumerate([1,3,5])]
        rows += [{'condition':'A','bio':'a2','tech':'1','value':'7'}]
        rows += [{'condition':'B','bio':'b1','tech':str(i),'value':str(v)} for i,v in enumerate([2,4])]
        pool = analyze(self.write_rows(root, rows), d)
        a, b = pool['groups']
        self.assertEqual((a['n'], b['n']), (2, 1))
        self.assertAlmostEqual(a['center'], 5.0)
        self.assertAlmostEqual(a['sd_analysis'], math.sqrt(8))
        self.assertIsNone(b['error_analysis'])
        self.assertEqual(pool['independent_units'], 3)

    def test_incomplete_pair_drops_both_conditions(self):
        root, d, dp = self.fixture(paired=True)
        rows = []
        for g in ['A','B']:
            rows += [{'condition':g,'bio':g+'1','tech':'1','pair':'p1','value':'2'}]
        rows += [{'condition':'A','bio':'A2','tech':'1','pair':'p2','value':'20'}]
        pool = analyze(self.write_rows(root, rows, True), d)
        self.assertEqual([g['n'] for g in pool['groups']], [1,1])
        self.assertEqual(len(pool['dropped_pairs']), 1)
        self.assertEqual(pool['dropped_pairs'][0]['missing_groups'], ['B'])

    def test_log_technical_aggregation_before_log_is_geometric(self):
        root, d, dp = self.fixture(scale='log10')
        rows = [{'condition':'A','bio':'a1','tech':'1','value':'1'},
                {'condition':'A','bio':'a1','tech':'2','value':'100'},
                {'condition':'B','bio':'b1','tech':'1','value':'10'}]
        pool = analyze(self.write_rows(root, rows), d)
        self.assertAlmostEqual(pool['groups'][0]['samples'][0]['value_display'], 10)
        self.assertAlmostEqual(pool['groups'][0]['center'], 10)
        cap = caption(pool)
        self.assertIn('first transformed with log10', cap)
        self.assertIn('geometric mean', cap)

    def test_sem_matches_sample_sd_and_caption(self):
        root, d, dp = self.fixture(error='SEM')
        rows = [{'condition':'A','bio':'a1','tech':'1','value':'1'},
                {'condition':'A','bio':'a2','tech':'1','value':'3'},
                {'condition':'B','bio':'b1','tech':'1','value':'5'}]
        pool = analyze(self.write_rows(root, rows), d)
        g = pool['groups'][0]
        self.assertAlmostEqual(g['sd_analysis'], math.sqrt(2))
        self.assertAlmostEqual(g['error_analysis'], 1)
        self.assertIn(pool['error_definition'], caption(pool))
        self.assertIn('n = 2', caption(pool))

    def test_unit_caption_and_svg_png_share_pool(self):
        root, d, dp = self.fixture(error='none')
        rows = [{'condition':'A','bio':'a1','tech':'1','value':'1'},
                {'condition':'B','bio':'b1','tech':'1','value':'4'}]
        raw = self.write_rows(root, rows)
        out = root / 'result'
        p = subprocess.run([sys.executable, '-u', '-B', str(ROOT/'make_plot.py'), str(raw), str(dp), str(out)],
                           env={**os.environ, 'PYTHONDONTWRITEBYTECODE':'1'}, capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        pool = json.loads((out/'numerical_pool.json').read_text(encoding='utf-8'))
        cap = (out/'caption.txt').read_text(encoding='utf-8')
        svg = (out/'figure.svg').read_text(encoding='utf-8')
        self.assertIn('a.u.', cap); self.assertIn('n = 1', cap)
        self.assertIn('Condition A', svg); self.assertIn('n=1', svg)
        self.assertTrue((out/'figure.png').read_bytes().startswith(b'\x89PNG'))
        self.assertEqual(pool['independent_units'], 2)
        self.assertIn('error_definition', pool)
        self.assertEqual(pool['plot_geometry']['points'][0]['y'], pool['groups'][0]['samples'][0]['value_display'])
        from PIL import Image
        with Image.open(out/'figure.png') as im:
            self.assertTrue(all(abs(x-600)<.1 for x in im.info['dpi']))

    def test_invalid_log_is_excluded_and_recorded(self):
        root, d, dp = self.fixture(scale='log10')
        rows = [{'condition':'A','bio':'a1','tech':'1','value':'0'},
                {'condition':'A','bio':'a1','tech':'2','value':'4'},
                {'condition':'B','bio':'b1','tech':'1','value':'-1'}]
        pool = analyze(self.write_rows(root, rows), d)
        self.assertEqual(pool['excluded_rows'][0]['reason'], 'invalid_measurement')
        self.assertEqual(pool['groups'][0]['n'], 1)
        self.assertEqual(pool['empty_units'][0]['group'], 'B')

    def test_existing_nonempty_output_dir_preserves_unrelated_files(self):
        root, d, dp = self.fixture()
        raw = self.write_rows(root, [
            {'condition':'A','bio':'a1','tech':'1','value':'1'},
            {'condition':'A','bio':'a2','tech':'1','value':'3'},
            {'condition':'B','bio':'b1','tech':'1','value':'2'},
            {'condition':'B','bio':'b2','tech':'1','value':'4'},
        ])
        out = root / 'occupied'; out.mkdir()
        sentinel = out / 'keep.txt'; sentinel.write_text('keep', encoding='utf-8')
        (out / 'result.json').write_text('{"status": "stale"}\n', encoding='utf-8')
        p = subprocess.run([sys.executable, '-u', '-B', str(ROOT/'make_plot.py'), str(raw), str(dp), str(out)],
                           env={**os.environ, 'PYTHONDONTWRITEBYTECODE':'1'}, capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(sentinel.read_text(encoding='utf-8'), 'keep')
        res = json.loads((out / 'result.json').read_text(encoding='utf-8'))
        self.assertEqual(res['status'], 'completed')
        self.assertEqual(res['case_status'], 'completed')
        self.assertEqual(res['parse_status'], 'ok')
        for fname in ('figure.svg', 'figure.png', 'caption.txt', 'result.json'):
            self.assertTrue((out / fname).is_file())
    def test_log_error_endpoints_match_formula_and_plot(self):
        root, d, dp = self.fixture(scale='log10', error='SD')
        raw = self.write_rows(root, [{'condition':'A','bio':b,'tech':'1','value':v}
                                    for b,v in [('a1','1'),('a2','100')]])
        pool = analyze(raw, d); g = pool['groups'][0]
        self.assertAlmostEqual(g['center'], 10)
        self.assertAlmostEqual(g['lower'], 10**(1-math.sqrt(2)))
        self.assertAlmostEqual(g['upper'], 10**(1+math.sqrt(2)))
        self.assertIn(f"endpoints = [{g['lower']:.12g}, {g['upper']:.12g}]", caption(pool))
        import matplotlib
        matplotlib.use('Agg')
        import matplotlib.pyplot as plt
        from make_plot import render
        fig = render(pool, plt)
        self.addCleanup(lambda: plt.close(fig))
        self.assertAlmostEqual(pool['plot_geometry']['intervals'][0]['lower'], g['lower'])
        self.assertAlmostEqual(pool['plot_geometry']['intervals'][0]['upper'], g['upper'])
        self.assertEqual(len(pool['plot_geometry']['points']), 2)

    def test_ci_t_and_normal_explicit(self):
        root, d, dp = self.fixture()
        raw = self.write_rows(root, [{'condition':'A','bio':str(i),'tech':'1','value':v}
                                    for i,v in enumerate(['1','3','5'])])
        from scipy.stats import t
        import statistics
        for method, q in [('t', float(t.ppf(.975, 2))),
                          ('normal', statistics.NormalDist().inv_cdf(.975))]:
            d['error'] = {'type':'CI','method':method,'level':.95}
            g = analyze(raw,d)['groups'][0]
            self.assertAlmostEqual(g['center'], 3)
            self.assertAlmostEqual(g['error_analysis'], q*2/math.sqrt(3))
            self.assertEqual(g['multiplier'], q)

    def test_nonfinite_reject_duplicate_and_undeclared_group(self):
        root, d, dp = self.fixture()
        rows = [{'condition':'A','bio':'a','tech':str(i),'value':v} for i,v in enumerate(['NaN','inf','bad','','-3','0'])]
        raw = self.write_rows(root, rows)
        pool = analyze(raw,d)
        self.assertEqual(len(pool['excluded_rows']),4)
        self.assertEqual(pool['groups'][0]['center'],-1.5)
        d['invalid']['measurement']='reject'
        with self.assertRaises(ValueError): analyze(raw,d)
        d['invalid']['measurement']='exclude_row'
        raw = self.write_rows(root,[{'condition':'A','bio':'a','tech':'1','value':'1'}]*2)
        with self.assertRaises(ValueError): analyze(raw,d)
        raw = self.write_rows(root,[{'condition':'C','bio':'a','tech':'1','value':'1'}])
        with self.assertRaises(ValueError): analyze(raw,d)

    def test_all_invalid_pair_condition(self):
        root, d, dp = self.fixture(paired=True)
        rows = [{'condition':g,'bio':g+'1','tech':'1','pair':'complete','value':'3'} for g in ['A','B']]
        rows += [{'condition':'A','bio':'a2','tech':'1','pair':'bad','value':'8'},
                 {'condition':'B','bio':'b2','tech':'1','pair':'bad','value':'NaN'}]
        pool=analyze(self.write_rows(root,rows,True),d)
        self.assertEqual([g['n'] for g in pool['groups']],[1,1])
        self.assertEqual(pool['dropped_pairs'][0]['missing_groups'], ['B'])
        self.assertEqual(pool['included_measurement_rows'],2)

    def test_explicit_design_adapter_hash_and_mappings(self):
        from stat_core import sha
        root, d, dp = self.fixture()
        original = {'protocol': d, 'retained_unknown': {'anything':42}}
        dp.write_text(json.dumps(original),encoding='utf-8')
        adapter = {'interface':'s04-adapter/v1','source_sha256':sha(dp),'normalized':d,
                   'mappings':[{'target':k,'sources':['/protocol/'+k],'interpretation':'Direct source field.'}
                               for k in d], 'rationale':'Direct explicit translation of synthetic source design.'}
        ap=Path(str(dp)+'.adapter.json'); ap.write_text(json.dumps(adapter),encoding='utf-8')
        actual,evidence=read_design(dp)
        self.assertEqual(actual,d); self.assertEqual(evidence['original_design'],original)
        adapter['source_sha256']='0'*64; ap.write_text(json.dumps(adapter),encoding='utf-8')
        with self.assertRaises(ValueError): read_design(dp)

    def test_runtime_contract_projection_and_inventory(self):
        from runtime_contract import read_runtime, project_result
        root,d,dp=self.fixture()
        raw=self.write_rows(root,[{'condition':'A','bio':'a','tech':'1','value':'2'}])
        case=root/'case.json'; task=root/'task.md'
        contract={'result_type':'synthetic-only','files':['figure.svg','figure.png','caption.txt','result.json']}
        case.write_text(json.dumps({'case_key':'synthetic-case','contract':contract}),encoding='utf-8')
        task.write_text('Synthetic contract projection test, not official.',encoding='utf-8')
        a={'interface':'s04-runtime/v1','case':'case.json','task':'task.md',
           'inputs':['case.json','task.md','raw.csv','design.json'],'resources':[],
           'case_id_pointer':'/case_key','output_contract_pointer':'/contract',
           'result_schema':{'type':'object','required':['case_id','status','output_contract'],
                            'properties':{'case_id':{'const':'synthetic-case'},'status':{'enum':['done','incomplete']}}},
           'schema_explanation':'Synthetic test contract only.',
           'status_map':{'completed':'done','partial':'incomplete','blocked':'incomplete','failed':'incomplete'},
           'result_template':{'case_id':{'$report':'/case_id'},'status':{'$report':'/runtime_status'},
                              'output_contract':{'$report':'/output_contract'}}}
        ap=Path(str(dp)+'.runtime.json'); ap.write_text(json.dumps(a),encoding='utf-8')
        rt=read_runtime(dp,raw)
        mapped=project_result({'case_id':rt['case_id'],'case_status':'completed','output_contract':rt['output_contract']},rt)
        self.assertEqual(mapped,{'case_id':'synthetic-case','status':'done','output_contract':contract})
        extra=root/'unlisted.txt'; extra.write_text('must be inventoried')
        with self.assertRaises(ValueError): read_runtime(dp,raw)

    def test_zero_remaining_fails_without_fabricating(self):
        root,d,dp=self.fixture()
        raw=self.write_rows(root,[{'condition':'A','bio':'a','tech':'1','value':'NaN'}])
        with self.assertRaises(ValueError): analyze(raw,d)

    def test_stdlib_jsonschema_validator_constraints(self):
        from runtime_contract import validate_schema
        schema = {
            'type': 'object',
            'required': ['id', 'score', 'tags'],
            'additionalProperties': False,
            'properties': {
                'id': {'type': 'string', 'minLength': 2},
                'score': {'type': 'number', 'minimum': 0, 'maximum': 100},
                'status': {'enum': ['ok', 'fail']},
                'tags': {'type': 'array', 'minItems': 1, 'items': {'type': 'string'}},
            },
        }
        self.assertEqual(validate_schema({'id': 'c1', 'score': 95.5, 'status': 'ok', 'tags': ['s04']}, schema, force_stdlib=True), [])
        self.assertTrue(validate_schema({'id': 'x', 'score': 95, 'tags': ['a']}, schema, force_stdlib=True))
        self.assertTrue(validate_schema({'id': 'c1', 'score': True, 'tags': ['a']}, schema, force_stdlib=True))
        self.assertTrue(validate_schema({'id': 'c1', 'score': 101, 'tags': ['a']}, schema, force_stdlib=True))
        self.assertTrue(validate_schema({'id': 'c1', 'score': 50, 'tags': []}, schema, force_stdlib=True))
        self.assertTrue(validate_schema({'id': 'c1', 'score': 50, 'tags': ['a'], 'extra': 1}, schema, force_stdlib=True))

    def test_plain_organizer_design_linear_unpaired_and_unknown_keys(self):
        SCRATCH.mkdir(parents=True, exist_ok=True)
        td = tempfile.TemporaryDirectory(dir=SCRATCH)
        self.addCleanup(td.cleanup)
        root = Path(td.name)
        raw = root / 'raw.csv'
        rows = [
            # Control: 3 biological subjects, 3 technical replicates each -> bio means: 10, 20, 30 (mean=20, sd=10)
            {'arm': 'Control', 'mouse_id': 'M1', 'well': '1', 'viability': '9'},
            {'arm': 'Control', 'mouse_id': 'M1', 'well': '2', 'viability': '10'},
            {'arm': 'Control', 'mouse_id': 'M1', 'well': '3', 'viability': '11'},
            {'arm': 'Control', 'mouse_id': 'M2', 'well': '1', 'viability': '18'},
            {'arm': 'Control', 'mouse_id': 'M2', 'well': '2', 'viability': '20'},
            {'arm': 'Control', 'mouse_id': 'M2', 'well': '3', 'viability': '22'},
            {'arm': 'Control', 'mouse_id': 'M3', 'well': '1', 'viability': '30'},
            {'arm': 'Control', 'mouse_id': 'M3', 'well': '2', 'viability': '30'},
            # Drug: 3 biological subjects -> bio means: 50, 60, 70 (mean=60, sd=10)
            {'arm': 'Drug', 'mouse_id': 'M4', 'well': '1', 'viability': '48'},
            {'arm': 'Drug', 'mouse_id': 'M4', 'well': '2', 'viability': '52'},
            {'arm': 'Drug', 'mouse_id': 'M5', 'well': '1', 'viability': '60'},
            {'arm': 'Drug', 'mouse_id': 'M6', 'well': '1', 'viability': '65'},
            {'arm': 'Drug', 'mouse_id': 'M6', 'well': '2', 'viability': '75'},
        ]
        with raw.open('w', encoding='utf-8', newline='') as f:
            w = csv.DictWriter(f, fieldnames=['arm', 'mouse_id', 'well', 'viability'])
            w.writeheader(); w.writerows(rows)

        # Plain real organizer design.json (no interface s04/v1, no .adapter.json, no .runtime.json)
        dp = root / 'design.json'
        dp.write_text(json.dumps({
            'group_col': 'arm',
            'bio_rep_col': 'mouse_id',
            'replicate_col': 'well',
            'measurement_col': 'viability',
            'groups': ['Control', 'Drug'],
            'paired': False,
            'transform': 'linear',
            'error_bar': 'ci95',
            'y_label': 'Cell Viability',
            'unit': '%',
            'title': 'Linear Unpaired Viability Assay',
            'study_protocol': 'PROTO-2026-01',
            'lab_id': 'BIO-09',
        }), encoding='utf-8')

        out = root / 'out_nonempty'
        out.mkdir()
        keep = out / 'notes.txt'
        keep.write_text('preserve-me', encoding='utf-8')

        proc = subprocess.run(
            [sys.executable, '-u', '-B', str(ROOT / 'make_plot.py'), str(raw), str(dp), str(out)],
            env={**os.environ, 'PYTHONDONTWRITEBYTECODE': '1'}, capture_output=True, text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(keep.read_text(encoding='utf-8'), 'preserve-me')
        res = json.loads((out / 'result.json').read_text(encoding='utf-8'))
        pool = json.loads((out / 'numerical_pool.json').read_text(encoding='utf-8'))
        cap = (out / 'caption.txt').read_text(encoding='utf-8')
        self.assertEqual(res['status'], 'completed')
        self.assertEqual(res['case_status'], 'completed')
        self.assertEqual(res['parse_status'], 'ok')
        self.assertEqual(res['diagnostics']['schema_mode'], 'organizer_auto')
        self.assertIn('/study_protocol', res['diagnostics']['ignored_keys'])
        self.assertIn('/lab_id', res['diagnostics']['ignored_keys'])
        self.assertEqual([g['n'] for g in pool['groups']], [3, 3])
        self.assertAlmostEqual(pool['groups'][0]['center'], 20.0)
        self.assertAlmostEqual(pool['groups'][1]['center'], 60.0)
        self.assertEqual(pool['independent_units'], 6)
        self.assertIn('n = 3', cap)
        self.assertIn('95% two-sided CI', cap)
        svg = (out / 'figure.svg').read_text(encoding='utf-8')
        self.assertIn('<text', svg)
        from PIL import Image
        with Image.open(out / 'figure.png') as im:
            self.assertTrue(all(abs(x - 600) < 0.1 for x in im.info['dpi']))

    def test_plain_organizer_design_log10_paired_incomplete_subject_and_iqr(self):
        SCRATCH.mkdir(parents=True, exist_ok=True)
        td = tempfile.TemporaryDirectory(dir=SCRATCH)
        self.addCleanup(td.cleanup)
        root = Path(td.name)
        raw = root / 'raw.csv'
        rows = [
            # Complete subjects S1, S2, S3 with 2 tech reps each
            # S1 Pre: log10(1)=0, log10(100)=2 -> mean=1 (geo=10); Post: 100, 100 -> log10=2 (geo=100)
            {'grp': 'Pre', 'subj': 'S1', 'rep': '1', 'expr': '1'},
            {'grp': 'Pre', 'subj': 'S1', 'rep': '2', 'expr': '100'},
            {'grp': 'Post', 'subj': 'S1', 'rep': '1', 'expr': '100'},
            {'grp': 'Post', 'subj': 'S1', 'rep': '2', 'expr': '100'},
            # S2 Pre: 10, 1000 -> log10=2 (geo=100); Post: 1000, 1000 -> log10=3 (geo=1000)
            {'grp': 'Pre', 'subj': 'S2', 'rep': '1', 'expr': '10'},
            {'grp': 'Pre', 'subj': 'S2', 'rep': '2', 'expr': '1000'},
            {'grp': 'Post', 'subj': 'S2', 'rep': '1', 'expr': '1000'},
            {'grp': 'Post', 'subj': 'S2', 'rep': '2', 'expr': '1000'},
            # S3 Pre: 1000, 1000 -> log10=3 (geo=1000); Post: 10000, 10000 -> log10=4 (geo=10000)
            {'grp': 'Pre', 'subj': 'S3', 'rep': '1', 'expr': '1000'},
            {'grp': 'Pre', 'subj': 'S3', 'rep': '2', 'expr': '1000'},
            {'grp': 'Post', 'subj': 'S3', 'rep': '1', 'expr': '10000'},
            {'grp': 'Post', 'subj': 'S3', 'rep': '2', 'expr': '10000'},
            # Incomplete subject S4 (missing Post) -> must be dropped from Pre too!
            {'grp': 'Pre', 'subj': 'S4', 'rep': '1', 'expr': '99999'},
            # Subject S5 has invalid nonpositive value 0 in Post -> must be dropped from BOTH Pre & Post!
            {'grp': 'Pre', 'subj': 'S5', 'rep': '1', 'expr': '500'},
            {'grp': 'Post', 'subj': 'S5', 'rep': '1', 'expr': '0'},
        ]
        with raw.open('w', encoding='utf-8', newline='') as f:
            w = csv.DictWriter(f, fieldnames=['grp', 'subj', 'rep', 'expr'])
            w.writeheader(); w.writerows(rows)

        dp = root / 'design.json'
        dp.write_text(json.dumps({
            'group': 'grp',
            'subject_col': 'subj',
            'tech_rep_col': 'rep',
            'y_col': 'expr',
            'groups': ['Pre', 'Post'],
            'paired': True,
            'scale': 'log',
            'error_type': 'sd',
            'measure': 'mRNA Expression',
            'unit': 'TPM',
            'title': 'Paired Log10 Expression',
            'batch_note': 'unknown organizer key',
        }), encoding='utf-8')

        out = root / 'out_paired'
        out.mkdir()
        (out / 'preexisting.log').write_text('ok', encoding='utf-8')

        proc = subprocess.run(
            [sys.executable, '-u', '-B', str(ROOT / 'make_plot.py'), str(raw), str(dp), str(out)],
            env={**os.environ, 'PYTHONDONTWRITEBYTECODE': '1'}, capture_output=True, text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        res = json.loads((out / 'result.json').read_text(encoding='utf-8'))
        pool = json.loads((out / 'numerical_pool.json').read_text(encoding='utf-8'))
        cap = (out / 'caption.txt').read_text(encoding='utf-8')
        self.assertEqual(res['status'], 'completed')
        self.assertEqual(res['case_status'], 'completed')
        self.assertEqual(res['parse_status'], 'ok')
        self.assertEqual([g['n'] for g in pool['groups']], [3, 3])
        self.assertEqual(len(pool['dropped_pairs']), 2)
        # Pre log10 values: [1, 2, 3] -> mean=2 (geo=100), sd=1 -> [10, 1000]
        # Post log10 values: [2, 3, 4] -> mean=3 (geo=1000), sd=1 -> [100, 10000]
        self.assertAlmostEqual(pool['groups'][0]['center'], 100.0)
        self.assertAlmostEqual(pool['groups'][0]['lower'], 10.0)
        self.assertAlmostEqual(pool['groups'][0]['upper'], 1000.0)
        self.assertAlmostEqual(pool['groups'][1]['center'], 1000.0)
        self.assertAlmostEqual(pool['groups'][1]['lower'], 100.0)
        self.assertAlmostEqual(pool['groups'][1]['upper'], 10000.0)
        self.assertEqual(len(pool['plot_geometry']['segments']), 3)
        self.assertIn('geometric mean', cap)
        self.assertIn('2 incomplete pairs', cap)

        # Also test IQR error bar on plain organizer design.json
        dp_iqr = root / 'design_iqr.json'
        dp_iqr.write_text(json.dumps({
            'group_col': 'grp',
            'subject_col': 'subj',
            'tech_rep_col': 'rep',
            'value_col': 'expr',
            'groups': ['Pre', 'Post'],
            'paired': True,
            'scale': 'log10',
            'error_bar': 'iqr',
            'measure': 'mRNA Expression',
            'unit': 'TPM',
        }), encoding='utf-8')
        out_iqr = root / 'out_iqr'
        proc2 = subprocess.run(
            [sys.executable, '-u', '-B', str(ROOT / 'make_plot.py'), str(raw), str(dp_iqr), str(out_iqr)],
            env={**os.environ, 'PYTHONDONTWRITEBYTECODE': '1'}, capture_output=True, text=True,
        )
        self.assertEqual(proc2.returncode, 0, proc2.stderr)
        pool_iqr = json.loads((out_iqr / 'numerical_pool.json').read_text(encoding='utf-8'))
        # Pre log10 values [1, 2, 3] -> Q25=1.5 (10^1.5), Q75=2.5 (10^2.5)
        self.assertAlmostEqual(pool_iqr['groups'][0]['lower'], 10 ** 1.5)
        self.assertAlmostEqual(pool_iqr['groups'][0]['upper'], 10 ** 2.5)
        self.assertIn('[10^Q25, 10^Q75]', (out_iqr / 'caption.txt').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
