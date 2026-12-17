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


## Four-profile comparison (initial verified run)

| Profile | Verified textures | Saved MiB | Measured payload savings | SSIM | PSNR dB | Wall seconds |
|---|---:|---:|---:|---:|---:|---:|
| maximum | 47 | 23.379 | 19.478% | 0.922342 | 35.6907 | 71.209 |
| quality | 5 | 1.562 | 1.302% | 0.992211 | 45.3970 | 51.996 |
| balanced | 13 | 3.406 | 2.838% | 0.977655 | 43.0252 | 60.886 |
| extreme | 32 | 19.113 | 15.924% | 0.939397 | 37.9056 | 73.477 |

All four overlays passed repak readback; the original SHA-256 is identical. See [machine-readable results](adaptive-game-metrics.json). The initial run predates final RSS/cache instrumentation; payload results are independently rechecked by the instrumented regression.

The vendored native repak was also built from source; all seven synthetic cooked conversions passed again. With native tools available the unit suite ran 82 tests, 79 passed and 3 skipped.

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

## Native package validation

The x86_64 pacman package produced locally is 27,283,431 bytes, SHA-256 `8807c08cba92f42d2def4b468dd11625749cac51633dfa68b3293e6e995f2363`. It contains compiled repak 0.2.2 and retoc 0.1.5, the vendored DDS serializer, GUI, Python modules, documentation and license notices. Each initial verified game overlay was read in both locally built repak 0.2.2 and official repak 0.2.3; all entry hashes matched (15/39/95/140 entries). Package layout and metadata checked. Native pacman installation and X11 GUI smoke test not run on the Debian-based build host. Python, Pillow, NumPy and Tk are declared system dependencies, not bundled interpreters.

## Instrumented regression (final implementation)

| Profile | Wall seconds | Sampled process-tree RSS MiB | Cache hits |
|---|---:|---:|---:|
| maximum | 95.516 | 285.36 | 2 |
| quality | 70.388 | 375.21 | 2 |
| balanced | 76.220 | 286.93 | 2 |
| extreme | 88.213 | 242.30 | 2 |

All four profiles exactly reproduced initial payload sizes, quality means and verified counts. Original PAK SHA remained identical. See [regression metrics](adaptive-regression-metrics.json). The cache is intentionally bounded and in-process; timings are not a controlled speedup comparison.
