#!/usr/bin/env python3
"""Validate nanopublication evidence-gap ledgers; does not judge science or run experiments."""
from __future__ import annotations
import argparse,json,os,stat,sys
from pathlib import Path
from typing import Any
CHALLENGE_ID='buct-20261126-29'
def validate(p:Any)->dict[str,Any]:
 e=[]
 if not isinstance(p,dict): return {'schema_version':'local-gap-review/1.0','challenge_id':CHALLENGE_ID,'status':'invalid_local_input','errors':['object_required']}
 claims=p.get('claims');evidence=p.get('evidence');stats=p.get('statistics');figs=p.get('figures');props=p.get('experiment_proposals')
 def arr(x,name):
  if not isinstance(x,list):e.append(name+'_array_required');return []
  return x
 claims=arr(claims,'claims');evidence=arr(evidence,'evidence');stats=arr(stats,'statistics');figs=arr(figs,'figures');props=arr(props,'experiment_proposals')
 def ids(xs,key,name):
  out=set()
  for i,x in enumerate(xs):
   if not isinstance(x,dict) or not isinstance(x.get(key),str) or not x[key].strip(): e.append(f'{name}_{i}_id_required');continue
   if x[key] in out:e.append(f'duplicate_{name}_id:{x[key]}')
   out.add(x[key])
  return out
 ci=ids(claims,'claim_id','claim');ei=ids(evidence,'evidence_id','evidence');si=ids(stats,'stat_id','statistic');fi=ids(figs,'figure_id','figure')
 gap=[]
 for i,c in enumerate(claims):
  if not isinstance(c,dict): e.append(f'claim_{i}_object_required');continue
  cid=c.get('claim_id');
  if cid not in ci: continue
  ev=c.get('evidence_ids'); ev=ev if isinstance(ev,list) else []
  missing=[x for x in ev if x not in ei]
  if not ev: gap.append({'claim_id':cid,'gap':'evidence_missing'})
  elif missing: gap.append({'claim_id':cid,'gap':'evidence_reference_unresolved','ids':missing})
  if c.get('requires_statistics') is True:
   vals=c.get('statistics_ids') if isinstance(c.get('statistics_ids'),list) else []
   if not vals:gap.append({'claim_id':cid,'gap':'statistics_missing'})
   else:
    bad=[x for x in vals if x not in si]
    if bad:gap.append({'claim_id':cid,'gap':'statistics_reference_unresolved','ids':bad})
  if c.get('requires_figure') is True:
   vals=c.get('figure_ids') if isinstance(c.get('figure_ids'),list) else []
   if not vals:gap.append({'claim_id':cid,'gap':'figure_missing'})
   else:
    bad=[x for x in vals if x not in fi]
    if bad:gap.append({'claim_id':cid,'gap':'figure_reference_unresolved','ids':bad})
 for i,x in enumerate(evidence):
  if not isinstance(x,dict) or not all(isinstance(x.get(k),str) and x[k].strip() for k in ('evidence_id','quote','locator')):e.append(f'evidence_{i}_quote_locator_required')
 for i,x in enumerate(props):
  if not isinstance(x,dict) or not isinstance(x.get('proposal_id'),str) or not x['proposal_id'].strip() or not isinstance(x.get('rationale'),str) or not x['rationale'].strip() or not isinstance(x.get('design'),str) or not x['design'].strip():e.append(f'experiment_proposal_{i}_requires_id_rationale_design')
 out={'schema_version':'local-gap-review/1.0','challenge_id':CHALLENGE_ID,'status':'valid_local_structure' if not e else 'invalid_local_input','scope':'mechanical evidence-link/gap checks only; no scientific sufficiency judgement or experiment execution','claims_checked':len(claims),'gap_count':len(gap),'gaps':gap,'experiment_proposals_checked':len(props),'proposals_are_not_performed_experiments':True,'case_findings_claimed':False,'score':None,'validation_errors':e}
 for k in ('case_id','output_contract'):
  if k in p:out[k]=p[k]
 return out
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
