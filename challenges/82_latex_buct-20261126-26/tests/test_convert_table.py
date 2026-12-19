import importlib.util,sys,tempfile,unittest
from pathlib import Path
P=Path(__file__).resolve().parents[1];S=importlib.util.spec_from_file_location('table_helper',P/'src'/'convert_table.py');m=importlib.util.module_from_spec(S);sys.modules[S.name]=m;S.loader.exec_module(m)
def payload():
    return {'case_id':'SYNTHETIC','output_contract':{'opaque':1},'table':{'headers':['Group','Value'],'units':['','mg'],'rows':[['A','1.2'],['B','2.4']], 'caption':'Synthetic only','label':'tab:synthetic','table_note':'* means synthetic significance.','significance_legend':{'*':'synthetic only'}}}
class Tests(unittest.TestCase):
    def test_validates_and_emits_booktabs(self):
        p=payload();r=m.validate(p);self.assertEqual(r['status'],'valid_local_structure');tex=m.to_booktabs(p);self.assertIn('\\toprule',tex);self.assertIn('1.2',tex)
    def test_context_preserved(self):
        r=m.validate(payload());self.assertEqual(r['case_id'],'SYNTHETIC');self.assertEqual(r['output_contract'],{'opaque':1})
    def test_rows_must_be_rectangular(self):
        p=payload();p['table']['rows']=[['A']];self.assertIn('row_0_column_count_mismatch',m.validate(p)['validation_errors'])
    def test_units_caption_label_legend_required(self):
        p=payload();p['table']['units']=[];p['table']['caption']='';p['table']['label']='';p['table']['significance_legend']=None;codes=set(m.validate(p)['validation_errors']);self.assertIn('units_array_must_match_columns',codes);self.assertIn('caption_required',codes);self.assertIn('label_required',codes);self.assertIn('explicit_significance_legend_required',codes)
    def test_word_binary_is_blocked(self):
        p=payload();p['source_format']='docx';self.assertIn('word_binary_requires_explicit_structured_mapping',m.validate(p)['validation_errors'])
    def test_escape_special_characters(self): self.assertIn('\\&',m.escape_latex('a&b'));self.assertIn('\\_',m.escape_latex('a_b'))
    def test_writer_refuses_overwrite(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'r.json';m.write_new(p,'{}\n')
            with self.assertRaises(FileExistsError):m.write_new(p,'[]\n')
if __name__=='__main__':unittest.main(verbosity=2)
