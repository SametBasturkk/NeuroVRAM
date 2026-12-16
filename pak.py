"""Optional repak adapter for ordinary DDS files in unencrypted Unreal PAKs.

Legacy cooked assets require optional UE4-DDS-Tools. IoStore is unsupported.
No original archive is written. Only changed DDS files enter the new overlay.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import sys
import subprocess
import tempfile

LIMIT=128*1024*1024

def safe_entry(name):
    if (not name or name.startswith(('/', '-')) or '\\' in name or ':' in name
            or any(ord(c)<32 or ord(c)==127 for c in name)
            or any(part in ('','.','..') for part in name.split('/'))):
        raise ValueError(f'unsafe PAK entry: {name!r}')
    return PurePosixPath(name)

class Repak:
    def __init__(self, executable=None, timeout=300):
        from toolchain import resolve_binary
        self.executable=resolve_binary('repak',executable)
        self.timeout=timeout

    def run(self,*args):
        # Redirect to files and limit their size, rather than accumulating an
        # unbounded untrusted archive entry in memory. Linux-only.
        cap=4*1024**3 if args[0]=='pack' else LIMIT
        # Apply resource limits in a separate Python process, not preexec_fn:
        # the desktop UI invokes this adapter from a worker thread.
        wrapper="import os,resource,sys; n=int(sys.argv[1]); resource.setrlimit(resource.RLIMIT_FSIZE,(n,n)); os.execvp(sys.argv[2],sys.argv[2:])"
        with tempfile.TemporaryFile() as stdout, tempfile.TemporaryFile() as stderr:
            completed=subprocess.run([sys.executable,'-c',wrapper,str(cap),self.executable,*map(str,args)],
                stdout=stdout,stderr=stderr,check=False,timeout=self.timeout)
            if completed.returncode!=0:
                stderr.seek(0)
                raise RuntimeError(f'repak {args[0]} failed: {stderr.read(4096).decode(errors="replace")}')
            stdout.seek(0)
            data=stdout.read(LIMIT+1)
            if len(data)>LIMIT:raise ValueError('repak output exceeds safety limit')
            return data

    def info(self,pak):
        content=self.run('info',pak).decode('utf-8')
        fields={}
        for line in content.splitlines():
            k,sep,v=line.partition(': ')
            if sep:fields[k]=v
        if fields.get('encrypted index')!='false':
            raise ValueError('encrypted or unknown index status')
        version=fields.get('version','')
        # Version 9 has a 1-byte FrozenIndex flag before 160 compression bytes.
        # Older repak builds silently return zero entries for frozen indexes.
        if version=='V9':
            with Path(pak).open('rb') as stream:
                stream.seek(-205,os.SEEK_END)
                footer=stream.read(205)
            if footer[:8]==b'\xe1\x12\x6f\x5a\x09\x00\x00\x00' and footer[44]==1:
                raise ValueError('FrozenIndex PAK (V9) unsupported; no changes made')
        mount=fields.get('mount point','')
        if not mount.startswith('../../../') or not mount.endswith('/'):
            raise ValueError('unsupported mount point')
        suffix=mount[9:].rstrip('/')
        if suffix:safe_entry(suffix)
        if not re.fullmatch(r'V(?:[1-9]|10|11)(?:[AB])?',version):
            raise ValueError(f'unsupported or unknown PAK version: {version}')
        return mount,version

    def entries(self,pak,mount):
        names=self.run('list',pak,'--strip-prefix',mount).decode('utf-8').splitlines()
        seen=set()
        for name in names:
            safe_entry(name)
            if name.casefold() in seen:raise ValueError('duplicate or case-colliding path')
            seen.add(name.casefold())
        return names

    def get(self,pak,mount,name):
        safe_entry(name)
        return self.run('get',pak,name,'--strip-prefix',mount)

    def pack(self,directory,pak,mount,version):
        self.run('pack',directory,pak,'--mount-point',mount,'--version',version)

def digest(data):
    return hashlib.sha256(data).hexdigest()

def fingerprint(path):
    s=path.stat()
    return s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns

def optimize_archive(source,output=None,*,adapter=None,profile='balanced',max_size=2048,allow_bc1=False,progress=None,cancel=None,cooked_tools=None,asset_filter=None):
    from neurovram import choose
    source=Path(source)
    if source.is_symlink() or not source.is_file() or source.suffix.lower()!='.pak':
        raise ValueError('expected a regular .pak file')
    source=source.resolve()
    # Signed or potentially paired cooked package sets are not safe patch targets.
    if any(source.with_suffix(ext).exists() for ext in ('.sig','.utoc','.ucas')):
        raise ValueError('signed or IoStore-associated PAK is unsupported')
    output=Path(output).absolute() if output else None
    if output:
        if output.suffix.lower()!='.pak' or output.exists() or output.is_symlink():
            raise ValueError('output must be a new .pak file')
        if output.resolve().is_relative_to(source.parent):
            raise ValueError('output must be outside the source PAK directory')
    def check_cancel():
        if cancel and cancel():raise InterruptedError('cancelled')
    check_cancel()
    before=fingerprint(source)
    adapter=adapter or Repak()
    mount,version=adapter.info(source)
    names=adapter.entries(source,mount)
    for name in names:safe_entry(name)
    report={'source':str(source),'mount':mount,'version':version,
            'entries':len(names),'dds_entries':0,'cooked_entries':0,'cooked_attempted':0,'cooked_verified':0,
            'changed':[],'unchanged':[],'skipped':[],'potential_gpu_payload_saved_bytes':0,
            'output':None,'verified':False}
    with tempfile.TemporaryDirectory(prefix='neurovram-pak-') as tmp:
        staging=Path(tmp)/'staging';staging.mkdir()
        hashes={}
        for name in names:
            check_cancel()
            ext=PurePosixPath(name).suffix.lower()
            if ext in {'.uasset','.uexp','.ubulk','.uptnl'}:
                report['cooked_entries']+=1
            if ext!='.dds':continue
            if asset_filter and not asset_filter(name):continue
            report['dds_entries']+=1
            # Extraction failures abort the entire job (encrypted entry,
            # unsupported compression, corrupt source etc.).
            if progress:progress('Extracting and evaluating '+name)
            raw=adapter.get(source,mount,name)
            try:
                new,row=choose(raw,name,max_size,profile,allow_bc1)
            except (ValueError,OSError,NotImplementedError) as exc:
                report['skipped'].append({'file':name,'reason':str(exc)})
                continue
            if new==raw:
                report['unchanged'].append(dict(row,file=name))
                continue
            row.update(file=name,source_sha256=digest(raw),output_sha256=digest(new))
            report['changed'].append(row)
            report['potential_gpu_payload_saved_bytes']+=row['saved_bytes']
            hashes[name]=row['output_sha256']
            if output:
                dest=staging.joinpath(*safe_entry(name).parts)
                dest.parent.mkdir(parents=True,exist_ok=True)
                dest.write_bytes(new)
        if cooked_tools:
            from cooked import process_asset,COMPANIONS
            # Match sidecars by the exact package basename inside the same PAK.
            # No cross-container guessing or edits to IoStore payloads.
            by_name={name.casefold():name for name in names}
            for name in names:
                check_cancel()
                if PurePosixPath(name).suffix.lower()!='.uasset':continue
                if asset_filter and not asset_filter(name):continue
                base=name[:-7]
                members={ext:by_name[(base+ext).casefold()] for ext in COMPANIONS if (base+ext).casefold() in by_name}
                report['cooked_attempted']+=1
                if progress:progress('Cooked asset: '+name)
                # Extraction failure aborts the archive; parse/validation failures skip asset.
                original={ext:adapter.get(source,mount,member) for ext,member in members.items()}
                try:
                    replacement,row=process_asset(name,original,cooked_tools,profile=profile,max_size=max_size,cancel=cancel)
                except InterruptedError:raise
                except (ValueError,OSError,RuntimeError,NotImplementedError,subprocess.SubprocessError) as exc:
                    report['skipped'].append({'file':name,'reason':str(exc)})
                    continue
                if replacement is None:
                    if 'before_bytes' in row:report['unchanged'].append(row)
                    else:report['skipped'].append(row)
                    continue
                report['cooked_verified']+=1
                report['changed'].append(row)
                report['potential_gpu_payload_saved_bytes']+=row['saved_bytes']
                for ext,data in replacement.items():
                    member=members[ext];hashes[member]=digest(data)
                    if output:
                        dest=staging.joinpath(*safe_entry(member).parts)
                        dest.parent.mkdir(parents=True,exist_ok=True)
                        dest.write_bytes(data)
        if fingerprint(source)!=before:raise ValueError('source archive changed during inspection')
        if not output or not hashes:return report
        output.parent.mkdir(parents=True,exist_ok=True)
        # Put the temporary archive on the output filesystem so the final
        # hard link can publish it atomically without overwriting anything.
        with tempfile.TemporaryDirectory(prefix='.neurovram-',dir=output.parent) as work:
            candidate=Path(work)/'candidate.pak'
            check_cancel()
            if progress:progress('Building patch '+output.name)
            adapter.pack(staging,candidate,mount,version)
            if adapter.info(candidate)!=(mount,version):
                raise ValueError('output metadata mismatch')
            if set(adapter.entries(candidate,mount))!=set(hashes):
                raise ValueError('output entry list mismatch')
            for name,expected in hashes.items():
                check_cancel()
                if digest(adapter.get(candidate,mount,name))!=expected:
                    raise ValueError(f'output entry verification failed: {name}')
            if fingerprint(source)!=before:raise ValueError('source archive changed during build')
            check_cancel()
            os.link(candidate,output)
            report.update(output=str(output),verified=True)
    return report

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('source',type=Path)
    p.add_argument('--output-pak',type=Path,help='new overlay outside source PAK directory; default dry run')
    p.add_argument('--repak',default=None,help='path to trusted repak executable')
    p.add_argument('--profile',choices=['quality','balanced','extreme'],default='balanced')
    p.add_argument('--max-size',type=int,default=2048)
    p.add_argument('--allow-bc1',action='store_true',help='only if all targeted DDS are verified color textures')
    p.add_argument('--cooked-tool',help='UE4-DDS-Tools src/main.py')
    p.add_argument('--ue-version',help='exact Unreal version for cooked texture parser')
    a=p.parse_args(argv)
    if a.max_size<1:p.error('max-size must be positive')
    try:
        from cooked import CookedTools
        from toolchain import bundled_cooked
        script=a.cooked_tool or (bundled_cooked() if a.ue_version else None)
        cooked=CookedTools(script,a.ue_version or '') if script else None
        result=optimize_archive(a.source,a.output_pak,adapter=Repak(a.repak),
            profile=a.profile,max_size=a.max_size,allow_bc1=a.allow_bc1,cooked_tools=cooked)
        print(json.dumps(result,indent=2))
        return 0
    except (ValueError,OSError,RuntimeError,subprocess.SubprocessError) as exc:
        p.exit(1,f'PAK optimization failed: {exc}\n')
if __name__=='__main__':raise SystemExit(main())
