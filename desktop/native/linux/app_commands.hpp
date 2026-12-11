#pragma once

#include <cstdint>
#include <map>
#include <mutex>
#include <optional>
#include <string>
#include <vector>

#include "atspi_dbus.hpp"
#include "json.hpp"
#include "worker.hpp"
#include "x11_dyn.hpp"

namespace atlas {

struct AppSnapshot {
  std::string id;
  uint64_t window_id = 0;
  Rect window_bounds;
  CanvasTransform transform;
  std::vector<AtspiElement> elements;
  std::optional<int> focused_id;
};

struct AppMemory {
  std::optional<AppSnapshot> snapshot;
  std::optional<AtspiRef> last_element;
  std::optional<AtspiRef> focused_element;
};

class CommandDispatcher {
 public:
  CommandDispatcher();
  Json handle(const Json& req);

 private:
  X11Client x11_;
  AtspiClient atspi_;
  PidWorkerPool workers_;
  std::mutex mem_mu_;
  std::map<std::pair<int, uint64_t>, AppMemory> memory_;
  uint64_t snapshot_seq_ = 0;

  Json handle_ping();
  Json handle_clock();
  Json handle_permissions(const Json& req);
  Json handle_frontmost();
  Json handle_app_list();
  Json handle_app_resolve(const Json& req);
  Json handle_app_wait(const Json& req);
  Json handle_app_state(const Json& req);
  Json handle_app_screenshot(const Json& req);
  Json handle_app_focus(const Json& req);
  Json handle_app_click(const Json& req);
  Json handle_app_drag(const Json& req);
  Json handle_app_move(const Json& req);
  Json handle_app_scroll(const Json& req);
  Json handle_app_key(const Json& req);
  Json handle_app_type(const Json& req);
  Json handle_app_set_value(const Json& req);
  Json handle_app_action(const Json& req);
  Json handle_watch_screen_input(const Json& req);
  Json handle_screen_screenshot(const Json& req);
  Json handle_screen_click(const Json& req);
  Json handle_screen_drag(const Json& req);
  Json handle_screen_move(const Json& req);
  Json handle_screen_scroll(const Json& req);
  Json handle_screen_key(const Json& req);
  Json handle_screen_type(const Json& req);
  Json handle_screen_hit_test(const Json& req);

  struct Aim {
    bool is_element = false;
    int element_id = 0;
    std::string snapshot;
    double x = 0.0;
    double y = 0.0;
  };

  static bool parse_pid(const Json& req, int& out_pid);
  static bool parse_optional_window(const Json& req, std::optional<uint64_t>& out_win);
  static bool parse_optional_expected_bundle_id(const Json& req,
                                                std::optional<std::string>& out_bid);
  static bool parse_aim(const Json& req, Aim& out_aim);
  static bool parse_canvas_point(const Json& obj, double& out_x, double& out_y);

  struct ResolvedTarget {
    X11AppInfo app;
    X11WindowInfo window;
    uint64_t start_time = 0;
  };
  std::optional<ResolvedTarget> resolve_pid_target(int pid,
                                                   const std::optional<uint64_t>& window_id,
                                                   const std::optional<std::string>& expected_bid,
                                                   bool require_window, std::string& out_error);

  static Json app_to_json(const X11AppInfo& app);
  static Json window_to_json(const X11WindowInfo& win);
  static Json element_to_json(const AtspiElement& el);
  std::string next_snapshot_id();
};

}  // namespace atlas
