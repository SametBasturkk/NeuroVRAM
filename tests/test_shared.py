import json
import tempfile
import unittest
from pathlib import Path
from shared_cooked import exact_candidate,process_shared
from dds import parse
from test_optimizer import raw_fixture,fixture

class Shared(unittest.TestCase):
    def test_exact_only(self):
        raw=raw_fixture(16,16,color=(17,128,222,137),mips=3)
        candidate=exact_candidate(raw,['PF_BC7'])
        self.assertIsNotNone(candidate)
        self.assertEqual(parse(candidate[0]).width,16)
        self.assertIsNone(exact_candidate(raw,[]))

    def test_atomic_group_and_sibling_verification(self):
        for damage in (False,True):
            with tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp)
                original,export,edit,verify=[root/n for n in ('original','export','edit','verify')]
                for p in original,export,edit,verify:p.mkdir()
                asset=original/'texture.uasset';asset.write_bytes(b'original')
                raw=raw_fixture(16,16,color=(17,128,222,137),mips=3)
                atlas=fixture(16,16,fmt='DXT1',mips=3)
                (export/'texture.0.dds').write_bytes(raw)
                (export/'texture.1.dds').write_bytes(atlas)
                class Fake:
                    def validate(self,*args):pass
                    def run(self,asset,mode,out,**kw):
                        if mode=='export':
                            (out/'neurovram-inventory.json').write_text(json.dumps([
                                dict(index=0,**{'class':'Texture2D'},format='PF_B8G8R8A8',empty=False,targets=['PF_BC7']),
                                dict(index=1,**{'class':'LightMapTexture2D'},format='PF_DXT1',empty=False,targets=['PF_BC7'])]))
                        else:(out/'texture.uasset').write_bytes(b'changed')
                    def export(self,asset,out):
                        for p in export.glob('*.dds'):(out/p.name).write_bytes(p.read_bytes())
                        if damage:(out/'texture.1.dds').write_bytes(atlas[:-1])
                result,row=process_shared('shared.uasset',{'.uasset':b'original'},Fake(),asset,export,edit,verify,list(export.glob('*.dds')),{},lambda:None,True)
                self.assertEqual(result is None,damage)
                if not damage:self.assertTrue(row['roundtrip_verified'])
                self.assertEqual(asset.read_bytes(),b'original')
