#include <algorithm>
#include <cstdint>
#include <mutex>
#define ICBC_IMPLEMENTATION
#include "../vendor/icbc/icbc.h"
#ifndef NV_ICBC_VARIANT
#define NV_ICBC_VARIANT nv_encode_icbc_baseline
#endif
extern "C" int NV_ICBC_VARIANT(const uint8_t* rgba,unsigned w,unsigned h,unsigned fmt,uint8_t* out,size_t n) {
    if(!rgba||!out||!w||!h||w>1024||h>1024||fmt!=71)return 1;
    const unsigned stride=8;
    if(n!=size_t((w+3)/4)*((h+3)/4)*stride)return 1;
    static std::once_flag once;
    std::call_once(once,[]{icbc::init(icbc::Decoder_D3D10);});
    const float weights[16]={1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1};
    const float color[3]={1,1,1};
    for(unsigned y=0;y<h;y+=4)for(unsigned x=0;x<w;x+=4){
        float block[64];
        for(unsigned j=0;j<4;j++)for(unsigned i=0;i<4;i++){
            const auto* p=rgba+4*(size_t(std::min(y+j,h-1))*w+std::min(x+i,w-1));
            if(p[3]!=255)return 1;
            for(unsigned c=0;c<4;c++)block[4*(j*4+i)+c]=p[c]/255.f;
        }
        icbc::compress_bc1(icbc::Quality_Default,block,weights,color,true,false,out);
        out+=stride;
    }
    return 0;
}


#ifndef NV_ICBC_AVX2_BUILD
extern "C" int nv_encode_icbc_avx2(const uint8_t*,unsigned,unsigned,unsigned,uint8_t*,size_t);
extern "C" int nv_icbc_mode(){
#if defined(__x86_64__) && (defined(__GNUC__) || defined(__clang__))
    return __builtin_cpu_supports("avx2") && __builtin_cpu_supports("fma") && __builtin_cpu_supports("bmi2") ? 2 : 1;
#else
    return 1;
#endif
}
extern "C" int nv_encode_icbc(const uint8_t* rgba,unsigned w,unsigned h,unsigned fmt,uint8_t* out,size_t n){
    if(nv_icbc_mode()==2)return nv_encode_icbc_avx2(rgba,w,h,fmt,out,n);
    return nv_encode_icbc_baseline(rgba,w,h,fmt,out,n);
}
#endif
