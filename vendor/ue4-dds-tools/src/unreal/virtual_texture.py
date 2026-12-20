"""Bounded read-only FVirtualTextureBuiltData metadata (Paksmith wire layout).

No chunk payloads, tile writes or page-table reconstruction are implemented.
See vendor/UPSTREAM.md for the pinned upstream reference and license.
"""
import struct


def probe(stream, end, ue5):
    """Read only the header/dispatch metadata within the export boundary."""
    start=stream.tell()
    if not start<=end or end-start>128*1024**2:raise ValueError('virtual export bounds')
    def take(n):
        if n<0 or n>end-stream.tell():raise ValueError('truncated virtual metadata')
        b=stream.read(n)
        if len(b)!=n:raise ValueError('truncated virtual metadata')
        return b
    def u32():return struct.unpack('<I',take(4))[0]
    def array(cap=1<<20):
        n=u32()
        if n>cap:raise ValueError('virtual array count')
        # No allocation based on the untrusted count.
        length=4*n
        if length>end-stream.tell():raise ValueError('virtual array bounds')
        stream.seek(length,1)
        return n
    def string():
        n=struct.unpack('<i',take(4))[0]
        if not 0<n<=128:raise ValueError('virtual layer name length')
        b=take(n)
        if b[-1:]!=b'\0':raise ValueError('virtual layer terminator')
        name=b[:-1].decode('ascii')
        if not name.startswith('PF_') or not name.replace('_','').isalnum():raise ValueError('virtual layer format')
        return name
    cooked,layers,bw,bh,tile,border=(u32() for _ in range(6))
    if cooked!=1 or not 1<=layers<=8 or not 1<=bw<=65536 or not 1<=bh<=65536 or not 1<=tile<=1024 or border>tile:raise ValueError('virtual header')
    if ue5:layer_offsets=array(8)
    mips,w,h=(u32() for _ in range(3))
    if not 1<=mips<=32 or not 1<=w<=131072 or not 1<=h<=131072:raise ValueError('virtual extents')
    if ue5:
        chunk_mips=array(64);base_mips=array(64);n=u32()
        if n>64:raise ValueError('virtual mip dispatch count')
        for _ in range(n):
            take(12)
            if array()!=array():raise ValueError('virtual address/offset mismatch')
    legacy=[array(),array(),array()]
    formats=[string() for _ in range(layers)]
    if ue5:take(16*layers)
    chunks=u32()
    if chunks>1<<20:raise ValueError('virtual chunk count')
    return dict(width=w,height=h,blocks=[bw,bh],tile_size=tile,tile_border=border,
                layers=formats,mips=mips,chunks=chunks,legacy_dispatch_counts=legacy,
                dispatch_metadata_bytes=stream.tell()-start,chunk_payload_verified=False)
