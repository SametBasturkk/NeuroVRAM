# v0.13 Maximum Texture Coverage

## Scope and safeguards
Offline CPU-only. No HDR, Vulkan, shader or runtime injection. Original
archives are read-only; generated overlays undergo independent readback.
New coverage is opt-in via Maximum + adaptive + advanced. Format retarget
also requires the existing cooked conversion opt-in.

- Same-format detailed-resolution search adds 87.5%, 93.75%, 96.875%
  candidate sizes, and checks authored mips independently.
- Generic textures retain format; packed maps additionally use channel
  error/outlier limits and preserve discrete binary channels exactly.
  Normal maps retain the previous angular guards.
- Source alpha is exact, including for new nonopaque resampling. Both
  hidden RGB and all alpha samples are checked.
- Unknown BC3 to BC1 and raw to BC1/BC3 retargeting require every mip
  to pass decoded max RGB error 1 and exact alpha (binary or opaque BC3).
  The additional raw candidate requires max RGB error 8, channel PSNR
  >=40 dB, SSIM >=0.98, and exact alpha per mip. Protected resources
  (UI, opacity, height, lightmap/emission, etc.) remain excluded.
- Complete DDS arrays/cubes use exact common mip removal only; preserve
  surface order, type, format and dimensions relation. No arbitrary
  cube seam resampling, volume textures or unsupported virtual tiles.
  Virtual serializer rejection is identified explicitly, not rewritten.

## What Never Was (official free Linux UE4.21)
ZIP SHA256: 56ad31d1ea014b707d3521231fdd1960632af6245fc63a875f00b75973d8cdb3.
Source PAK SHA256: df9cb181d1e418d74524129eebc30062100eeadc13ff7c45d76818243faa2185.
Same Maximum profile, 64 target, 2 workers, original asset filter,
adaptive/advanced/opt-in cooked conversion; no physical GPU.

Historical v0.12: 61/289 changed, 27,584,624 bytes saved (21.9173%).
Historical v0.13 initial: 82/289, 31,702,448 bytes (25.1891%), SSIM .936717.
[Initial saved result](v13-initial-cold.json).
Expanded pre-alpha v0.13 run: 85/289, 31,755,408 bytes (25.2312%),
SSIM .938262; 85 cooked groups and overlay verified, source hash unchanged.
[Expanded pre-alpha result](v13-expanded-cold.json).

## UE5 IoStore and resource validation
MIT sample T_Worm_D from the pinned Matya-Uasset-Samples UE5.0 fixture:
actual Retoc round-trip and six derived format/resolution regression
scenarios passed. [Original fixture](v13-real-iostore.json),
[derived scenarios](v13-iostore-regression.json).
Array/cube tests use synthetic DDS (DX10 arrays, legacy and DX10 cubes,
cube arrays), plus independent vendored DDS load/save and mock cooked
round-trip. They do not demonstrate actual engine launch or shipping
cooked array/cube compatibility. Virtual textures remain unmodified.

## Independent replay of the initial result
The first v0.13 algorithm was reconstructed from the v0.12 bundle and the
recorded coverage-only changes, then run on the same source with two workers.
Exactly reproduced **82 changed**, **31,702,448 bytes / 25.1891303%**,
SSIM 0.9367169, PSNR 35.497015 dB, and 9,793,507-byte verified overlay.
The original hash was unchanged. Timing 223.238 s was measured concurrently
with the final candidate run, so it is not a clean timing comparison.
[Replay JSON](v13-initial-replay.json).
