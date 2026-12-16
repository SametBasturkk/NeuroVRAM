"""Exercise the real serializer and repak with synthetic opaque texture payloads.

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
        for fmt in (77,98):
            asset=Uasset(str(original/'texture.uasset'),version='4.21')
            tex,=asset.get_texture_list()
            if fmt==77:
                levels=[]
                for i in range(len(raw.levels)):
                    buf=BytesIO()
                    Image.new('RGBA',raw.dimensions(i),(71,131,191,255)).save(buf,format='DDS',pixel_format='DXT5')
                    levels.append(parse(buf.getvalue()).levels[0])
                payload=raw.build(levels=levels)
            else:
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
            dds_path=root/'synthetic.dds';dds_path.write_bytes(payload)
            tex.inject_dds(DDS.load(str(dds_path)))
            asset.save(str(fixture/f'FixtureColorBC{3 if fmt==77 else 7}.uasset'))
        source_dir=root/'source';source_dir.mkdir()
        fixture_pak=source_dir/'fixture.pak'
        adapter.pack(fixture,fixture_pak,mount,version)
        fixture_hash=sha256(fixture_pak)
        start=time.monotonic()
        report=optimize_archive(fixture_pak,root/'output'/'fixture_P.pak',adapter=adapter,cooked_tools=tool,
                                profile='balanced',max_size=8192,allow_cooked_bc1=True,workers=2)
        assert report['verified'] and len(report['changed'])==2, report
        for row in report['changed']:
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
