# Architecture

C++20 / CMake core, optional Qt6 UI and Vulkan compute backend.

Pipeline: discover -> inspect -> extract -> classify -> optimize -> validate -> package -> benchmark.

Default to read-only scanning. Skip unsupported, encrypted or signed assets. Never overwrite original assets without verified backups. Prefer reversible mod packages. Native BCn mode must preserve color space, alpha, normal-map semantics and mip metadata. TSNC mode remains experimental until decoder bindings and shader integration are proven.
