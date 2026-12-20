# Manual AES-256 in v0.14

Open **Unreal ayarları ve AES-256**. Enter 64 hex digits (optional 0x prefix)
or Base64 encoding of 32 bytes. Göster toggles visibility. Sil clears the
pending key. Press Tamam. Only use archives you are authorized to access. Each scan or build consumes
the key, including failed attempts. Enter it again after a dry run. For IoStore
also select the exact engine version and a narrow texture filter.

The installed GUI uses the bundled readers. CLI example from the bundle directory:

    python batch.py /games/MyProject --ask-aes

CLI users can also explicitly select an existing Unreal Crypto.json with
--crypto-json PATH (EncryptionKey.Key). Only use trusted tool paths.
NeuroVRAM sends the key via stdin. It does not write keys into reports, cache,
arguments or settings. Python/Tk cannot guarantee RAM erasure. The operating
system and clipboard manager are outside the application. Temporary assets,
optimized texture cache and separate output overlays may contain plaintext.
Set NEUROVRAM_CACHE_DIR=off before launch to disable the disk cache.

Format validation alone does not prove key correctness. Repak checks the decrypted
index SHA-1 before parsing. Retoc verifies encrypted input chunks before export.
Unsigned inputs only, one primary key, default IoStore GUID, no key discovery.
Keyed readers have a 4 GiB virtual address limit. Large archives may fail.
Output is unencrypted and must be placed outside the original folder.

## Fixture coverage

With bundled binaries on PATH and cryptography installed for tests only, run

    NEUROVRAM_CACHE_DIR=off python -m unittest discover -s tests -v
    python scripts/test_real_iostore.py --encrypted --retoc bin/retoc --output /tmp/result.json

The V8B PAK test encrypts the index only, with a plaintext DDS entry.
The UE5.0 test encrypts generated directory indexes and data blocks around
a checksum-pinned MIT sample. Both reject missing and incorrect keys.
One and two workers each saved 32,768 bytes in the UE5.0 fixture and the output
passed re-extraction. Original file hashes stayed unchanged. The v0.12 suite
also verified six transformations. No game launch or physical VRAM measurement.
