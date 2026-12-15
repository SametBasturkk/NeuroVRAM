#pragma once
#include <cmath>
#include <cstdint>
namespace neurovram {
struct TranscodeMetrics {
 double mse, max_alpha_error;
 std::uint64_t source_bytes, destination_bytes;
 bool all_mips_valid, immutable_sampled_only, replacement_safe;
};
inline bool accept_bc1(const TranscodeMetrics& m, double min_psnr=38.0) noexcept {
 return std::isfinite(m.mse) && m.mse>=0 &&
 std::isfinite(min_psnr) && min_psnr>=0 &&
 m.mse<=std::pow(10.0,-min_psnr/10.0) &&
 m.max_alpha_error==0.0 &&
 m.source_bytes>0 && m.destination_bytes>0 &&
 m.destination_bytes<=m.source_bytes/2 &&
 m.all_mips_valid && m.immutable_sampled_only && m.replacement_safe;
}
}
