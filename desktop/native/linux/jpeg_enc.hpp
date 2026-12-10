#pragma once

#include <cstdint>
#include <vector>

namespace atlas {

// Encodes an RGB24 buffer (width * height * 3 bytes) as a standard baseline JFIF JPEG (SOF0).
std::vector<uint8_t> encode_jpeg_rgb(const uint8_t* rgb, int width, int height, int quality = 80);

}  // namespace atlas
