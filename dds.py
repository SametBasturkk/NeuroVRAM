"""Strict single-surface BC and tightly packed DX10 RGBA8/BGRA8 DDS."""
from dataclasses import dataclass
import struct

LEGACY = {b'DXT1':71,b'DXT3':74,b'DXT5':77,b'ATI1':80,b'BC4U':80,
          b'ATI2':83,b'BC5U':83,b'BC4S':81,b'BC5S':84}
BLOCK = {71:8,72:8,74:16,75:16,77:16,78:16,80:8,81:8,
         83:16,84:16,95:16,96:16,98:16,99:16}
NAMES = {71:'BC1',72:'BC1_SRGB',74:'BC2',75:'BC2_SRGB',77:'BC3',
         78:'BC3_SRGB',80:'BC4',81:'BC4_SNORM',83:'BC5',84:'BC5_SNORM',
         95:'BC6H',96:'BC6H_SFLOAT',98:'BC7',99:'BC7_SRGB'}
TYPED = {61:1,49:2,10:8,2:16}
NAMES.update({61:"R8",49:"RG8",10:"RGBA16F",2:"RGBA32F"})
RAW = {28,29,87,91}
NAMES.update({28:'RGBA8',29:'RGBA8_SRGB',87:'BGRA8',91:'BGRA8_SRGB'})
COLOR = {71,72,74,75,77,78,98,99}|RAW
SRGB = {72,75,78,99,29,91}
MAX_DIM = 8192

def u32(data, offset):
    return struct.unpack_from('<I',data,offset)[0]

def size(w,h,fmt):
    if fmt in TYPED:return w*h*TYPED[fmt]
    if fmt in RAW:return w*h*4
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

    def build(self, drop=0, fmt=None, levels=None, *, dimensions=None):
        if not 0<=drop<len(self.levels):
            raise ValueError('invalid mip offset')
        fmt=self.fmt if fmt is None else fmt
        levels=self.levels[drop:] if levels is None else tuple(levels)
        w,h=self.dimensions(drop) if dimensions is None else dimensions
        if not (1<=w<=self.width and 1<=h<=self.height):raise ValueError("invalid output dimensions")
        if not levels or len(levels)>max(w,h).bit_length():
            raise ValueError('invalid output mip count')
        if any(len(b)!=size(max(1,w>>i),max(1,h>>i),fmt)
               for i,b in enumerate(levels)):
            raise ValueError('invalid output mip sizes')
        header=bytearray(self.header)
        struct.pack_into('<II',header,12,h,w)
        struct.pack_into('<I',header,20,w*TYPED.get(fmt,4) if fmt in RAW or fmt in TYPED else len(levels[0]))
        struct.pack_into('<I',header,28,len(levels) if len(levels)>1 else 0)
        flags=(u32(header,8)|0x81007)&~(0x8|0x800000|0x20000)
        if fmt in RAW or fmt in TYPED:flags=(flags&~0x80000)|0x8
        caps=(u32(header,108)|0x1000)&~(0x8|0x400000)
        if len(levels)>1:
            flags|=0x20000
            caps|=0x400008
        struct.pack_into('<I',header,8,flags)
        struct.pack_into('<I',header,108,caps)
        if fmt!=self.fmt:
            if not ((self.fmt,fmt) in {(28,98),(87,98),(29,99),(91,99)} or fmt in (71,72) and self.fmt in COLOR or fmt in (77,78) and self.fmt in RAW or fmt in (80,83) and self.fmt in {28,87,83} or fmt==80 and self.fmt in {77,98}):
                raise ValueError('unsupported format conversion')
            if self.dx10:
                struct.pack_into('<I',header,128,fmt)
            elif fmt in {71,80,83}:
                header[84:88]={71:b'DXT1',80:b'ATI1',83:b'ATI2'}[fmt]
            else:
                raise ValueError('cannot change legacy color space')
        return bytes(header)+b''.join(levels)

def parse(data,*,view=False):
    if len(data)<128 or data[:4]!=b'DDS ' or u32(data,4)!=124:
        raise ValueError('invalid DDS header')
    h,w,_,depth,mips=struct.unpack_from('<5I',data,12)
    if not (1<=w<=MAX_DIM and 1<=h<=MAX_DIM) or depth>1 or u32(data,112) or u32(data,8)&0x800000:
        raise ValueError('unsupported resource or dimensions')
    if u32(data,76)!=32 or not u32(data,80)&4:
        raise ValueError('only FourCC BC or tightly packed DX10 RGBA8/BGRA8 DDS is supported')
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
    if fmt in TYPED and (not dx10 or u32(data,20)!=w*TYPED[fmt] or not u32(data,8)&8):raise ValueError('expected tightly packed DX10 rows')
    if fmt not in BLOCK and fmt not in RAW and fmt not in TYPED: raise ValueError('unsupported DDS format')
    if fmt in RAW and (not dx10 or (u32(data,8)&8 and u32(data,20)!=w*4)):
        raise ValueError('unsupported raw DDS row pitch')
    mips=max(1,mips)
    if mips>max(w,h).bit_length(): raise ValueError('invalid mip count')
    sizes=[size(max(1,w>>i),max(1,h>>i),fmt) for i in range(mips)]
    if len(data)!=start+sum(sizes): raise ValueError('unexpected payload size')
    levels=[]
    payload=memoryview(data) if view and isinstance(data,bytes) else data
    pos=start
    for n in sizes:
        levels.append(payload[pos:pos+n]);pos+=n
    return DDS(data[:start],w,h,fmt,tuple(levels),dx10,alpha)
