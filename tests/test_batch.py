import json
from pathlib import Path
import tempfile
import unittest
from batch import run_game,discover
from test_optimizer import fixture
from test_pak import FakeRepak

class BatchTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.game=self.root/'Game';self.game.mkdir()
        self.out=self.root/'output'
        self.dds=self.game/'albedo.dds';self.dds.write_bytes(fixture())
        self.pak=self.game/'content.pak';self.pak.write_bytes(b'original PAK')
        self.fake=FakeRepak({'Textures/albedo.dds':fixture(),'asset.uasset':b'cooked'})
    def test_complete_job(self):
        events=[]
        report=run_game(self.game,self.out,max_size=32,adapter=self.fake,notify=events.append,workers=2)
        self.assertEqual(report['workers'],2);self.assertEqual(report['packages'][0]['workers'],2)
        self.assertEqual(report['changed'],2);self.assertEqual(report['patches'],1)
        session=Path(report['output'])
        self.assertTrue((session/'patches/content_NeuroVRAM_P.pak').exists())
        self.assertTrue((session/'loose-dds/albedo.dds').exists())
        self.assertEqual(json.loads((session/'report.json').read_text())['changed'],2)
        self.assertEqual(self.dds.read_bytes(),fixture())
        self.assertEqual(self.pak.read_bytes(),b'original PAK')
        self.assertTrue(any(x['type']=='stats' for x in events))
    def test_dry_run(self):
        report=run_game(self.game,max_size=32,adapter=self.fake)
        self.assertEqual(report['changed'],2);self.assertIsNone(report['output'])
        self.assertFalse(self.out.exists())
    def test_multiple_sessions(self):
        a=run_game(self.game,self.out,max_size=32,adapter=self.fake)
        b=run_game(self.game,self.out,max_size=32,adapter=self.fake)
        self.assertNotEqual(a['output'],b['output'])
    def test_missing_repak(self):
        report=run_game(self.game,self.out,max_size=32,repak='/definitely/missing/repak')
        self.assertEqual(len(report['failed']),1);self.assertEqual(report['changed'],1)
    def test_cancel(self):
        report=run_game(self.game,self.out,cancel=lambda:True,adapter=self.fake)
        self.assertTrue(report['cancelled']);self.assertEqual(report['changed'],0)
    def test_nested_output_rejected(self):
        with self.assertRaises(ValueError):run_game(self.game,self.game/'out',adapter=self.fake)
    def test_cooked_skip(self):
        (self.game/'foo.utoc').touch();(self.game/'foo.ucas').touch()
        (self.game/'texture.uasset').touch()
        report=run_game(self.game,max_size=32,adapter=self.fake)
        self.assertEqual(report['counts']['.utoc'],1)
        self.assertEqual(report['counts']['.uasset'],1)
        self.assertIn('header_error',report['iostore'][0])
    def test_discover_no_symlink(self):
        (self.game/'alias.dds').symlink_to(self.dds)
        self.assertEqual(len(discover(self.game)),2)
