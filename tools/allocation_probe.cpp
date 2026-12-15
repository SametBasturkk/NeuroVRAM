#include <string>
#include <vulkan/vulkan.h>
#include <cstdio>
#include <cstdlib>
#include <vector>
#include <stdexcept>
static void check(VkResult r){if(r!=VK_SUCCESS)throw std::runtime_error("VkResult "+std::to_string(r));}
int main(){
 VkInstance instance{}; VkDevice device{};
 try {
 VkApplicationInfo app{VK_STRUCTURE_TYPE_APPLICATION_INFO};app.apiVersion=VK_API_VERSION_1_2;
 VkInstanceCreateInfo ci{VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO};ci.pApplicationInfo=&app;check(vkCreateInstance(&ci,nullptr,&instance));
 uint32_t n=0;check(vkEnumeratePhysicalDevices(instance,&n,nullptr));std::vector<VkPhysicalDevice> ps(n);check(vkEnumeratePhysicalDevices(instance,&n,ps.data()));
 VkPhysicalDevice p{};for(auto x:ps){VkPhysicalDeviceProperties props{};vkGetPhysicalDeviceProperties(x,&props);if(props.vendorID==0x1002 && props.deviceID==0x13fe){p=x;break;}}
 if(!p)throw std::runtime_error("BC-250 not found");
 VkPhysicalDeviceFeatures f{};vkGetPhysicalDeviceFeatures(p,&f);if(!f.textureCompressionBC)throw std::runtime_error("BC unsupported");
 uint32_t qn=0;vkGetPhysicalDeviceQueueFamilyProperties(p,&qn,nullptr);std::vector<VkQueueFamilyProperties> qs(qn);vkGetPhysicalDeviceQueueFamilyProperties(p,&qn,qs.data());uint32_t q=0;while(q<qn && !(qs[q].queueFlags&VK_QUEUE_GRAPHICS_BIT))++q;if(q==qn)throw std::runtime_error("No graphics queue");
 float priority=1;VkDeviceQueueCreateInfo qi{VK_STRUCTURE_TYPE_DEVICE_QUEUE_CREATE_INFO};qi.queueFamilyIndex=q;qi.queueCount=1;qi.pQueuePriorities=&priority;
 VkPhysicalDeviceFeatures enabled{};enabled.textureCompressionBC=VK_TRUE;VkDeviceCreateInfo di{VK_STRUCTURE_TYPE_DEVICE_CREATE_INFO};di.queueCreateInfoCount=1;di.pQueueCreateInfos=&qi;di.pEnabledFeatures=&enabled;check(vkCreateDevice(p,&di,nullptr,&device));
 VkPhysicalDeviceMemoryProperties mp{};vkGetPhysicalDeviceMemoryProperties(p,&mp);
 for(uint32_t size:{1024u,2048u,4096u})for(VkFormat fmt:{VK_FORMAT_BC7_UNORM_BLOCK,VK_FORMAT_BC1_RGBA_UNORM_BLOCK}){
 VkImageCreateInfo im{VK_STRUCTURE_TYPE_IMAGE_CREATE_INFO};im.imageType=VK_IMAGE_TYPE_2D;im.format=fmt;im.extent={size,size,1};im.mipLevels=1;im.arrayLayers=1;im.samples=VK_SAMPLE_COUNT_1_BIT;im.tiling=VK_IMAGE_TILING_OPTIMAL;im.usage=VK_IMAGE_USAGE_SAMPLED_BIT|VK_IMAGE_USAGE_TRANSFER_DST_BIT;im.sharingMode=VK_SHARING_MODE_EXCLUSIVE;
 VkImage image{};check(vkCreateImage(device,&im,nullptr,&image));VkMemoryRequirements req{};vkGetImageMemoryRequirements(device,image,&req);
 uint32_t t=0;while(t<mp.memoryTypeCount && (!(req.memoryTypeBits&(1u<<t)) || !(mp.memoryTypes[t].propertyFlags&VK_MEMORY_PROPERTY_DEVICE_LOCAL_BIT)))++t;
 if(t==mp.memoryTypeCount){vkDestroyImage(device,image,nullptr);throw std::runtime_error("No device local type");}
 VkMemoryAllocateInfo ai{VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO};ai.allocationSize=req.size;ai.memoryTypeIndex=t;VkDeviceMemory mem{};auto r=vkAllocateMemory(device,&ai,nullptr,&mem);if(r!=VK_SUCCESS){vkDestroyImage(device,image,nullptr);check(r);}
 r=vkBindImageMemory(device,image,mem,0);
 if(r==VK_SUCCESS)std::printf("%u %s allocation=%llu bytes heap=%u alignment=%llu\n",size,fmt==VK_FORMAT_BC7_UNORM_BLOCK?"BC7":"BC1",(unsigned long long)req.size,mp.memoryTypes[t].heapIndex,(unsigned long long)req.alignment);
 vkDestroyImage(device,image,nullptr);vkFreeMemory(device,mem,nullptr);check(r);
 }
 vkDestroyDevice(device,nullptr);vkDestroyInstance(instance,nullptr);return 0;
 }catch(const std::exception& e){std::fprintf(stderr,"%s\n",e.what());if(device)vkDestroyDevice(device,nullptr);if(instance)vkDestroyInstance(instance,nullptr);return 1;}
}
