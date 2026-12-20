"""Read-only package header audit: class inventory and texture imports."""
import argparse
import contextlib
import csv
import io
import json
from pathlib import Path
import sys
import tempfile
import threading
from collections import Counter
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
sys.path.insert(0,str(ROOT/'vendor/ue4-dds-tools/src'))
from unreal.uasset import Uasset
from pak import Repak,bounded_map,worker_count,fingerprint


def metadata(asset,version):
    a=Uasset(str(asset),version=version,metadata_only=True)
    classes=Counter(e.class_name for e in a.exports)
    textures=[{'name':i.name,'class':i.class_name,'package':str(i.package_name)}
              for i in a.imports if getattr(i,'class_name','').startswith(('Texture','VirtualTexture','LightMapTexture','ShadowMapTexture'))]
    return {'classes':dict(classes),'texture_imports':textures,
            'texture_exports':sum(e.is_texture() for e in a.exports)}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('pak',type=Path);p.add_argument('groups',type=Path);p.add_argument('output',type=Path)
    p.add_argument('--version',default='4.21');p.add_argument('--workers',type=int,default=4)
    args=p.parse_args()
    if args.output.resolve()==args.pak.resolve():raise ValueError('output must differ from source')
    source=fingerprint(args.pak)
    r=Repak();mount,_=r.info(args.pak)
    names=[x['asset'] for x in csv.DictReader(args.groups.open()) if x['decision']=='skipped' and not x['exports']]
    # The vendor parser logs by default. Run each header parse in a separate
    # subprocess to keep its stdout isolated (and never parse export bodies).
    import subprocess
    def inspect(name):
        try:
            with tempfile.TemporaryDirectory() as t:
                path=Path(t)/'asset.uasset';path.write_bytes(r.get(args.pak,mount,name))
                code='import sys,contextlib,io,json; from scripts.audit_metadata import metadata; c=contextlib.redirect_stdout(io.StringIO()); c.__enter__(); m=metadata(sys.argv[1],sys.argv[2]); c.__exit__(None,None,None); print(json.dumps(m))'
                proc=subprocess.run([sys.executable,'-c',code,str(path),args.version],cwd=ROOT,capture_output=True,timeout=30,check=True)
                return dict(asset=name,**json.loads(proc.stdout))
        except (ValueError,RuntimeError,OSError,subprocess.SubprocessError) as e:
            return dict(asset=name,error=type(e).__name__)
    rows=list(bounded_map(inspect,names,worker_count(args.workers),threading.Event()))
    if fingerprint(args.pak)!=source:raise RuntimeError('source changed')
    args.output.write_text(json.dumps({'groups':len(rows),'parsed':sum('error' not in x for x in rows),
                            'texture_exports':sum(x.get('texture_exports',0) for x in rows),
                            'groups_with_texture_imports':sum(bool(x.get('texture_imports')) for x in rows),
                            'rows':rows},separators=(',',':')))
if __name__=='__main__':main()
