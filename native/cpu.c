/* Exact RGBA8 RGB squared error and alpha max; portable scalar + x86 AVX2. */
#include <stdint.h>
#include <stddef.h>
#if defined(__x86_64__) && (defined(__GNUC__) || defined(__clang__))
#include <immintrin.h>
#define NV_AVX2 1
#endif
static void scalar(const uint8_t *a,const uint8_t *b,size_t n,uint64_t *s,uint32_t *m) {
    for(size_t i=0;i<n;i++,a+=4,b+=4) {
        for(int c=0;c<3;c++){int d=(int)a[c]-b[c];*s+=(uint64_t)(d*d);}
        int d=(int)a[3]-b[3];uint32_t v=(uint32_t)(d<0?-d:d);if(v>*m)*m=v;
    }
}
#ifdef NV_AVX2
__attribute__((target("avx2")))
static void avx2(const uint8_t *a,const uint8_t *b,size_t n,uint64_t *s,uint32_t *m) {
    __m256i acc=_mm256_setzero_si256(),am=acc,z=acc,mask=_mm256_set1_epi32(0x00ffffff);
    while(n>=8){
        __m256i x=_mm256_loadu_si256((const __m256i*)a),y=_mm256_loadu_si256((const __m256i*)b);
        __m256i d=_mm256_sub_epi8(_mm256_max_epu8(x,y),_mm256_min_epu8(x,y));
        am=_mm256_max_epu8(am,_mm256_andnot_si256(mask,d));d=_mm256_and_si256(d,mask);
        __m256i l=_mm256_unpacklo_epi8(d,z),h=_mm256_unpackhi_epi8(d,z);
        __m256i v=_mm256_add_epi32(_mm256_madd_epi16(l,l),_mm256_madd_epi16(h,h));
        acc=_mm256_add_epi64(acc,_mm256_cvtepu32_epi64(_mm256_castsi256_si128(v)));
        acc=_mm256_add_epi64(acc,_mm256_cvtepu32_epi64(_mm256_extracti128_si256(v,1)));
        a+=32;b+=32;n-=8;
    }
    uint64_t sums[4];uint8_t al[32];_mm256_storeu_si256((__m256i*)sums,acc);_mm256_storeu_si256((__m256i*)al,am);
    for(int i=0;i<4;i++)*s+=sums[i];
    for(int i=3;i<32;i+=4)if(al[i]>*m)*m=al[i];
    scalar(a,b,n,s,m);
}
#endif
int nv_cpu_mode(void){
#ifdef NV_AVX2
    __builtin_cpu_init();if(__builtin_cpu_supports("avx2"))return 2;
#endif
    return 0;
}
void nv_metric(const uint8_t *a,const uint8_t *b,size_t n,uint64_t *s,uint32_t *m){
    *s=0;*m=0;
#ifdef NV_AVX2
    if(nv_cpu_mode()==2){avx2(a,b,n,s,m);return;}
#endif
    scalar(a,b,n,s,m);
}

/* BC1/BC3/BC4/BC5 unsigned encoder candidate. Scalar and AVX2 use the
 * same palette and strict first-index tie break. Edge blocks clamp pixels. */
static uint16_t rgb565(uint32_t v){
    return (uint16_t)((((v&255)*31+127)/255)<<11 | ((((v>>8)&255)*63+127)/255)<<5 | (((v>>16)&255)*31+127)/255);
}
static uint32_t expand565(uint16_t c){
    uint32_t r=c>>11,g=(c>>5)&63,b=c&31;
    return ((r<<3)|(r>>2)) | (((g<<2)|(g>>4))<<8) | (((b<<3)|(b>>2))<<16);
}
static uint32_t mix(uint32_t a,uint32_t b,unsigned wa,unsigned wb,unsigned div){
    uint32_t v=0; for(int c=0;c<3;c++)v|=((wa*((a>>(8*c))&255)+wb*((b>>(8*c))&255))/div)<<(8*c);return v;
}
static void scalar_indices(const uint32_t *p,const uint32_t *pal,unsigned count,unsigned channel,unsigned *idx){
    for(unsigned i=0;i<16;i++){
        unsigned best=~0u,k=0;
        for(unsigned j=0;j<count;j++){
            unsigned err=0;
            for(unsigned c=0;c<(channel==4?3u:1u);c++){
                unsigned shift=channel==4?8*c:8*channel;
                int x=(int)((p[i]>>shift)&255)-(int)((pal[j]>>(channel==4?shift:0))&255);err+=(unsigned)(x*x);
            }
            if(err<best){best=err;k=j;}
        }
        idx[i]=k;
    }
}
#ifdef NV_AVX2
__attribute__((target("avx2")))
static void avx_indices(const uint32_t *p,const uint32_t *pal,unsigned count,unsigned channel,unsigned *idx){
    __m256i mask=_mm256_set1_epi32(255);
    for(unsigned i=0;i<16;i+=8){
        __m256i x=_mm256_loadu_si256((const __m256i*)(p+i)),best=_mm256_set1_epi32(0x7fffffff),k=_mm256_setzero_si256();
        for(unsigned j=0;j<count;j++){
            __m256i err=_mm256_setzero_si256();
            for(unsigned c=0;c<(channel==4?3u:1u);c++){
                unsigned shift=channel==4?8*c:8*channel;
                __m256i a=_mm256_and_si256(_mm256_srlv_epi32(x,_mm256_set1_epi32(shift)),mask);
                __m256i d=_mm256_sub_epi32(a,_mm256_set1_epi32((pal[j]>>(channel==4?shift:0))&255));
                err=_mm256_add_epi32(err,_mm256_mullo_epi32(d,d));
            }
            __m256i take=_mm256_cmpgt_epi32(best,err);
            best=_mm256_blendv_epi8(best,err,take);k=_mm256_blendv_epi8(k,_mm256_set1_epi32(j),take);
        }
        _mm256_storeu_si256((__m256i*)(idx+i),k);
    }
}
#endif
typedef void (*index_fn)(const uint32_t*,const uint32_t*,unsigned,unsigned,unsigned*);
static void channel_block(const uint32_t *p,unsigned channel,uint8_t *out,index_fn indices){
    unsigned lo=255,hi=0,idx[16];uint32_t pal[8];
    for(int i=0;i<16;i++){unsigned x=(p[i]>>(8*channel))&255;if(x<lo)lo=x;if(x>hi)hi=x;}
    pal[0]=hi;pal[1]=lo;
    if(hi>lo){for(unsigned i=1;i<=6;i++)pal[i+1]=((7-i)*hi+i*lo)/7;}
    else {for(unsigned i=1;i<=4;i++)pal[i+1]=((5-i)*hi+i*lo)/5;pal[6]=0;pal[7]=255;}
    indices(p,pal,8,channel,idx);uint64_t bits=0;
    for(unsigned i=0;i<16;i++)bits|=(uint64_t)idx[i]<<(3*i);
    out[0]=hi;out[1]=lo;for(unsigned i=0;i<6;i++)out[i+2]=(uint8_t)(bits>>(8*i));
}
static void color_block(const uint32_t *p,uint8_t *out,int binary,index_fn indices){
    unsigned lo[3]={255,255,255},hi[3]={0,0,0},idx[16],transparent=0,opaque=0;
    for(unsigned i=0;i<16;i++){
        if(binary && (p[i]>>24)==0){transparent=1;continue;}
        opaque++;
        for(unsigned c=0;c<3;c++){unsigned x=(p[i]>>(8*c))&255;if(x<lo[c])lo[c]=x;if(x>hi[c])hi[c]=x;}
    }
    uint16_t a=opaque?rgb565(hi[0]|hi[1]<<8|hi[2]<<16):0,b=opaque?rgb565(lo[0]|lo[1]<<8|lo[2]<<16):0;
    if(transparent){uint16_t t=a;a=b;b=t;}
    /* Equal endpoints use three-color mode, index 0 for opaque color. */
    uint32_t pal[4]={expand565(a),expand565(b),0,0};
    if(a>b){pal[2]=mix(pal[0],pal[1],2,1,3);pal[3]=mix(pal[0],pal[1],1,2,3);}
    else pal[2]=mix(pal[0],pal[1],1,1,2);
    indices(p,pal,a>b?4:3,4,idx);
    uint32_t bits=0;
    for(unsigned i=0;i<16;i++){if(transparent && (p[i]>>24)==0)idx[i]=3;bits|=idx[i]<<(2*i);}
    out[0]=a&255;out[1]=a>>8;out[2]=b&255;out[3]=b>>8;
    for(unsigned i=0;i<4;i++)out[i+4]=(uint8_t)(bits>>(8*i));
}
int nv_encode(const uint8_t *rgba,unsigned w,unsigned h,unsigned fmt,unsigned binary,unsigned force_scalar,uint8_t *out,size_t len){
    if(!rgba||!out||!w||!h||w>8192||h>8192)return -1;
    unsigned stride=(fmt==71||fmt==80)?8:16;
    if((fmt!=71&&fmt!=77&&fmt!=80&&fmt!=83)||len!=(size_t)((w+3)/4)*((h+3)/4)*stride)return -1;
    index_fn indices=scalar_indices;
#ifdef NV_AVX2
    if(!force_scalar&&nv_cpu_mode()==2)indices=avx_indices;
#else
    (void)force_scalar;
#endif
    for(unsigned y=0;y<h;y+=4)for(unsigned x=0;x<w;x+=4){
        uint32_t p[16];
        for(unsigned i=0;i<16;i++){unsigned xx=x+i%4,yy=y+i/4;if(xx>=w)xx=w-1;if(yy>=h)yy=h-1;
            const uint8_t *s=rgba+((size_t)yy*w+xx)*4;p[i]=(uint32_t)s[0]|(uint32_t)s[1]<<8|(uint32_t)s[2]<<16|(uint32_t)s[3]<<24;
            if(fmt==71&&s[3]!=255&&(!binary||s[3]!=0))return -2;
        }
        if(fmt==71)color_block(p,out,binary,indices);
        else if(fmt==77){channel_block(p,3,out,indices);color_block(p,out+8,0,indices);}
        else {channel_block(p,0,out,indices);if(fmt==83)channel_block(p,1,out+8,indices);}
        out+=stride;
    }
    return 0;
}

/* Exact RGBA error per 4x4 block for encoder selection. No edge replication:
 * the score includes only visible pixels. Max per block = 64 * 255^2. */
#ifdef NV_AVX2
__attribute__((target("avx2")))
static uint32_t block_row(const uint8_t *a, const uint8_t *b) {
    __m256i x = _mm256_cvtepu8_epi16(_mm_loadu_si128((const __m128i *)a));
    __m256i y = _mm256_cvtepu8_epi16(_mm_loadu_si128((const __m128i *)b));
    __m256i d = _mm256_sub_epi16(x, y);
    __m256i sq = _mm256_madd_epi16(d, d);
    __m128i sum = _mm_add_epi32(_mm256_castsi256_si128(sq), _mm256_extracti128_si256(sq,1));
    sum = _mm_add_epi32(sum, _mm_srli_si128(sum,8));
    return (uint32_t)_mm_cvtsi128_si32(_mm_add_epi32(sum, _mm_srli_si128(sum,4)));
}
#endif

void nv_block_error(const uint8_t *a, const uint8_t *b, unsigned w, unsigned h,
                    unsigned force_scalar, uint32_t *out) {
    unsigned cols=(w+3)/4;
#ifdef NV_AVX2
    int simd=!force_scalar && nv_cpu_mode()==2;
#else
    (void)force_scalar;
#endif
    for(unsigned y=0;y<h;y++){
        for(unsigned x=0;x<w;x+=4){
            uint32_t cost=0;
            size_t offset=((size_t)y*w+x)*4;
            unsigned n=w-x<4?w-x:4;
#ifdef NV_AVX2
            if(simd && n==4) cost=block_row(a+offset,b+offset);
            else
#endif
            for(unsigned i=0;i<n*4;i++){
                int d=a[offset+i]-b[offset+i];
                cost+=(uint32_t)(d*d);
            }
            size_t j=(size_t)(y/4)*cols+x/4;
            out[j]=(y%4?out[j]:0)+cost;
        }
    }
}
