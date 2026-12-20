"""Optional repak adapter for ordinary DDS files in Unreal PAKs.

Legacy cooked assets require optional UE4-DDS-Tools. IoStore is unsupported.
No original archive is written. Only changed DDS files enter the new overlay.
"""
import argparse
from collections import deque
from concurrent.futures import ThreadPoolExecutor
import threading
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import sys
import subprocess
import tempfile

LIMIT=128*1024*1024

def safe_entry(name):
    if (not name or name.startswith(('/', '-')) or '\\' in name or ':' in name
            or any(ord(c)<32 or ord(c)==127 for c in name)
            or any(part in ('','.','..') for part in name.split('/'))):
        raise ValueError(f'unsafe PAK entry: {name!r}')
    return PurePosixPath(name)

class Repak:
    def __init__(self, executable=None, timeout=300,*,archive_key=None,oodle=None):
        self.archive_key=archive_key
        self.oodle=oodle
        from toolchain import resolve_binary
        self.executable=resolve_binary('repak',executable)
        self.timeout=timeout

    def run(self,*args):
        # Redirect to files and limit their size, rather than accumulating an
        # unbounded untrusted archive entry in memory. Linux-only.
        cap=4*1024**3 if args[0]=='pack' else LIMIT
        # Apply resource limits in a separate Python process, not preexec_fn:
        # the desktop UI invokes this adapter from a worker thread.
        secret=self.archive_key.pipe() if self.archive_key is not None and args[0] not in {'pack','to-zen'} else None
        flags=['--aes-stdin'] if secret else []
        from archive_key import LIMITED_EXEC
        env=os.environ.copy()
        if self.oodle:env['NEUROVRAM_OODLE_LIBRARY']=str(self.oodle)
        with tempfile.TemporaryFile() as stdout, tempfile.TemporaryFile() as stderr:
            completed=subprocess.run([sys.executable,'-c',LIMITED_EXEC,str(cap),self.executable,*flags,*map(str,args)],input=secret,
                stdout=stdout,stderr=stderr,check=False,timeout=self.timeout,env=env)
            if completed.returncode!=0:
                if secret:raise RuntimeError('repak rejected archive or AES key')
                stderr.seek(0)
                raise RuntimeError(f'repak {args[0]} failed: {stderr.read(4096).decode(errors="replace")}')
            stdout.seek(0)
            data=stdout.read(LIMIT+1)
            if len(data)>LIMIT:raise ValueError('repak output exceeds safety limit')
            return data

    def info(self,pak):
        content=self.run('info',pak).decode('utf-8')
        fields={}
        for line in content.splitlines():
            k,sep,v=line.partition(': ')
            if sep:fields[k]=v
        if fields.get('encrypted index') not in (('false','true') if self.archive_key else ('false',)):
            raise ValueError('encrypted or unknown index status')
        version=fields.get('version','')
        # Version 9 has a 1-byte FrozenIndex flag before 160 compression bytes.
        # Older repak builds silently return zero entries for frozen indexes.
        if version=='V9':
            with Path(pak).open('rb') as stream:
                stream.seek(-205,os.SEEK_END)
                footer=stream.read(205)
            if footer[:8]==b'\xe1\x12\x6f\x5a\x09\x00\x00\x00' and footer[44]==1:
                raise ValueError('FrozenIndex PAK (V9) unsupported; no changes made')
        mount=fields.get('mount point','')
        if not mount.startswith('../../../') or not mount.endswith('/'):
            raise ValueError('unsupported mount point')
        suffix=mount[9:].rstrip('/')
        if suffix:safe_entry(suffix)
        if not re.fullmatch(r'V(?:[1-9]|10|11)(?:[AB])?',version):
            raise ValueError(f'unsupported or unknown PAK version: {version}')
        return mount,version

    def entries(self,pak,mount):
        names=self.run('list',pak,'--strip-prefix',mount).decode('utf-8').splitlines()
        seen=set()
        for name in names:
            safe_entry(name)
            if name.casefold() in seen:raise ValueError('duplicate or case-colliding path')
            seen.add(name.casefold())
        return names

    def get(self,pak,mount,name):
        safe_entry(name)
        return self.run('get',pak,name,'--strip-prefix',mount)

    def pack(self,directory,pak,mount,version):
        self.run('pack',directory,pak,'--mount-point',mount,'--version',version)

def digest(data):
    return hashlib.sha256(data).hexdigest()

def fingerprint(path):
    s=path.stat()
    return s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns

def memory_available():
    """Linux host headroom, capped by readable cgroup-v2 memory limits."""
    try:
        available=int(next(line.split()[1] for line in Path('/proc/meminfo').read_text().splitlines()
                           if line.startswith('MemAvailable:')))*1024
    except (OSError,ValueError,StopIteration,IndexError):
        available=3*1024**3
    try:
        group=next(line.split(':',2)[2] for line in Path('/proc/self/cgroup').read_text().splitlines() if line.startswith('0::'))
        root=Path('/sys/fs/cgroup')
        path=root/group.lstrip('/')
        if path.is_relative_to(root):
            for directory in (path,*path.parents):
                if not directory.is_relative_to(root):break
                try:
                    limit=(directory/'memory.max').read_text().strip()
                    if limit!='max':
                        current=int((directory/'memory.current').read_text())
                        available=min(available,max(0,int(limit)-current))
                except (OSError,ValueError):continue
    except (OSError,StopIteration,IndexError):pass
    return available

def is_bc250():
    if os.environ.get('NEUROVRAM_BC250')=='1':return True
    for dev in Path('/sys/class/drm').glob('card*/device'):
        try:
            if (dev/'vendor').read_text().strip()=='0x1002' and (dev/'device').read_text().strip()=='0x13fe':return True
        except OSError:pass
    return False

def worker_count(requested=0):
    """Respect both requested maximum and current CPU/RAM budget."""
    if not isinstance(requested,int) or not 0<=requested<=8:
        raise ValueError('workers must be 0 (auto) or 1–8')
    cpu=len(os.sched_getaffinity(0)) if hasattr(os,'sched_getaffinity') else (os.cpu_count() or 1)
    reserve=(2048 if is_bc250() else 512)*1024**2
    memory=max(1,(memory_available()-reserve)//(1536*1024**2))
    return min(requested or 4,cpu,memory)

def bounded_map(fn,jobs,workers,stop,*,weight=None):
    """Ordered results; reduce new work under pressure, at least one job."""
    if workers==1:
        for job in jobs:
            if stop.is_set():raise InterruptedError('cancelled')
            yield fn(job)
        return
    iterator=iter(jobs)
    with ThreadPoolExecutor(max_workers=workers,thread_name_prefix='neurovram') as pool:
        pending=deque()
        exhausted=False;next_job=None;queued_weight=0
        try:
            while pending or not exhausted:
                if stop.is_set():raise InterruptedError('cancelled')
                cap=worker_count(workers)
                # Known extraction sizes (IoStore) bound estimated in-flight
                # work as well as count. The reserve is independent of this
                # heuristic; a single asset may progress to avoid deadlock.
                reserve=(2048 if is_bc250() else 512)*1024**2
                budget=max(0,(memory_available()-reserve)//2) if weight else 0
                while not exhausted and len(pending)<cap:
                    if next_job is None:
                        try:
                            job=next(iterator);next_job=(job,max(0,int(weight(job))) if weight else 0)
                        except StopIteration:
                            exhausted=True;break
                    job,cost=next_job
                    if pending and weight and queued_weight+cost>budget:break
                    pending.append((pool.submit(fn,job),cost));queued_weight+=cost;next_job=None
                if pending:
                    future,cost=pending.popleft()
                    try:yield future.result()
                    finally:queued_weight-=cost
        finally:
            stop.set()
            for future,_ in pending:future.cancel()

def pak_protection_reason(source):
    """Detect signature or IoStore companion files (including Windows casing).
    The presence of a sidecar is not an authorization prompt."""
    source=Path(source)
    names={p.name.casefold() for p in source.parent.iterdir()}
    stem=source.stem.casefold()
    if stem+'.utoc' in names or stem+'.ucas' in names:
        return 'IoStore-associated PAK; use the IoStore container adapter'
    if stem+'.sig' in names or source.name.casefold()+'.sig' in names:
        return 'signed PAK (.sig sidecar); signature verification/repacking unsupported'
    return None


def optimize_archive(source,output=None,*,adapter=None,profile='balanced',max_size=2048,allow_bc1=False,allow_cooked_bc1=False,adaptive=False,advanced=False,progress=None,cancel=None,cooked_tools=None,asset_filter=None,workers=0,target_saved_bytes=0,analysis_only=False):
    from neurovram import choose
    source=Path(source)
    if source.is_symlink() or not source.is_file() or source.suffix.lower()!='.pak':
        raise ValueError('expected a regular .pak file')
    source=source.resolve()
    from diskcache import forbid_source
    forbid_source(source.parent)
    # Signed or potentially paired cooked package sets are not safe patch targets.
    reason=pak_protection_reason(source)
    if reason and (not analysis_only or not reason.startswith('signed PAK')):raise ValueError(reason)
    if output is not None:
        from cue_reader import pak_layout
        if pak_layout(source)=='wukong':raise ValueError('Wukong-style PAK writer is unverified')
    if analysis_only and output is not None:raise ValueError('read-only analysis cannot produce a patch')
    output=Path(output).absolute() if output else None
    if output:
        if output.suffix.lower()!='.pak' or output.exists() or output.is_symlink():
            raise ValueError('output must be a new .pak file')
        if output.resolve().is_relative_to(source.parent):
            raise ValueError('output must be outside the source PAK directory')
    if not isinstance(target_saved_bytes,int) or target_saved_bytes<0:raise ValueError('invalid target savings')
    workers=worker_count(min(workers or 2,2) if analysis_only else workers)
    stop=threading.Event()
    def stopped():return stop.is_set() or bool(cancel and cancel())
    def check_cancel():
        if stopped():raise InterruptedError('cancelled')
    check_cancel()
    before=fingerprint(source)
    adapter=adapter or Repak()
    mount,version=adapter.info(source)
    names=adapter.entries(source,mount)
    for name in names:safe_entry(name)
    report={'source':str(source),'mount':mount,'version':version,
            'entries':len(names),'workers':workers,'dds_entries':0,'cooked_entries':0,'cooked_attempted':0,'cooked_verified':0,
            'changed':[],'unchanged':[],'skipped':[],'potential_gpu_payload_saved_bytes':0,
            'output':None,'verified':False,'target_saved_bytes':target_saved_bytes,'analysis_only':analysis_only}
    with tempfile.TemporaryDirectory(prefix='neurovram-pak-') as tmp:
        staging=Path(tmp)/'staging';staging.mkdir()
        hashes={}
        groups={}
        jobs=[]
        by_name={name.casefold():name for name in names}
        from cooked import process_asset,COMPANIONS
        cue_analysis=analysis_only and callable(getattr(adapter,'texture_dds',None))
        for name in names:
            ext=PurePosixPath(name).suffix.lower()
            if ext in COMPANIONS:report['cooked_entries']+=1
            if ext!='.dds' and not ((cooked_tools or cue_analysis) and ext=='.uasset'):continue
            if asset_filter and not asset_filter(name):continue
            if ext=='.dds':
                report['dds_entries']+=1
                jobs.append((name,None))
            else:
                base=name[:-7]
                members={e:by_name[(base+e).casefold()] for e in COMPANIONS if (base+e).casefold() in by_name}
                report['cooked_attempted']+=1
                jobs.append((name,members))
        def evaluate(job):
            name,members=job
            check_cancel()
            if members is None:
                raw=adapter.get(source,mount,name)
                try:new,row=choose(raw,name,max_size,profile,allow_bc1,adaptive=adaptive,advanced=advanced)
                except (ValueError,OSError,NotImplementedError) as exc:
                    return 'skipped',{'file':name,'reason':str(exc)},{}
                row.update(file=name)
                if new==raw:return 'unchanged',row,{}
                row.update(source_sha256=digest(raw),output_sha256=digest(new))
                return 'changed',row,{name:new}
            if cue_analysis:
                # Native CUE parser can interpret custom cooked packages that
                # the legacy serializer cannot. Candidates are estimates only.
                raw=adapter.texture_dds(source,name)
                new,row=choose(raw,name,max_size,profile,allow_bc1 or allow_cooked_bc1,adaptive=adaptive,advanced=advanced)
                row.update(file=name,asset_type='cue4parse-texture',roundtrip_verified=False,
                           analysis_only=True)
                return ('unchanged' if new==raw else 'changed'),row,{}
            # Any extraction failure aborts the whole archive, as before.
            original={};aggregate=0
            for ext,member in members.items():
                data=adapter.get(source,mount,member);aggregate+=len(data)
                if aggregate>LIMIT:
                    return 'skipped',{'file':name,'reason':'aggregate cooked asset exceeds safety limit'},{}
                original[ext]=data
            try:
                replacement,row=process_asset(name,original,cooked_tools,profile=profile,max_size=max_size,cancel=stopped,allow_cooked_bc1=allow_cooked_bc1,adaptive=adaptive,advanced=advanced)
            except InterruptedError:raise
            except (ValueError,OSError,RuntimeError,NotImplementedError,subprocess.SubprocessError) as exc:
                return 'skipped',{'file':name,'reason':str(exc)},{}
            if replacement is None:return ('unchanged' if 'before_bytes' in row else 'skipped'),row,{}
            return 'changed',row,{members[ext]:data for ext,data in replacement.items()}
        if analysis_only:
            evaluate_entry=evaluate
            def evaluate(job):
                try:return evaluate_entry(job)
                except InterruptedError:raise
                except (ValueError,OSError,RuntimeError,NotImplementedError,subprocess.SubprocessError) as exc:
                    return 'skipped',{'file':job[0],'reason':str(exc),'extraction_failed':True},{}
        # Workers never publish files or mutate the report. The coordinator
        # preserves input order, validates and stages only completed groups.
        # PAK indexes do not expose decoded sizes through the list adapter.
        # Reserve extra working space for shared map lighting packages.
        def job_budget(job):
            if job[0].lower().endswith('_builtdata.uasset'):return 2*1024**3
            return (512 if job[1] else 256)*1024**2
        results=bounded_map(evaluate,jobs,workers,stop,weight=job_budget)
        try:
            for index,(state,row,replacement) in enumerate(results,1):
                if cancel and cancel():raise InterruptedError('cancelled')
                report[state].append(row)
                if progress:
                    reason=' '.join(str(row.get('reason','')).split())[-400:]
                    progress(f'[{index}/{len(jobs)}] {row["file"]}: {state}'+(f' — {reason}' if reason else ''))
                if state!='changed':continue
                report['cooked_verified']+=int(bool(row.get('roundtrip_verified')))
                report['potential_gpu_payload_saved_bytes']+=row['saved_bytes']
                groups[row['file']]=tuple(replacement)
                for name,data in replacement.items():
                    hashes[name]=digest(data)
                    if output:
                        dest=staging.joinpath(*safe_entry(name).parts)
                        dest.parent.mkdir(parents=True,exist_ok=True)
                        dest.write_bytes(data)
        finally:
            results.close()
        # Worker pool is fully joined; cancellation remains caller-owned.
        stop.clear()
        if target_saved_bytes:
            from budget import select
            all_rows=report['changed'];kept=select(all_rows,target_saved_bytes)
            keep={r['file'] for r in kept}
            report['available_saved_bytes']=report['potential_gpu_payload_saved_bytes']
            report['changed']=[r for r in all_rows if r['file'] in keep]
            for row in all_rows:
                if row['file'] in keep:continue
                for name in groups[row['file']]:
                    del hashes[name]
                    if output:staging.joinpath(*safe_entry(name).parts).unlink()
                deferred={k:v for k,v in row.items() if k not in {'output_format','output_width','output_height','metrics','method','output_sha256','output_hashes','roundtrip_verified','format_preserved','mip_drop'}}
                deferred.update(after_bytes=row['before_bytes'],saved_bytes=0,candidate_saved_bytes=row['saved_bytes'],reason='not selected by per-PAK savings budget')
                report['unchanged'].append(deferred)
            report['potential_gpu_payload_saved_bytes']=sum(r['saved_bytes'] for r in kept)
            report['cooked_verified']=sum(bool(r.get('roundtrip_verified')) for r in kept)
            report['target_met']=report['potential_gpu_payload_saved_bytes']>=target_saved_bytes
        from collections import Counter
        report['skip_reasons']=dict(Counter(' '.join(str(r.get('reason','unknown')).split())[-400:] for r in report['skipped']))
        if fingerprint(source)!=before:raise ValueError('source archive changed during inspection')
        if not output or not hashes:return report
        output.parent.mkdir(parents=True,exist_ok=True)
        # Put the temporary archive on the output filesystem so the final
        # hard link can publish it atomically without overwriting anything.
        with tempfile.TemporaryDirectory(prefix='.neurovram-',dir=output.parent) as work:
            candidate=Path(work)/'candidate.pak'
            check_cancel()
            if progress:progress('Building patch '+output.name)
            adapter.pack(staging,candidate,mount,version)
            if adapter.info(candidate)!=(mount,version):
                raise ValueError('output metadata mismatch')
            if set(adapter.entries(candidate,mount))!=set(hashes):
                raise ValueError('output entry list mismatch')
            for name,expected in hashes.items():
                check_cancel()
                if digest(adapter.get(candidate,mount,name))!=expected:
                    raise ValueError(f'output entry verification failed: {name}')
            if fingerprint(source)!=before:raise ValueError('source archive changed during build')
            check_cancel()
            os.link(candidate,output)
            report.update(output=str(output),verified=True)
    return report

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('source',type=Path)
    p.add_argument('--output-pak',type=Path,help='new overlay outside source PAK directory; default dry run')
    p.add_argument('--repak',default=None,help='path to trusted repak executable')
    from neurovram import PROFILES
    p.add_argument('--profile',choices=PROFILES,default='balanced')
    p.add_argument('--workers',type=int,default=0,help='parallel texture jobs: 0 auto, 1 serial, up to 8')
    p.add_argument('--max-size',type=int,default=2048)
    p.add_argument('--allow-bc1',action='store_true',help='only if all targeted DDS are verified color textures')
    p.add_argument('--adaptive',action='store_true',help='experimental semantic mip and binary-alpha optimization')
    p.add_argument('--target-saved-mib',type=int,default=0,help='select a low-distortion subset until estimated payload savings target; 0=all')
    p.add_argument('--advanced',action='store_true',help='constant and intermediate resize (requires --adaptive)')
    p.add_argument('--allow-cooked-bc1',action='store_true',help='experimental opaque legacy cooked color BC3/BC7 to BC1')
    p.add_argument('--cooked-tool',help='UE4-DDS-Tools src/main.py')
    p.add_argument('--ue-version',help='exact Unreal version for cooked texture parser')
    a=p.parse_args(argv)
    if a.max_size<1:p.error('max-size must be positive')
    try:
        from cooked import CookedTools
        from toolchain import bundled_cooked
        script=a.cooked_tool or (bundled_cooked() if a.ue_version else None)
        cooked=CookedTools(script,a.ue_version or '') if script else None
        result=optimize_archive(a.source,a.output_pak,adapter=Repak(a.repak),
            profile=a.profile,max_size=a.max_size,allow_bc1=a.allow_bc1,allow_cooked_bc1=a.allow_cooked_bc1,adaptive=a.adaptive,advanced=a.advanced,cooked_tools=cooked,workers=a.workers,target_saved_bytes=a.target_saved_mib*1024**2)
        print(json.dumps(result,indent=2))
        return 0
    except (ValueError,OSError,RuntimeError,subprocess.SubprocessError) as exc:
        p.exit(1,f'PAK optimization failed: {exc}\n')
if __name__=='__main__':raise SystemExit(main())
