#include "neurovram/policy.hpp"
#include <cstdlib>
#include <iostream>
using namespace neuro;
#define CHECK(x) do { if(!(x)) { std::cerr << "failed: " << #x << '\n'; return EXIT_FAILURE; } } while(false)
int main(){
 CHECK(level_bytes({4,4},Format::rgba8)==64);
 CHECK(level_bytes({4,4},Format::bc1)==8);
 CHECK(level_bytes({1,1},Format::bc7)==16);
 CHECK(level_bytes({5,5},Format::bc1)==32);
 CHECK(!level_bytes({0,1},Format::bc1));
 CHECK(!level_bytes({UINT32_MAX,UINT32_MAX},Format::rgba8));
 CHECK(max_mips({7,3})==3);
 CHECK(chain_bytes({4,4},Format::rgba8,3)==84);
 CHECK(!chain_bytes({4,4},Format::rgba8,4));
 Texture t{{4,4},Format::rgba8,3,true,true,true};
 auto p=plan_mips(t,1);
 CHECK(p && p->before==84 && p->after==20 && p->levels==2);
 t.app_owned=false;CHECK(!plan_mips(t,1));
 t.app_owned=true;t.sampled_only=false;CHECK(!plan_mips(t,1));
 CHECK(pressure(90,100,Pressure::normal)==Pressure::high);
 CHECK(pressure(80,100,Pressure::high)==Pressure::high);
 CHECK(pressure(75,100,Pressure::high)==Pressure::normal);
 CHECK(pressure(90,0,Pressure::high)==Pressure::normal);
 CHECK(can_stage({100,50,10},40,60));
 CHECK(!can_stage({100,50,11},40,60));
 CHECK(!can_stage({100,50,10},40,61));
}
