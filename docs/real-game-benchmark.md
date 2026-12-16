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
