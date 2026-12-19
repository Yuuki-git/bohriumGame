#!/usr/bin/env python3
"""Validate explicit nanopublication claim/evidence records; does not invent science."""
from __future__ import annotations
import argparse,json,os,stat,sys
from pathlib import Path
from typing import Any
CHALLENGE_ID='buct-20261126-28';LEVELS={'unknown','low','moderate','high'}
def validate(payload:Any)->dict[str,Any]:
 e=[]
 if not isinstance(payload,dict):return {'schema_version':'local-nanopub-report/1.0','challenge_id':CHALLENGE_ID,'status':'invalid_local_input','errors':['object_required']}
 def arr(key):
  v=payload.get(key)
  if not isinstance(v,list):e.append(f'{key}_array_required');return []
  return v
 claims=arr('claims'); evid=arr('evidence'); methods=arr('methods');stats=arr('statistics');figs=arr('figures')
 def index(records,key,name):
  out={}
  for i,x in enumerate(records):
   if not isinstance(x,dict) or not isinstance(x.get(key),str) or not x[key].strip():e.append(f'{name}_{i}_id_required');continue
   if x[key] in out:e.append(f'duplicate_{name}_id:{x[key]}')
   out[x[key]]=x
  return out
 ci=index(claims,'claim_id','claim');ei=index(evid,'evidence_id','evidence');mi=index(methods,'method_id','method');si=index(stats,'stat_id','statistic');fi=index(figs,'figure_id','figure')
 for key,recmap in [('evidence_ids',ei),('method_id',mi),('statistics_ids',si),('figure_ids',fi)]:
  for i,c in enumerate(claims):
   if not isinstance(c,dict):e.append(f'claim_{i}_object_required');continue
   val=c.get(key)
   vals=val if isinstance(val,list) else ([val] if isinstance(val,str) else [])
   if key=='evidence_ids' and not vals:e.append(f'claim_{i}_evidence_required')
   if key=='method_id' and not isinstance(val,str):e.append(f'claim_{i}_method_required')
   for ref in vals:
    if ref not in recmap:e.append(f'claim_{i}_unresolved_{key}:{ref}')
 for i,x in enumerate(evid):
  if not isinstance(x,dict) or not all(isinstance(x.get(k),str) and x[k].strip() for k in ('evidence_id','source_id','quote','locator')):e.append(f'evidence_{i}_requires_source_quote_locator')
 for i,x in enumerate(methods):
  if not isinstance(x,dict) or not isinstance(x.get('description'),str) or not x['description'].strip():e.append(f'method_{i}_description_required')
 for i,x in enumerate(claims):
  if not isinstance(x,dict):continue
  conf=x.get('confidence')
  if not isinstance(conf,dict) or conf.get('level') not in LEVELS or not isinstance(conf.get('rationale'),str) or not conf['rationale'].strip():e.append(f'claim_{i}_confidence_rationale_required')
 report={'schema_version':'local-nanopub-report/1.0','challenge_id':CHALLENGE_ID,'status':'valid_local_structure' if not e else 'invalid_local_input','scope':'mechanical provenance/schema checks only; no scientific validation or confidence judgement','claim_count':len(claims),'evidence_count':len(evid),'method_count':len(methods),'statistics_count':len(stats),'figure_count':len(figs),'case_findings_claimed':False,'score':None,'validation_errors':e}
 for k in ('case_id','output_contract'):
  if k in payload:report[k]=payload[k]
 return report
def no_reparse(p:Path):
 a=Path(os.path.abspath(str(p)));cur=Path(a.anchor)
 for part in a.parts[1:]:
  cur=cur/part
  try:s=cur.lstat()
  except FileNotFoundError:continue
  if stat.S_ISLNK(s.st_mode) or getattr(s,'st_file_attributes',0)&0x400:raise ValueError(f'symlink_or_reparse:{cur}')
def write_new(p:Path,text:str):
 p=Path(os.path.abspath(str(p)))
 if not p.parent.is_dir():raise ValueError('output_parent_must_already_exist')
 no_reparse(p.parent);no_reparse(p);fd=os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL|getattr(os,'O_BINARY',0)|getattr(os,'O_NOFOLLOW',0),0o600)
 with os.fdopen(fd,'w',encoding='utf-8',newline='\n') as f:f.write(text)
def main(argv=None):
 ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--input',required=True);ap.add_argument('--output');a=ap.parse_args(argv)
 try:
  inp=Path(a.input).expanduser().resolve(strict=True);r=validate(json.loads(inp.read_text(encoding='utf-8')));text=json.dumps(r,ensure_ascii=False,indent=2)+'\n'
  if a.output:write_new(Path(a.output).expanduser(),text)
  else:sys.stdout.write(text)
 except (OSError,UnicodeError,json.JSONDecodeError,ValueError) as x:print(f'error: {type(x).__name__}: {x}',file=sys.stderr);return 2
 return 0 if r['status']=='valid_local_structure' else 2
if __name__=='__main__':raise SystemExit(main())
