"""Shared cooked exports. Preserve atlas dimensions, identities and opaque exports."""
import json
import re
import subprocess
from pathlib import Path
from dds import parse
from quality import decode, measure
from pak import LIMIT, digest


def exact_candidate(blob,targets):
    """Same extents, format retarget only when all decoded RGBA values match."""
    from bc7 import candidate as bc7
    from coverage_opt import exact_bc1
    d=parse(blob,view=True)
    if d.fmt==87 and 'PF_BC7' in targets:
        result=bc7(d,d.payload_bytes)
    elif d.fmt==77 and 'PF_DXT1' in targets:
        result=exact_bc1(d,'verified.dds',d.payload_bytes)
    else:return None
    if result is None:return None
    new,score=result
    dst=parse(new,view=True)
    if (dst.width,dst.height,len(dst.levels))!=(d.width,d.height,len(d.levels)) or dst.payload_bytes>=d.payload_bytes:return None
    if any(decode(d,i).tobytes()!=decode(dst,i).tobytes() for i in range(len(d.levels))):return None
    return new,d.payload_bytes,dst.payload_bytes,measure(decode(d),decode(dst),exact_alpha=True)


def process_shared(name,files,tools,asset,export,edit,verify,exported,row,check,allow):
    """All changes are atomic at group granularity. Never infer atlas UVs."""
    row.update(reason='shared exports preserved',asset_type='legacy-cooked-shared',export_decisions=[])
    try:
        check()
        tools.validate(asset,asset.parent)
        row['unchanged_roundtrip']=True
        tools.run(asset,'export',export,inventory=True)
        manifest=json.loads((export/'neurovram-inventory.json').read_text())
        records={f"texture.{int(m['index'])}.dds":m for m in manifest if not m['empty']}
        if set(records)!={p.name for p in exported} or any(not re.fullmatch(r'texture\.\d+\.dds',p.name) for p in exported):
            raise ValueError('ambiguous shared export indices')
        before=after=0
        changes={}
        expected_dds={}
        for p in sorted(exported):
            check()
            m=records[p.name]
            blob=p.read_bytes()
            expected_dds[p.name]=digest(blob)
            decision=dict(export=p.name,texture_class=m['class'],format=m['format'],bulk=m.get('bulk',[]))
            try:d=parse(blob,view=True)
            except ValueError:
                row['export_decisions'].append(dict(decision,reason='unsupported DDS layout'));continue
            before+=d.payload_bytes;after+=d.payload_bytes
            if m['class'] in {'LightMapTexture2D','ShadowMapTexture2D'}:
                from lighting import atlas_preflight
                decision['atlas_preflight']=atlas_preflight(d) if max(d.width,d.height)<=2048 else {'reason':'atlas size cap'}
                decision['atlas_preflight']['uv_padding_verified']=False
            if not allow or m['class']!='Texture2D':
                row['export_decisions'].append(dict(decision,reason='protected atlas or retarget disabled'));continue
            trial=exact_candidate(blob,m['targets'])
            if trial is None:
                row['export_decisions'].append(dict(decision,reason='no exact format candidate'));continue
            new,b,a,score=trial
            changes[p.name]=new;after-=b-a
            row['export_decisions'].append(dict(decision,saved_bytes=b-a,metrics=score))
        if not changes:return None,row
        for p in exported:
            if p.name in changes:
                p.write_bytes(changes[p.name]);expected_dds[p.name]=digest(changes[p.name])
        tools.run(asset,'inject',edit,texture=sorted(exported)[0],shared=True)
        expected={'texture'+ext for ext in files}
        if {p.name for p in edit.iterdir()}!=expected or any(p.is_symlink() or not p.is_file() or p.stat().st_size>LIMIT for p in edit.iterdir()):
            raise ValueError('shared output sidecars changed')
        tools.validate(edit/'texture.uasset',edit);check()
        tools.export(edit/'texture.uasset',verify);check()
        if set(expected_dds)!={p.name for p in verify.glob('*.dds')} or any(digest((verify/n).read_bytes())!=h for n,h in expected_dds.items()):
            # Serializer may choose another DDS header representation. Verify
            # exact format, alpha/layout, extent and authored payload instead.
            from multi_dds import parse_resource
            if set(expected_dds)!={p.name for p in verify.glob('*.dds')}:raise ValueError('shared export count changed')
            for n in expected_dds:
                a=parse_resource((export/n).read_bytes());b=parse_resource((verify/n).read_bytes())
                if (a.fmt,a.width,a.height,a.alpha_mode,getattr(a,'layout',None),a.levels)!=(b.fmt,b.width,b.height,b.alpha_mode,getattr(b,'layout',None),b.levels):
                    raise ValueError('shared DDS mismatch')
        result={ext:(edit/('texture'+ext)).read_bytes() for ext in files}
        row.update(method='shared-exact',before_bytes=before,after_bytes=after,saved_bytes=before-after,
                   format='multi',output_format='multi',metrics={'ssim':1.,'psnr_db':99.,'alpha_max_error':0},
                   roundtrip_verified=True,source_hashes={ext:digest(b) for ext,b in files.items()},
                   output_hashes={ext:digest(b) for ext,b in result.items()},mip_drop=0)
        row.pop('reason',None)
        return result,row
    except InterruptedError:raise
    except (ValueError,OSError,RuntimeError,subprocess.SubprocessError,KeyError,TypeError) as exc:
        row['reason']='shared transaction rejected: '+str(exc)[:240]
        return None,row
