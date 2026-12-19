import importlib.util,sys,tempfile,unittest
from pathlib import Path
P=Path(__file__).resolve().parents[1];S=importlib.util.spec_from_file_location('npcheck',P/'src'/'validate_nanopub.py');m=importlib.util.module_from_spec(S);sys.modules[S.name]=m;S.loader.exec_module(m)
def p():return {'case_id':'SYN','output_contract':{'opaque':1},'methods':[{'method_id':'m1','description':'Synthetic method'}],'evidence':[{'evidence_id':'e1','source_id':'s1','quote':'Synthetic quote','locator':'source.txt#p1'}],'statistics':[],'figures':[],'claims':[{'claim_id':'c1','text':'Synthetic claim','evidence_ids':['e1'],'method_id':'m1','confidence':{'level':'low','rationale':'Synthetic rationale'}}]}
class T(unittest.TestCase):
 def test_valid(self):self.assertEqual(m.validate(p())['status'],'valid_local_structure')
 def test_context(self):r=m.validate(p());self.assertEqual(r['case_id'],'SYN');self.assertEqual(r['output_contract'],{'opaque':1})
 def test_evidence_required(self):q=p();q['claims'][0]['evidence_ids']=[];self.assertIn('claim_0_evidence_required',m.validate(q)['validation_errors'])
 def test_unresolved(self):q=p();q['claims'][0]['evidence_ids']=['missing'];self.assertTrue(any('unresolved' in x for x in m.validate(q)['validation_errors']))
 def test_confidence(self):q=p();q['claims'][0]['confidence']={'level':'high'};self.assertIn('claim_0_confidence_rationale_required',m.validate(q)['validation_errors'])
 def test_writer(self):
  with tempfile.TemporaryDirectory() as d:
   pth=Path(d)/'r.json';m.write_new(pth,'{}\n')
   with self.assertRaises(FileExistsError):m.write_new(pth,'[]\n')
if __name__=='__main__':unittest.main(verbosity=2)
