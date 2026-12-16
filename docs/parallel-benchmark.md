# NeuroVRAM 0.8 parallel and adaptive benchmark

2026-12-16, local Linux virtualized environment (AMD EPYC 9V74, nine
available logical CPUs, approximately 9.7 GiB RAM, no /dev/dri). Not BC-250
hardware. Downloaded the official free What Never Was Linux v1.0.4 again
and verified ZIP SHA-256 and 542400919-byte PAK SHA-256 match the prior
[game benchmark](real-game-benchmark.md). repak release v0.2.3 verified
using published checksum; vendored UE4-DDS-Tools. All overlays are separate,
not installed. Only metrics are published.

## Scaling: identical 60-package subset, target 128

All 53 supported textures were measured; seven were nontexture/unsupported.
These timings use the new fast mip selection/gating and parallel pipeline
before adding the deeper-sidecar retry (which is not needed for the accepted
candidates in this narrow run). Each archived entry was independently
hash-verified; all three Extreme overlays have identical sets of 45 entry
hashes despite nondeterministic container file layout.

| Profile | Prior v0.7 serial (s; prior session) | 4 workers (s) | Savings | Mean SSIM | Mean PSNR dB |
|---|---:|---:|---:|---:|---:|
| Quality | 24.189 | 4.927 | 0.6422% | 0.986946 | 45.9729 |
| Balanced | 25.854 | 7.641 | 7.2252% | 0.968802 | 41.3678 |
| Extreme | 31.443 | 11.858 | 46.4019% | 0.921365 | 36.0697 |
| Maximum (experimental) | — | 11.921 | 51.5398% | 0.906073 | 33.4943 |

Current new algorithm Extreme: 23.941s with one worker, 11.858s with four
(2.02x), 6.924s with eight (3.46x). All three changed exactly 15 textures,
saved 9469952 bytes and had identical changed/unchanged/skipped rows.
Maximum modified 19 and saved 10518528 bytes. No physical VRAM measurement.
Eight workers are opt-in; BC-250 shared RAM default remains at most four.

## Wider exploratory scan

216 cooked packages with .ubulk under WhatNeverWas/Content. Initial
exploratory results discovered missing-sidecar rejections and concatenated
semantic map names (GamesRefl, GramophoneREF2L, etc.). Those preliminary
results are retained in the JSON for audit, not recommended for deployment.
New guards protect reflection, emissive, effects and other semantic data;
a missing .ubulk now triggers a shallower candidate retry, not an unsafe
overlay or silent loss of the measured baseline.

Raw preliminary data: [parallel-scaling-metrics.json](parallel-scaling-metrics.json).
