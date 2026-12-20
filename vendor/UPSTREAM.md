# NeuroVRAM vendored tool sources

Source snapshots were fetched from exact commits; licenses are included in
each directory. This repository contains the selected build/runtime sources,
not the complete upstream test data or release histories.

| Project | Commit | License |
| --- | --- | --- |
| [repak](https://github.com/trumank/repak) | 71d06644746134bd59ed1467bae1856704d2f8bb | MIT OR Apache-2.0 |
| [retoc](https://github.com/trumank/retoc) | 885a8dae740cb1ce1e41ff2e74f67f9f0c118237 | MIT |
| [jmap library](https://github.com/trumank/jmap) | 3ba766e3f2b3035f8c4334ed9598e41122823746 | MIT |
| [ser-hex library](https://github.com/trumank/ser-hex) | 3d890bb069929e9c9c4c817c433f9b8753c264ed | MIT OR Apache-2.0 (Cargo manifest) |
| [UE4-DDS-Tools](https://github.com/matyalatte/UE4-DDS-Tools) | 10bf27eef8b6d3a8048bf4e226268abe07313879 | MIT |

Local modifications:
- repak's Oodle loader no longer downloads proprietary libraries. It only uses
  an explicitly provided absolute native library path or an existing local
  authorized library, otherwise returns an error. No proprietary Oodle
  binaries are included.
- retoc uses the same local patched repak and oodle_loader sources, pinned to
  its original Cargo.lock git revision. Its lockfile uses local source entries
  for those packages. The jmap and ser-hex library crates are also local, pinned to the original lockfile; unused workspace members omitted. Other Rust dependencies follow Cargo.lock.
- UE4-DDS-Tools is used for DDS extraction/injection and opt-in legacy pixel-format retargeting. Logical texture dimensions are preserved separately from block padding. No
  Texconv binaries, GUI, Windows Python or external game assets bundled.

Cargo build requires access to Cargo registries. No upstream git fetch needed. A produced distribution does not download those dependencies at runtime. The pinned ser-hex snapshot declares MIT OR Apache-2.0 in its Cargo manifest but has no standalone license file; see its provenance notice. Third-party source licenses are distinct from NeuroVRAM's own code.
- The repak reader explicitly rejects UE4 V9 frozen indexes rather than
  returning a misleading empty file index. Actual deserialization is unsupported.

- UE4-DDS-Tools preserves bounded, zero-only legacy header padding emitted by
  Retoc for split UE5 assets; any nonzero unexpected bytes still fail closed.
  Real UE5.0 sample round-trip verified; other versions not established.

- UE5.0 Retoc-reconstructed legacy assets may have a partial export-name
  prefix followed by import names. Format retargeting extends the prefix
  without renumbering existing names; strict metadata verification and
  composite DDS round-trip remain mandatory.

## NeuroVRAM 0.14 local patches

Both CLI readers accept --aes-stdin for a 64-character hex key. Repak also checks encrypted index alignment and SHA-1 before parsing. Dependency versions and upstream notices are unchanged.

NeuroVRAM shared export patch: preserve unchanged DDS objects and empty slots. Use scripts/audit_exports.py --probe for isolated round-trip tests. See docs/shared-probe.json.
v0.17 adds guarded BGRA8 to BC7 retargeting.

- rgbcx and bc7enc: Richard Geldreich, MIT alternative, https://github.com/richgel999/bc7enc_rdo/tree/b9438627eef73a1157e84201b6fa6eb2ffd6d9f0 (unmodified selected sources, smaller tables).
- Reviewed BC7E (Apache-2.0), CUE4Parse (Apache-2.0), KTexComp (MIT). ISPC/.NET unavailable; no code from those three is bundled.

- stb_image_resize2 v2.51, MIT alternative, https://github.com/nothings/stb_image_resize/tree/a4f303e34a92d1410d510cbe85a1781ce4b8c9fd (unmodified header; source includes license).
- Filter options reviewed in Microsoft DirectXTex, NVIDIA Texture Tools and AMD Compressonator docs; separate Pillow and stb implementations.

- ConvectionKernels (MIT, including DirectXTex portions), https://github.com/elasota/ConvectionKernels/tree/350416daa4e98f1c17ffc273b134d0120a2ef230 (unmodified selected single-file build sources).
- Basis Universal BC7E scalar (Apache-2.0), https://github.com/BinomialLLC/basis_universal/tree/c9891ef68870d5e9e46b4ba73a9d7be960e2a019 (unmodified standalone encoder pair).

- ICBC (MIT), https://github.com/castano/icbc/tree/f06e053377feaaa1fe6d433459f625622f8081d9 (unmodified header, baseline SIMD).
- FLIP (BSD-3-Clause), https://github.com/NVlabs/flip/tree/6540b718977062a930874cd054e82b866a2e8a70 (unmodified CPU header).
- Paksmith (MIT), https://github.com/r6e/paksmith/tree/e757041fcb109ac24404fe1fb13b4b0d17d7cb5f (virtual texture header/dispatch reference; independent bounded read-only Python implementation, no Rust integration).

- v0.22 CUE4Parse 1.2.2.202612 (Apache-2.0), https://github.com/FabianFG/CUE4Parse/releases/tag/1.2.2.202612; pinned official NuGet release SHA-256 in scripts/build_cue.py. License under native/cue-reader. Dependency notices and package manifests are collected at build time; transitive license audit still pending actual restore. No proprietary Oodle binary bundled or downloaded at runtime.
