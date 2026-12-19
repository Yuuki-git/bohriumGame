import importlib.util,sys,unittest
from pathlib import Path
P=Path(__file__).resolve().parents[1];S=importlib.util.spec_from_file_location('latex_audit',P/'src'/'reproduce.py');m=importlib.util.module_from_spec(S);sys.modules[S.name]=m;S.loader.exec_module(m)
class Tests(unittest.TestCase):
 def test_duplicate_and_undefined_refs(self):
  r=m.analyze(r'\\label{eq:a} \\label{eq:a} \\ref{eq:b}')
  self.assertEqual({x['kind'] for x in r['diagnostics']},{'duplicate_label','undefined_reference'})
 def test_reference_resolves(self):self.assertEqual(m.analyze(r'\\label{x} \\eqref{x}')['diagnostics'],[])
 def test_alignment_warning_is_heuristic(self):self.assertTrue(any(x['kind']=='alignment_tab_outside_detected_math_environment' for x in m.analyze('a & b')['diagnostics']))
 def test_align_ampersand_not_warned(self):self.assertFalse(any(x['kind']=='alignment_tab_outside_detected_math_environment' for x in m.analyze('\\begin{align}a&=b\\end{align}')['diagnostics']))
 def test_unbalanced_environment(self):self.assertIn('unclosed_begin_environment',[x['kind'] for x in m.analyze('\\begin{align}a&=b')['diagnostics']])
 def test_context_preserved(self):
  p={'source_latex':r'\\label{x}','case_id':'SYNTHETIC','output_contract':{'opaque':1}};r=m.validate(p);self.assertEqual(r['case_id'],p['case_id']);self.assertEqual(r['output_contract'],p['output_contract'])
if __name__=='__main__':unittest.main(verbosity=2)
