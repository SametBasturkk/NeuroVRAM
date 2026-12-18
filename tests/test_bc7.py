import unittest
from PIL import Image
from bc7 import candidate
from dds import parse
from quality import decode
from test_optimizer import raw_fixture


class Mode5(unittest.TestCase):
    def test_anchor_flip_edges_and_colorspace(self):
        for fmt,target in [(87,98),(29,99)]:
            d=parse(raw_fixture(13,9,fmt=fmt,mips=1))
            im=Image.new('RGBA',(13,9))
            for y in range(9):
                for x in range(13):
                    v=255*(1-x%2)
                    im.putpixel((x,y),(v,v,v,255*(1-y%2)))
            src=parse(d.build(levels=[im.tobytes()]))
            out,_=candidate(src,src.payload_bytes)
            self.assertEqual(parse(out).fmt,target)
            self.assertEqual(decode(parse(out)).tobytes(),im.tobytes())

    def test_all_solid_rgb_and_rotated_component(self):
        from bc7 import encode
        im=Image.new('RGBA',(64,64))
        for i in range(256):
            x,y=(i%16)*4,(i//16)*4
            im.paste((i,(i+73)%256,(i+129)%256,137),(x,y,x+4,y+4))
        src=parse(raw_fixture(64,64,fmt=28,mips=1))
        restored=decode(parse(src.build(fmt=98,levels=[encode(im)])))
        self.assertEqual(restored.tobytes(),im.tobytes())
        im=Image.new('RGBA',(4,4))
        for y,v in enumerate((11,32,54,75)):
            im.paste((v,128,128,128),(0,y,4,y+1))
        src=parse(raw_fixture(4,4,fmt=28,mips=1))
        payload=encode(im)
        self.assertEqual((payload[0]>>6)&3,1)
        self.assertEqual(decode(parse(src.build(fmt=98,levels=[payload]))).tobytes(),im.tobytes())

    def test_late_mip_rejects_whole_chain(self):
        d=parse(raw_fixture(mips=3))
        levels=list(d.levels)
        levels[-1]=bytes(range(256))*4
        self.assertIsNone(candidate(parse(d.build(levels=levels)),d.payload_bytes))
