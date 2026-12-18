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
