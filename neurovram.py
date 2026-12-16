"""Conservative DDS mip optimizer; no runtime dependencies."""
import argparse, pathlib, struct, json, os, tempfile
def inspect(data):
    if len(data)<128 or data[:4]!=b'DDS ' or struct.unpack_from('<I',data,4)[0]!=124: raise ValueError('not DDS')
    h,w,_,depth,mips=struct.unpack_from('<5I',data,12)
    caps2=struct.unpack_from('<I',data,112)[0]
    if not w or not h or depth>1 or caps2: raise ValueError('unsupported resource')
    if struct.unpack_from('<I',data,76)[0]!=32 or not struct.unpack_from('<I',data,80)[0]&4: raise ValueError('unsupported pixel format')
    fmt=data[84:88]; start=128
    blocks={b'DXT1':8,b'DXT3':16,b'DXT5':16,b'ATI1':8,b'ATI2':16,b'BC4U':8,b'BC5U':16}
    if fmt==b'DX10':
        if len(data)<148: raise ValueError('short DX10 header')
        f,dim,misc,array,_=struct.unpack_from('<5I',data,128)
        if dim!=3 or misc or array!=1: raise ValueError('unsupported DX10 resource')
        b={71:8,72:8,74:16,75:16,77:16,78:16,80:8,81:8,83:16,84:16,95:16,96:16,98:16,99:16}.get(f); start=148
    else: b=blocks.get(fmt)
    if not b: raise ValueError('unsupported BC format')
    mips=max(1,mips)
    if mips>max(w,h).bit_length(): raise ValueError('invalid mip count')
    sizes=[((max(1,w>>i)+3)//4)*((max(1,h>>i)+3)//4)*b for i in range(mips)]
    if len(data)!=start+sum(sizes): raise ValueError('unexpected payload layout')
    return w,h,mips,start,sizes
def optimize(data,limit):
    w,h,mips,start,sizes=inspect(data)
    drop=0
    while drop+1<mips and max(w>>drop,h>>drop)>limit: drop+=1
    if not drop:return data
    header=bytearray(data[:start])
    struct.pack_into('<II',header,12,max(1,h>>drop),max(1,w>>drop))
    struct.pack_into('<I',header,20,sizes[drop])
    struct.pack_into('<I',header,28,mips-drop)
    return bytes(header)+data[start+sum(sizes[:drop]):]
def main():
    p=argparse.ArgumentParser();p.add_argument('source',type=pathlib.Path);p.add_argument('--output',type=pathlib.Path);p.add_argument('--max-size',type=int,default=2048);a=p.parse_args()
    if a.max_size<1 or not a.source.is_dir():p.error('valid source directory and positive size required')
    root=a.source.resolve();out=a.output.resolve() if a.output else None
    if out and (out==root or root in out.parents or out in root.parents):p.error('output must be separate from source')
    for f in root.rglob('*'):
        if f.is_symlink() or not f.is_file() or f.suffix.lower()!='.dds':continue
        try:
            raw=f.read_bytes();new=optimize(raw,a.max_size)
            print(json.dumps({'file':str(f.relative_to(root)),'before':len(raw),'after':len(new),'saved':len(raw)-len(new)}))
            if out and new!=raw:
                dest=out/f.relative_to(root);dest.parent.mkdir(parents=True,exist_ok=True)
                if not dest.resolve().is_relative_to(out):raise ValueError('output escapes root')
                with dest.open('xb') as fp:fp.write(new)
        except (ValueError,OSError) as e:print(json.dumps({'file':str(f),'skipped':str(e)}))
if __name__=='__main__':main()
