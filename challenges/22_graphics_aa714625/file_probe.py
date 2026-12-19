"""Dependency-free magic and metadata probe for TIFF, PDF and EPS."""
from __future__ import annotations
import os, re, struct
from pathlib import Path

class ProbeError(ValueError):
    pass

TIFF_TYPES = {1:(1,'B'),2:(1,'s'),3:(2,'H'),4:(4,'I'),5:(8,'II'),6:(1,'b'),7:(1,'B'),8:(2,'h'),9:(4,'i'),10:(8,'ii'),11:(4,'f'),12:(8,'d')}
TAGS = {256:'width',257:'height',258:'bits_per_sample',259:'compression',262:'photometric',273:'strip_offsets',274:'orientation',277:'samples_per_pixel',278:'rows_per_strip',279:'strip_byte_counts',282:'x_resolution',283:'y_resolution',284:'planar_configuration',296:'resolution_unit',305:'software',317:'predictor',338:'extra_samples',339:'sample_format'}

def _read_tiff(path):
    size = os.path.getsize(path)
    if size < 8:
        raise ProbeError('truncated TIFF header')
    with open(path,'rb') as f:
        h=f.read(16)
        endian = {b'II':'<', b'MM':'>'}.get(h[:2])
        if not endian:
            raise ProbeError('invalid TIFF byte order')
        magic=struct.unpack(endian+'H',h[2:4])[0]
        if magic == 43:
            raise ProbeError('BigTIFF is not supported by the bundled parser')
        if magic != 42:
            raise ProbeError('invalid TIFF magic')
        offset=struct.unpack(endian+'I',h[4:8])[0]
        if offset < 8 or offset+2>size:
            raise ProbeError('invalid TIFF IFD offset')
        f.seek(offset); count=struct.unpack(endian+'H',f.read(2))[0]
        if count>4096 or offset+2+count*12+4>size:
            raise ProbeError('invalid TIFF IFD entry count')
        tags={}
        for _ in range(count):
            entry=f.read(12)
            tag,typ,n=struct.unpack(endian+'HHI',entry[:8])
            if typ not in TIFF_TYPES or n>10_000_000:
                continue
            unit,fmt=TIFF_TYPES[typ]
            length=unit*n
            raw=entry[8:8+length] if length<=4 else None
            if raw is None:
                off=struct.unpack(endian+'I',entry[8:12])[0]
                if off+length>size:
                    continue
                f.seek(off); raw=f.read(length)
                f.seek(offset+2+(_+1)*12)
            if len(raw)<length:
                continue
            if typ==2:
                value=raw.rstrip(b'\0').decode('ascii','replace')
            elif typ in (5,10):
                parts=struct.unpack(endian+fmt*n,raw)
                value=[(parts[i],parts[i+1]) for i in range(0,len(parts),2)]
            else:
                value=list(struct.unpack(endian+fmt*n,raw))
                if len(value)==1: value=value[0]
            tags[TAGS.get(tag,str(tag))]=value
        if not tags.get('width') or not tags.get('height'):
            raise ProbeError('TIFF has no valid image dimensions')
        if tags.get('compression') not in (1,2,3,4,5,6,7,8,32773,32946,34925,50000):
            raise ProbeError('unknown TIFF compression')
        return {'format':'TIFF','bytes':size,'byte_order':'little' if endian=='<' else 'big','tags':tags,
                'readable':'IFD_and_required_tags','deep_pixel_decode':'requires_Pillow'}

def inspect(path):
    path=Path(path)
    size=path.stat().st_size
    if size<=0:
        raise ProbeError('empty file')
    with path.open('rb') as f: header=f.read(64)
    if header[:4] in (b'II*\x00', b'MM\x00*', b'II+\x00', b'MM\x00+'):
        return _read_tiff(path)
    with path.open('rb') as f: start=f.read(min(size,1024*1024))
    if start.startswith(b'%PDF-'):
        with path.open('rb') as f:
            f.seek(max(0,size-65536)); tail=f.read()
        eof=b'%%EOF' in tail
        if not eof:
            raise ProbeError('PDF EOF marker absent')
        return {'format':'PDF','bytes':size,'header':start[:16].decode('ascii','replace'),
                'eof_marker':True,'deep_read_render':'requires_PyMuPDF'}
    if start.startswith(b'%!PS-Adobe') or start.startswith(b'%!PS'):
        text=start.decode('latin1','replace')
        m=re.search(r'^%%BoundingBox:\s*(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)',text,re.M)
        if not m:
            raise ProbeError('EPS bounding box absent from first 1 MiB')
        bb=[float(v) for v in m.groups()]
        if bb[2]<=bb[0] or bb[3]<=bb[1]:
            raise ProbeError('invalid EPS bounding box')
        return {'format':'EPS','bytes':size,'bounding_box_points':bb,'header':start[:24].decode('ascii','replace'),
                'deep_read_render':'requires_PostScript_interpreter'}
    raise ProbeError('file magic is not TIFF, PDF or EPS')
