// Vendored CVTT (MIT) and BC7E scalar (Apache-2.0).
#include "../vendor/cvtt/ConvectionKernels.h"
#include "../vendor/basis_bc7e/basisu_bc7e_scalar.h"
#include <algorithm>
#include <cstring>
#include <mutex>
static std::once_flag bc7e_once;
extern "C" int nv_encode_extra(const unsigned char* src, unsigned w, unsigned h,
                               unsigned fmt, unsigned backend, unsigned char* dst, size_t bytes) {
    if (!src || !dst || !w || !h || w>8192 || h>8192 || backend>1 ||
        !(fmt==71 || fmt==77 || fmt==80 || fmt==83 || fmt==98) || (backend==1 && fmt!=98)) return 1;
    const unsigned stride=(fmt==71 || fmt==80)?8:16, bw=(w+3)/4, bh=(h+3)/4;
    const size_t count=size_t(bw)*bh;
    if (bytes!=count*stride) return 1;
    cvtt::Options opts;
    opts.flags=cvtt::Flags::Better|cvtt::Flags::Uniform|cvtt::Flags::BC7_RespectPunchThrough;
    opts.redWeight=opts.greenWeight=opts.blueWeight=opts.alphaWeight=1.0f;
    cvtt::BC7EncodingPlan plan;
    if (fmt==98 && backend==0) cvtt::Kernels::ConfigureBC7EncodingPlanFromQuality(plan,60);
    bc7e_scalar::bc7e_compress_block_params params;
    if (backend==1) {
        std::call_once(bc7e_once,[]{bc7e_scalar::bc7e_compress_block_init();});
        bc7e_scalar::bc7e_compress_block_params_init(&params,false);
        params.m_weights[3]=4; // Final alpha must still pass exact validation.
    }
    for (size_t z=0;z<count;z+=cvtt::NumParallelBlocks) {
        alignas(16) cvtt::PixelBlockU8 blocks[cvtt::NumParallelBlocks];
        alignas(16) uint64_t output[cvtt::NumParallelBlocks*2];
        const unsigned n=std::min<size_t>(cvtt::NumParallelBlocks,count-z);
        for(unsigned k=0;k<cvtt::NumParallelBlocks;++k) {
            const size_t p=z+std::min(k,n-1);
            unsigned x=unsigned(p%bw)*4,y=unsigned(p/bw)*4;
            for(unsigned j=0;j<4;++j)for(unsigned i=0;i<4;++i)
                std::memcpy(blocks[k].m_pixels[j*4+i],src+4*(size_t(std::min(y+j,h-1))*w+std::min(x+i,w-1)),4);
        }
        auto* out=reinterpret_cast<uint8_t*>(output);
        if (backend==1) {
            uint32_t pixels[cvtt::NumParallelBlocks*16];
            std::memcpy(pixels,blocks,sizeof(pixels));
            bc7e_scalar::bc7e_compress_blocks(n,output,pixels,&params);
        }
        else switch(fmt) {
            case 71:cvtt::Kernels::EncodeBC1(out,blocks,opts);break;
            case 77:cvtt::Kernels::EncodeBC3(out,blocks,opts);break;
            case 80:cvtt::Kernels::EncodeBC4U(out,blocks,opts);break;
            case 83:cvtt::Kernels::EncodeBC5U(out,blocks,opts);break;
            case 98:cvtt::Kernels::EncodeBC7(out,blocks,opts,plan);break;
        }
        std::memcpy(dst+z*stride,out,n*stride);
    }
    return 0;
}
