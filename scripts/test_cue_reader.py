"""CI gate: real CUE4Parse reads plain and encrypted repak fixtures."""
import argparse
import os
from pathlib import Path
import sys
import tempfile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from cue_reader import CueReader,pak_layout
from archive_key import ArchiveKey
from pak import Repak
from scripts.encrypted_fixture import pak_index
from scripts.wukong_fixture import single_entry_wukong

p=argparse.ArgumentParser();p.add_argument('--reader',required=True);p.add_argument('--repak',required=True)
a=p.parse_args()
with tempfile.TemporaryDirectory() as t:
    root=Path(t);src=root/'data';src.mkdir()
    payload=b'neurovram test data';(src/'fixture.txt').write_bytes(payload)
    pak=root/'plain.pak';Repak(a.repak).pack(src,pak,'../../../','V8B')
    cue=CueReader(Path(a.reader).resolve(),profile='ue4.27')
    assert cue.entries(pak,'../../../')==['fixture.txt']
    assert cue.get(pak,'../../../','fixture.txt')==payload
    # Structural compatibility fixture, NOT a real Wukong game archive.
    modern=root/'modern.pak'
    Repak(a.repak).pack(src,modern,'../../../','V11')
    regular=CueReader(Path(a.reader).resolve(),profile='ue5.0')
    assert regular.entries(modern,'../../../')==['fixture.txt']
    assert regular.get(modern,'../../../','fixture.txt')==payload
    custom=root/'custom.pak'
    custom.write_bytes(single_entry_wukong(modern.read_bytes(),payload))
    assert pak_layout(custom)=='wukong'
    alternate=CueReader(Path(a.reader).resolve(),profile='wukong')
    assert alternate.entries(custom,'../../../')==['fixture.txt']
    assert alternate.get(custom,'../../../','fixture.txt')==payload
    key=os.urandom(32);original=pak_index(pak.read_bytes(),key)
    enc=root/'encrypted.pak';enc.write_bytes(original)
    cue=CueReader(Path(a.reader).resolve(),archive_key=ArchiveKey(key.hex()),profile='ue4.27')
    assert cue.get(enc,'../../../','fixture.txt')==payload
    try:CueReader(Path(a.reader).resolve(),archive_key=ArchiveKey(os.urandom(32).hex()),profile='ue4.27').info(enc)
    except RuntimeError:pass
    else:raise AssertionError('wrong key accepted')
    assert enc.read_bytes()==original
print('CUE4Parse fixture tests passed')
