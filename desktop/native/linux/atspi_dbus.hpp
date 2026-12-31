#pragma once

#include <cstdint>
#include <mutex>
#include <optional>
#include <string>
#include <vector>

#include "canvas.hpp"
#include "worker.hpp"

namespace atlas {

struct AtspiRef {
  std::string bus_name;
  std::string path;

  bool valid() const { return !bus_name.empty() && !path.empty(); }
  bool operator==(const AtspiRef& o) const { return bus_name == o.bus_name && path == o.path; }
};

struct AtspiElement {
  int id = 0;
  std::optional<int> parent;
  AtspiRef ref;
  std::string role;
  std::string subrole;
  std::string title;
  std::string description;
  std::string placeholder;
  bool has_string_value = false;
  std::string string_value;
  bool has_number_value = false;
  double number_value = 0.0;
  bool settable = false;
  bool enabled = true;
  bool editable = false;
  bool focused = false;
  bool selected = false;
  bool is_password = false;
  bool has_frame = false;
  Rect frame;        // canvas coordinates
  Rect screen_rect;  // screen coordinates
  std::vector<std::string> actions;
  std::vector<std::string> interfaces;
};

struct AtspiWalkResult {
  bool app_found = false;
  bool truncated = false;
  std::optional<int> focused_id;
  std::vector<AtspiElement> elements;
};

struct AtspiOpResult {
  bool ok = false;
  std::string error;  // empty if ok
  std::string via;    // "ax", "ax_press", "ax_focus"
};

class AtspiClient {
 public:
  explicit AtspiClient(std::optional<std::string> dbus_lib_name = std::string("libdbus-1.so.3"));
  ~AtspiClient();

  AtspiClient(const AtspiClient&) = delete;
  AtspiClient& operator=(const AtspiClient&) = delete;

  // Resolves the AT-SPI2 D-Bus address (using env, X11 property, or session bus).
  // Returns true if the AT-SPI2 bus is reachable.
  bool probe(const std::string& x11_bus_prop);

  // Walks the AT-SPI2 tree for the given PID and X11 window.
  // Returns std::nullopt if AT-SPI2 bus is unreachable.
  std::optional<AtspiWalkResult> walk_window(int pid, const Rect& window_bounds,
                                             const std::string& window_title,
                                             const CanvasTransform& transform, bool include_menus,
                                             const RequestBudget& budget,
                                             const std::string& x11_bus_prop);

  // Checks responsiveness of a specific AT-SPI2 window for `pid` (if registered on AT-SPI2).
  // Returns true if responsive or not registered on AT-SPI2; false if timed out/cancelled.
  bool ping_window(int pid, const Rect& window_bounds, const std::string& window_title,
                   const RequestBudget& budget, const std::string& x11_bus_prop);

  // Performs an AT-SPI2 Action by name on `ref`.
  AtspiOpResult do_action(const AtspiRef& ref, const std::string& action_name,
                          const RequestBudget& budget, const std::string& x11_bus_prop);

  // Inserts text into an AT-SPI2 EditableText element and confirms via readback.
  AtspiOpResult type_text(const AtspiRef& ref, const std::string& text, const RequestBudget& budget,
                          const std::string& x11_bus_prop);

  // Sets string (EditableText) or numeric (Value) on an AT-SPI2 element and confirms via readback.
  AtspiOpResult set_value_string(const AtspiRef& ref, const std::string& value,
                                 const RequestBudget& budget, const std::string& x11_bus_prop);
  AtspiOpResult set_value_number(const AtspiRef& ref, double value, const RequestBudget& budget,
                                 const std::string& x11_bus_prop);

  // Adjusts an AT-SPI2 Value (scroll bar) element by steps * 10% of range.
  AtspiOpResult scroll_value(const AtspiRef& ref, const std::string& direction, int amount,
                             const RequestBudget& budget, const std::string& x11_bus_prop);

  // Checks whether an AT-SPI2 element currently has the password role or editable/enabled state.
  bool check_is_password(const AtspiRef& ref, const RequestBudget& budget,
                         const std::string& x11_bus_prop);

 private:
  struct Impl;
  Impl* impl_ = nullptr;
  std::mutex mu_;

  bool ensure_lib_locked();
  std::string resolve_bus_address(const std::string& x11_bus_prop);
};

}  // namespace atlas
