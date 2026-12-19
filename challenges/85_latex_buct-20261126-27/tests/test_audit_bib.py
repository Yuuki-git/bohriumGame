import importlib.util,sys,tempfile,unittest
from pathlib import Path
P=Path(__file__).resolve().parents[1];S=importlib.util.spec_from_file_location('bib',P/'src'/'audit_bib.py');m=importlib.util.module_from_spec(S);sys.modules[S.name]=m;S.loader.exec_module(m)
class T(unittest.TestCase):
 def p(self):return {'case_id':'SYN','output_contract':{'x':1},'latex_text':r'Text \\cite{key1,key2} and \\citep{key1}.','bib_text':'@article{key1, title={A}}\n@book{key3, title={B}}'}
 def test_audit(self):
  r=m.audit(self.p());self.assertEqual(r['status'],'valid_local_structure');self.assertEqual(r['undefined_citation_keys'],['key2']);self.assertEqual(r['unused_bib_keys'],['key3'])
 def test_context(self):r=m.audit(self.p());self.assertEqual(r['case_id'],'SYN');self.assertEqual(r['output_contract'],{'x':1})
 def test_duplicate(self):p=self.p();p['bib_text']+='\n@article{key1, title={C}}';self.assertEqual(m.audit(p)['duplicate_bib_keys'],['key1'])
 def test_missing_source(self):p=self.p();p['latex_text']='';self.assertIn('latex_text_missing',m.audit(p)['errors'])
 def test_writer(self):
  with tempfile.TemporaryDirectory() as d:
   x=Path(d)/'r.json';m.write_new(x,'{}\n')
   with self.assertRaises(FileExistsError):m.write_new(x,'[]\n')
if __name__=='__main__':unittest.main(verbosity=2)
