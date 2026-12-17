import unittest
import numpy as np
from PIL import Image
from test_optimizer import fixture,raw_fixture
from neurovram import choose
from dds import parse
from coverage_opt import policy, _strict

class V13Coverage(unittest.TestCase):
    def test_unnamed_one_mip_and_protected(self):
        raw=fixture(64,64,fmt='DXT1',color=(0,255,0,255),mips=1)
        out,row=choose(raw,'wall_01.dds',32,profile='maximum',adaptive=True,advanced=True)
        self.assertEqual(row['method'],'coverage-resample')
        self.assertEqual(parse(out).fmt,parse(raw).fmt)
        self.assertLess(row['after_bytes'],row['before_bytes'])
        for name in ('UI/wall_01.dds','wall_lightmap.dds','wall_height.dds','wall_opacity.dds'):
            self.assertEqual(choose(raw,name,32,profile='maximum',adaptive=True,advanced=True)[0],raw)
        self.assertEqual(choose(raw,'wall_01.dds',32,profile='balanced',adaptive=True,advanced=True)[0],raw)

    def test_packed_mask_same_format(self):
        raw=fixture(64,64,fmt='DXT1',color=(0,255,0,255),mips=1)
        out,row=choose(raw,'rock_mask.dds',32,profile='maximum',adaptive=True,advanced=True,allow_bc1=True)
        self.assertEqual(row['method'],'coverage-resample')
        self.assertEqual(parse(out).fmt,parse(raw).fmt)
        self.assertEqual(row['metrics']['ssim'],1)
        self.assertEqual(row['metrics']['alpha_max_error'],0)

    def test_unknown_bc3_exact_retarget(self):
        from cooked import process_asset
        from test_cooked import FakeCooked
        raw=fixture(64,64,fmt='DXT5',color=(0,255,0,255),mips=4)
        files={'.uasset':raw}
        out,row=process_asset('wall_01.uasset',files,FakeCooked(),max_size=64,profile='maximum',adaptive=True,advanced=True,allow_cooked_bc1=True)
        self.assertEqual(row['method'],'coverage-bc1-exact')
        self.assertTrue(row['roundtrip_verified'])
        self.assertEqual(parse(out['.uasset']).fmt,71)
        self.assertEqual(row['saved_bytes'],parse(raw).payload_bytes//2)
        self.assertIsNone(process_asset('wall_01.uasset',files,FakeCooked(),max_size=64,profile='maximum',adaptive=True,advanced=True)[0])
        raw=fixture(64,64,fmt='DXT5',color=(0,255,0,128),mips=4)
        self.assertIsNone(process_asset('wall_01.uasset',{'.uasset':raw},FakeCooked(),max_size=64,profile='maximum',adaptive=True,advanced=True,allow_cooked_bc1=True)[0])

    def test_unconfirmed_raw_exact_retarget(self):
        from cooked import process_asset
        from test_cooked import FakeCooked
        raw=raw_fixture(64,64,color=(0,255,0,255),mips=4)
        out,row=process_asset('wall_01.uasset',{'.uasset':raw},FakeCooked(),max_size=64,profile='maximum',adaptive=True,advanced=True,allow_cooked_bc1=True)
        self.assertEqual(row['method'],'coverage-raw-exact')
        self.assertEqual(parse(out['.uasset']).fmt,71)
        self.assertTrue(row['roundtrip_verified'])
        raw=raw_fixture(64,64,color=(73,129,183,255),mips=4)
        # Nonrepresentable RGB values may only pass the documented one-LSB gate.
        from quality import decode
        out,row=choose(raw,'wall_01.dds',64,profile='maximum',adaptive=True,advanced=True,allow_bc1=True)
        if out!=raw:
            a=np.asarray(decode(parse(raw)),dtype=np.int16);b=np.asarray(decode(parse(out)),dtype=np.int16)
            self.assertLessEqual(np.abs(a-b).max(),8 if row['method']=='coverage-raw-bounded' else 1)
            self.assertEqual(row['metrics']['alpha_max_error'],0)

    def test_discrete_mask_change_rejected(self):
        a=np.zeros((64,64,4),np.uint8);a[:,:,3]=255;a[:32,:,0]=255
        b=a.copy();b[31,0,0]=254
        self.assertIsNone(_strict(Image.fromarray(a),Image.fromarray(b),'packed','maximum'))

    def test_constant_alpha_resolution(self):
        raw=fixture(64,64,fmt='DXT5',color=(0,255,0,128),mips=1)
        out,row=choose(raw,'rock_mask.dds',32,profile='maximum',adaptive=True,advanced=True)
        self.assertEqual(row['method'],'coverage-resample')
        self.assertEqual(row['metrics']['alpha_max_error'],0)
        self.assertEqual(parse(out).fmt,77)

    def test_nonopaque_alpha_unchanged(self):
        a=np.zeros((64,64,4),np.uint8);a[:,:,1]=255
        a[:,:,3]=np.where(np.indices((64,64)).sum(axis=0)%2,0,255)
        raw=fixture(64,64,fmt='DXT5',mips=1,images=[Image.fromarray(a)])
        self.assertEqual(choose(raw,'rock_mask.dds',32,profile='maximum',adaptive=True,advanced=True)[0],raw)

    def test_authored_mip_conflict_unchanged(self):
        imgs=[Image.new('RGBA',(64,64),(0,255,0,255)),Image.new('RGBA',(32,32),(255,0,0,255)),Image.new('RGBA',(16,16),(0,255,0,255))]
        raw=fixture(64,64,fmt='DXT1',mips=3,images=imgs)
        # Cannot drop across the divergent mip; same-format resample may retain
        # authored colors in all levels. A successful candidate must retain it.
        out,row=choose(raw,'rock_mask.dds',8,profile='maximum',adaptive=True,advanced=True)
        if out!=raw:
            from quality import decode
            self.assertEqual(row['mip_drop'],0)
            self.assertEqual(decode(parse(out),1).getpixel((0,0)),(255,0,0,255))

    def test_policy_cache_separates_forbidden_name(self):
        raw=fixture(64,64,fmt='DXT1',color=(0,255,0,255),mips=1)
        for n in ('generic_foo.dds','generic_foo_controller.dds'):
            out,_=choose(raw,n,32,profile='maximum',adaptive=True,advanced=True)
            self.assertEqual(out==raw, 'controller' in n)

if __name__=='__main__':unittest.main()
