"""Maximum Coverage audit and conservative fallback candidates."""
from pathlib import PurePosixPath
import re
from dds import RAW, NAMES, TYPED, parse
from quality import decode, alpha_kind
from coverage_opt import policy, candidates, exact_bc1, exact_raw

PROTECTED = {81, 84, 95, 96}


def semantic(name, fmt):
    if fmt in (2, 10, 95, 96):
        return 'HDR'
    if fmt in (49,61):return NAMES[fmt]
    if fmt in (81, 84):
        return 'signed'
    if re.search(r'(?i)(?:^|/)(?:ui|widgets|hud)/|font|logo', name):
        return 'UI'
    if re.search(r'(?i)lightmap|shadowmap|builtdata', name):
        return 'lighting'
    if re.search(r'(?i)opacity|alpha|transparen', name):
        return 'opacity'
    kind = policy(name, fmt)
    if kind == 'generic' and re.search(r'(?i)albedo|diffuse|colou?r|_d$', PurePosixPath(name).stem):
        return 'color'
    return kind or 'protected'


def audit(dds, name):
    info = dict(semantic=semantic(name, dds.fmt), alpha_mode=dds.alpha_mode,
                mip_count=len(dds.levels), mip_analysis=[])
    if dds.fmt in TYPED:
        import numpy as np
        for i,level in enumerate(dds.levels):
            dtype={2:'<f4',10:'<f2'}.get(dds.fmt,'u1')
            pixels=np.frombuffer(level,dtype=dtype).reshape(-1,TYPED[dds.fmt]//np.dtype(dtype).itemsize)
            limits=[[float(a),float(b)] for a,b in zip(pixels.min(0),pixels.max(0))] if np.isfinite(pixels).all() else None
            info['mip_analysis'].append(dict(size=dds.dimensions(i),bytes=len(level),ranges=limits))
        return info
    if dds.fmt in PROTECTED:
        return info
    for index, payload in enumerate(dds.levels):
        im = decode(dds, index)
        ranges = im.getextrema()
        info['mip_analysis'].append(dict(size=im.size, bytes=len(payload),
            rgba=ranges, alpha=alpha_kind(im),
            constants=''.join(c for c,(a,b) in zip('RGBA',ranges) if a==b)))
    return info


def refine(data, name, row, allow_bc1, target, max_drop, classic=False):
    """Try new candidates only after the original selector returned no change."""
    src = parse(data, view=True)
    if src.fmt in PROTECTED or src.alpha_mode in (2,4) or max_drop is not None:
        return data, row
    kind = policy(name, src.fmt)
    def accept(blob, metrics, method, drop):
        result = parse(blob, view=True)
        updated = dict(row, method=method, metrics=metrics, mip_drop=drop,
                       after_bytes=result.payload_bytes, output_format=NAMES[result.fmt],
                       saved_bytes=src.payload_bytes-result.payload_bytes,
                       output_width=result.width, output_height=result.height)
        updated.pop('reason', None)
        return blob, updated
    if kind is None:
        # Pixel-identical format change only. Never rescale protected resources.
        if allow_bc1 and semantic(name, src.fmt) in ('UI','lighting','opacity'):
            converter = exact_raw if src.fmt in RAW else exact_bc1
            result = converter(src, 'exact.dds', src.payload_bytes)
            if result:
                blob, score = result
                dst = parse(blob, view=True)
                if all(decode(src,i).tobytes()==decode(dst,i).tobytes() for i in range(len(src.levels))):
                    return accept(blob, score, 'exact-rgba', 0)
    if allow_bc1 and src.fmt in RAW and semantic(name,src.fmt) in ('UI','generic','color','opacity'):
        from bc7 import candidate
        exact=candidate(src,src.payload_bytes)
        if exact:return accept(*exact,'bc7-exact',0)
    if kind is None:
        return data, row
    if src.fmt in RAW and kind == 'generic' and max(src.width,src.height)>target:
        # Preserve format, compare all authored mips, including unknown BGRA8.
        for candidate,score,method,drop in candidates(src,decode(src),name,target,'maximum',src.payload_bytes,classic=classic):
            return accept(candidate, score, method, drop)
    return data,row


def constant_channels(src, name, data, row, target, max_drop):
    """Preserve typed samples bit for bit. No tone mapping or quantization."""
    import numpy as np
    from dds import TYPED
    stride = TYPED[src.fmt]
    if (max_drop is not None or max(src.width,src.height)<=target or
            not policy(name,71) or src.alpha_mode in (2,4)):
        return data,row
    first = bytes(src.levels[0][:stride])
    if src.fmt in {2,10} and not np.isfinite(np.frombuffer(first, '<f4' if src.fmt==2 else '<f2')).all():
        return data,row
    for payload in src.levels:
        pixels = np.frombuffer(payload, dtype='V'+str(stride))
        if not np.all(pixels == pixels[0]) or bytes(pixels[0]) != first:
            return data,row
    if src.payload_bytes<=stride:
        return data,row
    blob=src.build(levels=[first],dimensions=(1,1))
    return blob,dict(row,method='constant-exact',output_format=NAMES[src.fmt],
        output_width=1,output_height=1,mip_drop=0,after_bytes=stride,
        saved_bytes=src.payload_bytes-stride,
        metrics=dict(ssim=1.,psnr_db=99.,alpha_max_error=0,bit_exact=True))


def export_inventory(paths):
    """Report multi-export layout without pairing by guessed export order."""
    from multi_dds import parse_resource
    records=[]
    for path in sorted(paths):
        record={'export':path.name}
        try:
            if path.is_symlink() or not path.is_file() or path.stat().st_size>128*1024**2:
                raise ValueError('unsafe export')
            blob=path.read_bytes()
            # Some serializers omit DDSD_PITCH on tight R8 exports. Normalize
            # only a private inventory header. Never write the input or assume
            # the real row length without checking the entire mip chain.
            if len(blob)>=148 and blob[84:88]==b'DX10':
                import struct
                from dds import u32
                if u32(blob,128)==61 and not u32(blob,8)&8 and u32(blob,20)==u32(blob,16):
                    buf=bytearray(blob)
                    struct.pack_into('<I',buf,8,u32(buf,8)|8)
                    blob=bytes(buf)
                    record['status']='inventory only: missing pitch flag'
            resource=parse_resource(blob)
            record.update(format=NAMES[resource.fmt],width=resource.width,height=resource.height,
                          mips=getattr(resource,'layout',(0,0,0,len(resource.levels)))[3],
                          surfaces=len(getattr(resource,'surfaces',[None])),bytes=resource.payload_bytes)
        except (ValueError,OSError):
            record['status']='unsupported layout'
        records.append(record)
    return records
