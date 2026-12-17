import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np
import cpu
import diskcache
from pak import worker_count

class TestV11(unittest.TestCase):
    def test_pixel_exact(self):
        if cpu.mode()=='numpy':self.skipTest('native library not built')
        rng=np.random.default_rng(77)
        for shape in ((1,1,4),(1,7,4),(1,8,4),(13,19,4),(128,256,4)):
            a=rng.integers(0,256,shape,dtype=np.uint8);b=rng.integers(0,256,shape,dtype=np.uint8)
            delta=a.astype(np.int32)-b.astype(np.int32)
            self.assertEqual(cpu.pixel_error(a,b),(int((delta[:,:,:3]**2).sum()),int(abs(delta[:,:,3]).max())))
    def test_cache_cross_process_and_corruption(self):
        with tempfile.TemporaryDirectory() as t,patch.dict(os.environ,{'NEUROVRAM_CACHE_DIR':str(Path(t)/'private')}):
            k=diskcache.key('dds',{'quality':1},b'abc')
            self.assertNotEqual(k,diskcache.key('dds',{'quality':2},b'abc'))
            diskcache.put(k,{'saved_bytes':7},{'dds':b'payload'})
            self.assertEqual(diskcache.get(k),({'dds':b'payload'},{'saved_bytes':7}))
            subprocess.run([sys.executable,'-c',f'import diskcache; assert diskcache.get({k!r})[0]["dds"]==b"payload"'],check=True)
            with sqlite3.connect(diskcache.path()/'optimization-v1.sqlite3') as c:c.execute('UPDATE entries SET value=?',(b'corrupt',))
            self.assertIsNone(diskcache.get(k))
            diskcache.clear()
    def test_private_and_source(self):
        with tempfile.TemporaryDirectory() as t,patch.dict(os.environ,{'NEUROVRAM_CACHE_DIR':str(Path(t)/'private')}):
            with self.assertRaises(ValueError):diskcache.forbid_source(t)
            diskcache.path().mkdir(mode=0o755)
            self.assertIsNone(diskcache.get('a'))
            self.assertFalse((diskcache.path()/'optimization-v1.sqlite3').exists())
    def test_eviction(self):
        with tempfile.TemporaryDirectory() as t,patch.dict(os.environ,{'NEUROVRAM_CACHE_DIR':str(Path(t)/'private'),'NEUROVRAM_CACHE_MIB':'16'}):
            for i in range(10):diskcache.put(str(i),{}, {'dds':b'x'*(2*1024**2)})
            self.assertIsNone(diskcache.get('0'));self.assertIsNotNone(diskcache.get('9'))
    def test_bc250_reserve(self):
        with patch.dict(os.environ,{'NEUROVRAM_BC250':'1'}),patch('pak.memory_available',return_value=5*1024**3),patch('pak.os.sched_getaffinity',return_value=set(range(6))):
            self.assertEqual(worker_count(8),2)
