#pragma once
#include <algorithm>
#include <cstdint>
#include <limits>
#include <optional>
namespace neuro {
using Bytes=std::uint64_t;
struct Extent { std::uint32_t w,h; };
enum class Format { rgba8,bc1,bc3,bc5,bc7 };
constexpr Extent mip_extent(Extent e,unsigned n) {
 while(n-- && (e.w>1 || e.h>1)) e={std::max(1u,e.w/2),std::max(1u,e.h/2)};
 return e;
}
constexpr unsigned max_mips(Extent e) {
 if(!e.w || !e.h) return 0;
 unsigned n=1; while(e.w>1 || e.h>1){e=mip_extent(e,1);++n;} return n;
}
constexpr std::optional<Bytes> level_bytes(Extent e,Format f) {
 if(!e.w || !e.h) return {};
 Bytes w=f==Format::rgba8?e.w:(Bytes(e.w)+3)/4;
 Bytes h=f==Format::rgba8?e.h:(Bytes(e.h)+3)/4;
 Bytes b=f==Format::rgba8?4:f==Format::bc1?8:16;
 if(w>std::numeric_limits<Bytes>::max()/h/b)return {};
 return w*h*b;
}
constexpr std::optional<Bytes> chain_bytes(Extent e,Format f,unsigned n){
 if(!n || n>max_mips(e))return {};
 Bytes total=0; for(unsigned i=0;i<n;++i){auto b=level_bytes(mip_extent(e,i),f);if(!b || *b>std::numeric_limits<Bytes>::max()-total)return {};total+=*b;}return total;
}
struct Texture{Extent extent;Format format;unsigned levels;bool sampled_only,app_owned,has_complete_mips;};
struct MipPlan{Extent extent;unsigned first_mip,levels;Bytes before,after;};
constexpr std::optional<MipPlan> plan_mips(Texture t,unsigned drop){
 if(!t.sampled_only || !t.app_owned || !t.has_complete_mips || !drop || drop>=t.levels)return {};
 auto before=chain_bytes(t.extent,t.format,t.levels);auto e=mip_extent(t.extent,drop);auto after=chain_bytes(e,t.format,t.levels-drop);
 if(!before || !after)return {};return MipPlan{e,drop,t.levels-drop,*before,*after};
}
enum class Pressure{normal,high};
constexpr Pressure pressure(Bytes used,Bytes budget,Pressure previous){
 if(!budget)return Pressure::normal;long double r=static_cast<long double>(used)/budget;
 return r>=0.90L?Pressure::high:r<=0.75L?Pressure::normal:previous;
}
struct StreamBudget{Bytes free,staging_limit,inflight;};
constexpr bool can_stage(StreamBudget b,Bytes source,Bytes destination){
 return b.inflight<=b.staging_limit && source<=b.staging_limit-b.inflight && source<=b.free && destination<=b.free-source;
}
}
