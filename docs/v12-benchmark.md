# NeuroVRAM 0.12: native BCn, UE5.0 IoStore retarget, memory and resume

## Real game comparison (What Never Was Linux, UE4.21)
Official itch.io Linux v1.0.4 zip SHA256:
56ad31d1ea014b707d3521231fdd1960632af6245fc63a875f00b75973d8cdb3.
Source PAK SHA256:
df9cb181d1e418d74524129eebc30062100eeadc13ff7c45d76818243faa2185.
Same full 289 measured textures and Maximum/adaptive/advanced mode,
max-size 64, verified overlays. Historical results are retained below. See the repeated two-worker baseline
measurements in the final comparison section.

| Version | Changed | Saved bytes | Saved % | SSIM changed | PSNR dB | Cold seconds |
|---|---:|---:|---:|---:|---:|---:|
| v0.10 | 56 | 26,263,168 | 20.867 | 0.928825 | 35.3543 | 115.309 |
| v0.11 | 56 | 26,263,168 | 20.867 | 0.928825 | 35.3543 | 144.016 |
| v0.12 initial | 61 | 27,584,624 | 21.917 | 0.931042 | 35.4156 | 159.081 |

New savings: 1,321,456 bytes (1.26 MiB), 5.03% more saved bytes than v0.11,
or 1.05 percentage points of the measured original payload. Additional
native candidates allowed 16 intermediate resamples (previous 10).
v0.12 initial peak process-tree sampled RSS 219,906,048 bytes; v0.11
239,104,000 bytes. No physical BC-250, VRAM, game launch or FPS measured.
Both initial v0.12 runs reproduced same output statistics and source hash.
Partial-warm run 116.488 s, 308 hits, 1074 misses because the UE5 serializer
changed between runs; this is intentional invalidation, **not** warm-cache
performance. See [initial cold](v12-initial-cold.json), [partial warm](v12-initial-partial-warm.json).

## UE5.0 genuine cooked metadata, derived payloads
Pinned MIT [Matya sample](https://github.com/matyalatte/Matya-Uasset-Samples/tree/a7921caec72aca1d1a9cf28e488d702dceaf6f93).
Actual original cooked fixture BC1 same-format round-trip: 43,704 -> 10,936
bytes, SSIM 0.950159, PSNR 35.83084, original preserved.
Six additional derived fixture variants use real cooked asset metadata but
synthetic payloads; actual Retoc extraction/packing/composite DDS readback.

| Mode | Before bytes | After bytes | SSIM | PSNR dB | Output |
|---|---:|---:|---:|---:|---|
| BC3 -> BC1 | 87,408 | 43,704 | 1 | 99 cap | verified |
| BC7 -> BC1 | 87,408 | 43,704 | 1 | 99 cap | verified |
| BC3 -> BC4 | 87,408 | 43,704 | 1 | 99 cap | verified |
| BC7 -> BC4 | 87,408 | 43,704 | 1 | 99 cap | verified |
| BGRA8 -> BC5 | 349,524 | 87,408 | 1 | 99 cap | verified |
| BC1 256 -> 160 (one mip) | 32,768 | 12,800 | 0.965537 | 41.5226 | verified |

Every source container SHA256 unchanged; no game data redistributed.
[Derived fixture metrics](v12-iostore-metrics.json), [original sample](v12-real-fixture.json).
Other versions, arbitrary texture/material semantics and engine launch not verified.
HDR and runtime integration out of scope.

## Native encoder microbenchmark
1024x1024 synthetic RGBA, minimum of four timings per candidate; native
AVX2 output bit-identical to native scalar (not necessarily to Pillow).
BC1 3.44x, BC3 2.86x, BC4 4.42x, BC5 3.71x speedup vs scalar on host.
[Raw timings](v12-native-encoder.json). Candidate is used after the existing
encoder fails a quality gate; no overall app speedup claim.

## Verification
100 local tests; 98 passed, display and separate external cooked fixture
skipped. Real PAK and native Retoc tests enabled; all six derived cases and
original fixture verified in independent integration scripts. Unit tests
include bit parity, exact BC1 alpha, mip view ownership, resume after late
cancellation and RAM-weight scheduler. Build host has no GPU. Package uses
locally recompiled native C plus byte-identical v0.11 Rust binaries and
license notices (unchanged Rust source); CI rebuilds from source. Pacman
installation on CachyOS itself not tested.

## Final build cold/warm regression
Final v0.12 on the same PAK, 2 workers, 289 measured textures:
cold 160.652 s (218,169,344 bytes sampled peak RSS), warm 26.304 s
(135,593,984 bytes RSS). All 1,074 cooked lookups hit disk cache on warm;
zero misses, writes or errors. Both runs saved 27,584,624 bytes
(21.9173%) with identical metrics, verified 5,089,714-byte overlay
and the original PAK SHA unchanged. Cold is 11.55% slower than v0.11
with extra candidate evaluations, and warm is 3.30% faster than the
recorded v0.11 warm (27.201 s). See
[final cold](v12-final-cold.json), [final warm](v12-final-warm.json).

## Repeated baseline comparison (same two-worker setting)
Extracted the previous v0.10 and v0.11 packages into isolated directories. Used the v0.12 benchmark harness (missing disk-cache counters default to zero on v0.10, which has no disk cache). All runs used the same original PAK hash, profile, asset filter, max-size and two workers. Cold runs used fresh caches; warm runs reused each version’s own cache.

| Run | Changed | Savings % | SSIM | PSNR dB | Seconds | RSS MiB | Disk hits |
|---|---:|---:|---:|---:|---:|---:|---:|
| [v0.10 cold](v12-baseline-v10-rerun.json) | 56 | 20.867 | 0.928825 | 35.3543 | 139.960 | 216.89 | 0 |
| [v0.11 cold](v12-baseline-v11-cold-rerun.json) | 56 | 20.867 | 0.928825 | 35.3543 | 141.585 | 211.40 | 0 |
| [v0.12 cold](v12-final-cold.json) | 61 | 21.917 | 0.931042 | 35.4156 | 160.652 | 208.06 | 0 |
| [v0.11 warm](v12-baseline-v11-warm-rerun.json) | 56 | 20.867 | 0.928825 | 35.3543 | 25.730 | 127.68 | 1074 |
| [v0.12 warm](v12-final-warm.json) | 61 | 21.917 | 0.931042 | 35.4156 | 26.304 | 129.31 | 1074 |

Both previous versions reproduced their earlier payload and quality results exactly. All five outputs were verified and the original SHA256 was unchanged. v0.12 saves 5.03% more payload bytes than the previous versions; the extra candidates increase cold runtime. Timing/RSS measurements are host-specific, not BC-250 measurements. v0.10 has no persistent disk-cache warm run. No GPU or game-launch measurement.
