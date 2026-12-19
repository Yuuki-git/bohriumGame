import importlib.util,sys,tempfile,unittest
from pathlib import Path
P=Path(__file__).resolve().parents[1];S=importlib.util.spec_from_file_location('gapcheck',P/'src'/'review_gaps.py');m=importlib.util.module_from_spec(S);sys.modules[S.name]=m;S.loader.exec_module(m)
def p():return {'case_id':'SYN','output_contract':{'opaque':1},'claims':[{'claim_id':'c1','requires_statistics':True,'requires_figure':True,'evidence_ids':['e1'],'statistics_ids':['s1'],'figure_ids':['f1']}],'evidence':[{'evidence_id':'e1','quote':'Synthetic quote','locator':'source.md#p1'}],'statistics':[{'stat_id':'s1'}],'figures':[{'figure_id':'f1'}],'experiment_proposals':[{'proposal_id':'p1','rationale':'Synthetic rationale','design':'Synthetic design'}]}
class T(unittest.TestCase):
 def test_valid(self):self.assertEqual(m.validate(p())['status'],'valid_local_structure')
 def test_context(self):r=m.validate(p());self.assertEqual(r['case_id'],'SYN');self.assertEqual(r['output_contract'],{'opaque':1})
 def test_evidence_gap(self):q=p();q['claims'][0]['evidence_ids']=[];self.assertTrue(any(x['gap']=='evidence_missing' for x in m.validate(q)['gaps']))
 def test_stat_gap(self):q=p();q['claims'][0]['statistics_ids']=[];self.assertTrue(any(x['gap']=='statistics_missing' for x in m.validate(q)['gaps']))
 def test_figure_gap(self):q=p();q['claims'][0]['figure_ids']=[];self.assertTrue(any(x['gap']=='figure_missing' for x in m.validate(q)['gaps']))
 def test_proposal_requires_design(self):q=p();q['experiment_proposals'][0]['design']='';self.assertIn('experiment_proposal_0_requires_id_rationale_design',m.validate(q)['validation_errors'])
 def test_writer(self):
  with tempfile.TemporaryDirectory() as d:
   x=Path(d)/'r.json';m.write_new(x,'{}\n')
   with self.assertRaises(FileExistsError):m.write_new(x,'[]\n')
if __name__=='__main__':unittest.main(verbosity=2)
