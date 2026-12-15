# BC-250 replacement test results

User-reported successful build and execution with Khronos validation enabled; no validation errors in supplied output.

| Fixture | Upload+dispatch wall ms | Estimated PSNR | Max alpha error | Decision | Net image allocation reduction |
|---|---:|---:|---:|---|---:|
| Opaque | 0.658857 | 42.8548 | 0 | ACCEPT | 524288 bytes |
| Gradient | 0.69901 | 30.229 | 0 | REJECT | 0 |
| Transparent | 0.657593 | 30.225 | 1 | REJECT | 0 |

PCA improves gradient estimated PSNR from 20.8783 to 30.229 dB. The standalone replacement probe copies encoded blocks to a BC1 image and releases the original and scratch allocations on acceptance. Rejected inputs do not allocate replacement memory. Timing excludes replacement copy and cleanup. The retained BC1 image is subsequently destroyed at program exit. The probe does not yet verify decoded destination pixels or measure physical residency. No game compatibility or real-world acceptance rate established. Next milestone: observational Vulkan layer and allocation/suballocation tracking before attempting game resource replacement.
