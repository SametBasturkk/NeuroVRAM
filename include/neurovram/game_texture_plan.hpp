#pragma once
#include "transcode_gate.hpp"
#include <cstdint>
namespace neurovram {
struct GameTexture {
 bool bc7_unorm, immutable, sampled_only, complete_initial_data;
 bool shader_format_compatible, no_external_sharing, no_cpu_readback;
 bool no_copy_source, no_mutable_views, no_aliasing;
 std::uint32_t width,height,mips,layers;
};
inline bool eligible_before_allocation(const GameTexture& t) noexcept {
 return t.bc7_unorm && t.immutable && t.sampled_only &&
 t.complete_initial_data && t.shader_format_compatible &&
 t.no_external_sharing && t.no_cpu_readback && t.no_copy_source &&
 t.no_mutable_views && t.no_aliasing && t.width>=512 && t.height>=512 &&
 t.mips>0 && t.layers==1;
}
enum class BackingFormat { original_bc7, compressed_bc1 };
inline BackingFormat choose_backing(const GameTexture& t,const TranscodeMetrics& m) noexcept {
 return eligible_before_allocation(t)&&accept_bc1(m)
 ? BackingFormat::compressed_bc1 : BackingFormat::original_bc7;
}
}
