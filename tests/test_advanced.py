import unittest
import numpy as np
from PIL import Image
from test_optimizer import fixture,raw_fixture
from neurovram import choose
from quality import decode
from dds import parse
from budget import select

class AdvancedTests(unittest.TestCase):
    def test_constant_exact_same_format(self):
        raw=fixture(w=64,h=32,color=(0,255,0,255))
        out,row=choose(raw,'rock_albedo.dds',64,adaptive=True,advanced=True)
        self.assertEqual(row['method'],'constant-exact')
        self.assertEqual((parse(out).width,parse(out).height),(8,4))
        self.assertEqual(row['metrics']['ssim'],1)
        self.assertEqual(decode(parse(out)).getextrema(),decode(parse(raw)).getextrema())
        self.assertEqual(choose(raw,'rock_albedo.dds',64,adaptive=True)[0],raw)
        self.assertEqual(choose(raw,'ui/rock_albedo.dds',64,adaptive=True,advanced=True)[0],raw)
    def test_authored_mip_disagrees(self):
        images=[Image.new('RGBA',(64>>i,64>>i),(0,255 if i==0 else 0,0,255)) for i in range(4)]
        raw=fixture(images=images)
        self.assertEqual(choose(raw,'albedo.dds',64,adaptive=True,advanced=True)[0],raw)
    def test_intermediate_resample(self):
        w=64
        x=np.broadcast_to(np.arange(w,dtype=np.uint8)[None,:]*3,(w,w))
        a=np.zeros((w,w,4),dtype=np.uint8);a[:,:,:3]=x[:,:,None];a[:,:,3]=255
        raw=fixture(w,w,fmt='DXT5',mips=1,images=[Image.fromarray(a)])
        out,row=choose(raw,'rock_albedo.dds',32,profile='maximum',adaptive=True,advanced=True)
        baseline,prior=choose(raw,'rock_albedo.dds',32,profile='maximum',adaptive=True,advanced=True,classic='v15')
        self.assertEqual(prior['method'],'adaptive-resample')
        self.assertIn(parse(baseline).width,(40,48))
        self.assertLessEqual(len(out),len(baseline))
        self.assertEqual(parse(out).width,32)
        self.assertEqual(row['metrics']['alpha_max_error'],0)
        self.assertGreaterEqual(row['metrics']['psnr_db'],27)
        self.assertLess(len(out),len(raw))
        self.assertGreaterEqual(row['metrics']['ssim'],.85)
    def test_nonopaque_protected(self):
        raw=raw_fixture(color=(255,0,0,128),mips=1)
        out,_=choose(raw,'albedo.dds',32,adaptive=True,advanced=True)
        self.assertEqual(raw,out)
    def test_scalar_bc3_to_bc4(self):
        images=[]
        for i in range(4):
            w=64>>i;im=Image.new('RGBA',(w,w),(255,0,0,255));im.paste((0,0,0,255),(0,0,w//2,w));images.append(im)
        raw=fixture(images=images)
        out,row=choose(raw,'rock_roughness.dds',64,allow_bc1=True,adaptive=True,advanced=True)
        self.assertEqual(parse(out).fmt,80)
        self.assertEqual(row['saved_bytes'],parse(raw).payload_bytes//2)
        # Nondefault green channel cannot be removed.
        raw=fixture(color=(255,255,0,255))
        out,_=choose(raw,'rock_roughness.dds',64,allow_bc1=True,adaptive=True,advanced=True)
        self.assertEqual(parse(out).fmt,77)
    def test_bc1_refinement_valid(self):
        from advanced import refine_bc1
        from quality import encode_bc1
        rng=np.random.default_rng(41)
        pixels=rng.integers(0,256,(19,17,4),dtype=np.uint8);pixels[:,:,3]=255
        img=Image.fromarray(pixels)
        baseline=encode_bc1(img);improved=refine_bc1(img,baseline)
        raw=parse(fixture(17,19,fmt='DXT1',mips=1))
        self.assertEqual(len(improved),len(baseline))
        self.assertEqual(decode(parse(raw.build(levels=[improved]))).getchannel('A').getextrema(),(255,255))
        self.assertEqual(improved,refine_bc1(img,baseline))
    def test_budget(self):
        def row(name,bytes,ssim,psnr):
            return dict(file=name,saved_bytes=bytes,metrics=dict(ssim=ssim,psnr_db=psnr))
        rows=[row('lossy',20,.9,30),row('exact',5,1,99),row('nice',10,.99,45)]
        self.assertEqual([x['file'] for x in select(rows,10)],['exact','nice'])
        self.assertEqual(len(select(rows,100)),3)
        self.assertEqual(len(select(rows,0)),3)
        with self.assertRaises(ValueError):select(rows,-1)
if __name__=='__main__':unittest.main()
