"""Build all bundled native tools and stage a relocatable Linux distribution."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[1]
VERSION='0.22.0'
MODULES=('shared_cooked.py','bc7.py','lighting.py','universal.py','archive_key.py','cue_reader.py','cpu.py','diskcache.py','advanced.py','coverage_opt.py','multi_dds.py','budget.py','batch.py','cooked.py','dds.py','gui.py','iostore.py','neurovram.py',
         'pak.py','quality.py','toolchain.py','ue5.py','launch.sh','README.md','requirements.txt')
PROJECTS=(('repak','repak_cli','repak'),('retoc','retoc_cli','retoc'))

def run(args,**kw):
    return subprocess.run(args,check=True,**kw)

def copy_notices(manifest,target):
    meta=json.loads(run(['cargo','metadata','--locked','--format-version','1','--manifest-path',str(manifest)],
                        capture_output=True,text=True).stdout)
    notices=[]
    for package in meta['packages']:
        name=package['name']+'-'+package['version']
        notices.append({k:package.get(k) for k in ('name','version','license','repository','source')})
        root=Path(package['manifest_path']).parent
        dest=target/name
        # Preserve copyright / notices from resolved crates. Include manifest
        # where the upstream only declares license metadata.
        dest.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(package['manifest_path'],dest/'Cargo.toml')
        for p in root.rglob('*'):
            rel=p.relative_to(root)
            if any(part in {'.git','target','tests','test'} for part in rel.parts):continue
            if p.is_file() and not p.is_symlink() and p.name.upper().startswith(('LICENSE','LICENCE','COPYING','NOTICE','COPYRIGHT')):
                out=dest/rel;out.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(p,out)
    return notices

def build(destination):
    destination=Path(destination).resolve()
    if destination.exists():raise ValueError('destination already exists')
    if not shutil.which('cargo'):raise RuntimeError('Rust cargo is required to build the bundle')
    if not sys.platform.startswith('linux'):raise ValueError('Linux build required')
    destination.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.neurovram-build-',dir=destination.parent) as work:
        stage=Path(work)/'bundle';stage.mkdir()
        bindir=stage/'bin';bindir.mkdir()
        shutil.copytree(ROOT/'native',stage/'native')
        native=ROOT/'build/native/libneurovram_cpu.so';native.parent.mkdir(parents=True,exist_ok=True)
        run([os.environ.get('CC','cc'),'-O3','-fPIC','-shared',str(ROOT/'native/cpu.c'),'-o',str(native)])
        shutil.copy2(native,bindir/'libneurovram_cpu.so')
        hq=native.with_name('libneurovram_encoder.so')
        upstream=ROOT/'vendor/bc7enc_rdo'
        avx=Path(work)/'icbc-avx2.o'
        run([os.environ.get('CXX','c++'),'-std=c++17','-O3','-DNDEBUG','-fPIC','-mavx2','-mfma','-mbmi2','-c',str(ROOT/'native/icbc_avx2.cpp'),'-o',str(avx)])
        run([os.environ.get('CXX','c++'),'-std=c++17','-O3','-DNDEBUG','-fPIC','-shared','-pthread','-DCVTT_SINGLE_FILE','-DRGBCX_USE_SMALLER_TABLES=1',
             str(ROOT/'native/encoder.cpp'),str(ROOT/'native/resample.cpp'),str(ROOT/'native/extra.cpp'),str(ROOT/'native/icbc.cpp'),str(avx),str(ROOT/'native/flip.cpp'),str(upstream/'rgbcx.cpp'),str(upstream/'bc7enc.cpp'),str(ROOT/'vendor/cvtt/ConvectionKernels_SingleFile.cpp'),str(ROOT/'vendor/basis_bc7e/basisu_bc7e_scalar.cpp'),'-o',str(hq)])
        shutil.copy2(hq,bindir/hq.name)
        source=stage/'vendor';source.mkdir()
        shutil.copytree(upstream,source/'bc7enc_rdo')
        shutil.copytree(ROOT/'vendor/stb',source/'stb')
        for codec in ('cvtt','basis_bc7e','icbc','flip','paksmith'):shutil.copytree(ROOT/'vendor'/codec,source/codec)
        for p in MODULES:shutil.copy2(ROOT/p,stage/p)
        (stage/'scripts').mkdir();shutil.copy2(ROOT/'scripts/audit_metadata.py',stage/'scripts/audit_metadata.py')
        shutil.copytree(ROOT/'docs',stage/'docs')
        shutil.copy2(ROOT/'vendor/UPSTREAM.md',source/'UPSTREAM.md')
        shutil.copytree(ROOT/'vendor/ue4-dds-tools',source/'ue4-dds-tools',ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
        # Full selected source snapshots ship with the binaries for license
        # attribution and local modification. Exclude target outputs.
        for project in ('repak','retoc','jmap','ser-hex'):
            shutil.copytree(ROOT/'vendor'/project,source/project,ignore=shutil.ignore_patterns('target','__pycache__'))
        license_dir=stage/'licenses';license_dir.mkdir()
        records={}
        for project,package,binary in PROJECTS:
            manifest=ROOT/'vendor'/project/'Cargo.toml'
            target=ROOT/'build'/project
            run(['cargo','build','--locked','--release','--manifest-path',str(manifest),
                 '--target-dir',str(target),'-p',package,'--bin',binary])
            shutil.copy2(target/'release'/binary,bindir/binary)
            (bindir/binary).chmod(0o755)
            run([str(bindir/binary),'--help'],stdout=subprocess.DEVNULL)
            records[project]=copy_notices(manifest,license_dir/project)
        (license_dir/'cargo-dependencies.json').write_text(json.dumps(records,indent=2)+'\n')
        cue=os.environ.get('NEUROVRAM_CUE_PUBLISH')
        if cue:
            cue=Path(cue)
            if not (cue/'cue-reader').is_file() or not (cue/'LICENSE-CUE4Parse').is_file():
                raise ValueError('incomplete CUE4Parse publish directory')
            shutil.copytree(cue,bindir/'cue4parse')
            launcher=bindir/'cue-reader'
            launcher.write_text('#!/bin/sh\nexec "$(dirname "$0")/cue4parse/cue-reader" "$@"\n')
            launcher.chmod(0o755)
        stage.rename(destination)
    return destination

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output',default=str(ROOT/'dist'/('NeuroVRAM-'+VERSION)))
    a=p.parse_args()
    try:print(build(a.output))
    except (ValueError,OSError,RuntimeError,subprocess.CalledProcessError) as exc:p.exit(1,f'Bundle build failed: {exc}\n')
if __name__=='__main__':main()
