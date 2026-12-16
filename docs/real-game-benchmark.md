# Game benchmark evidence — 2026-12-16

## First attempt

Random Game (official free Linux build, 144 MB), UE 4.25 at the September
2020 source revision. CI run
[49901264581](https://github.com/SametBasturkk/NeuroVRAM/actions/runs/49901264581)
downloaded the previously verified pacman tool bundle and ran its repak.
The official itch.io server responded HTTP 429 before any game download.
No game metrics or game PAK round trip were obtained in this attempt.
The automated alternative is the publicly published
[Shooter Game Linux benchmark v1.3](https://github.com/cqcallaw/shootergame/releases/tag/benchmark-v1.3),
UE 4.26.0. No game files or generated overlays are uploaded.

## Independent local actual cooked-asset regression

UE5.0 T_Worm_D from Matya-Uasset-Samples (not a full game PAK), BC1,
256×256, existing mip chain, target cap 64, local CPU; export, validate,
inject, re-export and byte-exact mip chain comparison for accepted edits.

| Profile | Before bytes | After bytes | Saved bytes | SSIM | PSNR dB | Elapsed s | Cooked round trip |
|---|---:|---:|---:|---:|---:|---:|---|
| Quality | 43704 | 43704 | 0 | — | — | 0.173 | no change |
| Balanced | 43704 | 10936 | 32768 | 0.950159 | 35.830839 | 0.601 | verified |
| Extreme | 43704 | 10936 | 32768 | 0.950159 | 35.830839 | 0.603 | verified |

Original .uasset SHA-256:
1f5200a94e34cd07d2824408455138dbb314abd087489842ca282b33896439c2.
Both accepted profiles retain 128×128 BC1 with exact alpha, 74.97%
potential texture payload reduction. No GPU device (/dev/dri) available;
physical VRAM, performance and game launching are not verified.

## Actual downloaded Linux archives (local)

- Random Game ZIP SHA-256 `25b9447089b5abdc98a9bfc7d9e9262cee7eae16cc2f721cc20fe7c3e8ce5c6c`.
  PAK: 123891712 bytes, SHA-256 `308f37f71325d31c52a9516887191b4ca76f57f68f33e415ea988e043f2be77f`.
  Real V9 frozen index flag is set; repak v0.2.3 incorrectly reported zero files.
  Added a fail-closed check in the adapter and vendored reader; true frozen index
  deserialization is not yet implemented.
- Shooter Game Linux v1.3 (UE 4.26) archive SHA-256
  `aebfee6efbafd94adc5327cd277c45ed2c7c615ad5580c5a6cd6b54fe27c9012`.
  PAK: 892376271 bytes, SHA-256 `20fdc88ca5de33642f7037fcc9c18534eafdb3f984404e38267ce56dcf9a66bb`.
  Signed and encrypted V11 index. No signature or encryption bypass attempted.
- What Never Was Linux v1.0.4 (official free release:
  https://ackehallgren.itch.io/whatneverwas), ZIP SHA-256
  `56ad31d1ea014b707d3521231fdd1960632af6245fc63a875f00b75973d8cdb3`.
  PAK: 542400919 bytes, SHA-256 `df9cb181d1e418d74524129eebc30062100eeadc13ff7c45d76818243faa2185`.
  V7, unencrypted, 3586 entries, engine release 4.21 confirmed from
  UTF-16 strings embedded in the shipping executable (not executed).

Separate true-repak fixture regression: packed the real UE5.0 T_Worm_D sidecars
into a new fixture PAK and ran the entire benchmark CLI. Both Balanced and
Extreme repacked and byte-verified 12658-byte overlays, source PAK SHA-256
unchanged. Raw metrics in `cooked-pak-fixture-metrics.json`. This is a
test-generated archive, not a downloaded original game archive.

## Successful real-game PAK benchmark: What Never Was

Local Linux CPU, official unmodified game PAK, release repak v0.2.3
(downloaded from upstream and verified against its published SHA-256),
vendored UE4-DDS-Tools. Scope was a deterministic, filename-selected
subset of the Attic props: diffuse, albedo or basecolor candidates.
Target 128 pixels, quality gates may retain larger mips. Each profile
examined the same 60 cooked packages; 53 supported exported textures were
measured, seven packages were not supported textures and were excluded.
Payload denominator: 20408536 bytes (19.463 MiB), including unchanged
and protected candidates. Metrics are arithmetic means of changed textures.

| Profile | Changed | Before bytes | After bytes | Saved bytes | Saved % | SSIM | PSNR dB | Seconds | Overlay bytes | Repack verified |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| Quality | 1 | 20408536 | 20277464 | 131072 | 0.6422 | 0.986946 | 45.9729 | 24.189 | 45554 | yes |
| Balanced | 5 | 20408536 | 18933976 | 1474560 | 7.2252 | 0.968802 | 41.3678 | 25.854 | 456864 | yes |
| Extreme | 15 | 20408536 | 10938584 | 9469952 | 46.4019 | 0.921365 | 36.0697 | 31.443 | 2091111 | yes |

All changed groups passed same-format and sidecar validation, exact
re-exported mip payload comparison, and repak extraction/hash verification.
The complete input game PAK SHA-256 stayed identical before and after
all three runs. The game was not executed: no /dev/dri GPU was exposed.
No actual VRAM allocations, gameplay or image-in-scene tests were measured.
The percentages only apply to this selected 53-texture population, not the
entire game or all GPU memory. The tool generates separate patch PAKs,
not a rewritten complete game installation. No original or modified
game asset bytes were committed or uploaded.

First 512-pixel target pilot: 13 packages from Books, Carpet, Cello, Chair,
11 supported textures (3845032 bytes), no accepted changes in any profile,
elapsed 2.867/2.824/2.880 seconds (Quality/Balanced/Extreme).

Reproduction using official download and the same scope:

```sh
python -m pip install -r requirements.txt requests beautifulsoup4
python scripts/download_random_game.py game-download --page https://ackehallgren.itch.io/whatneverwas --filename 'WhatNeverWas - Linux - v1.0.4.zip'
pak=$(find game-download/original -iname 'WhatNeverWas-LinuxNoEditor.pak' -print -quit)
python scripts/benchmark_game.py "$pak" benchmark-results --ue-version 4.21 --max-size 128 --asset-regex '^WhatNeverWas/Content/Attic/Props/[^/]+/(?:[^/]+/)*[^/]*(?:diffuse|albedo|basecolor)[^/]*\.uasset$'
```

Raw result: [summary](what-never-was-metrics.json) and
[changed/skip detail](what-never-was-details.json). The external downloads
can be rate-limited, so the game benchmark GitHub workflow is manual;
the regular package and regression workflows remain automatic.
