"""Experimental retoc Zen -> Legacy -> Zen texture overlay pipeline.

Requires trusted retoc and UE4-DDS-Tools, exact engine version and asset filter.
Does not install patches or alter original files.
"""
import argparse
import ctypes
import errno
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import threading
from cooked import process_asset,COMPANIONS,CookedTools
from multi_dds import parse_resource
from pak import safe_entry,fingerprint,digest,LIMIT,worker_count,bounded_map
from ue5 import probe_utoc

PATCH='NeuroVRAM_999999_P'
MAX_ASSETS=1000
MAX_EXPORT=4*1024**3

def chunk_rows(blob):
    rows=[]
    for line in blob.decode('utf-8').splitlines():
        fields=line.split(maxsplit=3)
        if len(fields)!=4 or not re.fullmatch(r'[0-9a-fA-F]{24}',fields[1]):
            raise ValueError('unknown retoc list output')
        container,chunk,kind,path=fields
        if kind=='ExportBundleData':
            if not path.startswith('../../../'):
                raise ValueError('asset missing safe mount prefix')
            path=path[9:]
            safe_entry(path)
            if Path(path).suffix!='.uasset' and Path(path).suffix!='.umap':
                raise ValueError('unrecognized package path')
            rows.append((container,chunk.lower(),path))
    if len({path.casefold() for _,_,path in rows})!=len(rows):
        raise ValueError('duplicate/colliding package paths')
    return rows

class Retoc:
    def __init__(self,executable=None,timeout=1200,*,archive_key=None,oodle=None):
        self.archive_key=archive_key
        self.oodle=oodle
        from toolchain import resolve_binary
        self.executable=resolve_binary('retoc',executable);self.timeout=timeout;self.workers=1
    def run(self,*args,cwd=None):
        # Worker-thread safe resource limit; trusted external executable.
        secret=self.archive_key.pipe() if self.archive_key is not None and args[0] not in {'pack','to-zen'} else None
        flags=['--aes-stdin'] if secret else []
        from archive_key import LIMITED_EXEC
        env=dict(os.environ,RAYON_NUM_THREADS=str(self.workers))
        if self.oodle:env['NEUROVRAM_OODLE_LIBRARY']=str(self.oodle)
        with tempfile.TemporaryFile() as out,tempfile.TemporaryFile() as err:
            result=subprocess.run([sys.executable,'-c',LIMITED_EXEC,str(MAX_EXPORT),self.executable,*flags,*map(str,args)],input=secret,
                cwd=cwd,stdout=out,stderr=err,timeout=self.timeout,env=env)
            if result.returncode:
                if secret:raise ValueError('retoc rejected container or AES key')
                err.seek(0,os.SEEK_END);n=err.tell();err.seek(max(0,n-4000))
                raise ValueError(f'retoc {args[0]} failed: '+err.read().decode(errors='replace'))
            out.seek(0)
            blob=out.read(LIMIT+1)
            if len(blob)>LIMIT:raise ValueError('retoc output too large')
            return blob
    def list(self,source):
        return chunk_rows(self.run('list',source,'--path'))
    def extract(self,source,output,version,filters,*,scripts=True):
        args=['to-legacy',source,output,'--version',version,'--no-shaders']
        if self.workers==1:args.append('--no-parallel')
        if not scripts:args.append('--no-script-objects')
        for f in filters:args+=['--filter',f]
        self.run(*args)
    def pack(self,source,output,version):
        self.run('to-zen',source,output,'--version',version,*(['--no-parallel'] if self.workers==1 else []))
    def verify(self,utoc):
        self.run('verify',utoc)

def preflight(directory,*,keyed=False):
    root=Path(directory)
    if not root.is_dir():raise ValueError('select Content/Paks directory')
    tocs=sorted(root.glob('*.utoc'))
    if not tocs:raise ValueError('no .utoc in selected directory')
    files={};version=None
    for toc in tocs:
        if not re.fullmatch(r'[A-Za-z0-9_.-]+',toc.stem) or toc.stem==PATCH:
            raise ValueError('unsupported or conflicting container name')
        ucas=toc.with_suffix('.ucas')
        if any(p.is_symlink() or not p.is_file() for p in (toc,ucas)):raise ValueError('missing or unsafe UTOC/UCAS pair')
        header=probe_utoc(toc)
        if (header['encrypted'] and not keyed) or header['signed'] or toc.with_suffix('.sig').exists():
            raise ValueError('encrypted or signed container; skipping whole set')
        if header['partition_count']!=1 or header['container_flags']&~15:
            raise ValueError('unsupported multipart or unknown container flags')
        if version is not None and version!=header['toc_version']:raise ValueError('mixed TOC versions')
        version=header['toc_version']
        for p in (toc,ucas):files[p]=fingerprint(p)
        companion=toc.with_suffix('.pak')
        if companion.exists() or companion.is_symlink():
            if companion.is_symlink() or not companion.is_file():raise ValueError('unsafe companion PAK')
            files[companion]=fingerprint(companion)
    return files,version

def publish_bundle(bundle,out):
    # Linux atomic no-replace rename, including racing empty directories.
    libc=ctypes.CDLL(None,use_errno=True)
    try:rename=libc.renameat2
    except AttributeError:raise OSError(errno.ENOSYS,'atomic no-replace rename unavailable')
    rename.argtypes=[ctypes.c_int,ctypes.c_char_p,ctypes.c_int,ctypes.c_char_p,ctypes.c_uint]
    rename.restype=ctypes.c_int
    if rename(-100,os.fsencode(bundle),-100,os.fsencode(out),1):
        e=ctypes.get_errno();raise OSError(e,os.strerror(e),str(out))

def collect(root):
    entries={}
    size=0
    for p in root.rglob('*'):
        if p.is_symlink():raise ValueError('unexpected symlink in extraction')
        if not p.is_file():continue
        rel=p.relative_to(root).as_posix();safe_entry(rel)
        size+=p.stat().st_size
        if size>MAX_EXPORT:raise ValueError('extracted work exceeds 4 GiB')
        entries[rel]=p
    return entries

def dds_signature(asset,tools,work):
    with tempfile.TemporaryDirectory(dir=work,prefix='dds-verify-') as tmp:
        stage=Path(tmp)
        # The external serializer names the DDS after the .uasset basename.
        tools.export(asset,stage)
        files=list(stage.glob('*.dds'))
        if len(files)!=1 or files[0].stem!=asset.stem:raise ValueError('patch DDS export missing or ambiguous')
        d=parse_resource(files[0].read_bytes())
        import hashlib
    h=hashlib.sha256()
    for level in d.levels:h.update(level)
    return d.width,d.height,d.fmt,getattr(d,'layout',None),h.hexdigest()

def optimize_iostore(source,output=None,*,retoc=None,cooked_tools,version,asset_filter,
                     profile='balanced',max_size=2048,progress=None,cancel=None,workers=0,adaptive=False,advanced=False,allow_cooked_bc1=False):
    if profile not in {'quality','balanced','extreme','maximum'} or max_size<1:raise ValueError('invalid profile or max size')
    if not re.fullmatch(r'5\.[0-4]',version):raise ValueError('select exact UE 5.0–5.4 version')
    if not asset_filter or len(asset_filter)>200 or not asset_filter.strip() or asset_filter.startswith('-'):
        raise ValueError('provide a specific case-sensitive asset path/name filter')
    # Experimental options require a verified exact engine version.
    if (advanced or allow_cooked_bc1) and version!='5.0':
        raise ValueError('experimental IoStore retargeting/resampling currently restricted to UE5.0')
    if advanced:adaptive=True
    version_arg='UE'+version.replace('.','_')
    source=Path(source).resolve()
    from diskcache import forbid_source
    forbid_source(source)
    out=Path(output).resolve() if output else None
    if out and (out.is_relative_to(source) or source.is_relative_to(out) or out.exists()):
        raise ValueError('patch output must be new and separate from source')
    def check():
        if cancel and cancel():raise InterruptedError('cancelled')
    def log(msg):
        if progress:progress(msg)
    keyed=isinstance(retoc,Retoc) and retoc.archive_key is not None
    def ensure_original():
        current,_=preflight(source,keyed=keyed)
        if current!=original:raise ValueError('source container set changed during operation')
    check();original,toc_version=preflight(source,keyed=keyed)
    adapter=retoc or Retoc()
    # Limit extraction to explicit candidates. Validate the effective source list
    # before allowing external tools to create filesystem paths.
    workers=worker_count(workers)
    if isinstance(adapter,Retoc):adapter.workers=workers
    if keyed:
        for toc in sorted(source.glob('*.utoc')):
            if probe_utoc(toc)['encrypted']:
                check()
                adapter.verify(toc)
    rows=adapter.list(source)
    selected={path:chunk for _,chunk,path in rows if asset_filter in '../../../'+path and path.endswith('.uasset')}
    if any(asset_filter in '../../../'+path and path.endswith('.umap') for _,_,path in rows):
        raise ValueError('filter also matches maps; narrow the filter to textures')
    if len(selected)>MAX_ASSETS:raise ValueError('filter matches more than 1000 assets; narrow it')
    report={'workers':workers,'source':str(source),'filter':asset_filter,'version':version,'toc_version':toc_version,
            'selected':len(selected),'changed':[],'unchanged':[],'skipped':[],'payload_saved_bytes':0,
            'verified':False,'output':None}
    if not selected:return report
    with tempfile.TemporaryDirectory(prefix='neuro-iostore-') as tmp:
        work=Path(tmp);legacy=work/'legacy';stage=work/'stage';legacy.mkdir();stage.mkdir()
        log(f'Converting {len(selected)} Zen assets to Legacy')
        adapter.extract(source,legacy,version_arg,[asset_filter])
        check()
        exported=collect(legacy)
        if {p for p in exported if p.endswith(('.uasset','.umap'))}-set(selected):raise ValueError('unexpected asset in extraction')
        changed={}
        stop=threading.Event()
        def stopped():return stop.is_set() or bool(cancel and cancel())
        def evaluate(item):
            name,chunk=item
            if stopped():raise InterruptedError('cancelled')
            if name not in exported:return None,{'file':name,'reason':'retoc did not export asset'},None
            base=name[:-7]
            if base+'.m.ubulk' in exported:return None,{'file':name,'reason':'memory-mapped bulk unsupported'},None
            companions={ext:exported[base+ext] for ext in COMPANIONS if base+ext in exported}
            try:
                if '.uexp' not in companions:raise ValueError('missing split exports')
                if sum(p.stat().st_size for p in companions.values())>LIMIT:raise ValueError('aggregate asset too large')
                raw={ext:p.read_bytes() for ext,p in companions.items()}
                replacement,row=process_asset(name,raw,cooked_tools,profile=profile,max_size=max_size,cancel=stopped,adaptive=adaptive,advanced=advanced,allow_cooked_bc1=allow_cooked_bc1)
                return replacement,row,chunk
            except InterruptedError:raise
            except (ValueError,OSError,RuntimeError,NotImplementedError,subprocess.SubprocessError) as exc:
                return None,{'file':name,'reason':str(exc)},None
        # Parallel read-only evaluation; one coordinator stages complete groups.
        # Experimental changes still require exact composite round-trip verification.
        def estimated_bytes(item):
            base=item[0][:-7]
            return max(64*1024**2,6*sum(exported[base+ext].stat().st_size for ext in COMPANIONS if base+ext in exported))
        results=bounded_map(evaluate,selected.items(),workers,stop,weight=estimated_bytes)
        try:
            for replacement,row,chunk in results:
                check();name=row['file'];log('Evaluated '+name)
                if not replacement:
                    report['unchanged' if chunk is not None and 'before_bytes' in row else 'skipped'].append(row)
                    continue
                base=name[:-7]
                for ext,data in replacement.items():
                    target=stage/(base+ext);target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(data)
                signature=dds_signature(stage/name,cooked_tools,work)
                changed[name]=(chunk,signature)
                report['changed'].append(row);report['payload_saved_bytes']+=row['saved_bytes']
        finally:
            results.close()
        ensure_original();check()
        if not changed or out is None:return report
        scripts=exported.get('scriptobjects.bin')
        if scripts:
            if scripts.stat().st_size>LIMIT:raise ValueError('script object table exceeds safety limit')
            (stage/'scriptobjects.bin').write_bytes(scripts.read_bytes())
        # The only files handed to to-zen are validated changed groups and
        # optional original script-object context; no unrelated assets/shaders.
        out.parent.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(prefix='.neuro-iostore-',dir=out.parent) as tmp_out:
            bundle=Path(tmp_out)/'patch';bundle.mkdir()
            candidate=bundle/(PATCH+'.utoc')
            log('Building Zen patch container')
            adapter.pack(stage,candidate,version_arg);check()
            expected={PATCH+e for e in ('.utoc','.ucas','.pak')}
            if {p.name for p in bundle.iterdir()}!=expected or any(p.is_symlink() or not p.is_file() for p in bundle.iterdir()):
                raise ValueError('unexpected patch file set')
            header=probe_utoc(candidate)
            if header['toc_version']!=toc_version or header['encrypted'] or header['signed'] or header['partition_count']!=1:
                raise ValueError('patch TOC metadata mismatch')
            adapter.verify(candidate)
            patch_rows=adapter.list(candidate)
            if {name:chunk for _,chunk,name in patch_rows}!={name:v[0] for name,v in changed.items()}:
                raise ValueError('patch package identity mismatch')
            # Verify in read-only overlay context, retaining original global
            # script-object container and imports. Check patch priority explicitly.
            view=work/'combined';view.mkdir()
            for p in original:(view/p.name).symlink_to(p)
            for p in bundle.iterdir():(view/p.name).symlink_to(p)
            effective={name:(container,chunk) for container,chunk,name in adapter.list(view)}
            for name,(chunk,_) in changed.items():
                if effective.get(name)!=(PATCH,chunk):raise ValueError('patch not effective in retoc composite')
            verify=work/'verify';verify.mkdir()
            # Limit argument length and avoid substring collisions: match exact
            # full package paths, and verify resulting set before DDS checks.
            paths=list(changed)
            for start in range(0,len(paths),32):
                check();adapter.extract(view,verify,version_arg,['../../../'+name for name in paths[start:start+32]],scripts=False)
            verified=collect(verify)
            if {name for name in verified if name.endswith('.uasset')}!=set(changed):
                raise ValueError('patch round-trip asset set mismatch')
            for name,(_,signature) in changed.items():
                check()
                if dds_signature(verify/name,cooked_tools,work)!=signature:
                    raise ValueError('patch round-trip DDS mismatch: '+name)
            ensure_original();check()
            if out.exists():raise ValueError('patch output collision')
            publish_bundle(bundle,out)
            report.update(output=str(out),verified=True)
    return report

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('source',help='directory containing complete IoStore pairs')
    p.add_argument('--output',help='new separate patch directory; default dry run')
    p.add_argument('--retoc')
    p.add_argument('--list-assets',action='store_true',help='read-only path listing for choosing a filter')
    p.add_argument('--cooked-tool')
    p.add_argument('--ue-version')
    p.add_argument('--asset-filter')
    p.add_argument('--max-size',type=int,default=2048)
    p.add_argument('--workers',type=int,default=0)
    p.add_argument('--adaptive',action='store_true',help='semantic mip selection')
    p.add_argument('--advanced',action='store_true',help='experimental UE5.0 intermediate resize')
    p.add_argument('--allow-cooked-bc1',action='store_true',help='experimental UE5.0 quality-gated format retargeting')
    p.add_argument('--profile',choices=['quality','balanced','extreme','maximum'],default='balanced')
    a=p.parse_args()
    if a.max_size<1:p.error('max-size must be positive')
    try:
        if a.list_assets:
            source=Path(a.source).resolve()
            preflight(source)
            for container,chunk,path in Retoc(a.retoc).list(source):
                if a.asset_filter is None or a.asset_filter in path:
                    print(json.dumps({'container':container,'chunk_id':chunk,'path':path}))
            return
        from toolchain import bundled_cooked
        a.cooked_tool=a.cooked_tool or bundled_cooked()
        if not all((a.cooked_tool,a.ue_version,a.asset_filter)):
            p.error('build/analyze requires --cooked-tool, --ue-version and --asset-filter')
        r=optimize_iostore(a.source,a.output,retoc=Retoc(a.retoc),cooked_tools=CookedTools(a.cooked_tool,a.ue_version),
           version=a.ue_version,asset_filter=a.asset_filter,profile=a.profile,max_size=a.max_size,workers=a.workers,adaptive=a.adaptive,advanced=a.advanced,allow_cooked_bc1=a.allow_cooked_bc1)
        print(json.dumps(r,indent=2))
    except (OSError,ValueError,RuntimeError,subprocess.SubprocessError) as exc:p.exit(1,str(exc)+'\n')
if __name__=='__main__':main()
