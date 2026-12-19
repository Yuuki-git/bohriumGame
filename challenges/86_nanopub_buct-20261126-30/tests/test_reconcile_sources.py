import importlib.util,sys,tempfile,unittest
from pathlib import Path
P=Path(__file__).resolve().parents[1];S=importlib.util.spec_from_file_location('reconcile',P/'src'/'reconcile_sources.py');m=importlib.util.module_from_spec(S);sys.modules[S.name]=m;S.loader.exec_module(m)
def p():return {'case_id':'SYNTHETIC','output_contract':{'opaque':1},'sources':[{'source_id':f'S{i}','claim_text':f'Synthetic claim {i}','value':'2.0','unit':'mg','quote':f'Synthetic quote {i}','locator':f'synthetic-{i}.txt#p1'} for i in range(3)],'difference_reasons':[]}
class Tests(unittest.TestCase):
 def test_agreement_candidate(self):self.assertEqual(m.reconcile(p())['reconciliation'],'exact_value_unit_agreement_candidate')
 def test_opaque_context(self):r=m.reconcile(p());self.assertEqual(r['case_id'],'SYNTHETIC');self.assertEqual(r['output_contract'],{'opaque':1})
 def test_numeric_conflict_is_unresolved(self):q=p();q['sources'][2]['value']='2.2';q['difference_reasons']=['Synthetic discrepancy'];self.assertEqual(m.reconcile(q)['reconciliation'],'unresolved_value_or_unit_conflict')
 def test_conflict_explanation_required(self):q=p();q['sources'][2]['unit']='g';self.assertIn('conflict_requires_explanation',m.reconcile(q)['validation_errors'])
 def test_exactly_three_sources(self):q=p();q['sources']=q['sources'][:2];self.assertIn('exactly_three_source_records_required',m.reconcile(q)['validation_errors'])
 def test_evidence_required_per_source(self):q=p();q['sources'][0]['quote']='';self.assertIn('source_0_quote_missing',m.reconcile(q)['validation_errors'])
 def test_create_only_writer(self):
  with tempfile.TemporaryDirectory() as d:
   f=Path(d)/'r.json';m.write_new(f,'{}\n')
   with self.assertRaises(FileExistsError):m.write_new(f,'[]\n')
if __name__=='__main__':unittest.main(verbosity=2)
