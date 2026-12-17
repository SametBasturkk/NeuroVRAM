import shutil
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from pak import Repak,optimize_archive,safe_entry,worker_count
from ue5 import MAGIC,probe_utoc
from test_optimizer import fixture

class FakeRepak:
    """In-memory archive test double; does not implement actual PAK format."""
    def __init__(self, entries):
        self.original=entries;self.packed=None
    def info(self,pak):return '../../../Game/Content/','V11'
    def entries(self,pak,mount):return list(self.packed if pak.name=='candidate.pak' else self.original)
    def get(self,pak,mount,name):return (self.packed if pak.name=='candidate.pak' else self.original)[name]
    def pack(self,directory,pak,mount,version):
        self.packed={p.relative_to(directory).as_posix():p.read_bytes() for p in directory.rglob('*') if p.is_file()}
        pak.write_bytes(b'fake archive')

class PackageTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.game=self.root/'game';self.game.mkdir()
        self.pak=self.game/'game.pak';self.pak.write_bytes(b'original')
        self.output=self.root/'patch.pak'
        self.fake=FakeRepak({'Textures/albedo.dds':fixture(),'asset.uasset':b'cooked','note.txt':b'other'})
    def test_budget_publishes_only_selected_groups(self):
        assets={f'Textures/albedo{i}.dds':fixture() for i in range(3)}
        fake=FakeRepak(assets)
        r=optimize_archive(self.pak,self.output,adapter=fake,max_size=32,target_saved_bytes=1)
        self.assertTrue(r['target_met']);self.assertTrue(r['verified'])
        self.assertEqual(len(r['changed']),1);self.assertEqual(len(r['unchanged']),2)
        self.assertEqual(set(fake.packed),{r['changed'][0]['file']})
        self.assertEqual(r['available_saved_bytes'],3*r['potential_gpu_payload_saved_bytes'])
        self.assertEqual(self.pak.read_bytes(),b'original')
    def test_dry_run(self):
        r=optimize_archive(self.pak,adapter=self.fake,max_size=32)
        self.assertEqual(r['cooked_entries'],1);self.assertEqual(len(r['changed']),1)
        self.assertFalse(self.output.exists());self.assertIsNone(self.fake.packed)
    def test_benchmark_filter_and_unchanged(self):
        self.fake.original["Textures/normal.dds"]=fixture()
        r=optimize_archive(self.pak,adapter=self.fake,max_size=32,asset_filter=lambda n: "normal" in n)
        self.assertEqual(r["changed"],[])
        self.assertEqual(len(r["unchanged"]),1)
        self.assertEqual(r["unchanged"][0]["saved_bytes"],0)
    def test_parallel_deterministic_and_bounded(self):
        import threading,time
        class Tracking(FakeRepak):
            def __init__(self,entries):
                super().__init__(entries);self.lock=threading.Lock();self.active=0;self.peak=0
            def get(self,pak,mount,name):
                with self.lock:
                    self.active+=1;self.peak=max(self.peak,self.active)
                try:
                    time.sleep(.01)
                    return super().get(pak,mount,name)
                finally:
                    with self.lock:self.active-=1
        assets={f'Textures/albedo{i}.dds':fixture() for i in range(8)}
        serial=optimize_archive(self.pak,adapter=FakeRepak(assets),max_size=32,workers=1)
        parallel=Tracking(assets)
        result=optimize_archive(self.pak,self.output,adapter=parallel,max_size=32,workers=3)
        self.assertEqual(serial['changed'],result['changed'])
        self.assertTrue(result['verified'])
        self.assertGreater(parallel.peak,1);self.assertLessEqual(parallel.peak,3)
        self.assertEqual(self.pak.read_bytes(),b'original')
    def test_parallel_failure_no_publish(self):
        class Failing(FakeRepak):
            def get(self,pak,mount,name):
                if name=='bad.dds':raise RuntimeError('bad extraction')
                return super().get(pak,mount,name)
        with self.assertRaisesRegex(RuntimeError,'bad extraction'):
            optimize_archive(self.pak,self.output,adapter=Failing({'good.dds':fixture(),'bad.dds':fixture()}),max_size=32,workers=2)
        self.assertFalse(self.output.exists())
    def test_parallel_cancel_no_publish(self):
        import threading
        stop=threading.Event()
        with self.assertRaises(InterruptedError):
            optimize_archive(self.pak,self.output,adapter=FakeRepak({f'color{i}.dds':fixture() for i in range(5)}),
                max_size=32,workers=2,progress=lambda _:stop.set(),cancel=stop.is_set)
        self.assertFalse(self.output.exists())
    def test_worker_limits(self):
        self.assertIn(worker_count(),range(1,5))
        with patch('pak.memory_available',return_value=2*1024**3):
            self.assertEqual(worker_count(8),1)
        for n in (-1,9):
            with self.assertRaises(ValueError):worker_count(n)
    def test_overlay(self):
        r=optimize_archive(self.pak,self.output,adapter=self.fake,max_size=32)
        self.assertTrue(r['verified']);self.assertEqual(self.pak.read_bytes(),b'original')
        self.assertEqual(list(self.fake.packed),['Textures/albedo.dds'])
        self.assertTrue(self.output.exists())
        with self.assertRaises(ValueError):optimize_archive(self.pak,self.output,adapter=self.fake)
    def test_verification_failure(self):
        class Corrupt(FakeRepak):
            def get(self,pak,mount,name):
                return b'corrupt' if pak.name=='candidate.pak' else super().get(pak,mount,name)
        with self.assertRaisesRegex(ValueError,'verification failed'):
            optimize_archive(self.pak,self.output,adapter=Corrupt(self.fake.original),max_size=32)
        self.assertFalse(self.output.exists());self.assertEqual(self.pak.read_bytes(),b'original')
    def test_protected_archive(self):
        self.pak.with_suffix('.utoc').touch()
        with self.assertRaisesRegex(ValueError,'IoStore'):optimize_archive(self.pak,adapter=self.fake)
    def test_signed(self):
        self.pak.with_suffix('.sig').touch()
        with self.assertRaisesRegex(ValueError,'signed'):optimize_archive(self.pak,adapter=self.fake)
    def test_paths(self):
        for bad in ('../bad.dds','/abs.dds','a/../b','a//b','a\\b','C:x','a\nb'):
            with self.assertRaises(ValueError):safe_entry(bad)
        with self.assertRaises(ValueError):optimize_archive(self.pak,self.game/'patch.pak',adapter=self.fake)
    def test_adapter_contract(self):
        adapter=Repak()
        with patch.object(adapter,'run',return_value=b'mount point: ../../../Game/Content/\nversion: V11\nencrypted index: false\n'):
            self.assertEqual(adapter.info(self.pak),('../../../Game/Content/','V11'))
        with patch.object(adapter,'run',return_value=b'mount point: ../../../\nversion: V11\nencrypted index: true\n'):
            with self.assertRaises(ValueError):adapter.info(self.pak)
        with patch.object(adapter,'run',return_value=b'a.DDS\na.dds\n'):
            with self.assertRaises(ValueError):adapter.entries(self.pak,'../../../')
    def test_frozen_index_fails_closed(self):
        footer=bytearray(205)
        struct.pack_into("<II",footer,0,0x5A6F12E1,9)
        footer[44]=1
        self.pak.write_bytes(footer)
        adapter=Repak()
        with patch.object(adapter,"run",return_value=b"mount point: \nversion: V9\nencrypted index: false\n"):
            with self.assertRaisesRegex(ValueError,"FrozenIndex"):adapter.info(self.pak)
    def test_utoc_header(self):
        f=self.game/'game.utoc';header=bytearray(144);header[:16]=MAGIC;header[16]=5
        struct.pack_into('<9I',header,20,144,1,0,12,0,32,65536,0,1)
        header[80]=15
        f.write_bytes(header+bytes(22))
        row=probe_utoc(f);self.assertEqual(row['chunk_count'],1)
        self.assertTrue(row['encrypted'] and row['signed'])
        f.write_bytes(header)
        with self.assertRaises(ValueError):probe_utoc(f)
    @unittest.skipUnless(shutil.which('repak'),'real repak binary not installed')
    def test_real_archive_roundtrip(self):
        adapter=Repak();assets=self.root/'assets';assets.mkdir()
        (assets/'albedo.dds').write_bytes(fixture())
        pack=self.game/'real.pak';adapter.pack(assets,pack,'../../../','V8B')
        r=optimize_archive(pack,self.output,adapter=adapter,max_size=32)
        self.assertTrue(r['verified'])
        self.assertEqual(adapter.entries(self.output,'../../../'),['albedo.dds'])
