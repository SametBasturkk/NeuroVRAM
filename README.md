# NeuroVRAM
Offline game texture optimizer for Linux. No Vulkan or runtime integration.

Prototype: scan loose DDS BC textures and optionally export reduced mip chains without recompression. Original files remain untouched. Python 3.10+.

`python3 neurovram.py /path/to/textures --max-size 2048`

`python3 neurovram.py /path/to/textures --max-size 2048 --output /path/to/optimized`

Output is a partial replacement tree, not a playable game package. AI quality scoring, BC encoding and UE5 archive extraction/repacking are planned, not implemented. No Intel TSNC runtime format support. Use only on offline games that permit modifications.
