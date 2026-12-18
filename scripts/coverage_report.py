"""Compare two local Maximum benchmark directories without redistributing payloads."""
import argparse
import csv
import json
from pathlib import Path


def read_run(folder):
    summary=json.loads((folder/'summary.json').read_text())
    report=json.loads((folder/'maximum.json').read_text())
    if not report['verified'] or summary['sha256_before']!=summary['sha256_after']:
        raise ValueError('unverified run or source mutation')
    rows={}
    for category in ('changed','unchanged','skipped'):
        for item in report[category]:
            name=item['file']
            if name in rows:raise ValueError('duplicate decision')
            if category=='changed' and not item.get('roundtrip_verified'):
                raise ValueError('unverified replacement')
            rows[name]=dict(item,decision=category)
    if len(rows)!=report['cooked_attempted']:raise ValueError('incomplete cooked inventory')
    return summary,rows


def write_csv(path,columns,rows):
    with path.open('x',newline='',encoding='utf-8') as f:
        writer=csv.writer(f)
        writer.writerow(columns.split())
        for row in rows:
            writer.writerow(["'"+v if isinstance(v,str) and v.lstrip().startswith(('=','+','-','@')) else v for v in row])


def compare(reference,current,out):
    if (reference/'groups.csv').exists():
        before=json.loads((reference/'current.json').read_text())
        if before['sha256_before']!=before['sha256_after'] or not before['profiles']['maximum']['overlay_verified']:
            raise ValueError('unverified reference')
        old={}
        with (reference/'groups.csv').open(newline='') as stream:
            for r in csv.DictReader(stream):
                if r['asset'] in old:raise ValueError('duplicate reference asset')
                old[r['asset']]=dict(decision=r['decision'],before_bytes=int(r['before_bytes']) if r['before_bytes'] else None,
                                     saved_bytes=int(r['saved_bytes']) if r['saved_bytes'] else None)
    else:
        before,old=read_run(reference)
    after,new=read_run(current)
    if old.keys()!=new.keys() or before['sha256_before']!=after['sha256_before']:
        raise ValueError('different groups or archives')
    decisions=[];mips=[];exports=[]
    for name,row in sorted(new.items()):
        prior=old[name]
        if prior.get('before_bytes')!=row.get('before_bytes'):
            raise ValueError('source payload mismatch')
        metrics=row.get('metrics',{})
        reason=row.get('method') or row.get('reason','').split('\n')[0]
        if row.get('asset_class'):
            reason='serializer found no exportable texture'
        if row.get('exports'):
            reason='preserved shared multi-export package'
        decision=[name,prior['decision'],row['decision'],reason,row.get('asset_class'),
                  row.get('format'),row.get('semantic'),row.get('width'),row.get('height'),
                  row.get('mip_count'),row.get('output_format',row.get('format')),
                  row.get('output_width',row.get('width')),row.get('output_height',row.get('height')),
                  row.get('before_bytes'),row.get('after_bytes'),prior.get('saved_bytes'),row.get('saved_bytes'),
                  metrics.get('ssim'),metrics.get('psnr_db'),metrics.get('alpha_max_error'),
                  row.get('roundtrip_verified'),row.get('exports')]
        decisions.append(decision)
        for i,m in enumerate(row.get('mip_analysis',[])):
            ranges=m.get('rgba',m.get('ranges')) or []
            mips.append([name,i,*m['size'],m['bytes'],m.get('alpha'),m.get('constants'),
                         *[f'{a}..{b}' for a,b in ranges],*['']*(4-len(ranges))])
        for item in row.get('inventory',[]):
            exports.append([name,*[item.get(k) for k in ('export','format','width','height','mips','surfaces','bytes','status')]])
    out.mkdir(parents=True,exist_ok=True)
    write_csv(out/'groups.csv','asset baseline decision method_or_reason class format semantic width height mips out_format out_width out_height before_bytes after_bytes baseline_saved saved_bytes ssim psnr_db alpha_max_error verified exports',decisions)
    write_csv(out/'mips.csv','asset mip width height bytes alpha constant_channels R G B A',mips)
    write_csv(out/'exports.csv','asset export format width height mips surfaces bytes status',exports)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for arg in ('reference','current','output'):p.add_argument(arg,type=Path)
    a=p.parse_args()
    compare(a.reference,a.current,a.output)
