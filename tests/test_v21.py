import io
import struct
import unittest
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import sys
from PIL import Image
import cpu
from dds import parse,size
from quality import decode
from test_optimizer import raw_fixture
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'vendor/ue4-dds-tools/src'))
from unreal.virtual_texture import probe

def vt(ue5=False):
    def ints(*a):return struct.pack('<'+'I'*len(a),*a)
    return (ints(1,1,1,1,128,4)+(ints(1,0) if ue5 else b'')+
            ints(2,256,128)+(ints(0,0,0) if ue5 else b'')+
            ints(0,0,0,8)+b'PF_DXT1\0'+(b'\0'*16 if ue5 else b'')+ints(1))

class V21(unittest.TestCase):
    def test_icbc_threads_and_edges(self):
        if cpu._hq is None or not hasattr(cpu._hq,'nv_encode_icbc'):self.skipTest('ICBC unavailable')
        im=Image.new('RGBA',(13,9),(255,0,0,255))
        src=parse(raw_fixture(13,9,mips=1,fmt=87))
        for fmt in (71,72):
            with ThreadPoolExecutor(4) as pool:results=list(pool.map(lambda _:cpu.encode_icbc(im,fmt),range(8)))
            self.assertIsNotNone(results[0])
            self.assertTrue(all(x==results[0] for x in results))
            self.assertEqual(len(results[0]),size(13,9,fmt))
            d=decode(parse(src.build(fmt=fmt,levels=[results[0]])))
            self.assertEqual(d.tobytes(),im.tobytes())
        # Exercise portable baseline even on AVX2 hosts.
        import ctypes
        import numpy as np
        src_pixels=np.ascontiguousarray(np.asarray(im))
        out=np.empty(size(13,9,71),np.uint8)
        fn=cpu._hq.nv_encode_icbc_baseline
        fn.argtypes=[ctypes.c_void_p,ctypes.c_uint,ctypes.c_uint,ctypes.c_uint,ctypes.c_void_p,ctypes.c_size_t]
        fn.restype=ctypes.c_int
        self.assertEqual(fn(src_pixels.ctypes.data,13,9,71,out.ctypes.data,out.nbytes),0)
        self.assertEqual(decode(parse(src.build(fmt=71,levels=[out.tobytes()]))).tobytes(),im.tobytes())
        im.putalpha(128)
        self.assertIsNone(cpu.encode_icbc(im,71))
        self.assertIsNone(cpu.encode_icbc(im,77))

    def test_real_flip(self):
        if cpu._hq is None or not hasattr(cpu._hq,'nv_flip'):self.skipTest('FLIP unavailable')
        a=Image.new('RGBA',(23,11),'red')
        self.assertEqual(cpu.flip_error(a,a),{'flip_mean':0.,'flip_max':0.})
        self.assertGreater(cpu.flip_error(a,Image.new('RGBA',a.size,'blue'))['flip_mean'],.1)
        self.assertIsNone(cpu.flip_error(Image.new('RGBA',(1025,1)),a))
        from neurovram import choose
        from test_optimizer import fixture
        data=fixture(fmt='DXT1',color=(255,0,0,255))
        out,row=choose(data,'T_Diffuse.dds',32,'maximum',True,adaptive=True,advanced=True)
        self.assertGreater(row['saved_bytes'],0)
        self.assertEqual(row['metrics']['flip_mean'],0.)


    def test_flip_exact_rgb_and_nonzero_difference(self):
        if cpu._hq is None or not hasattr(cpu._hq,'nv_flip'):self.skipTest('FLIP unavailable')
        a=Image.new('RGBA',(13,9),(51,167,231,255))
        alpha=a.copy();alpha.putalpha(64)
        changed=a.copy();changed.putpixel((12,8),(240,10,32,255))
        for srgb in (False,True):
            self.assertEqual(cpu.flip_error(a,a.copy(),srgb=srgb),{'flip_mean':0.,'flip_max':0.})
            # FLIP measures RGB; alpha is covered by independent error gates.
            self.assertEqual(cpu.flip_error(a,alpha,srgb=srgb),{'flip_mean':0.,'flip_max':0.})
            self.assertGreater(cpu.flip_error(a,changed,srgb=srgb)['flip_max'],0.)

    def test_atlas_preflight_exact_but_protected(self):
        from lighting import atlas_preflight
        from test_optimizer import fixture
        d=parse(fixture(fmt='DXT5',color=(255,0,0,255)))
        row=atlas_preflight(d)
        self.assertEqual(row['exact_format_candidate_bytes'],d.payload_bytes//2)
        self.assertFalse(row['uv_padding_verified'])
        d=parse(fixture(fmt='DXT5',color=(255,0,0,128)))
        self.assertEqual(atlas_preflight(d)['exact_format_candidate_bytes'],0)

    def test_virtual_headers_and_bounds(self):
        for ue5 in (False,True):
            raw=vt(ue5)
            p=probe(io.BytesIO(raw),len(raw),ue5)
            self.assertEqual((p['tile_size'],p['layers'],p['chunks']),(128,['PF_DXT1'],1))
            self.assertFalse(p['chunk_payload_verified'])
            with self.assertRaises(ValueError):probe(io.BytesIO(raw),len(raw)-1,ue5)
            bad=bytearray(raw);struct.pack_into('<I',bad,4,0xffffffff)
            with self.assertRaises(ValueError):probe(io.BytesIO(bad),len(bad),ue5)
