#pragma once

#include <algorithm>
#include <cmath>
#include <optional>
#include <vector>

#include "canvas.hpp"

namespace atlas {

struct X11StackWindow {
  int pid = 0;
  Rect bounds;
};

inline bool rects_match(const Rect& a, const Rect& b, int tolerance = 2) {
  return std::abs(a.x - b.x) <= tolerance && std::abs(a.y - b.y) <= tolerance &&
         std::abs(a.width - b.width) <= tolerance && std::abs(a.height - b.height) <= tolerance;
}

inline std::vector<Rect> subtract_rect(const Rect& rect, const Rect& cut) {
  int ix0 = std::max(rect.x, cut.x);
  int iy0 = std::max(rect.y, cut.y);
  int ix1 = std::min(rect.x + rect.width, cut.x + cut.width);
  int iy1 = std::min(rect.y + rect.height, cut.y + cut.height);
  if (ix1 <= ix0 || iy1 <= iy0) return {rect};

  std::vector<Rect> remaining;
  if (iy0 > rect.y) {
    remaining.push_back(Rect{rect.x, rect.y, rect.width, iy0 - rect.y});
  }
  if (iy1 < rect.y + rect.height) {
    remaining.push_back(Rect{rect.x, iy1, rect.width, rect.y + rect.height - iy1});
  }
  if (ix0 > rect.x) {
    remaining.push_back(Rect{rect.x, iy0, ix0 - rect.x, iy1 - iy0});
  }
  if (ix1 < rect.x + rect.width) {
    remaining.push_back(Rect{ix1, iy0, rect.x + rect.width - ix1, iy1 - iy0});
  }
  return remaining;
}

/// Computes the portions of `atlas_rects` actually exposed (not covered by a non-Atlas window
/// higher in the front-to-back stacking list). Fails closed to the full `atlas_rects` when
/// `atlas_pid` is absent, the window list is empty, or an Atlas rect cannot be matched.
inline std::vector<Rect> exposed_atlas_rects(const std::vector<Rect>& atlas_rects,
                                             std::optional<int> atlas_pid,
                                             const std::vector<X11StackWindow>& front_to_back) {
  if (atlas_rects.empty()) return {};
  if (!atlas_pid.has_value() || *atlas_pid <= 0 || front_to_back.empty()) return atlas_rects;

  std::vector<Rect> result;
  for (const auto& target : atlas_rects) {
    auto it = std::find_if(front_to_back.begin(), front_to_back.end(), [&](const X11StackWindow& w) {
      return w.pid == *atlas_pid && rects_match(w.bounds, target);
    });
    if (it == front_to_back.end()) {
      result.push_back(target);
      continue;
    }
    std::vector<Rect> pieces = {target};
    for (auto above = front_to_back.begin(); above != it; ++above) {
      if (above->pid == *atlas_pid) continue;
      std::vector<Rect> next;
      for (const auto& piece : pieces) {
        auto parts = subtract_rect(piece, above->bounds);
        next.insert(next.end(), parts.begin(), parts.end());
      }
      pieces = std::move(next);
      if (pieces.empty()) break;
    }
    result.insert(result.end(), pieces.begin(), pieces.end());
  }
  return result;
}

}  // namespace atlas
