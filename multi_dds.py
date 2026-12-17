"""Strict DX10 2D arrays / complete cubemaps; no volume or virtual tile layouts.

DDS uses a complete mip chain per array slice/face. Optimizations remove the
same number of mips from every surface, preserve face order and format, and
require exact decoded pixels after bilinear reconstruction. No cube seam
resampling, channel inference, or arbitrary texture format retargeting.
"""
from dataclasses import dataclass
import struct
from dds import parse, u32, size, NAMES, RAW, BLOCK, MAX_DIM

CUBE_FLAGS=0xfe00
MAX_SURFACES=256

@dataclass(frozen=True)
class Resource:
    header: bytes
    width: int
    height: int
    fmt: int
    alpha_mode: int
    cube: bool
    array_size: int
    surfaces: tuple

    @property
    def levels(self):
        return tuple(level for levels in self.surfaces for level in levels)

    @property
    def payload_bytes(self):
        return sum(map(len,self.levels))

    @property
    def layout(self):
        return (self.cube,self.array_size,len(self.surfaces),len(self.surfaces[0]))

    def single(self,index):
        header=bytearray(self.header)
        struct.pack_into('<I',header,112,0)
        if header[84:88]==b'DX10':
            struct.pack_into('<II',header,136,0,1)
        return parse(bytes(header)+b''.join(self.surfaces[index]),view=True)

    def drop(self,count):
        # Use strict single-surface builder to update dimensions and mip flags.
        single=self.single(0)
        header=bytearray(single.build(drop=count)[:len(self.header)])
        struct.pack_into('<I',header,112,u32(self.header,112))
        if header[84:88]==b'DX10':
            struct.pack_into('<II',header,136,4 if self.cube else 0,self.array_size)
        # Multi-surface DDS requires COMPLEX even with one mip.
        struct.pack_into('<I',header,108,u32(header,108)|8)
        return bytes(header)+b''.join(level for surface in self.surfaces for level in surface[count:])

def is_multi(data):
    if len(data)<128 or data[:4]!=b'DDS ':return False
    if u32(data,112)&CUBE_FLAGS:return True
    return len(data)>=148 and data[84:88]==b'DX10' and (u32(data,136)&4 or u32(data,140)>1)

def parse_resource(data):
    if not is_multi(data):return parse(data,view=True)
    if len(data)<128 or u32(data,4)!=124:raise ValueError('invalid multi DDS header')
    caps=u32(data,112)
    dx10=data[84:88]==b'DX10';start=148 if dx10 else 128
    if len(data)<start:raise ValueError('truncated multi DDS header')
    if dx10:
        fmt,dim,misc,array,alpha=struct.unpack_from('<5I',data,128)
        if dim!=3 or misc not in {0,4} or array<1 or alpha>4:raise ValueError('unsupported array resource')
        cube=misc==4
        if caps not in ({0,CUBE_FLAGS} if cube else {0}):raise ValueError('invalid cubemap flags')
    else:
        from dds import LEGACY
        if caps!=CUBE_FLAGS:raise ValueError('partial legacy cubemap unsupported')
        fmt=LEGACY.get(data[84:88]);cube=True;array=1;alpha=0
    h,w,_,depth,mips=struct.unpack_from('<5I',data,12)
    if not (1<=w<=MAX_DIM and 1<=h<=MAX_DIM) or depth>1 or (cube and w!=h):
        raise ValueError('unsupported multi DDS dimensions')
    if fmt not in BLOCK and fmt not in RAW:raise ValueError('unsupported multi DDS format')
    count=array*(6 if cube else 1);mips=max(1,mips)
    if not 2<=count<=MAX_SURFACES or mips>max(w,h).bit_length():raise ValueError('invalid multi DDS count')
    sizes=[size(max(1,w>>i),max(1,h>>i),fmt) for i in range(mips)]
    if len(data)!=start+count*sum(sizes):raise ValueError('unexpected multi DDS payload size')
    # Validate all remaining header invariants using the strict single parser.
    hdr=bytearray(data[:start]);struct.pack_into('<I',hdr,112,0)
    if dx10:struct.pack_into('<II',hdr,136,0,1)
    parse(bytes(hdr)+bytes(data[start:start+sum(sizes)]),view=True)
    payload=memoryview(data);pos=start;surfaces=[]
    for _ in range(count):
        levels=[]
        for n in sizes:
            levels.append(payload[pos:pos+n]);pos+=n
        surfaces.append(tuple(levels))
    return Resource(bytes(data[:start]),w,h,fmt,alpha,cube,array,tuple(surfaces))

def signature(d):
    return (d.width,d.height,d.fmt,d.alpha_mode,getattr(d,'layout',None))

def choose_multi(data,name,max_size,profile,*,adaptive,advanced,max_drop):
    from coverage_opt import policy
    from quality import decode
    from PIL import Image,ImageChops
    d=parse_resource(data)
    row=dict(format=NAMES[d.fmt],width=d.width,height=d.height,before_bytes=d.payload_bytes,
             after_bytes=d.payload_bytes,saved_bytes=0,resource_type='cubemap' if d.cube else 'array',
             surface_count=len(d.surfaces))
    if not (adaptive and advanced and profile=='maximum' and policy(name,d.fmt)) or d.alpha_mode in {2,4} or d.fmt in {81,84,95,96}:
        return data,dict(row,reason='multi-surface resource protected')
    row['mip_count']=len(d.surfaces[0])
    row['surface_checks']=0
    drops=[i for i in range(1,len(d.surfaces[0])) if max(d.width>>(i-1),d.height>>(i-1))>max_size and (max_drop is None or i<=max_drop)]
    for drop in reversed(drops):
        valid=True
        for index in range(len(d.surfaces)):
            row['surface_checks']+=1
            surface=d.single(index);candidate=decode(surface,drop)
            for i in range(drop):
                ref=decode(surface,i)
                up=candidate.resize(ref.size,Image.Resampling.BILINEAR)
                # getbbox on RGBA would ignore RGB where alpha matches.
                if any(channel.getbbox() for channel in ImageChops.difference(ref,up).split()):
                    valid=False;break
            if not valid:break
        if valid:
            out=d.drop(drop);updated=parse_resource(out)
            if updated.layout[:3]!=d.layout[:3]:raise ValueError('multi DDS layout changed')
            return out,dict(row,after_bytes=updated.payload_bytes,saved_bytes=d.payload_bytes-updated.payload_bytes,
                output_format=NAMES[d.fmt],output_width=updated.width,output_height=updated.height,
                method='multi-exact-mip',mip_drop=drop,metrics=dict(ssim=1.,psnr_db=99.,alpha_max_error=0))
    # One-level constant arrays or cube faces can retain the original first
    # block per surface. No cross-face filtering or reordering is involved.
    if (row['mip_count']==1 and max_drop is None and min(d.width,d.height)>=4
            and max(d.width,d.height)>max_size and d.fmt in BLOCK):
        blocks=[]
        for index in range(len(d.surfaces)):
            surface=d.single(index)
            row['surface_checks']+=1
            top=decode(surface)
            if any(lo!=hi for lo,hi in top.getextrema()):break
            block=bytes(surface.levels[0][:BLOCK[d.fmt]])
            tiny=surface.build(levels=(block,),dimensions=(4,4))
            if decode(parse(tiny)).getextrema()!=top.getextrema():break
            blocks.append(block)
        if len(blocks)==len(d.surfaces) and sum(map(len,blocks))<d.payload_bytes:
            header=bytearray(d.header)
            struct.pack_into('<III',header,12,4,4,BLOCK[d.fmt])
            out=bytes(header)+b''.join(blocks)
            updated=parse_resource(out)
            if updated.layout!=d.layout:raise ValueError('surface topology changed')
            return out,dict(row,after_bytes=updated.payload_bytes,
                saved_bytes=d.payload_bytes-updated.payload_bytes,output_format=NAMES[d.fmt],
                output_width=4,output_height=4,method='multi-constant',mip_drop=0,
                metrics=dict(ssim=1.,psnr_db=99.,alpha_max_error=0))
    return data,dict(row,reason='no common exact mip drop across every surface')
