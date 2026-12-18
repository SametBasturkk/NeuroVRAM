import unittest
from PIL import Image
from lighting import assess_mip
from dds import parse
from test_optimizer import fixture


class Lighting(unittest.TestCase):
    def test_exact_still_requires_atlas_validation(self):
        d=parse(fixture(fmt='DXT1'))
        self.assertEqual(assess_mip(d)['reason'],'needs atlas validation')

    def test_coefficients(self):
        for channel,reason in [(0,'channel outlier'),(3,'alpha mismatch')]:
            low=[255]*4
            low[channel]=0
            d=parse(fixture(mips=2,images=[Image.new('RGBA',(64,64),'white'),
                                          Image.new('RGBA',(32,32),tuple(low))]))
            row=assess_mip(d)
            self.assertEqual(row['reason'],reason)
            self.assertEqual(row['max_error'][channel],255)
