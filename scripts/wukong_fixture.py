"""Create one synthetic, unsigned Wukong-style V11 PAK for reader tests.
Never use this fixture helper on installed game archives.
"""
import hashlib
import struct

def single_entry_wukong(data, payload):
    footer = bytearray(data[-221:])
    marker, version, offset, size = struct.unpack_from('<IIQQ', footer, 17)
    if (marker, version) != (0x5A6F12E1, 11) or footer[16] != 0:
        raise ValueError('expected fresh unsigned V11 fixture')
    # One uncompressed entry at 0: standard serialized header 53 bytes.
    header = 53
    if data[header:offset] != payload or struct.unpack_from('<QQQ', data) != (0, len(payload), len(payload)):
        raise ValueError('unexpected fixture entry')
    primary = bytearray(data[offset:offset+size])
    if hashlib.sha1(primary).digest() != footer[41:61]:
        raise ValueError('fixture primary index hash mismatch')
    mount_len = struct.unpack_from('<I', primary)[0]
    pos = 4 + mount_len
    if struct.unpack_from('<I', primary, pos)[0] != 1:
        raise ValueError('expected exactly one fixture entry')
    pos += 12
    # Offsets of path-hash and full-directory secondary indices both move
    # when the Wukong entry's one additional header byte is inserted.
    for _ in range(2):
        present, start, length = struct.unpack_from('<IQQ', primary, pos)
        if present != 1 or not offset+size <= start <= start+length <= len(data)-221:
            raise ValueError('unexpected secondary index layout')
        if hashlib.sha1(data[start:start+length]).digest() != primary[pos+20:pos+40]:
            raise ValueError('secondary index hash mismatch')
        struct.pack_into('<Q', primary, pos+4, start+1)
        pos += 40
    # Encoded entry still points to entry offset zero; its sizes are unchanged.
    struct.pack_into('<Q', footer, 25, offset+1)
    footer[41:61] = hashlib.sha1(primary).digest()
    return (data[:header] + b'\0' + payload + primary
            + data[offset+size:-221] + footer[:25] + b'\0\0' + footer[25:])
