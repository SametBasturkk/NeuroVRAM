"""Byte-exact no-op round-trip verification of shared cooked texture groups."""
import argparse
import json
from pathlib import Path
import sys
import tempfile

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from cooked import CookedTools, COMPANIONS
from pak import Repak, LIMIT, safe_entry
from toolchain import bundled_cooked
from scripts.audit_exports import sha


def verify(source,version,repak=None,prefix=''):
    source=Path(source).resolve()
    before=sha(source)
    reader=Repak(repak)
    mount,_=reader.info(source)
    names=set(reader.entries(source,mount))
    tools=CookedTools(bundled_cooked(),version)
    report=[]
    for name in sorted(n for n in names if n.startswith(prefix) and n.endswith('_BuiltData.uasset')):
        safe_entry(name)
        with tempfile.TemporaryDirectory(prefix='nv-verify-shared-') as t:
            p=Path(t)
            original,export,edit,verify=[p/n for n in ('original','export','edit','verify')]
            for d in (original,export,edit,verify):d.mkdir()
            total=0
            for ext in COMPANIONS:
                member=name[:-7]+ext
                if member not in names:continue
                if ext=='.uptnl':raise ValueError('optional streaming payload unsupported')
                data=reader.get(source,mount,member)
                total+=len(data)
                if total>LIMIT:raise ValueError('shared group exceeds safety limit')
                (original/('texture'+ext)).write_bytes(data)
            asset=original/'texture.uasset'
            tools.validate(asset,original)
            tools.export(asset,export)
            initial={v.name:sha(v) for v in export.glob('*.dds')}
            if len(initial)<2:continue
            if 'texture.0.dds' not in initial:raise ValueError('missing first texture export')
            tools.inject(asset,export/'texture.0.dds',edit)
            tools.validate(edit/'texture.uasset',edit)
            tools.export(edit/'texture.uasset',verify)
            final={v.name:sha(v) for v in verify.glob('*.dds')}
            src_files={v.name:sha(v) for v in original.iterdir()}
            dst_files={v.name:sha(v) for v in edit.iterdir()}
            row=dict(asset=name,exports=len(initial),dds_exact=initial==final,
                     sidecars_preserved=set(src_files)==set(dst_files),package_byte_exact=src_files==dst_files)
            if not all(row[k] for k in ('dds_exact','sidecars_preserved','package_byte_exact')):
                raise ValueError('no-op shared round-trip mismatch: '+name)
            report.append(row)
    if not report or before!=sha(source):raise ValueError('no groups or original changed')
    return dict(original_sha256=before,source_preserved=True,groups=report)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('pak',type=Path)
    p.add_argument('output',type=Path)
    p.add_argument('--ue-version',required=True)
    p.add_argument('--repak')
    p.add_argument('--prefix',default='')
    args=p.parse_args()
    if args.output.resolve().is_relative_to(args.pak.resolve().parent):p.error('use a separate report folder')
    result=verify(args.pak,args.ue_version,args.repak,args.prefix)
    with args.output.open('x') as stream:json.dump(result,stream,indent=2)
    print(sum(g['exports'] for g in result['groups']),'byte-exact DDS exports')


if __name__=='__main__':main()
