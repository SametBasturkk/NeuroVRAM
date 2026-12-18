// Licensed upstream scalar encoders; local block adapter.
#include "../vendor/bc7enc_rdo/rgbcx.h"
#include "../vendor/bc7enc_rdo/bc7enc.h"
#include <algorithm>
#include <cstring>
#include <mutex>
static std::once_flag init;
extern "C" int nv_encode_hq(const unsigned char* rgba, unsigned w, unsigned h,
                           unsigned fmt, unsigned char* out, size_t bytes) {
    if (!rgba || !out || !w || !h || w>8192 || h>8192) return 1;
    unsigned stride=(fmt==71 || fmt==80)?8:16;
    if (!(fmt==71 || fmt==77 || fmt==80 || fmt==83 || fmt==98)
        || bytes!=size_t((w+3)/4)*((h+3)/4)*stride) return 1;
    std::call_once(init, []{ rgbcx::init(); bc7enc_compress_block_init(); });
    bc7enc_compress_block_params params;
    bc7enc_compress_block_params_init(&params);
    bc7enc_compress_block_params_init_linear_weights(&params);
    params.m_uber_level=1;
    for (unsigned y=0;y<h;y+=4) for(unsigned x=0;x<w;x+=4) {
        unsigned char p[64];
        for(unsigned j=0;j<4;++j) for(unsigned i=0;i<4;++i)
            std::memcpy(p+4*(4*j+i),rgba+4*(size_t(std::min(y+j,h-1))*w+std::min(x+i,w-1)),4);
        switch(fmt) {
            case 71: rgbcx::encode_bc1(10,out,p,false,false); break;
            case 77: rgbcx::encode_bc3_hq(10,out,p); break;
            case 80: rgbcx::encode_bc4_hq(out,p); break;
            case 83: rgbcx::encode_bc5_hq(out,p); break;
            case 98: bc7enc_compress_block(out,p,&params); break;
        }
        out+=stride;
    }
    return 0;
}
