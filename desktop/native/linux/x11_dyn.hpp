#pragma once

#include <cstdint>
#include <mutex>
#include <optional>
#include <string>
#include <vector>

#include "canvas.hpp"
#include "screen_rects.hpp"

namespace atlas {

struct X11WindowInfo {
  uint64_t id = 0;  // X11 Window XID
  int pid = 0;
  std::string title;
  std::string wm_class_instance;
  std::string wm_class_name;
  std::string subrole = "standard";  // "standard" or "dialog"
  Rect bounds;                       // global screen pixels
  bool hidden = false;               // minimized or on another desktop
  bool active = false;
};

struct X11AppInfo {
  std::string name;
  int pid = 0;
  std::string bundle_id;
  std::string wm_class_instance;
  std::string wm_class_name;
  std::string exe_name;
  bool active = false;
  bool hidden = false;
  std::vector<X11WindowInfo> windows;
};

struct DesktopEntry {
  std::string id;  // filename without .desktop
  std::string name;
  std::string exec_cmd;
  std::string startup_wm_class;
  bool no_display = false;
};

struct X11CaptureImage {
  int width = 0;
  int height = 0;
  std::vector<uint8_t> rgb;  // width * height * 3
};

class X11Client {
 public:
  X11Client();
  ~X11Client();

  X11Client(const X11Client&) = delete;
  X11Client& operator=(const X11Client&) = delete;

  // Checks display availability. Returns empty string if ready, or one of:
  // "wayland_unsupported" | "display_unavailable".
  std::string ensure_connected();

  // Returns true if an X11 display is currently usable.
  bool is_available();

  // Reads the root window's AT_SPI_BUS property (if set).
  std::string read_atspi_bus_property();

  // Lists running GUI apps with windows on X11.
  std::vector<X11AppInfo> list_apps();

  // Lists visible on-screen windows on the current desktop in front-to-back z-order.
  std::vector<X11StackWindow> on_screen_windows_front_to_back();

  // Finds frontmost active app and its active window.
  std::optional<X11AppInfo> frontmost_app();

  // Finds a specific running app by PID.
  std::optional<X11AppInfo> app_by_pid(int pid);

  // Checks if PID is alive in /proc.
  static bool pid_is_running(int pid);

  // Checks whether an app's identity matches expected_bundle_id (case-insensitive).
  static bool matches_bundle_id(const X11AppInfo& app, const std::string& expected);

  // Resolves an installed desktop entry or executable for `app-resolve`.
  std::optional<DesktopEntry> find_installed_app(const std::optional<std::string>& name,
                                                 const std::optional<std::string>& bundle_id);

  // Launches a desktop entry detached and returns the spawned child PID (or -1 on error).
  int launch_desktop_entry(const DesktopEntry& entry);

  // Captures a window's contents (via XComposite offscreen pixmap, falling back to XGetImage).
  std::optional<X11CaptureImage> capture_window(uint64_t window_id);

  // Synthesizes X11 events directly to target window via XSendEvent (preserving background focus).
  bool activate_window(uint64_t window_id);
  bool send_click(uint64_t window_id, int local_x, int local_y, int root_x, int root_y,
                  int button, int clicks);
  bool send_move(uint64_t window_id, int local_x, int local_y, int root_x, int root_y);
  bool send_drag(uint64_t window_id, int from_lx, int from_ly, int from_rx, int from_ry,
                 int to_lx, int to_ly, int to_rx, int to_ry, int button);
  bool send_scroll(uint64_t window_id, int local_x, int local_y, int root_x, int root_y,
                   const std::string& direction, int amount);
  bool send_key(uint64_t window_id, unsigned long keysym, unsigned int modifiers);

  // Foreground full-display capture and global XTest input synthesis.
  std::optional<X11CaptureImage> capture_screen(Rect& out_bounds);
  bool screen_move(int x, int y);
  bool screen_click(int x, int y, int button, int clicks);
  bool screen_drag(int from_x, int from_y, int to_x, int to_y, int button);
  bool screen_scroll(int x, int y, const std::string& direction, int amount);
  bool screen_key(unsigned long keysym, unsigned int modifiers);
  bool screen_type(const std::string& text);

 private:
  struct Impl;
  Impl* impl_ = nullptr;
  std::mutex mu_;

  void close_locked();
  bool load_libs_locked();
  std::string connect_locked();
  std::vector<DesktopEntry> scan_desktop_entries();
};

}  // namespace atlas
