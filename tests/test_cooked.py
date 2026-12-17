import os
from pathlib import Path
import shutil
import tempfile
import unittest
from cooked import process_asset,CookedTools
from batch import run_game
from pak import optimize_archive
from test_optimizer import fixture,raw_fixture
from dds import parse
from test_pak import FakeRepak

class FakeCooked:
    """Serializer test-double; file bytes are synthetic DDS data."""
    def export(self,asset,out):(out/'texture.dds').write_bytes(asset.read_bytes())
    def validate(self,asset,out):pass
    def inject(self,asset,texture,out):
        (out/'texture.uasset').write_bytes(texture.read_bytes())
        for ext in ('.uexp','.ubulk'):
            if asset.with_suffix(ext).exists():shutil.copyfile(asset.with_suffix(ext),out/('texture'+ext))

    def inject_bc3(self,asset,texture,out):
        self.inject(asset,texture,out)

    def inject_bc1(self,asset,texture,out):
        self.inject(asset,texture,out)

class CookedTests(unittest.TestCase):
    def setUp(self):
        self.files={'.uasset':fixture(),'.uexp':b'example','.ubulk':b'bulk'}
    def test_verified_roundtrip(self):
        replacement,row=process_asset('albedo.uasset',self.files,FakeCooked(),max_size=32)
        self.assertTrue(row['roundtrip_verified']);self.assertEqual(set(replacement),set(self.files))
        self.assertEqual(row['saved_bytes'],4096)
    def test_reject_sidecar_set_change(self):
        class Missing(FakeCooked):
            def inject(self,a,t,o):super().inject(a,t,o);(o/'texture.ubulk').unlink()
        replacement,row=process_asset('albedo.uasset',self.files,Missing(),max_size=32)
        self.assertIsNone(replacement);self.assertEqual(row['saved_bytes'],0)
        self.assertEqual(row['sidecar_fallbacks'],1)
    def test_retry_shallower_preserves_bulk(self):
        from dds import parse
        class MissingDeep(FakeCooked):
            def inject(self,a,t,o):
                super().inject(a,t,o)
                if parse(t.read_bytes()).width<32:(o/'texture.ubulk').unlink()
        replacement,row=process_asset('albedo.uasset',self.files,MissingDeep(),max_size=8)
        self.assertEqual(row['output_width'],32)
        self.assertEqual(row['sidecar_fallbacks'],2)
        self.assertTrue(row['roundtrip_verified']);self.assertEqual(set(replacement),set(self.files))
    def test_reject_unexpected_sidecar(self):
        class Extra(FakeCooked):
            def inject(self,a,t,o):super().inject(a,t,o);(o/'other').write_bytes(b'bad')
        with self.assertRaisesRegex(ValueError,'sidecar set changed'):
            process_asset('albedo.uasset',self.files,Extra(),max_size=32)
    def test_reject_invalid_roundtrip(self):
        class Invalid(FakeCooked):
            def inject(self,a,t,o):super().inject(a,t,o);(o/'texture.uasset').write_bytes(a.read_bytes())
        with self.assertRaisesRegex(ValueError,'payload mismatch'):
            process_asset('albedo.uasset',self.files,Invalid(),max_size=32)
    def test_pak_group(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);game=root/'game';game.mkdir()
            source=game/'content.pak';source.write_bytes(b'original')
            adapter=FakeRepak({'Texture/albedo'+ext:data for ext,data in self.files.items()})
            report=optimize_archive(source,root/'patch.pak',adapter=adapter,cooked_tools=FakeCooked(),max_size=32)
            self.assertTrue(report['verified'])
            self.assertEqual(len(report['changed']),1)
            self.assertEqual(set(adapter.packed),set(adapter.original))
            self.assertEqual(source.read_bytes(),b'original')
    def test_loose_group(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);game=root/'game';game.mkdir()
            for ext,data in self.files.items():(game/('albedo'+ext)).write_bytes(data)
            report=run_game(game,root/'out',max_size=32,cooked_tools=FakeCooked())
            self.assertEqual(report['changed'],1)
            dest=Path(report['cooked'][0]['output'])
            self.assertEqual({p.suffix for p in dest.iterdir()},set(self.files))
            self.assertEqual((game/'albedo.uasset').read_bytes(),self.files['.uasset'])
    def test_cooked_bc1_opt_in(self):
        result,row=process_asset('BookDIFFUSE.uasset',self.files,FakeCooked(),max_size=64)
        self.assertIsNone(result)
        result,row=process_asset('BookDIFFUSE.uasset',self.files,FakeCooked(),max_size=64,allow_cooked_bc1=True)
        self.assertEqual(parse(result['.uasset']).fmt,71)
        self.assertFalse(row['format_preserved'])
        self.assertEqual(row['saved_bytes'],parse(self.files['.uasset']).payload_bytes//2)
        self.assertTrue(row['roundtrip_verified'])

    def test_bc1_protects_semantics_and_alpha(self):
        for name in ('Unknown.uasset','DiffuseNormal.uasset','DiffuseAlpha.uasset'):
            with self.subTest(name=name):
                result,_=process_asset(name,self.files,FakeCooked(),max_size=64,allow_cooked_bc1=True)
                self.assertIsNone(result)
        files=dict(self.files,**{'.uasset':fixture(color=(70,130,190,100))})
        result,_=process_asset('Diffuse.uasset',files,FakeCooked(),max_size=64,allow_cooked_bc1=True)
        self.assertIsNone(result)

    def test_bc1_protects_alpha_in_lower_mip(self):
        from PIL import Image
        images=[Image.new('RGBA',(64>>i,64>>i),(70,130,190,128 if i==2 else 255))
                for i in range(4)]
        files={'.uasset':fixture(images=images)}
        result,row=process_asset('Diffuse.uasset',files,FakeCooked(),max_size=64,allow_cooked_bc1=True)
        self.assertIsNone(result)
        self.assertEqual(row['bc1_gate'],'nonopaque_source_mip')

    def test_bc1_rejected_falls_back_to_mip_only(self):
        class Invalid(FakeCooked):
            def inject_bc1(self,a,t,o):
                super().inject(a,t,o)
                (o/'texture.uasset').write_bytes(a.read_bytes())
        result,row=process_asset('Diffuse.uasset',self.files,Invalid(),max_size=32,allow_cooked_bc1=True)
        self.assertTrue(row['format_preserved'])
        self.assertEqual(parse(result['.uasset']).fmt,77)
        self.assertIn('payload mismatch',row['bc1_rejected'])

    def test_adaptive_raw_cooked_bc3(self):
        files={'.uasset':raw_fixture(color=(255,0,0,128))}
        out,row=process_asset('Color.uasset',files,FakeCooked(),max_size=64,allow_cooked_bc1=True,adaptive=True)
        self.assertEqual(parse(out['.uasset']).fmt,77)
        self.assertTrue(row['roundtrip_verified'])
        self.assertEqual(row['saved_bytes']*4,row['before_bytes']*3)

    def test_cooked_bc7_to_bc1(self):
        # Synthetic opaque BC7 mode 6 block, independent of the game assets.
        header=fixture(16,16,mips=1,dxgi=98)[:148]
        bits=64;pos=7
        for v in (35,35,65,65,95,95,127,127):
            bits|=v<<pos;pos+=7
        bits|=3<<pos
        files={'.uasset':header+bits.to_bytes(16,'little')*16}
        result,row=process_asset('Color.uasset',files,FakeCooked(),max_size=16,allow_cooked_bc1=True)
        self.assertEqual(parse(result['.uasset']).fmt,71)
        self.assertEqual(row['saved_bytes'],128)

    def test_pak_bc1_flag(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);game=root/'game';game.mkdir()
            source=game/'content.pak';source.write_bytes(b'original')
            adapter=FakeRepak({'Texture/Diffuse'+ext:data for ext,data in self.files.items()})
            report=optimize_archive(source,root/'patch.pak',adapter=adapter,cooked_tools=FakeCooked(),
                                    max_size=64,allow_cooked_bc1=True)
            self.assertTrue(report['verified'])
            self.assertFalse(report['changed'][0]['format_preserved'])
            self.assertEqual(source.read_bytes(),b'original')

    def test_optional_real_sample(self):
        script=os.getenv('NEUROVRAM_DDS_TOOL')
        stem=os.getenv('NEUROVRAM_COOKED_SAMPLE')
        if not script or not stem:self.skipTest('external serializer/sample not configured')
        p=Path(stem)
        files={ext:p.with_suffix(ext).read_bytes() for ext in ('.uasset','.uexp','.ubulk')}
        replacement,row=process_asset(p.name,files,CookedTools(script,'5.0'),max_size=128)
        self.assertTrue(row['roundtrip_verified'])
        self.assertEqual(row['output_width'],128)
        self.assertEqual(row['saved_bytes'],32768)
