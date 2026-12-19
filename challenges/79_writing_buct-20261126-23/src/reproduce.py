#!/usr/bin/env python3
"""Mechanical validator for caller-supplied sentence splitting; performs no rewrite."""
from __future__ import annotations
import argparse,json,os,re,stat,sys
from pathlib import Path
from typing import Any
CHALLENGE_ID='buct-20261126-23'
SCHEMA='local-sentence-splitting-check/1.0'
NUM=re.compile(r'(?<![A-Za-z])\d+(?:[.,]\d+)*(?:\s?(?:%|°C|K|h|min|s|mg|g|mL|μL|MHz|kPa|MPa))?(?![A-Za-z])',re.I)

def validate(payload:Any)->dict[str,Any]:
 errors=[]
 def err(code,path,msg): errors.append({'code':code,'path':path,'message':msg})
 if not isinstance(payload,dict): return {'schema_version':SCHEMA,'challenge_id':CHALLENGE_ID,'status':'invalid_local_input','validation_errors':[{'code':'object_required','path':'$','message':'Input must be a JSON object.'}]}
 src=payload.get('source_text'); sent=payload.get('revised_sentences'); clauses=payload.get('clause_map')
 if not isinstance(src,str) or not src.strip(): err('source_text_missing','source_text','Use the actual supplied sentence; do not invent it.')
 if not isinstance(sent,list) or not 3<=len(sent)<=4 or any(not isinstance(x,str) or not x.strip() for x in (sent if isinstance(sent,list) else [])): err('three_or_four_revised_sentences_required','revised_sentences','Supply 3–4 nonempty sentences for local checking.')
 if not isinstance(clauses,list) or len(clauses)!=4: err('four_clause_map_entries_required','clause_map','The task description says four clauses; map only actual source spans.')
 else:
  for i,c in enumerate(clauses):
   p=f'clause_map[{i}]'
   if not isinstance(c,dict): err('clause_map_object_required',p,'Each clause mapping must be an object.');continue
   span=c.get('source_span'); targets=c.get('target_sentence_indices'); explanation=c.get('split_explanation')
   if not isinstance(span,str) or not span.strip(): err('source_span_missing',p+'.source_span','Exact source clause span is required.')
   elif isinstance(src,str) and span not in src: err('source_span_not_verbatim',p+'.source_span','Clause span must occur verbatim in supplied source.')
   if not isinstance(targets,list) or not targets or any(type(i) is not int or i<1 or i>(len(sent) if isinstance(sent,list) else 0) for i in targets): err('target_sentence_indices_invalid',p+'.target_sentence_indices','Use 1-based indexes into the supplied 3–4 sentence revision.')
   if not isinstance(explanation,str) or not explanation.strip(): err('split_explanation_missing',p+'.split_explanation','Explain the actual split/connection decision.')
 connectors=payload.get('connectors')
 if not isinstance(connectors,list): err('connectors_list_required','connectors','List actual connective choices and their intended relation, or an empty list if none.')
 elif any(not isinstance(x,dict) or not isinstance(x.get('text'),str) or not x['text'].strip() or not isinstance(x.get('relation'),str) or not x['relation'].strip() for x in connectors): err('connector_record_invalid','connectors','Each connector record needs literal text and a stated relation.')
 src_nums=NUM.findall(src) if isinstance(src,str) else []
 rev=' '.join(x for x in sent if isinstance(x,str)) if isinstance(sent,list) else ''
 rev_nums=NUM.findall(rev)
 numeric_missing=[t for t in dict.fromkeys(src_nums) if rev_nums.count(t)<src_nums.count(t)]
 report={'schema_version':SCHEMA,'challenge_id':CHALLENGE_ID,'status':'valid_local_structure' if not errors else 'invalid_local_input','scope':'mechanical sentence-count/span/numeric checks only; not semantic or style validation','sentence_count':len(sent) if isinstance(sent,list) else None,'source_numeric_tokens':src_nums,'numeric_tokens_not_preserved':numeric_missing,'clause_mapping_count':len(clauses) if isinstance(clauses,list) else None,'case_findings_claimed':False,'score':None,'validation_errors':errors}
 for k in ('case_id','output_contract'):
  if k in payload: report[k]=payload[k]
 return report

def _no_reparse(path:Path):
 a=Path(os.path.abspath(str(path)));cur=Path(a.anchor)
 for part in a.parts[1:]:
  cur=cur/part
  try: st=cur.lstat()
  except FileNotFoundError: continue
  if stat.S_ISLNK(st.st_mode) or getattr(st,'st_file_attributes',0)&0x400: raise ValueError(f'symlink_or_reparse_component:{cur}')
def write_new(path:Path,text:str):
 p=Path(os.path.abspath(str(path)))
 if not p.parent.is_dir(): raise ValueError('output_parent_must_already_exist')
 _no_reparse(p.parent);_no_reparse(p)
 fd=os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL|getattr(os,'O_BINARY',0)|getattr(os,'O_NOFOLLOW',0),0o600)
 with os.fdopen(fd,'w',encoding='utf-8',newline='\n') as f:f.write(text)
def main(argv=None):
 ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--input',required=True);ap.add_argument('--output');a=ap.parse_args(argv)
 try:
  inp=Path(a.input).expanduser().resolve(strict=True);payload=json.loads(inp.read_text(encoding='utf-8'));r=validate(payload);out=json.dumps(r,ensure_ascii=False,indent=2)+'\n'
  if a.output:
   if Path(a.output).expanduser().resolve(strict=False)==inp:raise ValueError('refusing_to_overwrite_input')
   write_new(Path(a.output).expanduser(),out)
  else:sys.stdout.write(out)
 except (OSError,UnicodeError,json.JSONDecodeError,ValueError) as e:print(f'error: {type(e).__name__}: {e}',file=sys.stderr);return 2
 return 0 if r['status']=='valid_local_structure' else 2
if __name__=='__main__':raise SystemExit(main())
