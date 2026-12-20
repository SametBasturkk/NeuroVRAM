import hashlib
import json
import shutil
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from archive_key import ArchiveKey
from batch import run_game
from cue_reader import CueReader,pak_layout,select_usmap
from pak import Repak,optimize_archive
from scripts.wukong_fixture import single_entry_wukong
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
    @unittest.skipUnless(shutil.which('repak') or (Path(__file__).resolve().parents[1]/'bin/repak').is_file(), 'repak required')
    def test_wukong_modern_fixture(self):
        src=self.root/'input';src.mkdir()
        payload=b'neurovram test data'
        (src/'fixture.txt').write_bytes(payload)
        plain=self.root/'plain.pak'
        Repak().pack(src,plain,'../../../','V11')
        raw=plain.read_bytes()
        custom=single_entry_wukong(raw,payload)
        self.pak.write_bytes(custom)
        self.assertEqual(pak_layout(self.pak),'wukong')
        footer=custom[-223:]
        offset,size=struct.unpack_from('<QQ',footer,27)
        self.assertEqual(offset,54+len(payload))
        self.assertEqual(custom[54:offset],payload)
        primary=custom[offset:offset+size]
        self.assertEqual(hashlib.sha1(primary).digest(),footer[43:63])
        pos=4+struct.unpack_from('<I',primary)[0]+12
        for _ in range(2):
            start,length=struct.unpack_from('<QQ',primary,pos+4)
            self.assertEqual(hashlib.sha1(custom[start:start+length]).digest(),primary[pos+20:pos+40])
            pos+=40
        self.assertEqual(plain.read_bytes(),raw)
        with self.assertRaises(ValueError):single_entry_wukong(raw,b'bad')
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
        for names in [['../evil'],['/../evil'],['//evil'],['/'],['/C:/evil'],['A','a'],['A','/a'],['/A','A'],[1]]:
            with patch.object(cue,'_run',return_value=json.dumps(names).encode()):
                with self.assertRaises(ValueError):cue.entries(self.pak,'../../../')


    def test_cue_virtual_root_roundtrip(self):
        cue=CueReader('/fake')
        def response(command,source,*args):
            if command=='list':return json.dumps(['/fixture.txt','Game/Textures/T_Wall.uasset']).encode()
            if command=='get':
                self.assertEqual(args,('/fixture.txt',))
                return b'payload'
            if command=='types':
                self.assertEqual(args,('/fixture.txt',))
                return b'["UTexture2D"]'
            self.fail('unexpected command')
        with patch.object(cue,'_run',side_effect=response) as call:
            self.assertEqual(cue.entries(self.pak,'../../../'),['fixture.txt','Game/Textures/T_Wall.uasset'])
            self.assertEqual(cue.get(self.pak,'../../../','fixture.txt'),b'payload')
            self.assertEqual(cue.types(self.pak,'fixture.txt'),['UTexture2D'])
            self.assertEqual(call.call_count,3)
            for invalid in ('/fixture.txt','../fixture.txt','missing'):
                with self.assertRaises(ValueError):cue.get(self.pak,'../../../',invalid)
            self.assertEqual(call.call_count,3)

    def test_read_only_cue_texture_candidates_and_skip_reason(self):
        class FakeCue(FakeRepak):
            def texture_dds(self,source,name):
                if name.endswith('M_Material.uasset'):raise RuntimeError('CUE4Parse: not a texture asset')
                return fixture()
            def get(self,*args):raise AssertionError('legacy extraction should not run')
        reader=FakeCue({'T_Test.uasset':b'texture','M_Material.uasset':b'material'})
        events=[]
        result=optimize_archive(self.pak,adapter=reader,analysis_only=True,max_size=32,workers=1,progress=events.append)
        self.assertEqual(result['cooked_attempted'],2)
        self.assertEqual(len(result['changed']),1)
        self.assertGreater(result['potential_gpu_payload_saved_bytes'],0)
        self.assertFalse(result['verified'])
        self.assertFalse(result['changed'][0]['roundtrip_verified'])
        self.assertEqual(result['skip_reasons'],{'CUE4Parse: not a texture asset':1})
        self.assertTrue(any('not a texture asset' in message for message in events))
        self.assertEqual(self.pak.read_bytes(),b'original')
