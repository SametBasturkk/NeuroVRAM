"""Read-only shared atlas mip preflight. Never infer UV or channel remaps."""
import numpy as np
from PIL import Image
from quality import decode
from coverage_opt import _strict


def assess_mip(d):
    if len(d.levels)<2 or d.fmt not in (71,77,87,61):
        return dict(reason='unsupported layout')
    def image(i):
        if d.fmt!=61:return decode(d,i)
        a=Image.frombytes('L',d.dimensions(i),bytes(d.levels[i]))
        zero=Image.new('L',a.size)
        return Image.merge('RGBA',(a,zero,zero,Image.new('L',a.size,255)))
    a=image(0)
    b=image(1)
    # Lighting coefficients are independent, not premultiplied transparency.
    up=Image.merge('RGBA',tuple(c.resize(a.size,Image.Resampling.BILINEAR) for c in b.split()))
    worst=np.zeros(4,dtype=np.int32)
    squares=np.zeros(4,dtype=np.int64)
    for y in range(0,a.height,64):
        box=(0,y,a.width,min(y+64,a.height))
        diff=np.asarray(a.crop(box),dtype=np.int32)-np.asarray(up.crop(box))
        worst=np.maximum(worst,np.abs(diff).max(axis=(0,1)))
        squares+=np.square(diff).sum(axis=(0,1),dtype=np.int64)
    result=dict(max_error=worst.tolist(),sse=squares.tolist(),top_bytes=len(d.levels[0]))
    if worst[3]:reason='alpha mismatch'
    elif max(worst[:3])>48:reason='channel outlier'
    elif _strict(a,up,'packed','maximum') is None:reason='packed quality'
    else:reason='needs atlas validation'
    return dict(result,reason=reason)


def atlas_preflight(d):
    """Estimate exact format opportunities without changing atlas UV or padding.

    Full decoded mip equality includes every visible border texel. Hidden
    block padding, baked-lighting shader semantics and chart UVs are not
    reconstructible here, so no atlas rewrite is authorized.
    """
    result=assess_mip(d)
    result.update(uv_padding_verified=False,exact_format_candidate_bytes=0)
    if d.fmt!=77 or d.alpha_mode in {2,4}:return result
    from quality import bc3_color_blocks
    from dds import parse
    for i,payload in enumerate(d.levels):
        a=decode(d,i)
        if a.getchannel('A').getextrema()!=(255,255):return result
        b=decode(parse(d.build(drop=i,fmt=71,levels=[bc3_color_blocks(payload)])))
        if a.tobytes()!=b.tobytes():return result
    result['exact_format_candidate_bytes']=d.payload_bytes//2
    return result
