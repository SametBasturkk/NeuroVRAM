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
