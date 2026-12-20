import json
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from archive_key import ArchiveKey
from batch import run_game
from cue_reader import CueReader,pak_layout,select_usmap
from pak import optimize_archive
from test_optimizer import fixture
from test_pak import FakeRepak

class V22(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.game=self.root/'game';self.game.mkdir()
        self.pak=self.game/'a.pak';self.pak.write_bytes(b'original')
    def test_wukong_structure(self):
        footer=bytearray(223)
        struct.pack_into('<II',footer,17,0x5a6f12e1,11)
        struct.pack_into('<QQ',footer,27,8,16)
        self.pak.write_bytes(bytes(32)+footer)
        self.assertEqual(pak_layout(self.pak),'wukong')
        struct.pack_into('<QQ',footer,27,8,1000)
        self.pak.write_bytes(bytes(32)+footer)
        self.assertIsNone(pak_layout(self.pak))
    def test_fallback_analysis_no_patch(self):
        class Broken(FakeRepak):
            def info(self,p):raise RuntimeError('unsupported')
        fallback=FakeRepak({'Textures/albedo.dds':fixture()})
        with patch('cue_reader.fallback',return_value=fallback):
            r=run_game(self.game,self.root/'output',adapter=Broken({}),max_size=32)
        self.assertEqual(r['patches'],0)
        self.assertEqual(r['changed'],0)
        self.assertGreater(r['read_only_candidate_bytes'],0)
        self.assertEqual(len(r['read_only']),1)
        self.assertEqual(self.pak.read_bytes(),b'original')
        self.assertIsNone(fallback.packed)
    def test_signed_read_only(self):
        self.pak.with_suffix('.sig').write_bytes(b'fixture signature')
        fake=FakeRepak({'t.dds':fixture()})
        r=run_game(self.game,self.root/'output',adapter=fake,max_size=32,archive_key=ArchiveKey('00'*32))
        self.assertEqual(len(r['read_only']),1)
        self.assertEqual(r['patches'],0)
        self.assertFalse(list((self.root/'output').rglob('*.pak')))
        with self.assertRaises(ValueError):
            optimize_archive(self.pak,self.root/'new.pak',adapter=fake,analysis_only=True)
        self.assertEqual(self.pak.with_suffix('.sig').read_bytes(),b'fixture signature')
    def test_mapping_ambiguity(self):
        x=self.game/'a.usmap';x.write_bytes(b'a')
        self.assertEqual(select_usmap(self.game),x)
        (self.game/'b.usmap').write_bytes(b'b')
        self.assertIsNone(select_usmap(self.game))
        self.assertEqual(select_usmap(self.game,x),x)
    def test_invalid_index(self):
        cue=CueReader('/fake')
        for names in [['../evil'],['A','a'],[1]]:
            with patch.object(cue,'_run',return_value=json.dumps(names).encode()):
                with self.assertRaises(ValueError):cue.entries(self.pak,'../../../')
