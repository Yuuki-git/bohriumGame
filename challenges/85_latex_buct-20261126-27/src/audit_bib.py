#!/usr/bin/env python3
"""Conservative LaTeX/BibTeX key audit; never rewrites source."""
from __future__ import annotations
import argparse,json,os,re,stat,sys
from pathlib import Path
from typing import Any
CHALLENGE_ID='buct-20261126-27'
CITE=re.compile(r'\\(?:cite|citep|citet|citealp|citeauthor|citeyear)\s*(?:\[[^]]*\])?\s*\{([^{}]+)\}')
ENTRY=re.compile(r'@([A-Za-z]+)\s*\{\s*([^,\s]+)\s*,')
def audit(payload:Any)->dict[str,Any]:
 e=[]
 if not isinstance(payload,dict):return {'schema_version':'local-bib-audit/1.0','challenge_id':CHALLENGE_ID,'status':'invalid_local_input','errors':['object_required']}
 body=payload.get('latex_text');bib=payload.get('bib_text')
 if not isinstance(body,str) or not body.strip():e.append('latex_text_missing')
 if not isinstance(bib,str) or not bib.strip():e.append('bib_text_missing')
 cite_keys=[];entries=[]
 if isinstance(body,str):
  for m in CITE.finditer(body):cite_keys.extend(x.strip() for x in m.group(1).split(',') if x.strip())
 if isinstance(bib,str):entries=[{'type':m.group(1),'key':m.group(2),'line':bib.count('\n',0,m.start())+1} for m in ENTRY.finditer(bib)]
 bykey={};duplicates=[]
 for x in entries:
  if x['key'] in bykey:duplicates.append(x['key'])
  bykey.setdefault(x['key'],[]).append(x)
 cited=set(cite_keys);bkeys=set(bykey)
 result={'schema_version':'local-bib-audit/1.0','challenge_id':CHALLENGE_ID,'status':'valid_local_structure' if not e else 'invalid_local_input','scope':'literal key audit only; no bibliographic lookup or automatic correction','citation_keys_in_order':cite_keys,'bib_entries':entries,'undefined_citation_keys':sorted(cited-bkeys),'unused_bib_keys':sorted(bkeys-cited),'duplicate_bib_keys':sorted(set(duplicates)),'automatic_repairs':[],'errors':e,'case_findings_claimed':False,'score':None}
 for k in ('case_id','output_contract'):
  if k in payload:result[k]=payload[k]
 return result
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
  inp=Path(a.input).expanduser().resolve(strict=True);r=audit(json.loads(inp.read_text(encoding='utf-8')));text=json.dumps(r,ensure_ascii=False,indent=2)+'\n'
  if a.output:write_new(Path(a.output).expanduser(),text)
  else:sys.stdout.write(text)
 except (OSError,UnicodeError,json.JSONDecodeError,ValueError) as x:print(f'error: {type(x).__name__}: {x}',file=sys.stderr);return 2
 return 0 if r['status']=='valid_local_structure' else 2
if __name__=='__main__':raise SystemExit(main())
