"""Offline DDS candidate selection. Source files are never written."""
import argparse
from collections import OrderedDict
from copy import deepcopy
import threading
import hashlib
import json
import pathlib
import os
import re
import tempfile
from dds import parse, COLOR, SRGB, NAMES, RAW, size
from quality import decode, encode_bc1, measure, alpha_kind, semantic_measure, encode_bc3, encode_bc4, encode_bc5
from cpu import encode_bcn
from ue5 import inventory

PROFILES={'quality':(.98,40.),'balanced':(.95,35.),'extreme':(.90,30.),'maximum':(.85,27.)}
NON_COLOR=re.compile(r'(^|[^a-z0-9])(normal|norm|nrm|n|mask|orm|rma|roughness|metallic|ao|height|displacement|ui|font|lut|specular|opacity|alpha|detail)([^a-z0-9]|$)',re.I)

# Protect concatenated map names too (e.g. ChairNORMALS, Metalness).
NON_COLOR_BASENAME=re.compile(r'normal|norm$|nrm$|rough|metal|specular|specu?$|occlusion|opacity|op$|transparen|transp$|mask|height|displacement|bump|gloss|refl|ref[0-9]+l$|depth|lightmap|shadowmap|alpha|emiss|glow|magic|logo|controller|godray|builtdata|subsurface|sub$|(?:^|_)(?:m|ao|n)$',re.I)

# Only explicit map names; never infer arbitrary channel packing.
NORMAL_MAP=re.compile(r'normal|norms?$|nrm$|(?:^|_)n$',re.I)
SCALAR_MAP=re.compile(r'roughness|rough$|metallic|metalness|occlusion|specular|specu?$|(?:^|_)(?:ao|orm|rma|roughness|metallic|specular)$',re.I)
COLOR_NAME=re.compile(r'diffuse|albedo|base[_ -]?colou?r|colou?r|(?:^|_)d$',re.I)
CRITICAL_MAP=re.compile(r'opacity|transparen|transp$|alpha|mask|height|displacement|bump|glow|emiss|lut|font|logo|reflection|lightmap|shadowmap|subsurface|depth|(?:^|/)(?:widgets|hud|ui)(?:/|$)',re.I)

def semantic_kind(name,fmt):
    stem=pathlib.PurePosixPath(name).stem
    if CRITICAL_MAP.search(name):return None
    if fmt in {28,87,83} and NORMAL_MAP.search(stem):return 'normal'
    if fmt in {28,87,71,74,77,80,83,98} and SCALAR_MAP.search(stem) and not NORMAL_MAP.search(stem):return 'scalar'
    return None


def _choose(data, name, max_size=2048, profile='balanced', allow_bc1=False, *, max_drop=None, adaptive=False, advanced=False, classic=False):
    original=parse(data,view=True)
    result={'format':NAMES[original.fmt],'width':original.width,'height':original.height,
            'before_bytes':original.payload_bytes,'after_bytes':original.payload_bytes,'saved_bytes':0}
    from dds import TYPED
    if original.fmt in TYPED:
        if adaptive and advanced and profile=='maximum':
            from universal import constant_channels
            candidate,metadata=constant_channels(original,name,data,result,max_size,max_drop)
            if candidate!=data:return candidate,metadata
        return data,dict(result,reason='typed surface requires a bit-exact constant across all mips')
    classified=semantic_kind(name,original.fmt) if adaptive else None
    if original.fmt in RAW and (not adaptive or (not classified and not COLOR_NAME.search(pathlib.PurePosixPath(name).stem)) or CRITICAL_MAP.search(name)):
        if adaptive and advanced and profile=='maximum' and allow_bc1:
            from coverage_opt import exact_raw
            exact=exact_raw(original,name,result['after_bytes'])
            method='coverage-raw-exact'
            if exact is None:
                exact=exact_raw(original,name,result['after_bytes'],bounded=True)
                method='coverage-raw-bounded'
            if exact:
                candidate,score=exact;parsed=parse(candidate)
                return candidate,dict(result,after_bytes=parsed.payload_bytes,saved_bytes=original.payload_bytes-parsed.payload_bytes,
                    output_format=NAMES[parsed.fmt],output_width=parsed.width,output_height=parsed.height,
                    method=method,metrics=score,mip_drop=0)
        return data,dict(result,reason='raw texture not explicitly confirmed as adaptive color')
    protected=original.fmt not in COLOR or (adaptive and CRITICAL_MAP.search(name)) or NON_COLOR.search(name) or NON_COLOR_BASENAME.search(pathlib.PurePosixPath(name).stem)
    semantic=classified if protected or original.fmt in RAW else None
    broaden=advanced and adaptive and profile=='maximum' and original.alpha_mode not in {2,4}
    explicit_color=bool(COLOR_NAME.search(pathlib.PurePosixPath(name).stem))
    coverage_only=broaden and not explicit_color and not classified
    def exact_candidate(current):
        if not broaden or not allow_bc1:return None
        from coverage_opt import exact_bc1
        return exact_bc1(original,name,current)
    if (protected and not semantic) or original.alpha_mode in {2,4}:
        if broaden:
            from coverage_opt import candidates, policy
            if not policy(name,original.fmt):return data,dict(result,reason='protected format, alpha semantics or filename')
            best=data
            exact=exact_candidate(result['after_bytes'])
            if exact:
                best,score=exact;parsed=parse(best)
                result.update(after_bytes=parsed.payload_bytes,saved_bytes=original.payload_bytes-parsed.payload_bytes,
                    output_format=NAMES[parsed.fmt],output_width=parsed.width,output_height=parsed.height,
                    method='coverage-bc1-exact',metrics=score,mip_drop=0)
            for candidate,score,method,drop in candidates(original,decode(original),name,max_size,profile,result['after_bytes'],max_drop=max_drop,classic=classic):
                parsed=parse(candidate)
                if parsed.payload_bytes<result['after_bytes']:
                    best=candidate
                    result.update(after_bytes=parsed.payload_bytes,saved_bytes=original.payload_bytes-parsed.payload_bytes,
                        output_format=NAMES[parsed.fmt],output_width=parsed.width,output_height=parsed.height,
                        method=method,metrics=score,mip_drop=drop)
            if best!=data:return best,result
        return data,dict(result,reason='protected format, alpha semantics or filename')
    min_ssim,min_psnr=PROFILES[profile]
    drops=[]
    for drop in range(1,len(original.levels)):
        if max(original.dimensions(drop-1))<=max_size or (max_drop is not None and drop>max_drop):break
        drops.append(drop)
    can_convert=allow_bc1 and not coverage_only and not semantic and original.fmt in ({74,75,77,78,98,99}|(RAW if adaptive else set()))
    channel_convert=adaptive and allow_bc1 and semantic and (original.fmt in {28,87,83} or (advanced and semantic=='scalar' and original.fmt in {77,98}))
    if not drops and not can_convert and not channel_convert and not advanced:return data,dict(result,reason='already within target or no removable mips')
    reference=decode(original)
    def accept(metrics):
        return metrics is not None and metrics['ssim']>=min_ssim and metrics['psnr_db']>=min_psnr and metrics['alpha_max_error']==0
    best=data
    def record(candidate,score,method,drop):
        nonlocal best
        parsed=parse(candidate)
        if parsed.payload_bytes>=result['after_bytes']:return
        best=candidate
        result.update(after_bytes=parsed.payload_bytes,saved_bytes=original.payload_bytes-parsed.payload_bytes,
                      output_format=NAMES[parsed.fmt],output_width=parsed.width,output_height=parsed.height,
                      method=method,metrics=score,mip_drop=drop)
    # Same-format search is independent of transcoding. Deepest passing wins.
    for drop in reversed(drops):
        image=decode(original,drop)
        score=semantic_measure(reference,image,semantic,profile) if semantic else measure(reference,image,min_psnr=min_psnr,exact_alpha=True)
        if accept(score):
            record(original.build(drop=drop),score,'semantic-mip' if semantic else 'mip-only',drop)
            break
    if channel_convert:
        # Only drop channels whose actual GPU values already equal the target
        # defaults in *every* original mip. Never infer packing or reconstruct Z.
        def channels_fit(target):
            for i in range(len(original.levels)):
                im=decode(original,i)
                if im.getchannel('A').getextrema()!=(255,255) or im.getchannel('B').getextrema()!=(0,0):
                    return False
                if target==80 and im.getchannel('G').getextrema()!=(0,0):return False
            return True
        for target in ([80,83] if semantic=='scalar' and original.fmt in RAW else [83] if original.fmt in RAW else [80] if semantic=='scalar' else []):
            if not channels_fit(target):continue
            verified={}
            for drop in reversed([0]+drops):
                if sum(size(*original.dimensions(i),target) for i in range(drop,len(original.levels)))>=result['after_bytes']:break
                try:
                    payloads=[]
                    for i in range(drop,len(original.levels)):
                        if i not in verified:
                            im=decode(original,i)
                            payload=encode_bc4(im) if target==80 else encode_bc5(im)
                            if original.fmt==83 and target==80:
                                payload=b''.join(original.levels[i][j:j+8] for j in range(0,len(original.levels[i]),16))
                            check=parse(original.build(i,target,[payload]))
                            score=semantic_measure(im,decode(check),semantic,profile)
                            if advanced and not accept(score):
                                alternative=encode_bcn(im,target)
                                if alternative is not None:
                                    trial=semantic_measure(im,decode(parse(original.build(i,target,[alternative]))),semantic,profile)
                                    if accept(trial):payload,score=alternative,trial
                            verified[i]=(payload,score)
                        payload,score=verified[i]
                        if not accept(score):break
                        payloads.append(payload)
                    if len(payloads)!=len(original.levels)-drop:continue
                    candidate=original.build(drop,target,payloads)
                    score=semantic_measure(reference,decode(parse(candidate)),semantic,profile)
                    if accept(score):
                        record(candidate,score,NAMES[target].lower()+('+mip' if drop else ''),drop)
                        break
                except (OSError,ValueError):
                    continue
    if can_convert:
        kinds=[alpha_kind(decode(original,i)) for i in range(len(original.levels))]
        # BC1 can preserve opaque/binary alpha only. Raw textures also get
        # a BC3 candidate, whose decoded alpha must match every source mip.
        targets=[]
        if 'continuous' not in kinds and ((adaptive and original.alpha_mode!=3) or all(k=='opaque' for k in kinds)):
            targets.append(72 if original.fmt in SRGB else 71)
        if original.fmt in RAW and (original.alpha_mode!=3 or all(k=='opaque' for k in kinds)):targets.append(78 if original.fmt in SRGB else 77)
        for target in targets:
            levels=[None]*len(kinds)
            def encoded(i):
                if levels[i] is None:
                    img=decode(original,i)
                    payload=(encode_bc1(img,binary=adaptive,bc3_payload=original.levels[i] if original.fmt in {77,78} else None)
                             if target in {71,72} else encode_bc3(img))
                    d=parse(original.build(i,target,[payload]))
                    m=measure(img,decode(d),min_psnr=min_psnr,exact_alpha=True)
                    if advanced and target in {71,72} and not accept(m) and kinds[i]=='opaque':
                        from advanced import refine_bc1
                        alternative=refine_bc1(img,payload)
                        if alternative!=payload:
                            alt=parse(original.build(i,target,[alternative]))
                            metric=measure(img,decode(alt),min_psnr=min_psnr,exact_alpha=True)
                            if accept(metric):payload,m=alternative,metric
                    if advanced and not accept(m):
                        alternative=encode_bcn(img,target,binary=adaptive)
                        if alternative is not None:
                            trial=measure(img,decode(parse(original.build(i,target,[alternative]))),min_psnr=min_psnr,exact_alpha=True)
                            if accept(trial):payload,m=alternative,trial
                    levels[i]=(payload,accept(m))
                return levels[i]
            for drop in reversed([0]+drops):
                if sum(size(*original.dimensions(i),target) for i in range(drop,len(kinds)))>=result['after_bytes']:break
                try:
                    retained=[encoded(i) for i in range(drop,len(kinds))]
                    if not all(ok for _,ok in retained):continue
                    candidate=original.build(drop,target,[payload for payload,_ in retained])
                    score=measure(reference,decode(parse(candidate)),min_psnr=min_psnr,exact_alpha=True)
                    if accept(score):
                        method=('bc1-binary-alpha' if 'binary' in kinds[drop:] else 'bc1') if target in {71,72} else 'bc3'
                        record(candidate,score,method+('+mip' if drop else ''),drop)
                        break
                except (OSError,ValueError):
                    continue
    if advanced and adaptive and max_drop is None:
        from advanced import candidates
        color=not protected and bool(COLOR_NAME.search(pathlib.PurePosixPath(name).stem))
        def assess(a,b):
            return semantic_measure(a,b,semantic,profile) if semantic else measure(a,b,min_psnr=min_psnr,exact_alpha=True)
        for candidate,score,method,drop in candidates(original,reference,max_size=max_size,profile=profile,
                allow_bc1=allow_bc1,semantic=semantic,color=color,measure=assess,accept=accept,current_bytes=result['after_bytes']):
            record(candidate,score,method,drop)
    exact=exact_candidate(result['after_bytes'])
    if exact:record(exact[0],exact[1],'coverage-bc1-exact',0)
    if broaden and (best==data or (not classic and result['after_bytes']>original.payload_bytes*.30
                                      and result.get('method')=='adaptive-resample')):
        from coverage_opt import candidates
        for candidate,score,method,drop in candidates(original,reference,name,max_size,profile,result['after_bytes'],max_drop=max_drop,classic=classic):
            record(candidate,score,method,drop)
    if best==data:result['reason']='no candidate passed quality gates'
    return best,result

# Small content-addressed in-process LRU. Never trusts a disk cache or
# persists game texture bytes. Every cooked hit still passes serialization
# and round-trip checks. Include every filename-derived decision in the key.
_CACHE=OrderedDict()
_CACHE_LOCK=threading.Lock()
_CACHE_BYTES=0
_CACHE_HITS=0
_CACHE_MISSES=0
_CACHE_LIMIT=32*1024**2
_CACHE_ENTRIES=512

def cache_stats():
    from diskcache import stats
    with _CACHE_LOCK:
        return dict(hits=_CACHE_HITS,misses=_CACHE_MISSES,entries=len(_CACHE),bytes=_CACHE_BYTES,**stats())

def choose(data, name, max_size=2048, profile='balanced', allow_bc1=False, *, max_drop=None, adaptive=False, advanced=False, classic=False):
    global _CACHE_BYTES,_CACHE_HITS,_CACHE_MISSES
    from multi_dds import is_multi, choose_multi
    if is_multi(data):
        return choose_multi(data,name,max_size,profile,adaptive=adaptive,advanced=advanced,max_drop=max_drop)
    stem=pathlib.PurePosixPath(name).stem
    policy=(bool(NON_COLOR.search(name)),bool(NON_COLOR_BASENAME.search(stem)),
            bool(CRITICAL_MAP.search(name)),bool(COLOR_NAME.search(stem)),
            bool(NORMAL_MAP.search(stem)),bool(SCALAR_MAP.search(stem)))
    from coverage_opt import policy as coverage_policy
    from universal import semantic
    if advanced and adaptive and profile=='maximum':
        policy+=(semantic(name,parse(data,view=True).fmt),)
    key=(hashlib.sha256(data).digest(),policy,coverage_policy(name,parse(data,view=True).fmt) if advanced and adaptive and profile=='maximum' else None,max_size,profile,allow_bc1,max_drop,adaptive,advanced,classic)
    with _CACHE_LOCK:
        hit=_CACHE.get(key)
        if hit is not None:
            _CACHE_HITS+=1;_CACHE.move_to_end(key)
            output,row,weight=hit
            return (data if output is None else output),deepcopy(row)
        _CACHE_MISSES+=1
    import diskcache
    persistent_key=diskcache.key('dds',key[1:],key[0])
    cached=diskcache.get(persistent_key)
    if cached is not None:
        parts,row=cached
        try:
            output=data if parts is None else parts['dds']
            before,after=parse(data,view=True),parse(output,view=True)
            if (row['before_bytes'],row['after_bytes'],row['saved_bytes'])!=(before.payload_bytes,after.payload_bytes,before.payload_bytes-after.payload_bytes) or after.payload_bytes>before.payload_bytes:
                raise ValueError('cache metric mismatch')
        except (KeyError,ValueError,TypeError):cached=None
    if cached is None:
        output,row=_choose(data,name,max_size,profile,allow_bc1,max_drop=max_drop,adaptive=adaptive,advanced=advanced,classic=classic)
        if advanced and adaptive and profile=='maximum':
            from universal import audit,refine
            if output==data and classic is not True:
                output,row=refine(data,name,row,allow_bc1,max_size,max_drop,classic)
            row.update(audit(parse(data,view=True),name))
        if output!=data and not classic and policy[3] and not any(policy[i] for i in (0,1,2,4,5)):
            from cpu import flip_error
            before=parse(data,view=True);after=parse(output,view=True)
            if max(before.width,before.height)<=1024:
                from dds import SRGB
                report=flip_error(decode(before),decode(after),srgb=before.fmt in SRGB)
                if report is not None:row.setdefault('metrics',{}).update(report)
        diskcache.put(persistent_key,row,None if output==data else {'dds':output})
    stored=None if output==data else output
    weight=(len(stored) if stored is not None else 0)+2048
    if weight<=2*1024**2:
        with _CACHE_LOCK:
            if key not in _CACHE:
                _CACHE[key]=(stored,deepcopy(row),weight);_CACHE_BYTES+=weight
                while _CACHE_BYTES>_CACHE_LIMIT or len(_CACHE)>_CACHE_ENTRIES:
                    _,(_,_,old)=_CACHE.popitem(last=False);_CACHE_BYTES-=old
    return output,row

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
    p.add_argument('--adaptive',action='store_true',help='experimental semantic mip and binary-alpha optimization')
    p.add_argument('--advanced',action='store_true',help='opt-in constant collapse and intermediate resolution candidates (also requires --adaptive)')
    p.add_argument('--ue5-inventory',action='store_true')
    a=p.parse_args(argv)
    if a.max_size<1 or not a.source.is_dir():p.error('valid source directory and positive size required')
    root=a.source.resolve()
    from diskcache import forbid_source
    forbid_source(root)
    out=a.output.resolve() if a.output else None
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
            new,row=choose(raw,str(rel),a.max_size,a.profile,a.allow_bc1,adaptive=a.adaptive,advanced=a.advanced)
            if out and new!=raw:write_new(out/rel,new,out)
            changed+=new!=raw;total+=row['saved_bytes']
            print(json.dumps({'file':str(rel),**row}))
        except (ValueError,OSError,NotImplementedError) as e:
            skipped+=1;print(json.dumps({'file':str(rel),'skipped':str(e)}))
    print(json.dumps({'summary':True,'changed_candidates':changed,'skipped':skipped,
                      'potential_gpu_payload_saved_bytes':total,'dry_run':out is None}))
    return 0
if __name__=='__main__':raise SystemExit(main())
