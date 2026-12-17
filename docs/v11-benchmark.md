# NeuroVRAM 0.11: BC-250 CPU, persistent cache, UE5 IoStore

## Full-game persistent-cache test
What Never Was Linux UE4.21, same verified source PAK as v0.10.
Maximum, adaptive/advanced, cooked conversion, maximum target size 64.
Initial cache implementation (before final AVX2/padding changes), 3 workers.

| Metric | Cold | Warm |
|---|---:|---:|
| Seconds | 114.193 | 20.178 |
| Disk cache hits | 0 | 1074 |
| Measured textures | 289 | 289 |
| Changed textures | 56 | 56 |
| Saved texture payload | 26,263,168 B (20.867%) | same |
| Mean changed SSIM | 0.928825 | same |
| Mean PSNR | 35.3543 dB | same |
| Sampled process tree RSS | 281,583,616 B | 137,146,368 B |

Both overlays verified; source SHA256 unchanged. One warm cache I/O error
was tolerated (auxiliary SQLite journal disappearance race subsequently
handled). 5.66x speedup is repeat optimization, not game FPS or load time.

## Real UE5.0 cooked fixture
Pinned MIT-licensed [Matya-Uasset-Samples](https://github.com/matyalatte/Matya-Uasset-Samples/tree/a7921caec72aca1d1a9cf28e488d702dceaf6f93).
Original cooked T_Worm_D files, generated container plus minimal synthetic
script object context. Actual Retoc and modified UE4-DDS-Tools, not a pretend
serializer. BC1 256x256 -> 128x128; 43,704 -> 10,936 bytes, 32,768 bytes
(74.98%) saved; SSIM 0.950159, PSNR 35.83084 dB, exact alpha. Both serial and
two-worker runs generated the verified PAK/UTOC/UCAS patch and re-exported
the same DDS. All source hashes unchanged. See [raw metrics](v11-iostore-metrics.json).
Second run benefits from a warm cache; not a parallel speedup measurement.

## Native exact metric kernel
AVX2 dispatch on the Linux build host, synthetic 2048x2048 RGBA8 buffers.
RGB squared-error and alpha-max matched exact NumPy integer reference.
[Raw timing](v11-cpu-metrics.json) is a microbenchmark for only that kernel,
not full SSIM, encoding, game optimization or BC-250 measured performance.

## Limits
No GPU device exposed and no game launch; texture payload is theoretical
residency reduction, not physical VRAM. UE5.0 fixture has one texture; no
shipping UE5 game or other version proven. Zen format conversion, advanced
resampling, signed/encrypted/multipart, HDR and runtime integration are out
of scope. Same-format optimization may legitimately retain textures unchanged.

## Final regression with BC-250 policy forced

Same archive/configuration, BC-250 memory reserve forced on a non-BC-250 host.
Available-memory budget selected 2 workers. Final native metric and padding
changes enabled. Exact same texture savings and quality; both complete
overlays verified and source SHA-256 unchanged.

| Metric | Cold | Warm |
|---|---:|---:|
| Seconds | 144.016 | 27.201 |
| Disk cache hits | 0 | 1074 |
| Disk cache errors | 0 | 0 |
| Peak process tree RSS | 239,104,000 B | 134,045,696 B |
| Payload saved | 26,263,168 B | 26,263,168 B |

5.29x repeat optimization throughput improvement. Overlay files were each
3,866,747 B; this is additional disk space, not a reduction in original game
installation size. No claim that a smaller worker count is always faster.
[Cold raw metrics](v11-final-cold.json) / [warm raw metrics](v11-final-warm.json).
95 tests, 93 passed, 2 optional skips (display and separate external cooked
sample); real Retoc fixture and real repak integration tests passed.
