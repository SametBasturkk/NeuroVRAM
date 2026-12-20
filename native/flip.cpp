#include <cstdint>
#include <cmath>
#include <vector>
#include <memory>
#include <algorithm>
#include "../vendor/flip/FLIP.h"
extern "C" int nv_flip(const uint8_t* a,const uint8_t* b,unsigned w,unsigned h,int srgb,float* mean,float* peak) {
    if(!a||!b||!mean||!peak||!w||!h||w>1024||h>1024)return 1;
    try {
        float lut[256];
        for(unsigned i=0;i<256;i++){
            float v=i/255.f;
            lut[i]=!srgb?v:(v<=0.04045f?v/12.92f:std::pow((v+0.055f)/1.055f,2.4f));
        }
        size_t n=size_t(w)*h;
        std::vector<float> x(3*n),y(3*n);
        for(size_t i=0;i<n;i++)for(unsigned c=0;c<3;c++){x[3*i+c]=lut[a[4*i+c]];y[3*i+c]=lut[b[4*i+c]];}
        FLIP::Parameters p;float* raw=nullptr;
        FLIP::evaluate(x.data(),y.data(),w,h,false,p,false,true,*mean,&raw);
        std::unique_ptr<float[]> map(raw);
        *peak=0;
        if(!map||!std::isfinite(*mean))return 1;
        for(size_t i=0;i<n;i++){if(!std::isfinite(map[i]))return 1;*peak=std::max(*peak,map[i]);}
        return 0;
    }catch(...){return 1;}
}
