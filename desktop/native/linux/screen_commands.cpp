#include "app_commands.hpp"

#include <algorithm>
#include <chrono>
#include <cmath>
#include <string>
#include <vector>

#include "base64.hpp"
#include "jpeg_enc.hpp"
#include "keys.hpp"
#include "screen_rects.hpp"

namespace atlas {
namespace {

constexpr int kLongestEdge = 1400;
constexpr size_t kLongestText = 20000;

bool read_number(const Json& obj, const std::string& key, double& out) {
  const Json* v = obj.get(key);
  if (!v || !v->is_number()) return false;
  out = v->as_double();
  return std::isfinite(out);
}

bool read_button(const Json& req, int& out_btn) {
  const Json* b = req.get("button");
  if (!b || b->is_null()) {
    out_btn = 1;
    return true;
  }
  if (!b->is_string()) return false;
  if (b->s == "left") {
    out_btn = 1;
    return true;
  }
  if (b->s == "middle") {
    out_btn = 2;
    return true;
  }
  if (b->s == "right") {
    out_btn = 3;
    return true;
  }
  return false;
}

bool parse_rects(const Json* arr, std::vector<Rect>& out) {
  if (!arr || arr->is_null()) return true;
  if (!arr->is_array()) return false;
  for (const auto& item : arr->arr) {
    if (!item.is_object()) return false;
    double x = 0, y = 0, w = 0, h = 0;
    if (!read_number(item, "x", x) || !read_number(item, "y", y) ||
        !read_number(item, "width", w) || !read_number(item, "height", h)) {
      return false;
    }
    out.push_back(Rect{static_cast<int>(std::lround(x)), static_cast<int>(std::lround(y)),
                       static_cast<int>(std::lround(w)), static_cast<int>(std::lround(h))});
  }
  return true;
}

std::vector<uint8_t> scale_rgb(const X11CaptureImage& src, int dst_w, int dst_h) {
  std::vector<uint8_t> out(static_cast<size_t>(dst_w) * dst_h * 3, 0);
  if (src.width <= 0 || src.height <= 0 || dst_w <= 0 || dst_h <= 0) return out;
  for (int y = 0; y < dst_h; ++y) {
    int sy = std::min(src.height - 1,
                      static_cast<int>((static_cast<int64_t>(y) * src.height) / dst_h));
    for (int x = 0; x < dst_w; ++x) {
      int sx = std::min(src.width - 1,
                        static_cast<int>((static_cast<int64_t>(x) * src.width) / dst_w));
      const uint8_t* sp = src.rgb.data() + (static_cast<size_t>(sy) * src.width + sx) * 3;
      uint8_t* dp = out.data() + (static_cast<size_t>(y) * dst_w + x) * 3;
      dp[0] = sp[0];
      dp[1] = sp[1];
      dp[2] = sp[2];
    }
  }
  return out;
}

void paint_mask(std::vector<uint8_t>& rgb, int width, int height, const Rect& bounds, double scale,
                const std::vector<Rect>& rects) {
  for (const auto& r : rects) {
    int x0 = std::max(0, static_cast<int>(std::floor((r.x - bounds.x) * scale)));
    int y0 = std::max(0, static_cast<int>(std::floor((r.y - bounds.y) * scale)));
    int x1 = std::min(width, static_cast<int>(std::ceil((r.x + r.width - bounds.x) * scale)));
    int y1 = std::min(height, static_cast<int>(std::ceil((r.y + r.height - bounds.y) * scale)));
    for (int y = y0; y < y1; ++y) {
      uint8_t* row = rgb.data() + static_cast<size_t>(y) * width * 3;
      for (int x = x0; x < x1; ++x) {
        row[x * 3 + 0] = 20;
        row[x * 3 + 1] = 20;
        row[x * 3 + 2] = 26;
      }
    }
  }
}

}  // namespace

Json CommandDispatcher::handle_watch_screen_input(const Json& req) {
  const Json* on = req.get("on");
  if (!on || !on->is_bool()) return error_reply("bad_request");
  return ok_reply({});
}

Json CommandDispatcher::handle_screen_screenshot(const Json& req) {
  std::vector<Rect> atlas_rects;
  if (!parse_rects(req.get("atlas_rects"), atlas_rects)) return error_reply("bad_request");
  std::optional<int> atlas_pid;
  if (const Json* ap = req.get("atlas_pid"); ap && !ap->is_null()) {
    if (!ap->is_int() || ap->i <= 0) return error_reply("bad_request");
    atlas_pid = static_cast<int>(ap->i);
  }
  std::string disp_err = x11_.ensure_connected();
  if (!disp_err.empty()) return error_reply(disp_err);

  Rect bounds;
  auto cap = x11_.capture_screen(bounds);
  if (!cap || bounds.width <= 0 || bounds.height <= 0) return error_reply("capture_failed");

  std::vector<Rect> excluded =
      exposed_atlas_rects(atlas_rects, atlas_pid, x11_.on_screen_windows_front_to_back());

  double scale = std::min(1.0, static_cast<double>(kLongestEdge) /
                                   static_cast<double>(std::max(bounds.width, bounds.height)));
  int out_w = std::max(1, static_cast<int>(std::lround(bounds.width * scale)));
  int out_h = std::max(1, static_cast<int>(std::lround(bounds.height * scale)));

  std::vector<uint8_t> rgb = scale_rgb(*cap, out_w, out_h);
  paint_mask(rgb, out_w, out_h, bounds, scale, excluded);
  std::vector<uint8_t> jpeg = encode_jpeg_rgb(rgb.data(), out_w, out_h, 78);
  if (jpeg.empty()) return error_reply("capture_failed");

  std::vector<Json> excluded_json;
  excluded_json.reserve(excluded.size());
  for (const auto& r : excluded) {
    excluded_json.push_back(Json::make_object({{"x", Json::make_int(r.x)},
                                               {"y", Json::make_int(r.y)},
                                               {"width", Json::make_int(r.width)},
                                               {"height", Json::make_int(r.height)}}));
  }

  return ok_reply({
      {"image", Json::make_object({{"media_type", Json::make_string("image/jpeg")},
                                   {"data", Json::make_string(base64_encode(jpeg))}})},
      {"width", Json::make_int(out_w)},
      {"height", Json::make_int(out_h)},
      {"screen_bounds", Json::make_object({{"x", Json::make_int(bounds.x)},
                                           {"y", Json::make_int(bounds.y)},
                                           {"width", Json::make_int(bounds.width)},
                                           {"height", Json::make_int(bounds.height)}})},
      {"scale", Json::make_double(scale)},
      {"excluded_rects", Json::make_array(std::move(excluded_json))},
  });
}

Json CommandDispatcher::handle_screen_click(const Json& req) {
  double x = 0, y = 0;
  int btn = 1;
  if (!read_number(req, "x", x) || !read_number(req, "y", y) || !read_button(req, btn)) {
    return error_reply("bad_request");
  }
  int clicks = 1;
  if (const Json* c = req.get("clicks")) {
    if (!c->is_int() || c->i < 1 || c->i > 3) return error_reply("bad_request");
    clicks = static_cast<int>(c->i);
  }
  std::string disp_err = x11_.ensure_connected();
  if (!disp_err.empty()) return error_reply(disp_err);
  if (!x11_.screen_click(static_cast<int>(std::lround(x)), static_cast<int>(std::lround(y)), btn,
                         clicks)) {
    return error_reply("input_failed");
  }
  return ok_reply({{"via", Json::make_string("events")}});
}

Json CommandDispatcher::handle_screen_drag(const Json& req) {
  const Json* from = req.get("from");
  const Json* to = req.get("to");
  int btn = 1;
  double fx = 0, fy = 0, tx = 0, ty = 0;
  if (!from || !from->is_object() || !to || !to->is_object() || !read_button(req, btn) ||
      !read_number(*from, "x", fx) || !read_number(*from, "y", fy) ||
      !read_number(*to, "x", tx) || !read_number(*to, "y", ty)) {
    return error_reply("bad_request");
  }
  std::string disp_err = x11_.ensure_connected();
  if (!disp_err.empty()) return error_reply(disp_err);
  if (!x11_.screen_drag(static_cast<int>(std::lround(fx)), static_cast<int>(std::lround(fy)),
                        static_cast<int>(std::lround(tx)), static_cast<int>(std::lround(ty)),
                        btn)) {
    return error_reply("input_failed");
  }
  return ok_reply({{"via", Json::make_string("events")}});
}

Json CommandDispatcher::handle_screen_move(const Json& req) {
  double x = 0, y = 0;
  if (!read_number(req, "x", x) || !read_number(req, "y", y)) return error_reply("bad_request");
  std::string disp_err = x11_.ensure_connected();
  if (!disp_err.empty()) return error_reply(disp_err);
  if (!x11_.screen_move(static_cast<int>(std::lround(x)), static_cast<int>(std::lround(y)))) {
    return error_reply("input_failed");
  }
  return ok_reply({{"via", Json::make_string("events")}});
}

Json CommandDispatcher::handle_screen_scroll(const Json& req) {
  double x = 0, y = 0;
  const Json* dir = req.get("direction");
  if (!read_number(req, "x", x) || !read_number(req, "y", y) || !dir || !dir->is_string()) {
    return error_reply("bad_request");
  }
  if (dir->s != "up" && dir->s != "down" && dir->s != "left" && dir->s != "right") {
    return error_reply("bad_request");
  }
  int amount = 3;
  if (const Json* a = req.get("amount")) {
    if (!a->is_int() || a->i < 1 || a->i > 50) return error_reply("bad_request");
    amount = static_cast<int>(a->i);
  }
  std::string disp_err = x11_.ensure_connected();
  if (!disp_err.empty()) return error_reply(disp_err);
  if (!x11_.screen_scroll(static_cast<int>(std::lround(x)), static_cast<int>(std::lround(y)),
                          dir->s, amount)) {
    return error_reply("input_failed");
  }
  return ok_reply({{"via", Json::make_string("events")}});
}

Json CommandDispatcher::handle_screen_key(const Json& req) {
  const Json* key = req.get("key");
  if (!key || !key->is_string() || key->s.empty()) return error_reply("bad_request");
  auto combo = parse_key_combo(key->s);
  if (!combo) return error_reply("unknown_key");
  std::string disp_err = x11_.ensure_connected();
  if (!disp_err.empty()) return error_reply(disp_err);
  if (!x11_.screen_key(combo->keysym, combo->modifiers)) return error_reply("input_failed");
  return ok_reply({{"via", Json::make_string("events")}});
}

Json CommandDispatcher::handle_screen_type(const Json& req) {
  const Json* text = req.get("text");
  if (!text || !text->is_string() || text->s.empty() || text->s.size() > kLongestText) {
    return error_reply("bad_request");
  }
  std::string disp_err = x11_.ensure_connected();
  if (!disp_err.empty()) return error_reply(disp_err);
  if (!x11_.screen_type(text->s)) return error_reply("input_failed");
  return ok_reply({{"via", Json::make_string("events")}});
}

Json CommandDispatcher::handle_screen_hit_test(const Json& req) {
  double x = 0, y = 0;
  if (!read_number(req, "x", x) || !read_number(req, "y", y)) return error_reply("bad_request");
  std::string disp_err = x11_.ensure_connected();
  if (!disp_err.empty()) return error_reply(disp_err);

  std::map<std::string, Json> out;
  auto apps = x11_.list_apps();
  const X11AppInfo* hit_app = nullptr;
  const X11WindowInfo* hit_win = nullptr;
  // Walk front-to-back stacking order first so the topmost visible window wins.
  auto stack = x11_.on_screen_windows_front_to_back();
  for (const auto& sw : stack) {
    if (x >= sw.bounds.x && x < sw.bounds.x + sw.bounds.width && y >= sw.bounds.y &&
        y < sw.bounds.y + sw.bounds.height) {
      for (const auto& app : apps) {
        if (app.pid != sw.pid) continue;
        for (const auto& win : app.windows) {
          if (win.hidden) continue;
          if (rects_match(win.bounds, sw.bounds)) {
            hit_app = &app;
            hit_win = &win;
            break;
          }
        }
        if (hit_app) break;
      }
      if (hit_app) break;
    }
  }
  if (!hit_app) {
    for (const auto& app : apps) {
      for (const auto& win : app.windows) {
        if (win.hidden) continue;
        if (x >= win.bounds.x && x < win.bounds.x + win.bounds.width && y >= win.bounds.y &&
            y < win.bounds.y + win.bounds.height) {
          if (!hit_app || win.active) {
            hit_app = &app;
            hit_win = &win;
          }
        }
      }
    }
  }
  if (!hit_app || !hit_win) return ok_reply(std::move(out));

  out["pid"] = Json::make_int(hit_app->pid);
  if (!hit_app->name.empty()) out["app"] = Json::make_string(hit_app->name);
  if (!hit_app->bundle_id.empty()) out["bundle_id"] = Json::make_string(hit_app->bundle_id);

  // Best-effort AT-SPI2 element lookup at global (x, y).
  std::string bus_prop = x11_.read_atspi_bus_property();
  if (atspi_.probe(bus_prop)) {
    RequestBudget budget;
    budget.deadline = std::chrono::steady_clock::now() + std::chrono::milliseconds(1500);
    CanvasTransform transform =
        CanvasTransform::for_window(hit_win->bounds.width, hit_win->bounds.height);
    auto walk = atspi_.walk_window(hit_app->pid, hit_win->bounds, hit_win->title, transform, false,
                                   budget, bus_prop);
    if (walk) {
      const AtspiElement* best = nullptr;
      int64_t best_area = INT64_MAX;
      for (const auto& el : walk->elements) {
        const Rect& r = el.screen_rect;
        if (r.width <= 0 || r.height <= 0) continue;
        if (x >= r.x && x < r.x + r.width && y >= r.y && y < r.y + r.height) {
          int64_t area = static_cast<int64_t>(r.width) * r.height;
          if (!best || area <= best_area) {
            best = &el;
            best_area = area;
          }
        }
      }
      if (best) {
        if (!best->role.empty()) out["role"] = Json::make_string(best->role);
        if (!best->subrole.empty()) out["subrole"] = Json::make_string(best->subrole);
        std::string title = best->title;
        std::string desc = best->description;
        if (title.empty() && desc.empty() && !best->is_password && best->has_string_value &&
            !best->string_value.empty()) {
          title = best->string_value.substr(0, 200);
        }
        // Fall back up to two non-window ancestors so icon children inside named buttons carry
        // their parent button label.
        const AtspiElement* cur = best;
        for (int hops = 0; title.empty() && desc.empty() && hops < 2 && cur->parent.has_value();
             ++hops) {
          int pid_el = *cur->parent;
          const AtspiElement* parent = nullptr;
          for (const auto& cand : walk->elements) {
            if (cand.id == pid_el) {
              parent = &cand;
              break;
            }
          }
          if (!parent || parent->role == "AXWindow" || parent->role == "frame") break;
          title = parent->title;
          desc = parent->description;
          cur = parent;
        }
        if (!title.empty()) out["title"] = Json::make_string(title);
        if (!desc.empty()) out["description"] = Json::make_string(desc);
      }
    }
  }
  return ok_reply(std::move(out));
}

}  // namespace atlas
