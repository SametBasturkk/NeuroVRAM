"""Validate the 1,074 What Never Was group decisions against v0.15."""
import argparse
import csv
import json
from pathlib import Path
from coverage_report import compare, read_run

REFERENCE=Path(__file__).resolve().parents[1]/'docs/v15'


def check(folder,output):
    summary,rows=read_run(folder)
    run=summary['profiles']['maximum']
    with (REFERENCE/'groups.csv').open(newline='') as stream:
        baseline={r['asset']:r for r in csv.DictReader(stream)}
    if rows.keys()!=baseline.keys() or len(rows)!=1074:
        raise ValueError('different game or asset filter')
    textures=[r for r in rows.values() if 'before_bytes' in r]
    if len(textures)!=289 or sum(r['before_bytes'] for r in textures)!=125857652:
        raise ValueError('texture denominator changed')
    gains=losses=added=removed=0
    for r in textures:
        prev=int(baseline[r['file']]['saved_bytes'])
        saving=r['before_bytes']-r['after_bytes']
        if saving!=r['saved_bytes'] or saving<0:raise ValueError('payload mismatch')
        if len(r['mip_analysis'])!=r['mip_count'] or sum(m['bytes'] for m in r['mip_analysis'])!=r['before_bytes']:
            raise ValueError('incomplete mip audit')
        if saving:
            m=r['metrics']
            if not (r['roundtrip_verified'] and m['ssim']>=.85 and m['psnr_db']>=27 and m['alpha_max_error']==0):
                raise ValueError('quality or round-trip regression')
        gains+=saving>prev
        losses+=saving<prev
        added+=prev==0 and saving>0
        removed+=prev>0 and saving==0
    if sum(r['saved_bytes'] for r in textures)!=run['saved_bytes']:
        raise ValueError('summary mismatch')
    if sum(len(r.get('inventory',[])) for r in rows.values())!=108:
        raise ValueError('missing multi-export inventory')
    compare(REFERENCE,folder,output)
    (output/'current.json').write_text(json.dumps(summary,indent=2)+'\n')
    print(dict(improved=gains,reduced=losses,newly_changed=added,no_longer_changed=removed))
    print({k:v for k,v in run.items() if not isinstance(v,dict)})


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder',type=Path)
    parser.add_argument('output',type=Path)
    args=parser.parse_args()
    check(args.folder,args.output)
