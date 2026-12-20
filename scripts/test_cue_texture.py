"""Native cooked mip integration gate using upstream tagged legacy fixture."""
import argparse
import hashlib
from pathlib import Path
import sys
import tempfile
import urllib.request
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from cue_reader import CueReader
from dds import parse
from pak import optimize_archive

URL='https://raw.githubusercontent.com/FabianFG/CUE4Parse/1.2.2.202612/CUE4Parse.Tests/Fixtures/UE5_8/LegacyPak/Tagged/Uncompressed/CUE4ParseFixtures-Legacy-Tagged-Uncompressed.pak'
SHA='776873aa5ec0d26c5db6ba74aee7e1615b9b998ec71344f2fd987d9de3023b31'

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--reader',required=True);p.add_argument('--fixture',type=Path);a=p.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/'texture.pak'
        if a.fixture:raw=a.fixture.read_bytes()
        else:
            with urllib.request.urlopen(URL,timeout=30) as r:raw=r.read(300_000)
        assert hashlib.sha256(raw).hexdigest()==SHA
        path.write_bytes(raw)
        cue=CueReader(Path(a.reader).resolve(),profile='ue5.8')
        names=cue.entries(path,'../../../')
        name=next(n for n in names if n.endswith('/T_Streaming.uasset'))
        d=parse(cue.texture_dds(path,name))
        assert (d.width,d.height)==(512,512) and d.fmt in (71,72) and len(d.levels)>1
        row=optimize_archive(path,adapter=cue,analysis_only=True,max_size=128,workers=1,asset_filter=lambda n:n==name)
        assert row['cooked_attempted']==1 and not row['skipped'] and not row['verified']
        assert row['changed'] or row['unchanged']
        assert path.read_bytes()==raw
        print('CUE4Parse authored DDS texture analysis passed:',d.width,d.height,d.payload_bytes)
if __name__=='__main__':main()
