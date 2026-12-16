"""CPU-only perceptual heuristics and BC1 encoding via Pillow."""
from io import BytesIO
import math
import struct
import numpy as np
from PIL import Image
from dds import parse

def decode(dds,i=0):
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
    return image.convert('RGBA')

def encode_bc1(image):
    if image.getchannel('A').getextrema()!=(255,255):
        raise ValueError('BC1 conversion requires fully opaque texture')
    buf=BytesIO()
    image.convert('RGB').save(buf,format='DDS',pixel_format='DXT1')
    return parse(buf.getvalue()).levels[0]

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
        a=np.asarray(reference.crop(box),dtype=np.float32)
        b=np.asarray(candidate.crop(box),dtype=np.float32)
        alpha=max(alpha,int(np.abs(a[:,:,3]-b[:,:,3]).max()))
        if exact_alpha and alpha:return None
        a=a[:,:,:3];b=b[:,:,:3]
        squared+=float(np.square(a-b).sum(dtype=np.float64))
        total+=a.size
        if max_squared is not None and squared>max_squared*(1+1e-12):return None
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
