# NeuroVRAM 0.2 — offline adaptive DDS optimizer

Linux/CachyOS CPU-only prototype for reducing potential GPU texture payload on AMD BC-250 and other hardware. No Vulkan, drivers, shader injection, Intel TSNC decoder or runtime component. Works on **loose or already exported DDS files**, not arbitrary packed game assets.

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

Existing mip levels are evaluated after bilinear reconstruction at original resolution. The target size is not forced when quality fails. Optional CPU BC1 re-encoding uses Pillow's native encoder; all retained mips and the combined top-level result must pass the quality gate. Nonopaque BC1 conversions are rejected; alpha error must be zero. DDS DX10 color-space tags are preserved. Protected filename patterns and BC4/5/6H formats are skipped. Filename-based protection is heuristic, not semantic detection. SSIM is averaged in 8x8 RGB windows using code values (not a trained model or a guarantee of visual equivalence). No new mip generation or BC7/BC4/BC5 encoding is implemented.

JSON-lines report includes before/after BC payload, dimensions, selected method and quality scores. Savings refer to block payload only, not measured allocation, actual GPU residency, archive size or FPS. A 4K BC7 texture with complete mips may save ~50% if converted to BC1 at equal resolution, or ~75% if its top mip is safely removed. Actual savings depend on content and game loading.

## Unreal Engine 5 initial adapter

```sh
python3 neurovram.py "/path/to/BlackMythWukong" --ue5-inventory
```

Read-only inventory recognizes Unreal package extensions, reports paired IoStore files, and lists loose cooked assets. It **does not parse package headers**, identify contained textures, decrypt, extract, modify or repack PAK/UASSET/UTOC/UCAS. Use authorized game/version-specific tooling to export DDS, then run the optimizer on that export. UE5 texture metadata must also be regenerated with compatible tools before installation. Wukong is not yet supported end-to-end.

## Tests

```sh
python3 -m unittest discover -s tests -v
```

Synthetic fixtures cover mip trimming, BC1 encoding and nonmultiple-of-four sizes, alpha preservation, sRGB metadata, detail quality rejection, invalid DDS, protected filenames, read-only CLI, exclusive output and Unreal inventory. No real game assets or physical GPU measurements are included.

## Roadmap
- Improve quality scoring with texture semantics and learned perceptual inference.
- Add optional higher-quality encoders and more input formats.
- Version-specific authorized UE asset export/import adapter with metadata validation.
- Compare physical UMA memory, frame time and visual quality in real games.
