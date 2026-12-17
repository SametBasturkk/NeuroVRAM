# v0.9 adaptive texture benchmark

## Real legacy game

What Never Was Linux v1.0.4, UE 4.21, official itch.io release. The
downloaded ZIP SHA-256 was
`56ad31d1ea014b707d3521231fdd1960632af6245fc63a875f00b75973d8cdb3`.
Original PAK SHA-256
`df9cb181d1e418d74524129eebc30062100eeadc13ff7c45d76818243faa2185`.
The game PAK contains 3586 entries. The benchmark attempts 1074 cooked
packages under WhatNeverWas/Content and measures 289 DDS textures (42
previously unsupported BGRA8 textures are now counted). 785 candidates
are skipped (e.g. non-textures or unsupported exports).

Maximum, target 64, 4 workers: 47 verified changes, 24,514,560 bytes
saved (23.38 MiB), 19.478% of 125,857,652 measured bytes. Compared with
the old 14,467,072-byte maximum result this is 69.45% more saved bytes;
the measured denominator differs. 13 semantic mip reductions saved
2,703,360 bytes. Original SHA-256 unchanged. Full PAK overlay verified.

A real non-block-aligned 2048x1025 GlobeDIFFUSE BGRA8 texture now
retargets to BC1 *without* resolution change, from 8,396,800 to 1,052,672
bytes (7,344,128 bytes saved, 87.46%). SSIM 0.952875, PSNR 32.391714 dB,
exact decoded alpha. The serializer keeps logical mip dimensions instead
of using padding as dimensions, then verifies the output DDS payload.
The [conversion record](adaptive-real-conversion.json) includes hashes.

## Synthetic texture data through real cooked serializer and repak

Seven 512x512 texture payloads with 10 mips use the game's extracted
legacy cooked asset only as a temporary serializer template. All pass
actual name-map/property validation, exact DDS re-export, and PAK overlay
readback. No original artwork or fixture archives are distributed.

| Conversion | Before bytes | After bytes | SSIM | PSNR dB |
|---|---:|---:|---:|---:|
| opaque BC3 → BC1 | 349552 | 174776 | 1.000000 | 99 (exact cap) |
| opaque BC7 → BC1 | 349552 | 174776 | 0.999086 | 38.1308 |
| binary-alpha BC3 → BC1 | 349552 | 174776 | 1.000000 | 99 |
| RG-only BGRA8 → BC5 | 1398100 | 349552 | 1.000000 | 99 |
| continuous-alpha BGRA8 → BC3 | 1398100 | 349552 | 1.000000 | 99 |
| opaque BGRA8 → BC1 | 1398100 | 174776 | 1.000000 | 99 |
| red-only BGRA8 → BC4 | 1398100 | 174776 | 1.000000 | 99 |

The fixtures are deliberately eligible synthetic pixels and do not
establish equivalent savings for arbitrary artwork. See
[raw fixture metrics](adaptive-fixture-metrics.json).

## Reproduce and limitations

```sh
python scripts/benchmark_game.py "$PAK" /tmp/adaptive-benchmark \
  --ue-version 4.21 --max-size 64 --profiles quality balanced extreme maximum \
  --workers 4 --allow-cooked-bc1 --adaptive --asset-regex '^WhatNeverWas/Content/'
python scripts/test_cooked_bc1.py "$PAK" --output /tmp/adaptive-fixture.json
python -m unittest discover -s tests -v
```

The benchmark's sampled peak process-tree RSS counts Python and active
child processes (shared pages may be counted multiple times; transient
peaks may be missed). CPU time and memory usage depend on load and hardware.
Neither physical VRAM nor game launch is measured: no GPU device is
available. IoStore parallel evaluation is covered by deterministic fake
adapter tests, not a real UE5 game run. No shader/runtime injection.
