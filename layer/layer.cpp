#include <vulkan/vk_layer.h>
#include "../include/neurovram/image_candidate.hpp"
#include <mutex>
#include <unordered_map>
#include <cstdio>
#include <cstring>
#include <type_traits>
#define EXPORT extern "C" __attribute__((visibility("default")))
namespace {
struct Instance { PFN_vkGetInstanceProcAddr gpa; VkInstance handle; };
struct ImageRecord { VkDeviceMemory memory{}; VkDeviceSize offset{}; bool candidate{}; };
struct Device { PFN_vkGetDeviceProcAddr gpa; unsigned long long candidates=0, bytes=0, live=0, peak=0; std::unordered_map<VkDeviceMemory,VkDeviceSize> allocations; std::unordered_map<VkImage,ImageRecord> images; unsigned long long candidateBinds=0, nonzeroOffsets=0; };
std::mutex mutex;
std::unordered_map<void*,Instance> instances;
std::unordered_map<void*,Device> devices;
template<class T> void* key(T h){return *reinterpret_cast<void**>(h);}
template<class T> T* chain(const void* p,VkLayerFunction f){
 auto c=reinterpret_cast<const VkBaseInStructure*>(p);
 while(c){if(c->sType==(std::is_same_v<T,VkLayerInstanceCreateInfo>?VK_STRUCTURE_TYPE_LOADER_INSTANCE_CREATE_INFO:VK_STRUCTURE_TYPE_LOADER_DEVICE_CREATE_INFO)){
 auto x=reinterpret_cast<const T*>(c);if(x->function==f)return const_cast<T*>(x);}
 c=c->pNext;}return nullptr;
}
PFN_vkGetDeviceProcAddr dg(VkDevice d){std::lock_guard l(mutex);return devices.at(key(d)).gpa;}
PFN_vkGetInstanceProcAddr ig(void* k){std::lock_guard l(mutex);auto i=instances.find(k);return i==instances.end()?nullptr:i->second.gpa;}
}
EXPORT VKAPI_ATTR PFN_vkVoidFunction VKAPI_CALL nvGIPA(VkInstance,const char*);
EXPORT VKAPI_ATTR PFN_vkVoidFunction VKAPI_CALL nvGDPA(VkDevice,const char*);
EXPORT VKAPI_ATTR VkResult VKAPI_CALL nvCreateInstance(const VkInstanceCreateInfo* c,const VkAllocationCallbacks* a,VkInstance* i){
 auto link=chain<VkLayerInstanceCreateInfo>(c->pNext,VK_LAYER_LINK_INFO);if(!link)return VK_ERROR_INITIALIZATION_FAILED;
 auto g=link->u.pLayerInfo->pfnNextGetInstanceProcAddr;auto fn=reinterpret_cast<PFN_vkCreateInstance>(g(nullptr,"vkCreateInstance"));link->u.pLayerInfo=link->u.pLayerInfo->pNext;
 auto r=fn(c,a,i);if(r==VK_SUCCESS){std::lock_guard l(mutex);instances.emplace(key(*i),Instance{g,*i});}return r;
}
EXPORT VKAPI_ATTR void VKAPI_CALL nvDestroyInstance(VkInstance i,const VkAllocationCallbacks* a){
 auto k=key(i);auto g=ig(k);{std::lock_guard l(mutex);instances.erase(k);}reinterpret_cast<PFN_vkDestroyInstance>(g(i,"vkDestroyInstance"))(i,a);
}
EXPORT VKAPI_ATTR VkResult VKAPI_CALL nvCreateDevice(VkPhysicalDevice p,const VkDeviceCreateInfo* c,const VkAllocationCallbacks* a,VkDevice* d){
 auto link=chain<VkLayerDeviceCreateInfo>(c->pNext,VK_LAYER_LINK_INFO);if(!link)return VK_ERROR_INITIALIZATION_FAILED;
 auto g=link->u.pLayerInfo->pfnNextGetInstanceProcAddr;auto gd=link->u.pLayerInfo->pfnNextGetDeviceProcAddr;VkInstance parent{};{std::lock_guard l(mutex);auto it=instances.find(key(p));if(it==instances.end())return VK_ERROR_INITIALIZATION_FAILED;parent=it->second.handle;}auto fn=reinterpret_cast<PFN_vkCreateDevice>(g(parent,"vkCreateDevice"));if(!fn)return VK_ERROR_INITIALIZATION_FAILED;
 link->u.pLayerInfo=link->u.pLayerInfo->pNext;auto r=fn(p,c,a,d);if(r==VK_SUCCESS){std::lock_guard l(mutex);devices.emplace(key(*d),Device{gd});std::fprintf(stderr,"[NeuroVRAM] observation enabled\n");}return r;
}
EXPORT VKAPI_ATTR void VKAPI_CALL nvDestroyDevice(VkDevice d,const VkAllocationCallbacks* a){
 auto k=key(d);auto g=dg(d);{std::lock_guard l(mutex);const auto& x=devices.at(k);std::fprintf(stderr,"[NeuroVRAM] cumulative candidates=%llu requirement bytes=%llu\n",x.candidates,x.bytes);std::fprintf(stderr,"[NeuroVRAM] live allocation bytes=%llu peak allocation bytes=%llu\n",x.live,x.peak);std::fprintf(stderr,"[NeuroVRAM] candidate binds=%llu nonzero offsets=%llu live images=%zu\n",x.candidateBinds,x.nonzeroOffsets,x.images.size());devices.erase(k);}reinterpret_cast<PFN_vkDestroyDevice>(g(d,"vkDestroyDevice"))(d,a);
}
EXPORT VKAPI_ATTR VkResult VKAPI_CALL nvCreateImage(VkDevice d,const VkImageCreateInfo* c,const VkAllocationCallbacks* a,VkImage* i){
 auto g=dg(d);auto r=reinterpret_cast<PFN_vkCreateImage>(g(d,"vkCreateImage"))(d,c,a,i);
 if(r==VK_SUCCESS){bool candidate=neurovram::image_candidate(*c);{std::lock_guard l(mutex);devices.at(key(d)).images.emplace(*i,ImageRecord{VK_NULL_HANDLE,0,candidate});}if(candidate){VkMemoryRequirements req{};reinterpret_cast<PFN_vkGetImageMemoryRequirements>(g(d,"vkGetImageMemoryRequirements"))(d,*i,&req);std::lock_guard l(mutex);auto& x=devices.at(key(d));++x.candidates;x.bytes+=req.size;}}
 return r;
}
#define MATCH(n,f) if(std::strcmp(name,n)==0)return reinterpret_cast<PFN_vkVoidFunction>(f)
EXPORT VKAPI_ATTR VkResult VKAPI_CALL nvAllocateMemory(VkDevice d,const VkMemoryAllocateInfo* c,const VkAllocationCallbacks* a,VkDeviceMemory* m){
 auto r=reinterpret_cast<PFN_vkAllocateMemory>(dg(d)(d,"vkAllocateMemory"))(d,c,a,m);
 if(r==VK_SUCCESS){std::lock_guard l(mutex);auto& x=devices.at(key(d));x.allocations.emplace(*m,c->allocationSize);x.live+=c->allocationSize;if(x.live>x.peak)x.peak=x.live;}return r;
}
EXPORT VKAPI_ATTR void VKAPI_CALL nvFreeMemory(VkDevice d,VkDeviceMemory m,const VkAllocationCallbacks* a){
 {std::lock_guard l(mutex);auto& x=devices.at(key(d));auto it=x.allocations.find(m);if(it!=x.allocations.end()){x.live-=it->second;x.allocations.erase(it);}}
 reinterpret_cast<PFN_vkFreeMemory>(dg(d)(d,"vkFreeMemory"))(d,m,a);
}
static void recordBind(VkDevice d,VkImage i,VkDeviceMemory m,VkDeviceSize offset){
 std::lock_guard l(mutex);auto& x=devices.at(key(d));auto it=x.images.find(i);if(it==x.images.end())return;
 it->second.memory=m;it->second.offset=offset;if(it->second.candidate){++x.candidateBinds;if(offset)++x.nonzeroOffsets;}
}
EXPORT VKAPI_ATTR VkResult VKAPI_CALL nvBindImageMemory(VkDevice d,VkImage i,VkDeviceMemory m,VkDeviceSize offset){
 auto r=reinterpret_cast<PFN_vkBindImageMemory>(dg(d)(d,"vkBindImageMemory"))(d,i,m,offset);if(r==VK_SUCCESS)recordBind(d,i,m,offset);return r;
}
static VkResult bind2(VkDevice d,uint32_t n,const VkBindImageMemoryInfo* b,const char* name){
 auto fn=reinterpret_cast<PFN_vkBindImageMemory2>(dg(d)(d,name));if(!fn)return VK_ERROR_EXTENSION_NOT_PRESENT;auto r=fn(d,n,b);if(r==VK_SUCCESS)for(uint32_t i=0;i<n;++i)recordBind(d,b[i].image,b[i].memory,b[i].memoryOffset);return r;
}
EXPORT VKAPI_ATTR VkResult VKAPI_CALL nvBindImageMemory2(VkDevice d,uint32_t n,const VkBindImageMemoryInfo* b){return bind2(d,n,b,"vkBindImageMemory2");}
EXPORT VKAPI_ATTR VkResult VKAPI_CALL nvBindImageMemory2KHR(VkDevice d,uint32_t n,const VkBindImageMemoryInfo* b){return bind2(d,n,b,"vkBindImageMemory2KHR");}
EXPORT VKAPI_ATTR void VKAPI_CALL nvDestroyImage(VkDevice d,VkImage i,const VkAllocationCallbacks* a){
 {std::lock_guard l(mutex);devices.at(key(d)).images.erase(i);}reinterpret_cast<PFN_vkDestroyImage>(dg(d)(d,"vkDestroyImage"))(d,i,a);
}
EXPORT VKAPI_ATTR PFN_vkVoidFunction VKAPI_CALL nvGDPA(VkDevice d,const char* name){
 MATCH("vkGetDeviceProcAddr",nvGDPA);if(!d)return nullptr;MATCH("vkDestroyDevice",nvDestroyDevice);MATCH("vkCreateImage",nvCreateImage);MATCH("vkAllocateMemory",nvAllocateMemory);MATCH("vkFreeMemory",nvFreeMemory);MATCH("vkBindImageMemory",nvBindImageMemory);MATCH("vkDestroyImage",nvDestroyImage);if(std::strcmp(name,"vkBindImageMemory2")==0 && dg(d)(d,name))return reinterpret_cast<PFN_vkVoidFunction>(nvBindImageMemory2);if(std::strcmp(name,"vkBindImageMemory2KHR")==0 && dg(d)(d,name))return reinterpret_cast<PFN_vkVoidFunction>(nvBindImageMemory2KHR);return dg(d)(d,name);
}
EXPORT VKAPI_ATTR PFN_vkVoidFunction VKAPI_CALL nvGIPA(VkInstance i,const char* name){
 MATCH("vkGetInstanceProcAddr",nvGIPA);MATCH("vkCreateInstance",nvCreateInstance);if(!i)return nullptr;
 MATCH("vkGetDeviceProcAddr",nvGDPA);MATCH("vkDestroyInstance",nvDestroyInstance);MATCH("vkCreateDevice",nvCreateDevice);MATCH("vkDestroyDevice",nvDestroyDevice);MATCH("vkCreateImage",nvCreateImage);MATCH("vkAllocateMemory",nvAllocateMemory);MATCH("vkFreeMemory",nvFreeMemory);MATCH("vkBindImageMemory",nvBindImageMemory);MATCH("vkDestroyImage",nvDestroyImage);
 auto g=ig(key(i));return g?g(i,name):nullptr;
}
EXPORT VKAPI_ATTR VkResult VKAPI_CALL vkNegotiateLoaderLayerInterfaceVersion(VkNegotiateLayerInterface* v){
 if(!v||v->loaderLayerInterfaceVersion<2)return VK_ERROR_INITIALIZATION_FAILED;
 v->loaderLayerInterfaceVersion=2;v->pfnGetInstanceProcAddr=nvGIPA;v->pfnGetDeviceProcAddr=nvGDPA;v->pfnGetPhysicalDeviceProcAddr=nullptr;return VK_SUCCESS;
}
