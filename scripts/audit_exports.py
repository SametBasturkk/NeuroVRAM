"""Inspect shared cooked groups and prove whether a no-op injection is lossless.

Uses temporary files only, never publishes a replacement. No executable game
code or game bytes are copied into the resulting report.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from cooked import COMPANIONS, CookedTools
from dds import parse, u32
from multi_dds import is_multi
from pak import Repak, LIMIT, safe_entry
from toolchain import bundled_cooked
from universal import audit, export_inventory


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()


def analyze(path, record):
    if 'format' not in record:return
    data=path.read_bytes()
    if is_multi(data):return
    if record.get('status')=='inventory only: missing pitch flag':
        buf=bytearray(data)
        struct.pack_into('<I',buf,8,u32(buf,8)|8)
        data=bytes(buf)
    d=parse(data,view=True)
    metadata=audit(d,'BuiltData')
    from lighting import assess_mip
    record['mip_probe']=assess_mip(d)
    record['channels']=metadata['mip_analysis']
    record['decision']='preserve shared export, no verified lighting atlas remap'


def inspect_group(pak, reader, mount, members, tools, probe=False):
    with tempfile.TemporaryDirectory(prefix='nv-shared-') as tmp:
        root=Path(tmp)
        original,dds,edit,verify=[root/p for p in ('original','dds','edit','verify')]
        for folder in (original,dds,edit,verify):folder.mkdir()
        total=0
        for ext,member in members.items():
            blob=reader.get(pak,mount,member)
            total+=len(blob)
            if total>LIMIT:raise ValueError('group exceeds size limit')
            (original/('texture'+ext)).write_bytes(blob)
        asset=original/'texture.uasset'
        tools.export(asset,dds)
        files=sorted(dds.glob('*.dds'))
        names={p.name for p in files}
        if len(files)<2 or names!={f'texture.{i}.dds' for i in range(len(files))}:
            raise ValueError('expected contiguous multi-export indices')
        records=export_inventory(files)
        for path,record in zip(files,records):analyze(path,record)
        result=dict(asset=members['.uasset'],exports=records,
                    serializer_identity=False,dds_identity=False,package_identity=False)
        stage='source validation'
        try:
            tools.validate(asset,original)
            result['serializer_identity']=True
            stage='no-op injection'
            tools.inject(asset,dds/'texture.0.dds',edit)
            edited=edit/'texture.uasset'
            expected={p.name for p in original.iterdir()}
            if {p.name for p in edit.iterdir()}!=expected:raise ValueError('sidecar set changed')
            result['package_identity']=all(sha(original/n)==sha(edit/n) for n in expected)
            stage='candidate validation'
            tools.validate(edited,edit)
            stage='DDS re-export'
            tools.export(edited,verify)
            result['dds_identity']=names=={p.name for p in verify.iterdir()} and all(
                sha(dds/n)==sha(verify/n) for n in names)
            if probe and result['package_identity'] and result['dds_identity']:
                stage='isolated mip probe'
                item=min((r for r in records if r.get('format')=='BC1' and r['mips']>2
                          and r['surfaces']==1 and min(r['width'],r['height'])>=32),
                         key=lambda r:r['bytes'])
                name=item['export']
                sample=dds/name
                candidate=parse(sample.read_bytes()).build(drop=1)
                sample.write_bytes(candidate)
                trial=root/'trial'
                checked=root/'checked'
                trial.mkdir()
                checked.mkdir()
                tools.inject(asset,dds/'texture.0.dds',trial)
                if {p.name for p in trial.iterdir()}!=expected:raise ValueError('sidecars changed')
                tools.validate(trial/'texture.uasset',trial)
                tools.export(trial/'texture.uasset',checked)
                actual=parse((checked/name).read_bytes())
                wanted=parse(candidate)
                result['probe_export']=name
                result['probe_verified']=(names=={p.name for p in checked.iterdir()}
                    and all(sha(dds/n)==sha(checked/n) for n in names-{name})
                    and (actual.width,actual.height,actual.fmt,actual.levels)==
                        (wanted.width,wanted.height,wanted.fmt,wanted.levels))
        except (OSError,ValueError,RuntimeError,subprocess.SubprocessError):
            result['failure_stage']=stage
        return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('pak',type=Path)
    p.add_argument('output',type=Path)
    p.add_argument('--ue-version',required=True)
    p.add_argument('--probe',action='store_true',help='test one isolated mip change per temporary package')
    p.add_argument('--repak')
    p.add_argument('--prefix',default='')
    args=p.parse_args()
    source=args.pak.resolve()
    if args.output.resolve().is_relative_to(source.parent):p.error('use a separate report folder')
    before=sha(source)
    reader=Repak(args.repak)
    mount,_=reader.info(source)
    names=set(reader.entries(source,mount))
    tools=CookedTools(bundled_cooked(),args.ue_version)
    groups=[]
    for name in sorted(names):
        if not name.startswith(args.prefix):continue
        if not re.search(r'_BuiltData\.uasset$',name,re.I):continue
        safe_entry(name)
        members={ext:name[:-7]+ext for ext in COMPANIONS if name[:-7]+ext in names}
        if '.uptnl' in members:raise ValueError('optional payload unsupported')
        groups.append(inspect_group(source,reader,mount,members,tools,args.probe))
    if args.probe and not all(g.get('probe_verified') for g in groups):
        raise RuntimeError('isolated export verification failed')
    if not groups or sha(source)!=before:raise ValueError('missing groups or original changed')
    with args.output.open('x') as stream:
        json.dump(dict(source_preserved=True,sha256=before,groups=groups),stream,separators=(',',':'),allow_nan=False)


if __name__=='__main__':main()
