// Compile separately with -mavx2 -mfma -mbmi2; baseline dispatch checks all three.
#define icbc icbc_avx2
#define NV_ICBC_AVX2_BUILD
#define NV_ICBC_VARIANT nv_encode_icbc_avx2
#include "icbc.cpp"
