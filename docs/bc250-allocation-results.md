# BC-250 allocation probe results

User-reported hardware test, RADV Mesa 26.3.2. GLSL compilation and spirv-val passed. Allocation probe compiled and ran successfully.

| Extent | BC7 bytes | BC1 bytes | Reduction |
|---|---:|---:|---:|
| 1024x1024 | 1048576 | 524288 | 50% |
| 2048x2048 | 4194304 | 2097152 | 50% |
| 4096x4096 | 16777216 | 8388608 | 50% |

All allocations used heap 1, alignment 65536 bytes. Images were allocated and bound, not populated or sampled. This establishes allocation size differences, not physical residency, runtime transcoding performance, quality or game compatibility. Next milestone: dispatch encoder against populated BC7 image, copy blocks to BC1 image, validate decoded output, release original and measure peak and steady-state heap usage.
