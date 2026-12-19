import csv
import json
import math
import os
from pathlib import Path
import sys
import tempfile
import unittest

from PIL import Image, ImageDraw

PKG = Path(__file__).resolve().parents[1]
ROOT = PKG.parents[1]
sys.path.insert(0, str(PKG))
import digitize


def base_meta(y_type='linear'):
    yaxis = {'type':y_type,'label':'Signal'}
    if y_type == 'linear':
        yaxis['ticks'] = [{'pixel':90,'value':0,'label':'0'},{'pixel':10,'value':8,'label':'8'}]
    elif y_type == 'log':
        yaxis['ticks'] = [{'pixel':90,'value':1,'label':'1'},{'pixel':10,'value':100,'label':'100'}]
    else:
        yaxis['height_range'] = [0,8]
        yaxis['ticks'] = [{'pixel':90,'value':0,'label':'0'},{'pixel':10,'value':8,'label':'8'}]
    return {'schema':digitize.SCHEMA,'case_id':'synthetic-pixels-only','plot':[10,10,110,90],
            'x_axis':{'type':'linear','label':'Time','ticks':[{'pixel':10,'value':0,'label':'0'},{'pixel':110,'value':10,'label':'10'}]},
            'y_axis':yaxis,'series':[{'name':'A','color':'#ff0000','type':'line','tolerance_rgb':25}],
            'provenance':{'mapping':{'plot':'synthetic ROI','x_axis':'synthetic anchors','y_axis':'synthetic anchors','series':'synthetic stroke'}}}


def image_with_line():
    im = Image.new('RGB',(121,101),'white')
    d=ImageDraw.Draw(im)
    d.line([(20,70),(40,60),(60,50),(80,40),(100,30)],fill='#ff0000',width=3)
    return im


def runtime_paths(root):
    inputs = root/'input'
    inputs.mkdir(exist_ok=True)
    return inputs/'source.png', inputs/'meta.json', root/'out'


class DigitizeTests(unittest.TestCase):
    def test_linear_y_reversed_and_pixel_uncertainty(self):
        m,xa,ya = digitize.validate_meta(base_meta(),121,101)
        rows,reports,geoms = digitize.extract(image_with_line(),m,xa,ya)
        self.assertEqual(len(rows),81)
        self.assertEqual(rows[0]['pixel'][0],20)
        self.assertAlmostEqual(rows[0]['y'],2.0,places=5)
        self.assertAlmostEqual(rows[-1]['y'],6.0,places=5)
        self.assertGreater(rows[0]['y_interval'][1],rows[0]['y'])
        self.assertEqual(len(geoms[0]),1)

    def test_linear_x_calibration(self):
        _,xa,_=digitize.validate_meta(base_meta(),121,101)
        self.assertAlmostEqual(xa.value(60),5)

    def test_log_y_calibration(self):
        _,_,ya=digitize.validate_meta(base_meta('log'),121,101)
        self.assertAlmostEqual(ya.value(50),10)
        self.assertAlmostEqual(ya.pixel(10),50)
        self.assertEqual(ya.report['pixel_direction'],'decreases_with_pixel')
        self.assertEqual(ya.report['value_domain'],'positive_values_only')
        self.assertEqual(ya.report['pixel_to_value_formula'],'10^(slope*pixel+intercept)')

    def test_height_y_calibration(self):
        _,_,ya=digitize.validate_meta(base_meta('height'),121,101)
        self.assertAlmostEqual(ya.value(50),4)

    def test_linear_calibration_residual_rejects_bad_ticks(self):
        m=base_meta()
        m['y_axis']['ticks'].append({'pixel':50,'value':4})
        m['y_axis']['ticks'][1]['pixel']=20
        with self.assertRaisesRegex(ValueError,'residual'):
            digitize.validate_meta(m,121,101)

    def test_log_requires_positive(self):
        m=base_meta('log')
        m['y_axis']['ticks'][0]['value']=0
        with self.assertRaises(ValueError):
            digitize.validate_meta(m,121,101)

    def test_unknown_schema_is_not_silently_assumed(self):
        m=base_meta()
        m['schema']='official'
        with self.assertRaisesRegex(ValueError,'Unknown meta layout'):
            digitize.validate_meta(m,121,101)

    def test_two_series_keep_identity(self):
        m=base_meta()
        m['series'].append({'name':'B','color':'#0000ff','type':'line','tolerance_rgb':25})
        im=image_with_line()
        ImageDraw.Draw(im).line([(20,25),(100,65)],fill='#0000ff',width=3)
        _,reports,geoms=digitize.extract(im,m,*digitize.validate_meta(m,121,101)[1:])
        self.assertEqual([r['name'] for r in reports],['A','B'])
        self.assertEqual([len(g) for g in geoms],[2,1])
        self.assertTrue(any('gaps' in x for x in reports[0]['issues']))

    def test_unique_color_candidate_survives_ineligible_nearer_series(self):
        m=base_meta()
        m['series']=[{'name':'qualified-red','color':'#640000','type':'line','tolerance_rgb':10},
                     {'name':'ineligible-nearer','color':'#690000','type':'line','tolerance_rgb':1}]
        im=Image.new('RGB',(121,101),'white')
        # RGB (100,0,0) qualifies only for series A and is nearer to A.
        ImageDraw.Draw(im).line([(20,40),(100,40)],fill=(100,0,0),width=3)
        _,reports,geoms=digitize.extract(im,m,*digitize.validate_meta(m,121,101)[1:])
        self.assertEqual(reports[0]['rows'],81)
        self.assertEqual(reports[1]['rows'],0)
        self.assertEqual(len(geoms[0]),1)
        self.assertTrue(any('No uniquely recoverable data' in issue for issue in reports[1]['issues']))

    def test_gap_is_not_interpolated(self):
        im=Image.new('RGB',(121,101),'white')
        d=ImageDraw.Draw(im)
        d.line([(20,40),(45,40)],fill='#ff0000',width=3)
        d.line([(65,40),(90,40)],fill='#ff0000',width=3)
        m=base_meta()
        _,reports,geoms=digitize.extract(im,m,*digitize.validate_meta(m,121,101)[1:])
        self.assertEqual(len(geoms[0]),2)
        self.assertTrue(any('gaps' in x for x in reports[0]['issues']))

    def test_color_overlap_is_unresolved(self):
        m=base_meta()
        m['series']=[{'name':'red','color':'#ff0000','type':'line','tolerance_rgb':30},
                     {'name':'near-red','color':'#ff0500','type':'line','tolerance_rgb':30}]
        _,reports,_=digitize.extract(image_with_line(),m,*digitize.validate_meta(m,121,101)[1:])
        self.assertTrue(all(r['ambiguous_color_pixels']>0 for r in reports))
        self.assertTrue(all(r['rows']==0 for r in reports))

    def test_vertical_bar_is_vector_candidate(self):
        m=base_meta()
        m['series']=[{'name':'bar','color':'#008000','type':'bar','tolerance_rgb':30,
                      'baseline_pixel':80,'baseline':{'source':'explicit synthetic coordinate'},'min_height_px':3}]
        im=Image.new('RGB',(121,101),'white')
        ImageDraw.Draw(im).rectangle((35,40,48,80),fill='#008000')
        m['y_axis']['ticks']=[{'pixel':90,'value':0},{'pixel':10,'value':8}]
        _,reports,geoms=digitize.extract(im,m,*digitize.validate_meta(m,121,101)[1:])
        self.assertEqual(reports[0]['rows'],1)
        self.assertEqual(geoms[0][0]['type'],'bar')

    def test_exclusion_requires_provenance_and_masks_pixels(self):
        m=base_meta()
        m['exclusions']=[{'box':[48,40,52,60],'reason':'declared legend overlap','source':'meta legend bbox'}]
        _,reports,geoms=digitize.extract(image_with_line(),m,*digitize.validate_meta(m,121,101)[1:])
        self.assertGreater(reports[0]['rows'],0)
        self.assertEqual(len(geoms[0]),2)

    def test_cli_path_isolation_rejects_traversal_and_input_tree_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            inputs=root/'inputs'
            inputs.mkdir()
            image=inputs/'source.png'
            meta=inputs/'meta.json'
            image.write_bytes(b'synthetic image placeholder')
            meta.write_text('{}',encoding='utf-8')

            with self.assertRaisesRegex(ValueError,'separate from the common input tree'):
                digitize._validate_cli_paths(image,meta,inputs/'generated')
            with self.assertRaisesRegex(ValueError,'parent traversal'):
                digitize._validate_cli_paths(image,meta,root/'..'/'outside')
            with self.assertRaisesRegex(ValueError,'distinct files'):
                digitize._validate_cli_paths(image,image,root/'out')

            output=root/'out'
            self.assertEqual(digitize._validate_cli_paths(image,meta,output),
                             (image.resolve(),meta.resolve(),output.resolve()))

    def test_end_to_end_artifacts_contract_and_source_preservation(self):
        scratch=ROOT/'_scratch'
        scratch.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=scratch) as tmp:
            d=Path(tmp)
            ip,mp,op=runtime_paths(d)
            image_with_line().save(ip)
            mp.write_text(json.dumps(base_meta()),encoding='utf-8')
            before=(ip.read_bytes(),mp.read_bytes())
            rc=digitize.execute(ip,mp,op)
            self.assertEqual(rc,0)
            self.assertEqual((ip.read_bytes(),mp.read_bytes()),before)
            with (op/'data.csv').open(encoding='utf-8',newline='') as f:
                self.assertEqual(next(csv.reader(f)),['series','x','y'])
            svg=(op/'figure.svg').read_text(encoding='utf-8')
            self.assertIn('<text',svg)
            self.assertNotIn('<image',svg)
            self.assertIn('data-series-0-object-0',svg)
            report=json.loads((op/'result.json').read_text(encoding='utf-8'))
            self.assertEqual(report['case_id'],'synthetic-pixels-only')
            self.assertIn('sha256',report['artifacts']['figure.svg'])

            self.assertTrue(all(v['status']=='pass' for v in report['verification'] if v['check']!='visual_review_performed'))

    def test_supplied_output_contract_is_preserved_without_defaults(self):
        scratch=ROOT/'_scratch'
        scratch.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=scratch) as tmp:
            d=Path(tmp)
            ip,mp,op=runtime_paths(d)
            image_with_line().save(ip)
            contract={'required_files':['data.csv','figure.svg','result.json'],
                      'status_literals':['case-specific-complete','case-specific-partial'],
                      'nested':{'required_key':'keep exact synthetic literal','flag':False,'limit':0}}
            raw={'case_id':'synthetic-pixels-only','output_contract':contract,'digitizer_input':base_meta()}
            mp.write_text(json.dumps(raw),encoding='utf-8')
            self.assertEqual(digitize.execute(ip,mp,op),0)
            report=json.loads((op/'result.json').read_text(encoding='utf-8'))
            self.assertEqual(report['case_id'],raw['case_id'])
            self.assertEqual(report['output_contract'],contract)
            self.assertEqual(report['calibration']['x']['pixel_direction'],'increases_with_pixel')
            self.assertEqual(report['calibration']['y']['pixel_direction'],'decreases_with_pixel')
            self.assertEqual(report['precision']['confidence_interpretation'],
                             'No statistical confidence level is assigned')
            self.assertIn('unmapped',report['official_contract_status'])

    def test_validation_failure_retains_case_id_and_contract(self):
        scratch=ROOT/'_scratch'
        scratch.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=scratch) as tmp:
            d=Path(tmp)
            ip,mp,op=runtime_paths(d)
            image_with_line().save(ip)
            raw=base_meta()
            raw['output_contract']={'required':['data.csv','figure.svg'],'literal':'synthetic partial contract'}
            del raw['y_axis']['ticks']
            mp.write_text(json.dumps(raw),encoding='utf-8')
            before=(ip.read_bytes(),mp.read_bytes())
            self.assertEqual(digitize.execute(ip,mp,op),2)
            report=json.loads((op/'result.json').read_text(encoding='utf-8'))
            self.assertEqual(report['case_id'],raw['case_id'])
            self.assertEqual(report['output_contract'],raw['output_contract'])
            self.assertEqual(report['case_status'],'partial')
            self.assertEqual((ip.read_bytes(),mp.read_bytes()),before)
            self.assertFalse((op/'data.csv').exists())

    def test_conflicting_case_ids_stop_instead_of_using_normalized_id(self):
        scratch=ROOT/'_scratch'
        scratch.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=scratch) as tmp:
            d=Path(tmp)
            ip,mp,op=runtime_paths(d)
            image_with_line().save(ip)
            raw={'case_id':'synthetic-envelope-id','digitizer_input':base_meta(),
                 'output_contract':{'literal':'synthetic identity conflict'}}
            mp.write_text(json.dumps(raw),encoding='utf-8')
            self.assertEqual(digitize.execute(ip,mp,op),2)
            report=json.loads((op/'result.json').read_text(encoding='utf-8'))
            self.assertEqual(report['case_id'],raw['case_id'])
            self.assertEqual(report['output_contract'],raw['output_contract'])
            self.assertEqual(report['case_status'],'partial')
            self.assertTrue(any('case_id' in item for item in report['missing_information']))
            self.assertFalse((op/'figure.svg').exists())

    def test_palette_png_transparency_is_not_data_color(self):
        scratch=ROOT/'_scratch'
        scratch.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=scratch) as tmp:
            d=Path(tmp)
            ip,mp,op=runtime_paths(d)
            im=Image.new('P',(121,101),0)
            im.putpalette([255,0,0,255,0,0,255,255,255]+[0]*759)
            ImageDraw.Draw(im).line([(20,70),(40,60),(60,50),(80,40),(100,30)],fill=1,width=3)
            im.save(ip,transparency=0)
            mp.write_text(json.dumps(base_meta()),encoding='utf-8')
            before=ip.read_bytes()
            self.assertEqual(digitize.execute(ip,mp,op),0)
            report=json.loads((op/'result.json').read_text(encoding='utf-8'))
            self.assertEqual(len(report['point_evidence']),81)
            self.assertAlmostEqual(report['point_evidence'][0]['y'],2.0)
            self.assertEqual(ip.read_bytes(),before)

    def test_nonempty_output_refused_without_overwrite(self):
        scratch=ROOT/'_scratch'
        with tempfile.TemporaryDirectory(dir=scratch) as tmp:
            d=Path(tmp)
            ip,mp,op=runtime_paths(d)
            image_with_line().save(ip)
            mp.write_text(json.dumps(base_meta()),encoding='utf-8')
            op.mkdir()
            sentinel=op/'keep.txt'
            sentinel.write_text('keep',encoding='utf-8')
            with self.assertRaisesRegex(ValueError,'must be empty'):
                digitize.execute(ip,mp,op)
            self.assertEqual(sentinel.read_text(encoding='utf-8'),'keep')


if __name__=='__main__':
    unittest.main(verbosity=2)
