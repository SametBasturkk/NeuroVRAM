"""CPU-only perceptual heuristics and BC1 encoding via Pillow."""
from io import BytesIO
import math
import struct
import numpy as np
from PIL import Image
from dds import parse, RAW

def decode(dds,i=0):
    if dds.fmt in RAW:
        w,h=dds.dimensions(i)
        return Image.frombytes('RGBA',(w,h),bytes(dds.levels[i]),'raw','BGRA' if dds.fmt in {87,91} else 'RGBA')
    payload=dds.build(drop=i,levels=(dds.levels[i],))
    # Pillow does not decode every DXGI sRGB alias. The BC bitstream is
    # identical; normalize only the temporary decoder header, never the output.
    if dds.dx10 and dds.fmt in {71,72,74,75,77,78}:
        header=bytearray(payload[:128])
        header[84:88]={71:b'DXT1',72:b'DXT1',74:b'DXT3',75:b'DXT3',77:b'DXT5',78:b'DXT5'}[dds.fmt]
        payload=bytes(header)+payload[148:]
    elif dds.fmt==99:
        header=bytearray(payload[:148])
        struct.pack_into('<I',header,128,98)
        payload=bytes(header)+payload[148:]
    image=Image.open(BytesIO(payload))
    if dds.fmt==80:
        red=image.convert('L')
        zero=Image.new('L',red.size,0);opaque=Image.new('L',red.size,255)
        return Image.merge('RGBA',(red,zero,zero,opaque))
    return image.convert('RGBA')

def alpha_kind(image):
    """Return opaque, binary or continuous; only the first two fit BC1."""
    a=np.asarray(image.getchannel('A'))
    if np.all(a==255):return 'opaque'
    if np.all((a==0)|(a==255)):return 'binary'
    return 'continuous'


def bc3_color_blocks(payload):
    """Convert BC3's always-four-color RGB blocks to legal opaque BC1.
    Endpoint reversal preserves the palette (indices 0/1 and 2/3 swap).
    Equal endpoints use index zero, avoiding BC1's transparent index.
    """
    blocks=np.frombuffer(payload,dtype=np.uint8).reshape(-1,16)[:,8:].copy()
    c0=blocks[:,0].astype(np.uint16)|(blocks[:,1].astype(np.uint16)<<8)
    c1=blocks[:,2].astype(np.uint16)|(blocks[:,3].astype(np.uint16)<<8)
    swap=c0<c1
    blocks[swap,:4]=blocks[swap,:4][:,[2,3,0,1]]
    blocks[swap,4:]^=0x55
    blocks[c0==c1,4:]=0
    return blocks.tobytes()


def encode_bc1(image, *, binary=False, bc3_payload=None):
    kind=alpha_kind(image)
    if kind=='continuous' or (kind=='binary' and not binary):
        raise ValueError('BC1 requires opaque or explicitly allowed binary alpha')
    if kind=='opaque' and bc3_payload is not None:
        return bc3_color_blocks(bc3_payload)
    buf=BytesIO()
    image.convert('RGB').save(buf,format='DDS',pixel_format='DXT1')
    opaque=parse(buf.getvalue()).levels[0]
    if kind=='opaque':return opaque
    # The BC1 three-color palette has a transparent black fourth entry.
    # Use the opaque encoder's RGB565 endpoints (or BC3's original endpoints),
    # choose the closest of its three opaque colors and preserve alpha exactly.
    source=bc3_color_blocks(bc3_payload) if bc3_payload is not None else opaque
    blocks=np.frombuffer(source,dtype=np.uint8).reshape(-1,8).copy()
    w,h=image.size;bw=(w+3)//4;bh=(h+3)//4
    rgba=np.asarray(image)
    # Tile in rows to bound memory on 8K textures.
    for y in range(0,bh,64):
        n=min(64,bh-y)
        pixels=rgba[y*4:min(h,(y+n)*4)]
        pixels=np.pad(pixels,((0,n*4-len(pixels)),(0,bw*4-w),(0,0)),mode='edge')
        pixels=pixels.reshape(n,4,bw,4,4).transpose(0,2,1,3,4).reshape(-1,16,4)
        b=blocks[y*bw:(y+n)*bw]
        mixed=np.any(pixels[:,:,3]==0,axis=1)
        if not mixed.any():continue
        q=b[mixed].copy();p=pixels[mixed]
        c0=q[:,0].astype(np.uint16)|(q[:,1].astype(np.uint16)<<8)
        c1=q[:,2].astype(np.uint16)|(q[:,3].astype(np.uint16)<<8)
        swap=c0>c1
        q[swap,:4]=q[swap,:4][:,[2,3,0,1]]
        low=np.minimum(c0,c1);high=np.maximum(c0,c1)
        def rgb(c):
            r=(c>>11)&31;g=(c>>5)&63;b=c&31
            return np.stack(((r<<3)|(r>>2),(g<<2)|(g>>4),(b<<3)|(b>>2)),axis=-1).astype(np.int16)
        a,z=rgb(low),rgb(high)
        palette=np.stack((a,z,(a+z)//2),axis=1)
        delta=p[:,:,:3].astype(np.int32)[:,:,None,:]-palette[:,None,:,:]
        idx=np.argmin(np.sum(delta*delta,axis=-1),axis=-1).astype(np.uint32)
        idx[p[:,:,3]==0]=3
        packed=np.sum(idx << (2*np.arange(16,dtype=np.uint32)),axis=1,dtype=np.uint32)
        q[:,4:]=packed.astype('<u4').view(np.uint8).reshape(-1,4)
        b[mixed]=q
    return blocks.tobytes()


def encode_bc3(image):
    buf=BytesIO()
    image.save(buf,format='DDS',pixel_format='DXT5')
    return parse(buf.getvalue()).levels[0]


def encode_bc4(image, channel='R'):
    # DXT5 alpha is bit-identical to unsigned BC4. Pillow supplies its
    # encoder; extract only the alpha block of each 16-byte BC3 block.
    alpha=image.getchannel(channel)
    rgb=Image.new('RGBA',image.size,(0,0,0,255));rgb.putalpha(alpha)
    blocks=np.frombuffer(encode_bc3(rgb),dtype=np.uint8).reshape(-1,16)
    return blocks[:,:8].tobytes()


def encode_bc5(image):
    r=np.frombuffer(encode_bc4(image,'R'),dtype=np.uint8).reshape(-1,8)
    g=np.frombuffer(encode_bc4(image,'G'),dtype=np.uint8).reshape(-1,8)
    return np.concatenate((r,g),axis=1).tobytes()


def semantic_measure(reference,candidate,kind,profile):
    """Conservative same-format mip metrics for named normal/scalar maps."""
    from neurovram import PROFILES
    ssim,psnr=PROFILES[profile]
    # Mean, 95th percentile, hard maximum angle; scalar p95/hard max.
    # A small number of outliers may pass only within explicit hard caps.
    limit={'quality':(1.,3.,10.,3,8),'balanced':(2.,6.,20.,6,16),
           'extreme':(3.,9.,30.,12,32),'maximum':(5.,14.,45.,20,48)}[profile]
    if candidate.size!=reference.size:
        candidate=candidate.resize(reference.size,Image.Resampling.BILINEAR)
    w,h=reference.size
    error=0.;max_error=0.;channel_sq=np.zeros(4,dtype=np.float64);total=0;above_p95=0
    def normal(a):
        xy=a[:,:,:2]/127.5-1
        z=np.sqrt(np.maximum(0.,1.-np.sum(xy*xy,axis=-1)))
        v=np.concatenate((xy,z[:,:,None]),axis=-1)
        return v/np.maximum(np.linalg.norm(v,axis=-1,keepdims=True),1e-8)
    for y in range(0,h,128):
        box=(0,y,w,min(h,y+128))
        a=np.asarray(reference.crop(box),dtype=np.float32)
        b=np.asarray(candidate.crop(box),dtype=np.float32)
        d=a-b
        if np.any(d[:,:,3]):return None
        channel_sq+=np.square(d).sum(axis=(0,1),dtype=np.float64);total+=a.shape[0]*w
        if kind=='normal':
            dot=np.sum(normal(a)*normal(b),axis=-1)
            angles=np.degrees(np.arccos(np.clip(dot,-1,1)))
            error+=float(angles.sum(dtype=np.float64))
            max_error=max(max_error,float(angles.max()))
            above_p95+=int(np.count_nonzero(angles>limit[1]))
            if max_error>limit[2]:return None
        else:
            per_pixel=np.abs(d).max(axis=-1)
            max_error=max(max_error,float(per_pixel.max()))
            above_p95+=int(np.count_nonzero(per_pixel>limit[3]))
            if max_error>limit[4]:return None
    channel_psnr=[99. if s==0 else 10*math.log10(65025*total/s) for s in channel_sq]
    if min(channel_psnr)<psnr or above_p95/total>.05:return None
    if kind=='normal' and error/total>limit[0]:return None
    score=measure(reference,candidate,exact_alpha=True,min_psnr=psnr)
    if score is None or score['ssim']<ssim:return None
    score.update(semantic_kind=kind,min_channel_psnr_db=min(channel_psnr),max_channel_error=max_error if kind!='normal' else None,semantic_p95_limit=limit[1] if kind=='normal' else limit[3],fraction_above_p95_limit=above_p95/total)
    if kind=='normal':score.update(mean_normal_angle_deg=error/total,max_normal_angle_deg=max_error)
    return score

def measure(reference,candidate,*,min_psnr=None,exact_alpha=False):
    """RGB channel-wise 8x8 local SSIM, RGB PSNR and exact alpha error.
    Compare at original size with bilinear upsampling; use bounded row tiles.
    Optional gates return None only when a candidate cannot pass. Accepted
    candidates still receive exact full-image metrics; defaults are unchanged.
    """
    if reference.size!=candidate.size:
        candidate=candidate.resize(reference.size,Image.Resampling.BILINEAR)
    w,h=reference.size
    max_squared=None if min_psnr is None else 65025*10**(-min_psnr/10)*w*h*3
    squared=0.0; total=0; ssim_sum=0.0; windows=0; alpha=0
    for y in range(0,h,128):
        box=(0,y,w,min(y+128,h))
        from cpu import pixel_error
        ar=np.asarray(reference.crop(box),dtype=np.uint8)
        br=np.asarray(candidate.crop(box),dtype=np.uint8)
        error=pixel_error(ar,br)
        if error is None:
            delta=ar.astype(np.int32)-br.astype(np.int32)
            error=(int(np.square(delta[:,:,:3]).sum(dtype=np.int64)),int(np.abs(delta[:,:,3]).max()))
        squared+=error[0];alpha=max(alpha,error[1])
        if exact_alpha and alpha:return None
        if max_squared is not None and squared>max_squared*(1+1e-12):return None
        a=ar[:,:,:3].astype(np.float32);b=br[:,:,:3].astype(np.float32)
        total+=a.size
        ph=(-a.shape[0])%8;pw=(-w)%8
        def blocks(x):
            x=np.pad(x,((0,ph),(0,pw),(0,0)),mode='edge')
            return x.reshape(x.shape[0]//8,8,x.shape[1]//8,8,3)
        a,b=blocks(a),blocks(b)
        ma=a.mean(axis=(1,3));mb=b.mean(axis=(1,3))
        va=np.maximum((a*a).mean(axis=(1,3))-ma*ma,0)
        vb=np.maximum((b*b).mean(axis=(1,3))-mb*mb,0)
        cov=(a*b).mean(axis=(1,3))-ma*mb
        s=((2*ma*mb+6.5025)*(2*cov+58.5225))/((ma*ma+mb*mb+6.5025)*(va+vb+58.5225))
        ssim_sum+=float(s.sum(dtype=np.float64));windows+=s.size
    mse=squared/total
    return {'ssim':min(1.,ssim_sum/windows),'psnr_db':99.0 if mse==0 else 10*math.log10(65025/mse),'alpha_max_error':alpha}
