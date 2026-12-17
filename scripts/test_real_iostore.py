"""Reproduce UE5.0 cooked texture round-trip using a pinned MIT sample.
Downloads only three checked fixture files; no proprietary game redistribution.
The container and minimal script context are generated locally, not from a game.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import urllib.request
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from cooked import CookedTools
from iostore import Retoc,optimize_iostore
from toolchain import bundled_cooked
from diskcache import stats

URL='https://raw.githubusercontent.com/matyalatte/Matya-Uasset-Samples/a7921caec72aca1d1a9cf28e488d702dceaf6f93/5.0/T_Worm_D'
HASHES={'.uasset':'1f5200a94e34cd07d2824408455138dbb314abd087489842ca282b33896439c2',
        '.ubulk':'dd293cd2d635f539b723d7e2da185a2b2158c9e2fc6ee7356ac4c00fe5f721a4',
        '.uexp':'e8d891e4f374569aa2b9d2ce1f75a4f770897b223b7921ccf2238797068e5888'}
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def reflection():
    def obj(kind,outer,cls):
        return dict(type=kind,address=0,vtable=0,object_flags='',outer=outer,**{'class':cls},children=[],property_values={})
    engine='/Script/Engine';texture=engine+'.Texture2D';default=engine+'.Default__Texture2D'
    objects={engine:obj('Package',None,'/Script/CoreUObject.Package'),
             texture:dict(obj('Class',engine,'/Script/CoreUObject.Class'),super_struct=None,properties=[],properties_size=0,
                          min_alignment=1,script='',class_flags='',class_cast_flags='',class_default_object=default,instance_vtable=None),
             default:obj('Object',engine,texture)}
    return dict(metadata=None,image_base_address=0,objects=objects,vtables={},names=None)
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--retoc',required=True);p.add_argument('--output',type=Path,required=True)
    p.add_argument('--fixture-dir',type=Path,help='optional local copy of the pinned three files')
    p.add_argument('--encrypted',action='store_true')
    a=p.parse_args();retoc=str(Path(a.retoc).resolve())
    with tempfile.TemporaryDirectory(prefix='nv-ue5-fixture-') as t:
        root=Path(t);legacy=root/'legacy';asset=legacy/'Worm/Content/Textures/T_Worm_D'
        asset.parent.mkdir(parents=True);source=root/'source';source.mkdir()
        for ext,expected in HASHES.items():
            if a.fixture_dir:data=(a.fixture_dir/('T_Worm_D'+ext)).read_bytes()
            else:
                with urllib.request.urlopen(URL+ext,timeout=30) as r:data=r.read(1024**2)
            if hashlib.sha256(data).hexdigest()!=expected:raise ValueError('fixture checksum mismatch: '+ext)
            asset.with_suffix(ext).write_bytes(data)
        os.environ['NEUROVRAM_CACHE_DIR']=str(root/'cache')
        subprocess.run([retoc,'to-zen',str(legacy),str(source/'pakchunk0.utoc'),'--version','UE5_0','--no-parallel'],check=True)
        jmap=root/'reflection.jmap';jmap.write_text(json.dumps(reflection()))
        subprocess.run([retoc,'gen-script-objects','--version','UE5_0',str(jmap),str(source/'global.utoc')],check=True)
        key=None
        if a.encrypted:
            from encrypted_fixture import iostore
            from archive_key import ArchiveKey
            raw=os.urandom(32)
            key=ArchiveKey(raw.hex())
            for toc in source.glob('*.utoc'):iostore(toc,raw)
            for invalid in (None,ArchiveKey(os.urandom(32).hex())):
                try:Retoc(retoc,archive_key=invalid).verify(source/"pakchunk0.utoc")
                except ValueError:pass
                else:raise RuntimeError("invalid key accepted")
        before={p.name:digest(p) for p in source.iterdir()}
        reports={}
        for workers in (1,2):
            start=time.monotonic();initial=stats()
            r=optimize_iostore(source,root/f'patch{workers}',retoc=Retoc(retoc,archive_key=key),cooked_tools=CookedTools(bundled_cooked(),'5.0'),
                              version='5.0',asset_filter='T_Worm_D',profile='maximum',max_size=64,adaptive=True,advanced=True,workers=workers)
            if not r['verified'] or r['payload_saved_bytes']!=32768:raise RuntimeError('round-trip regression')
            if {p.name:digest(p) for p in source.iterdir()}!=before:raise RuntimeError('source changed')
            r.pop('source');r.pop('output');r['seconds']=round(time.monotonic()-start,3)
            r['cache']={k:v-initial[k] for k,v in stats().items()};reports[str(workers)]=r
        a.output.write_text(json.dumps({'source':URL,'license':'MIT','source_sha256':before,'source_preserved':True,
                                       'encrypted':a.encrypted,'fixture_only':True,'game_launch_tested':False,'gpu_vram_measured':False,'runs':reports},indent=2)+'\n')
if __name__=='__main__':main()
