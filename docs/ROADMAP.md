# NeuroVRAM roadmap

Target: Linux, CachyOS, AMD BC-250, Mesa RADV, Vulkan/DXVK/VKD3D-Proton.

- [ ] Allocation tracking and Vulkan loader smoke tests.
- [ ] Application-owned mip reduction with verified resource lifetimes.
- [ ] GPU BC1 encoding and compressed-image upload tests.
- [ ] BC3/BC5/BC7 transcoding with format and usage validation.
- [ ] Budget-aware streaming and eviction with synchronization.
- [ ] Physical memory and frame-time measurements on BC-250.

Never advertise estimated texture bytes as measured physical savings. Transparent image rewriting is experimental and must remain disabled until all relevant API paths are handled. Existing compressed textures should not be transcoded blindly.
