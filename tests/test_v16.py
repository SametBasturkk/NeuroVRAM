import os
import sqlite3
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import cpu
import diskcache
from cooked import VirtualTextureError, process_asset
from coverage_opt import mix_blocks
from dds import parse
from quality import decode
from test_optimizer import fixture
from test_v15 import typed
from universal import export_inventory


class BlockSelection(unittest.TestCase):
    def test_dispatch_partial_edges(self):
        rng=np.random.default_rng(16)
        for h,w in [(1,1),(3,4),(7,5),(64,67),(65,72)]:
            a,b=rng.integers(0,256,size=(2,h,w,4),dtype=np.uint8)
            with patch.object(cpu,'_lib',None):
                expected=cpu.block_errors(a,b)
            self.assertEqual(expected.sum(),np.square(a.astype(np.int64)-b).sum())
            for scalar in (False,True):
                np.testing.assert_array_equal(cpu.block_errors(a,b,scalar=scalar),expected)

    def test_select_complementary_blocks(self):
        for fmt in ('DXT1','DXT5','BC5'):
            a,b=[parse(fixture(8,4,fmt=fmt,mips=1,color=c)) for c in
                 [(255,0,0,255),(0,255,0,255)]]
            image=decode(a)
            image.paste(decode(b).crop((4,0,8,4)),(4,0))
            x,y=a.levels[0],b.levels[0]
            mixed=mix_blocks(a,image,x,y)
            self.assertEqual(mixed,x[:len(x)//2]+y[len(y)//2:])
            self.assertEqual(decode(parse(a.build(levels=[mixed]))).tobytes(),image.tobytes())

    def test_bc5_independent_channels(self):
        for w,h in ((4,4),(7,65)):
            a,b=[parse(fixture(w,h,fmt='BC5',mips=1,color=c)) for c in
                 [(90,100,0,255),(160,140,0,255)]]
            from PIL import Image
            channels=list(decode(a).split())
            channels[1]=decode(b).getchannel('G')
            target=Image.merge('RGBA',channels)
            x,y=a.levels[0],b.levels[0]
            mixed=mix_blocks(a,target,x,y,split_bc5=True)
            self.assertEqual(mixed,b''.join(x[i:i+8]+y[i+8:i+16] for i in range(0,len(x),16)))
            self.assertEqual(decode(parse(a.build(levels=[mixed]))).tobytes(),target.tobytes())

    def test_missing_pitch_only_for_inventory(self):
        raw=bytearray(typed(61,b'Z'))
        struct.pack_into('<I',raw,8,struct.unpack_from('<I',raw,8)[0]&~8)
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'texture.0.dds'
            p.write_bytes(raw)
            self.assertEqual(export_inventory([p])[0]['format'],'R8')
            self.assertEqual(p.read_bytes(),raw)
            with self.assertRaises(ValueError):parse(bytes(raw))
            p.write_bytes(raw[:-1])
            self.assertNotIn('format',export_inventory([p])[0])

    def test_virtual_rejection(self):
        class Virtual:
            def export(self,*args):raise VirtualTextureError('page table')
        data,row=process_asset('t.uasset',{'.uasset':b'fixture'},Virtual())
        self.assertIsNone(data)
        self.assertEqual(row['tiles_modified'],0)
        self.assertEqual(row['resource_type'],'virtual-texture')

    def test_cache_coalesces_touches(self):
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,{'NEUROVRAM_CACHE_DIR':tmp}):
            diskcache.put('item',{'ok':True},None)
            with sqlite3.connect(Path(tmp)/'optimization-v1.sqlite3') as db:
                def stamp():return db.execute("SELECT touched FROM entries WHERE key='item'").fetchone()[0]
                initial=stamp()
                self.assertTrue(diskcache.get('item')[1]['ok'])
                self.assertEqual(stamp(),initial)
                db.execute("UPDATE entries SET touched=0")
                db.commit()
                diskcache.get('item')
                self.assertGreater(stamp(),0)
