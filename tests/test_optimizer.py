import contextlib
from io import BytesIO, StringIO
from pathlib import Path
import struct
import tempfile
import unittest
import numpy as np
from PIL import Image
from dds import parse
from neurovram import choose,main,write_new,cache_stats
from quality import measure,decode,encode_bc1,bc3_color_blocks,semantic_measure
from ue5 import inventory

def fixture(w=64,h=64,fmt='DXT5',color=(70,130,190,255),mips=4,images=None,dxgi=None):
    chunks=[]
    for i in range(mips):
        im=images[i] if images else Image.new('RGBA',(max(1,w>>i),max(1,h>>i)),color)
        buffer=BytesIO();(im.convert('RGB') if fmt=='BC5' else im).save(buffer,format='DDS',pixel_format=fmt)
        blob=buffer.getvalue()
        if fmt=='BC5':
            hdr=bytearray(blob[:128]);hdr[84:88]=b'ATI2';blob=bytes(hdr)+blob[148:]
        d=parse(blob);chunks.append(d.levels[0])
        if i==0:header=bytearray(d.header)
    struct.pack_into('<I',header,28,mips)
    if dxgi is not None:
        header[84:88]=b'DX10'
        header+=struct.pack('<5I',dxgi,3,0,1,3)
    return bytes(header)+b''.join(chunks)

def raw_fixture(w=64,h=64,fmt=87,color=(255,0,0,255),mips=4):
    header=bytearray(fixture(w,h,mips=1)[:128])
    header[84:88]=b'DX10'
    struct.pack_into('<I',header,8,(struct.unpack_from('<I',header,8)[0]&~0x80000)|8)
    struct.pack_into('<I',header,20,w*4)
    struct.pack_into('<I',header,28,mips)
    header+=struct.pack('<5I',fmt,3,0,1,0)
    pixel=bytes((color[2],color[1],color[0],color[3]) if fmt in {87,91} else color)
    return bytes(header)+b''.join(pixel*(max(1,w>>i)*max(1,h>>i)) for i in range(mips))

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
    def test_bc3_color_block_reversal_and_equal(self):
        # BC3 uses a four-color palette even for reversed/equal endpoints.
        raw=fixture(4,4,mips=1)
        d=parse(raw)
        for endpoints in ((0x001f,0xf800),(0xf800,0x001f),(0x07e0,0x07e0)):
            block=bytes([255,255])+bytes(6)+struct.pack('<HHI',*endpoints,0xe4e4e4e4)
            src=parse(d.build(levels=[block]))
            out=parse(src.build(fmt=71,levels=[bc3_color_blocks(block)]))
            np.testing.assert_allclose(np.asarray(decode(src)),np.asarray(decode(out)),atol=1)

    def test_binary_alpha_exact(self):
        rgba=np.zeros((13,7,4),np.uint8)
        rgba[:,:3]=[255,0,0,255]
        img=Image.fromarray(rgba)
        raw=fixture(7,13,mips=1,images=[img])
        self.assertEqual(choose(raw,'albedo.dds',32,allow_bc1=True)[0],raw)
        new,row=choose(raw,'albedo.dds',32,allow_bc1=True,adaptive=True)
        self.assertEqual(parse(new).fmt,71)
        self.assertEqual(row['method'],'bc1-binary-alpha')
        self.assertEqual(row['saved_bytes'],parse(raw).payload_bytes//2)
        np.testing.assert_array_equal(np.asarray(decode(parse(raw))),np.asarray(decode(parse(new))))

    def test_binary_alpha_hidden_rgb_not_discarded(self):
        rgba=np.zeros((8,8,4),np.uint8);rgba[:,:,:3]=[255,0,0];rgba[:,:4,3]=255
        raw=fixture(8,8,mips=1,images=[Image.fromarray(rgba)])
        self.assertEqual(choose(raw,'albedo.dds',8,allow_bc1=True,adaptive=True)[0],raw)

    def test_adaptive_bc5_normal(self):
        raw=fixture(fmt='BC5',color=(128,128,0,255))
        self.assertEqual(choose(raw,'rock_normal.dds',32)[0],raw)
        new,row=choose(raw,'rock_normal.dds',32,adaptive=True)
        self.assertEqual(row['method'],'semantic-mip')
        self.assertEqual(parse(new).fmt,83)
        self.assertEqual(parse(new).width,32)
        self.assertLess(row['metrics']['max_normal_angle_deg'],0.1)

    def test_adaptive_normal_angle_rejects(self):
        ref=Image.new('RGBA',(64,64),(128,128,0,255))
        low=Image.new('RGBA',(32,32),(160,128,0,255))
        self.assertIsNone(semantic_measure(ref,low,'normal','maximum'))
        raw=fixture(fmt='BC5',mips=2,images=[ref,low])
        self.assertEqual(choose(raw,'rock_normal.dds',32,profile='maximum',adaptive=True)[0],raw)

    def test_adaptive_scalar_and_protected_maps(self):
        raw=fixture()
        _,row=choose(raw,'rock_roughness.dds',32,adaptive=True)
        self.assertEqual(row['method'],'semantic-mip')
        for name in ('rock_opacity.dds','rock_height.dds','rock_alpha.dds','rock_mask.dds','widgets/rock_roughness.dds'):
            self.assertEqual(choose(raw,name,32,adaptive=True)[0],raw)
        ref=Image.new('RGBA',(64,64),(64,0,0,255))
        other=Image.new('RGBA',(32,32),(64,30,0,255))
        self.assertIsNone(semantic_measure(ref,other,'scalar','maximum'))

    def test_raw_to_bc1_and_bc3(self):
        for fmt in (28,29,87,91):
            for alpha in (255,128):
                raw=raw_fixture(fmt=fmt,color=(255,0,0,alpha))
                self.assertEqual(choose(raw,'color.dds',64,allow_bc1=True)[0],raw)
                out,row=choose(raw,'color.dds',64,allow_bc1=True,adaptive=True)
                target=(72 if fmt in {29,91} else 71) if alpha==255 else (78 if fmt in {29,91} else 77)
                self.assertEqual(parse(out).fmt,target)
                self.assertEqual(row['saved_bytes'],parse(raw).payload_bytes*(7 if alpha==255 else 6)//8)
                self.assertEqual(row['metrics']['alpha_max_error'],0)
                self.assertEqual(decode(parse(out)).getpixel((0,0)),(255,0,0,alpha))
                self.assertEqual(choose(raw,'widgets/color.dds',64,allow_bc1=True,adaptive=True)[0],raw)

    def test_channel_formats_and_missing_channel_safety(self):
        for name,color,target in [('T_Roughness.dds',(128,0,0,255),80),
                                  ('T_Normal.dds',(128,128,0,255),83)]:
            raw=raw_fixture(color=color)
            new,row=choose(raw,name,64,allow_bc1=True,adaptive=True)
            self.assertEqual(parse(new).fmt,target)
            self.assertEqual(decode(parse(new)).getpixel((0,0)),color)
            self.assertTrue(row['saved_bytes']>0)
        for color in [(128,128,128,255),(128,0,0,128)]:
            raw=raw_fixture(color=color)
            self.assertEqual(choose(raw,'T_Roughness.dds',64,allow_bc1=True,adaptive=True)[0],raw)
        raw=fixture(fmt='BC5',color=(128,0,0,255))
        new,row=choose(raw,'T_Roughness.dds',64,allow_bc1=True,adaptive=True)
        self.assertEqual(parse(new).fmt,80)
        self.assertEqual(row['saved_bytes']*2,row['before_bytes'])
        self.assertEqual(decode(parse(new)).getpixel((0,0)),(128,0,0,255))

    def test_cache_separates_semantic_policies_and_copies_metrics(self):
        raw=fixture(color=(47,88,129,255))
        a,row=choose(raw,'A_Diffuse.dds',32)
        before=cache_stats()['hits']
        row['metrics']['ssim']=-1
        b,newrow=choose(raw,'B_Diffuse.dds',32)
        self.assertEqual(a,b)
        self.assertGreater(newrow['metrics']['ssim'],0)
        self.assertGreater(cache_stats()['hits'],before)
        self.assertEqual(choose(raw,'A_Normal.dds',32)[0],raw)

    def test_raw_pitch_mismatch(self):
        raw=bytearray(raw_fixture())
        struct.pack_into('<I',raw,20,999)
        with self.assertRaisesRegex(ValueError,'pitch'):parse(raw)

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
