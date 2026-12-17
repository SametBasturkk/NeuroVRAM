"""Benchmark real, user-supplied legacy cooked PAKs without altering originals."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import statistics
import sys
import time
import os
import threading

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cooked import CookedTools
from neurovram import PROFILES, cache_stats
from pak import Repak, optimize_archive, worker_count
from toolchain import bundled_cooked


def sha256(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


class PeakRSS:
    """Sample process+descendant RSS; shared pages may be counted twice."""
    def __init__(self):
        self.peak=0;self.stop=threading.Event()
    def sample(self):
        todo=[os.getpid()];seen=set();total=0
        while todo:
            pid=todo.pop()
            if pid in seen:continue
            seen.add(pid)
            try:
                status=Path(f'/proc/{pid}/status').read_text()
                total+=int(next(line.split()[1] for line in status.splitlines() if line.startswith('VmRSS:')))*1024
                for task in Path(f'/proc/{pid}/task').iterdir():
                    try:todo.extend(map(int,(task/'children').read_text().split()))
                    except (OSError,ValueError):pass
            except (OSError,ValueError,StopIteration):pass
        self.peak=max(self.peak,total)
    def __enter__(self):
        def run():
            while not self.stop.is_set():
                self.sample();self.stop.wait(.1)
        self.thread=threading.Thread(target=run,daemon=True);self.thread.start()
        return self
    def __exit__(self,*args):
        self.stop.set();self.thread.join();self.sample()


def summarize(report, elapsed):
    rows = report['changed'] + report['unchanged']
    before = sum(r['before_bytes'] for r in rows)
    after = sum(r['after_bytes'] for r in rows)
    changed = report['changed']
    unchanged = report['unchanged']
    skipped = report['skipped']
    remaining = Counter()
    for row in unchanged:remaining[row['format']]+=row['before_bytes']
    return {
        'entries': report['entries'], 'cooked_attempted': report['cooked_attempted'],
        'unchanged_reason_counts':dict(Counter(r.get('reason','unknown') for r in unchanged)),
        'skipped_reason_counts':dict(Counter(r.get('reason','unknown').split('\n')[0] for r in skipped)),
        'unchanged_payload_by_format':dict(remaining),
        'textures_measured': len(rows), 'textures_changed': len(changed), 'method_counts':dict(Counter(r.get('method','unknown') for r in changed)),
        'bc1_gate_counts': dict(Counter(r.get('bc1_gate','not_applicable') for r in rows)),
        'semantic_mip_count':sum(r.get('method')=='semantic-mip' for r in changed),
        'semantic_saved_bytes':sum(r['saved_bytes'] for r in changed if r.get('method')=='semantic-mip'),
        'converted_count': sum(r.get('format_preserved') is False for r in changed),
        'converted_saved_bytes': sum(r['saved_bytes'] for r in changed if r.get('format_preserved') is False),
        'cooked_verified': report['cooked_verified'], 'skipped': len(report['skipped']),
        'sidecar_fallback_attempts': sum(r.get('sidecar_fallbacks',0) for r in rows),
        'before_bytes': before, 'after_bytes': after, 'saved_bytes': before-after,
        'saved_percent': (100*(before-after)/before if before else None),
        'mean_ssim_changed': statistics.mean(r['metrics']['ssim'] for r in changed) if changed else None,
        'mean_psnr_db_changed': statistics.mean(r['metrics']['psnr_db'] for r in changed) if changed else None,
        'elapsed_seconds': round(elapsed, 3),
        'overlay_verified': report['verified'],
        'overlay_bytes': Path(report['output']).stat().st_size if report['output'] else 0,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('pak', type=Path)
    p.add_argument('output', type=Path)
    p.add_argument('--ue-version', required=True)
    p.add_argument('--repak')
    p.add_argument('--cooked-tool', default=bundled_cooked())
    p.add_argument('--max-size', type=int, default=512)
    p.add_argument('--workers',type=int,default=0,help='0 auto; 1–8 workers')
    p.add_argument('--profiles',nargs='+',choices=PROFILES,default=['quality','balanced','extreme'])
    p.add_argument('--allow-no-changes',action='store_true',help='accept a measured no-op when safety gates reject all candidates')
    p.add_argument('--adaptive',action='store_true')
    p.add_argument('--advanced',action='store_true')
    p.add_argument('--allow-cooked-bc1',action='store_true')
    p.add_argument('--bulk-only',action='store_true',help='only cooked assets with a .ubulk sidecar')
    p.add_argument('--asset-regex', default='.*', help='Explicit benchmark subset (all by default)')
    a = p.parse_args()
    if a.max_size < 1:
        p.error('max-size must be positive')
    pak = a.pak.resolve()
    if a.output.resolve().is_relative_to(pak.parent):
        p.error('output must be outside the source directory')
    a.output.mkdir(parents=True, exist_ok=False)
    original_hash = sha256(pak)
    adapter = Repak(a.repak)
    tools = CookedTools(a.cooked_tool, a.ue_version)
    mount, _ = adapter.info(pak)
    regex = re.compile(a.asset_regex, re.I)
    bulk={name[:-6].casefold() for name in adapter.entries(pak,mount) if name.lower().endswith(".ubulk")} if a.bulk_only else set()
    match = lambda name: regex.search(mount[9:] + name) and (not a.bulk_only or name.lower().endswith(".dds") or name[:-7].casefold() in bulk)
    result = {'source': pak.name, 'source_bytes': pak.stat().st_size,
              'sha256_before': original_hash, 'ue_version': a.ue_version,
              'max_size': a.max_size, 'asset_regex': a.asset_regex, 'workers':worker_count(a.workers),'bulk_only':a.bulk_only,
              'allow_cooked_bc1':a.allow_cooked_bc1,'adaptive':a.adaptive,'advanced':a.advanced,
              'gpu_device_present': Path('/dev/dri').exists(),
              'gpu_vram_measured': False, 'game_launch_tested': False, 'profiles': {}}
    for profile in dict.fromkeys(a.profiles):
        start = time.monotonic()
        cached=cache_stats()
        with PeakRSS() as rss:
            report = optimize_archive(pak, a.output / (profile+'_P.pak'), adapter=adapter,
                                      cooked_tools=tools, profile=profile, max_size=a.max_size,
                                      asset_filter=match,workers=a.workers,allow_cooked_bc1=a.allow_cooked_bc1,adaptive=a.adaptive,advanced=a.advanced)
        summary = summarize(report, time.monotonic()-start)
        summary['sampled_peak_process_tree_rss_bytes']=rss.peak
        end_cache=cache_stats()
        summary['cache_hits']=end_cache['hits']-cached['hits']
        for name in ('disk_hits','disk_misses','disk_writes','disk_errors'):
            summary[name]=end_cache.get(name,0)-cached.get(name,0)
        if sha256(pak) != original_hash:
            raise RuntimeError('Original PAK changed')
        result['profiles'][profile] = summary
        (a.output / (profile+'.json')).write_text(json.dumps(report, indent=2))
        print(profile, json.dumps(summary), flush=True)
    result['sha256_after'] = sha256(pak)
    (a.output/'summary.json').write_text(json.dumps(result, indent=2))
    print('BENCHMARK_RESULT '+json.dumps(result), flush=True)
    if not (a.allow_no_changes and all(v['textures_measured'] and not v['textures_changed'] for v in result['profiles'].values())) and not any(v['cooked_verified'] and v['overlay_verified'] for v in result['profiles'].values()):
        raise SystemExit('No verified cooked overlay produced; see reports')


if __name__ == '__main__':
    main()
