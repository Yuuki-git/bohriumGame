#!/usr/bin/env python3
"""Convert an explicit structured table to booktabs LaTeX; no Word parser or inference."""
from __future__ import annotations
import argparse, json, os, stat, sys
from pathlib import Path
from typing import Any
CHALLENGE_ID='buct-20261126-26'
MAX_INPUT_BYTES=2*1024*1024

def escape_latex(value: Any) -> str:
    text=str(value)
    for old,new in [('\\','\\textbackslash{}'),('&','\\&'),('%','\\%'),('$','\\$'),('#','\\#'),('_','\\_'),('{','\\{'),('}','\\}'),('~','\\textasciitilde{}'),('^','\\textasciicircum{}')]:
        text=text.replace(old,new)
    return text

def validate(payload: Any) -> dict[str,Any]:
    errors=[]
    if not isinstance(payload,dict): return {'schema_version':'local-booktabs-report/1.0','challenge_id':CHALLENGE_ID,'status':'invalid_local_input','errors':['object_required']}
    table=payload.get('table')
    if not isinstance(table,dict): errors.append('table_object_required'); table={}
    if str(payload.get('source_format','')).lower() in {'doc','docx','word'}: errors.append('word_binary_requires_explicit_structured_mapping')
    headers=table.get('headers'); rows=table.get('rows'); units=table.get('units'); caption=table.get('caption'); label=table.get('label'); legend=table.get('significance_legend')
    if not isinstance(headers,list) or not headers or any(not isinstance(x,str) or not x.strip() for x in headers): errors.append('nonempty_string_headers_required')
    if not isinstance(rows,list): errors.append('rows_array_required'); rows=[]
    if not isinstance(units,list) or len(units)!=(len(headers) if isinstance(headers,list) else -1) or any(not isinstance(x,str) for x in units): errors.append('units_array_must_match_columns')
    if not isinstance(caption,str) or not caption.strip(): errors.append('caption_required')
    if not isinstance(label,str) or not label.strip(): errors.append('label_required')
    if not isinstance(legend,dict): errors.append('explicit_significance_legend_required')
    if isinstance(headers,list):
        for i,row in enumerate(rows):
            if not isinstance(row,list) or len(row)!=len(headers): errors.append(f'row_{i}_column_count_mismatch')
    result={'schema_version':'local-booktabs-report/1.0','challenge_id':CHALLENGE_ID,'status':'valid_local_structure' if not errors else 'invalid_local_input','scope':'structured-cell conversion only; no Word parsing, statistical interpretation, or significance inference','case_findings_claimed':False,'score':None,'validation_errors':errors}
    for key in ('case_id','output_contract'):
        if key in payload: result[key]=payload[key]
    if not errors: result['table_shape']={'columns':len(headers),'rows':len(rows)}
    return result

def to_booktabs(payload: dict[str,Any]) -> str:
    report=validate(payload)
    if report['status']!='valid_local_structure': raise ValueError(';'.join(report['validation_errors']))
    table=payload['table']; headers=table['headers']; rows=table['rows']; units=table['units']
    align='l'+'r'*(len(headers)-1)
    out=['% Generated from explicit structured cells; no values or significance meaning inferred.','\\begin{table}[htbp]','\\centering',f"\\caption{{{escape_latex(table['caption'])}}}",f"\\label{{{escape_latex(table['label'])}}}",f"\\begin{{tabular}}{{{align}}}",'\\toprule']
    out.append(' & '.join(escape_latex(x) for x in headers)+r' \\')
    out.append(' & '.join(escape_latex(x) for x in units)+r' \\')
    out.append('\\midrule')
    for row in rows: out.append(' & '.join(escape_latex(x) for x in row)+r' \\')
    out += ['\\bottomrule','\\end{tabular}']
    if table.get('table_note'): out.append(f"\\par\\smallskip\\textit{{{escape_latex(table['table_note'])}}}")
    out.append('\\end{table}')
    return '\n'.join(out)+'\n'

def _no_reparse(path:Path)->None:
    absolute=Path(os.path.abspath(str(path))); cur=Path(absolute.anchor)
    for part in absolute.parts[1:]:
        cur=cur/part
        try: info=cur.lstat()
        except FileNotFoundError: continue
        if stat.S_ISLNK(info.st_mode) or (getattr(info,'st_file_attributes',0)&0x400): raise ValueError(f'symlink_or_reparse_component:{cur}')

def write_new(path:Path,text:str)->None:
    out=Path(os.path.abspath(str(path)))
    if not out.parent.is_dir(): raise ValueError('output_parent_must_already_exist')
    _no_reparse(out.parent); _no_reparse(out)
    flags=os.O_WRONLY|os.O_CREAT|os.O_EXCL|getattr(os,'O_BINARY',0)|getattr(os,'O_NOFOLLOW',0)
    fd=os.open(out,flags,0o600)
    with os.fdopen(fd,'w',encoding='utf-8',newline='\n') as handle: handle.write(text)

def main(argv=None)->int:
    parser=argparse.ArgumentParser(description=__doc__); parser.add_argument('--input',required=True); parser.add_argument('--output'); parser.add_argument('--emit-tex',action='store_true'); args=parser.parse_args(argv)
    try:
        input_path=Path(args.input).expanduser().resolve(strict=True)
        if input_path.stat().st_size>MAX_INPUT_BYTES: raise ValueError('input_exceeds_2MiB_limit')
        payload=json.loads(input_path.read_text(encoding='utf-8')); report=validate(payload)
        if args.emit_tex and report['status']=='valid_local_structure': report['latex']=to_booktabs(payload)
        rendered=json.dumps(report,ensure_ascii=False,indent=2)+'\n'
        if args.output:
            output=Path(args.output).expanduser()
            if output.resolve(strict=False)==input_path: raise ValueError('refusing_to_overwrite_input')
            write_new(output,rendered)
        else: sys.stdout.write(rendered)
    except (OSError,UnicodeError,json.JSONDecodeError,ValueError) as exc:
        print(f'error: {type(exc).__name__}: {exc}',file=sys.stderr); return 2
    return 0 if report['status']=='valid_local_structure' else 2

if __name__=='__main__': raise SystemExit(main())
