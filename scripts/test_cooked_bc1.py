"""Exercise the real serializer and repak with synthetic opaque and alpha-bearing texture payloads.

A user-supplied UE4.21 What Never Was PAK supplies only a cooked package template.
No game asset or modified PAK is committed. The synthesized pixels are NOT
evidence of a successful format conversion on original game artwork.
"""
import argparse
from io import BytesIO
import json
from pathlib import Path
import struct
import sys
import tempfile
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from PIL import Image
from cooked import CookedTools, COMPANIONS
from dds import parse, size
from pak import Repak, optimize_archive
from scripts.benchmark_game import sha256
from toolchain import bundled_cooked


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('pak',type=Path)
    p.add_argument('--repak')
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--advanced-scalar',action='store_true',help='test only new BC3 red-only scalar to BC4')
    a=p.parse_args()
    source=a.pak.resolve()
    if a.output.resolve().is_relative_to(source.parent):
        p.error('report must be outside game directory')
    original_hash=sha256(source)
    adapter=Repak(a.repak)
    tool=CookedTools(bundled_cooked(),'4.21')
    sys.path.insert(0,str(tool.script.parent))
    from unreal.uasset import Uasset
    from directx.dds import DDS
    mount,version=adapter.info(source)
    entries=adapter.entries(source,mount)
    template=next(n[:-7] for n in entries if n.endswith('/Books/BookDIFFUSE.uasset'))
    with tempfile.TemporaryDirectory(prefix='neurovram-bc1-fixture-') as tmp:
        root=Path(tmp);original=root/'original';original.mkdir()
        for ext in COMPANIONS:
            if template+ext in entries:
                (original/('texture'+ext)).write_bytes(adapter.get(source,mount,template+ext))
        exported=root/'export';exported.mkdir()
        tool.export(original/'texture.uasset',exported)
        raw=parse((exported/'texture.dds').read_bytes())
        assert raw.fmt==77
        fixture=root/'fixture';fixture.mkdir()
        cases=(("ScalarRoughness",77),) if a.advanced_scalar else (("BC3",77),("BC7",98),("Binary",77),("RawOpaque",87),("RawContinuous",87),("Roughness",87),("Normal",87))
        for case,fmt in cases:
            asset=Uasset(str(original/'texture.uasset'),version='4.21')
            tex,=asset.get_texture_list()
            if fmt==77:
                levels=[]
                for i in range(len(raw.levels)):
                    buf=BytesIO()
                    w,h=raw.dimensions(i)
                    image=Image.new('RGBA',(w,h),(71,131,191,255))
                    if case=='ScalarRoughness':
                        image=Image.new('RGBA',(w,h),(255,0,0,255));image.paste((0,0,0,255),(0,0,max(1,w//2),h))
                    if case=='Binary':
                        image=Image.new('RGBA',(w,h),(0,0,0,0))
                        image.paste((255,0,0,255),(0,0,max(1,w//2),h))
                    image.save(buf,format='DDS',pixel_format='DXT5')
                    levels.append(parse(buf.getvalue()).levels[0])
                payload=raw.build(levels=levels)
            elif fmt==98:
                # Real BC7 mode 6 blocks with identical opaque endpoints.
                bits=64;pos=7
                for v in (35,35,65,65,95,95,127,127):
                    bits|=v<<pos;pos+=7
                bits|=3<<pos
                header=bytearray(raw.header[:128]);header[84:88]=b'DX10'
                header+=struct.pack('<5I',98,3,0,1,3)
                payload=bytes(header)+b''.join(bits.to_bytes(16,'little')*(size(*raw.dimensions(i),fmt)//16)
                                               for i in range(len(raw.levels)))
                # Test fixture generation ONLY; production code never renames shared FNames.
                tex.change_format('PF_BC7')
            else:
                header=bytearray(raw.header[:128]);header[84:88]=b'DX10'
                struct.pack_into('<I',header,8,(struct.unpack_from('<I',header,8)[0]&~0x80000)|8)
                struct.pack_into('<I',header,20,raw.width*4)
                header+=struct.pack('<5I',87,3,0,1,0)
                alpha=128 if case=='RawContinuous' else 255
                pixel=(0,128,128,255) if case=='Normal' else (0,0,128,255) if case=='Roughness' else (0,0,255,alpha)
                payload=bytes(header)+b''.join(bytes(pixel)*(w*h) for w,h in
                                               (raw.dimensions(i) for i in range(len(raw.levels))))
                tex.change_format('PF_B8G8R8A8')
            dds_path=root/'synthetic.dds';dds_path.write_bytes(payload)
            tex.inject_dds(DDS.load(str(dds_path)))
            asset.save(str(fixture/f'FixtureColor{case}.uasset'))
        source_dir=root/'source';source_dir.mkdir()
        fixture_pak=source_dir/'fixture.pak'
        adapter.pack(fixture,fixture_pak,mount,version)
        fixture_hash=sha256(fixture_pak)
        start=time.monotonic()
        report=optimize_archive(fixture_pak,root/'output'/'fixture_P.pak',adapter=adapter,cooked_tools=tool,
                                profile='balanced',max_size=8192,allow_cooked_bc1=True,adaptive=True,advanced=a.advanced_scalar,workers=2)
        assert report['verified'] and len(report['changed'])==len(cases), report
        for row in report['changed']:
            if a.advanced_scalar:
                assert row['output_format']=='BC4' and row['saved_bytes']*2==row['before_bytes']
            elif 'Roughness' in row['file']:
                assert row['output_format']=='BC4' and row['saved_bytes']>row['before_bytes']*.8
            elif 'Normal' in row['file']:
                assert row['output_format']=='BC5' and row['saved_bytes']>row['before_bytes']*.7
            elif 'RawContinuous' in row['file']:
                assert row['output_format']=='BC3' and row["after_bytes"]==sum(size(max(1,row["width"]>>i),max(1,row["height"]>>i),77) for i in range(max(row["width"],row["height"]).bit_length()))
            elif 'RawOpaque' in row['file']:
                assert row['output_format']=='BC1' and row['saved_bytes']*8>row['before_bytes']*6
            else:
                assert row['output_format']=='BC1' and row['saved_bytes']*2==row['before_bytes']
            assert row['roundtrip_verified'] and not row['format_preserved']
            assert row['output_width']==row['width'] and row['output_height']==row['height']
        assert sha256(fixture_pak)==fixture_hash and sha256(source)==original_hash
        result={'synthetic_pixels':True,'profile':'balanced','template':template,'game_sha256':original_hash,
                'fixture_sha256':fixture_hash,'overlay_verified':report['verified'],
                'elapsed_seconds':time.monotonic()-start,'changed':report['changed']}
        with a.output.open('x') as f:json.dump(result,f,indent=2);f.write('\n')
        print(json.dumps(result,indent=2))

if __name__=='__main__':main()
