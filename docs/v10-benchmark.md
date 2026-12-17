# v0.10 experimental advanced candidate search

Baseline: v0.9 full-game adaptive report, [metrics](adaptive-regression-metrics.json).
No GPU or real game launch validation on this build host.

## Initial real-game result

What Never Was Linux v1.0.4, UE 4.21, source PAK 542,400,919 bytes.
Source SHA-256: df9cb181d1e418d74524129eebc30062100eeadc13ff7c45d76818243faa2185.
4 workers, target size 64, adaptive and cooked format conversion enabled.
The initial advanced build (before optional BC1 endpoint refinement) measured
289 DDS textures; 785 candidates skipped, including non-textures.

| Maximum | v0.9 | v0.10 initial |
|---|---:|---:|
| Verified changed textures | 47 | 56 |
| Payload saved | 24,514,560 B | 26,263,168 B |
| Payload saved percentage | 19.478% | 20.867% |
| Mean changed SSIM | 0.922342 | 0.928825 |
| Mean changed PSNR dB | 35.6907 | 35.3543 |

10 same-format resamples and 1 hybrid resample passed the real cooked
serializer and overlay readback. Other methods: 32 color mip-only, 13
semantic mip-only. The comparison is payload, not physical GPU memory.
Original PAK SHA-256 unchanged. Full profile regression follows after
the final build; not all features or UE5 launch tested.

## Tests

```sh
PATH="$PWD/build/repak/release:$PWD/build/retoc/release:$PATH" python -m unittest discover -s tests -v
python scripts/benchmark_game.py "$PAK" /tmp/v10-benchmark --ue-version 4.21 \
  --max-size 64 --workers 4 --profiles maximum extreme balanced quality \
  --allow-cooked-bc1 --adaptive --advanced --asset-regex '^WhatNeverWas/Content/'
```

90 unit tests, 87 passed, 3 skipped on the build host (optional external
fixtures and display). Tests include exact constant collapse on rectangle,
authored mip mismatch protection, resampling, alpha protection, deterministic
BC1 refinement, budget selection and whole-group PAK publication.


## BC1 endpoint refinement regression and new channel candidate

The fully instrumented Maximum rerun with BC1 refinement (3 RAM-limited
workers due to concurrent benchmark load) reproduced exactly the initial
Maximum payload, SSIM, PSNR and number of changes. 115.309 seconds,
259.36 MiB sampled process-tree peak RSS. See
[v10-regression-maximum.json](v10-regression-maximum.json).
This rerun predates the additional BC3/BC7 red-only scalar BC4 candidate.

A new synthetic red-only BC3 map, using a temporary real UE4.21 cooked
serializer template, converted 349,552 to 174,776 bytes without dimension
change, with exact quality (SSIM 1, PSNR 99 cap), original hash and real
PAK readback verified. Other channels must match the destination defaults
exactly in every source mip. The legacy serializer supports BC3/BC7 to BC4
only through the existing restricted single-Texture2D retarget path.
The BC7 path still requires real cooked fixture coverage.
See [v10-scalar-fixture.json](v10-scalar-fixture.json).

Coverage audit of the real benchmark: 783 skipped packages did not export
a supported texture, two produced multiple texture exports. These counts
are not 785 known texture optimization opportunities; the first category
includes non-texture assets. See [v10-coverage.json](v10-coverage.json).

## Real PAK savings budget

Re-evaluated 56 previously changed candidates with current source and the
bundled native repak. For a target of 4 MiB, 4 textures selected, 52
deferred, 9,254,400 bytes (8.83 MiB) saved; 26,263,168 bytes available.
The greedy minimum-savings selection may overshoot by the last texture.
All four assets and complete overlay verified, original hash unchanged.
28.854 s. See [v10-budget-metrics.json](v10-budget-metrics.json).
