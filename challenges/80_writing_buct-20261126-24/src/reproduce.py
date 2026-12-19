#!/usr/bin/env python3
"""Validate caller-supplied grammar edits; no automatic proofreading."""
from __future__ import annotations
import argparse,json,os,re,stat,sys
from pathlib import Path
from typing import Any
CHALLENGE_ID='buct-20261126-24';SCHEMA='local-grammar-review-check/1.0'
CATEGORIES={'tense','subject_verb_agreement','singular_plural','article'}
NUM=re.compile(r'(?<![A-Za-z])\d+(?:[.,]\d+)*(?:\s?(?:%|°C|K|h|min|s|mg|g|mL|μL|MHz|kPa|MPa))?(?![A-Za-z])',re.I)

def validate(payload:Any)->dict[str,Any]:
 errors=[]
 def err(code,path,msg):errors.append({'code':code,'path':path,'message':msg})
 if not isinstance(payload,dict):return {'schema_version':SCHEMA,'challenge_id':CHALLENGE_ID,'status':'invalid_local_input','validation_errors':[{'code':'object_required','path':'$','message':'Input must be object.'}]}
 source=payload.get('source_text');corrected=payload.get('corrected_text');edits=payload.get('edits')
 if not isinstance(source,str) or not source.strip():err('source_text_missing','source_text','Actual paragraph is required; do not invent it.')
 if not isinstance(corrected,str) or not corrected.strip():err('corrected_text_missing','corrected_text','Caller-supplied reviewed text is required.')
 if not isinstance(edits,list):err('edits_list_required','edits','Provide explicit correction records.');edits=[]
 for i,e in enumerate(edits):
  p=f'edits[{i}]'
  if not isinstance(e,dict):err('edit_object_required',p,'Each correction must be an object.');continue
  if e.get('category') not in CATEGORIES:err('edit_category_invalid',p+'.category','Use tense, subject_verb_agreement, singular_plural, or article.')
  for key in ('before','after','reason','source_span'):
   if not isinstance(e.get(key),str) or not e[key].strip():err('edit_field_missing',p+'.'+key,'Nonempty text is required.')
  span=e.get('source_span');before=e.get('before')
  if isinstance(source,str) and isinstance(span,str) and span and span not in source:err('source_span_not_verbatim',p+'.source_span','Exact source span must occur in original paragraph.')
  if isinstance(span,str) and isinstance(before,str) and span!=before:err('before_span_mismatch',p+'.before','before must exactly equal the cited source span.')
  if isinstance(corrected,str) and isinstance(e.get('after'),str) and e['after'] not in corrected:err('after_text_not_in_corrected',p+'.after','Correction text must appear in corrected_text.')
 src_nums=NUM.findall(source) if isinstance(source,str) else [];out_nums=NUM.findall(corrected) if isinstance(corrected,str) else []
 lost=[token for token in dict.fromkeys(src_nums) if out_nums.count(token)<src_nums.count(token)]
 report={'schema_version':SCHEMA,'challenge_id':CHALLENGE_ID,'status':'valid_local_structure' if not errors else 'invalid_local_input','scope':'structural/source-span checks only; no grammar or semantic judgement','source_supplied':isinstance(source,str) and bool(source.strip()),'correction_count':len(edits),'correction_categories':sorted(CATEGORIES),'source_numeric_tokens':src_nums,'numeric_tokens_not_preserved':lost,'case_findings_claimed':False,'score':None,'validation_errors':errors}
 for k in ('case_id','output_contract'):
  if k in payload:report[k]=payload[k]
 return report

def _no_reparse(path:Path)->None:
 a=Path(os.path.abspath(str(path)));cur=Path(a.anchor)
 for part in a.parts[1:]:
  cur=cur/part
  try:s=cur.lstat()
  except FileNotFoundError:continue
  if stat.S_ISLNK(s.st_mode) or getattr(s,'st_file_attributes',0)&0x400:raise ValueError(f'symlink_or_reparse_component:{cur}')
def write_new(path:Path,text:str)->None:
 p=Path(os.path.abspath(str(path)))
 if not p.parent.is_dir():raise ValueError('output_parent_must_already_exist')
 _no_reparse(p.parent);_no_reparse(p)
 fd=os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL|getattr(os,'O_BINARY',0)|getattr(os,'O_NOFOLLOW',0),0o600)
 with os.fdopen(fd,'w',encoding='utf-8',newline='\n') as f:f.write(text)
def main(argv=None)->int:
 ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--input',required=True);ap.add_argument('--output');a=ap.parse_args(argv)
 try:
  inp=Path(a.input).expanduser().resolve(strict=True);payload=json.loads(inp.read_text(encoding='utf-8'));r=validate(payload);rendered=json.dumps(r,ensure_ascii=False,indent=2)+'\n'
  if a.output:
   if Path(a.output).expanduser().resolve(strict=False)==inp:raise ValueError('refusing_to_overwrite_input')
   write_new(Path(a.output).expanduser(),rendered)
  else:sys.stdout.write(rendered)
 except (OSError,UnicodeError,json.JSONDecodeError,ValueError) as e:print(f'error: {type(e).__name__}: {e}',file=sys.stderr);return 2
 return 0 if r['status']=='valid_local_structure' else 2
if __name__=='__main__':raise SystemExit(main())
