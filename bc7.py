"""CPU BC7 mode 5. Independent color and alpha selectors, no rotation."""
import numpy as np
from dds import RAW, SRGB, parse, size
from quality import decode, measure


def _fit(samples,bits):
    lo=samples.min(axis=1)>>(8-bits)
    hi=samples.max(axis=1)>>(8-bits)
    def expand(v):
        return (v<<1)|(v>>6) if bits==7 else v
    errors=[]
    for weight in (0,21,43,64):
        value=((64-weight)*expand(lo)+weight*expand(hi)+32)>>6
        errors.append(np.square(samples-value[:,None,:]).sum(axis=2))
    idx=np.argmin(errors,axis=0).astype(np.uint64)
    # Each stream omits the high bit of texel zero.
    flip=idx[:,0]>=2
    idx[flip]=3-idx[flip]
    lo[flip],hi[flip]=hi[flip],lo[flip]
    selectors=np.bitwise_or.reduce(idx<<(2*np.arange(16,dtype=np.uint64)),axis=1)
    return lo.astype(np.uint64),hi.astype(np.uint64),(selectors>>1)|(selectors&1)


def encode(image):
    w,h=image.size
    out=bytearray()
    for y in range(0,h,16):
        a=np.asarray(image.crop((0,y,w,min(h,y+16))).convert('RGBA'),dtype=np.int32)
        a=np.pad(a,((0,-len(a)%4),(0,-w%4),(0,0)),mode='edge')
        blocks=a.reshape(len(a)//4,4,-1,4,4).transpose(0,2,1,3,4).reshape(-1,16,4)
        c,d,i=_fit(blocks[:,:,:3],7)
        u,v,j=_fit(blocks[:,:,3:],8)
        words=np.zeros((len(blocks),2),dtype='<u8')
        words[:,0]=32
        for k in range(3):
            words[:,0]|=(c[:,k]|(d[:,k]<<7))<<(8+14*k)
        words[:,0]|=(u[:,0]<<50)|(v[:,0]<<58)
        words[:,1]=(v[:,0]>>6)|(i<<2)|(j<<33)
        out.extend(words.tobytes())
    return bytes(out)


def candidate(src,limit):
    """Only accept exact decoded RGBA at every mip, including hidden colors."""
    if src.fmt not in RAW or src.alpha_mode in (2,4):return None
    fmt=99 if src.fmt in SRGB else 98
    if sum(size(*src.dimensions(i),fmt) for i in range(len(src.levels)))>=limit:return None
    levels=[]
    for i in range(len(src.levels)):
        original=decode(src,i)
        payload=encode(original)
        restored=decode(parse(src.build(i,fmt,[payload])))
        if original.tobytes()!=restored.tobytes():
            from cpu import encode_hq
            from coverage_opt import mix_blocks
            hq=encode_hq(original,fmt)
            if hq is None:return None
            # Mix only full BC7 blocks and verify exact decoded RGBA.
            typed=parse(src.build(i,fmt,[payload]))
            mixed=mix_blocks(typed,original,payload,hq)
            payload=hq if mixed is None else mixed
            restored=decode(parse(src.build(i,fmt,[payload])))
            if original.tobytes()!=restored.tobytes():return None
        if i==0:score=measure(original,restored,exact_alpha=True)
        levels.append(payload)
    return src.build(fmt=fmt,levels=levels),score
