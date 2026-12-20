"""User-provided AES-256 keys. Never inspect executable contents."""
import base64
import binascii
import json
import re
from pathlib import Path

class ArchiveKey:
    __slots__=('_hex',)

    def __init__(self,value):
        if not isinstance(value,str) or len(value)>128:
            raise ValueError('Invalid AES-256 key')
        value=value.strip()
        try:
            if re.fullmatch(r'(?:0[xX])?[0-9a-fA-F]{64}',value):
                raw=bytes.fromhex(value[-64:])
            else:
                raw=base64.b64decode(value,validate=True)
        except (ValueError,binascii.Error):
            raise ValueError('Invalid AES-256 key') from None
        if len(raw)!=32:raise ValueError('Invalid AES-256 key')
        self._hex=raw.hex().encode('ascii')

    def pipe(self):
        return self._hex

    @classmethod
    def project(cls,path):
        # Only explicitly selected Unreal Crypto.json primary key.
        try:
            p=Path(path)
            if p.is_symlink() or not p.is_file():raise ValueError()
            with p.open('rb') as f:data=f.read(65537)
            if len(data)>65536:raise ValueError()
            return cls(json.loads(data)['EncryptionKey']['Key'])
        except (ValueError,KeyError,TypeError,OSError,RecursionError):
            raise ValueError('Invalid project Crypto.json primary key') from None

# Apply limits outside the threaded GUI process before exec.
LIMITED_EXEC = """
import os, resource, sys
limit = int(sys.argv[1])
resource.setrlimit(resource.RLIMIT_FSIZE, (limit, limit))
if sys.argv[3] == '--aes-stdin' or os.path.basename(sys.argv[2]) == 'cue-reader':
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    if sys.argv[3] == '--aes-stdin':
        resource.setrlimit(resource.RLIMIT_AS, (4 << 30, 4 << 30))
os.execvp(sys.argv[2], sys.argv[2:])
"""
