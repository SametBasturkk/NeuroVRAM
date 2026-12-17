"""Test-only transformations for fresh, synthetic, unsigned containers."""
import hashlib
import struct
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes


def encrypt(data, key):
    cipher = Cipher(algorithms.AES(key), modes.ECB()).encryptor()
    return cipher.update(data + bytes(-len(data) % 16)) + cipher.finalize()


def pak_index(data, key):
    magic = len(data) - 204
    marker, version, offset, size = struct.unpack_from('<IIQQ', data, magic)
    assert (marker, version, offset + size) == (0x5A6F12E1, 8, magic - 17)
    footer = bytearray(data[magic - 17:])
    index = data[offset:offset + size] + bytes(-size % 16)
    footer[16] = 1
    struct.pack_into('<Q', footer, 33, len(index))
    footer[41:61] = hashlib.sha1(index).digest()
    return data[:offset] + encrypt(index, key) + footer


def iostore(toc_path, key):
    cas_path = toc_path.with_suffix('.ucas')
    toc = bytearray(toc_path.read_bytes())
    cas = cas_path.read_bytes()
    header, count, blocks, stride, methods, width, _, length = struct.unpack_from('<8I', toc, 20)
    assert header == 144 and stride == 12 and not toc[80] & 6
    toc[80] |= 2
    seeds = struct.unpack_from('<I', toc, 84)[0]
    overflow = struct.unpack_from('<I', toc, 96)[0]
    pos = header + count * 22 + 4 * (seeds + overflow)
    output = bytearray()
    for _ in range(blocks):
        offset = int.from_bytes(toc[pos:pos+5], 'little')
        size = int.from_bytes(toc[pos+5:pos+8], 'little')
        assert 0 < size <= len(cas) - offset
        toc[pos:pos+5] = len(output).to_bytes(5, 'little')
        output.extend(encrypt(cas[offset:offset+size], key))
        pos += stride
    pos += methods * width
    index = encrypt(toc[pos:pos+length], key)
    struct.pack_into('<I', toc, 48, len(index))
    toc[pos:pos+length] = index
    cas_path.write_bytes(output)
    toc_path.write_bytes(toc)
