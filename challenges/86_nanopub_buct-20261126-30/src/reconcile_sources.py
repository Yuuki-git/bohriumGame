#!/usr/bin/env python3
"""Conservative validation of caller-supplied three-source claim records."""
from __future__ import annotations
import argparse,json,os,stat,sys
from pathlib import Path
from typing import Any
ID='buct-20261126-30'
def reconcile(p:Any)->dict[str,Any]:
 errors=[]
 if not isinstance(p,dict):return {'schema_version':'local-source-reconcile/1.0','challenge_id':ID,'status':'invalid_local_input','errors':['object_required'],'case_findings_claimed':False,'score':None}
 src=p.get('sources')
 if not isinstance(src,list):errors.append('sources_list_required');src=[]
 if len(src)!=3:errors.append('exactly_three_source_records_required')
 seen=set();groups={}
 for i,s in enumerate(src):
  if not isinstance(s,dict):errors.append(f'source_{i}_object_required');continue
  sid=s.get('source_id')
  if not isinstance(sid,str) or not sid.strip():errors.append(f'source_{i}_id_missing')
  elif sid in seen:errors.append(f'duplicate_source_id:{sid}')
  else:seen.add(sid)
  for k in ('claim_text','value','unit','quote','locator'):
   if not isinstance(s.get(k),str) or not s[k].strip():errors.append(f'source_{i}_{k}_missing')
  if all(isinstance(s.get(k),str) for k in ('source_id','value','unit')):
   groups.setdefault((s['value'],s['unit']),[]).append(s['source_id'])
 conflict=len(groups)>1
 reasons=p.get('difference_reasons',[])
 if not isinstance(reasons,list):errors.append('difference_reasons_list_required');reasons=[]
 if conflict and not any(isinstance(x,str) and x.strip() for x in reasons):errors.append('conflict_requires_explanation')
 out={'schema_version':'local-source-reconcile/1.0','challenge_id':ID,'status':'valid_local_structure' if not errors else 'invalid_local_input','reconciliation':'exact_value_unit_agreement_candidate' if len(groups)==1 and len(src)==3 else ('unresolved_value_or_unit_conflict' if conflict else 'unresolved_incomplete_sources'),'sources':src,'value_unit_groups':[{'value':v,'unit':u,'source_ids':ids} for (v,u),ids in groups.items()],'difference_reasons':reasons,'proposed_merged_claim':p.get('proposed_merged_claim'),'policy':'preserve all source wordings and values; no automatic selection, averaging, unit conversion, or merge','case_findings_claimed':False,'score':None,'validation_errors':errors}
 for k in ('case_id','output_contract'):
  if k in p:out[k]=p[k]
 return out
def _no_reparse(p):
 p=Path(os.path.abspath(str(p)));cur=Path(p.anchor)
 for part in p.parts[1:]:
  cur=cur/part
  try:s=cur.lstat()
  except FileNotFoundError:continue
  if stat.S_ISLNK(s.st_mode) or getattr(s,'st_file_attributes',0)&0x400:raise ValueError(f'symlink_or_reparse:{cur}')
def write_new(p,text):
 p=Path(os.path.abspath(str(p)))
 if not p.parent.is_dir():raise ValueError('output_parent_must_already_exist')
 _no_reparse(p.parent);_no_reparse(p);fd=os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL|getattr(os,'O_BINARY',0)|getattr(os,'O_NOFOLLOW',0),0o600)
 with os.fdopen(fd,'w',encoding='utf-8',newline='\n') as f:f.write(text)
def main(argv=None):
 ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--input',required=True);ap.add_argument('--output');a=ap.parse_args(argv)
 try:
  inp=Path(a.input).expanduser().resolve(strict=True);r=reconcile(json.loads(inp.read_text(encoding='utf-8')));text=json.dumps(r,ensure_ascii=False,indent=2)+'\n'
  if a.output:write_new(Path(a.output).expanduser(),text)
  else:sys.stdout.write(text)
 except (OSError,UnicodeError,json.JSONDecodeError,ValueError) as e:print(f'error: {type(e).__name__}: {e}',file=sys.stderr);return 2
 return 0 if r['status']=='valid_local_structure' else 2
if __name__=='__main__':raise SystemExit(main())
