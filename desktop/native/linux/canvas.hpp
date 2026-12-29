#pragma once

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <vector>

namespace atlas {

constexpr int kCanvasWidth = 1280;
constexpr int kCanvasHeight = 800;

struct Rect {
  int x = 0;
  int y = 0;
  int width = 0;
  int height = 0;
};

struct CanvasTransform {
  double scale = 1.0;
  int drawn_width = 0;
  int drawn_height = 0;

  static CanvasTransform for_window(int win_w, int win_h) {
    CanvasTransform t;
    if (win_w <= 0 || win_h <= 0) {
      t.scale = 1.0;
      return t;
    }
    t.scale = std::min(static_cast<double>(kCanvasWidth) / static_cast<double>(win_w),
                       static_cast<double>(kCanvasHeight) / static_cast<double>(win_h));
    t.drawn_width = std::clamp(static_cast<int>(std::lround(win_w * t.scale)), 1, kCanvasWidth);
    t.drawn_height = std::clamp(static_cast<int>(std::lround(win_h * t.scale)), 1, kCanvasHeight);
    return t;
  }

  bool is_inside_drawn(double cx, double cy) const {
    return cx >= 0.0 && cy >= 0.0 && cx < static_cast<double>(drawn_width) &&
           cy < static_cast<double>(drawn_height);
  }

  bool resolve_element_point(bool has_frame, const Rect& frame, double& cx, double& cy) const {
    if (has_frame) {
      cx = static_cast<double>(frame.x) + static_cast<double>(frame.width) / 2.0;
      cy = static_cast<double>(frame.y) + static_cast<double>(frame.height) / 2.0;
    } else {
      cx = static_cast<double>(drawn_width) / 2.0;
      cy = static_cast<double>(drawn_height) / 2.0;
    }
    return is_inside_drawn(cx, cy);
  }

  void canvas_to_window_local(double cx, double cy, int& wx, int& wy) const {
    wx = static_cast<int>(std::floor(cx / scale));
    wy = static_cast<int>(std::floor(cy / scale));
  }

  Rect global_to_canvas(const Rect& global_elem, const Rect& win_rect) const {
    Rect out;
    out.x = static_cast<int>(std::lround((global_elem.x - win_rect.x) * scale));
    out.y = static_cast<int>(std::lround((global_elem.y - win_rect.y) * scale));
    out.width = static_cast<int>(std::lround(global_elem.width * scale));
    out.height = static_cast<int>(std::lround(global_elem.height * scale));
    return out;
  }
};

// Scales an RGB24 source image (src_w x src_h) onto a 1280x800 RGB24 canvas at top-left (0, 0),
// filling the remaining letterbox/pillarbox area with black (0, 0, 0).
inline std::vector<uint8_t> render_to_canvas(const uint8_t* src_rgb, int src_w, int src_h,
                                             const CanvasTransform& t) {
  std::vector<uint8_t> canvas(static_cast<size_t>(kCanvasWidth) * kCanvasHeight * 3, 0);
  if (!src_rgb || src_w <= 0 || src_h <= 0 || t.drawn_width <= 0 || t.drawn_height <= 0) {
    return canvas;
  }
  const double inv_scale_x = static_cast<double>(src_w) / static_cast<double>(t.drawn_width);
  const double inv_scale_y = static_cast<double>(src_h) / static_cast<double>(t.drawn_height);
  for (int dy = 0; dy < t.drawn_height; ++dy) {
    double sy_f = (static_cast<double>(dy) + 0.5) * inv_scale_y - 0.5;
    int sy0 = std::clamp(static_cast<int>(std::floor(sy_f)), 0, src_h - 1);
    int sy1 = std::min(sy0 + 1, src_h - 1);
    double fy = std::clamp(sy_f - sy0, 0.0, 1.0);
    uint8_t* dst_row = canvas.data() + static_cast<size_t>(dy) * kCanvasWidth * 3;
    const uint8_t* row0 = src_rgb + static_cast<size_t>(sy0) * src_w * 3;
    const uint8_t* row1 = src_rgb + static_cast<size_t>(sy1) * src_w * 3;
    for (int dx = 0; dx < t.drawn_width; ++dx) {
      double sx_f = (static_cast<double>(dx) + 0.5) * inv_scale_x - 0.5;
      int sx0 = std::clamp(static_cast<int>(std::floor(sx_f)), 0, src_w - 1);
      int sx1 = std::min(sx0 + 1, src_w - 1);
      double fx = std::clamp(sx_f - sx0, 0.0, 1.0);
      for (int c = 0; c < 3; ++c) {
        double p00 = row0[sx0 * 3 + c];
        double p10 = row0[sx1 * 3 + c];
        double p01 = row1[sx0 * 3 + c];
        double p11 = row1[sx1 * 3 + c];
        double top = p00 + (p10 - p00) * fx;
        double bot = p01 + (p11 - p01) * fx;
        int val = static_cast<int>(std::lround(top + (bot - top) * fy));
        dst_row[dx * 3 + c] = static_cast<uint8_t>(std::clamp(val, 0, 255));
      }
    }
  }
  return canvas;
}

}  // namespace atlas
