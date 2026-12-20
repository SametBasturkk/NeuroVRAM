"""Optional integration with UE4-DDS-Tools (legacy cooked assets, UE4/5.0–5.4)."""
import os
import json
import hashlib
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from dds import parse, RAW
from multi_dds import parse_resource, Resource
from neurovram import choose, NON_COLOR, NON_COLOR_BASENAME, semantic_kind
from quality import decode, alpha_kind
from pak import LIMIT,digest

COMPANIONS=('.uasset','.uexp','.ubulk','.uptnl')
VERSION=re.compile(r'(?:4\.(?:[0-9]|1[0-9]|2[0-7])|5\.[0-4])\Z')

class VirtualTextureError(ValueError):
    """A serialized virtual texture requires a tile-aware reader."""


class CookedTools:
    def __init__(self,script,version,timeout=180):
        self.script=Path(script).expanduser().resolve()
        if not self.script.is_file():raise ValueError('Select UE4-DDS-Tools src/main.py')
        if not VERSION.fullmatch(version):raise ValueError('Provide exact supported Unreal version (4.0–4.27 or 5.0–5.4)')
        self.version=version;self.timeout=timeout
        h=hashlib.sha256(version.encode())
        for p in sorted(self.script.parent.rglob('*.py')):
            h.update(p.relative_to(self.script.parent).as_posix().encode());h.update(p.read_bytes())
        self.cache_identity=h.hexdigest()

    def run(self,asset,mode,output,texture=None,convert_bc1=False,convert_bc3=False,channel_target=None,inventory=False,shared=False):
        args=[sys.executable,str(self.script),str(asset)]
        if texture:args.append(str(texture))
        args+=['--mode='+mode,'--version='+self.version,'--save_folder='+str(output)]
        if convert_bc1:args+=['--neurovram_bc1']
        if convert_bc3:args+=['--neurovram_bc3']
        if channel_target==98:args+=['--neurovram_bc7']
        if channel_target in {80,83}:args+=['--neurovram_bc4' if channel_target==80 else '--neurovram_bc5']
        if inventory:args+=["--neurovram_inventory"]
        if shared:args+=["--neurovram_shared"]
        if mode=='export':args+=['--export_as=dds','--skip_non_texture']
        # Run only on temporary copies, cap single files, capture errors.
        wrapper="import os,resource,sys; n=int(sys.argv[1]); resource.setrlimit(resource.RLIMIT_FSIZE,(n,n)); os.execv(sys.argv[2],sys.argv[2:])"
        with tempfile.TemporaryFile() as log:
            result=subprocess.run([sys.executable,'-c',wrapper,str(LIMIT),*args],
                cwd=self.script.parent,stdout=log,stderr=subprocess.STDOUT,timeout=self.timeout)
            if result.returncode:
                log.seek(0,os.SEEK_END);size=log.tell();log.seek(max(0,size-2000))
                message=log.read().decode(errors='replace').strip()
                if 'Virtual Textures are not supported' in message or 'bIsVirtual should be false' in message:
                    exc=VirtualTextureError('virtual texture tile/page-table layout unsupported; preserved')
                    log.seek(0)
                    # bounded diagnostic data; the serializer never writes VT.
                    match=re.search(rb'NEUROVRAM_VT (\{[^\r\n]{1,2048}\})',log.read(65536))
                    if match:
                        try:exc.metadata=json.loads(match[1])
                        except ValueError:pass
                    raise exc
                raise ValueError(f'UE4-DDS-Tools {mode} failed: '+message)

            if mode=='export':
                log.seek(0)
                match=re.search(rb'Skipped a non-texture asset.*class: ([a-zA-Z0-9_./]+)\)',log.read(16384))
                if match:return match[1].decode('ascii')

    def export(self,asset,output):
        return self.run(asset,'export',output)
    def validate(self,asset,output):
        self.run(asset,'valid',output)
    def inject(self,asset,texture,output):
        self.run(asset,'inject',output,texture)
    def inject_channels(self,asset,texture,output,target):
        self.run(asset,'inject',output,texture,channel_target=target)
    def inject_bc3(self,asset,texture,output):
        self.run(asset,'inject',output,texture,convert_bc3=True)
    def inject_bc1(self,asset,texture,output):
        self.run(asset,'inject',output,texture,convert_bc1=True)

def _process_asset(name,files,tools,*,profile='balanced',max_size=2048,cancel=None,allow_cooked_bc1=False,adaptive=False,advanced=False):
    """files: extension -> bytes. Return verified legacy asset group or no change."""
    if '.uasset' not in files or any(e not in COMPANIONS for e in files):
        raise ValueError('unsupported cooked asset group')
    if any(len(b)>LIMIT for b in files.values()):raise ValueError('cooked asset exceeds safety limit')
    # Optional streaming payloads are not yet supported reliably.
    if '.uptnl' in files:raise ValueError('optional streaming payload unsupported')
    def check():
        if cancel and cancel():raise InterruptedError('cancelled')
    check()
    with tempfile.TemporaryDirectory(prefix='neurovram-cooked-') as work:
        root=Path(work);original=root/'original';export=root/'export';edit=root/'edit';verify=root/'verify'
        for d in (original,export,edit,verify):d.mkdir()
        # Use a fixed basename so external tools never parse an untrusted path.
        asset=original/'texture.uasset'
        for ext,data in files.items():(original/('texture'+ext)).write_bytes(data)
        try:
            asset_class=tools.export(asset,export)
        except VirtualTextureError as exc:
            return None,dict(file=name,reason=str(exc),resource_type='virtual-texture',
                             input_bytes=sum(map(len,files.values())),tiles_modified=0,virtual_metadata=getattr(exc,"metadata",None))
        check()
        exported=list(export.glob('*.dds'))
        if not exported:return None,{'file':name,'reason':'not a supported texture asset','asset_class':asset_class or 'unknown'}
        if len(exported)!=1 or exported[0].name!='texture.dds':
            from universal import export_inventory
            row={'file':name,'reason':'multiple texture exports unsupported','exports':len(exported),
                 'inventory':export_inventory(exported)}
            if advanced and adaptive and profile=='maximum' and isinstance(tools,CookedTools):
                from shared_cooked import process_shared
                return process_shared(name,files,tools,asset,export,edit,verify,exported,row,check,allow_cooked_bc1)
            return None,row
        raw=exported[0].read_bytes()
        previous=parse_resource(raw)
        # Only explicitly named color maps, and every source mip must be opaque.
        bc1_gate='disabled'
        if allow_cooked_bc1 and not isinstance(previous,Resource):
            if adaptive and (previous.fmt in {28,87,83} or (advanced and previous.fmt in {77,98} and semantic_kind(name,previous.fmt)=='scalar')) and semantic_kind(name,previous.fmt) and previous.alpha_mode not in {2,4}:
                bc1_gate='eligible'
            elif previous.fmt not in ({77,78,98,99}|(RAW if adaptive else set())):
                bc1_gate='not_bc3_or_bc7'
            elif advanced and adaptive and profile=='maximum' and previous.fmt in RAW and previous.alpha_mode not in {2,4} and not re.search(r'diffuse|albedo|base[_ -]?colou?r|colou?r|(?:^|_)d$',Path(name).stem,re.I):
                from coverage_opt import policy
                bc1_gate='eligible' if policy(name,previous.fmt) else 'protected_or_unconfirmed_color'
            elif advanced and adaptive and profile=='maximum' and previous.fmt in {77,78} and previous.alpha_mode not in {2,4} and (NON_COLOR.search(name) or NON_COLOR_BASENAME.search(Path(name).stem) or not re.search(r'diffuse|albedo|base[_ -]?colou?r|colou?r|(?:^|_)d$',Path(name).stem,re.I)):
                from coverage_opt import policy
                if policy(name,previous.fmt) and all(alpha_kind(decode(previous,i)) in {'opaque','binary'} for i in range(len(previous.levels))):
                    bc1_gate='eligible'
                else:
                    bc1_gate='protected_or_unconfirmed_color'
            elif (previous.alpha_mode in {2,4} or NON_COLOR.search(name)
                  or NON_COLOR_BASENAME.search(Path(name).stem)
                  or re.search(r'(?:^|/)(?:widgets|hud|ui)(?:/|$)',name,re.I)
                  or not re.search(r'diffuse|albedo|base[_ -]?colou?r|colou?r|(?:^|_)d$',Path(name).stem,re.I)):
                bc1_gate='protected_or_unconfirmed_color'
            else:
                kinds=[alpha_kind(decode(previous,i)) for i in range(len(previous.levels))]
                if previous.fmt not in RAW and ('continuous' in kinds or ('binary' in kinds and (not adaptive or previous.alpha_mode==3))):
                    bc1_gate='nonopaque_source_mip'
                else:
                    bc1_gate='eligible'
        if allow_cooked_bc1 and advanced and adaptive and profile=='maximum' and not isinstance(previous,Resource):
            from universal import semantic
            if previous.fmt in RAW|{77,78} and semantic(name,previous.fmt) in {'UI','lighting','opacity'}:
                bc1_gate='eligible'
        eligible=bc1_gate=='eligible'
        classic=False
        audit_fields={}
        max_drop=None;fallbacks=0;validated=False;bc1_rejected=None
        expected={'texture'+ext for ext in files}
        optimized=root/'replacement.dds'
        candidate=edit/'texture.uasset'
        while True:
            new,row=choose(raw,name,max_size,profile,eligible,max_drop=max_drop,adaptive=adaptive,advanced=advanced,classic=classic)
            if 'mip_analysis' in row:
                audit_fields={k:row[k] for k in ('semantic','alpha_mode','mip_count','mip_analysis')}
            else:row.update(audit_fields)
            updated=parse_resource(new)
            converted=previous.fmt!=updated.fmt
            row.update(file=name,asset_type='legacy-cooked',format_preserved=not converted,
                       sidecar_fallbacks=fallbacks,bc1_eligible=bc1_gate=='eligible',bc1_gate=bc1_gate)
            if bc1_rejected:row['bc1_rejected']=bc1_rejected
            if new==raw:
                if fallbacks:row['reason']='no safe mip candidate preserves original sidecar set'
                return None,row
            if converted and (not eligible or (previous.fmt,updated.fmt) not in
                              {(87,98),(77,71),(78,72),(98,71),(99,72),(87,71),(87,77),(91,72),(91,78),(28,71),(28,77),(29,72),(29,78),(28,80),(28,83),(87,80),(87,83),(83,80),(77,80),(98,80)}):
                raise ValueError('unsupported cooked format change')
            if not validated:
                tools.validate(asset,original);check();validated=True
            optimized.write_bytes(new)
            try:
                if converted and updated.fmt in {80,83,98}:tools.inject_channels(asset,optimized,edit,updated.fmt)
                elif converted and updated.fmt in {77,78}:tools.inject_bc3(asset,optimized,edit)
                elif converted:tools.inject_bc1(asset,optimized,edit)
                else:tools.inject(asset,optimized,edit)
                check()
                actual={p.name for p in edit.iterdir() if p.is_file() and not p.is_symlink()}
                if any(p.is_symlink() or not p.is_file() for p in edit.iterdir()):
                    raise ValueError('unsafe serializer output')
                if actual!=expected:
                    if expected-actual=={'texture.ubulk'} and not actual-expected:
                        fallbacks+=1
                        if row['method']=='coverage-resample' and classic is not True:
                            classic=True if classic=='v15' else 'v15'
                            shutil.rmtree(edit);edit.mkdir();check();continue
                        if row['method'] in {'constant-exact','adaptive-resample','hybrid-resample','coverage-resample','multi-constant'}:
                            advanced=False;max_drop=None
                            shutil.rmtree(edit);edit.mkdir();check();continue
                        max_drop=row['mip_drop']-1
                        shutil.rmtree(edit);edit.mkdir();check()
                        if converted and row['mip_drop']==0:
                            eligible=False;max_drop=None;bc1_rejected='BC1 would remove bulk sidecar'
                        continue
                    raise ValueError('sidecar set changed; unsafe overlay')
                if any((edit/n).stat().st_size>LIMIT for n in expected):raise ValueError('output exceeds safety limit')
                tools.validate(candidate,edit);check()
                tools.export(candidate,verify);check()
                verified=list(verify.glob('*.dds'))
                if len(verified)!=1 or verified[0].name!='texture.dds':raise ValueError('round-trip DDS export missing or ambiguous')
                decoded=parse_resource(verified[0].read_bytes())
                if (decoded.fmt,decoded.width,decoded.height,getattr(decoded,'layout',None),decoded.levels)!=(updated.fmt,updated.width,updated.height,getattr(updated,'layout',None),updated.levels):
                    raise ValueError('round-trip DDS payload mismatch')
                break
            except (ValueError,OSError,RuntimeError,subprocess.SubprocessError) as exc:
                if isinstance(exc,InterruptedError):raise
                if row['method']=='coverage-resample' and classic is not True:
                    classic=True if classic=='v15' else 'v15'
                    for directory in (edit,verify):
                        shutil.rmtree(directory);directory.mkdir()
                    check();continue
                if advanced and row['method'] in {'constant-exact','adaptive-resample','hybrid-resample','coverage-resample','multi-constant'}:
                    advanced=False;max_drop=None
                    for directory in (edit,verify):
                        shutil.rmtree(directory);directory.mkdir()
                    check();continue
                if not converted:raise
                bc1_rejected=str(exc);eligible=False;max_drop=None
                for directory in (edit,verify):
                    shutil.rmtree(directory);directory.mkdir()
                check()
        replacement={ext:(edit/('texture'+ext)).read_bytes() for ext in files}
        row.update(source_hashes={ext:digest(b) for ext,b in files.items()},
                   output_hashes={ext:digest(b) for ext,b in replacement.items()},roundtrip_verified=True)
        return replacement,row


def process_asset(name,files,tools,*,profile='balanced',max_size=2048,cancel=None,allow_cooked_bc1=False,adaptive=False,advanced=False):
    """Persistent cooked results only for pinned real serializer, not test doubles.
    Verify complete group and per-sidecar content hashes on cache hits. Previous
    results were exported, validated and re-exported before being cached.
    Archive publication always independently checks entry readback.
    """
    import diskcache
    if cancel and cancel():raise InterruptedError('cancelled')
    options=dict(profile=profile,max_size=max_size,cancel=cancel,allow_cooked_bc1=allow_cooked_bc1,adaptive=adaptive,advanced=advanced)
    identity=getattr(tools,'cache_identity',None)
    if not identity or diskcache.path() is None:return _process_asset(name,files,tools,**options)
    if '.uasset' not in files or any(e not in COMPANIONS or len(b)>LIMIT for e,b in files.items()):return _process_asset(name,files,tools,**options)
    source_hashes={ext:digest(b) for ext,b in files.items()}
    # Full name included for policy/semantic identity; no source path on disk.
    key=diskcache.key('cooked',[identity,name,profile,max_size,allow_cooked_bc1,adaptive,advanced,source_hashes],b'')
    cached=diskcache.get(key)
    if cached is not None:
        replacement,row=cached
        if row.get('file')==name and (replacement is None or (
                set(replacement)==set(files) and row.get('roundtrip_verified') is True and
                row.get('source_hashes')==source_hashes and row.get('output_hashes')=={ext:digest(b) for ext,b in replacement.items()})):
            if cancel and cancel():raise InterruptedError('cancelled')
            return replacement,row
    replacement,row=_process_asset(name,files,tools,**options)
    # Finished verified asset is a resumable checkpoint even if cancellation
    # arrived after the final round-trip. Never cache exceptions/partial output.
    if not row.get("bc1_rejected"):
        diskcache.put(key,row,replacement)
    if cancel and cancel():raise InterruptedError('cancelled')
    return replacement,row
