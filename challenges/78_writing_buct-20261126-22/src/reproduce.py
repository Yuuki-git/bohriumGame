#!/usr/bin/env python3
"""Mechanical checks for a supplied abstract revision; performs no rewriting."""
from __future__ import annotations
import argparse, hashlib, json, os, re, stat, sys
from pathlib import Path
from typing import Any

CHALLENGE_ID='buct-20261126-22'
SCHEMA='local-abstract-revision-check/1.0'
DIGITS=re.compile(r'(?<![A-Za-z])\d+(?:[.,]\d+)*(?:\s?(?:%|°C|K|h|min|s|mg|g|mL|μL|MHz|kPa|MPa))?(?![A-Za-z])',re.I)

def _err(errors:list[dict[str,str]],code:str,path:str,message:str)->None:
    errors.append({'code':code,'path':path,'message':message})

def validate_payload(payload:Any)->dict[str,Any]:
    errors=[]
    if not isinstance(payload,dict):
        return {'schema_version':SCHEMA,'challenge_id':CHALLENGE_ID,'status':'invalid_local_input','validation_errors':[{'code':'object_required','path':'$','message':'Input must be an object.'}]}
    source=payload.get('source_text'); revised=payload.get('revised_text'); edits=payload.get('edit_notes')
    if not isinstance(source,str) or not source.strip(): _err(errors,'source_text_missing','source_text','Actual source abstract must be supplied; do not invent it.')
    if not isinstance(revised,str) or not revised.strip(): _err(errors,'revised_text_missing','revised_text','A local revision must be supplied by an authorized run.')
    if not isinstance(edits,list) or len(edits)!=5: _err(errors,'exactly_five_edit_notes_required','edit_notes','The task asks for five major edit rationales; do not fabricate them.')
    else:
        for i,item in enumerate(edits):
            p=f'edit_notes[{i}]'
            if not isinstance(item,dict): _err(errors,'edit_note_object_required',p,'Each edit note must be an object.'); continue
            for key in ('before','after','reason','source_span'):
                if not isinstance(item.get(key),str) or not item[key].strip(): _err(errors,'edit_note_field_required',f'{p}.{key}','Required source-grounded text is missing.')
            span=item.get('source_span')
            if isinstance(source,str) and isinstance(span,str) and span and span not in source:
                _err(errors,'source_span_not_verbatim',f'{p}.source_span','The stated span must occur verbatim in the supplied source.')
    source_numbers=DIGITS.findall(source) if isinstance(source,str) else []
    revised_numbers=DIGITS.findall(revised) if isinstance(revised,str) else []
    missing=[token for token in source_numbers if revised_numbers.count(token)<source_numbers[:].count(token)]
    declared=payload.get('required_numeric_tokens')
    if declared is not None:
        if not isinstance(declared,list) or any(not isinstance(x,str) for x in declared): _err(errors,'numeric_token_list_invalid','required_numeric_tokens','Must be an array of literal strings when supplied.')
        elif isinstance(revised,str):
            for i,token in enumerate(declared):
                if revised.count(token)<1: _err(errors,'declared_numeric_token_missing',f'required_numeric_tokens[{i}]','A caller-declared numeric token is absent from the revision.')
    result={'schema_version':SCHEMA,'challenge_id':CHALLENGE_ID,'status':'valid_local_structure' if not errors else 'invalid_local_input',
            'scope':'mechanical completeness/provenance checks only; not translation or semantic validation',
            'source_text_supplied':isinstance(source,str) and bool(source.strip()),'revision_supplied':isinstance(revised,str) and bool(revised.strip()),
            'edit_note_count':len(edits) if isinstance(edits,list) else None,'source_numeric_tokens':source_numbers,
            'numeric_tokens_not_preserved':missing,'case_findings_claimed':False,'score':None,'validation_errors':errors}
    for key in ('case_id','output_contract'):
        if key in payload: result[key]=payload[key]
    return result

def _reject_reparse(path:Path)->None:
    absolute=Path(os.path.abspath(str(path)));cur=Path(absolute.anchor)
    for part in absolute.parts[1:]:
        cur=cur/part
        try: info=cur.lstat()
        except FileNotFoundError: continue
        if stat.S_ISLNK(info.st_mode) or (getattr(info,'st_file_attributes',0)&0x0400): raise ValueError(f'symlink_or_reparse_component:{cur}')

def write_new(path:Path,text:str)->None:
    out=Path(os.path.abspath(str(path)))
    if not out.parent.is_dir(): raise ValueError('output_parent_must_already_exist')
    _reject_reparse(out.parent);_reject_reparse(out)
    flags=os.O_WRONLY|os.O_CREAT|os.O_EXCL|getattr(os,'O_BINARY',0)|getattr(os,'O_NOFOLLOW',0)
    fd=os.open(out,flags,0o600)
    with os.fdopen(fd,'w',encoding='utf-8',newline='\n') as f: f.write(text)

def main(argv=None)->int:
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--input',required=True);ap.add_argument('--output');args=ap.parse_args(argv)
    try:
        inp=Path(args.input).expanduser().resolve(strict=True);payload=json.loads(inp.read_text(encoding='utf-8'));report=validate_payload(payload);rendered=json.dumps(report,ensure_ascii=False,indent=2)+'\n'
        if args.output:
            out=Path(args.output).expanduser()
            if out.resolve(strict=False)==inp: raise ValueError('refusing_to_overwrite_input')
            write_new(out,rendered)
        else: sys.stdout.write(rendered)
    except (OSError,UnicodeError,json.JSONDecodeError,ValueError) as exc:
        print(f'error: {type(exc).__name__}: {exc}',file=sys.stderr);return 2
    return 0 if report['status']=='valid_local_structure' else 2
if __name__=='__main__': raise SystemExit(main())
