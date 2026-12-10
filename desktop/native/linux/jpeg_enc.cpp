#include "jpeg_enc.hpp"

#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>

namespace atlas {
namespace {

constexpr uint8_t kZigZag[64] = {
    0,  1,  8,  16, 9,  2,  3,  10, 17, 24, 32, 25, 18, 11, 4,  5,
    12, 19, 26, 33, 40, 48, 41, 34, 27, 20, 13, 6,  7,  14, 21, 28,
    35, 42, 49, 56, 57, 50, 43, 36, 29, 22, 15, 23, 30, 37, 44, 51,
    58, 59, 52, 45, 38, 31, 39, 46, 53, 60, 61, 54, 47, 55, 62, 63,
};

constexpr uint8_t kStdQuantY[64] = {
    16, 11, 10, 16, 24,  40,  51,  61,  12, 12, 14, 19, 26,  58,  60,  55,
    14, 13, 16, 24, 40,  57,  69,  56,  14, 17, 22, 29, 51,  87,  80,  62,
    18, 22, 37, 56, 68,  109, 103, 77,  24, 35, 55, 64, 81,  104, 113, 92,
    49, 64, 78, 87, 103, 121, 120, 101, 72, 92, 95, 98, 112, 100, 103, 99,
};

constexpr uint8_t kStdQuantC[64] = {
    17, 18, 24, 47, 99, 99, 99, 99, 18, 21, 26, 66, 99, 99, 99, 99,
    24, 26, 56, 99, 99, 99, 99, 99, 47, 66, 99, 99, 99, 99, 99, 99,
    99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99,
    99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99,
};

// Standard ITU-T T.81 Annex K Huffman tables.
constexpr uint8_t kDcLumBits[16] = {0, 1, 5, 1, 1, 1, 1, 1, 1, 0, 0, 0, 0, 0, 0, 0};
constexpr uint8_t kDcLumVals[12] = {0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11};

constexpr uint8_t kDcChrBits[16] = {0, 3, 1, 1, 1, 1, 1, 1, 1, 1, 1, 0, 0, 0, 0, 0};
constexpr uint8_t kDcChrVals[12] = {0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11};

constexpr uint8_t kAcLumBits[16] = {0, 2, 1, 3, 3, 2, 4, 3, 5, 5, 4, 4, 0, 0, 1, 125};
constexpr uint8_t kAcLumVals[162] = {
    0x01, 0x02, 0x03, 0x00, 0x04, 0x11, 0x05, 0x12, 0x21, 0x31, 0x41, 0x06, 0x13, 0x51, 0x61, 0x07,
    0x22, 0x71, 0x14, 0x32, 0x81, 0x91, 0xa1, 0x08, 0x23, 0x42, 0xb1, 0xc1, 0x15, 0x52, 0xd1, 0xf0,
    0x24, 0x33, 0x62, 0x72, 0x82, 0x09, 0x0a, 0x16, 0x17, 0x18, 0x19, 0x1a, 0x25, 0x26, 0x27, 0x28,
    0x29, 0x2a, 0x34, 0x35, 0x36, 0x37, 0x38, 0x39, 0x3a, 0x43, 0x44, 0x45, 0x46, 0x47, 0x48, 0x49,
    0x4a, 0x53, 0x54, 0x55, 0x56, 0x57, 0x58, 0x59, 0x5a, 0x63, 0x64, 0x65, 0x66, 0x67, 0x68, 0x69,
    0x6a, 0x73, 0x74, 0x75, 0x76, 0x77, 0x78, 0x79, 0x7a, 0x83, 0x84, 0x85, 0x86, 0x87, 0x88, 0x89,
    0x8a, 0x92, 0x93, 0x94, 0x95, 0x96, 0x97, 0x98, 0x99, 0x9a, 0xa2, 0xa3, 0xa4, 0xa5, 0xa6, 0xa7,
    0xa8, 0xa9, 0xaa, 0xb2, 0xb3, 0xb4, 0xb5, 0xb6, 0xb7, 0xb8, 0xb9, 0xba, 0xc2, 0xc3, 0xc4, 0xc5,
    0xc6, 0xc7, 0xc8, 0xc9, 0xca, 0xd2, 0xd3, 0xd4, 0xd5, 0xd6, 0xd7, 0xd8, 0xd9, 0xda, 0xe1, 0xe2,
    0xe3, 0xe4, 0xe5, 0xe6, 0xe7, 0xe8, 0xe9, 0xea, 0xf1, 0xf2, 0xf3, 0xf4, 0xf5, 0xf6, 0xf7, 0xf8,
    0xf9, 0xfa,
};

constexpr uint8_t kAcChrBits[16] = {0, 2, 1, 2, 4, 4, 3, 4, 7, 5, 4, 4, 0, 1, 2, 119};
constexpr uint8_t kAcChrVals[162] = {
    0x00, 0x01, 0x02, 0x03, 0x11, 0x04, 0x05, 0x21, 0x31, 0x06, 0x12, 0x41, 0x51, 0x07, 0x61, 0x71,
    0x13, 0x22, 0x32, 0x81, 0x08, 0x14, 0x42, 0x91, 0xa1, 0xb1, 0xc1, 0x09, 0x23, 0x33, 0x52, 0xf0,
    0x15, 0x62, 0x72, 0xd1, 0x0a, 0x16, 0x24, 0x34, 0xe1, 0x25, 0xf1, 0x17, 0x18, 0x19, 0x1a, 0x26,
    0x27, 0x28, 0x29, 0x2a, 0x35, 0x36, 0x37, 0x38, 0x39, 0x3a, 0x43, 0x44, 0x45, 0x46, 0x47, 0x48,
    0x49, 0x4a, 0x53, 0x54, 0x55, 0x56, 0x57, 0x58, 0x59, 0x5a, 0x63, 0x64, 0x65, 0x66, 0x67, 0x68,
    0x69, 0x6a, 0x73, 0x74, 0x75, 0x76, 0x77, 0x78, 0x79, 0x7a, 0x82, 0x83, 0x84, 0x85, 0x86, 0x87,
    0x88, 0x89, 0x8a, 0x92, 0x93, 0x94, 0x95, 0x96, 0x97, 0x98, 0x99, 0x9a, 0xa2, 0xa3, 0xa4, 0xa5,
    0xa6, 0xa7, 0xa8, 0xa9, 0xaa, 0xb2, 0xb3, 0xb4, 0xb5, 0xb6, 0xb7, 0xb8, 0xb9, 0xba, 0xc2, 0xc3,
    0xc4, 0xc5, 0xc6, 0xc7, 0xc8, 0xc9, 0xca, 0xd2, 0xd3, 0xd4, 0xd5, 0xd6, 0xd7, 0xd8, 0xd9, 0xda,
    0xe2, 0xe3, 0xe4, 0xe5, 0xe6, 0xe7, 0xe8, 0xe9, 0xea, 0xf2, 0xf3, 0xf4, 0xf5, 0xf6, 0xf7, 0xf8,
    0xf9, 0xfa,
};

struct HuffTable {
  uint16_t code[256] = {};
  uint8_t len[256] = {};
};

HuffTable build_huff(const uint8_t bits[16], const uint8_t* vals) {
  HuffTable ht;
  uint16_t code = 0;
  size_t k = 0;
  for (int bitlen = 1; bitlen <= 16; ++bitlen) {
    for (int i = 0; i < bits[bitlen - 1]; ++i) {
      uint8_t sym = vals[k++];
      ht.code[sym] = code;
      ht.len[sym] = static_cast<uint8_t>(bitlen);
      ++code;
    }
    code <<= 1;
  }
  return ht;
}

class BitWriter {
 public:
  explicit BitWriter(std::vector<uint8_t>& out) : out_(out) {}

  void put_bits(uint32_t value, int nbits) {
    bit_buf_ = (bit_buf_ << nbits) | (value & ((1u << nbits) - 1u));
    bit_count_ += nbits;
    while (bit_count_ >= 8) {
      bit_count_ -= 8;
      uint8_t b = static_cast<uint8_t>((bit_buf_ >> bit_count_) & 0xFF);
      out_.push_back(b);
      if (b == 0xFF) out_.push_back(0x00);
    }
  }

  void flush() {
    if (bit_count_ > 0) {
      put_bits((1u << (8 - bit_count_)) - 1u, 8 - bit_count_);
    }
  }

 private:
  std::vector<uint8_t>& out_;
  uint32_t bit_buf_ = 0;
  int bit_count_ = 0;
};

void write_u16(std::vector<uint8_t>& out, uint16_t v) {
  out.push_back(static_cast<uint8_t>(v >> 8));
  out.push_back(static_cast<uint8_t>(v & 0xFF));
}

void write_dht(std::vector<uint8_t>& out, uint8_t tc_th, const uint8_t bits[16],
               const uint8_t* vals, size_t nvals) {
  out.push_back(0xFF);
  out.push_back(0xC4);
  write_u16(out, static_cast<uint16_t>(2 + 1 + 16 + nvals));
  out.push_back(tc_th);
  out.insert(out.end(), bits, bits + 16);
  out.insert(out.end(), vals, vals + nvals);
}

// Fast 1D AAN-style separable 8x8 FDCT using precomputed cosine matrix.
const std::array<std::array<float, 8>, 8>& dct_cos() {
  static const auto table = [] {
    std::array<std::array<float, 8>, 8> c{};
    constexpr float kPi = 3.14159265358979323846f;
    for (int u = 0; u < 8; ++u) {
      float alpha = (u == 0) ? (1.0f / std::sqrt(8.0f)) : (0.5f);
      for (int x = 0; x < 8; ++x) {
        c[u][x] = alpha * std::cos(((2.0f * x + 1.0f) * u * kPi) / 16.0f);
      }
    }
    return c;
  }();
  return table;
}

void fdct_8x8(const float in[64], float out[64]) {
  const auto& c = dct_cos();
  float tmp[64];
  for (int y = 0; y < 8; ++y) {
    const float* row = in + y * 8;
    float* dst = tmp + y * 8;
    for (int u = 0; u < 8; ++u) {
      float sum = 0.0f;
      for (int x = 0; x < 8; ++x) sum += row[x] * c[u][x];
      dst[u] = sum;
    }
  }
  for (int u = 0; u < 8; ++u) {
    for (int v = 0; v < 8; ++v) {
      float sum = 0.0f;
      for (int y = 0; y < 8; ++y) sum += tmp[y * 8 + u] * c[v][y];
      out[v * 8 + u] = sum;
    }
  }
}

int bit_category(int val) {
  int v = val < 0 ? -val : val;
  int cat = 0;
  while (v > 0) {
    v >>= 1;
    ++cat;
  }
  return cat;
}

void encode_block(BitWriter& bw, const float block[64], const float inv_quant[64],
                  const HuffTable& dc_ht, const HuffTable& ac_ht, int& prev_dc) {
  float coeff[64];
  fdct_8x8(block, coeff);

  int zz[64];
  for (int i = 0; i < 64; ++i) {
    zz[i] = static_cast<int>(std::lround(coeff[kZigZag[i]] * inv_quant[i]));
  }

  int diff = zz[0] - prev_dc;
  prev_dc = zz[0];
  int cat = bit_category(diff);
  bw.put_bits(dc_ht.code[cat], dc_ht.len[cat]);
  if (cat > 0) {
    uint32_t bits = diff < 0 ? static_cast<uint32_t>(diff + ((1 << cat) - 1))
                             : static_cast<uint32_t>(diff);
    bw.put_bits(bits, cat);
  }

  int zero_run = 0;
  for (int i = 1; i < 64; ++i) {
    int v = zz[i];
    if (v == 0) {
      ++zero_run;
      continue;
    }
    while (zero_run >= 16) {
      bw.put_bits(ac_ht.code[0xF0], ac_ht.len[0xF0]);
      zero_run -= 16;
    }
    int ac_cat = bit_category(v);
    uint8_t sym = static_cast<uint8_t>((zero_run << 4) | ac_cat);
    bw.put_bits(ac_ht.code[sym], ac_ht.len[sym]);
    uint32_t bits = v < 0 ? static_cast<uint32_t>(v + ((1 << ac_cat) - 1))
                          : static_cast<uint32_t>(v);
    bw.put_bits(bits, ac_cat);
    zero_run = 0;
  }
  if (zero_run > 0) {
    bw.put_bits(ac_ht.code[0x00], ac_ht.len[0x00]);
  }
}

}  // namespace

std::vector<uint8_t> encode_jpeg_rgb(const uint8_t* rgb, int width, int height, int quality) {
  std::vector<uint8_t> out;
  if (!rgb || width <= 0 || height <= 0) return out;
  out.reserve(static_cast<size_t>(width) * height / 6 + 1024);

  quality = std::clamp(quality, 1, 100);
  int scale = quality < 50 ? (5000 / quality) : (200 - quality * 2);

  uint8_t qy[64];
  uint8_t qc[64];
  float inv_qy[64];
  float inv_qc[64];
  for (int i = 0; i < 64; ++i) {
    int yv = std::clamp((kStdQuantY[kZigZag[i]] * scale + 50) / 100, 1, 255);
    int cv = std::clamp((kStdQuantC[kZigZag[i]] * scale + 50) / 100, 1, 255);
    qy[i] = static_cast<uint8_t>(yv);
    qc[i] = static_cast<uint8_t>(cv);
    inv_qy[i] = 1.0f / static_cast<float>(yv);
    inv_qc[i] = 1.0f / static_cast<float>(cv);
  }

  // SOI
  out.push_back(0xFF);
  out.push_back(0xD8);

  // APP0 (JFIF)
  static constexpr uint8_t kApp0[] = {
      0xFF, 0xE0, 0x00, 0x10, 'J',  'F',  'I',  'F',  0x00,
      0x01, 0x01, 0x00, 0x00, 0x01, 0x00, 0x01, 0x00, 0x00,
  };
  out.insert(out.end(), std::begin(kApp0), std::end(kApp0));

  // DQT (Y and C)
  out.push_back(0xFF);
  out.push_back(0xDB);
  write_u16(out, 2 + 1 + 64);
  out.push_back(0x00);
  out.insert(out.end(), qy, qy + 64);

  out.push_back(0xFF);
  out.push_back(0xDB);
  write_u16(out, 2 + 1 + 64);
  out.push_back(0x01);
  out.insert(out.end(), qc, qc + 64);

  // SOF0 (Baseline DCT, 3 components, 4:4:4)
  out.push_back(0xFF);
  out.push_back(0xC0);
  write_u16(out, 2 + 1 + 2 + 2 + 1 + 3 * 3);
  out.push_back(8);
  write_u16(out, static_cast<uint16_t>(height));
  write_u16(out, static_cast<uint16_t>(width));
  out.push_back(3);
  out.push_back(1); out.push_back(0x11); out.push_back(0);
  out.push_back(2); out.push_back(0x11); out.push_back(1);
  out.push_back(3); out.push_back(0x11); out.push_back(1);

  // DHT
  write_dht(out, 0x00, kDcLumBits, kDcLumVals, sizeof(kDcLumVals));
  write_dht(out, 0x10, kAcLumBits, kAcLumVals, sizeof(kAcLumVals));
  write_dht(out, 0x01, kDcChrBits, kDcChrVals, sizeof(kDcChrVals));
  write_dht(out, 0x11, kAcChrBits, kAcChrVals, sizeof(kAcChrVals));

  // SOS
  out.push_back(0xFF);
  out.push_back(0xDA);
  write_u16(out, 2 + 1 + 3 * 2 + 3);
  out.push_back(3);
  out.push_back(1); out.push_back(0x00);
  out.push_back(2); out.push_back(0x11);
  out.push_back(3); out.push_back(0x11);
  out.push_back(0x00);
  out.push_back(0x3F);
  out.push_back(0x00);

  static const HuffTable dc_lum = build_huff(kDcLumBits, kDcLumVals);
  static const HuffTable ac_lum = build_huff(kAcLumBits, kAcLumVals);
  static const HuffTable dc_chr = build_huff(kDcChrBits, kDcChrVals);
  static const HuffTable ac_chr = build_huff(kAcChrBits, kAcChrVals);

  BitWriter bw(out);
  int prev_y = 0, prev_cb = 0, prev_cr = 0;
  float by[64], bcb[64], bcr[64];

  for (int y0 = 0; y0 < height; y0 += 8) {
    for (int x0 = 0; x0 < width; x0 += 8) {
      for (int dy = 0; dy < 8; ++dy) {
        int y = std::min(y0 + dy, height - 1);
        const uint8_t* row = rgb + static_cast<size_t>(y) * width * 3;
        for (int dx = 0; dx < 8; ++dx) {
          int x = std::min(x0 + dx, width - 1);
          float r = static_cast<float>(row[x * 3 + 0]);
          float g = static_cast<float>(row[x * 3 + 1]);
          float b = static_cast<float>(row[x * 3 + 2]);
          int idx = dy * 8 + dx;
          by[idx] = 0.299f * r + 0.587f * g + 0.114f * b - 128.0f;
          bcb[idx] = -0.168736f * r - 0.331264f * g + 0.5f * b;
          bcr[idx] = 0.5f * r - 0.418688f * g - 0.081312f * b;
        }
      }
      encode_block(bw, by, inv_qy, dc_lum, ac_lum, prev_y);
      encode_block(bw, bcb, inv_qc, dc_chr, ac_chr, prev_cb);
      encode_block(bw, bcr, inv_qc, dc_chr, ac_chr, prev_cr);
    }
  }

  bw.flush();
  // EOI
  out.push_back(0xFF);
  out.push_back(0xD9);
  return out;
}

}  // namespace atlas
