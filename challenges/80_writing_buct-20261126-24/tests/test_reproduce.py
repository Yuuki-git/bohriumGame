"""Synthetic-only grammar-edit validation tests; no actual paper paragraph."""
import importlib.util,sys,tempfile,unittest
from pathlib import Path
P=Path(__file__).resolve().parents[1];spec=importlib.util.spec_from_file_location('grammar_review',P/'src'/'reproduce.py');m=importlib.util.module_from_spec(spec);sys.modules[spec.name]=m;spec.loader.exec_module(m)
def payload():
 src='SYNTHETIC sample were measured at 298 K.'
 return {'case_id':'SYNTHETIC','output_contract':{'opaque':True},'source_text':src,'corrected_text':'SYNTHETIC sample was measured at 298 K.','edits':[{'category':'subject_verb_agreement','before':'sample were','after':'sample was','source_span':'sample were','reason':'SYNTHETIC agreement rationale.'}]}
class GrammarReviewTests(unittest.TestCase):
 def test_synthetic_edit_structurally_valid(self):self.assertEqual(m.validate(payload())['status'],'valid_local_structure')
 def test_runtime_context_preserved(self):
  p=payload();r=m.validate(p);self.assertEqual(r['case_id'],p['case_id']);self.assertEqual(r['output_contract'],p['output_contract'])
 def test_category_must_be_in_scope(self):
  p=payload();p['edits'][0]['category']='word_choice';self.assertIn('edit_category_invalid',{x['code'] for x in m.validate(p)['validation_errors']})
 def test_before_span_must_match_literal_original(self):
  p=payload();p['edits'][0]['before']='sample are';self.assertIn('before_span_mismatch',{x['code'] for x in m.validate(p)['validation_errors']})
 def test_edit_span_must_occur_in_source(self):
  p=payload();p['edits'][0]['source_span']='phantom phrase';self.assertIn('source_span_not_verbatim',{x['code'] for x in m.validate(p)['validation_errors']})
 def test_number_loss_reported(self):
  p=payload();p['corrected_text']='SYNTHETIC sample was measured.';self.assertIn('298 K',m.validate(p)['numeric_tokens_not_preserved'])
 def test_writer_refuses_overwrite(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'report.json';m.write_new(p,'{}\n')
   with self.assertRaises(FileExistsError):m.write_new(p,'[]\n')
if __name__=='__main__':unittest.main(verbosity=2)
