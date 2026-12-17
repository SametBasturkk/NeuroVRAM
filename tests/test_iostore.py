from pathlib import Path
import shutil
import struct
import tempfile
import unittest
from iostore import optimize_iostore,chunk_rows,preflight,PATCH
from batch import run_game
from test_optimizer import fixture
from test_cooked import FakeCooked
from ue5 import MAGIC

NAME='Game/Content/Textures/T_Stone.uasset'
CHUNK='ab'*12

def pair(directory,stem='pakchunk0',flags=8,version=5):
    directory.mkdir(parents=True,exist_ok=True)
    head=bytearray(144)
    head[:16]=MAGIC;head[16]=version;head[80]=flags
    struct.pack_into('<9I',head,20,144,0,0,12,0,32,65536,0,1)
    (directory/(stem+'.utoc')).write_bytes(head)
    (directory/(stem+'.ucas')).write_bytes(b'synthetic')

class Serializer(FakeCooked):
    def export(self,asset,out):(out/(asset.stem+'.dds')).write_bytes(asset.read_bytes())

class FakeRetoc:
    def __init__(self):
        self.payload=fixture();self.packed=None
    def list(self,source):
        if source.name=='combined' or source.suffix=='.utoc':
            return [(PATCH,CHUNK,NAME)]
        return [('pakchunk0',CHUNK,NAME)]
    def extract(self,source,output,version,filters,*,scripts=True):
        p=output/NAME;p.parent.mkdir(parents=True,exist_ok=True)
        p.write_bytes(self.packed if source.name=='combined' else self.payload)
        p.with_suffix('.uexp').write_bytes(b'exports')
        if scripts:(output/'scriptobjects.bin').write_bytes(b'script objects')
    def pack(self,source,output,version):
        self.packed=(source/NAME).read_bytes()
        pair(output.parent,PATCH);output.with_suffix('.pak').write_bytes(b'pak')
    def verify(self,utoc):pass

class IoStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.source=self.root/'Paks';pair(self.source)
        self.out=self.root/'patch'
        self.adapter=FakeRetoc()
    def run_job(self,build=True,adapter=None):
        return optimize_iostore(self.source,self.out if build else None,retoc=adapter or self.adapter,
            cooked_tools=Serializer(),version='5.3',asset_filter='/Textures/',max_size=32)
    def test_dry_run(self):
        r=self.run_job(False);self.assertEqual(len(r['changed']),1)
        self.assertFalse(self.out.exists());self.assertFalse(r['verified'])
    def test_verified_patch(self):
        before,_=preflight(self.source)
        r=self.run_job();self.assertTrue(r['verified']);self.assertEqual(r['payload_saved_bytes'],4096)
        self.assertEqual({p.suffix for p in self.out.iterdir()},{'.utoc','.ucas','.pak'})
        self.assertEqual(preflight(self.source)[0],before)
    def test_wrong_patch_id(self):
        class Bad(FakeRetoc):
            def list(self,p):
                return [(PATCH,'cd'*12,NAME)] if p.suffix=='.utoc' else super().list(p)
        with self.assertRaisesRegex(ValueError,'identity mismatch'):self.run_job(adapter=Bad())
        self.assertFalse(self.out.exists())
    def test_wrong_effective_container(self):
        class Bad(FakeRetoc):
            def list(self,p):
                return [('pakchunk0',CHUNK,NAME)] if p.name=='combined' else super().list(p)
        with self.assertRaisesRegex(ValueError,'not effective'):self.run_job(adapter=Bad())
        self.assertFalse(self.out.exists())
    def test_bad_roundtrip(self):
        class Bad(FakeRetoc):
            def extract(self,s,o,v,f,*,scripts=True):
                super().extract(s,o,v,f,scripts=scripts)
                if s.name=='combined':(o/NAME).write_bytes(fixture())
        with self.assertRaisesRegex(ValueError,'DDS mismatch'):self.run_job(adapter=Bad())
        self.assertFalse(self.out.exists())
    def test_signed_encrypted(self):
        for flags in (2,4):
            pair(self.source,flags=flags)
            with self.assertRaisesRegex(ValueError,'signed container'):self.run_job()
    def test_missing_pair(self):
        (self.source/'pakchunk0.ucas').unlink()
        with self.assertRaisesRegex(ValueError,'pair'):self.run_job()
    def test_row_parser(self):
        rows=chunk_rows(f'pakchunk0  {CHUNK} ExportBundleData ../../../{NAME}\n'.encode())
        self.assertEqual(rows,[('pakchunk0',CHUNK,NAME)])
        with self.assertRaises(ValueError):chunk_rows(f'pakchunk0 {CHUNK} ExportBundleData ../../../../escape.uasset'.encode())
    def test_batch(self):
        r=run_game(self.source,self.root/'output',ue_version='5.3',cooked_tools=Serializer(),
                   iostore_adapter=self.adapter,asset_filter='/Textures/',max_size=32)
        self.assertEqual(r['patches'],1);self.assertEqual(r['changed'],1)
        self.assertTrue(Path(r['iostore_jobs'][0]['output']).is_dir())
    def test_no_filter(self):
        with self.assertRaisesRegex(ValueError,'filter'):
            optimize_iostore(self.source,self.out,retoc=self.adapter,cooked_tools=Serializer(),version='5.3',asset_filter='')

    def test_parallel_evaluation_order_and_original_preservation(self):
        import threading,time
        from unittest.mock import patch
        names=[f'Game/Content/Textures/T_Diffuse{i}.uasset' for i in range(4)]
        class Multi(FakeRetoc):
            def list(self,source):
                return [('pakchunk0',f'{i:024x}',n) for i,n in enumerate(names)]
            def extract(self,source,output,version,filters,*,scripts=True):
                for n in names:
                    p=output/n;p.parent.mkdir(parents=True,exist_ok=True)
                    p.write_bytes(self.payload);p.with_suffix('.uexp').write_bytes(b'exports')
        class Tracking(Serializer):
            def __init__(self):
                self.lock=threading.Lock();self.active=0;self.peak=0
            def export(self,asset,out):
                with self.lock:
                    self.active+=1;self.peak=max(self.peak,self.active)
                try:
                    time.sleep(.015);super().export(asset,out)
                finally:
                    with self.lock:self.active-=1
        serial=optimize_iostore(self.source,retoc=Multi(),cooked_tools=Serializer(),
                   version='5.3',asset_filter='/Textures/',max_size=32,workers=1)
        tracking=Tracking();before=preflight(self.source)[0]
        with patch('pak.memory_available',return_value=8*1024**3):
            parallel=optimize_iostore(self.source,retoc=Multi(),cooked_tools=tracking,
                    version='5.3',asset_filter='/Textures/',max_size=32,workers=3)
        self.assertEqual(serial['changed'],parallel['changed'])
        self.assertGreater(tracking.peak,1);self.assertLessEqual(tracking.peak,3)
        self.assertEqual(before,preflight(self.source)[0])

    def test_optional_real_iostore(self):
        import os
        from iostore import Retoc
        from cooked import CookedTools
        source=os.getenv('NEUROVRAM_IOSTORE_DIR')
        tool=os.getenv('NEUROVRAM_DDS_TOOL')
        version=os.getenv('NEUROVRAM_IOSTORE_VERSION')
        name=os.getenv('NEUROVRAM_IOSTORE_FILTER')
        retoc=os.getenv('NEUROVRAM_RETOC')
        if not all((source,tool,version,name,retoc)):
            self.skipTest('real IoStore fixture and retoc not configured')
        result=optimize_iostore(source,self.out,retoc=Retoc(retoc),cooked_tools=CookedTools(tool,version),
            version=version,asset_filter=name,max_size=int(os.getenv('NEUROVRAM_IOSTORE_MAX_SIZE','128')))
        self.assertTrue(result['verified'],'fixture must produce a verified changed texture')
