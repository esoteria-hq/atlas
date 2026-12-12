#include "app_commands.hpp"

#include <time.h>

#include <algorithm>
#include <cctype>
#include <chrono>
#include <cmath>
#include <set>
#include <thread>

#include "base64.hpp"
#include "jpeg_enc.hpp"
#include "keys.hpp"

namespace atlas {
namespace {

std::string to_lower(std::string s) {
  std::transform(s.begin(), s.end(), s.begin(),
                 [](unsigned char c) { return static_cast<char>(std::tolower(c)); });
  return s;
}

size_t utf8_length(const std::string& s) {
  size_t n = 0;
  for (unsigned char c : s) {
    if ((c & 0xC0) != 0x80) ++n;
  }
  return n;
}

const AtspiElement* find_element(const AppSnapshot& snap, int id) {
  for (const auto& el : snap.elements) {
    if (el.id == id) return &el;
  }
  return nullptr;
}

const AtspiElement* hit_test_snapshot(const AppSnapshot& snap, double cx, double cy) {
  const AtspiElement* best = nullptr;
  int64_t best_area = INT64_MAX;
  for (const auto& el : snap.elements) {
    if (!el.has_frame || el.frame.width <= 0 || el.frame.height <= 0) continue;
    if (cx >= el.frame.x && cx < el.frame.x + el.frame.width && cy >= el.frame.y &&
        cy < el.frame.y + el.frame.height) {
      int64_t area = static_cast<int64_t>(el.frame.width) * el.frame.height;
      // Prefer deepest / smallest element containing the point.
      if (!best || area <= best_area) {
        best = &el;
        best_area = area;
      }
    }
  }
  return best;
}

std::optional<std::string> preferred_press_action(const AtspiElement& el) {
  static const char* kPressNames[] = {"click", "press", "activate", "toggle", "jump", "open"};
  for (const char* want : kPressNames) {
    for (const auto& a : el.actions) {
      if (to_lower(a) == want) return a;
    }
  }
  std::string r = to_lower(el.role);
  if (!el.actions.empty() &&
      (r == "push button" || r == "toggle button" || r == "check box" || r == "radio button" ||
       r == "menu item" || r == "link")) {
    return el.actions.front();
  }
  return std::nullopt;
}

const AtspiElement* find_pressable_ancestor(const AppSnapshot& snap, const AtspiElement* start,
                                            std::string& out_action) {
  const AtspiElement* cur = start;
  for (int hops = 0; cur && hops <= 3; ++hops) {
    auto act = preferred_press_action(*cur);
    if (act) {
      out_action = *act;
      return cur;
    }
    if (!cur->parent.has_value()) break;
    cur = find_element(snap, *cur->parent);
  }
  return nullptr;
}

bool is_editable_field(const AtspiElement& el) {
  if (el.is_password) return false;
  if (el.editable) return true;
  for (const auto& iface : el.interfaces) {
    if (iface == "org.a11y.atspi.EditableText") return true;
  }
  return false;
}

const AtspiElement* find_scrollbar_for(const AppSnapshot& snap, const AtspiElement* hit,
                                       const std::string& direction) {
  bool horiz = (direction == "left" || direction == "right");
  auto is_value_bar = [&](const AtspiElement& el) {
    std::string r = to_lower(el.role);
    if (r != "scroll bar") return false;
    bool has_val = std::find(el.interfaces.begin(), el.interfaces.end(),
                             "org.a11y.atspi.Value") != el.interfaces.end();
    if (!has_val) return false;
    if (el.has_frame && el.frame.width > 0 && el.frame.height > 0) {
      bool bar_horiz = el.frame.width > el.frame.height;
      return bar_horiz == horiz;
    }
    return !horiz;
  };
  if (hit && is_value_bar(*hit)) return hit;
  // Look for a matching scroll bar in the same window snapshot.
  for (const auto& el : snap.elements) {
    if (is_value_bar(el)) return &el;
  }
  return nullptr;
}

}  // namespace

CommandDispatcher::CommandDispatcher() = default;

std::string CommandDispatcher::next_snapshot_id() {
  std::lock_guard<std::mutex> lk(mem_mu_);
  return "s" + std::to_string(++snapshot_seq_);
}

Json CommandDispatcher::app_to_json(const X11AppInfo& app) {
  std::map<std::string, Json> m;
  m["name"] = Json::make_string(app.name);
  m["pid"] = Json::make_int(app.pid);
  if (!app.bundle_id.empty()) m["bundle_id"] = Json::make_string(app.bundle_id);
  m["checks_bundle_id"] = Json::make_bool(true);
  m["active"] = Json::make_bool(app.active);
  m["hidden"] = Json::make_bool(app.hidden);
  return Json::make_object(std::move(m));
}

Json CommandDispatcher::window_to_json(const X11WindowInfo& win) {
  std::map<std::string, Json> m;
  m["id"] = Json::make_int(static_cast<int64_t>(win.id));
  if (!win.title.empty()) m["title"] = Json::make_string(win.title);
  if (!win.subrole.empty()) m["subrole"] = Json::make_string(win.subrole);
  m["x"] = Json::make_int(win.bounds.x);
  m["y"] = Json::make_int(win.bounds.y);
  m["width"] = Json::make_int(win.bounds.width);
  m["height"] = Json::make_int(win.bounds.height);
  return Json::make_object(std::move(m));
}

Json CommandDispatcher::element_to_json(const AtspiElement& el) {
  std::map<std::string, Json> m;
  m["id"] = Json::make_int(el.id);
  if (el.parent.has_value()) m["parent"] = Json::make_int(*el.parent);
  m["role"] = Json::make_string(el.role);
  if (!el.subrole.empty()) m["subrole"] = Json::make_string(el.subrole);
  if (!el.title.empty()) m["title"] = Json::make_string(el.title);
  if (!el.description.empty()) m["description"] = Json::make_string(el.description);
  if (!el.placeholder.empty()) m["placeholder"] = Json::make_string(el.placeholder);
  if (!el.is_password) {
    if (el.has_string_value) m["value"] = Json::make_string(el.string_value);
    else if (el.has_number_value) m["value"] = Json::make_double(el.number_value);
  }
  if (el.settable) m["settable"] = Json::make_bool(true);
  if (!el.enabled) m["enabled"] = Json::make_bool(false);
  if (el.focused) m["focused"] = Json::make_bool(true);
  if (el.selected) m["selected"] = Json::make_bool(true);
  if (el.has_frame) {
    m["frame"] = Json::make_object({
        {"x", Json::make_int(el.frame.x)},
        {"y", Json::make_int(el.frame.y)},
        {"width", Json::make_int(el.frame.width)},
        {"height", Json::make_int(el.frame.height)},
    });
  }
  if (!el.actions.empty()) {
    std::vector<Json> acts;
    acts.reserve(el.actions.size());
    for (const auto& a : el.actions) acts.push_back(Json::make_string(a));
    m["actions"] = Json::make_array(std::move(acts));
  }
  return Json::make_object(std::move(m));
}

bool CommandDispatcher::parse_pid(const Json& req, int& out_pid) {
  const Json* p = req.get("pid");
  if (!p || !p->is_int() || p->i <= 0 || p->i > 2147483647LL) return false;
  out_pid = static_cast<int>(p->i);
  return true;
}

bool CommandDispatcher::parse_optional_window(const Json& req, std::optional<uint64_t>& out_win) {
  const Json* w = req.get("window");
  if (!w) {
    out_win = std::nullopt;
    return true;
  }
  if (!w->is_int() || w->i < 0) return false;
  out_win = static_cast<uint64_t>(w->i);
  return true;
}

bool CommandDispatcher::parse_optional_expected_bundle_id(const Json& req,
                                                          std::optional<std::string>& out_bid) {
  const Json* b = req.get("expected_bundle_id");
  if (!b) {
    out_bid = std::nullopt;
    return true;
  }
  if (!b->is_string() || b->s.empty()) return false;
  out_bid = b->s;
  return true;
}

bool CommandDispatcher::parse_canvas_point(const Json& obj, double& out_x, double& out_y) {
  if (!obj.is_object()) return false;
  const Json* x = obj.get("x");
  const Json* y = obj.get("y");
  if (!x || !y || !x->is_number() || !y->is_number()) return false;
  double xv = x->as_double();
  double yv = y->as_double();
  if (xv < 0.0 || xv >= static_cast<double>(kCanvasWidth) || yv < 0.0 ||
      yv >= static_cast<double>(kCanvasHeight)) {
    return false;
  }
  out_x = xv;
  out_y = yv;
  return true;
}

bool CommandDispatcher::parse_aim(const Json& req, Aim& out_aim) {
  bool has_elem = req.has("element");
  bool has_snap = req.has("snapshot");
  bool has_x = req.has("x");
  bool has_y = req.has("y");

  bool any_elem = has_elem || has_snap;
  bool any_pt = has_x || has_y;
  if (any_elem == any_pt) return false;  // Must be exactly one of element+snapshot or x+y.

  if (any_elem) {
    if (!has_elem || !has_snap) return false;
    const Json* e = req.get("element");
    const Json* s = req.get("snapshot");
    if (!e->is_int() || e->i < 0 || !s->is_string() || s->s.empty()) return false;
    out_aim.is_element = true;
    out_aim.element_id = static_cast<int>(e->i);
    out_aim.snapshot = s->s;
    return true;
  }

  if (!has_x || !has_y) return false;
  if (!parse_canvas_point(req, out_aim.x, out_aim.y)) return false;
  out_aim.is_element = false;
  return true;
}

std::optional<CommandDispatcher::ResolvedTarget> CommandDispatcher::resolve_pid_target(
    int pid, const std::optional<uint64_t>& window_id,
    const std::optional<std::string>& expected_bid, bool require_window, std::string& out_error) {
  std::string disp_err = x11_.ensure_connected();
  if (!disp_err.empty()) {
    out_error = disp_err;
    return std::nullopt;
  }
  if (!X11Client::pid_is_running(pid)) {
    out_error = "app_not_running";
    return std::nullopt;
  }
  uint64_t start_time = proc_start_time(pid);
  auto app_opt = x11_.app_by_pid(pid);
  if (!app_opt) {
    if (expected_bid.has_value()) {
      // Process exists without X11 windows; check exe match before claiming no_window.
      X11AppInfo bare;
      bare.pid = pid;
      if (!X11Client::matches_bundle_id(bare, *expected_bid)) {
        out_error = "app_changed";
        return std::nullopt;
      }
    }
    if (require_window) {
      out_error = "no_window";
      return std::nullopt;
    }
    ResolvedTarget t;
    t.app.pid = pid;
    t.start_time = start_time;
    return t;
  }

  if (expected_bid.has_value() && !X11Client::matches_bundle_id(*app_opt, *expected_bid)) {
    out_error = "app_changed";
    return std::nullopt;
  }

  std::vector<X11WindowInfo> visible;
  for (const auto& w : app_opt->windows) {
    if (!w.hidden) visible.push_back(w);
  }

  X11WindowInfo chosen;
  if (window_id.has_value()) {
    bool found = false;
    for (const auto& w : visible) {
      if (w.id == *window_id) {
        chosen = w;
        found = true;
        break;
      }
    }
    if (!found) {
      out_error = "window_not_found";
      return std::nullopt;
    }
  } else if (require_window) {
    if (visible.empty()) {
      out_error = app_opt->windows.empty() ? "no_window" : "window_minimized";
      return std::nullopt;
    }
    chosen = visible.front();
  } else if (!visible.empty()) {
    chosen = visible.front();
  }

  ResolvedTarget t;
  t.app = std::move(*app_opt);
  t.window = std::move(chosen);
  t.start_time = start_time;
  return t;
}

Json CommandDispatcher::handle(const Json& req) {
  if (!req.is_object()) return error_reply("bad_request");
  const Json* cmd = req.get("cmd");
  if (!cmd || !cmd->is_string() || cmd->s.empty()) return error_reply("bad_request");

  const std::string& c = cmd->s;
  if (c == "ping") return handle_ping();
  if (c == "clock") return handle_clock();
  if (c == "permissions") return handle_permissions(req);
  if (c == "frontmost") return handle_frontmost();
  if (c == "app-list") return handle_app_list();
  if (c == "app-resolve") return handle_app_resolve(req);
  if (c == "app-wait") return handle_app_wait(req);
  if (c == "app-state") return handle_app_state(req);
  if (c == "app-screenshot") return handle_app_screenshot(req);
  if (c == "app-focus") return handle_app_focus(req);
  if (c == "app-click") return handle_app_click(req);
  if (c == "app-drag") return handle_app_drag(req);
  if (c == "app-move") return handle_app_move(req);
  if (c == "app-scroll") return handle_app_scroll(req);
  if (c == "app-key") return handle_app_key(req);
  if (c == "app-type") return handle_app_type(req);
  if (c == "app-set-value") return handle_app_set_value(req);
  if (c == "app-action") return handle_app_action(req);
  if (c == "watch-screen-input") return handle_watch_screen_input(req);
  if (c == "screen-screenshot") return handle_screen_screenshot(req);
  if (c == "screen-click") return handle_screen_click(req);
  if (c == "screen-drag") return handle_screen_drag(req);
  if (c == "screen-move") return handle_screen_move(req);
  if (c == "screen-scroll") return handle_screen_scroll(req);
  if (c == "screen-key") return handle_screen_key(req);
  if (c == "screen-type") return handle_screen_type(req);
  if (c == "screen-hit-test") return handle_screen_hit_test(req);
  return error_reply("unknown_command");
}

Json CommandDispatcher::handle_ping() {
  return ok_reply({{"platform", Json::make_string("linux")}});
}

Json CommandDispatcher::handle_clock() {
  struct timespec ts {};
  clock_gettime(CLOCK_MONOTONIC, &ts);
  int64_t ns = static_cast<int64_t>(ts.tv_sec) * 1000000000LL + static_cast<int64_t>(ts.tv_nsec);
  return ok_reply({{"now_ns", Json::make_int(ns)}});
}

Json CommandDispatcher::handle_permissions(const Json& req) {
  if (const Json* r = req.get("request")) {
    if (!r->is_string()) return error_reply("bad_request");
    static const std::set<std::string> kAllowed = {
        "accessibility",
        "input_monitoring",
        "screen_recording",
        "meeting_audio",
    };
    if (!kAllowed.count(r->s)) return error_reply("bad_request");
  }
  bool x11_ok = x11_.is_available();
  bool atspi_ok = x11_ok && atspi_.probe(x11_.read_atspi_bus_property());
  return ok_reply({
      {"accessibility", Json::make_bool(atspi_ok)},
      {"input_monitoring", Json::make_bool(x11_ok)},
      {"screen_recording", Json::make_bool(x11_ok)},
  });
}

Json CommandDispatcher::handle_frontmost() {
  std::string disp_err = x11_.ensure_connected();
  if (!disp_err.empty()) return error_reply(disp_err);
  auto front = x11_.frontmost_app();
  if (!front) return error_reply("no_frontmost_app");
  std::map<std::string, Json> m;
  m["app"] = Json::make_string(front->name);
  m["pid"] = Json::make_int(front->pid);
  if (!front->bundle_id.empty()) m["bundle_id"] = Json::make_string(front->bundle_id);
  for (const auto& w : front->windows) {
    if (!w.hidden && w.bounds.width > 0 && w.bounds.height > 0) {
      m["window_bounds"] = Json::make_object({
          {"x", Json::make_int(w.bounds.x)},
          {"y", Json::make_int(w.bounds.y)},
          {"width", Json::make_int(w.bounds.width)},
          {"height", Json::make_int(w.bounds.height)},
      });
      break;
    }
  }
  return ok_reply(std::move(m));
}

Json CommandDispatcher::handle_app_list() {
  std::string disp_err = x11_.ensure_connected();
  if (!disp_err.empty()) return error_reply(disp_err);
  auto apps = x11_.list_apps();
  std::vector<Json> arr;
  arr.reserve(apps.size());
  for (const auto& a : apps) arr.push_back(app_to_json(a));
  return ok_reply({{"apps", Json::make_array(std::move(arr))}});
}

Json CommandDispatcher::handle_app_resolve(const Json& req) {
  const Json* name_j = req.get("name");
  const Json* bid_j = req.get("bundle_id");
  if ((name_j != nullptr) == (bid_j != nullptr)) return error_reply("bad_request");

  std::optional<std::string> name;
  std::optional<std::string> bid;
  if (name_j) {
    if (!name_j->is_string() || name_j->s.empty()) return error_reply("bad_request");
    name = name_j->s;
  } else {
    if (!bid_j->is_string() || bid_j->s.empty()) return error_reply("bad_request");
    bid = bid_j->s;
  }

  bool launch = false;
  if (const Json* l = req.get("launch")) {
    if (!l->is_bool()) return error_reply("bad_request");
    launch = l->b;
  }

  std::string disp_err = x11_.ensure_connected();
  if (!disp_err.empty()) return error_reply(disp_err);

  auto find_running = [&]() -> std::optional<X11AppInfo> {
    auto apps = x11_.list_apps();
    for (const auto& a : apps) {
      if (bid.has_value()) {
        if (X11Client::matches_bundle_id(a, *bid)) return a;
      } else if (name.has_value()) {
        std::string target = to_lower(*name);
        if (to_lower(a.name) == target || to_lower(a.wm_class_name) == target ||
            to_lower(a.exe_name) == target || to_lower(a.bundle_id) == target) {
          return a;
        }
      }
    }
    return std::nullopt;
  };

  if (auto running = find_running()) {
    return ok_reply({
        {"app", app_to_json(*running)},
        {"launched", Json::make_bool(false)},
    });
  }

  auto entry = x11_.find_installed_app(name, bid);
  if (!entry) return error_reply("app_not_found");
  if (!launch) return error_reply("app_not_running");

  int child_pid = x11_.launch_desktop_entry(*entry);
  if (child_pid < 0) return error_reply("launch_failed");

  auto deadline = std::chrono::steady_clock::now() + std::chrono::seconds(10);
  while (std::chrono::steady_clock::now() < deadline) {
    if (auto by_pid = x11_.app_by_pid(child_pid)) {
      return ok_reply({
          {"app", app_to_json(*by_pid)},
          {"launched", Json::make_bool(true)},
      });
    }
    if (auto running = find_running()) {
      return ok_reply({
          {"app", app_to_json(*running)},
          {"launched", Json::make_bool(true)},
      });
    }
    std::this_thread::sleep_for(std::chrono::milliseconds(100));
  }
  return error_reply("launch_failed");
}

Json CommandDispatcher::handle_app_wait(const Json& req) {
  const Json* ms = req.get("ms");
  if (!ms || !ms->is_int() || ms->i < 1 || ms->i > 3000) return error_reply("bad_request");
  auto target = std::chrono::steady_clock::now() + std::chrono::milliseconds(ms->i);
  while (true) {
    auto now = std::chrono::steady_clock::now();
    if (now >= target) break;
    std::this_thread::sleep_for(target - now);
  }
  return ok_reply();
}

Json CommandDispatcher::handle_app_state(const Json& req) {
  int pid = 0;
  std::optional<uint64_t> win_id;
  std::optional<std::string> expected_bid;
  if (!parse_pid(req, pid) || !parse_optional_window(req, win_id) ||
      !parse_optional_expected_bundle_id(req, expected_bid)) {
    return error_reply("bad_request");
  }
  bool menus = false;
  if (const Json* m = req.get("menus")) {
    if (!m->is_bool()) return error_reply("bad_request");
    menus = m->b;
  }

  std::string err;
  auto target = resolve_pid_target(pid, win_id, expected_bid, true, err);
  if (!target) return error_reply(err);

  std::string x11_bus = x11_.read_atspi_bus_property();
  auto key = std::make_pair(pid, target->start_time);

  return workers_.run(pid, target->start_time, [this, target = *target, menus, x11_bus, key](
                                                   const RequestBudget& budget) -> WorkerOutcome {
    CanvasTransform transform =
        CanvasTransform::for_window(target.window.bounds.width, target.window.bounds.height);
    auto walk_opt = atspi_.walk_window(target.app.pid, target.window.bounds, target.window.title,
                                       transform, menus, budget, x11_bus);
    if (budget.expired()) return {error_reply("automation_failed"), {}};
    if (!walk_opt) return {error_reply("atspi_unavailable"), {}};

    AppSnapshot snap;
    snap.id = next_snapshot_id();
    snap.window_id = target.window.id;
    snap.window_bounds = target.window.bounds;
    snap.transform = transform;
    snap.focused_id = walk_opt->focused_id;

    if (walk_opt->app_found && !walk_opt->elements.empty()) {
      snap.elements = std::move(walk_opt->elements);
    } else {
      // Graceful X11 fallback when the app does not expose an AT-SPI2 tree.
      AtspiElement root_el;
      root_el.id = 0;
      root_el.role = "Window";
      root_el.title = target.window.title;
      root_el.has_frame = true;
      root_el.frame = {0, 0, transform.drawn_width, transform.drawn_height};
      root_el.screen_rect = target.window.bounds;
      snap.elements.push_back(std::move(root_el));
    }

    std::vector<Json> win_list;
    for (const auto& w : target.app.windows) {
      if (!w.hidden) win_list.push_back(window_to_json(w));
    }
    std::vector<Json> elem_list;
    elem_list.reserve(snap.elements.size());
    std::optional<AtspiRef> focused_ref;
    for (const auto& el : snap.elements) {
      elem_list.push_back(element_to_json(el));
      if (snap.focused_id.has_value() && el.id == *snap.focused_id && el.ref.valid()) {
        focused_ref = el.ref;
      }
    }

    std::map<std::string, Json> reply;
    reply["app"] = app_to_json(target.app);
    reply["window"] = window_to_json(target.window);
    reply["scale"] = Json::make_double(transform.scale);
    reply["windows"] = Json::make_array(std::move(win_list));
    reply["snapshot"] = Json::make_string(snap.id);
    reply["elements"] = Json::make_array(std::move(elem_list));
    if (snap.focused_id.has_value()) reply["focused"] = Json::make_int(*snap.focused_id);
    reply["truncated"] = Json::make_bool(walk_opt->truncated);

    return {ok_reply(std::move(reply)), [this, key, snap = std::move(snap), focused_ref]() mutable {
              std::lock_guard<std::mutex> lk(mem_mu_);
              auto& mem = memory_[key];
              mem.snapshot = std::move(snap);
              if (focused_ref) mem.focused_element = focused_ref;
            }};
  });
}

Json CommandDispatcher::handle_app_focus(const Json& req) {
  int pid = 0;
  if (!parse_pid(req, pid)) return error_reply("bad_request");
  std::optional<uint64_t> win_id;
  if (!parse_optional_window(req, win_id)) return error_reply("bad_request");
  std::optional<std::string> expected_bid;
  if (!parse_optional_expected_bundle_id(req, expected_bid)) return error_reply("bad_request");

  std::string err;
  auto target = resolve_pid_target(pid, std::nullopt, expected_bid, false, err);
  if (!target) return error_reply(err);

  uint64_t candidate = 0;
  if (win_id.has_value()) {
    for (const auto& w : target->app.windows) {
      if (w.id == *win_id) {
        candidate = w.id;
        break;
      }
    }
    if (candidate == 0) return error_reply("window_not_found");
  } else if (!target->app.windows.empty()) {
    candidate = target->app.windows.front().id;
  } else {
    return error_reply("no_window");
  }

  x11_.activate_window(candidate);
  auto deadline = std::chrono::steady_clock::now() + std::chrono::milliseconds(1500);
  while (true) {
    auto app_now = x11_.app_by_pid(pid);
    if (app_now) {
      std::vector<X11WindowInfo> visible;
      for (const auto& w : app_now->windows) {
        if (!w.hidden) visible.push_back(w);
      }
      const X11WindowInfo* matched = nullptr;
      for (const auto& w : visible) {
        if (w.id == candidate) {
          matched = &w;
          break;
        }
      }
      if (!matched && !win_id.has_value() && !visible.empty()) matched = &visible.front();
      if (matched) {
        std::vector<Json> wins_json;
        for (const auto& w : visible) wins_json.push_back(window_to_json(w));
        return ok_reply({
            {"app", app_to_json(*app_now)},
            {"window", window_to_json(*matched)},
            {"windows", Json::make_array(std::move(wins_json))},
        });
      }
    }
    if (std::chrono::steady_clock::now() >= deadline) break;
    std::this_thread::sleep_for(std::chrono::milliseconds(50));
  }
  return error_reply(win_id.has_value() ? "window_not_found" : "no_window");
}

Json CommandDispatcher::handle_app_screenshot(const Json& req) {
  int pid = 0;
  std::optional<uint64_t> win_id;
  std::optional<std::string> expected_bid;
  if (!parse_pid(req, pid) || !parse_optional_window(req, win_id) ||
      !parse_optional_expected_bundle_id(req, expected_bid)) {
    return error_reply("bad_request");
  }

  std::string err;
  auto target = resolve_pid_target(pid, win_id, expected_bid, true, err);
  if (!target) return error_reply(err);

  std::string x11_bus = x11_.read_atspi_bus_property();
  return workers_.run(pid, target->start_time, [this, target = *target, x11_bus](
                                                   const RequestBudget& budget) -> WorkerOutcome {
    if (!atspi_.ping_window(target.app.pid, target.window.bounds, target.window.title, budget,
                            x11_bus)) {
      return {error_reply("automation_failed"), {}};
    }
    if (budget.expired()) return {error_reply("automation_failed"), {}};

    auto img = x11_.capture_window(target.window.id);
    if (!img) return {error_reply("capture_failed"), {}};

    CanvasTransform transform = CanvasTransform::for_window(img->width, img->height);
    auto canvas_rgb = render_to_canvas(img->rgb.data(), img->width, img->height, transform);
    auto jpeg = encode_jpeg_rgb(canvas_rgb.data(), kCanvasWidth, kCanvasHeight, 80);
    if (jpeg.empty()) return {error_reply("capture_failed"), {}};

    X11WindowInfo win = target.window;
    win.bounds.width = img->width;
    win.bounds.height = img->height;
    return {ok_reply({
                {"image", Json::make_object({
                              {"media_type", Json::make_string("image/jpeg")},
                              {"data", Json::make_string(base64_encode(jpeg))},
                          })},
                {"width", Json::make_int(kCanvasWidth)},
                {"height", Json::make_int(kCanvasHeight)},
                {"window", window_to_json(win)},
                {"scale", Json::make_double(transform.scale)},
            }),
            {}};
  });
}

Json CommandDispatcher::handle_app_click(const Json& req) {
  int pid = 0;
  std::optional<uint64_t> win_id;
  std::optional<std::string> expected_bid;
  Aim aim;
  if (!parse_pid(req, pid) || !parse_optional_window(req, win_id) ||
      !parse_optional_expected_bundle_id(req, expected_bid) || !parse_aim(req, aim)) {
    return error_reply("bad_request");
  }

  std::string button = "left";
  if (const Json* b = req.get("button")) {
    if (!b->is_string() || (b->s != "left" && b->s != "right" && b->s != "middle")) {
      return error_reply("bad_request");
    }
    button = b->s;
  }
  int clicks = 1;
  if (const Json* c = req.get("clicks")) {
    if (!c->is_int() || c->i < 1 || c->i > 3) return error_reply("bad_request");
    clicks = static_cast<int>(c->i);
  }

  std::string err;
  auto target = resolve_pid_target(pid, win_id, expected_bid, true, err);
  if (!target) return error_reply(err);

  std::string x11_bus = x11_.read_atspi_bus_property();
  auto key = std::make_pair(pid, target->start_time);

  // Copy existing snapshot for this process.
  std::optional<AppSnapshot> existing_snap;
  {
    std::lock_guard<std::mutex> lk(mem_mu_);
    auto it = memory_.find(key);
    if (it != memory_.end()) existing_snap = it->second.snapshot;
  }

  return workers_.run(
      pid, target->start_time,
      [this, target = *target, aim, button, clicks, x11_bus, key,
       existing_snap = std::move(existing_snap)](const RequestBudget& budget) -> WorkerOutcome {
        CanvasTransform transform =
            CanvasTransform::for_window(target.window.bounds.width, target.window.bounds.height);
        const AtspiElement* hit = nullptr;
        std::optional<AppSnapshot> local_snap;
        const AppSnapshot* snap_ptr = nullptr;
        double cx = aim.x;
        double cy = aim.y;

        if (aim.is_element) {
          if (!existing_snap || existing_snap->id != aim.snapshot) {
            return {error_reply("snapshot_expired"), {}};
          }
          snap_ptr = &(*existing_snap);
          hit = find_element(*snap_ptr, aim.element_id);
          if (!hit) return {error_reply("element_not_found"), {}};
          if (hit->has_frame) {
            cx = static_cast<double>(hit->frame.x) + static_cast<double>(hit->frame.width) / 2.0;
            cy = static_cast<double>(hit->frame.y) + static_cast<double>(hit->frame.height) / 2.0;
            if (!transform.is_inside_drawn(cx, cy)) {
              return {error_reply("element_offscreen"), {}};
            }
          }
        } else {
          if (!transform.is_inside_drawn(cx, cy)) {
            return {error_reply("outside_window"), {}};
          }
          if (existing_snap && existing_snap->window_id == target.window.id) {
            snap_ptr = &(*existing_snap);
          } else {
            auto walked =
                atspi_.walk_window(target.app.pid, target.window.bounds, target.window.title,
                                   transform, false, budget, x11_bus);
            if (budget.expired()) return {error_reply("automation_failed"), {}};
            if (walked && walked->app_found) {
              AppSnapshot s;
              s.window_id = target.window.id;
              s.window_bounds = target.window.bounds;
              s.transform = transform;
              s.elements = std::move(walked->elements);
              local_snap = std::move(s);
              snap_ptr = &(*local_snap);
            }
          }
          if (snap_ptr) hit = hit_test_snapshot(*snap_ptr, cx, cy);
        }

        // Check responsiveness before acting on a registered AT-SPI2 window.
        if (!atspi_.ping_window(target.app.pid, target.window.bounds, target.window.title, budget,
                                x11_bus)) {
          return {error_reply("automation_failed"), {}};
        }
        if (budget.expired()) return {error_reply("automation_failed"), {}};

        if (hit && hit->ref.valid() && button == "left") {
          if (hit->is_password) {
            return {error_reply("secure_field"), {}};
          }
          std::string press_action;
          const AtspiElement* pressable =
              snap_ptr ? find_pressable_ancestor(*snap_ptr, hit, press_action) : nullptr;
          if (pressable && pressable->ref.valid()) {
            for (int i = 0; i < clicks; ++i) {
              if (budget.expired()) return {error_reply("automation_failed"), {}};
              auto res = atspi_.do_action(pressable->ref, press_action, budget, x11_bus);
              if (!res.ok) return {error_reply(res.error), {}};
            }
            AtspiRef ref = pressable->ref;
            return {ok_reply({{"via", Json::make_string("ax_press")}}), [this, key, ref]() {
                      std::lock_guard<std::mutex> lk(mem_mu_);
                      memory_[key].last_element = ref;
                    }};
          }
          if (clicks == 1 && is_editable_field(*hit)) {
            AtspiRef ref = hit->ref;
            return {ok_reply({{"via", Json::make_string("ax_focus")}}), [this, key, ref]() {
                      std::lock_guard<std::mutex> lk(mem_mu_);
                      memory_[key].last_element = ref;
                    }};
          }
        }

        if (budget.expired()) return {error_reply("automation_failed"), {}};
        int wx = 0, wy = 0;
        transform.canvas_to_window_local(cx, cy, wx, wy);
        int rx = target.window.bounds.x + wx;
        int ry = target.window.bounds.y + wy;
        int xbtn = (button == "left") ? 1 : (button == "middle" ? 2 : 3);
        if (!x11_.send_click(target.window.id, wx, wy, rx, ry, xbtn, clicks)) {
          return {error_reply("input_failed"), {}};
        }
        std::optional<AtspiRef> last_ref;
        if (hit && hit->ref.valid()) last_ref = hit->ref;
        return {ok_reply({{"via", Json::make_string("events")}}), [this, key, last_ref]() {
                  if (last_ref) {
                    std::lock_guard<std::mutex> lk(mem_mu_);
                    memory_[key].last_element = *last_ref;
                  }
                }};
      });
}

Json CommandDispatcher::handle_app_drag(const Json& req) {
  int pid = 0;
  std::optional<uint64_t> win_id;
  std::optional<std::string> expected_bid;
  if (!parse_pid(req, pid) || !parse_optional_window(req, win_id) ||
      !parse_optional_expected_bundle_id(req, expected_bid)) {
    return error_reply("bad_request");
  }
  const Json* from_j = req.get("from");
  const Json* to_j = req.get("to");
  double fx = 0, fy = 0, tx = 0, ty = 0;
  if (!from_j || !to_j || !parse_canvas_point(*from_j, fx, fy) ||
      !parse_canvas_point(*to_j, tx, ty)) {
    return error_reply("bad_request");
  }
  std::string button = "left";
  if (const Json* b = req.get("button")) {
    if (!b->is_string() || (b->s != "left" && b->s != "right" && b->s != "middle")) {
      return error_reply("bad_request");
    }
    button = b->s;
  }

  std::string err;
  auto target = resolve_pid_target(pid, win_id, expected_bid, true, err);
  if (!target) return error_reply(err);

  return workers_.run(
      pid, target->start_time,
      [this, target = *target, fx, fy, tx, ty, button](const RequestBudget& budget) -> WorkerOutcome {
        CanvasTransform transform =
            CanvasTransform::for_window(target.window.bounds.width, target.window.bounds.height);
        if (!transform.is_inside_drawn(fx, fy) || !transform.is_inside_drawn(tx, ty)) {
          return {error_reply("outside_window"), {}};
        }
        if (budget.expired()) return {error_reply("automation_failed"), {}};
        int flx = 0, fly = 0, tlx = 0, tly = 0;
        transform.canvas_to_window_local(fx, fy, flx, fly);
        transform.canvas_to_window_local(tx, ty, tlx, tly);
        int xbtn = (button == "left") ? 1 : (button == "middle" ? 2 : 3);
        bool ok = x11_.send_drag(target.window.id, flx, fly, target.window.bounds.x + flx,
                                 target.window.bounds.y + fly, tlx, tly,
                                 target.window.bounds.x + tlx, target.window.bounds.y + tly, xbtn);
        if (!ok) return {error_reply("input_failed"), {}};
        return {ok_reply({{"via", Json::make_string("events")}}), {}};
      });
}

Json CommandDispatcher::handle_app_move(const Json& req) {
  int pid = 0;
  std::optional<uint64_t> win_id;
  std::optional<std::string> expected_bid;
  Aim aim;
  if (!parse_pid(req, pid) || !parse_optional_window(req, win_id) ||
      !parse_optional_expected_bundle_id(req, expected_bid) || !parse_aim(req, aim)) {
    return error_reply("bad_request");
  }

  std::string err;
  auto target = resolve_pid_target(pid, win_id, expected_bid, true, err);
  if (!target) return error_reply(err);

  auto key = std::make_pair(pid, target->start_time);
  std::optional<AppSnapshot> existing_snap;
  {
    std::lock_guard<std::mutex> lk(mem_mu_);
    auto it = memory_.find(key);
    if (it != memory_.end()) existing_snap = it->second.snapshot;
  }

  return workers_.run(
      pid, target->start_time,
      [this, target = *target, aim,
       existing_snap = std::move(existing_snap)](const RequestBudget& budget) -> WorkerOutcome {
        CanvasTransform transform =
            CanvasTransform::for_window(target.window.bounds.width, target.window.bounds.height);
        double cx = aim.x;
        double cy = aim.y;
        if (aim.is_element) {
          if (!existing_snap || existing_snap->id != aim.snapshot) {
            return {error_reply("snapshot_expired"), {}};
          }
          const AtspiElement* el = find_element(*existing_snap, aim.element_id);
          if (!el) return {error_reply("element_not_found"), {}};
          if (el->has_frame) {
            cx = static_cast<double>(el->frame.x) + static_cast<double>(el->frame.width) / 2.0;
            cy = static_cast<double>(el->frame.y) + static_cast<double>(el->frame.height) / 2.0;
            if (!transform.is_inside_drawn(cx, cy)) return {error_reply("element_offscreen"), {}};
          } else {
            cx = static_cast<double>(transform.drawn_width) / 2.0;
            cy = static_cast<double>(transform.drawn_height) / 2.0;
          }
        } else if (!transform.is_inside_drawn(cx, cy)) {
          return {error_reply("outside_window"), {}};
        }
        if (budget.expired()) return {error_reply("automation_failed"), {}};
        int wx = 0, wy = 0;
        transform.canvas_to_window_local(cx, cy, wx, wy);
        if (!x11_.send_move(target.window.id, wx, wy, target.window.bounds.x + wx,
                            target.window.bounds.y + wy)) {
          return {error_reply("input_failed"), {}};
        }
        return {ok_reply({{"via", Json::make_string("events")}}), {}};
      });
}

Json CommandDispatcher::handle_app_scroll(const Json& req) {
  int pid = 0;
  std::optional<uint64_t> win_id;
  std::optional<std::string> expected_bid;
  Aim aim;
  if (!parse_pid(req, pid) || !parse_optional_window(req, win_id) ||
      !parse_optional_expected_bundle_id(req, expected_bid) || !parse_aim(req, aim)) {
    return error_reply("bad_request");
  }

  const Json* dir = req.get("direction");
  if (!dir || !dir->is_string() ||
      (dir->s != "up" && dir->s != "down" && dir->s != "left" && dir->s != "right")) {
    return error_reply("bad_request");
  }
  std::string direction = dir->s;

  int amount = 3;
  if (const Json* amt = req.get("amount")) {
    if (!amt->is_int() || amt->i < 1 || amt->i > 50) return error_reply("bad_request");
    amount = static_cast<int>(amt->i);
  }

  std::string err;
  auto target = resolve_pid_target(pid, win_id, expected_bid, true, err);
  if (!target) return error_reply(err);

  std::string x11_bus = x11_.read_atspi_bus_property();
  auto key = std::make_pair(pid, target->start_time);
  std::optional<AppSnapshot> existing_snap;
  {
    std::lock_guard<std::mutex> lk(mem_mu_);
    auto it = memory_.find(key);
    if (it != memory_.end()) existing_snap = it->second.snapshot;
  }

  return workers_.run(
      pid, target->start_time,
      [this, target = *target, aim, direction, amount, x11_bus,
       existing_snap = std::move(existing_snap)](const RequestBudget& budget) -> WorkerOutcome {
        CanvasTransform transform =
            CanvasTransform::for_window(target.window.bounds.width, target.window.bounds.height);
        double cx = aim.x;
        double cy = aim.y;
        const AtspiElement* hit = nullptr;

        if (aim.is_element) {
          if (!existing_snap || existing_snap->id != aim.snapshot) {
            return {error_reply("snapshot_expired"), {}};
          }
          hit = find_element(*existing_snap, aim.element_id);
          if (!hit) return {error_reply("element_not_found"), {}};
          if (hit->has_frame) {
            cx = static_cast<double>(hit->frame.x) + static_cast<double>(hit->frame.width) / 2.0;
            cy = static_cast<double>(hit->frame.y) + static_cast<double>(hit->frame.height) / 2.0;
            if (!transform.is_inside_drawn(cx, cy)) return {error_reply("element_offscreen"), {}};
          }
        } else {
          if (!transform.is_inside_drawn(cx, cy)) return {error_reply("outside_window"), {}};
          if (existing_snap && existing_snap->window_id == target.window.id) {
            hit = hit_test_snapshot(*existing_snap, cx, cy);
          }
        }

        if (existing_snap && existing_snap->window_id == target.window.id) {
          const AtspiElement* bar = find_scrollbar_for(*existing_snap, hit, direction);
          if (bar && bar->ref.valid()) {
            auto res = atspi_.scroll_value(bar->ref, direction, amount, budget, x11_bus);
            if (res.ok) return {ok_reply({{"via", Json::make_string("ax")}}), {}};
          }
        }

        if (budget.expired()) return {error_reply("automation_failed"), {}};
        int wx = 0, wy = 0;
        transform.canvas_to_window_local(cx, cy, wx, wy);
        if (!x11_.send_scroll(target.window.id, wx, wy, target.window.bounds.x + wx,
                              target.window.bounds.y + wy, direction, amount)) {
          return {error_reply("input_failed"), {}};
        }
        return {ok_reply({{"via", Json::make_string("events")}}), {}};
      });
}

Json CommandDispatcher::handle_app_key(const Json& req) {
  int pid = 0;
  std::optional<uint64_t> win_id;
  std::optional<std::string> expected_bid;
  if (!parse_pid(req, pid) || !parse_optional_window(req, win_id) ||
      !parse_optional_expected_bundle_id(req, expected_bid)) {
    return error_reply("bad_request");
  }
  const Json* k = req.get("key");
  if (!k || !k->is_string() || k->s.empty()) return error_reply("bad_request");
  auto combo = parse_key_combo(k->s);
  if (!combo) return error_reply("unknown_key");

  std::string err;
  auto target = resolve_pid_target(pid, win_id, expected_bid, true, err);
  if (!target) return error_reply(err);

  return workers_.run(
      pid, target->start_time,
      [this, target = *target, combo = *combo](const RequestBudget& budget) -> WorkerOutcome {
        if (budget.expired()) return {error_reply("automation_failed"), {}};
        if (!x11_.send_key(target.window.id, combo.keysym, combo.modifiers)) {
          return {error_reply("input_failed"), {}};
        }
        return {ok_reply({{"via", Json::make_string("events")}}), {}};
      });
}

Json CommandDispatcher::handle_app_type(const Json& req) {
  int pid = 0;
  std::optional<uint64_t> win_id;
  std::optional<std::string> expected_bid;
  if (!parse_pid(req, pid) || !parse_optional_window(req, win_id) ||
      !parse_optional_expected_bundle_id(req, expected_bid)) {
    return error_reply("bad_request");
  }
  const Json* text = req.get("text");
  if (!text || !text->is_string() || text->s.empty() || utf8_length(text->s) > 20000) {
    return error_reply("bad_request");
  }
  bool has_el = req.has("element");
  bool has_snap = req.has("snapshot");
  if (has_el != has_snap) return error_reply("bad_request");
  int el_id = 0;
  std::string snap_id;
  if (has_el) {
    const Json* e = req.get("element");
    const Json* s = req.get("snapshot");
    if (!e->is_int() || e->i < 0 || !s->is_string() || s->s.empty()) {
      return error_reply("bad_request");
    }
    el_id = static_cast<int>(e->i);
    snap_id = s->s;
  }

  std::string err;
  auto target = resolve_pid_target(pid, win_id, expected_bid, true, err);
  if (!target) return error_reply(err);

  std::string x11_bus = x11_.read_atspi_bus_property();
  auto key = std::make_pair(pid, target->start_time);

  AppMemory mem_copy;
  {
    std::lock_guard<std::mutex> lk(mem_mu_);
    auto it = memory_.find(key);
    if (it != memory_.end()) mem_copy = it->second;
  }

  return workers_.run(
      pid, target->start_time,
      [this, key, has_el, el_id, snap_id, text_str = text->s, x11_bus,
       mem_copy = std::move(mem_copy)](const RequestBudget& budget) -> WorkerOutcome {
        if (!atspi_.probe(x11_bus)) return {error_reply("atspi_unavailable"), {}};

        AtspiRef ref;
        if (has_el) {
          if (!mem_copy.snapshot || mem_copy.snapshot->id != snap_id) {
            return {error_reply("snapshot_expired"), {}};
          }
          const AtspiElement* el = find_element(*mem_copy.snapshot, el_id);
          if (!el) return {error_reply("element_not_found"), {}};
          if (el->is_password) return {error_reply("secure_field"), {}};
          if (!el->ref.valid()) return {error_reply("not_insertable"), {}};
          ref = el->ref;
        } else if (mem_copy.last_element && mem_copy.last_element->valid()) {
          ref = *mem_copy.last_element;
        } else if (mem_copy.focused_element && mem_copy.focused_element->valid()) {
          ref = *mem_copy.focused_element;
        } else {
          return {error_reply("no_focused_field"), {}};
        }

        auto res = atspi_.type_text(ref, text_str, budget, x11_bus);
        if (!res.ok) return {error_reply(res.error), {}};
        return {ok_reply({{"via", Json::make_string("ax")}}), [this, key, ref]() {
                  std::lock_guard<std::mutex> lk(mem_mu_);
                  memory_[key].last_element = ref;
                }};
      });
}

Json CommandDispatcher::handle_app_set_value(const Json& req) {
  int pid = 0;
  std::optional<uint64_t> win_id;
  std::optional<std::string> expected_bid;
  if (!parse_pid(req, pid) || !parse_optional_window(req, win_id) ||
      !parse_optional_expected_bundle_id(req, expected_bid)) {
    return error_reply("bad_request");
  }
  const Json* e = req.get("element");
  const Json* s = req.get("snapshot");
  const Json* v = req.get("value");
  if (!e || !e->is_int() || e->i < 0 || !s || !s->is_string() || s->s.empty() || !v ||
      (!v->is_string() && !v->is_number())) {
    return error_reply("bad_request");
  }

  std::string err;
  auto target = resolve_pid_target(pid, win_id, expected_bid, true, err);
  if (!target) return error_reply(err);

  std::string x11_bus = x11_.read_atspi_bus_property();
  auto key = std::make_pair(pid, target->start_time);

  std::optional<AppSnapshot> snap_copy;
  {
    std::lock_guard<std::mutex> lk(mem_mu_);
    auto it = memory_.find(key);
    if (it != memory_.end()) snap_copy = it->second.snapshot;
  }

  int el_id = static_cast<int>(e->i);
  std::string snap_id = s->s;
  bool is_str = v->is_string();
  std::string str_val = is_str ? v->s : "";
  double num_val = is_str ? 0.0 : v->as_double();

  return workers_.run(
      pid, target->start_time,
      [this, key, el_id, snap_id, is_str, str_val, num_val, x11_bus,
       snap_copy = std::move(snap_copy)](const RequestBudget& budget) -> WorkerOutcome {
        if (!atspi_.probe(x11_bus)) return {error_reply("atspi_unavailable"), {}};
        if (!snap_copy || snap_copy->id != snap_id) return {error_reply("snapshot_expired"), {}};
        const AtspiElement* el = find_element(*snap_copy, el_id);
        if (!el) return {error_reply("element_not_found"), {}};
        if (el->is_password) return {error_reply("secure_field"), {}};
        if (!el->ref.valid()) return {error_reply("not_settable"), {}};

        AtspiOpResult res = is_str ? atspi_.set_value_string(el->ref, str_val, budget, x11_bus)
                                   : atspi_.set_value_number(el->ref, num_val, budget, x11_bus);
        if (!res.ok) return {error_reply(res.error), {}};
        AtspiRef ref = el->ref;
        return {ok_reply({{"via", Json::make_string("ax")}}), [this, key, ref]() {
                  std::lock_guard<std::mutex> lk(mem_mu_);
                  memory_[key].last_element = ref;
                }};
      });
}

Json CommandDispatcher::handle_app_action(const Json& req) {
  int pid = 0;
  std::optional<uint64_t> win_id;
  std::optional<std::string> expected_bid;
  if (!parse_pid(req, pid) || !parse_optional_window(req, win_id) ||
      !parse_optional_expected_bundle_id(req, expected_bid)) {
    return error_reply("bad_request");
  }
  const Json* e = req.get("element");
  const Json* s = req.get("snapshot");
  const Json* a = req.get("action");
  if (!e || !e->is_int() || e->i < 0 || !s || !s->is_string() || s->s.empty() || !a ||
      !a->is_string() || a->s.empty()) {
    return error_reply("bad_request");
  }

  std::string err;
  auto target = resolve_pid_target(pid, win_id, expected_bid, true, err);
  if (!target) return error_reply(err);

  std::string x11_bus = x11_.read_atspi_bus_property();
  auto key = std::make_pair(pid, target->start_time);

  std::optional<AppSnapshot> snap_copy;
  {
    std::lock_guard<std::mutex> lk(mem_mu_);
    auto it = memory_.find(key);
    if (it != memory_.end()) snap_copy = it->second.snapshot;
  }

  int el_id = static_cast<int>(e->i);
  std::string snap_id = s->s;
  std::string action_name = a->s;

  return workers_.run(
      pid, target->start_time,
      [this, key, el_id, snap_id, action_name, x11_bus,
       snap_copy = std::move(snap_copy)](const RequestBudget& budget) -> WorkerOutcome {
        if (!atspi_.probe(x11_bus)) return {error_reply("atspi_unavailable"), {}};
        if (!snap_copy || snap_copy->id != snap_id) return {error_reply("snapshot_expired"), {}};
        const AtspiElement* el = find_element(*snap_copy, el_id);
        if (!el) return {error_reply("element_not_found"), {}};
        if (!el->ref.valid()) return {error_reply("action_unsupported"), {}};

        auto res = atspi_.do_action(el->ref, action_name, budget, x11_bus);
        if (!res.ok) return {error_reply(res.error), {}};
        AtspiRef ref = el->ref;
        return {ok_reply({{"via", Json::make_string("ax")}}), [this, key, ref]() {
                  std::lock_guard<std::mutex> lk(mem_mu_);
                  memory_[key].last_element = ref;
                }};
      });
}

}  // namespace atlas
