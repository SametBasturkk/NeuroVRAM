"""Strict single-surface BC DDS parser and writer."""
from dataclasses import dataclass
import struct

LEGACY = {b'DXT1':71,b'DXT3':74,b'DXT5':77,b'ATI1':80,b'BC4U':80,
          b'ATI2':83,b'BC5U':83,b'BC4S':81,b'BC5S':84}
BLOCK = {71:8,72:8,74:16,75:16,77:16,78:16,80:8,81:8,
         83:16,84:16,95:16,96:16,98:16,99:16}
NAMES = {71:'BC1',72:'BC1_SRGB',74:'BC2',75:'BC2_SRGB',77:'BC3',
         78:'BC3_SRGB',80:'BC4',81:'BC4_SNORM',83:'BC5',84:'BC5_SNORM',
         95:'BC6H',96:'BC6H_SFLOAT',98:'BC7',99:'BC7_SRGB'}
COLOR = {71,72,74,75,77,78,98,99}
SRGB = {72,75,78,99}
MAX_DIM = 8192

def u32(data, offset):
    return struct.unpack_from('<I',data,offset)[0]

def size(w,h,fmt):
    return ((w+3)//4)*((h+3)//4)*BLOCK[fmt]

@dataclass(frozen=True)
class DDS:
    header: bytes
    width: int
    height: int
    fmt: int
    levels: tuple
    dx10: bool
    alpha_mode: int

    @property
    def payload_bytes(self):
        return sum(map(len,self.levels))

    def dimensions(self,i):
        return max(1,self.width>>i),max(1,self.height>>i)

    def build(self, drop=0, fmt=None, levels=None):
        if not 0<=drop<len(self.levels):
            raise ValueError('invalid mip offset')
        fmt=self.fmt if fmt is None else fmt
        levels=self.levels[drop:] if levels is None else tuple(levels)
        w,h=self.dimensions(drop)
        if not levels or len(levels)>max(w,h).bit_length():
            raise ValueError('invalid output mip count')
        if any(len(b)!=size(max(1,w>>i),max(1,h>>i),fmt)
               for i,b in enumerate(levels)):
            raise ValueError('invalid output mip sizes')
        header=bytearray(self.header)
        struct.pack_into('<II',header,12,h,w)
        struct.pack_into('<I',header,20,len(levels[0]))
        struct.pack_into('<I',header,28,len(levels) if len(levels)>1 else 0)
        flags=(u32(header,8)|0x81007)&~(0x8|0x800000|0x20000)
        caps=(u32(header,108)|0x1000)&~(0x8|0x400000)
        if len(levels)>1:
            flags|=0x20000
            caps|=0x400008
        struct.pack_into('<I',header,8,flags)
        struct.pack_into('<I',header,108,caps)
        if fmt!=self.fmt:
            if fmt not in (71,72) or self.fmt not in COLOR:
                raise ValueError('unsupported format conversion')
            if self.dx10:
                struct.pack_into('<I',header,128,fmt)
            elif fmt==71:
                header[84:88]=b'DXT1'
            else:
                raise ValueError('cannot change legacy color space')
        return bytes(header)+b''.join(levels)

def parse(data):
    if len(data)<128 or data[:4]!=b'DDS ' or u32(data,4)!=124:
        raise ValueError('invalid DDS header')
    h,w,_,depth,mips=struct.unpack_from('<5I',data,12)
    if not (1<=w<=MAX_DIM and 1<=h<=MAX_DIM) or depth>1 or u32(data,112) or u32(data,8)&0x800000:
        raise ValueError('unsupported resource or dimensions')
    if u32(data,76)!=32 or not u32(data,80)&4:
        raise ValueError('only block-compressed DDS is supported')
    fourcc=data[84:88]
    dx10=fourcc==b'DX10'
    start=148 if dx10 else 128
    alpha=0
    if dx10:
        if len(data)<start: raise ValueError('truncated DX10 header')
        fmt,dim,misc,array,alpha=struct.unpack_from('<5I',data,128)
        if dim!=3 or misc or array!=1 or alpha>4:
            raise ValueError('unsupported DX10 resource')
    else:
        fmt=LEGACY.get(fourcc)
    if fmt not in BLOCK: raise ValueError('unsupported BC format')
    mips=max(1,mips)
    if mips>max(w,h).bit_length(): raise ValueError('invalid mip count')
    sizes=[size(max(1,w>>i),max(1,h>>i),fmt) for i in range(mips)]
    if len(data)!=start+sum(sizes): raise ValueError('unexpected payload size')
    levels=[]
    pos=start
    for n in sizes:
        levels.append(data[pos:pos+n]);pos+=n
    return DDS(data[:start],w,h,fmt,tuple(levels),dx10,alpha)
