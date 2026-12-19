"""Synthetic-only source-span and split-structure tests."""
import importlib.util,sys,tempfile,unittest
from pathlib import Path
P=Path(__file__).resolve().parents[1];spec=importlib.util.spec_from_file_location('split_check',P/'src'/'reproduce.py');m=importlib.util.module_from_spec(spec);sys.modules[spec.name]=m;spec.loader.exec_module(m)
def payload():
 s='SYNTHETIC clause A, SYNTHETIC clause B, SYNTHETIC clause C, and SYNTHETIC clause D.'
 clauses=['SYNTHETIC clause A','SYNTHETIC clause B','SYNTHETIC clause C','SYNTHETIC clause D']
 return {'case_id':'SYNTHETIC','output_contract':{'opaque':['keep']},'source_text':s,'revised_sentences':['SYNTHETIC A.','SYNTHETIC B.','SYNTHETIC C.','SYNTHETIC D.'],'clause_map':[{'source_span':c,'target_sentence_indices':[i+1],'split_explanation':'SYNTHETIC explanation'} for i,c in enumerate(clauses)],'connectors':[{'text':'and','relation':'SYNTHETIC coordination'}]}
class SplitTests(unittest.TestCase):
 def test_synthetic_complete_mapping_validates(self):self.assertEqual(m.validate(payload())['status'],'valid_local_structure')
 def test_context_is_preserved(self):
  p=payload();r=m.validate(p);self.assertEqual(r['case_id'],p['case_id']);self.assertEqual(r['output_contract'],p['output_contract'])
 def test_sentence_count_outside_three_to_four_fails(self):
  p=payload();p['revised_sentences']=p['revised_sentences'][:2];self.assertIn('three_or_four_revised_sentences_required',{e['code'] for e in m.validate(p)['validation_errors']})
 def test_clause_span_must_be_verbatim(self):
  p=payload();p['clause_map'][0]['source_span']='not present';self.assertIn('source_span_not_verbatim',{e['code'] for e in m.validate(p)['validation_errors']})
 def test_numeric_token_loss_is_reported(self):
  p=payload();p['source_text']+=' 5 mg';r=m.validate(p);self.assertIn('5 mg',r['numeric_tokens_not_preserved'])
 def test_connector_must_have_relation(self):
  p=payload();p['connectors']=[{'text':'therefore','relation':''}];self.assertIn('connector_record_invalid',{e['code'] for e in m.validate(p)['validation_errors']})
 def test_writer_refuses_overwrite(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'out.json';m.write_new(p,'{}\n')
   with self.assertRaises(FileExistsError):m.write_new(p,'[]\n')
if __name__=='__main__':unittest.main(verbosity=2)
