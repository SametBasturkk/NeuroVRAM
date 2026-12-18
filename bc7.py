"""CPU BC7 mode 5. Independent color/alpha selectors and per-block channel rotation."""
import numpy as np
from dds import RAW, SRGB, parse, size
from quality import decode, measure


def _solid_table():
    values=np.arange(128)
    expanded=(values<<1)|(values>>6)
    decoded=(43*expanded[:,None]+21*expanded[None,:]+32)>>6
    # Prefer nearby endpoints to avoid gratuitous endpoint swings.
    table=np.zeros((256,2),np.int32)
    distance=np.full(256,256)
    for a in range(128):
        for b in range(128):
            v=decoded[a,b]
            if abs(a-b)<distance[v]:
                distance[v]=abs(a-b)
                table[v]=(a,b)
    return table

_SOLID=_solid_table()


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
    if bits==7:
        solid=(samples==samples[:,:1,:]).all(axis=(1,2))
        endpoints=_SOLID[samples[solid,0]]
        lo[solid]=endpoints[:,:,0]
        hi[solid]=endpoints[:,:,1]
        idx[solid]=1
    # Each stream omits the high bit of texel zero.
    flip=idx[:,0]>=2
    idx[flip]=3-idx[flip]
    lo[flip],hi[flip]=hi[flip],lo[flip]
    selectors=np.bitwise_or.reduce(idx<<(2*np.arange(16,dtype=np.uint64)),axis=1)
    weights=np.array([0,21,43,64])[idx][:,:,None]
    prediction=((64-weights)*expand(lo)[:,None,:]+weights*expand(hi)[:,None,:]+32)>>6
    error=np.square(samples-prediction).sum(axis=(1,2))
    return lo.astype(np.uint64),hi.astype(np.uint64),(selectors>>1)|(selectors&1),error


def encode(image, *, rotations=True):
    w,h=image.size
    out=bytearray()
    for y in range(0,h,16):
        a=np.asarray(image.crop((0,y,w,min(h,y+16))).convert('RGBA'),dtype=np.int32)
        a=np.pad(a,((0,-len(a)%4),(0,-w%4),(0,0)),mode='edge')
        blocks=a.reshape(len(a)//4,4,-1,4,4).transpose(0,2,1,3,4).reshape(-1,16,4)
        best=np.full(len(blocks),np.iinfo(np.int64).max)
        words=np.zeros((len(blocks),2),dtype='<u8')
        for rotation in range(4 if rotations else 1):
            # BC7 swaps alpha with R/G/B after interpolation.
            channels=[0,1,2,3]
            if rotation:
                channels[rotation-1],channels[3]=channels[3],channels[rotation-1]
            p=blocks[:,:,channels]
            c,d,i,e=_fit(p[:,:,:3],7)
            u,v,j,f=_fit(p[:,:,3:],8)
            score=e+f
            use=score<best
            if not use.any():continue
            candidate=np.zeros_like(words)
            candidate[:,0]=32|(rotation<<6)
            for k in range(3):
                candidate[:,0]|=(c[:,k]|(d[:,k]<<7))<<(8+14*k)
            candidate[:,0]|=(u[:,0]<<50)|(v[:,0]<<58)
            candidate[:,1]=(v[:,0]>>6)|(i<<2)|(j<<33)
            words[use]=candidate[use]
            best[use]=score[use]
            if not best.any():break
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
            from cpu import encode_hq, encode_extra
            from coverage_opt import mix_blocks
            typed=parse(src.build(i,fmt,[payload]))
            for backend in (lambda:encode_hq(original,fmt),
                            lambda:encode_extra(original,fmt,backend=1),
                            lambda:encode_extra(original,fmt)):
                alternative=backend()
                if alternative is None:continue
                mixed=mix_blocks(typed,original,payload,alternative)
                # If all blocks prefer one source, use exact decoded check
                # on the alternative. Keep previous best when it fails.
                trial=alternative if mixed is None else mixed
                check=decode(parse(src.build(i,fmt,[trial])))
                if original.tobytes()==check.tobytes():
                    payload,restored=trial,check
                    break
                if mixed is not None:payload=mixed
            else:return None
        if i==0:score=measure(original,restored,exact_alpha=True)
        levels.append(payload)
    return src.build(fmt=fmt,levels=levels),score
