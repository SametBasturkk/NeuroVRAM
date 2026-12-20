# NeuroVRAM 0.22.0 — BC-250 offline texture optimizer

Linux/CachyOS CPU-only experimental optimizer for reducing potential GPU texture payload on AMD BC-250 and other hardware. No Vulkan, drivers, shader injection, Intel TSNC decoder or runtime component. Supports loose DDS and selected legacy cooked PAKs, with experimental IoStore support; not arbitrary packed assets.
See [manual AES-256 and tested limits](docs/v14-aes.md) for encrypted inputs. Older examples assume no key.
**v0.21 Maximum Coverage.** Select Max+ for adaptive and advanced candidates. Format changes remain separately opt-in. See [v0.21 measurements and limits](docs/v21/README.md).
Optional vendored rgbcx/BC7 encoder candidates use the existing quality gates.

**v0.22 reader preview:** Repak fallback to a read-only CUE4Parse helper, Wukong-style footer probe, optional local .usmap metadata and Oodle library. Signed PAKs remain non-writable. See [verification status](docs/v22.md).

## Single package for CachyOS / Arch Linux

The repository now contains pinned source copies of repak, retoc, UE4-DDS-Tools,
jmap and ser-hex under `vendor/`. No separate tool installations are necessary
**after building the bundled package**. The desktop detects packaged binaries
and the cooked texture serializer automatically. Select only the game path,
quality preset and, where required, the exact Unreal version and IoStore
texture filter.

Build/install from source (one Arch package):

```sh
git clone https://github.com/SametBasturkk/NeuroVRAM.git
cd NeuroVRAM
sudo pacman -S --needed base-devel rust dotnet-sdk
makepkg -Csi
neurovram
```

`makepkg` resolves Python/Tk/Numpy/Pillow system dependencies through pacman;
it compiles the two Rust CLIs from local vendored sources and packages them
with the application. Cargo needs registry access at **build time**; no
separate repak/retoc install or runtime network downloads are needed.

The [Build CachyOS package workflow](https://github.com/SametBasturkk/NeuroVRAM/actions/workflows/package.yml)
is configured to produce a single `neurovram-0.22.0-1-x86_64.pkg.tar.zst` artifact
on GitHub Actions after a successful push build. The hosted Linux runner builds native tools and assembles pacman metadata; native Arch users can instead use PKGBUILD. Download the artifact and
extract the package, then install with `sudo pacman -U /path/to/neurovram-0.22.0-1-x86_64.pkg.tar.zst`.
Only a successful workflow run means a compiled package is available. Native AVX2 library was compiled and the v0.12 local package uses the unchanged, previously compiled Rust tools; the Linux archive was verified; native CachyOS installation remains unverified.

A relocatable developer bundle is also available via
`python3 scripts/build_bundle.py`; it contains compiled CLIs, Python source,
selected upstream source and licenses. Use its `launch.sh` with the system
Python dependencies installed.

### Proprietary compression exception

No proprietary Oodle or Texconv binaries are redistributed. The integrated
Oodle loader was modified to **never download a proprietary codec**. If an
authorized game/tool installation supplies a compatible native Linux Oodle
library and permits its use, set `NEUROVRAM_OODLE_LIBRARY=/absolute/path/to/liboo2corelinux64.so.9`
when launching NeuroVRAM. Otherwise Oodle-compressed content may fail safely.
Normal BCn DDS operations do not require this library. No encryption bypass.

The exact upstream snapshots, modifications and license information are in
[`vendor/UPSTREAM.md`](vendor/UPSTREAM.md). Separate GitHub forks were not
created; their pinned source is maintained directly in this repository.

## Developer run without building native tools

```sh
sudo pacman -S --needed python python-pillow python-numpy tk
git clone https://github.com/SametBasturkk/NeuroVRAM.git
cd NeuroVRAM
python3 gui.py
```

Select your game directory and a separate output directory. The packaged build automatically uses its bundled tools; for unbuilt source, external executable overrides are available for developers.
Choose a quality profile, then **Yalnızca analiz et** (dry run) or
**Optimize et ve PAK oluştur** (build). The GUI runs the batch job in a worker
thread, reports live progress and supports cooperative cancellation between safe
steps. The original game remains unchanged. BC1 encoding is opt-in for verified
color textures only.

Output is isolated in a new `NeuroVRAM-*` directory for every build:
- `patches/`: verified changed-only overlay PAKs, preserving relative paths.
- `loose-dds/`: optimized standalone DDS files (not automatically packed).
- `report.json`: per-file savings, hashes, errors, and unsupported asset counts.

The PAK pipeline only handles DDS entries in supported ordinary PAK
archives. Legacy cooked UTexture2D assets can be enabled using the optional adapter below. IoStore can be enabled separately through the experimental retoc adapter below. Patch
compatibility is game-dependent. Do not copy overlays into a game unless it
supports this mod format. No game install, runtime injection, or driver change
is performed.

The same folder workflow is available without a desktop:
```sh
python3 batch.py "/path/to/game"
python3 batch.py "/path/to/game" --output "$HOME/NeuroVRAM-output" --profile balanced
```

## Install and run

```sh
# CachyOS / Arch
sudo pacman -S --needed python python-pillow python-numpy
git clone https://github.com/SametBasturkk/NeuroVRAM.git
cd NeuroVRAM
python3 neurovram.py /path/to/exported/textures --max-size 2048 --profile balanced
```

For a virtual environment on Linux: `python3 -m venv .venv; .venv/bin/pip install -r requirements.txt`, then use `.venv/bin/python`.

Dry run is default. Export changed files only to a separate directory:

```sh
python3 neurovram.py /path/to/exported/textures --max-size 2048 --profile quality --output ~/neurovram-output
```

For a **verified color-only set**, opt in to CPU BC1 encoding of opaque BC2/BC3/BC7 textures:

```sh
python3 neurovram.py /path/to/verified/color/textures --allow-bc1 --output ~/neurovram-color-output
```

Do not enable format conversion on unknown game data: materials, asset metadata, normal maps and packed masks may depend on the original format/channel precision. A DDS replacement can be valid yet incompatible with an engine. Exported assets are not automatically installed. Existing source and output files are never overwritten; no game backup is necessary for scanning/export, but back up game files before any manual installation. Do not use modified files in anti-cheat or multiplayer environments.

## Adaptive decisions

| Profile | Minimum local SSIM | Minimum RGB PSNR |
|---|---:|---:|
| quality | 0.98 | 40 dB |
| balanced | 0.95 | 35 dB |
| extreme | 0.90 | 30 dB |

Existing mip levels are evaluated after bilinear reconstruction at original resolution. The target size is not forced when quality fails. Optional CPU BC1 re-encoding uses Pillow's native encoder; all retained mips and the combined top-level result must pass the quality gate. Nonopaque BC1 conversions are rejected; alpha error must be zero. DDS DX10 color-space tags are preserved. Protected filename patterns and BC4/5/6H formats are skipped. Filename-based protection is heuristic, not semantic detection. SSIM is averaged in 8x8 RGB windows using code values (not a trained model or a guarantee of visual equivalence). This describes the default path; opt-in adaptive BC4/BC5 support and v0.10 resampling are described below. BC7 and BC6H encoders are not implemented.

JSON-lines report includes before/after BC payload, dimensions, selected method and quality scores. Savings refer to block payload only, not measured allocation, actual GPU residency, archive size or FPS. A 4K BC7 texture with complete mips may save ~50% if converted to BC1 at equal resolution, or ~75% if its top mip is safely removed. Actual savings depend on content and game loading.

## Unreal Engine PAK overlay prototype

The integrated package includes repak. For unbuilt development checkouts, use a trusted executable on PATH or `--repak /path/to/repak`. No AES keys are accepted. Use only authorized offline modding targets.

```sh
python3 pak.py "/path/to/game/Content/Paks/example.pak"
python3 pak.py "/path/to/game/Content/Paks/example.pak" --output-pak "$HOME/neurovram-patch_P.pak" --profile balanced --max-size 2048
```

Default is dry run. This adapter lists PAK entries and reads only standalone DDS files using repak. If requested, it creates a **separate experimental overlay** containing only modified DDS files, using the original mount point and archive version. Each generated entry is read back and SHA-256 checked; output is published only after verification. It rejects unsafe paths, case collisions, existing output, signed sidecar packages and PAKs with sibling IoStore containers. Without a supplied key, encrypted indexes are rejected; extraction errors (including encrypted entries) abort the job. It cannot prove that all entries in an archive are unencrypted or that the game will mount an unsigned mod. It does not install anything. Place output outside the entire game directory and install only using the game's supported mod procedure.

Per-entry extraction/output limit: 128 MiB; overlay size limit: 4 GiB; repak subprocess timeout: 300 seconds. These are conservative prototype limits. The report identifies the count of cooked asset entries, changed DDS paths, hashes and potential texture payload savings.

**Most Unreal Engine textures are cooked UTexture2D assets, not standalone DDS.** Enable the legacy serializer integration below. IoStore/Zen textures require the separate experimental retoc adapter. Do not rename DDS to UASSET or blindly modify bulk bytes.

## Legacy cooked Unreal texture adapter (experimental)

The integrated package and source checkout already contain a pinned copy of [UE4-DDS-Tools](https://github.com/matyalatte/UE4-DDS-Tools). Its documented supported formats include UE4.0–4.27 and UE5.0–5.4.
Use the exact confirmed game engine version; do not guess. The upstream Unix
instructions are [here](https://github.com/matyalatte/UE4-DDS-Tools/wiki/For-Unix-Systems).
NeuroVRAM uses the Python DDS-to-DDS path only; no texconv conversion was
needed for the tested UE5.0 sample.

In the desktop UI open **Unreal cooked texture ayarları**, use the automatically selected bundled
tool's `src/main.py` and select the UE version, then analyze/build normally. It is off
by default. CLI:

```sh
python3 batch.py "/path/to/game" --output "$HOME/NeuroVRAM-output" \
  --cooked-tool "$HOME/UE4-DDS-Tools/src/main.py" --ue-version 5.0
```

Here 5.0 is an example, not a claim about your game.
The same options work with `pak.py`.

For each supported legacy single-texture UASSET, NeuroVRAM:
1. Copies the package group (.uasset/.uexp/.ubulk) to a temporary workspace.
2. Exports DDS and applies the existing quality-gated mip selection.
3. Validates original serialization, injects the selected DDS (same BC format by default), validates
   the result, and exports again.
4. Compares the output DDS format, dimensions and every mip payload byte.
5. Requires the same sidecar set; publishes complete groups only. PAK groups
   are included in the checked overlay; loose groups are exported under
   `loose-cooked/` for manual installation.

Format conversion is disabled by default even when ordinary DDS conversion is
enabled. An explicit **experimental cooked BC3/BC7 → BC1** checkbox or
`--allow-cooked-bc1` enables it for legacy single Texture2D packages only,
using the modified bundled serializer. All original mip alpha values must be
255; explicit color-like filenames, protected-map exclusions, and the profile's
quality gates must pass. The serializer retains original name entries and texture
properties, appending or reusing PF_DXT1 and updating only the platform format
reference. Both the original and replacement must pass validation, preserve
the same sidecars and re-export the exact DDS mip bytes. Failed conversion
falls back to a same-format candidate when possible. Filename checks do not
prove material semantics; inspect the result offline before installation.
IoStore format conversion is opt-in for UE5.0 as of v0.12. Broader shipping-game compatibility remains unverified; derived payloads in real UE5.0 cooked metadata have passed round-trip checks.
Multi-texture assets, arrays/cubes, optional
streaming sidecars, unsupported serialization, changed sidecar sets and
assets split across PAKs may be skipped. No AES keys. This legacy adapter does not itself convert Zen or repack IoStore; see the separate retoc pipeline below. Game mount/compatibility is not validated.

### Real asset validation

Using UE4-DDS-Tools commit `10bf27eef8b6d3a8048bf4e226268abe07313879`
and the upstream [Matya-Uasset-Samples](https://github.com/matyalatte/Matya-Uasset-Samples)
commit `a7921caec72aca1d1a9cf28e488d702dceaf6f93`, UE5.0
`T_Worm_D` (UASSET/UEXP/UBULK) was exported, optimized, injected and
re-exported successfully. BC1 format preserved, 256×256 → 128×128,
43,704 → 10,936 bytes (32,768 bytes saved), SSIM 0.950159,
PSNR 35.8308 dB, exact alpha. These are texture payload bytes, not GPU
allocation measurements. The external source and sample are not vendored.

Optional integration test using local trusted copies:
```sh
NEUROVRAM_DDS_TOOL=/path/to/UE4-DDS-Tools/src/main.py \
NEUROVRAM_COOKED_SAMPLE=/path/to/Matya-Uasset-Samples/5.0/T_Worm_D.uasset \
python3 -m unittest discover -s tests -v
```

## Experimental UE5 IoStore / Zen overlay (v0.12)

This opt-in pipeline uses the bundled [retoc](https://github.com/trumank/retoc)
and UE4-DDS-Tools tools. Select the exact confirmed game version (UE5.0–5.4)
and a specific case-sensitive package path filter, e.g. `/Textures/T_Rock`.
The filter limits extraction to at most 1000 matching assets. Start with one
known texture. Retoc's documented CLI is used for Zen/Legacy conversion; the
adapter has passed real retoc extraction, repacking and composite DDS round-trip
with a pinned MIT-licensed UE5.0 cooked Texture2D fixture. A shipping UE5 game
launch remains unverified.

Desktop: open **Unreal cooked texture ayarları**, select UE4-DDS-Tools
`src/main.py`, UE version, retoc executable and texture filter. Run Analyze
first. The game directory batch handler groups .utoc files by containing
directory and processes each directory as a composite set.

Get candidate paths without extracting or modifying data:

```sh
python3 iostore.py "/path/to/game/Content/Paks" --retoc /path/to/retoc --list-assets
```

CLI (5.3 and filter below are examples, not assumed game settings):

```sh
python3 iostore.py "/path/to/game/Content/Paks" \
  --retoc /path/to/retoc \
  --cooked-tool "$HOME/UE4-DDS-Tools/src/main.py" \
  --ue-version 5.3 --asset-filter "/Textures/T_Rock"
```

Add `--output "$HOME/neuro-iostore-patch"` to build in a **new separate
directory**. Retoc must support the specified commands and engine version.
The batch CLI also accepts `--retoc` and `--asset-filter` alongside the
cooked tool and UE version flags.

Pipeline:
1. Validate UTOC headers, complete single-partition UTOC/UCAS pairs, matching
   TOC versions and absence of signing flags and a supplied key for encrypted inputs. Entire sets containing
   unsupported containers are rejected. Original fingerprints checked again
   before publishing. No keys or signature bypass.
2. Inspect effective package identity using retoc list; restrict selection by
   path filter and validate paths before extraction.
3. Convert selected packages to Legacy with retoc to-legacy. Only successfully
   verified single-texture cooked assets are optimized using the existing
   quality gate (format preserved by default; explicit v0.12 UE5.0 options can retarget), then staged with original sidecars and
   optional script-object context.
4. Convert changed groups only to Zen with retoc to-zen; require exactly
   `NeuroVRAM_999999_P.utoc`, `.ucas`, and `.pak`. Run retoc verify and
   compare every exported package ID/path to the source.
5. Create temporary read-only-in-purpose composite using symlinks to original
   containers plus patch. Confirm retoc resolves selected package IDs from the
   patch (not originals), re-export these assets, compare exact DDS mip bytes,
   and atomically publish the complete patch directory only if valid.

Limits: 4 GiB per output file and post-extraction workspace limit, 128 MiB
aggregate cooked group limit, 1200-second subprocess timeout; cancellation
between safe steps. No automatic install. Unsupported format, source mismatch,
conversion failure or verification failure prevents publication. Dry run
does not build an overlay. Retoc's ability to resolve a composite is not proof
the game will mount it, and its dependencies must resolve on your machine.
Game-specific container priorities, engine forks, asset registries, split
packages, custom compression, optional/memory-mapped bulk, encrypted/signed
archives, and newer versions may block this approach. Wukong has not been
tested.

Tests use synthetic UTOC headers and a retoc test double for the complete
pipeline, including deliberate ID/priority/DDS failures and no-publication
guarantees. Optional actual round-trip test requires caller-supplied valid
fixtures and executable:
```sh
NEUROVRAM_IOSTORE_DIR=/path/to/fixture/Paks \
NEUROVRAM_RETOC=/path/to/retoc \
NEUROVRAM_IOSTORE_VERSION=5.3 \
NEUROVRAM_IOSTORE_FILTER=/Textures/T_Rock \
NEUROVRAM_DDS_TOOL=/path/to/UE4-DDS-Tools/src/main.py \
python3 -m unittest discover -s tests -v
```

Read-only inventory remains available:
```sh
python3 neurovram.py "/path/to/game" --ue5-inventory
```

References: [retoc CLI source](https://github.com/trumank/retoc/blob/master/retoc_cli/src/main.rs),
[container ordering](https://github.com/trumank/retoc/blob/master/retoc/src/iostore.rs),
[IoStore header structure](https://github.com/kboykboy2/TocPatcher/blob/main/Source/Unreal/IoStore.h),
[Unreal container flags](https://dev.epicgames.com/documentation/unreal-engine/API/Runtime/Core/EIoContainerFlags).

## Tests

```sh
python3 -m unittest discover -s tests -v
```

Synthetic fixtures cover mip trimming, BC1 encoding and nonmultiple-of-four sizes, alpha preservation, sRGB metadata, detail quality rejection, invalid DDS, protected filenames, read-only CLI, exclusive output and Unreal inventory. PAK tests exercise a test-double adapter, failure/verification cases and a synthetic UTOC header. The actual PAK round-trip test runs only when repak is installed. The batch tests use synthetic assets and a PAK test double. The GUI smoke test runs only with an X11 display; it can be run using xvfb-run in CI. No real game assets or physical GPU measurements are included.

## Roadmap
- Improve quality scoring with texture semantics and learned perceptual inference.
- Add optional higher-quality encoders and more input formats.
- Version-specific authorized UE asset export/import adapter with metadata validation.
- Compare physical UMA memory, frame time and visual quality in real games.

### Real-game benchmark (legacy Unreal PAK)

`scripts/download_random_game.py` obtains the official free Linux release of
[Random Game](https://ue4split.itch.io/random-game); the game's
[September 2020 source revision](https://github.com/ue4split/random_game/blob/285f4e1436fafba219211a4e4ac5f6ed18617507/RandomGame.uproject)
specifies UE 4.25. Downloaded game files and generated overlays are not published.
The optional GitHub benchmark workflow builds the vendored repak and downloads
the tested free UE4.21 game [What Never Was](https://ackehallgren.itch.io/whatneverwas).
Frozen-index PAKs and signed archives are rejected. See
[real benchmark evidence](docs/real-game-benchmark.md).

For your own unencrypted, unsigned legacy PAK, run:

```sh
python scripts/benchmark_game.py /path/to/game.pak /separate/new-output \
    --ue-version 4.25 --max-size 512
```

It records per-profile measured DDS payload including unchanged exported textures,
mean SSIM and PSNR of changed textures, elapsed runtime, original SHA-256,
and byte-verified overlay round trip. Skipped or unsupported assets are excluded
from the payload denominator, and reported separately. By default only top mip removal is
used for cooked textures; original format and sidecars are retained. A successful
overlay round trip does not establish game launch compatibility or physical VRAM
savings. Real GPU/game validation must be performed separately on supported hardware.

### Parallel texture processing and experimental Maximum

Legacy PAK work now uses a bounded thread pool. Independent DDS/cooked
asset groups are extracted, evaluated and verified concurrently, with a
single ordered coordinator staging complete groups. A failure during PAK
extraction or cancellation prevents publication of a partial overlay.
`--workers 0` (automatic, CPU/RAM-aware, at most 4) is the default.
`--workers 1` uses the serial path; 2–8 explicitly select concurrency.
On the BC-250 shared-memory system start with 2–4 workers; higher values
can increase temporary CPU-memory use. The desktop exposes the same setting.
Loose-file orchestration remains serial; IoStore evaluation and native extraction/repacking use bounded workers, while publication remains serial.

Same-format mip candidates are evaluated deepest-first; if a candidate
passes, smaller payloads cannot beat it within the permitted mip range.
Exact alpha and PSNR bound checks reject impossible candidates early.
Accepted candidates retain full-image SSIM/PSNR metrics and byte-exact
round-trip verification. If a candidate removes the original .ubulk sidecar,
a shallower candidate is retried until the original exact sidecar set is
preserved, or the asset is retained unchanged. Concatenated semantic map names (e.g.
`ChairNORMALS`, `BoxMetalness`) receive stronger protection.

Maximum is opt-in and experimental: SSIM >= 0.85, PSNR >= 27 dB,
exact alpha still required. Quality/Balanced/Extreme thresholds are unchanged.
A target size of 64 or 128 permits deeper mip removal but is not a guarantee
that a texture will reach that size. Optional cooked BC conversion must be
explicitly enabled. Test on an offline copy before installing any patch.

```sh
python batch.py /path/to/game --output /path/to/separate-output \
    --ue-version 4.21 --profile maximum --max-size 64 --workers 4
```

The benchmark CLI supports explicit profiles, worker counts and
`--bulk-only` for cooked packages with .ubulk sidecars. See
[parallel benchmark report](docs/parallel-benchmark.md) for measured results.


### Experimental cooked BC conversion

```sh
python batch.py /path/to/game --output /path/to/separate-output \
    --ue-version 4.21 --profile balanced --max-size 8192 --workers 4 \
    --allow-cooked-bc1
```

With unchanged dimensions and mip count, BC3/BC7 → BC1 halves the compressed
texture payload. Setting a lower max size also permits quality-gated mip drops.
See [cooked BC1 benchmark](docs/cooked-bc1-benchmark.md) for the original game
no-op result and positive synthetic-pixel tests using the real Unreal serializer
and repak. These are offline tests, not a guarantee of game compatibility.


## v0.9 adaptive optimization (opt-in)

In addition to the baseline profile, select **Adaptif** and **cooked BC** in
the GUI or run:

```sh
python batch.py /path/to/game --output /path/to/separate-output \
    --ue-version 4.21 --profile extreme --max-size 64 --workers 4 \
    --allow-cooked-bc1 --adaptive
```

- BC1 binary alpha requires every original mip to have only 0/255 alpha.
  Decoded alpha must match exactly; hidden RGB is also included in quality gates.
- DX10 tightly packed BGRA8/RGBA8 may convert to BC1/BC3 when color naming,
  exact alpha, per-mip quality and round-trip checks pass. Raw formats are
  now counted in the measured denominator even when protected.
- BC4/BC5 are conservative: only explicitly named linear scalar/normal maps,
  and missing GPU channels must already equal their default values (R-only
  for BC4, RG-only for BC5, alpha 255). No arbitrary channel packing, no
  reconstructing/discarding an authored nonzero blue normal channel.
- BC5 normals use mean angular error (1/2/3/5 degrees), a 95% threshold
  (3/6/9/14 degrees), and hard maximum (10/20/30/45 degrees) for
  Quality/Balanced/Extreme/Maximum respectively. Scalar maps use channel
  PSNR, exact alpha, 95% per-pixel error thresholds (3/6/12/20) and hard
  maxima (8/16/32/48) on 8-bit channels. These experimental thresholds are
  not engine/material guarantees. UI, height, opacity and ambiguous maps
  remain protected.
- NumPy vectorized BC3-to-BC1 block relabeling, binary alpha and channel
  encoding accelerate CPU work using NumPy's available SIMD dispatch; not
  a hand-written AVX2 backend. A process-local, 32 MiB bounded LRU memoizes
  DDS choices by content, policy and settings. Persistent cooked cache validates source/output checksums and retains verified groups; archive publication still verifies the output.
- RAM-aware worker cap includes Linux MemAvailable, a 512 MiB reserve (2 GiB on detected BC-250) and
  readable cgroup-v2 limits; it is a heuristic, not a hard RAM guarantee.
  IoStore also bounds Retoc Rayon threads; Zen retargeting is opt-in for UE5.0 only.
- Non-multiple-of-four format retargets store logical width/height with
  block-rounded payload; the output exact DDS is verified before publication.

See [adaptive benchmark](docs/adaptive-benchmark.md). This is offline payload
reduction, not measured physical BC-250 VRAM or runtime compatibility.


## v0.10 advanced candidate search (experimental, opt-in)

```sh
python3 batch.py /path/to/game --output /separate/output --ue-version 4.21 \
  --profile maximum --max-size 64 --workers 4 --allow-cooked-bc1 --adaptive --advanced
```

- Exact constant maps: all original decoded mips must have identical opaque
  RGBA values. Preserve original format and aspect ratio; the smallest
  proportionate dimensions with both axes at least four are considered.
- Intermediate resolutions: 62.5% and 75% of selected original mip sizes,
  with a bounded search. Each corresponding authored mip is independently
  resampled (linear-light for sRGB), encoded and quality-gated; the complete
  original top-level reference must also pass. Only explicitly identified
  color or supported semantic maps with opaque alpha participate. Existing
  mip-only and format conversion results remain candidates.
- Red-only BC3/BC7 scalar maps can additionally target BC4 if other decoded channels equal target defaults in every mip. BC3 synthetic cooked round-trip verified; BC7 real cooked coverage pending.
- Optional opaque BC1 endpoint least-squares refinement uses vectorized NumPy
  and only accepts the result after the normal decoded quality gate. This is
  not a handwritten AVX2 encoder.
- Legacy cooked assets retain exact sidecar sets and re-export validation.
  If the advanced candidate fails serialization, fall back to v0.9 choices.
  IoStore v0.12 enables advanced candidates for UE5.0 only. Game launch still unverified.
- Set `--target-saved-mib 16` on the PAK or batch CLI for a per-PAK
  estimated payload savings goal. The GUI exposes the same control.
  A deterministic greedy low-distortion subset of quality-gated candidates
  is selected; the last candidate can exceed the goal, and an unattainable
  goal is reported. This is not a global VRAM budget or residency guarantee.
  Loose DDS and IoStore are not subject to this per-PAK selection.
- HDR BC6H encoding, BC7 encoding, explicit material dependency analysis,
  and real GPU testing remain future work. HDR is intentionally out of scope.

See [v0.10 development results](docs/v10-benchmark.md).


## v0.11 BC-250 CPU, disk cache and IoStore

- Native C exact RGB SSE and maximum alpha difference with runtime AVX2 dispatch
  (Zen 2 compatible) and scalar fallback; NumPy fallback if native library is
  absent. SSIM calculation and accepted quality thresholds are unchanged.
  This is a quality-metric kernel, not a new BC encoder.
- BC-250 PCI ID 1002:13fe autodetection reserves 2 GiB of available RAM;
  the same CPU affinity/cgroup cap controls each texture worker and Retoc
  Rayon pool. Set `NEUROVRAM_BC250=1` for forced policy. This is a heuristic.
- Persistent private SQLite cache defaults to `$XDG_CACHE_HOME/neurovram`
  (or `~/.cache/neurovram`). Keys include content, settings, optimizer source,
  library versions and cooked tool hash. Cached groups keep validated
  sidecar bytes and checksums. No source game files written; a directory
  inside the source is rejected. Logical LRU budget 512 MiB, entry limit
  32 MiB; SQLite allocation/journal overhead may exceed the logical budget.
  Set `NEUROVRAM_CACHE_MIB=256` (16–2048), `NEUROVRAM_CACHE_DIR=off` to disable,
  or set a separate private directory. Clear when no optimization is running:
  `python /opt/neurovram/diskcache.py --clear`.
  The GUI/report includes hit/miss/error counters. Cache is not a game/runtime
  disk cache and does not accelerate game loading.
- IoStore now preserves bounded zero-only Retoc legacy UE5 header padding,
  rejects unexpected extraction assets, checks companion PAK fingerprints,
  bounds Rayon threads and atomically publishes the complete patch directory
  without replacing any existing destination. Real fixture reproducer:
  `python scripts/test_real_iostore.py --retoc build/retoc/release/retoc --output /tmp/ue5.json`.
  Only correct-version, unsigned, single-partition containers;
  same-format mip optimization by default. v0.12 adds opt-in UE5.0 retargeting. Not a universal UE5 game patcher.

See [v0.11 measurements](docs/v11-benchmark.md).

## v0.12: extra quality-gated BCn candidates and UE5.0 experimental retarget

- Native C BC1 opaque/binary, BC3, BC4 and BC5 candidate encoder. Runtime
  AVX2 palette-index dispatch and bit-identical scalar fallback; existing
  encoder still tried first, and the new candidate is accepted only if the
  decoded quality and exact-alpha gates pass. No native BC7 encoder.
- Immutable DDS mip memoryviews in the candidate path avoid copying the whole
  payload into per-mip buffers. Hashing of IoStore DDS mip chains is incremental.
  Pillow decode, serialization, archive reads and output encoding still copy data.
- IoStore jobs with known extracted sizes are weighted by group size (6x,
  minimum 64 MiB) under a dynamic RAM budget as well as a worker-count cap.
  This is an estimate, not a hard RAM limit. Aggregate extracted sidecar
  groups are capped at 128 MiB for PAK and IoStore.
- Completed cooked-group cache checkpoints are committed before reporting a
  late cancellation; rerun identical parameters to reuse verified groups.
  Partial groups and transient retarget failures are not cached. Output is
  rebuilt and verified rather than appending to an interrupted patch.
- UE5.0 only: opt into experimental format retarget and/or intermediate
  resampling. Retoc reconstructs an export-name prefix followed by legacy
  import names; the serializer extends the prefix without reordering existing
  FNames, then verifies metadata and exact composite DDS readback.

```sh
python /opt/neurovram/iostore.py /path/to/Content/Paks \
  --ue-version 5.0 --asset-filter /Textures/T_ \
  --adaptive --advanced --allow-cooked-bc1 --profile maximum \
  --output /separate/new-patch
```

Verified derived cooked fixture conversions: BC3/BC7 to BC1/BC4, BGRA8 to
BC5, BC1 256 to 160 intermediate resolution. A real unmodified UE5.0
Texture2D also passes same-format round trip. Other UE5 versions retain
only the previous same-format pipeline. Exact engine version, supported
unencrypted/unsigned single-partition containers, filename semantics and
quality gates remain mandatory. No full UE5 game launch or physical BC-250
VRAM/FPS test. No HDR or runtime integration.
See [v0.12 report](docs/v12-benchmark.md).

## v0.13: Maximum texture coverage

Select Maximum, Adaptive, Advanced and (optionally) cooked BCn conversion.
The extra coverage pass applies only to Maximum with both adaptive and
advanced enabled. Previous quality/balanced/extreme behavior remains unchanged.
The new pass tries additional intermediate resolutions, same-format packed
material maps, and unnamed textures, with channel-specific error gates,
exact alpha, and exact discrete binary mask channels. Authored mips are
independently checked. Highly sensitive resources such as UI, opacity, height,
lightmaps and emissive maps remain protected by the coverage pass.
For opt-in conversion, opaque BC3 can be retargeted to BC1 when each decoded
RGB value differs by at most one 8-bit LSB and alpha is identical in every
mip. Unconfirmed raw RGBA/BGRA maps may use BC1/BC3 only under the same
near-exact gate. Other conversion policies are unchanged.
See [v0.13 benchmark](docs/v13-benchmark.md). No HDR, Vulkan or runtime injection.

Maximum also supports exact common mip removal on DX10 2D arrays and
complete legacy/DX10 cubemaps (including cube arrays), with every face
checked independently. No face reordering, resampling or format change is
allowed. Cooked output still requires serializer validation and DDS
round-trip with matching slice layout. This is validated with synthetic
multi-surface DDS and the vendored DDS reader, not with a shipping UE5
array/cube asset. Virtual texture tile/page-table resources are explicitly
rejected and unchanged; no virtual texture rewriting is claimed.
Constant or varying alpha can participate in same-format coverage candidates
only when every reconstructed alpha sample matches exactly. Unconfirmed raw
maps get a second conservative BCn candidate only if every mip meets RGB
max error 8/255, channel PSNR >=40 dB, SSIM >=0.98 and exact alpha.
