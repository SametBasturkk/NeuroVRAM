import unittest
from concurrent.futures import ThreadPoolExecutor
from PIL import Image
import cpu
from dds import parse
from quality import decode
from test_optimizer import raw_fixture

class Encoder(unittest.TestCase):
    @unittest.skipUnless(cpu._hq is not None,'native HQ encoder not built')
    def test_formats_and_partial_blocks(self):
        image=Image.new('RGBA',(13,9),(255,0,0,255))
        for fmt in (71,72,77,78,80,83,98,99):
            src=parse(raw_fixture(13,9,mips=1,fmt=29 if fmt in (72,78,99) else 87))
            with ThreadPoolExecutor(4) as pool:
                outputs=list(pool.map(lambda _:cpu.encode_hq(image,fmt),range(8)))
            self.assertTrue(all(x==outputs[0] for x in outputs))
            restored=decode(parse(src.build(fmt=fmt,levels=[outputs[0]])))
            self.assertEqual(restored.size,image.size)
            self.assertGreaterEqual(restored.getchannel('R').getextrema()[0],254)
        image.putalpha(128)
        self.assertIsNone(cpu.encode_hq(image,71))

    @unittest.skipUnless(cpu._hq is not None and hasattr(cpu._hq,'nv_resample'),'stb not built')
    def test_resample_constant_and_residual(self):
        from advanced import residual_resize
        image=Image.new('RGBA',(17,13),(73,129,211,137))
        for srgb in (False,True):
            for f in (4,5):
                scaled=cpu.resample_hq(image,(11,7),srgb,filter_id=f)
                self.assertEqual(scaled.size,(11,7))
                self.assertEqual(scaled.getchannel('A').getextrema(),(137,137))
                self.assertLessEqual(max(abs(a-b) for a,b in zip(scaled.getpixel((5,3)),image.getpixel((0,0)))),1)
        self.assertEqual(residual_resize(image,(11,7)).getpixel((5,3)),image.getpixel((0,0)))

    @unittest.skipUnless(cpu._hq is not None and hasattr(cpu._hq,'nv_encode_extra'),'CVTT/BC7E not built')
    def test_extra_partial_blocks_and_threads(self):
        image=Image.new('RGBA',(13,9),(255,0,0,255))
        for fmt,backend in [(71,0),(77,0),(80,0),(83,0),(98,0),(98,1)]:
            src=parse(raw_fixture(13,9,fmt=87,mips=1))
            with ThreadPoolExecutor(4) as pool:
                outputs=list(pool.map(lambda _:cpu.encode_extra(image,fmt,backend=backend),range(4)))
            self.assertTrue(all(x==outputs[0] for x in outputs))
            restored=decode(parse(src.build(fmt=fmt,levels=[outputs[0]])))
            self.assertEqual(restored.size,image.size)
            self.assertGreaterEqual(restored.getchannel('R').getextrema()[0],250)
