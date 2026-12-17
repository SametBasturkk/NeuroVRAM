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
