"""Synthetic-only helper tests; no benchmark abstract or answer is present."""
import importlib.util,sys,tempfile,unittest
from pathlib import Path
SCRIPT=Path(__file__).resolve().parents[1]/'src'/'reproduce.py'
SPEC=importlib.util.spec_from_file_location('local_abstract_check',SCRIPT)
m=importlib.util.module_from_spec(SPEC);sys.modules[SPEC.name]=m;SPEC.loader.exec_module(m)

def payload():
    src='SYNTHETIC only: 12.5% at 300 K.'
    return {'case_id':'SYNTHETIC','output_contract':{'opaque':['keep']},'source_text':src,'revised_text':'SYNTHETIC only: 12.5% at 300 K.',
     'required_numeric_tokens':['12.5%','300 K'],
     'edit_notes':[{'before':f'SYNTHETIC span {i}','after':f'SYNTHETIC edit {i}','reason':f'SYNTHETIC reason {i}','source_span':'SYNTHETIC'} for i in range(5)]}
class AbstractValidationTests(unittest.TestCase):
 def test_synthetic_complete_record_is_structurally_valid(self):
  r=m.validate_payload(payload());self.assertEqual(r['status'],'valid_local_structure');self.assertFalse(r['case_findings_claimed'])
 def test_case_context_preserved_opaque(self):
  p=payload();r=m.validate_payload(p);self.assertEqual(r['case_id'],p['case_id']);self.assertEqual(r['output_contract'],p['output_contract'])
 def test_missing_source_does_not_create_revision(self):
  p=payload();p['source_text']='';r=m.validate_payload(p);self.assertIn('source_text_missing',{e['code'] for e in r['validation_errors']})
 def test_requires_five_edit_rationales(self):
  p=payload();p['edit_notes']=p['edit_notes'][:4];self.assertIn('exactly_five_edit_notes_required',{e['code'] for e in m.validate_payload(p)['validation_errors']})
 def test_source_anchor_must_be_literal(self):
  p=payload();p['edit_notes'][0]['source_span']='not in source';self.assertIn('source_span_not_verbatim',{e['code'] for e in m.validate_payload(p)['validation_errors']})
 def test_numeric_preservation_is_only_mechanical(self):
  p=payload();p['revised_text']='SYNTHETIC only: 300 K.';self.assertEqual(m.validate_payload(p)['numeric_tokens_not_preserved'],['12.5%'])
 def test_writer_refuses_overwrite(self):
  with tempfile.TemporaryDirectory(prefix='synthetic-abstract-') as d:
   p=Path(d)/'report.json';m.write_new(p,'{}\n')
   with self.assertRaises(FileExistsError):m.write_new(p,'{"x":1}\n')
   self.assertEqual(p.read_text(encoding='utf-8'),'{}\n')
if __name__=='__main__':unittest.main(verbosity=2)
