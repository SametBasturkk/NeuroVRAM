# BC-250 capability report

User-reported vulkaninfo: AMD 1002:13fe GFX1013, RADV Mesa 26.3.2, Vulkan 1.4.363. Policy tests: 1/1 passed on CachyOS.

Reported: textureCompressionBC, sparseBinding, sparseResidencyBuffer, sparseResidencyImage2D/3D, sparseResidencyAliased, shaderInt16, shaderInt8, shaderFloat16, storageBuffer16BitAccess, subgroupSizeControl. Subgroup range 32–64, default 64; shared memory 65536 bytes; max workgroup invocations 1024. EXT_memory_budget, EXT_memory_priority, EXT_image_compression_control and EXT_descriptor_buffer advertised. Pageable device-local memory was not present in supplied filtered output.

These are advertised capabilities, not proof of native acceleration or measured memory savings. Query sparse format properties, queue support, mip tail requirements and enabled device features before using sparse images. Never unbind memory still in use; ensure synchronization and defined sampling fallback. Existing non-sparse images cannot be made sparse retroactively. Descriptor buffer support complicates transparent image replacement. Image compression control does not guarantee smaller allocation sizes.

Next: allocation tracking and explicit application-owned sparse-image experiments; do not rewrite arbitrary game images yet.
