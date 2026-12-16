"""Offline DDS candidate selection. Source files are never written."""
import argparse
import json
import pathlib
import os
import re
import tempfile
from dds import parse, COLOR, SRGB, NAMES
from quality import decode, encode_bc1, measure
from ue5 import inventory

PROFILES={'quality':(.98,40.),'balanced':(.95,35.),'extreme':(.90,30.),'maximum':(.85,27.)}
NON_COLOR=re.compile(r'(^|[^a-z0-9])(normal|norm|nrm|n|mask|orm|rma|roughness|metallic|ao|height|displacement|ui|font|lut|specular|opacity|alpha|detail)([^a-z0-9]|$)',re.I)

# Protect concatenated map names too (e.g. ChairNORMALS, Metalness).
NON_COLOR_BASENAME=re.compile(r'normal|norm$|nrm$|rough|metal|specular|specu?$|occlusion|opacity|op$|transparen|transp$|mask|height|displacement|bump|gloss|refl|ref[0-9]+l$|depth|lightmap|shadowmap|alpha|emiss|glow|magic|logo|controller|godray|builtdata|subsurface|sub$|(?:^|_)(?:m|ao|n)$',re.I)

def choose(data, name, max_size=2048, profile='balanced', allow_bc1=False, *, max_drop=None):
    original=parse(data)
    result={'format':NAMES[original.fmt],'width':original.width,'height':original.height,
            'before_bytes':original.payload_bytes,'after_bytes':original.payload_bytes,'saved_bytes':0}
    if original.fmt not in COLOR or original.alpha_mode in {2,4} or NON_COLOR.search(name) or NON_COLOR_BASENAME.search(pathlib.PurePosixPath(name).stem):
        return data,dict(result,reason='protected format, alpha semantics or filename')
    min_ssim,min_psnr=PROFILES[profile]
    # Enumerate permitted drops without decoding any images; same-format
    # payload decreases monotonically, so the first passing deepest mip wins.
    drops=[]
    for drop in range(1,len(original.levels)):
        if max(original.dimensions(drop-1))<=max_size or (max_drop is not None and drop>max_drop):break
        drops.append(drop)
    if not drops and not allow_bc1:return data,dict(result,reason='already within target or no removable mips')
    reference=decode(original)
    def accept(metrics):
        return metrics is not None and metrics['ssim']>=min_ssim and metrics['psnr_db']>=min_psnr and metrics['alpha_max_error']==0
    best=data
    for drop in ([0]+drops if allow_bc1 else reversed(drops)):
        image=decode(original,drop)
        metrics=measure(reference,image,min_psnr=min_psnr,exact_alpha=True)
        if not accept(metrics): continue
        options=[(original.build(drop=drop),metrics,'mip-only')]
        if allow_bc1 and original.fmt in {74,75,77,78,98,99}:
            target=72 if original.fmt in SRGB else 71
            try:
                levels=[encode_bc1(decode(original,i)) for i in range(drop,len(original.levels))]
                candidate=original.build(drop,target,levels)
                check=parse(candidate)
                all_metrics=[measure(decode(original,drop+i),decode(check,i)) for i in range(len(levels))]
                combined=measure(reference,decode(check))
                if all(accept(m) for m in all_metrics) and accept(combined):
                    options.append((candidate,combined,'bc1'+('+mip' if drop else '')))
            except (OSError,ValueError):
                pass
        for candidate,score,method in options:
            parsed=parse(candidate)
            if parsed.payload_bytes<result['after_bytes']:
                best=candidate
                result.update(after_bytes=parsed.payload_bytes,
                    saved_bytes=original.payload_bytes-parsed.payload_bytes,
                    output_format=NAMES[parsed.fmt],output_width=parsed.width,output_height=parsed.height,
                    method=method,metrics=score,mip_drop=drop)
        if not allow_bc1 and best!=data:break
    if best==data:result['reason']='no candidate passed quality gates'
    return best,result

def write_new(path,data,root):
    # Reject existing output files and symlink components; publish only complete files.
    if not path.resolve().is_relative_to(root): raise ValueError('output escapes root')
    path.parent.mkdir(parents=True,exist_ok=True)
    if not path.resolve().is_relative_to(root): raise ValueError('output escapes root')
    if any(p.is_symlink() for p in (path,*path.parents) if p!=root and p.is_relative_to(root)):
        raise ValueError('symlink output path')
    fd,tmp=tempfile.mkstemp(dir=path.parent,prefix='.neurovram-')
    try:
        with os.fdopen(fd,'wb') as stream:
            stream.write(data);stream.flush();os.fsync(stream.fileno())
        os.link(tmp,path) # exclusive: never overwrite
    finally:
        os.unlink(tmp)

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('source',type=pathlib.Path)
    p.add_argument('--output',type=pathlib.Path)
    p.add_argument('--max-size',type=int,default=2048,help='target size; quality gate may retain higher resolution')
    p.add_argument('--profile',choices=PROFILES,default='balanced')
    p.add_argument('--allow-bc1',action='store_true',help='opt in ONLY for verified color DDS sets; external engine format metadata may require updates')
    p.add_argument('--ue5-inventory',action='store_true')
    a=p.parse_args(argv)
    if a.max_size<1 or not a.source.is_dir():p.error('valid source directory and positive size required')
    root=a.source.resolve();out=a.output.resolve() if a.output else None
    if out and (out==root or root in out.parents or out in root.parents):p.error('output must be separate from source')
    if a.ue5_inventory:
        for row in inventory(root):print(json.dumps(row))
        return 0
    total=0;changed=0;skipped=0
    for f in sorted(root.rglob('*')):
        if f.is_symlink() or not f.is_file() or f.suffix.lower()!='.dds':continue
        rel=f.relative_to(root)
        try:
            if not f.resolve().is_relative_to(root):raise ValueError('source escapes root')
            if f.stat().st_size>128*1024*1024:raise ValueError('file exceeds 128 MiB safety limit')
            raw=f.read_bytes()
            new,row=choose(raw,str(rel),a.max_size,a.profile,a.allow_bc1)
            if out and new!=raw:write_new(out/rel,new,out)
            changed+=new!=raw;total+=row['saved_bytes']
            print(json.dumps({'file':str(rel),**row}))
        except (ValueError,OSError,NotImplementedError) as e:
            skipped+=1;print(json.dumps({'file':str(rel),'skipped':str(e)}))
    print(json.dumps({'summary':True,'changed_candidates':changed,'skipped':skipped,
                      'potential_gpu_payload_saved_bytes':total,'dry_run':out is None}))
    return 0
if __name__=='__main__':raise SystemExit(main())
