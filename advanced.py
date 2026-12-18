"""Opt-in v0.10 candidates: exact constant maps and intermediate resize/BCn.
No custom GPU codec. The original mip chain supplies each reference mip.
Only explicitly classified textures with opaque alpha can use resampling.
"""
import math
import numpy as np
from PIL import Image
from dds import parse, size, RAW, SRGB, BLOCK
from quality import decode, encode_bc1, encode_bc3, encode_bc4, encode_bc5
from cpu import encode_bcn

def resize_opaque(image, dimensions, srgb=False, *, resample=Image.Resampling.LANCZOS):
    if image.size == dimensions: return image
    if not srgb:
        return image.resize(dimensions,resample)
    # Resample color in linear light; alpha is known opaque.
    channels=[]
    for channel in ('R','G','B'):
        x=np.asarray(image.getchannel(channel),dtype=np.float32)/255
        x=np.where(x<=.04045,x/12.92,((x+.055)/1.055)**2.4)
        x=np.asarray(Image.fromarray(x).resize(dimensions,resample))
        x=np.clip(x,0,1)
        y=np.where(x<=.0031308,x*12.92,1.055*x**(1/2.4)-.055)
        channels.append(Image.fromarray(np.rint(y*255).astype(np.uint8)))
    return Image.merge('RGBA',(*channels,Image.new('L',dimensions,255)))

def encode(image,fmt):
    if fmt in RAW:
        return image.tobytes('raw','BGRA' if fmt in {87,91} else 'RGBA')
    if fmt in {71,72}:return encode_bc1(image)
    if fmt in {77,78}:return encode_bc3(image)
    if fmt==80:return encode_bc4(image)
    if fmt==83:return encode_bc5(image)
    raise ValueError('no v0.10 encoder for format')

def candidates(original,reference,*,max_size,profile,allow_bc1,semantic,color,measure,accept,current_bytes):
    """Yield verified smaller candidates (payload, quality, method, source mip).
    Constant collapse is exact across *all* decoded mips. Intermediate sizes
    use each corresponding original mip, never silently replace authored mips
    with a chain generated solely from mip zero. Limit candidate count.
    """
    if not (semantic or color):return
    if reference.getchannel('A').getextrema()!=(255,255):return
    if min(reference.size)>=4 and max(reference.size)>4:
        extrema=reference.getextrema()
        if all(lo==hi for lo,hi in extrema):
            # Preserve actual constant color and format using the original
            # compressed block (works even without a BC7 encoder).
            if all(decode(original,i).getextrema()==extrema for i in range(1,len(original.levels))):
                w,h=reference.size;g=math.gcd(w,h)
                factor=math.ceil(4/min(w//g,h//g))
                dims=(w//g*factor,h//g*factor)
                if dims[0]<=w and dims[1]<=h and size(*dims,original.fmt)<current_bytes:
                    if original.fmt in RAW:
                        block=Image.new('RGBA',dims,reference.getpixel((0,0))).tobytes('raw','BGRA' if original.fmt in {87,91} else 'RGBA')
                    else:block=bytes(original.levels[0][:BLOCK[original.fmt]])*((dims[0]+3)//4)*((dims[1]+3)//4)
                    candidate=original.build(levels=[block],dimensions=dims)
                    restored=decode(parse(candidate))
                    if restored.getextrema()==extrema:
                        score=measure(reference,restored)
                        if accept(score):
                            yield candidate,score,'constant-exact',0
                            return
    # Explicitly named color and supported scalar/normal formats only.
    # Avoid nonopaque mip alpha, which would require coverage-aware filters.
    if max(reference.size)<=max_size:return
    if any(decode(original,i).getchannel('A').getextrema()!=(255,255) for i in range(1,len(original.levels))):return
    formats=[]
    if original.fmt in RAW or original.fmt in {71,72,77,78,80,83}:formats.append(original.fmt)
    if color and allow_bc1 and original.fmt in {74,75,77,78,98,99,*RAW}:
        formats.append(72 if original.fmt in SRGB else 71)
        if original.fmt in RAW:formats.append(78 if original.fmt in SRGB else 77)
    # Enumerate intermediate sizes at every mip down to the target. Keep
    # original aspect ratio as closely as integral dimensions permit.
    choices=[]
    for i in range(len(original.levels)):
        w,h=original.dimensions(i)
        if max(w,h)<=max_size:break
        for ratio in (.625,.75):
            x,y=max(1,round(w*ratio)),max(1,round(h*ratio))
            if (x,y)==(w,h) or min(x,y)<4:continue
            count=min(len(original.levels)-i,max(x,y).bit_length())
            for fmt in set(formats):
                cost=sum(size(max(1,x>>m),max(1,y>>m),fmt) for m in range(count))
                if cost<current_bytes:choices.append((cost,i,x,y,count,fmt))
    # Cheapest first; gate the top mip before encoding the rest. Bounded
    # candidate count keeps worst-case cost manageable; always retain old best.
    ordered=sorted(set(choices))
    if len(ordered)>12:
        ordered=[ordered[round(k*(len(ordered)-1)/11)] for k in range(12)]
    for cost,i,x,y,count,fmt in ordered:
        try:
            payloads=[]
            top_score=None
            for m in range(count):
                src=decode(original,i+m)
                dimensions=(max(1,x>>m),max(1,y>>m))
                image=resize_opaque(src,dimensions,original.fmt in SRGB)
                # Preserve existing encoder as first candidate; native BCn
                # gives a second independent quality-gated encoding option.
                payload=encode(image,fmt)
                def evaluate(payload):
                    decoded=decode(parse(original.build(fmt=fmt,levels=[payload],dimensions=dimensions)))
                    score=measure(src,decoded)
                    top=measure(reference,decoded) if m==0 and accept(score) else None
                    return accept(score) and (m!=0 or accept(top)),top
                ok,top=evaluate(payload)
                if not ok:
                    alternative=encode_bcn(image,fmt)
                    if alternative is not None:
                        ok,top=evaluate(alternative)
                        if ok:payload=alternative
                if not ok:break
                if m==0:top_score=top
                payloads.append(payload)
            if len(payloads)!=count:continue
            candidate=original.build(fmt=fmt,levels=payloads,dimensions=(x,y))
            yield candidate,top_score,'hybrid-resample' if fmt!=original.fmt else 'adaptive-resample',i
            return
        except (ValueError,OSError,NotImplementedError):
            continue

def refine_bc1(image,baseline):
    """Improve opaque BC1 endpoints using a bounded vectorized least-squares
    fit. Keep baseline blocks when the RGB error estimate does not improve;
    the normal decoded perceptual gate remains mandatory for publication.
    """
    if image.getchannel('A').getextrema()!=(255,255):return baseline
    w,h=image.size;bw=(w+3)//4;bh=(h+3)//4
    rgba=np.asarray(image)
    output=np.frombuffer(baseline,dtype=np.uint8).reshape(-1,8).copy()
    def rgb565(c):
        r=(c>>11)&31;g=(c>>5)&63;b=c&31
        return np.stack(((r<<3)|(r>>2),(g<<2)|(g>>4),(b<<3)|(b>>2)),axis=-1).astype(np.float32)
    def quant(v):
        q=np.rint(np.clip(v,0,255)*np.array([31,63,31],np.float32)/255).astype(np.uint16)
        return (q[:,0]<<11)|(q[:,1]<<5)|q[:,2]
    def palette(a,b):
        x,z=rgb565(a),rgb565(b)
        return np.stack((x,z,np.floor((2*x+z)/3),np.floor((x+2*z)/3)),axis=1)
    coeff=np.array([1.,0.,2/3,1/3],np.float32)
    for y in range(0,bh,32):
        n=min(32,bh-y)
        pix=rgba[y*4:min(h,(y+n)*4),:,:3]
        pix=np.pad(pix,((0,n*4-len(pix)),(0,bw*4-w),(0,0)),mode='edge')
        pix=pix.reshape(n,4,bw,4,3).transpose(0,2,1,3,4).reshape(-1,16,3).astype(np.float32)
        blocks=output[y*bw:(y+n)*bw]
        a=blocks[:,0].astype(np.uint16)|(blocks[:,1].astype(np.uint16)<<8)
        b=blocks[:,2].astype(np.uint16)|(blocks[:,3].astype(np.uint16)<<8)
        # For equal/reversed endpoints, retain baseline (three-color mode).
        valid=a>b
        if not valid.any():continue
        oldidx=(blocks[:,4:].copy().view('<u4').reshape(-1,1)>>(2*np.arange(16,dtype=np.uint32)))&3
        oldpal=palette(a,b)
        olderr=np.square(pix-oldpal[np.arange(len(pix))[:,None],oldidx]).sum(axis=(1,2))
        besterr=olderr.copy()
        aa,bb=a.copy(),b.copy()
        for _ in range(2):
            pal=palette(aa,bb)
            idx=np.square(pix[:,:,None,:]-pal[:,None,:,:]).sum(axis=-1).argmin(axis=-1)
            t=coeff[idx];u=1-t
            tt=np.sum(t*t,axis=1);uu=np.sum(u*u,axis=1);tu=np.sum(t*u,axis=1)
            determinant=tt*uu-tu*tu
            ok=valid&(determinant>1e-5)
            denom=np.maximum(determinant,1e-5)[:,None]
            tp=np.sum(t[:,:,None]*pix,axis=1);up=np.sum(u[:,:,None]*pix,axis=1)
            qa=quant((uu[:,None]*tp-tu[:,None]*up)/denom)
            qb=quant((tt[:,None]*up-tu[:,None]*tp)/denom)
            aa=np.maximum(qa,qb);bb=np.minimum(qa,qb)
            pal=palette(aa,bb)
            dist=np.square(pix[:,:,None,:]-pal[:,None,:,:]).sum(axis=-1)
            idx=dist.argmin(axis=-1).astype(np.uint32);err=dist.min(axis=-1).sum(axis=1)
            take=ok&(aa>bb)&(err<besterr)
            besterr[take]=err[take]
            packed=np.sum(idx<<(2*np.arange(16,dtype=np.uint32)),axis=1,dtype=np.uint32)
            for k,c in ((0,aa),(2,bb)):
                blocks[take,k]=(c[take]&255).astype(np.uint8)
                blocks[take,k+1]=(c[take]>>8).astype(np.uint8)
            blocks[take,4:]=packed.astype('<u4').view(np.uint8).reshape(-1,4)[take]
    return output.tobytes()


def residual_resize(image, dimensions):
    """One bounded reconstruction correction in linear UNORM channels.

    The acceptance stage still measures decoded BC blocks, including alpha.
    Intended for normal/packed data, not sRGB or HDR.
    """
    if image.getchannel('A').getextrema()[0]!=image.getchannel('A').getextrema()[1]:
        raise ValueError('residual resize requires constant alpha')
    channels=[]
    for ch in 'RGB':
        source=np.asarray(image.getchannel(ch),dtype=np.float32)
        low=Image.fromarray(source).resize(dimensions,Image.Resampling.LANCZOS)
        reconstructed=np.asarray(low.resize(image.size,Image.Resampling.BILINEAR))
        residual=Image.fromarray(source-reconstructed).resize(dimensions,Image.Resampling.BILINEAR)
        corrected=np.asarray(low)+np.asarray(residual)
        channels.append(Image.fromarray(np.rint(np.clip(corrected,0,255)).astype(np.uint8)))
    return Image.merge('RGBA',(*channels,Image.new('L',dimensions,image.getchannel('A').getextrema()[0])))
