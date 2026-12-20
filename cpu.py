"""Optional native exact pixel-error kernel; no GPU or runtime integration."""
import ctypes
import os
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parent
_lib=None
if os.environ.get('NEUROVRAM_NATIVE')!='off':
    for p in (ROOT/'bin/libneurovram_cpu.so',ROOT/'build/native/libneurovram_cpu.so'):
        try:
            _lib=ctypes.CDLL(str(p))
            _lib.nv_cpu_mode.restype=ctypes.c_int
            _lib.nv_metric.argtypes=[ctypes.c_void_p,ctypes.c_void_p,ctypes.c_size_t,
                                     ctypes.POINTER(ctypes.c_uint64),ctypes.POINTER(ctypes.c_uint32)]
            _lib.nv_metric.restype=None
            break
        except (OSError,AttributeError):_lib=None
def mode():
    return 'numpy' if _lib is None else ('avx2' if _lib.nv_cpu_mode()==2 else 'scalar')
def pixel_error(a,b):
    if _lib is None:return None
    if a.shape!=b.shape or a.ndim!=3 or a.shape[2]!=4 or a.dtype!=np.uint8 or b.dtype!=np.uint8:
        raise ValueError('expected matching RGBA8 arrays')
    a=np.ascontiguousarray(a);b=np.ascontiguousarray(b)
    s=ctypes.c_uint64();m=ctypes.c_uint32()
    _lib.nv_metric(a.ctypes.data,b.ctypes.data,a.shape[0]*a.shape[1],ctypes.byref(s),ctypes.byref(m))
    return s.value,m.value

def encode_bcn(image,fmt,*,binary=False,scalar=False):
    """Native candidate; returns None on older/missing library. RGBA8 view
    passed directly when contiguous; output allocated exactly once in C."""
    if _lib is None or not hasattr(_lib,'nv_encode'):return None
    from dds import size
    fmt={72:71,78:77}.get(fmt,fmt)
    if fmt not in {71,77,80,83}:return None
    a=np.ascontiguousarray(np.asarray(image.convert('RGBA') if image.mode!='RGBA' else image,dtype=np.uint8))
    w,h=image.size
    out=np.empty(size(w,h,fmt),dtype=np.uint8)
    fn=_lib.nv_encode
    fn.argtypes=[ctypes.c_void_p,ctypes.c_uint,ctypes.c_uint,ctypes.c_uint,ctypes.c_uint,ctypes.c_uint,ctypes.c_void_p,ctypes.c_size_t]
    fn.restype=ctypes.c_int
    if fn(a.ctypes.data,w,h,fmt,int(binary),int(scalar),out.ctypes.data,out.nbytes):
        raise ValueError('native BCn encoder rejected input')
    return out.tobytes()


def block_errors(a,b,*,scalar=False):
    """Sum of squared RGBA differences per visible block (including edges)."""
    if a.shape!=b.shape or a.ndim!=3 or a.shape[2]!=4 or a.dtype!=np.uint8 or b.dtype!=np.uint8:
        raise ValueError('expected matching RGBA8 arrays')
    h,w,_=a.shape
    if not (1<=w<=8192 and 1<=h<=8192):
        raise ValueError('invalid block metric dimensions')
    if _lib is None or not hasattr(_lib,'nv_block_error'):
        cost=np.square(a.astype(np.int32)-b).sum(axis=2,dtype=np.int32)
        cost=np.pad(cost,((0,-h%4),(0,-w%4)))
        return cost.reshape(-1,4,(w+3)//4,4).sum(axis=(1,3),dtype=np.uint32)
    a=np.ascontiguousarray(a)
    b=np.ascontiguousarray(b)
    out=np.empty(((h+3)//4,(w+3)//4),dtype=np.uint32)
    fn=_lib.nv_block_error
    fn.argtypes=[ctypes.c_void_p,ctypes.c_void_p,ctypes.c_uint,ctypes.c_uint,ctypes.c_uint,ctypes.c_void_p]
    fn.restype=None
    fn(a.ctypes.data,b.ctypes.data,w,h,int(scalar),out.ctypes.data)
    return out


_hq=None
if os.environ.get('NEUROVRAM_NATIVE')!='off':
    for p in (ROOT/'bin/libneurovram_encoder.so', ROOT/'build/native/libneurovram_encoder.so'):
        try:
            _hq=ctypes.CDLL(str(p))
            _hq.nv_encode_hq.argtypes=[ctypes.c_void_p,ctypes.c_uint,ctypes.c_uint,ctypes.c_uint,ctypes.c_void_p,ctypes.c_size_t]
            _hq.nv_encode_hq.restype=ctypes.c_int
            break
        except (OSError,AttributeError):_hq=None

def encode_hq(image,fmt):
    """Optional vendored rgbcx/bc7enc candidate. Never assume quality."""
    if _hq is None:return None
    from dds import size
    fmt={72:71,78:77,99:98}.get(fmt,fmt)
    if fmt not in {71,77,80,83,98}:return None
    if fmt==71 and image.getchannel('A').getextrema()!=(255,255):return None
    w,h=image.size
    if max(w,h)>8192:return None
    a=np.ascontiguousarray(np.asarray(image.convert('RGBA'),dtype=np.uint8))
    out=np.empty(size(w,h,fmt),dtype=np.uint8)
    if _hq.nv_encode_hq(a.ctypes.data,w,h,fmt,out.ctypes.data,out.nbytes):
        raise ValueError('HQ BCn encode failed')
    return out.tobytes()


def resample_hq(image,dimensions,srgb=False,*,filter_id=5):
    """stb Mitchell or Catmull-Rom candidate, independently filtered alpha."""
    if _hq is None or not hasattr(_hq,'nv_resample'):return None
    from PIL import Image
    w,h=image.size
    x,y=dimensions
    if not (1<=x<=w<=8192 and 1<=y<=h<=8192):raise ValueError('invalid resampling extent')
    a=np.ascontiguousarray(np.asarray(image.convert('RGBA'),dtype=np.uint8))
    out=np.empty((y,x,4),dtype=np.uint8)
    fn=_hq.nv_resample
    fn.argtypes=[ctypes.c_void_p,ctypes.c_int,ctypes.c_int,ctypes.c_void_p,ctypes.c_int,ctypes.c_int,ctypes.c_int,ctypes.c_int]
    fn.restype=ctypes.c_int
    if fn(a.ctypes.data,w,h,out.ctypes.data,x,y,int(srgb),filter_id):
        raise ValueError('stb resampler failed')
    return Image.fromarray(out)


def encode_extra(image,fmt,*,backend=0):
    """CVTT SIMD (0) and portable BC7E (1), optional bundled backends."""
    if _hq is None or not hasattr(_hq,'nv_encode_extra'):return None
    from dds import size
    fmt={72:71,78:77,99:98}.get(fmt,fmt)
    if fmt not in {71,77,80,83,98} or (backend==1 and fmt!=98):return None
    if fmt==71 and image.getchannel('A').getextrema()!=(255,255):return None
    w,h=image.size
    if max(w,h)>2048:return None
    a=np.ascontiguousarray(np.asarray(image.convert('RGBA'),dtype=np.uint8))
    out=np.empty(size(w,h,fmt),dtype=np.uint8)
    fn=_hq.nv_encode_extra
    fn.argtypes=[ctypes.c_void_p,ctypes.c_uint,ctypes.c_uint,ctypes.c_uint,ctypes.c_uint,ctypes.c_void_p,ctypes.c_size_t]
    fn.restype=ctypes.c_int
    if fn(a.ctypes.data,w,h,fmt,backend,out.ctypes.data,out.nbytes):
        raise ValueError('extra BCn encoder failed')
    return out.tobytes()


def encode_icbc(image,fmt):
    """Bounded ICBC candidate; BC1 requires opaque input."""
    if _hq is None or not hasattr(_hq,'nv_encode_icbc'):return None
    from dds import size
    fmt={72:71,78:77}.get(fmt,fmt)
    w,h=image.size
    if fmt!=71 or not (1<=w<=1024 and 1<=h<=1024):return None
    if image.convert('RGBA').getchannel('A').getextrema()!=(255,255):return None
    a=np.ascontiguousarray(np.asarray(image.convert('RGBA'),dtype=np.uint8))
    out=np.empty(size(w,h,fmt),dtype=np.uint8)
    fn=_hq.nv_encode_icbc
    fn.argtypes=[ctypes.c_void_p,ctypes.c_uint,ctypes.c_uint,ctypes.c_uint,ctypes.c_void_p,ctypes.c_size_t]
    fn.restype=ctypes.c_int
    return out.tobytes() if fn(a.ctypes.data,w,h,fmt,out.ctypes.data,out.nbytes)==0 else None


def flip_error(reference,candidate,*,srgb=True):
    """Supplemental CPU LDR metric; no change to existing quality gates."""
    if _hq is None or not hasattr(_hq,'nv_flip'):return None
    from PIL import Image
    w,h=reference.size
    if not (1<=w<=1024 and 1<=h<=1024):return None
    if candidate.size!=reference.size:candidate=candidate.resize(reference.size,Image.Resampling.BILINEAR)
    a=np.ascontiguousarray(np.asarray(reference.convert('RGBA'),dtype=np.uint8))
    b=np.ascontiguousarray(np.asarray(candidate.convert('RGBA'),dtype=np.uint8))
    mean=ctypes.c_float();peak=ctypes.c_float()
    fn=_hq.nv_flip
    fn.argtypes=[ctypes.c_void_p,ctypes.c_void_p,ctypes.c_uint,ctypes.c_uint,ctypes.c_int,ctypes.POINTER(ctypes.c_float),ctypes.POINTER(ctypes.c_float)]
    fn.restype=ctypes.c_int
    if fn(a.ctypes.data,b.ctypes.data,w,h,int(srgb),ctypes.byref(mean),ctypes.byref(peak)):return None
    return {'flip_mean':mean.value,'flip_max':peak.value}
