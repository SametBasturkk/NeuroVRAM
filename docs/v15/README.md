# v0.15 Maximum Coverage

Select **Max+** in the desktop application. This enables adaptive and advanced
processing. Cooked format conversion has its own opt-in. For the CLI use
`--profile maximum --adaptive --advanced`. The manual AES path from
[v0.14](../v14-aes.md) remains available. Originals stay in place. The tool
publishes separate unencrypted overlays after verification.

## Candidate selection and preservation

- The same-format search now tries extra 81.25% and 90.625% sizes and
  independently tests X and Y at 62.5%, 75%, 87.5% and 93.75% with block
  alignment. Axis candidates retain the authored mip count. Normal maps keep
  their angle checks, masks keep binary channel checks, and reconstructed alpha
  must match. A failed cooked resize can retry the earlier search.
- Unknown BGRA8/RGBA8 maps can use the same-format search. Protected UI,
  opacity and lighting fallbacks accept format conversion only with identical
  decoded RGBA at every mip. The serializer can still veto a conversion.
  BC1, BC3, BC4 and BC5 have CPU paths. BC7 input can use existing mips or
  supported retargeting. There is no new BC7 encoder.
- Tightly packed DX10 R8, RG8, RGBA16F and RGBA32F can collapse to a single
  sample only when every mip is the same finite, bit-identical constant and
  the name is eligible. Float values never traverse an 8-bit conversion.
  Other HDR, BC6H and signed BC4/5 data remain unchanged. Typed DDS and
  cube/array extensions are synthetic-test coverage, not verified game formats.
- Complete BC arrays and cubes with one constant mip can retain one block per
  surface after decoded equality checks, keeping face order and count. Multi-mip
  resources retain common exact mip removal. No seam filtering or volume edits.
- Multiple DDS exports are inventoried individually. No shared BuiltData
  rewrites without a validated export-to-object mapping. Virtual texture page
  tables and tiles are preserved. No runtime component.
- Cache keys include optimizer source revisions, semantic policy and fallback
  mode. RAM-limited workers and the existing native AVX2/scalar dispatch are
  reused. Worker count is a ceiling. Cache hits reuse verified group results,
  with overlay readback on publication.

## Reproduction

Use the official What Never Was Linux v1.0.4 PAK (UE4.21). Run the following
with the bundled repak on PATH in a clean cache for each revision. Reference
revision is 3990a7f. Choose separate, previously unused output directories.

```sh
NEUROVRAM_CACHE_DIR=/tmp/nv-cache-15 python scripts/benchmark_game.py "$PAK" current \
  --ue-version 4.21 --max-size 64 --workers 4 --profiles maximum \
  --allow-cooked-bc1 --adaptive --advanced --asset-regex '^WhatNeverWas/Content/'
python scripts/coverage_report.py reference current reports
```

The CSVs contain measurements and decisions only. The semantic column is a
filename/format heuristic. Channel ranges are decoded per authored mip in RGBA
order. The serializer's main class is a diagnostic label. It does not imply
that a texture referenced elsewhere is embedded in the group.

## UE5.0

The pinned MIT T_Worm_D asset in generated [plain](final-plain.json) and
[encrypted](final-encrypted.json) containers saved 32,768 bytes per run with
one and two workers. Second runs reused the cache. All
[six derived scenarios](final-six.json) passed Retoc verification and DDS
readback. No game executable was run. No GPU was exposed, so physical VRAM,
frame rate and in-engine appearance are unmeasured.

## What Never Was results

[Reference](reference.json) 86/289, 31,757,728 bytes saved (25.2331%).
[Max+](current.json) 123/289, 39,469,816 bytes saved (31.3607%).
SSIM 0.94786 and PSNR 35.497 dB on the changed set. All original 86
still saved at least as many bytes. All 123 replacements passed readback.
Four workers took 223.94 s versus 152.93 s on the reference. Runs shared
resources with other tests. A [warm subset](warm-subset.json) reproduced
all 39 group results. See [decisions](groups.csv), [mip data](mips.csv)
and [multi-export inventory](exports.csv). 783 groups yielded no texture.
The two shared packages contain 108 exports outside the comparison denominator.
One R8 header lacked the expected pitch flag. All 108 were preserved.
