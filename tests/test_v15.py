import struct
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image
from dds import parse
from multi_dds import parse_resource
from neurovram import choose
from quality import decode
from test_multi_dds import multi
from test_optimizer import fixture, raw_fixture
from universal import export_inventory


def maximum(raw,name='field.dds',**kw):
    return choose(raw,name,16,'maximum',adaptive=True,advanced=True,**kw)


def typed(fmt, sample):
    header=bytearray(raw_fixture(32,32,mips=1)[:148])
    struct.pack_into('<I',header,128,fmt)
    struct.pack_into('<I',header,20,32*len(sample))
    return bytes(header)+sample*1024


class UniversalTests(unittest.TestCase):
    def test_typed_constant(self):
        for fmt,pixel in [(61,b'B'),(49,b'AB'),(10,struct.pack('<4e',2,-1,4,1)),
                          (2,struct.pack('<4f',1e6,-4,0.5,0))]:
            data=typed(fmt,pixel)
            out,row=maximum(data)
            self.assertTrue(row['metrics']['bit_exact'])
            self.assertEqual(parse(out).levels[0],pixel)
            self.assertEqual(parse(out).fmt,fmt)
            self.assertEqual(maximum(data,'UI/field.dds')[0],data)
            varying=data[:-1]+bytes([data[-1]^1])
            self.assertEqual(maximum(varying)[0],varying)
            self.assertEqual(choose(data,'field.dds',16)[0],data)

    def test_hdr_preserve(self):
        data=typed(10,struct.pack('<4e',float('nan'),0,1,1))
        self.assertEqual(maximum(data)[0],data)
        for fmt in (95,96):
            data=fixture(dxgi=fmt)
            out,row=maximum(data)
            self.assertEqual(data,out)
            self.assertEqual(row['semantic'],'HDR')

    def test_protected_conversion_requires_exact_rgba(self):
        for pixel in [(255,0,0,255),(112,61,94,230)]:
            data=raw_fixture(color=pixel)
            out,row=maximum(data,'UI/panel.dds',allow_bc1=True)
            if pixel[0]==255:self.assertEqual(row['method'],'exact-rgba')
            for i in range(4):
                self.assertEqual(decode(parse(data),i).tobytes(),decode(parse(out),i).tobytes())

    def test_directional_detail(self):
        for axis in (0,1):
            a=np.full((64,64,4),255,np.uint8)
            a[:,:,:3]=(np.indices((64,64))[axis]%2*255)[:,:,None]
            data=fixture(fmt='DXT1',images=[Image.fromarray(a)],mips=1)
            out,row=maximum(data)
            dims=parse(out).dimensions(0)
            self.assertEqual(dims[1-axis],64)
            self.assertLess(dims[axis],64)
            self.assertEqual(row['metrics']['alpha_max_error'],0)
            self.assertEqual(maximum(data,classic=True)[0],data)

    def test_one_mip_array_and_cube(self):
        for cube in (False,True):
            d=parse_resource(multi(cube=cube))
            header=bytearray(d.header)
            struct.pack_into('<I',header,28,1)
            data=bytes(header)+b''.join(chain[0] for chain in d.surfaces)
            out,row=maximum(data)
            self.assertEqual(row['method'],'multi-constant')
            parsed=parse_resource(out)
            self.assertEqual(parsed.layout,parse_resource(data).layout)
            for i in range(len(d.surfaces)):
                self.assertEqual(decode(parsed.single(i)).getextrema(),decode(d.single(i)).getextrema())
            corrupt=data[:-8]+d.surfaces[0][0][-8:]
            self.assertEqual(maximum(corrupt)[0],corrupt)

    def test_multi_export_inventory(self):
        with TemporaryDirectory() as work:
            paths=[Path(work)/f'texture.{i}.dds' for i in range(3)]
            for path,blob in zip(paths,(fixture(),multi(),b'broken')):
                path.write_bytes(blob)
            rows=export_inventory(paths)
            self.assertEqual(rows[0]['format'],'BC3')
            self.assertEqual(rows[1]['surfaces'],2)
            self.assertEqual(rows[2]['status'],'unsupported layout')

    def test_failed_axis_injection_retries_classic(self):
        from cooked import process_asset
        from test_cooked import FakeCooked
        from unittest.mock import patch
        from neurovram import choose as select

        class RejectFirst(FakeCooked):
            attempts=0
            def inject(self,asset,texture,out):
                self.attempts+=1
                if self.attempts==1:
                    raise ValueError('serializer rejects dimensions')
                super().inject(asset,texture,out)
        tool=RejectFirst()
        raw=fixture(fmt='DXT1',mips=1,color=(255,0,0,255))
        with patch('cooked.choose',wraps=select) as search:
            out,row=process_asset('surface.uasset',{'.uasset':raw},tool,
                profile='maximum',adaptive=True,advanced=True,max_size=32)
        self.assertEqual([call.kwargs['classic'] for call in search.call_args_list],[False,'v15'])
        self.assertTrue(out and row['roundtrip_verified'])

    def test_mip_channel_audit(self):
        raw=fixture(fmt='DXT5',mips=3,color=(255,0,0,127))
        _,row=maximum(raw,'panel_mask.dds')
        self.assertEqual(row['semantic'],'packed')
        self.assertEqual(row['mip_count'],3)
        self.assertEqual([m['alpha'] for m in row['mip_analysis']],['continuous']*3)
        self.assertTrue(all('A' in m['constants'] for m in row['mip_analysis']))
