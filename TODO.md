# NeuroVRAM development backlog

Audit baseline: `a0c41cf` (v0.9.0), 2026-12-16. This is a proposed
engineering roadmap, not a claim that uncompleted work has been implemented.
Priorities: P0 = release blocker, P1 = next high-value work, P2 = expansion.
Keep the optimizer offline, CPU-only and non-destructive. No runtime
injection, drivers, decryption or signature bypass. Use authorized offline
game/mod targets only and do not redistribute game data.

## Verified baseline

- [x] DDS BCn handling; quality-gated mip removal, BGRA8/RGBA8 conversion,
  BC1 opaque/binary alpha, BC3, and restricted BC4/BC5 conversions.
- [x] Legacy cooked texture serialization and exact DDS re-export; changed-only
  PAK overlay packing and entry hash readback.
- [x] Real What Never Was (UE 4.21) benchmark: 3,586 archive entries, 1,074
  cooked candidates, 289 measured textures, 785 skipped candidates (including
  non-textures). Maximum: 47 changed, 23.379 MiB / 19.478% measured payload
  saved; mean changed-texture SSIM 0.922342, PSNR 35.6907 dB.
- [x] Original PAK SHA-256 unchanged; all four profiles reproduced in the
  instrumented regression; seven synthetic conversion fixtures verified.
- [x] Bounded PAK and IoStore worker evaluation, RAM-aware heuristics,
  in-process LRU and NumPy vectorized operations; compiled repak/retoc bundle.
- [x] Local suite: 82 tests, 79 pass, 3 skip with native tools available;
  GitHub Tests workflow passed on baseline. Native package archive built
  and metadata checked; native CachyOS install has not been verified.

See [benchmark report](docs/adaptive-benchmark.md) and
[regression metrics](docs/adaptive-regression-metrics.json). Payload bytes are
not measured GPU residency; neither SSIM nor repak verification proves that a
game renders correctly. No physical VRAM/FPS benefit has been established.

## P0 - establish compatibility and safety (0.9.x)

- [ ] **P0-01 Real game launch and rollback on BC-250.** Use an isolated
  What Never Was installation with its permitted mod workflow. Test baseline
  and all four overlays, load the same save/scene, check textures/materials,
  startup/crashes/logs, and remove only NeuroVRAM-created files. Original
  archive SHA-256 and restoration must match exactly. No multiplayer/anti-cheat.
- [ ] **P0-02 Physical GPU and UMA benchmark.** Record baseline and optimized
  repeated runs on CachyOS AMD BC-250, with fixed resolution, graphics,
  streaming pool, camera route and warm-up; capture driver-reported VRAM/GTT,
  system RAM, frame times and FPS (external read-only monitors, not runtime
  hooks). Report medians/ranges, residency versus payload, and no-gain cases.
- [ ] **P0-03 Real UE5 IoStore validation.** Acquire a legally available
  unencrypted UE5 fixture/project or game, confirm UE version; exercise real
  retoc to-legacy/to-zen, package IDs, mount priority, script objects,
  byte-identical DDS round trip and game launch. Start same-format mip only;
  leave format retargeting disabled until metadata is proven correct. Add
  repeatable native-tool integration tests for supported UE5 versions.
- [ ] **P0-04 Native Arch/CachyOS release.** Build in an Arch-based clean
  environment, install/uninstall with pacman, test GUI under KDE Wayland/XWayland,
  validate dependencies, bundled tools and CLI entry points. Signed release
  artifacts/checksums and package workflow status; no runtime downloads.
- [ ] **P0-05 Fail closed and transactional outputs.** Add malicious/truncated
  DDS/PAK/IoStore fixtures, symlink/race, duplicate, split-sidecar, huge expansion,
  disk-full, cancellation and worker-crash tests. Preflight disk budget and
  enforce extraction caps before/during extraction, not just afterwards.
  Mark incomplete multi-archive sessions clearly; never publish an incomplete
  archive/group, overwrite original files, or modify signed/encrypted content.
- [ ] **P0-06 Documentation and reproducibility.** Correct README 0.8 heading,
  obsolete no-Rust and no-BC4/BC5 statements, distinguish default and opt-in
  conversions and built tool vs real game verification. Keep full-game
  regression command, exact versions/hashes and coverage/skip counts current.

## P1 - maximize useful savings and usability (0.10)

- [ ] **P1-01 Coverage audit.** Classify the 785 skipped candidates into
  non-texture, unsupported format/container, sidecar layout, size limit and
  true failure. Do not treat every skipped package as a texture. Rank actual
  missed texture payload by bytes and tackle largest safe supported groups.
- [ ] **P1-02 Semantic metadata.** Read confirmed UTexture2D properties
  (compression settings, sRGB, LOD group, texture addressing, dimensions,
  streaming/virtual texture state) and material channel usage where available.
  Replace filename-only guesses with explicit evidence; otherwise retain.
- [ ] **P1-03 Texture quality.** Add linear-light/sRGB-aware comparison, edge
  and local worst-region metrics, normal angular percentiles and material
  per-channel gates, alpha coverage/cutout preservation. Validate rendered
  scenes and thin features; keep strict defaults, exact required alpha.
- [ ] **P1-04 Encoding/search.** Evaluate higher-quality CPU BC1/3/4/5
  encoders (permissive licenses) and BC7 candidate support for raw/BC3 where
  useful; choose smallest safe format with identical shader semantics.
  Consider BC4/BC5 packed-channel conversions only with proven consumers.
  Handle signed formats, mip generation and nonstandard dimensions in
  separate tested paths. Never claim BC7->BC7 re-encoding saves fixed payload.
- [ ] **P1-05 Native SIMD and BC-250 performance.** Profile decode, candidate
  scoring, subprocess extraction and verification. Add native SIMD kernels
  with runtime CPU dispatch/fallback where measured beneficial (not just
  NumPy SIMD), and reuse decode/encoder work across candidates.
- [ ] **P1-06 Parallelism and RAM.** Repeat 1/2/4/6/8-worker runs on identical
  inputs with cold/warm caches; report throughput, peak RSS/PSS and temp disk,
  and assert identical outputs. Parallelize loose DDS/cooked paths, investigate
  efficient batch extraction and per-asset memory estimates; cap in-flight
  bytes/work, avoid oversubscription on BC-250, keep ordered verification.
- [ ] **P1-07 Persistent analysis cache/resume.** Version keys by source
  hash, serializer/encoder, profile, semantics and dimensions; bounded disk
  metadata/cache, corruption detection, eviction, invalidation and resume
  after cancellation. No game-source mutation; revalidate cached outputs.
- [ ] **P1-08 Simple game-path GUI.** Detect archives/engine/version from
  reliable metadata, show confidence and manual override; one-click analyze
  then optimize to separate output. Clear progress/ETA, skip reasons, quality
  profile comparison, texture previews, log export and cancel/resume.
- [ ] **P1-09 Safe optional mod management.** Only after P0 launch tests:
  support installation via documented game-specific mod locations, original
  hash/backup manifest, patch priority check and removal of managed overlay.
  Keep explicit opt-in; never overwrite original game files.
- [ ] **P1-10 Budget-driven optimization.** Rank by actual eligible savings,
  quality and scene importance; user selects texture payload budget rather
  than only max size. Report attainable budget vs estimated total; preserve
  critical textures, show per-format/per-game savings and coverage.

## P2 - broaden verified support (1.0 and later)

- [ ] **P2-01 Compatibility matrix.** Test several legal UE4/UE5 releases and
  engine versions, large PAKs, mixed/multi-PAK sidecars, supported compression
  methods and multi-container priorities. Expand multipart IoStore only
  after correct metadata/round-trip verification.
- [ ] **P2-02 Other game engines.** Assess Unity asset bundles and other
  documented/licensed formats via separate adapters; no arbitrary archive
  patching. Preserve asset references, format metadata and original bytes.
- [ ] **P2-03 Advanced quality.** Explore offline perceptual models/texture
  statistics and better semantic importance estimates with repeatable
  rendered A/B comparisons. No custom neural texture codec requiring game
  shader/decoder/runtime changes.
- [ ] **P2-04 Release hardening.** Reproducible native builds with dependency
  pinning, license/SBOM review, CI smoke tests, regression tolerances,
  performance baselines, upgrade/migration and user documentation.

## Release gates

- **0.9.x:** P0 launch/rollback and physical BC-250 report; native package
  smoke test; real UE5 verification or prominently mark it experimental.
- **0.10:** controlled performance data, real skipped-texture coverage
  improvements, metadata-safe optimization and easy game-path workflow.
- **1.0:** multiple tested games/engines with a documented compatibility
  matrix, reliable installation/rollback and reproducible signed builds.

Do not promise a target saving or universal compatibility. Each new
optimization requires a verified payload calculation, per-texture quality
checks, exact serializer/archive round trip and original integrity checks.

## v0.10 advanced optimization implementation

- [x] Opt-in exact constant, intermediate-resolution and hybrid BCn
  resampling candidates for loose DDS and selected legacy cooked assets.
- [x] Vectorized opaque BC1 endpoint refinement fallback and per-PAK
  payload savings target, wired into GUI and CLI.
- [x] Restricted red-only BC3/BC7 to BC4 candidate (BC3 real serializer fixture; BC7 fixture pending).
- [x] Coverage audit and real PAK minimum-savings subset test.
- [ ] Real BC-250 rendering/VRAM validation; material metadata evidence,
  HDR BC6H/BC7 encoders, native SIMD and persistent cache remain open.
- [ ] Real UE5 IoStore support and advanced format/size retargeting remain
  unverified and disabled.

## v0.11 progress (2026-12-16)

- [x] P1-07 persistent private checksummed LRU cache including full cooked
  sidecar groups; corruption, invalidation, source separation and eviction tests.
- [x] P1-05 native AVX2 exact pixel-error kernel with runtime scalar/Numpy fallback.
- [x] P1-06 BC-250 RAM reserve and bounded Retoc Rayon pool, with verified output.
- [x] P0-03 same-format genuine UE5.0 cooked fixture through actual Retoc
  pack/extract/repack, composite priority and exact DDS re-export.
- [ ] P0-03 remaining: launch a shipping UE5 game, test UE5.1–5.4 and multiple
  real assets, validate format changes and advanced candidates before enabling.
- [ ] P0-01/P0-02: physical BC-250 VRAM, UMA, FPS and game launch regression.
- [ ] P0-04: native CachyOS install/uninstall (artifact built on Linux host).
- HDR is intentionally out of scope. No runtime integration.

## v0.12 progress

- [x] Experimental UE5.0 IoStore BC3/BC7 -> BC1/BC4, BGRA8 -> BC5, and
  adaptive intermediate resolution on genuine cooked metadata with derived payloads.
- [x] Native unsigned BC1/3/4/5 candidate encoder, AVX2 and scalar parity.
- [x] Immutable mip views, aggregate group limits, weighted IoStore dispatch,
  completed-group resume checkpoint and tests.
- [ ] Real full UE5 game launch and other UE5 versions, production asset coverage.
- [ ] End-to-end zero-copy (external serializers still copy); true physical
  VRAM and FPS measurements on AMD BC-250; native CachyOS install/uninstall.
- [ ] Quality improvement with stronger BC endpoint optimization; not HDR.

## v0.13 coverage follow-up
- [x] Additional same-format fine resolution steps, channel and binary-mask gates.
- [x] Exact/one-LSB all-mip BC3 and raw retarget policy for unconfirmed maps (opt-in Maximum).
- [x] Per-reason coverage and residual payload reporting.
- [ ] Real game launch/VRAM comparison on BC-250.
- [ ] Safely support multi-export cooked assets (e.g. built-data), real cooked array/cube
      surfaces and virtual textures; do not rewrite them without independent validation.
- [ ] Improve difficult normal-map encoders/resampling without loosening angular gates.

- [x] Strict 2D-array/cube DDS and exact common mip reduction, per-face gate.
- [x] Detect unsupported virtual-texture serializer layout; preserve source.
- [x] Verify array/cube payload order through independent vendored DDS reader.
- [ ] Real cooked UE array/cube fixture and virtual texture tile/page-table
      optimizer (no unsafe write enabled for unrecognized virtual data).
## v0.17 targeted work

- [x] CPU BC7 mode 5 and independent alpha indices
- [x] Maximum Coverage DDS and cooked validation
- [x] Audit 108 shared exports and replay remaining BGRA8 textures
- [x] Targeted regression tests and package

BC7 mode 5 uses exact decoded RGBA only. UE5 fixture saved 262,116 bytes. No additional savings on 31 remaining BGRA8 or 108 shared exports.

## v0.17.1

- [x] BC5 independent channel selection, finer X/Y steps and original mip tails.
- [x] What Never Was Max+ 64, unchanged normal maps up to 1024 wide. 3/5 passed vs 0/5 on v0.17.0, 22 KiB saved, min SSIM 0.99833. PAK and six UE5 fixture checks passed. No GPU measurement.

## v0.18

- [x] Vendored rgbcx and scalar bc7enc; threaded callers, optional native library, cache fingerprint, unchanged quality gates.
- [x] Retest 31 BGRA8: unchanged. Five BC5 normals: 31,232 bytes saved vs 22,528 on v0.17.1. PAK verified, minimum SSIM 0.99833.
- [x] Review 108 shared exports: 53 BC1, 53 BC3, 1 R8, 1 BGRA8. None passed existing atlas mip preflight. Preserve.
- [x] Short regressions and six UE5 round trips.
- [ ] BC7E ISPC, CUE4Parse shader/channel proof, KTexComp BC6H: toolchains unavailable. Preserve HDR and unproven channels.

## v0.19

- [x] stb SIMD Mitchell/Catmull-Rom, RGB-independent alternative filters and bounded residual correction.
- [x] BC7 exact solid RGB endpoints and per-block channel rotations.
- [x] Short regression: 21 tests. All 256 solid RGB values and rotated component fixture exact.
- [x] Real replay: 31 BGRA8, six packed maps unchanged; five BC5 maps retained v0.18 savings (31,232 bytes).
- [x] One large and two previously rejected normal maps also unchanged. Six UE5 IoStore cases and a new exact UE5 BGRA-to-BC7 cooked fixture (262,116 bytes saved) passed. No additional real-game savings verified.

## v0.20

- [x] CVTT SSE2 and portable BC7E candidates; all existing quality gates unchanged.
- [x] Shared export class inventory, exact standard Texture2D retarget using an existing FName, atomic validation. Synthetic transaction and damaged sibling rejection.
- [x] What Never Was: BC5 sample 86,656 B vs 31,232 B; 31 BGRA8 unchanged. 108 exports: 106 lightmaps, 2 shadowmaps, both packages no-op validated; preserved atlas metadata/layout. Actual shared mutation unverified.
- [x] 51 targeted tests and six UE5 cases. No full game or GPU measurement.
