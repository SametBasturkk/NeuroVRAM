// stb implementation (MIT or public domain; see vendor/stb).
#define STB_IMAGE_RESIZE_IMPLEMENTATION
#include "../vendor/stb/stb_image_resize2.h"
extern "C" int nv_resample(const unsigned char* src, int w, int h, unsigned char* dst,
                           int x, int y, int srgb, int filter) {
    if (!src || !dst || w<1 || h<1 || w>8192 || h>8192 ||
        x<1 || y<1 || x>w || y>h || (filter!=4 && filter!=5)) return 1;
    return stbir_resize(src,w,h,0,dst,x,y,0,STBIR_RGBA_NO_AW,
                        srgb?STBIR_TYPE_UINT8_SRGB:STBIR_TYPE_UINT8,
                        STBIR_EDGE_CLAMP,static_cast<stbir_filter>(filter))?0:1;
}
