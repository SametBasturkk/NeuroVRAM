"""Assemble a pacman-installable package from a built NeuroVRAM bundle.

This is a cross-distribution packaging fallback; PKGBUILD remains the native
Arch build recipe. Requires GNU tar and zstd on the build machine.
"""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time

ROOT=Path(__file__).resolve().parents[1]
VERSION='0.22.1-1'

def package(bundle,output,*,core_only=False):
    bundle=Path(bundle).resolve();output=Path(output).resolve()
    if output.exists():raise ValueError('output exists')
    for p in ('gui.py','bin/repak','bin/retoc','vendor/ue4-dds-tools/src/main.py'):
        if not (bundle/p).is_file():raise ValueError('incomplete bundle: '+p)
    if not core_only and not (bundle/'bin/cue-reader').is_file():
        raise ValueError('full v0.22 package requires a built CUE4Parse reader')
    output.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='neuro-pkg-',dir=output.parent) as tmp:
        work=Path(tmp);root=work/'root';opt=root/'opt/neurovram';opt.parent.mkdir(parents=True)
        shutil.copytree(bundle,opt)
        for src,rel,mode in [('neurovram','usr/bin/neurovram',0o755),('neurovram.desktop','usr/share/applications/neurovram.desktop',0o644)]:
            dst=root/rel;dst.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(ROOT/'packaging'/src,dst);dst.chmod(mode)
        notice=root/'usr/share/licenses/neurovram/UPSTREAM.md'
        notice.parent.mkdir(parents=True);shutil.copyfile(bundle/'vendor/UPSTREAM.md',notice)
        size=sum(p.stat().st_size for p in root.rglob('*') if p.is_file())
        (root/'.PKGINFO').write_text(f'''pkgname = neurovram
pkgbase = neurovram
pkgver = {VERSION}
pkgdesc = Offline game texture optimizer with bundled Unreal tools
url = https://github.com/SametBasturkk/NeuroVRAM
builddate = {int(time.time())}
packager = NeuroVRAM GitHub Actions
size = {size}
arch = x86_64
license = custom
depend = python
depend = python-numpy
depend = python-pillow
depend = tk
depend = glibc
depend = gcc-libs
depend = icu
depend = openssl
depend = krb5
depend = zlib
''')
        candidate=work/'neurovram.pkg.tar.zst'
        subprocess.run(['tar','--owner=0','--group=0','--numeric-owner','--zstd',
                        '-cf',str(candidate),'-C',str(root),'.PKGINFO','opt','usr'],check=True)
        listing=subprocess.run(['tar','--zstd','-tf',str(candidate)],check=True,capture_output=True,text=True).stdout.splitlines()
        for path in ('.PKGINFO','usr/bin/neurovram','opt/neurovram/bin/repak','opt/neurovram/bin/retoc'):
            if path not in listing:raise ValueError('missing package entry: '+path)
        os.link(candidate,output)
    return output

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('bundle');p.add_argument('output')
    p.add_argument('--core-only',action='store_true',help='local regression package without CUE4Parse')
    a=p.parse_args()
    print(package(a.bundle,a.output,core_only=a.core_only))
