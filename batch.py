"""Game-folder orchestration shared by CLI and desktop app."""
import sys
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
from dds import parse
from neurovram import choose,write_new,PROFILES
from pak import Repak,optimize_archive,LIMIT,digest,fingerprint,worker_count,pak_protection_reason
from ue5 import probe_utoc

def discover(root):
    root=Path(root).resolve()
    if not root.is_dir():raise ValueError('Choose an existing game directory')
    paths=[]
    for path in sorted(root.rglob('*')):
        if path.is_symlink() or not path.is_file():continue
        ext=path.suffix.lower()
        if ext in {'.pak','.dds','.utoc','.ucas','.uasset','.ubulk','.uexp','.uptnl'}:
            if not path.resolve().is_relative_to(root):continue
            paths.append(path)
    return paths

def non_game_pak(path):
    """Known bundled browser and crash reporter archives are not game assets."""
    parts=tuple(p.casefold() for p in Path(path).parts)
    if 'cef3' in parts and 'thirdparty' in parts:
        return 'CEF browser resource archive (not an Unreal game PAK)'
    if 'crashreportclient' in parts and 'programs' in parts:
        return 'CrashReportClient archive (not game content)'
    return None


def run_game(source,output=None,*,profile='balanced',max_size=2048,allow_bc1=False,allow_cooked_bc1=False,adaptive=False,advanced=False,
             repak=None,adapter=None,notify=None,cancel=None,cooked_tool=None,ue_version=None,cooked_tools=None,retoc=None,asset_filter=None,iostore_adapter=None,workers=0,target_saved_bytes=0,archive_key=None,usmap=None,oodle=None):
    from toolchain import bundled_cooked,resolve_binary
    cooked_tool=cooked_tool or (bundled_cooked() if ue_version and not cooked_tools else None)
    repak=resolve_binary('repak',repak)
    if asset_filter and not retoc and not iostore_adapter:retoc=resolve_binary('retoc')
    if cooked_tool and cooked_tools is None:
        from cooked import CookedTools
        cooked_tools=CookedTools(cooked_tool,ue_version or '')
    if retoc or iostore_adapter:
        if not cooked_tools or not ue_version or not asset_filter:raise ValueError('IoStore requires cooked tool, exact UE version and an asset filter')
    if not isinstance(target_saved_bytes,int) or target_saved_bytes<0:raise ValueError('invalid target savings')
    workers=worker_count(workers)
    root=Path(source).resolve()
    from diskcache import forbid_source,stats as disk_stats
    forbid_source(root)
    initial_cache=disk_stats()
    if profile not in PROFILES or max_size<1:raise ValueError('Invalid optimization profile')
    if output is not None:
        out=Path(output).expanduser().resolve()
        if out==root or out.is_relative_to(root) or root.is_relative_to(out):
            raise ValueError('Output must be separate from the game directory')
    else:out=None
    def event(**kwargs):
        if notify:notify(kwargs)
    def stopped():
        return bool(cancel and cancel())
    from cue_reader import select_usmap,select_oodle
    mapping=select_usmap(root,usmap);codec=select_oodle(oodle)
    assets=discover(root)
    jobs=[p for p in assets if p.suffix.lower() in ({'.pak','.dds','.uasset'} if cooked_tools else {'.pak','.dds'})]
    iostore_dirs=sorted({p.parent for p in assets if p.suffix.lower()=='.utoc'}) if (retoc or iostore_adapter) else []
    # Treat each IoStore directory as one composite job, not one package per TOC.
    if iostore_dirs:
        jobs=[p for p in jobs if not (p.suffix.lower()=='.pak' and p.parent in iostore_dirs and p.with_suffix('.utoc').exists())]
    ignored=[];unsupported=[];eligible=[];read_only={}
    for path in jobs:
        if path.suffix.lower()=='.pak':
            label=path.relative_to(root).as_posix()
            reason=non_game_pak(label)
            if reason:
                ignored.append({'file':label,'reason':reason});continue
            try:reason=pak_protection_reason(path)
            except OSError:reason=None # let the ordinary reader report the error
            if reason:
                if reason.startswith('signed PAK') and archive_key is not None:
                    read_only[path]=reason
                else:
                    unsupported.append({'file':label,'reason':reason});continue
        eligible.append(path)
    jobs=eligible
    jobs.extend(iostore_dirs)
    counts={ext:sum(p.suffix.lower()==ext for p in assets) for ext in {'.pak','.dds','.utoc','.ucas','.uasset','.ubulk','.uexp','.uptnl'}}
    report={'source':str(root),'output':None,'profile':profile,'max_size':max_size,
            'dry_run':out is None,'workers':workers,'counts':counts,'packages':[],'loose':[],
            'read_only':[],'read_only_candidate_bytes':0,'usmap_selected':bool(mapping),'oodle_selected':bool(codec),'iostore':[],'iostore_jobs':[],'cooked':[],'failed':[],'ignored':ignored,'unsupported':unsupported,'changed':0,'payload_saved_bytes':0,'patches':0,
            'cooked_in_pak':0,'cancelled':False}
    if out:
        out.mkdir(parents=True,exist_ok=True)
        session=Path(tempfile.mkdtemp(prefix='NeuroVRAM-',dir=out))
        report['output']=str(session)
    else:session=None
    event(type='inventory',counts=counts,total=len(jobs),pak_candidates=sum(p.suffix.lower()=='.pak' for p in jobs))
    if ignored:event(type='detail',message=f'{len(ignored)} browser/crash reporter PAK archives excluded (not game textures).')
    for reason in sorted({row['reason'] for row in unsupported}):
        count=sum(row['reason']==reason for row in unsupported)
        event(type='detail',message=f'{count} PAK: {reason}')
    if (unsupported or read_only) and not counts['.utoc']:
        event(type='detail',message='No IoStore TOC detected. An AES key does not replace a valid archive signature or missing TOC.')
    for toc in (p for p in assets if p.suffix.lower()=='.utoc'):
        if stopped():break
        try: row=probe_utoc(toc)
        except (ValueError,OSError) as e:row={'header_error':str(e)}
        row['file']=str(toc.relative_to(root));report['iostore'].append(row)
    if counts['.utoc'] and not iostore_dirs:
        event(type='detail',message='IoStore detected; enable the experimental adapter in settings.')
    if counts['.uasset'] and not cooked_tools:
        event(type='detail',message='Cooked assets detected; configure UE4-DDS-Tools to enable legacy texture support.')
    backend=adapter or (Repak(repak,archive_key=archive_key,oodle=codec) if shutil.which(repak) else None)
    for i,path in enumerate(jobs):
        if stopped():break
        rel=path.relative_to(root);label=str(rel)
        event(type='progress',current=i,total=len(jobs),message='Processing '+label)
        try:
            if path in iostore_dirs:
                from iostore import Retoc,optimize_iostore
                dest=session/'iostore-patches'/rel/'NeuroVRAM-patch' if session else None
                row=optimize_iostore(path,dest,retoc=iostore_adapter or Retoc(retoc,archive_key=archive_key,oodle=codec),cooked_tools=cooked_tools,
                    version=ue_version,asset_filter=asset_filter,profile=profile,max_size=max_size,
                    progress=lambda msg:event(type='detail',message=msg),cancel=stopped,workers=workers,adaptive=adaptive,advanced=advanced,allow_cooked_bc1=allow_cooked_bc1)
                report['iostore_jobs'].append(row)
                report['changed']+=len(row['changed'])
                report['payload_saved_bytes']+=row['payload_saved_bytes']
                report['patches']+=int(row['verified'])
            elif path.suffix.lower()=='.pak':
                from cue_reader import fallback,pak_layout
                layout=pak_layout(path)
                readonly=path in read_only or layout=='wukong'
                selected=backend
                def analyze(reader,read_only):
                    dest=session/'patches'/rel.parent/(rel.stem+'_NeuroVRAM_P.pak') if session and not read_only else None
                    parser=cooked_tools
                    if layout=='wukong' and not parser and not callable(getattr(reader,'texture_dds',None)):
                        # Wukong-specific profile is only for read-only PAKs;
                        # try the existing UE5.0 cooked parser, never publish.
                        from cooked import CookedTools
                        from toolchain import bundled_cooked
                        if bundled_cooked():parser=CookedTools(bundled_cooked(),'5.0')
                    return optimize_archive(path,dest,adapter=reader,profile=profile,max_size=max_size,allow_bc1=allow_bc1,allow_cooked_bc1=allow_cooked_bc1,adaptive=adaptive,advanced=advanced,
                        progress=lambda message:event(type='detail',message=message),cancel=stopped,cooked_tools=parser,workers=workers,target_saved_bytes=target_saved_bytes,analysis_only=read_only)
                try:
                    if layout=='wukong':raise ValueError('Wukong-specific footer')
                    if selected is None:raise ValueError('repak not found')
                    row=analyze(selected,readonly)
                    if readonly and any(x.get('extraction_failed') for x in row['skipped']):
                        if fallback(path,archive_key,usmap=mapping,oodle=codec,ue_version=ue_version):
                            raise RuntimeError('repak extraction failed; retrying alternate reader')
                except InterruptedError:raise
                except (ValueError,OSError,RuntimeError,subprocess.SubprocessError):
                    selected=fallback(path,archive_key,usmap=mapping,oodle=codec,ue_version=ue_version)
                    if selected is None:
                        if layout=='wukong':
                            raise ValueError('Wukong-style PAK footer detected; CUE4Parse reader not bundled in this build') from None
                        raise
                    readonly=True
                    event(type='detail',message=label+': CUE4Parse fallback (read-only)')
                    row=analyze(selected,True)
                    if mapping:
                        # Bounded semantic probe, not speculative serializer input.
                        candidates=[n for n in selected.entries(path,'../../../') if n.lower().endswith('.uasset') and '/t_' in n.lower()][:8]
                        row['cue_export_types']=[]
                        for name in candidates:
                            if stopped():raise InterruptedError('cancelled')
                            try:meta={'types':selected.types(path,name)}
                            except (ValueError,OSError,RuntimeError):meta={'error':'CUE4Parse metadata unavailable'}
                            row['cue_export_types'].append(dict(file=name,**meta))
                if readonly:
                    row['reason']=read_only.get(path,'CUE4Parse alternative reader; no compatible writer verified')
                    report['read_only'].append(row)
                    report['read_only_candidate_bytes']+=row['potential_gpu_payload_saved_bytes']
                    for reason,count in sorted(row.get('skip_reasons',{}).items(),key=lambda item:-item[1])[:8]:
                        event(type='detail',message=f'{count} skipped: {reason}')
                    event(type='detail',message=f"{label}: read-only; {row['entries']} entries, {row['cooked_entries']} cooked files, {len(row['changed'])} candidates; no patch")
                else:
                    report['packages'].append(row)
                    report['cooked_in_pak']+=row['cooked_entries']
                    report['changed']+=len(row['changed'])
                    report['payload_saved_bytes']+=row['potential_gpu_payload_saved_bytes']
                    report['patches']+=int(row['verified'])
                    event(type='detail',message=f"{label}: {row['dds_entries']} DDS, {row['cooked_entries']} cooked, {len(row['changed'])} changed")
            elif path.suffix.lower()=='.uasset':
                from cooked import process_asset,COMPANIONS
                members={}
                for ext in COMPANIONS:
                    member=path if ext=='.uasset' else path.with_suffix(ext)
                    if member.exists():
                        if member.is_symlink() or not member.is_file() or member.stat().st_size>LIMIT:
                            raise ValueError('unsafe sidecar')
                        members[ext]=member
                stamps={ext:fingerprint(member) for ext,member in members.items()}
                originals={ext:member.read_bytes() for ext,member in members.items()}
                replacement,row=process_asset(label,originals,cooked_tools,profile=profile,max_size=max_size,cancel=stopped,allow_cooked_bc1=allow_cooked_bc1,adaptive=adaptive,advanced=advanced)
                if any(fingerprint(member)!=stamps[ext] for ext,member in members.items()):
                    raise ValueError('source cooked asset changed')
                if replacement:
                    if session:
                        # Publish complete group as a unique directory; no partial sidecar set.
                        dest=session/'loose-cooked'/rel.parent/rel.stem
                        dest.parent.mkdir(parents=True,exist_ok=True)
                        with tempfile.TemporaryDirectory(prefix='.group-',dir=dest.parent) as work:
                            stage=Path(work)/'asset';stage.mkdir()
                            for ext,data in replacement.items():(stage/members[ext].name).write_bytes(data)
                            if dest.exists():raise ValueError('cooked output collision')
                            stage.rename(dest)
                        row['output']=str(dest)
                    report['changed']+=1;report['payload_saved_bytes']+=row['saved_bytes']
                report['cooked'].append(row)
            else:
                old=fingerprint(path)
                if path.stat().st_size>LIMIT:raise ValueError('DDS exceeds safety limit')
                raw=path.read_bytes();new,row=choose(raw,label,max_size,profile,allow_bc1,adaptive=adaptive,advanced=advanced)
                if stopped():raise InterruptedError('cancelled')
                if fingerprint(path)!=old:raise ValueError('DDS changed during analysis')
                row.update(file=label,source_sha256=digest(raw),output_sha256=digest(new))
                if new!=raw:
                    if session:
                        dest=session/'loose-dds'/rel
                        write_new(dest,new,session)
                    report['changed']+=1;report['payload_saved_bytes']+=row['saved_bytes']
                report['loose'].append(row)
        except InterruptedError:break
        except (ValueError,OSError,RuntimeError,NotImplementedError,subprocess.SubprocessError) as exc:
            report['failed'].append({'file':label,'reason':str(exc)})
            event(type='detail',message='Skipped '+label+': '+str(exc))
        event(type='progress',current=i+1,total=len(jobs),message=label)
        event(type='stats',changed=report['changed'],saved=report['payload_saved_bytes'],patches=report['patches'],failed=len(report['failed']))
    report['cancelled']=stopped()
    report['disk_cache']={k:v-initial_cache[k] for k,v in disk_stats().items()}
    if session:
        write_new(session/'report.json',(json.dumps(report,indent=2)+'\n').encode(),session)
    return report

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('source');p.add_argument('--output')
    p.add_argument('--profile',choices=PROFILES,default='balanced')
    p.add_argument('--max-size',type=int,default=2048);p.add_argument('--allow-bc1',action='store_true')
    p.add_argument('--workers',type=int,default=0,help='0 auto; 1–8 parallel PAK texture jobs')
    p.add_argument('--repak')
    p.add_argument('--usmap',help='explicit local .usmap mapping; otherwise auto-select one')
    p.add_argument('--oodle',help='authorized Linux x86-64 Oodle shared library')
    p.add_argument('--adaptive',action='store_true',help='experimental semantic mip and binary-alpha optimization')
    p.add_argument('--target-saved-mib',type=int,default=0,help='per-PAK estimated payload savings target; 0=all')
    p.add_argument('--advanced',action='store_true',help='constant collapse and intermediate resize (requires --adaptive; experimental UE5.0 too)')
    p.add_argument('--allow-cooked-bc1',action='store_true',help='experimental opaque legacy cooked color BC3/BC7 to BC1')
    p.add_argument('--cooked-tool',help='UE4-DDS-Tools src/main.py')
    p.add_argument('--ue-version',help='exact Unreal version for cooked texture parser')
    p.add_argument('--retoc',help='trusted retoc executable; enables experimental IoStore processing')
    p.add_argument('--asset-filter',help='specific case-sensitive texture path/name filter for IoStore')
    keys=p.add_mutually_exclusive_group()
    keys.add_argument('--ask-aes',action='store_true',help='read AES-256 from terminal without echo')
    keys.add_argument('--crypto-json',help='explicit Unreal Crypto.json primary key')
    a=p.parse_args()
    try:
        from archive_key import ArchiveKey
        import getpass
        if a.ask_aes and not sys.stdin.isatty():raise ValueError('Interactive terminal required')
        key=ArchiveKey(getpass.getpass('AES-256: ')) if a.ask_aes else ArchiveKey.project(a.crypto_json) if a.crypto_json else None
        report=run_game(a.source,a.output,archive_key=key,usmap=a.usmap,oodle=a.oodle,profile=a.profile,max_size=a.max_size,allow_bc1=a.allow_bc1,allow_cooked_bc1=a.allow_cooked_bc1,adaptive=a.adaptive,advanced=a.advanced,repak=a.repak,cooked_tool=a.cooked_tool,ue_version=a.ue_version,retoc=a.retoc,asset_filter=a.asset_filter,workers=a.workers,target_saved_bytes=a.target_saved_mib*1024**2)
    except (OSError,ValueError) as exc:p.exit(1,str(exc)+'\n')
    print(json.dumps(report,indent=2))
    return 2 if report['failed'] or report['unsupported'] else 0
if __name__=='__main__':raise SystemExit(main())
