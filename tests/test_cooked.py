import os
from pathlib import Path
import shutil
import tempfile
import unittest
from cooked import process_asset,CookedTools
from batch import run_game
from pak import optimize_archive
from test_optimizer import fixture
from test_pak import FakeRepak

class FakeCooked:
    """Serializer test-double; file bytes are synthetic DDS data."""
    def export(self,asset,out):(out/'texture.dds').write_bytes(asset.read_bytes())
    def validate(self,asset,out):pass
    def inject(self,asset,texture,out):
        (out/'texture.uasset').write_bytes(texture.read_bytes())
        for ext in ('.uexp','.ubulk'):
            if asset.with_suffix(ext).exists():shutil.copyfile(asset.with_suffix(ext),out/('texture'+ext))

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
