"""Targeted real PAK regression; source untouched."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import sys
import time
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from pak import Repak,optimize_archive
from cooked import CookedTools
from toolchain import bundled_cooked


def sha(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
    return h.hexdigest()


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('source',type=Path);p.add_argument('output',type=Path);p.add_argument('report',type=Path)
    args=p.parse_args()
    rows=list(csv.DictReader((ROOT/'docs/v16/groups.csv').open()))
    names={x['asset'] for x in rows if x['exports'] and int(x['exports'])>1}
    for kind in ('packed','color'):
        subset=[x for x in rows if x['decision']==('changed' if kind=='color' else 'unchanged') and x['semantic']==kind and x['width'] and int(x['width'])<=256 and int(x['height'])<=256]
        names.update(x['asset'] for x in sorted(subset,key=lambda x:-int(x['before_bytes']))[:2])
    before=sha(args.source);now=time.monotonic()
    r=optimize_archive(args.source,args.output,adapter=Repak(),cooked_tools=CookedTools(bundled_cooked(),'4.21'),
                       profile='maximum',max_size=64,asset_filter=names.__contains__,workers=4,
                       allow_cooked_bc1=True,adaptive=True,advanced=True)
    r.update(selected=len(names),source_sha256=before,source_preserved=sha(args.source)==before,
             elapsed_seconds=round(time.monotonic()-now,3))
    assert r['source_preserved'] and (r['verified'] or not r['changed'])
    args.report.write_text(json.dumps(r,separators=(',',':')))
    print(len(names),len(r['changed']),r['potential_gpu_payload_saved_bytes'],r['elapsed_seconds'])
if __name__=='__main__':main()
