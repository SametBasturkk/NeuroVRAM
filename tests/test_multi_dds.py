import struct
import unittest
from PIL import Image
from test_optimizer import fixture
from multi_dds import parse_resource,Resource
from neurovram import choose
from cooked import process_asset
from test_cooked import FakeCooked
from quality import decode

def multi(cube=False,array=2,conflict=False,legacy=False):
    n=array*(6 if cube else 1)
    chains=[]
    for i in range(n):
        color=(255 if i%2 else 0,0 if i%2 else 255,0,255)
        imgs=[Image.new('RGBA',(64>>m,64>>m),color if not(conflict and i==n-1 and m==0) else (0,0,255,255)) for m in range(4)]
        chains.append(fixture(64,64,fmt='DXT1',mips=4,images=imgs,dxgi=None if legacy else 71))
    start=128 if legacy else 148
    h=bytearray(chains[0][:start])
    if cube:struct.pack_into('<I',h,112,0xfe00)
    if not legacy:struct.pack_into('<II',h,136,4 if cube else 0,array)
    return bytes(h)+b''.join(c[start:] for c in chains)

class MultiDDS(unittest.TestCase):
    def test_array_common_mip(self):
        raw=multi();d=parse_resource(raw)
        out,row=choose(raw,'array.dds',16,profile='maximum',adaptive=True,advanced=True,allow_bc1=True)
        result=parse_resource(out)
        self.assertEqual(row['method'],'multi-exact-mip')
        self.assertEqual(result.layout,(False,2,2,2))
        self.assertEqual(result.width,16)
        self.assertEqual(result.surfaces,tuple(s[2:] for s in d.surfaces))
        self.assertEqual(result.fmt,d.fmt)
    def test_cubes_order(self):
        for legacy,array in [(True,1),(False,1),(False,2)]:
            raw=multi(cube=True,array=array,legacy=legacy);d=parse_resource(raw)
            out,row=choose(raw,'environment.dds',16,profile='maximum',adaptive=True,advanced=True)
            r=parse_resource(out)
            self.assertEqual(r.layout,(True,array,array*6,2))
            self.assertEqual(r.surfaces,tuple(s[2:] for s in d.surfaces))
    def test_bad_face_rejects_all(self):
        raw=multi(cube=True,array=1,conflict=True)
        out,row=choose(raw,'cube.dds',16,profile='maximum',adaptive=True,advanced=True)
        self.assertEqual(out,raw)
        self.assertEqual(row['saved_bytes'],0)
    def test_malformed_and_opt_in(self):
        raw=multi(cube=True,array=1)
        for data in (raw[:-1],raw+b'x'):
            with self.assertRaises(ValueError):parse_resource(data)
        self.assertEqual(choose(raw,'cube.dds',16)[0],raw)
        self.assertEqual(choose(raw,'ui/cube.dds',16,profile='maximum',adaptive=True,advanced=True)[0],raw)
        b=bytearray(raw);struct.pack_into('<I',b,140,999999)
        with self.assertRaises(ValueError):parse_resource(bytes(b))
    def test_cooked_group_mock_roundtrip(self):
        raw=multi()
        out,row=process_asset('array.uasset',{'.uasset':raw},FakeCooked(),profile='maximum',max_size=16,adaptive=True,advanced=True,allow_cooked_bc1=True)
        self.assertTrue(row['roundtrip_verified'])
        self.assertTrue(row['format_preserved'])
        self.assertEqual(parse_resource(out['.uasset']).layout,(False,2,2,2))
    def test_vendored_dds_parser_preserves_surface_order(self):
        import tempfile,subprocess,sys
        from pathlib import Path
        vendor=Path(__file__).resolve().parents[1]/'vendor/ue4-dds-tools/src'
        script="import sys; sys.path.insert(0,sys.argv[1]); from directx.dds import DDS; DDS.load(sys.argv[2]).save(sys.argv[3])"
        for raw in (multi(),multi(cube=True,array=1),multi(cube=True,array=2),multi(cube=True,array=1,legacy=True)):
            out,_=choose(raw,'environment.dds',16,profile='maximum',adaptive=True,advanced=True)
            with tempfile.TemporaryDirectory() as tmp:
                a=Path(tmp)/'in.dds';b=Path(tmp)/'out.dds';a.write_bytes(out)
                subprocess.run([sys.executable,'-c',script,str(vendor),str(a),str(b)],check=True,capture_output=True)
                p,q=parse_resource(out),parse_resource(b.read_bytes())
                self.assertEqual(p.layout,q.layout)
                self.assertEqual(p.surfaces,q.surfaces)

    def test_virtual_texture_explicit_skip(self):
        import tempfile
        from pathlib import Path
        from cooked import CookedTools
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);script=root/'serializer.py'
            script.write_text("raise RuntimeError('Virtual Textures are not supported. (bIsVirtual should be false.)')\n")
            tools=CookedTools(script,'5.0')
            with self.assertRaisesRegex(ValueError,'virtual texture tile/page-table layout unsupported; preserved'):
                tools.export(root/'asset.uasset',root)

    def test_roundtrip_layout_mismatch(self):
        class Bad(FakeCooked):
            def inject(self,a,t,o):
                super().inject(a,t,o)
                p=o/'texture.uasset';blob=bytearray(p.read_bytes())
                # Same payload length, wrong array size.
                struct.pack_into('<I',blob,140,1);p.write_bytes(blob)
        with self.assertRaises(ValueError):
            process_asset('array.uasset',{'.uasset':multi()},Bad(),profile='maximum',max_size=16,adaptive=True,advanced=True)

if __name__=='__main__':unittest.main()
