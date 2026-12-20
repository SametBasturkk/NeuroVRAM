"""v0.13 Maximum-coverage candidates. Same-format only; no inferred channel loss.
Existing advanced candidates keep precedence. Every retained mip is compared
to its corresponding authored mip, and every discarded mip to the new top.
"""
import math
import re
import numpy as np
from PIL import Image
from dds import RAW, SRGB, BLOCK, size, parse
from quality import decode, measure, semantic_measure, alpha_kind, encode_bc1
from advanced import encode, resize_opaque, residual_resize
from cpu import encode_bcn, encode_hq, resample_hq, encode_extra, encode_icbc
from io import BytesIO

# These resources may carry non-texture-data semantics; never broaden them.
_FORBIDDEN = re.compile(r'opacity|transparen|transp$|alpha|height|displacement|bump|glow|emiss|lut|font|logo|reflection|refl|lightmap|shadowmap|subsurface|depth|builtdata|controller|godray|magic|(?:^|/)(?:widgets|hud|ui)(?:/|$)',re.I)
_PACKED = re.compile(r'mask|(?:^|_)(?:orm|rma|mra|arm|m|ao)$|rough|metal|occlusion|specular|specu?$|gloss',re.I)
_NORMAL = re.compile(r'normal|norms?$|nrm$|(?:^|_)n$',re.I)
_ENCODABLE = RAW|{71,72,74,75,77,78,80,83}

def policy(name, fmt):
    from pathlib import PurePosixPath
    stem=PurePosixPath(name).stem
    if _FORBIDDEN.search(name):return None
    if fmt not in _ENCODABLE and fmt not in {98,99}:return None
    if _NORMAL.search(stem):return 'normal' if fmt==83 else 'packed'
    if _PACKED.search(stem) or fmt in {80,83}:return 'packed'
    return 'generic'

def _strict(reference,candidate,kind,profile):
    """All channels retained, exact alpha, no changes to binary material masks.
    Unknown/packed maps also get per-channel PSNR and outlier gates.
    """
    if candidate.size!=reference.size:
        candidate=candidate.resize(reference.size,Image.Resampling.BILINEAR)
    if kind=='normal':
        score=semantic_measure(reference,candidate,'normal',profile)
        if score is None:return None
    elif kind=='packed':
        score=semantic_measure(reference,candidate,'scalar',profile)
        if score is None:return None
    else:
        score=measure(reference,candidate,min_psnr=27.,exact_alpha=True)
        if score is None or score['ssim']<.85:return None
    # Guard individual channels, and enforce binary packed-channel equality
    # rather than treating discrete masks as continuous color.
    w,h=reference.size
    binary=[lo in (0,255) and hi in (0,255) for lo,hi in reference.getextrema()[:3]]
    count=np.zeros(3,np.int64);squared=np.zeros(3,np.float64)
    for y in range(0,h,128):
        box=(0,y,w,min(h,y+128))
        a=np.asarray(reference.crop(box),dtype=np.int32)[:,:,:3]
        b=np.asarray(candidate.crop(box),dtype=np.int32)[:,:,:3]
        delta=a-b
        squared+=np.square(delta).sum(axis=(0,1),dtype=np.int64)
        if kind=='packed':
            for k in range(3):
                if binary[k] and np.any((a[:,:,k]!=0)&(a[:,:,k]!=255)):binary[k]=False
                if np.any(delta[:,:,k]):count[k]+=1
    if kind=='packed' and any(x and y for x,y in zip(binary,count)):return None
    psnr=[99. if e==0 else 10*math.log10(65025*w*h/e) for e in squared]
    if min(psnr)<27.:return None
    score['min_channel_psnr_db']=min(psnr)
    return score

def _encode(image,fmt):
    if fmt in {71,72}:return encode_bc1(image,binary=True)
    if fmt in {74,75}:
        buf=BytesIO();image.save(buf,format='DDS',pixel_format='DXT3')
        return parse(buf.getvalue()).levels[0]
    if fmt in {98,99}:
        payload=encode_hq(image,fmt)
        if payload is None:raise ValueError("BC7 encoder unavailable")
        return payload
    return encode(image,fmt)

def candidates(original, reference, name, max_size, profile, current_bytes, max_drop=None, *, classic=False):
    """Try a bounded series, with closest-to-target candidates first.
    Preserve non-opaque alpha exactly, including every authored mip.
    """
    kind=policy(name,original.fmt)
    if profile!='maximum' or kind is None or original.alpha_mode in {2,4}:return
    if max(reference.size)<=max_size:return
    fmt=original.fmt
    # Existing mips, including authored mips for previously protected maps.
    top_cache={0:reference}
    def src(i):
        if i not in top_cache:top_cache[i]=decode(original,i)
        return top_cache[i]
    def check_top(candidate,i):
        score=_strict(reference,candidate,kind,profile)
        if score is None:return None
        for skipped in range(1,i):
            if _strict(src(skipped),candidate,kind,profile) is None:return None
        return score
    # Avoid holding decoded full mip chains: cache only the top and a skipped
    # mip if necessary; the total chain is bounded by one third of mip zero.
    drops=[i for i in range(1,len(original.levels)) if max(original.dimensions(i-1))>max_size and (max_drop is None or i<=max_drop)]
    for i in reversed(drops):
        cost=sum(map(len,original.levels[i:]))
        if cost>=current_bytes:continue
        score=check_top(src(i),i)
        if score is not None:
            yield original.build(drop=i),score,'coverage-mip',i
            current_bytes=cost
            break
    if max_drop is not None or fmt not in _ENCODABLE|{98,99}:return
    # Ratios close to 1.0 recover detailed images that fail coarse 0.625/0.75.
    # For one-mip textures allow half size without assuming a generated mip.
    # Cap total work, prioritize top-level modest reduction on fine detail.
    choices=[]
    for i in range(min(len(original.levels),3)):
        w,h=original.dimensions(i)
        if max(w,h)<=max_size:break
        ratios=(.5,.625,.75,.875,.9375,.96875) if i==0 else (.75,.875)
        if classic is not True and i==0:ratios+=(.8125,.90625)
        if not classic and i==0:ratios+=(.5625,.6875,.84375,.984375)
        for ratio in ratios:
            x,y=max(4,round(w*ratio)),max(4,round(h*ratio))
            if x>w or y>h or (x,y)==(w,h):continue
            count=min(len(original.levels)-i,max(x,y).bit_length())
            cost=sum(size(max(1,x>>m),max(1,y>>m),fmt) for m in range(count))
            if cost<current_bytes:choices.append((cost,i,x,y,count))
    # Preserve one axis for directional detail. Keep the entire authored
    # chain and use block-aligned extents on the reduced axis.
    w,h=original.dimensions(0)
    axes=() if classic is True else (.625,.75,.875,.9375)
    if not classic:axes+=(.5,.6875,.8125,.96875)
    if not classic and fmt==83:
        axes+=(.984375,.9921875)
    for ratio in axes:
        for x,y in ((max(4,round(w*ratio/4)*4),h),(w,max(4,round(h*ratio/4)*4))):
            count=len(original.levels)
            if x>w or y>h or (x,y)==(w,h) or count>max(x,y).bit_length():continue
            cost=sum(size(max(1,x>>m),max(1,y>>m),fmt) for m in range(count))
            if cost<current_bytes:choices.append((cost,0,x,y,count))
    # More than one choice can pass, choose the cheapest; retain old best.
    for cost,i,x,y,count in sorted(set(choices)):
        if cost>=current_bytes:continue
        payloads=[];top_score=None
        try:
            for m in range(count):
                reference_mip=src(i+m);dim=(max(1,x>>m),max(1,y>>m))
                if dim==reference_mip.size:
                    # One-axis reductions converge in the mip tail. Preserve
                    # the authored blocks, including their original padding.
                    payloads.append(original.levels[i+m])
                    continue
                # Nonopaque textures may only pass if decoded alpha is exact.
                # Do not use nonlinear color resampling for packed maps.
                alpha=reference_mip.getchannel('A')
                if alpha.getextrema()==(255,255):
                    im=resize_opaque(reference_mip,dim,fmt in SRGB and kind=='generic')
                else:
                    # Independent RGB/A filtering preserves hidden RGB rather
                    # than premultiplying it. Acceptance still requires exact
                    # reconstructed alpha, so coverage-changing edits fail.
                    if fmt in {80,83}:break
                    rgb=reference_mip.copy();rgb.putalpha(255)
                    im=resize_opaque(rgb,dim,fmt in SRGB and kind=='generic')
                    im.putalpha(alpha.resize(dim,Image.Resampling.NEAREST if alpha_kind(reference_mip)=='binary' else Image.Resampling.BILINEAR))
                    if fmt in {71,72} and alpha_kind(im)=='continuous':break
                # Avoid encoding an entire rejected candidate when exact
                # alpha reconstruction is already impossible for raw data.
                if fmt in RAW and im.getchannel('A').resize(reference_mip.size,Image.Resampling.BILINEAR).tobytes()!=alpha.tobytes():break
                payload=_encode(im,fmt)
                def evaluate(p):
                    restored=decode(parse(original.build(fmt=fmt,levels=[p],dimensions=dim)))
                    local=_strict(reference_mip,restored,kind,profile)
                    top=(local if i==0 else check_top(restored,i)) if m==0 and local is not None else None
                    return local is not None and (m!=0 or top is not None),top
                ok,top=evaluate(payload)
                if not ok:
                    alternate=encode_bcn(im,fmt,binary=True)
                    if alternate is not None:
                        ok,top=evaluate(alternate)
                        if ok:payload=alternate
                        elif (not classic and alternate!=payload and max(dim)<=(2048 if fmt==83 else 1024)
                              and min(dim)>=8 and x*y>=w*h*.75 and alpha.getextrema()==(255,255)):
                            mixed=mix_blocks(original,im,payload,alternate)
                            if mixed is not None:
                                ok,top=evaluate(mixed)
                                if ok:payload=mixed
                            if not ok and fmt==83:
                                split=mix_blocks(original,im,payload,alternate,split_bc5=True)
                                if split is not None and split!=mixed:
                                    ok,top=evaluate(split)
                                    if ok:payload=split
                if not ok and not classic and max(dim)<=2048 and x*y>=w*h*.5:
                    hq=encode_hq(im,fmt)
                    if hq is not None:
                        ok,top=evaluate(hq)
                        if ok:payload=hq
                        elif fmt in {71,72,77,78,80,83}:
                            mixed=mix_blocks(original,im,payload,hq,split_bc5=fmt==83)
                            if mixed is not None:
                                ok,top=evaluate(mixed)
                                if ok:payload=mixed
                if not ok and not classic and max(dim)<=2048 and x*y>=w*h*.75:
                    extra=encode_extra(im,fmt)
                    if extra is not None:
                        ok,top=evaluate(extra)
                        if ok:payload=extra
                        elif fmt in {71,72,77,78,80,83}:
                            mixed=mix_blocks(original,im,payload,extra,split_bc5=fmt==83)
                            if mixed is not None:
                                ok,top=evaluate(mixed)
                                if ok:payload=mixed
                if not ok and not classic and fmt in {71,72} and max(dim)<=1024 and x*y>=w*h*.75:
                    icbc=encode_icbc(im,fmt)
                    if icbc is not None:
                        ok,top=evaluate(icbc)
                        if ok:payload=icbc
                        else:
                            mixed=mix_blocks(original,im,payload,icbc)
                            if mixed is not None:
                                ok,top=evaluate(mixed)
                                if ok:payload=mixed
                # Try additional filters for difficult detail. Keep alpha
                # and all existing metrics; cap work on large surfaces.
                if not ok and not classic and alpha.getextrema()[0]==alpha.getextrema()[1] and max(dim)<=2048 and x*y>=w*h*.75:
                    for kernel in (Image.Resampling.BICUBIC,Image.Resampling.BOX,Image.Resampling.BILINEAR,"mitchell","catmullrom"):
                        # Filter RGB independently for constant non-opaque alpha.
                        base=reference_mip
                        if alpha.getextrema()!=(255,255):
                            base=reference_mip.copy()
                            base.putalpha(255)
                        if isinstance(kernel,str):
                            filtered=resample_hq(base,dim,fmt in SRGB and kind=='generic',filter_id=5 if kernel=='mitchell' else 4)
                            if filtered is None:continue
                        else:
                            filtered=resize_opaque(base,dim,fmt in SRGB and kind=='generic',resample=kernel)
                        if alpha.getextrema()!=(255,255):
                            filtered.putalpha(alpha.getextrema()[0])
                        candidate=_encode(filtered,fmt)
                        ok,top=evaluate(candidate)
                        if not ok:
                            hq=encode_hq(filtered,fmt)
                            if hq is not None:
                                ok,top=evaluate(hq)
                                if ok:candidate=hq
                        if ok:
                            payload=candidate
                            break
                if not ok and not classic and kind in {'normal','packed'} and fmt not in SRGB and max(reference_mip.size)<=2048 and x*y>=w*h*.75 and alpha.getextrema()[0]==alpha.getextrema()[1]:
                    filtered=residual_resize(reference_mip,dim)
                    for candidate in (_encode(filtered,fmt),encode_hq(filtered,fmt)):
                        if candidate is None:continue
                        ok,top=evaluate(candidate)
                        if ok:
                            payload=candidate
                            break
                if not ok:break
                if m==0:top_score=top
                payloads.append(payload)
            if len(payloads)!=count:continue
            # A truncated authored tail may differ from the last retained mip.
            last=decode(parse(original.build(fmt=fmt,levels=[payloads[-1]],dimensions=(max(1,x>>(count-1)),max(1,y>>(count-1))))))
            if any(_strict(src(j),last,kind,profile) is None for j in range(i+count,len(original.levels))):continue
            yield original.build(fmt=fmt,levels=payloads,dimensions=(x,y)),top_score,'coverage-resample',i
            return
        except (ValueError,OSError,NotImplementedError):continue

def exact_bc1(original, name, current_bytes):
    """BC3 four-color blocks can become BC1 without perceptual channel loss
    when *all* alpha is opaque or binary. Require decoded RGB equality (one LSB
    tolerance for BC decoder rounding), retain every authored mip.
    """
    if original.fmt not in {77,78} or original.alpha_mode in {2,4} or not policy(name,original.fmt):return None
    target=72 if original.fmt==78 else 71
    if sum(size(*original.dimensions(i),target) for i in range(len(original.levels)))>=current_bytes:return None
    from quality import bc3_color_blocks
    payloads=[];top=None
    for i in range(len(original.levels)):
        reference=decode(original,i)
        kind=alpha_kind(reference)
        if kind=='continuous':return None
        payload=bc3_color_blocks(original.levels[i]) if kind=='opaque' else encode_bc1(reference,binary=True,bc3_payload=original.levels[i])
        restored=decode(parse(original.build(i,target,[payload])))
        w,h=reference.size
        for y in range(0,h,128):
            box=(0,y,w,min(h,y+128))
            a=np.asarray(reference.crop(box),dtype=np.int16)
            b=np.asarray(restored.crop(box),dtype=np.int16)
            if np.abs(a-b).max()>1 or np.any(a[:,:,3]!=b[:,:,3]):return None
        if i==0:top=measure(reference,restored,exact_alpha=True)
        payloads.append(payload)
    return original.build(fmt=target,levels=payloads),top


def exact_raw(original,name,current_bytes,*,bounded=False):
    """Try raw RGBA/BGRA -> BC with no inferred channels and all-mip
    alpha equality. Only 1 RGB LSB allowed; explicitly protected resources
    remain untouched even when compression would be possible.
    """
    if original.fmt not in RAW or original.alpha_mode in {2,4} or not policy(name,original.fmt):return None
    from quality import alpha_kind,encode_bc1,encode_bc3
    targets=(72,78) if original.fmt in SRGB else (71,77)
    for target in targets:
        if sum(size(*original.dimensions(i),target) for i in range(len(original.levels)))>=current_bytes:continue
        payloads=[];top=None
        for i in range(len(original.levels)):
            ref=decode(original,i)
            if target in {71,72} and alpha_kind(ref)=='continuous':break
            def verify(payload):
                restored=decode(parse(original.build(i,target,[payload])))
                w,h=ref.size
                sums=np.zeros(3,np.int64);binary=[True]*3;changed=[False]*3
                for y in range(0,h,128):
                    box=(0,y,w,min(h,y+128))
                    a=np.asarray(ref.crop(box),dtype=np.int16);b=np.asarray(restored.crop(box),dtype=np.int16)
                    if np.abs(a-b).max()>(8 if bounded else 1) or np.any(a[:,:,3]!=b[:,:,3]):return None
                    if bounded:
                        delta=a[:,:,:3].astype(np.int32)-b[:,:,:3]
                        sums+=np.square(delta).sum(axis=(0,1),dtype=np.int64)
                        for k in range(3):
                            binary[k]=binary[k] and not np.any((a[:,:,k]!=0)&(a[:,:,k]!=255))
                            changed[k]=changed[k] or bool(np.any(delta[:,:,k]))
                if bounded:
                    score=measure(ref,restored,exact_alpha=True,min_psnr=40.)
                    if score is None or score['ssim']<.98 or score['psnr_db']<40.:return None
                    kind=policy(name,original.fmt)
                    if kind in {'packed','normal'} and _strict(ref,restored,kind,'quality') is None:return None
                    if np.any(sums/(w*h)>65025*1e-4):return None
                    if kind=='packed' and any(a and b for a,b in zip(binary,changed)):return None
                return restored
            payload=encode_bc1(ref,binary=True) if target in {71,72} else encode_bc3(ref)
            restored=verify(payload)
            if restored is None:
                alternate=encode_bcn(ref,target,binary=True)
                if alternate is not None:
                    restored=verify(alternate)
                    if restored is not None:payload=alternate
            if restored is None:
                hq=encode_hq(ref,target)
                if hq is not None:
                    restored=verify(hq)
                    if restored is not None:payload=hq
            if restored is None:
                icbc=encode_icbc(ref,target)
                if icbc is not None:
                    restored=verify(icbc)
                    if restored is not None:payload=icbc
            if restored is None:break
            if i==0:top=measure(ref,restored,exact_alpha=True)
            payloads.append(payload)
        if len(payloads)==len(original.levels):
            return original.build(fmt=target,levels=payloads),top
    return None


def mix_blocks(original, image, first, second, *, split_bc5=False):
    """Select whole BC blocks by decoded error, never interpolate bitstreams.

    Bound temporary pixel differences to 64 rows. The final selection must
    still pass all quality gates against the authored texture.
    """
    fmt=original.fmt
    if split_bc5 and fmt!=83:
        raise ValueError("independent selectors require BC5 UNORM")
    stride=8 if split_bc5 else BLOCK[fmt]
    w,h=image.size
    from cpu import block_errors
    def errors(data):
        decoded=decode(parse(original.build(fmt=fmt,levels=[data],dimensions=(w,h))))
        result=[]
        for y in range(0,h,64):
            box=(0,y,w,min(y+64,h))
            a,b=np.asarray(image.crop(box)),np.asarray(decoded.crop(box))
            if split_bc5:
                # Two independent BC4 streams per block. Ignore edge padding.
                delta=a[:,:,:2].astype(np.int32)-b[:,:,:2]
                sq=np.pad(delta*delta,((0,-len(delta)%4),(0,-w%4),(0,0)))
                result.append(sq.reshape(-1,4,(w+3)//4,4,2).sum((1,3)).ravel())
            else:
                result.append(block_errors(a,b).ravel())
        return np.concatenate(result)
    use_second=errors(second)<errors(first)
    if not use_second.any() or use_second.all():return None
    out=np.frombuffer(first,np.uint8).reshape(-1,stride).copy()
    out[use_second]=np.frombuffer(second,np.uint8).reshape(-1,stride)[use_second]
    return out.tobytes()
