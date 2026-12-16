# Experimental cooked BC3/BC7 to BC1

## Original game

What Never Was Linux v1.0.4, Unreal 4.21, official free distribution,
542,400,919-byte PAK. SHA-256 before and after every run:
`df9cb181d1e418d74524129eebc30062100eeadc13ff7c45d76818243faa2185`.
Repak v0.2.3 Linux release; bundled modified Python UE4-DDS-Tools.
No GPU or runtime game launch was available. All memory figures are
compressed DDS payloads across exported textures, not resident VRAM.

| Maximum profile | Previous mip-only | BC1 enabled + mip | BC1 only |
| --- | ---: | ---: | ---: |
| Workers | 8 | 8 | 4 |
| Target | 64 | 64 | 8192 |
| Textures measured | 247 | 247 | 247 |
| Changed / verified | 33 | 33 | 0 |
| Format conversions | 0 | 0 | 0 |
| Payload before (B) | 89137808 | 89137808 | 89137808 |
| Payload after (B) | 74670736 | 74670736 | 89137808 |
| Saved (B) | 14467072 | 14467072 | 0 |
| Saved (%) | 16.23 | 16.23 | 0 |
| Mean changed SSIM | 0.912309 | 0.912309 | N/A |
| Mean changed PSNR (dB) | 34.0787 | 34.0787 | N/A |
| Time (s) | 44.517 | 46.132 | 46.877 |
| Verified overlay | yes | yes | no output required |

3586 PAK entries, 1074 cooked candidates, 827 skipped; 126 BC1, 69 BC3,
52 BC5 among measured textures and no original BC7. Of the 69 BC3,
47 were protected or did not have a confirmed color-like name, and 22
explicit color candidates had non-opaque alpha in at least one source mip.
Therefore all original BC3 assets were rejected for format conversion.
No additional savings are claimed on this game. No alpha was discarded.
The original game is not redistributed. The mip-only comparison is the
previous parallel benchmark (not a simultaneous timing control).
See [combined](cooked-bc1-game-metrics.json) and [conversion-only](cooked-bc1-only-metrics.json).

## Positive controlled cooked test

Extracted the game's BookDIFFUSE package group as a serializer template,
replaced the pixel payloads with synthetic opaque 512x512 images (10 mips),
and created a temporary six-entry PAK with separate BC3 and BC7 test
packages. The BC7 data uses valid synthetic mode-6 blocks. These pixels
are not the original art. Both passed the real serializer, name-map and
property preservation checks, DDS byte round-trip, and repak overlay
entry/hash verification. Each kept all dimensions, mips, and sidecars.

| Source | Output | Before | After | Saved | SSIM | PSNR (dB) |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| BC3 | BC1 | 349552 B | 174776 B | 50% | 1.000000 | 99 (exact cap) |
| BC7 | BC1 | 349552 B | 174776 B | 50% | 0.999086 | 38.1308 |

Balanced profile, 2 workers, 1.474 seconds for optimize/repack/verify.
Exact alpha on both. Original game and fixture PAK hashes unchanged.
See [controlled metrics](cooked-bc1-fixture-metrics.json).
No fixture packages or original game pixels are published.

## Reproduce

```sh
python scripts/benchmark_game.py "$PAK" /tmp/neuro-bc1-full \
    --ue-version 4.21 --max-size 64 --profiles maximum --workers 8 \
    --asset-regex '^WhatNeverWas/Content/' --allow-cooked-bc1
python scripts/benchmark_game.py "$PAK" /tmp/neuro-bc1-only \
    --ue-version 4.21 --max-size 8192 --profiles maximum --workers 4 \
    --asset-regex '^WhatNeverWas/Content/' --allow-cooked-bc1 --allow-no-changes
python scripts/test_cooked_bc1.py "$PAK" --output /tmp/neuro-bc1-fixture.json
python -m unittest discover -s tests -v
```

The positive test is reproducible with the official game, bundled tools,
and a repak executable resolved by the normal toolchain. Unit tests include
opt-in, BC7 decoding, alpha in lower mips, semantic exclusions, fallback
and PAK verification. 70 tests ran; 66 passed and four were skipped
(external samples/display unavailable). No Unreal runtime compatibility,
native UE5 BC7 artwork conversion, IoStore format conversion, or physical
BC-250 VRAM reductions have been established.
