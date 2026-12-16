import contextlib
from io import BytesIO, StringIO
from pathlib import Path
import struct
import tempfile
import unittest
import numpy as np
from PIL import Image
from dds import parse
from neurovram import choose,main,write_new
from quality import measure,decode
from ue5 import inventory

def fixture(w=64,h=64,fmt='DXT5',color=(70,130,190,255),mips=4,images=None,dxgi=None):
    chunks=[]
    for i in range(mips):
        im=images[i] if images else Image.new('RGBA',(max(1,w>>i),max(1,h>>i)),color)
        buffer=BytesIO();im.save(buffer,format='DDS',pixel_format=fmt)
        d=parse(buffer.getvalue());chunks.append(d.levels[0])
        if i==0:header=bytearray(d.header)
    struct.pack_into('<I',header,28,mips)
    if dxgi is not None:
        header[84:88]=b'DX10'
        header+=struct.pack('<5I',dxgi,3,0,1,3)
    return bytes(header)+b''.join(chunks)

class Tests(unittest.TestCase):
    def test_mip_reduction(self):
        raw=fixture();new,result=choose(raw,'albedo.dds',32)
        self.assertEqual(parse(new).width,32)
        self.assertEqual(parse(new).levels,parse(raw).levels[1:])
        self.assertEqual(result['saved_bytes'],4096)
    def test_bc1(self):
        raw=fixture();new,result=choose(raw,'albedo.dds',64,allow_bc1=True)
        self.assertEqual(parse(new).fmt,71)
        self.assertEqual(parse(new).payload_bytes,parse(raw).payload_bytes//2)
        self.assertGreater(result['metrics']['ssim'],.95)
    def test_bc7_to_bc1(self):
        # Mode 6 BC7 block: identical endpoints, opaque alpha, zero indices.
        header=bytearray(fixture(16,16,mips=1,dxgi=98)[:148])
        bits=64;pos=7
        for v in (35,35,65,65,95,95,127,127):
            bits|=v<<pos;pos+=7
        bits|=3<<pos
        raw=bytes(header)+bits.to_bytes(16,'little')*16
        original=parse(raw)
        self.assertEqual(decode(original).getpixel((0,0)),(71,131,191,255))
        new,_=choose(raw,'color.dds',16,allow_bc1=True)
        self.assertEqual(parse(new).fmt,71)
    def test_srgb(self):
        raw=fixture(dxgi=78);new,_=choose(raw,'albedo.dds',64,allow_bc1=True)
        self.assertEqual(parse(new).fmt,72)
        self.assertEqual(parse(new).alpha_mode,3)
    def test_alpha(self):
        raw=fixture(color=(70,130,190,100));new,_=choose(raw,'albedo.dds',64,allow_bc1=True)
        self.assertEqual(new,raw)
    def test_detail_gate(self):
        a=np.indices((64,64)).sum(axis=0)%2
        im=Image.fromarray((a*255).astype('uint8')).convert('RGBA')
        small=Image.new('RGBA',(32,32),(127,127,127,255))
        raw=fixture(mips=2,images=[im,small])
        new,_=choose(raw,'albedo.dds',32)
        self.assertEqual(raw,new)
    def test_protected(self):
        raw=fixture()
        self.assertEqual(choose(raw,'T_rock_normal.dds',32,allow_bc1=True)[0],raw)
    def test_concatenated_semantic_names(self):
        raw=fixture()
        for name in ('ChairNORMALS','Metalness','CarpetTransparency','BookSpecular','ClockREFLECTION','GamesRefl','GramophoneREF2L','LampGLOW','DeskLock1Magic','EndingLogo','RippedPaintingNorm','RippedPaintingOp','T_Burst_M'):
            self.assertEqual(choose(raw,name+'.dds',32,profile='maximum')[0],raw)
    def test_metric_early_rejection(self):
        a=Image.new('RGBA',(64,64),(0,0,0,255))
        b=Image.new('RGBA',(64,64),(255,255,255,255))
        self.assertIsNone(measure(a,b,min_psnr=27,exact_alpha=True))
        self.assertIsNone(measure(a,Image.new('RGBA',(64,64),(0,0,0,0)),exact_alpha=True))
        self.assertEqual(measure(a,a),measure(a,a,min_psnr=40,exact_alpha=True))
    def test_maximum_keeps_exact_alpha(self):
        a=Image.new('RGBA',(64,64),(60,130,190,255))
        b=Image.new('RGBA',(32,32),(60,130,190,0))
        raw=fixture(mips=2,images=[a,b])
        self.assertEqual(choose(raw,'diffuse.dds',32,profile='maximum')[0],raw)
    def test_bad_dds(self):
        for data in [b'DDS ',fixture()[:-1],fixture()+b'0']:
            with self.assertRaises(ValueError):parse(data)
        data=bytearray(fixture());struct.pack_into('<I',data,112,0x200)
        with self.assertRaises(ValueError):parse(data)
    def test_nonmultiple(self):
        raw=fixture(13,7,mips=3);new,_=choose(raw,'color.dds',13,allow_bc1=True)
        self.assertEqual(decode(parse(new)).size,(13,7))
        self.assertEqual(parse(new).fmt,71)
    def test_equal_metrics(self):
        im=Image.new('RGBA',(13,7),'blue')
        self.assertAlmostEqual(measure(im,im)['ssim'],1)
        self.assertEqual(measure(im,im)['alpha_max_error'],0)
    def test_single_mip_header(self):
        d=parse(fixture(mips=2));new=parse(d.build(drop=1))
        self.assertEqual(len(new.levels),1)
        self.assertEqual(struct.unpack_from('<I',new.header,28)[0],0)
        self.assertFalse(struct.unpack_from('<I',new.header,8)[0]&0x20000)
    def test_cli_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);src=root/'game';src.mkdir();out=root/'out'
            file=src/'albedo.dds';raw=fixture();file.write_bytes(raw)
            with contextlib.redirect_stdout(StringIO()):
                main([str(src),'--max-size','32'])
                self.assertFalse(out.exists())
                main([str(src),'--max-size','32','--output',str(out)])
            self.assertEqual(file.read_bytes(),raw)
            saved=(out/file.name).read_bytes()
            with self.assertRaises(FileExistsError):write_new(out/file.name,b'broken',out)
            self.assertEqual((out/file.name).read_bytes(),saved)
            with contextlib.redirect_stderr(StringIO()),self.assertRaises(SystemExit):
                main([str(src),'--output',str(src/'inside')])
    def test_ue5_inventory(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'foo.utoc').touch();(root/'foo.ucas').touch();(root/'bar.pak').touch()
            rows=list(inventory(root));self.assertEqual(len(rows),3)
            self.assertTrue(all(r['paired'] for r in rows if r['type']=='iostore'))

if __name__=='__main__':unittest.main()
