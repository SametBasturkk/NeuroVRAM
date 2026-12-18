"""Retoc format and adaptive round trips using a pinned MIT cooked asset.
Derived texture payloads are synthetic; engine metadata comes from a genuine
UE5.0 Texture2D. A real unmodified texture is tested separately by v11 script.
"""
import argparse
from io import BytesIO
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import time
import urllib.request
import numpy as np
from PIL import Image

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from iostore import optimize_iostore,Retoc
from cooked import CookedTools
from toolchain import bundled_cooked
from dds import parse,size
from quality import decode,encode_bc1,encode_bc3
from test_real_iostore import URL,HASHES,reflection,digest

def bc7_solid_red(red=127):
    # Mode 5, rotation zero, equal RGB7 and alpha8 endpoints, all indices zero.
    # Decode independently before allowing any fixture to use these blocks.
    value=1<<5;offset=8
    for v,bits in [(red,7),(red,7),(0,7),(0,7),(0,7),(0,7),(255,8),(255,8)]:
        value|=v<<offset;offset+=bits
    return value.to_bytes(16,'little')

def chain(fmt,color,*,vary=False,mips=9):
    buf=BytesIO();Image.new('RGBA',(256,256),color).save(buf,format='DDS',pixel_format='DXT1' if fmt==71 else 'DXT5')
    header=bytearray(parse(buf.getvalue()).header)
    struct.pack_into('<I',header,28,mips if mips>1 else 0);struct.pack_into('<I',header,8,struct.unpack_from('<I',header,8)[0]|0x20000)
    struct.pack_into('<I',header,108,0x401008 if mips>1 else 0x1000)
    if mips==1:struct.pack_into('<I',header,8,struct.unpack_from('<I',header,8)[0]&~0x20000)
    if fmt in (87,98):
        header[84:88]=b'DX10'
        header+=struct.pack('<5I',fmt,3,0,1,0)
        if fmt==87:struct.pack_into('<I',header,8,(struct.unpack_from('<I',header,8)[0]&~0x80000)|8);struct.pack_into('<I',header,20,1024)
    levels=[]
    for i in range(mips):
        w=max(1,256>>i);im=Image.new('RGBA',(w,w),(247,0,0,255) if vary and i else color)
        if fmt==77:payload=encode_bc3(im)
        elif fmt==98:payload=bc7_solid_red(123 if vary and i else 127)*(size(w,w,98)//16)
        elif fmt==87:payload=im.tobytes('raw','BGRA')
        else:
            # Spatially varying grayscale field preserving authored mips.
            y,x=np.indices((256,256));q=np.rint(128+color[0]*np.sin(x*2*np.pi*color[1]/256)*np.cos(y*2*np.pi*color[1]/256)).clip(0,255).astype(np.uint8)
            a=np.empty((256,256,4),dtype=np.uint8);a[:,:,:3]=q[:,:,None];a[:,:,3]=255
            payload=encode_bc1(Image.fromarray(a).resize((w,w),Image.Resampling.LANCZOS))
        levels.append(payload)
    raw=bytes(header)+b''.join(levels);d=parse(raw)
    if fmt==98 and decode(d).getextrema()!=((255,255),(0,0),(0,0),(255,255)):raise RuntimeError('invalid BC7 fixture block')
    return raw

def derived(source,out,raw,pixel_format):
    # Test-only promotion of copied metadata. Production never renames
    # existing FNames and only appends/references a validated new format.
    sys.path.insert(0,str(ROOT/'vendor/ue4-dds-tools/src'))
    from unreal.uasset import Uasset
    from directx.dds import DDS
    a=Uasset(str(source),version='5.0');texture,=a.get_texture_list()
    dds=out.parent/'input.dds';dds.write_bytes(raw)
    texture.change_format(pixel_format);texture.inject_dds(DDS.load(str(dds)),logical_dimensions=True)
    a.update_package_source(is_official=False);a.save(str(out));dds.unlink()

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--retoc',required=True);p.add_argument('--output',type=Path,required=True)
    p.add_argument('--fixture-dir',type=Path);a=p.parse_args();retoc=str(Path(a.retoc).resolve())
    with tempfile.TemporaryDirectory(prefix='nv-v12-fixture-') as t:
        root=Path(t);original=root/'original';original.mkdir()
        for ext,expected in HASHES.items():
            if a.fixture_dir:data=(a.fixture_dir/('T_Worm_D'+ext)).read_bytes()
            else:
                with urllib.request.urlopen(URL+ext,timeout=30) as r:data=r.read(1024**2)
            if hashlib.sha256(data).hexdigest()!=expected:raise ValueError('fixture checksum mismatch: '+ext)
            (original/('T_Worm_D'+ext)).write_bytes(data)
        before={p.name:digest(p) for p in original.iterdir()}
        os.environ['NEUROVRAM_CACHE_DIR']=str(root/'cache')
        jmap=root/'reflection.jmap';jmap.write_text(json.dumps(reflection()))
        cases=[
            ('bc3_to_bc1','T_Worm_D',77,'PF_DXT5',(255,0,0,255),71,8192,False),
            ('bc7_to_bc1','T_Worm_D',98,'PF_BC7',(255,0,0,255),71,8192,False),
            ('bc3_to_bc4','T_Worm_Roughness',77,'PF_DXT5',(255,0,0,255),80,8192,True),
            ('bc7_to_bc4','T_Worm_Roughness',98,'PF_BC7',(255,0,0,255),80,8192,True),
            ('bgra_to_bc5','T_Worm_N',87,'PF_B8G8R8A8',(255,128,0,255),83,8192,False),
            ('adaptive_single_mip','T_Worm_D',71,'PF_DXT1',(25,5,0,255),71,64,True),
        ]
        profiles={}
        for label,name,fmt,pf,color,target,maxsize,advanced in cases:
            work=root/label;legacy=work/'legacy';out=legacy/'Worm/Content/Textures'/f'{name}.uasset';out.parent.mkdir(parents=True)
            derived(original/'T_Worm_D.uasset',out,chain(fmt,color,vary=label.endswith('bc4'),mips=1 if label=='adaptive_single_mip' else 9),pf)
            source=work/'source';source.mkdir()
            subprocess.run([retoc,'to-zen',str(legacy),str(source/'pakchunk0.utoc'),'--version','UE5_0','--no-parallel'],check=True)
            subprocess.run([retoc,'gen-script-objects','--version','UE5_0',str(jmap),str(source/'global.utoc')],check=True)
            hashes={p.name:digest(p) for p in source.iterdir()}
            start=time.monotonic()
            r=optimize_iostore(source,work/'patch',retoc=Retoc(retoc),cooked_tools=CookedTools(bundled_cooked(),'5.0'),
                version='5.0',asset_filter=name,max_size=maxsize,profile='maximum',workers=2,adaptive=True,advanced=advanced,allow_cooked_bc1=True)
            if {p.name:digest(p) for p in source.iterdir()}!=hashes:raise RuntimeError('source changed')
            r.pop('source');r.pop('output');r['seconds']=round(time.monotonic()-start,3)
            from dds import NAMES
            r['expected_output_format']=NAMES[target];r['source_preserved']=True
            profiles[label]=r
            print(label,r['verified'],[(x['method'],x['output_format']) for x in r['changed']],flush=True)
        if {p.name:digest(p) for p in original.iterdir()}!=before:raise RuntimeError('MIT source fixture changed')
        a.output.write_text(json.dumps({'fixture_source':URL,'license':'MIT','derived_payloads':True,'source_preserved':True,
            'game_launch_tested':False,'gpu_vram_measured':False,'cases':profiles},indent=2)+'\n')
        for label,r in profiles.items():
            if not r['verified'] or len(r['changed'])!=1 or r['changed'][0]['output_format']!=r['expected_output_format']:
                raise RuntimeError('format regression: '+label)
            if label=='adaptive_single_mip':
                row=r['changed'][0]
                score=row['metrics']
                if (row['method'] not in {'adaptive-resample','coverage-resample'}
                        or r['payload_saved_bytes']<19968 or score['ssim']<.85
                        or score['psnr_db']<27 or score['alpha_max_error']!=0):
                    raise RuntimeError('adaptive quality or size regression')
if __name__=='__main__':main()
