#pragma once
#include <vulkan/vulkan.h>
namespace neurovram {
inline bool image_candidate(const VkImageCreateInfo& i) noexcept {
 constexpr VkImageUsageFlags allowed=VK_IMAGE_USAGE_SAMPLED_BIT|VK_IMAGE_USAGE_TRANSFER_DST_BIT;
 return i.pNext==nullptr && i.flags==0 &&
 i.imageType==VK_IMAGE_TYPE_2D && i.format==VK_FORMAT_BC7_UNORM_BLOCK &&
 i.extent.width>=512 && i.extent.height>=512 && i.extent.depth==1 &&
 i.arrayLayers==1 && i.mipLevels>0 && i.samples==VK_SAMPLE_COUNT_1_BIT &&
 i.tiling==VK_IMAGE_TILING_OPTIMAL && i.sharingMode==VK_SHARING_MODE_EXCLUSIVE &&
 (i.usage&allowed)==allowed && (i.usage&~allowed)==0 &&
 i.initialLayout==VK_IMAGE_LAYOUT_UNDEFINED;
}
// Classification is only a prefilter. It never authorizes replacement.
// Track complete uploads, memory suballocation, views, descriptors,
// queue ownership and in-flight references before considering conversion.
}
