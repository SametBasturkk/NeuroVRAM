"""Optional CUE4Parse read-only backend. No signing or package writing."""
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
from pak import LIMIT, safe_entry, fingerprint

def pak_layout(path):
    """Bounded structural probe; a matching footer does not validate the key."""
    path=Path(path)
    with path.open('rb') as f:
        size=f.seek(0,os.SEEK_END)
        if size<223:return None
        f.seek(-223,os.SEEK_END)
        tail=f.read(223)
    if tail[17:21]!=b'\xe1\x12\x6f\x5a' or tail[16] not in (0,1):return None
    version=struct.unpack_from('<I',tail,21)[0]
    offset,length=struct.unpack_from('<QQ',tail,27)
    if not 8<=version<=11 or not length or offset+length>size-223:return None
    # A normal V8+ layout ends 221 bytes from EOF; avoid ambiguous detection.
    if tail[19:23]==b'\xe1\x12\x6f\x5a':return None
    return 'wukong'

class CueReader:
    def __init__(self,executable,*,archive_key=None,profile='ue5.0',timeout=300,usmap=None,oodle=None):
        self.executable=str(executable);self.archive_key=archive_key
        self.profile=profile;self.timeout=timeout;self._lists={}
        self.usmap=usmap;self.oodle=oodle
    def _run(self,command,source,*args):
        from archive_key import LIMITED_EXEC
        secret=self.archive_key.pipe()+b'\n' if self.archive_key else b'\n'
        # Same resource cap and key-safe diagnostics as the existing adapter.
        # The helper always reads stdin; no key in argv/environment.
        env=os.environ.copy()
        env.pop('NEUROVRAM_USMAP',None)
        if self.usmap:env['NEUROVRAM_USMAP']=str(self.usmap)
        if self.oodle:env['NEUROVRAM_OODLE_LIBRARY']=str(self.oodle)
        # Limit managed heap; worker budget still accounts for native memory.
        env['DOTNET_GCHeapHardLimit']='0x40000000'
        with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
            try:
                result=subprocess.run([sys.executable,'-c',LIMITED_EXEC,str(LIMIT),
                  self.executable,command,self.profile,str(source),*args],
                  input=secret,stdout=out,stderr=err,timeout=self.timeout,env=env)
            except subprocess.SubprocessError:
                raise RuntimeError('CUE4Parse reader timed out or failed') from None
            if result.returncode:
                message={3:'AES key rejected or required',6:'invalid Oodle library',
                         7:'not a texture asset',8:'unsupported texture layout, tiling, HDR or size',
                         9:'unsupported texture pixel format',10:'missing or mismatched mip bulk data',
                         5:'asset/archive parser failed (check UE profile, USMAP and Oodle)'}.get(result.returncode,'reader failed')
                raise RuntimeError('CUE4Parse: '+message)
            out.seek(0);data=out.read(LIMIT+1)
            if len(data)>LIMIT:raise ValueError('CUE4Parse output exceeds safety limit')
            return data
    def info(self,source):
        self.entries(source,'../../../')
        return '../../../','CUE4Parse-'+self.profile
    def _index(self,source):
        stamp=fingerprint(Path(source));cache=(str(source),stamp)
        cached=self._lists.get(cache)
        if cached is not None:return cached
        names=json.loads(self._run('list',source))
        if not isinstance(names,list) or len(names)>2_000_000:raise ValueError('invalid CUE4Parse index')
        seen=set();lookup={}
        for raw in names:
            if not isinstance(raw,str):raise ValueError('invalid CUE4Parse path')
            # CUE4Parse's full-directory index can expose virtual root names
            # with one leading slash. Never use this raw key as a disk path.
            name=raw[1:] if raw.startswith('/') else raw
            safe_entry(name)
            if name.casefold() in seen:raise ValueError('duplicate or case-colliding CUE4Parse path')
            seen.add(name.casefold())
            lookup[name]=raw
        if fingerprint(Path(source))!=stamp:raise ValueError('archive changed during inventory')
        self._lists={cache:lookup}
        return lookup
    def entries(self,source,mount):
        return list(self._index(source))
    def _raw_name(self,source,name):
        safe_entry(name)
        try:return self._index(source)[name]
        except KeyError:raise ValueError('CUE4Parse entry not present in validated index') from None
    def get(self,source,mount,name):
        return self._run('get',source,self._raw_name(source,name))
    def texture_dds(self,source,name):
        from dds import parse
        data=self._run('texture-dds',source,self._raw_name(source,name))
        parse(data,view=True)
        return data
    def types(self,source,name):
        values=json.loads(self._run('types',source,self._raw_name(source,name)))
        if not isinstance(values,list) or len(values)>65536 or any(not isinstance(v,str) or not v.isidentifier() for v in values):
            raise ValueError('invalid CUE4Parse export metadata')
        return values
    def pack(self,*args):
        raise ValueError('CUE4Parse backend is read-only')

def fallback(source,key,*,usmap=None,oodle=None,ue_version=None):
    from toolchain import bundled_binary
    exe=bundled_binary('cue-reader')
    if not exe:return None
    return CueReader(exe,archive_key=key,profile=pak_layout(source) or ('ue'+ue_version if ue_version else 'ue5.0'),usmap=usmap,oodle=oodle)

def select_usmap(root,explicit=None):
    """Use only an explicit file or one unambiguous local mapping."""
    if explicit:
        p=Path(explicit).expanduser()
        if p.is_symlink() or not p.is_file() or p.suffix.lower()!='.usmap' or p.stat().st_size>LIMIT:
            raise ValueError('invalid .usmap file')
        return p.resolve()
    candidates=[]
    for p in Path(root).rglob('*'):
        if p.suffix.lower()=='.usmap' and not p.is_symlink() and p.is_file() and p.stat().st_size<=LIMIT and p.resolve().is_relative_to(root):
            candidates.append(p.resolve())
            if len(candidates)>1:return None
    return candidates[0] if candidates else None

def select_oodle(explicit=None):
    value=explicit or os.environ.get('NEUROVRAM_OODLE_LIBRARY')
    if not value:return None
    p=Path(value).expanduser()
    if not p.is_file():raise ValueError('Oodle library not found')
    with p.open('rb') as f:header=f.read(20)
    if len(header)<20 or header[:6]!=b'\x7fELF\x02\x01' or header[18:20]!=b'\x3e\x00':
        raise ValueError('Oodle requires an authorized Linux x86-64 ELF library')
    return p.resolve()
