# NeuroVRAM v0.16

Select **Max+** for adaptive and advanced candidates. Cooked format conversion
remains opt-in. The manual AES workflow, private stdin transport and separate
unencrypted overlay are unchanged. No runtime component.

## Search and verification

- Extra X or Y ratios of 50%, 68.75%, 81.25% and 96.875%, plus additional
  isotropic steps. Some previously accepted intermediate candidates compete
  with smaller ones. If serialization fails the search retries the v0.15
  schedule before trying the older fallback.
- For eligible opaque surfaces up to 1024 on the longest candidate axis,
  the search can combine complete BC1/3/4/5 blocks from the Pillow and
  native encoders. It minimizes decoded squared RGBA error per block.
  AVX2 with scalar edges, full scalar and NumPy paths score visible pixels.
  The finished image still has to pass the original mip and semantic gates.
  No new BC7 encoder.
- The PAK queue reserves estimated working space per job with extra headroom
  for BuiltData. A lone job can still run under pressure. Cache timestamp
  writes are coalesced for one minute. Checksums are checked on every hit.
- HDR retains the v0.15 finite bit-exact constant path for typed float DDS.
  Nonconstant HDR and BC6H are preserved. Virtual texture flags produce
  explicit skips with input size and zero modified tiles. No page-table edits.
- [Shared export audit](shared.json) covers 61 Attic and 47 MainMenu exports.
  53 BC3, 53 BC1, one BGRA8 and one R8 total 175,305,457 payload bytes outside
  the 289-texture comparison. R8 needed an inventory-only pitch flag fix.
  Both real packages passed serializer validation. Reinjecting unchanged
  textures reproduced every DDS byte but did not reproduce identical package
  bytes. Both groups remain excluded from the patch.
- [Plain](plain.json) and [encrypted](encrypted.json) UE5.0 Retoc fixtures
  passed with one and two workers. [Six derived cases](six.json) passed.
  Single-mip savings increased from 19,968 to 24,576 bytes. These use an MIT
  sample and generated containers. No engine launch or physical VRAM test.

## Reproduce

Use the same official What Never Was Linux v1.0.4 archive and command as
[v0.15](../v15/README.md), with a new output folder and empty cache. To
reproduce the separate no-op export audit with bundled repak on PATH:

    python scripts/audit_exports.py "$PAK" shared.json --ue-version 4.21 --prefix WhatNeverWas/Content/
