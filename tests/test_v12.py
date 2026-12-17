import os
import threading
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np
from PIL import Image
import cpu
from dds import parse,size
from quality import decode
from test_optimizer import fixture
from test_cooked import FakeCooked
from cooked import process_asset
from pak import bounded_map

class V12(unittest.TestCase):
    def test_native_scalar_dispatch_identical(self):
        if cpu.mode()=='numpy':self.skipTest('native library missing')
        rng=np.random.default_rng(42)
        for w,h in ((1,1),(5,7),(16,16),(33,21)):
            pixels=rng.integers(0,256,(h,w,4),dtype=np.uint8);pixels[:,:,3]=255
            im=Image.fromarray(pixels)
            for fmt in (71,77,80,83):
                a=cpu.encode_bcn(im,fmt);b=cpu.encode_bcn(im,fmt,scalar=True)
                self.assertEqual(a,b);self.assertEqual(len(a),size(w,h,fmt))
        pixels=rng.integers(0,256,(17,13,4),dtype=np.uint8);pixels[:,:,3]=np.where(pixels[:,:,3]>128,255,0)
        im=Image.fromarray(pixels)
        self.assertEqual(cpu.encode_bcn(im,71,binary=True),cpu.encode_bcn(im,71,binary=True,scalar=True))
        with self.assertRaises(ValueError):cpu.encode_bcn(im,71)

    def test_native_binary_alpha_roundtrip(self):
        if cpu.mode()=='numpy':self.skipTest('native library missing')
        from io import BytesIO
        a=np.full((9,13,4),255,dtype=np.uint8);a[::2,::2,3]=0
        im=Image.fromarray(a);buf=BytesIO()
        im.save(buf,format='DDS',pixel_format='DXT1')
        d=parse(buf.getvalue());b=cpu.encode_bcn(im,71,binary=True)
        decoded=decode(parse(d.build(levels=[b])))
        np.testing.assert_array_equal(np.asarray(decoded)[:,:,3],a[:,:,3])

    def test_mip_views_share_source(self):
        raw=fixture();d=parse(raw,view=True);self.assertTrue(all(x.obj is raw for x in d.levels))
        self.assertEqual(d.build(),parse(raw).build());self.assertEqual(decode(d).tobytes(),decode(parse(raw)).tobytes())

    def test_resume_after_completed_checkpoint(self):
        class Checkpoint(FakeCooked):cache_identity='test-checkpoint'
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,{'NEUROVRAM_CACHE_DIR':str(Path(tmp)/'cache')}):
            files={'.uasset':fixture(),'.uexp':b'example'}
            from pak import digest
            out=dict(files);row={'file':'T_Diffuse.uasset','roundtrip_verified':True,
                'source_hashes':{k:digest(v) for k,v in files.items()},'output_hashes':{k:digest(v) for k,v in out.items()}}
            cancel=threading.Event()
            def finished(*a,**kw):cancel.set();return out,row
            with patch('cooked._process_asset',side_effect=finished):
                with self.assertRaises(InterruptedError):
                    process_asset(row['file'],files,Checkpoint(),cancel=cancel.is_set)
            with patch('cooked._process_asset',side_effect=AssertionError('should resume cached result')):
                self.assertEqual(process_asset(row['file'],files,Checkpoint()),(out,row))

    def test_weighted_workers_limit(self):
        active=peak=0;lock=threading.Lock()
        def job(x):
            nonlocal active,peak
            with lock:active+=1;peak=max(peak,active)
            time.sleep(.015)
            with lock:active-=1
            return x
        with patch('pak.memory_available',return_value=4*1024**3),patch('pak.is_bc250',return_value=True),patch('pak.worker_count',return_value=4):
            self.assertEqual(list(bounded_map(job,range(4),4,threading.Event(),weight=lambda x:700*1024**2)),list(range(4)))
        self.assertEqual(peak,1)
