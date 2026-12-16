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

## Final broader bulk scan — 8 workers, 64-pixel target

The finalized fallback/protection code evaluated 216 packages; 214 exported
texture payloads are included in **every** profile (82088448 bytes, 78.29
MiB). Two multi-texture packages were skipped consistently.
Means refer to changed textures only.

| Profile | Changed | Saved bytes | Saved % | Mean SSIM | Mean PSNR dB | Time (s) | Sidecar retry attempts |
|---|---:|---:|---:|---:|---:|---:|---:|
| Quality | 4 | 1474560 | 1.7963 | 0.991060 | 44.3841 | 10.643 | 0 |
| Balanced | 10 | 3080192 | 3.7523 | 0.971939 | 40.9499 | 12.860 | 2 |
| Extreme | 24 | 11943936 | 14.5501 | 0.931368 | 36.6157 | 19.272 | 7 |
| Maximum | 33 | 14467072 | 17.6238 | 0.912309 | 34.0787 | 20.660 | 13 |

The final audit also protects filenames ending in Op (possible opacity map).
All four overlays were written separately and repak verified the complete
entry sets and hashes. The Maximum profile saves 3784704 more payload bytes
than the guarded pre-fallback Maximum run, while the denominator is now
consistent. The exact source PAK SHA-256 remained unchanged:
`df9cb181d1e418d74524129eebc30062100eeadc13ff7c45d76818243faa2185`.
No runtime or GPU integration. Payload reduction does not establish physical
VRAM reduction or game compatibility.

[Bulk summary](parallel-bulk-metrics.json) · [Bulk detail](parallel-bulk-details.json).

## Final scan of all project content cooked packages

Maximum, 8 workers, target 64, all packages under WhatNeverWas/Content
(not Engine/Content): 1074 attempted, 247 measurable texture payloads
(89137808 bytes = 85.01 MiB), 783 packages not supported textures,
42 unsupported BC formats, 2 multiple-texture exports. Of measured textures,
33 changed and 214 stayed unchanged, including protected maps. Payload after:
74670736 bytes = 71.21 MiB; saved 14467072 bytes = 13.80 MiB
(**16.2300%**), mean SSIM 0.912309, PSNR 34.0787 dB. Runtime 44.517 s.
13 sidecar fallback attempts. New overlay 1974912 bytes; every one of its
99 entries was verified, and the full-content and bulk-only Maximum
overlays had identical entry hashes. Original PAK SHA-256 unchanged.
Physical VRAM, performance, and game launch remain untested.

Reproduction (local official downloaded PAK, trusted repak binary on PATH):

```sh
python scripts/benchmark_game.py /path/to/WhatNeverWas-LinuxNoEditor.pak /separate/new-output \
  --ue-version 4.21 --max-size 64 --workers 8 --profiles maximum \
  --asset-regex '^WhatNeverWas/Content/'
```

[Full-content raw summary](parallel-full-game-metrics.json).

### Automated tests

64 tests, 62 passed locally with the actual repak binary and the official
UE5.0 cooked regression sample; two skipped (X11 unavailable locally,
real IoStore fixture/retoc unavailable). GitHub Tests workflow
[49908204951](https://github.com/SametBasturkk/NeuroVRAM/actions/runs/49908204951)
passed the 0.8 implementation before the last opacity-name protection,
including live Tk smoke test (61 passed / 3 skipped on that runner).
Regression coverage includes bounded execution, deterministic results,
cancellation and extraction failures without publication, sidecar fallback,
unknown sidecar rejection and exact alpha quality gates.
