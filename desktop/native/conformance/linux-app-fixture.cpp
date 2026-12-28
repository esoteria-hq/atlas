// Self-contained X11 + AT-SPI2 conformance fixture app for Linux atlas-helper.
// Compiles with: g++ -std=c++17 -O2 -pthread linux-app-fixture.cpp -ldl -o fixture
// Uses dlopen() for libX11.so.6 and libdbus-1.so.3 so no -dev headers are needed.

#include <dlfcn.h>
#include <poll.h>
#include <unistd.h>

#include <algorithm>
#include <atomic>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <iostream>
#include <mutex>
#include <sstream>
#include <string>
#include <thread>
#include <vector>

namespace {

// --- Minimal X11 ABI declarations ---
using XDisplay = void;
using XID = unsigned long;
using XWindow = XID;
using XAtom = unsigned long;
using XGC = void*;
using XKeySym = unsigned long;
using XBool = int;

constexpr int kExpose = 12;
constexpr int kKeyPress = 2;
constexpr int kButtonPress = 4;
constexpr int kFocusIn = 9;
constexpr long kExposureMask = 1L << 15;
constexpr long kKeyPressMask = 1L << 0;
constexpr long kButtonPressMask = 1L << 2;
constexpr long kButtonReleaseMask = 1L << 3;
constexpr long kPointerMotionMask = 1L << 6;
constexpr long kFocusChangeMask = 1L << 21;
constexpr XAtom kXaCardinal = 6;
constexpr XAtom kXaString = 31;
constexpr XAtom kXaWindow = 33;
constexpr int kPropModeReplace = 0;
constexpr int kRevertToParent = 2;

struct XKeyEvent {
  int type;
  unsigned long serial;
  XBool send_event;
  XDisplay* display;
  XWindow window;
  XWindow root;
  XWindow subwindow;
  unsigned long time;
  int x, y;
  int x_root, y_root;
  unsigned int state;
  unsigned int keycode;
  XBool same_screen;
};

struct XAnyEvent {
  int type;
  unsigned long serial;
  XBool send_event;
  XDisplay* display;
  XWindow window;
};

struct XButtonEvent {
  int type;
  unsigned long serial;
  XBool send_event;
  XDisplay* display;
  XWindow window;
  XWindow root;
  XWindow subwindow;
  unsigned long time;
  int x, y;
  int x_root, y_root;
  unsigned int state;
  unsigned int button;
  XBool same_screen;
};

union XEvent {
  int type;
  XAnyEvent xany;
  XKeyEvent xkey;
  XButtonEvent xbutton;
  long pad[24];
};

// --- Minimal D-Bus ABI declarations ---
using DBusConnection = void;
using DBusMessage = void;
using dbus_bool_t = uint32_t;

constexpr int kDbusBusSession = 0;
constexpr int kDbusTypeBoolean = 'b';
constexpr int kDbusTypeInt32 = 'i';
constexpr int kDbusTypeUint32 = 'u';
constexpr int kDbusTypeDouble = 'd';
constexpr int kDbusTypeString = 's';
constexpr int kDbusTypeObjectPath = 'o';
constexpr int kDbusTypeArray = 'a';
constexpr int kDbusTypeVariant = 'v';
constexpr int kDbusTypeStruct = 'r';
constexpr int kDbusTypeDictEntry = 'e';
constexpr int kDbusMessageTypeMethodCall = 1;

struct DBusErrorBuf {
  const char* name;
  const char* message;
  unsigned int flags;
  void* padding[8];
};

struct DBusMessageIterBuf {
  void* dummy[24];
};

struct X11Lib {
  void* handle = nullptr;
  int (*XInitThreads)() = nullptr;
  XDisplay* (*XOpenDisplay)(const char*) = nullptr;
  int (*XCloseDisplay)(XDisplay*) = nullptr;
  int (*XDefaultScreen)(XDisplay*) = nullptr;
  XWindow (*XDefaultRootWindow)(XDisplay*) = nullptr;
  XWindow (*XCreateSimpleWindow)(XDisplay*, XWindow, int, int, unsigned int, unsigned int,
                                 unsigned int, unsigned long, unsigned long) = nullptr;
  int (*XSelectInput)(XDisplay*, XWindow, long) = nullptr;
  int (*XMapWindow)(XDisplay*, XWindow) = nullptr;
  int (*XMoveWindow)(XDisplay*, XWindow, int, int) = nullptr;
  int (*XLowerWindow)(XDisplay*, XWindow) = nullptr;
  int (*XRaiseWindow)(XDisplay*, XWindow) = nullptr;
  int (*XSetInputFocus)(XDisplay*, XWindow, int, unsigned long) = nullptr;
  XAtom (*XInternAtom)(XDisplay*, const char*, XBool) = nullptr;
  int (*XChangeProperty)(XDisplay*, XWindow, XAtom, XAtom, int, int, const unsigned char*,
                         int) = nullptr;
  int (*XGetWindowProperty)(XDisplay*, XWindow, XAtom, long, long, XBool, XAtom, XAtom*, int*,
                            unsigned long*, unsigned long*, unsigned char**) = nullptr;
  int (*XFree)(void*) = nullptr;
  int (*XFlush)(XDisplay*) = nullptr;
  int (*XSync)(XDisplay*, XBool) = nullptr;
  int (*XPending)(XDisplay*) = nullptr;
  int (*XNextEvent)(XDisplay*, XEvent*) = nullptr;
  int (*XConnectionNumber)(XDisplay*) = nullptr;
  XGC (*XDefaultGC)(XDisplay*, int) = nullptr;
  int (*XSetForeground)(XDisplay*, XGC, unsigned long) = nullptr;
  int (*XFillRectangle)(XDisplay*, XWindow, XGC, int, int, unsigned int, unsigned int) = nullptr;
  XKeySym (*XKeycodeToKeysym)(XDisplay*, unsigned char, int) = nullptr;

  bool load() {
    handle = dlopen("libX11.so.6", RTLD_LAZY | RTLD_LOCAL);
    if (!handle) return false;
    auto s = [this](const char* n) { return dlsym(handle, n); };
    XInitThreads = reinterpret_cast<decltype(XInitThreads)>(s("XInitThreads"));
    XOpenDisplay = reinterpret_cast<decltype(XOpenDisplay)>(s("XOpenDisplay"));
    XCloseDisplay = reinterpret_cast<decltype(XCloseDisplay)>(s("XCloseDisplay"));
    XDefaultScreen = reinterpret_cast<decltype(XDefaultScreen)>(s("XDefaultScreen"));
    XDefaultRootWindow = reinterpret_cast<decltype(XDefaultRootWindow)>(s("XDefaultRootWindow"));
    XCreateSimpleWindow = reinterpret_cast<decltype(XCreateSimpleWindow)>(s("XCreateSimpleWindow"));
    XSelectInput = reinterpret_cast<decltype(XSelectInput)>(s("XSelectInput"));
    XMapWindow = reinterpret_cast<decltype(XMapWindow)>(s("XMapWindow"));
    XMoveWindow = reinterpret_cast<decltype(XMoveWindow)>(s("XMoveWindow"));
    XLowerWindow = reinterpret_cast<decltype(XLowerWindow)>(s("XLowerWindow"));
    XRaiseWindow = reinterpret_cast<decltype(XRaiseWindow)>(s("XRaiseWindow"));
    XSetInputFocus = reinterpret_cast<decltype(XSetInputFocus)>(s("XSetInputFocus"));
    XInternAtom = reinterpret_cast<decltype(XInternAtom)>(s("XInternAtom"));
    XChangeProperty = reinterpret_cast<decltype(XChangeProperty)>(s("XChangeProperty"));
    XGetWindowProperty = reinterpret_cast<decltype(XGetWindowProperty)>(s("XGetWindowProperty"));
    XFree = reinterpret_cast<decltype(XFree)>(s("XFree"));
    XFlush = reinterpret_cast<decltype(XFlush)>(s("XFlush"));
    XSync = reinterpret_cast<decltype(XSync)>(s("XSync"));
    XPending = reinterpret_cast<decltype(XPending)>(s("XPending"));
    XNextEvent = reinterpret_cast<decltype(XNextEvent)>(s("XNextEvent"));
    XConnectionNumber = reinterpret_cast<decltype(XConnectionNumber)>(s("XConnectionNumber"));
    XDefaultGC = reinterpret_cast<decltype(XDefaultGC)>(s("XDefaultGC"));
    XSetForeground = reinterpret_cast<decltype(XSetForeground)>(s("XSetForeground"));
    XFillRectangle = reinterpret_cast<decltype(XFillRectangle)>(s("XFillRectangle"));
    XKeycodeToKeysym = reinterpret_cast<decltype(XKeycodeToKeysym)>(s("XKeycodeToKeysym"));
    if (XInitThreads) XInitThreads();
    return XOpenDisplay && XCreateSimpleWindow && XMapWindow && XChangeProperty && XNextEvent;
  }
};

struct DbusLib {
  void* handle = nullptr;
  dbus_bool_t (*dbus_threads_init_default)() = nullptr;
  void (*dbus_error_init)(DBusErrorBuf*) = nullptr;
  void (*dbus_error_free)(DBusErrorBuf*) = nullptr;
  dbus_bool_t (*dbus_error_is_set)(const DBusErrorBuf*) = nullptr;
  DBusConnection* (*dbus_bus_get_private)(int, DBusErrorBuf*) = nullptr;
  DBusConnection* (*dbus_connection_open_private)(const char*, DBusErrorBuf*) = nullptr;
  dbus_bool_t (*dbus_bus_register)(DBusConnection*, DBusErrorBuf*) = nullptr;
  const char* (*dbus_bus_get_unique_name)(DBusConnection*) = nullptr;
  void (*dbus_connection_set_exit_on_disconnect)(DBusConnection*, dbus_bool_t) = nullptr;
  void (*dbus_connection_close)(DBusConnection*) = nullptr;
  void (*dbus_connection_unref)(DBusConnection*) = nullptr;
  dbus_bool_t (*dbus_connection_read_write)(DBusConnection*, int) = nullptr;
  DBusMessage* (*dbus_connection_pop_message)(DBusConnection*) = nullptr;
  dbus_bool_t (*dbus_connection_send)(DBusConnection*, DBusMessage*, uint32_t*) = nullptr;
  void (*dbus_connection_flush)(DBusConnection*) = nullptr;
  DBusMessage* (*dbus_message_new_method_call)(const char*, const char*, const char*,
                                               const char*) = nullptr;
  DBusMessage* (*dbus_message_new_method_return)(DBusMessage*) = nullptr;
  DBusMessage* (*dbus_message_new_error)(DBusMessage*, const char*, const char*) = nullptr;
  void (*dbus_message_unref)(DBusMessage*) = nullptr;
  int (*dbus_message_get_type)(DBusMessage*) = nullptr;
  const char* (*dbus_message_get_path)(DBusMessage*) = nullptr;
  const char* (*dbus_message_get_interface)(DBusMessage*) = nullptr;
  const char* (*dbus_message_get_member)(DBusMessage*) = nullptr;
  DBusMessage* (*dbus_connection_send_with_reply_and_block)(DBusConnection*, DBusMessage*, int,
                                                            DBusErrorBuf*) = nullptr;
  dbus_bool_t (*dbus_message_iter_init)(DBusMessage*, DBusMessageIterBuf*) = nullptr;
  void (*dbus_message_iter_init_append)(DBusMessage*, DBusMessageIterBuf*) = nullptr;
  int (*dbus_message_iter_get_arg_type)(DBusMessageIterBuf*) = nullptr;
  dbus_bool_t (*dbus_message_iter_next)(DBusMessageIterBuf*) = nullptr;
  void (*dbus_message_iter_recurse)(DBusMessageIterBuf*, DBusMessageIterBuf*) = nullptr;
  void (*dbus_message_iter_get_basic)(DBusMessageIterBuf*, void*) = nullptr;
  dbus_bool_t (*dbus_message_iter_append_basic)(DBusMessageIterBuf*, int, const void*) = nullptr;
  dbus_bool_t (*dbus_message_iter_open_container)(DBusMessageIterBuf*, int, const char*,
                                                  DBusMessageIterBuf*) = nullptr;
  dbus_bool_t (*dbus_message_iter_close_container)(DBusMessageIterBuf*,
                                                   DBusMessageIterBuf*) = nullptr;

  bool load() {
    handle = dlopen("libdbus-1.so.3", RTLD_LAZY | RTLD_LOCAL);
    if (!handle) return false;
    auto s = [this](const char* n) { return dlsym(handle, n); };
    dbus_threads_init_default = reinterpret_cast<decltype(dbus_threads_init_default)>(s("dbus_threads_init_default"));
    dbus_error_init = reinterpret_cast<decltype(dbus_error_init)>(s("dbus_error_init"));
    dbus_error_free = reinterpret_cast<decltype(dbus_error_free)>(s("dbus_error_free"));
    dbus_error_is_set = reinterpret_cast<decltype(dbus_error_is_set)>(s("dbus_error_is_set"));
    dbus_bus_get_private = reinterpret_cast<decltype(dbus_bus_get_private)>(s("dbus_bus_get_private"));
    dbus_connection_open_private = reinterpret_cast<decltype(dbus_connection_open_private)>(s("dbus_connection_open_private"));
    dbus_bus_register = reinterpret_cast<decltype(dbus_bus_register)>(s("dbus_bus_register"));
    dbus_bus_get_unique_name = reinterpret_cast<decltype(dbus_bus_get_unique_name)>(s("dbus_bus_get_unique_name"));
    dbus_connection_set_exit_on_disconnect = reinterpret_cast<decltype(dbus_connection_set_exit_on_disconnect)>(s("dbus_connection_set_exit_on_disconnect"));
    dbus_connection_close = reinterpret_cast<decltype(dbus_connection_close)>(s("dbus_connection_close"));
    dbus_connection_unref = reinterpret_cast<decltype(dbus_connection_unref)>(s("dbus_connection_unref"));
    dbus_connection_read_write = reinterpret_cast<decltype(dbus_connection_read_write)>(s("dbus_connection_read_write"));
    dbus_connection_pop_message = reinterpret_cast<decltype(dbus_connection_pop_message)>(s("dbus_connection_pop_message"));
    dbus_connection_send = reinterpret_cast<decltype(dbus_connection_send)>(s("dbus_connection_send"));
    dbus_connection_flush = reinterpret_cast<decltype(dbus_connection_flush)>(s("dbus_connection_flush"));
    dbus_message_new_method_call = reinterpret_cast<decltype(dbus_message_new_method_call)>(s("dbus_message_new_method_call"));
    dbus_message_new_method_return = reinterpret_cast<decltype(dbus_message_new_method_return)>(s("dbus_message_new_method_return"));
    dbus_message_new_error = reinterpret_cast<decltype(dbus_message_new_error)>(s("dbus_message_new_error"));
    dbus_message_unref = reinterpret_cast<decltype(dbus_message_unref)>(s("dbus_message_unref"));
    dbus_message_get_type = reinterpret_cast<decltype(dbus_message_get_type)>(s("dbus_message_get_type"));
    dbus_message_get_path = reinterpret_cast<decltype(dbus_message_get_path)>(s("dbus_message_get_path"));
    dbus_message_get_interface = reinterpret_cast<decltype(dbus_message_get_interface)>(s("dbus_message_get_interface"));
    dbus_message_get_member = reinterpret_cast<decltype(dbus_message_get_member)>(s("dbus_message_get_member"));
    dbus_connection_send_with_reply_and_block = reinterpret_cast<decltype(dbus_connection_send_with_reply_and_block)>(s("dbus_connection_send_with_reply_and_block"));
    dbus_message_iter_init = reinterpret_cast<decltype(dbus_message_iter_init)>(s("dbus_message_iter_init"));
    dbus_message_iter_init_append = reinterpret_cast<decltype(dbus_message_iter_init_append)>(s("dbus_message_iter_init_append"));
    dbus_message_iter_get_arg_type = reinterpret_cast<decltype(dbus_message_iter_get_arg_type)>(s("dbus_message_iter_get_arg_type"));
    dbus_message_iter_next = reinterpret_cast<decltype(dbus_message_iter_next)>(s("dbus_message_iter_next"));
    dbus_message_iter_recurse = reinterpret_cast<decltype(dbus_message_iter_recurse)>(s("dbus_message_iter_recurse"));
    dbus_message_iter_get_basic = reinterpret_cast<decltype(dbus_message_iter_get_basic)>(s("dbus_message_iter_get_basic"));
    dbus_message_iter_append_basic = reinterpret_cast<decltype(dbus_message_iter_append_basic)>(s("dbus_message_iter_append_basic"));
    dbus_message_iter_open_container = reinterpret_cast<decltype(dbus_message_iter_open_container)>(s("dbus_message_iter_open_container"));
    dbus_message_iter_close_container = reinterpret_cast<decltype(dbus_message_iter_close_container)>(s("dbus_message_iter_close_container"));
    if (dbus_threads_init_default) dbus_threads_init_default();
    return dbus_connection_open_private && dbus_bus_register && dbus_connection_pop_message;
  }
};

struct FixtureState {
  std::mutex mu;
  std::string field_text;
  int32_t field_caret = 0;
  std::string secret_text = "fixture-password";
  std::string readonly_text = "Keep this value";
  std::string long_text;
  int32_t long_caret = 0;
  int press_count = 0;
  double scroll_value = 0.0;
  int last_btn = 0;
  int last_btn_x = -1;
  int last_btn_y = -1;
  int stuck_clicks = 0;
  bool has_stuck_window = false;
  std::chrono::steady_clock::time_point stall_until{};
  std::string current_label;
  XWindow main_win = 0;
  XWindow stuck_win = 0;
};

void set_window_props(X11Lib& x11, XDisplay* dpy, XWindow win, const std::string& title,
                      const std::string& wm_inst, const std::string& wm_cls) {
  XAtom net_wm_pid = x11.XInternAtom(dpy, "_NET_WM_PID", 0);
  XAtom net_wm_name = x11.XInternAtom(dpy, "_NET_WM_NAME", 0);
  XAtom utf8 = x11.XInternAtom(dpy, "UTF8_STRING", 0);
  XAtom wm_name = x11.XInternAtom(dpy, "WM_NAME", 0);
  XAtom wm_class = x11.XInternAtom(dpy, "WM_CLASS", 0);

  long pid = static_cast<long>(getpid());
  x11.XChangeProperty(dpy, win, net_wm_pid, kXaCardinal, 32, kPropModeReplace,
                      reinterpret_cast<const unsigned char*>(&pid), 1);
  x11.XChangeProperty(dpy, win, net_wm_name, utf8, 8, kPropModeReplace,
                      reinterpret_cast<const unsigned char*>(title.data()),
                      static_cast<int>(title.size()));
  x11.XChangeProperty(dpy, win, wm_name, kXaString, 8, kPropModeReplace,
                      reinterpret_cast<const unsigned char*>(title.data()),
                      static_cast<int>(title.size()));
  std::string cls_buf = wm_inst + '\0' + wm_cls + '\0';
  x11.XChangeProperty(dpy, win, wm_class, kXaString, 8, kPropModeReplace,
                      reinterpret_cast<const unsigned char*>(cls_buf.data()),
                      static_cast<int>(cls_buf.size()));
}

void draw_window(X11Lib& x11, XDisplay* dpy, int screen, XWindow win, unsigned long bg, int w,
                 int h) {
  XGC gc = x11.XDefaultGC(dpy, screen);
  x11.XSetForeground(dpy, gc, bg);
  x11.XFillRectangle(dpy, win, gc, 0, 0, static_cast<unsigned int>(w), static_cast<unsigned int>(h));
  x11.XSetForeground(dpy, gc, 0x2266CCUL);
  x11.XFillRectangle(dpy, win, gc, 20, 20, static_cast<unsigned int>(std::max(10, w - 40)), 40);
  x11.XFlush(dpy);
}

std::string resolve_a11y_addr(DbusLib& db) {
  if (const char* env = std::getenv("AT_SPI_BUS_ADDRESS"); env && env[0]) return env;
  if (const char* sess = std::getenv("DBUS_SESSION_BUS_ADDRESS"); sess && sess[0]) {
    DBusErrorBuf err{};
    db.dbus_error_init(&err);
    DBusConnection* sc = db.dbus_bus_get_private(kDbusBusSession, &err);
    db.dbus_error_free(&err);
    if (sc) {
      db.dbus_connection_set_exit_on_disconnect(sc, 0);
      DBusMessage* req = db.dbus_message_new_method_call("org.a11y.Bus", "/org/a11y/bus",
                                                         "org.a11y.Bus", "GetAddress");
      DBusErrorBuf e2{};
      db.dbus_error_init(&e2);
      DBusMessage* rep = db.dbus_connection_send_with_reply_and_block(sc, req, 2000, &e2);
      db.dbus_message_unref(req);
      db.dbus_error_free(&e2);
      std::string out;
      if (rep) {
        DBusMessageIterBuf it{};
        if (db.dbus_message_iter_init(rep, &it) &&
            db.dbus_message_iter_get_arg_type(&it) == kDbusTypeString) {
          const char* s = nullptr;
          db.dbus_message_iter_get_basic(&it, &s);
          if (s) out = s;
        }
        db.dbus_message_unref(rep);
      }
      db.dbus_connection_close(sc);
      db.dbus_connection_unref(sc);
      return out;
    }
  }
  return "";
}

// Convert UTF-8 character offset to byte index.
size_t utf8_byte_offset(const std::string& s, int32_t char_off) {
  if (char_off <= 0) return 0;
  size_t i = 0;
  int32_t c = 0;
  while (i < s.size() && c < char_off) {
    unsigned char b = static_cast<unsigned char>(s[i]);
    if (b < 0x80) i += 1;
    else if ((b & 0xE0) == 0xC0) i += 2;
    else if ((b & 0xF0) == 0xE0) i += 3;
    else if ((b & 0xF8) == 0xF0) i += 4;
    else i += 1;
    ++c;
  }
  return i;
}

struct NodeInfo {
  std::string path;
  std::string role;
  std::string name;
  std::string placeholder;
  int x = 0, y = 0, w = 0, h = 0;
  bool enabled = true;
  bool editable = false;
  bool has_text = false;
  bool has_editable_text = false;
  bool has_value = false;
  std::vector<std::string> actions;
  std::vector<std::string> children;
};

bool get_node(FixtureState& st, const std::string& path, NodeInfo& out) {
  std::lock_guard<std::mutex> lk(st.mu);
  out = NodeInfo{};
  out.path = path;
  if (path == "/org/a11y/atspi/accessible/root") {
    out.role = "application";
    out.name = "AtlasAppFixture";
    out.children = {"/win/main"};
    if (st.has_stuck_window) out.children.push_back("/win/stuck");
    return true;
  }
  if (path == "/win/main") {
    out.role = "frame";
    out.name = "Atlas conformance fixture";
    out.x = 80; out.y = 60; out.w = 640; out.h = 480;
    out.children = {"/el/menubar", "/el/panel", "/el/count", "/el/disabled",
                    "/el/pressed", "/el/longtext", "/el/vscroll", "/el/topline",
                    "/el/frameless"};
    return true;
  }
  if (path == "/el/panel") {
    // Empty layout group to verify layout-group omission while preserving children.
    out.role = "panel";
    out.x = 90; out.y = 80; out.w = 340; out.h = 100;
    out.children = {"/el/field", "/el/secret", "/el/readonly"};
    return true;
  }
  if (path == "/el/menubar") {
    out.role = "menu bar";
    out.name = "Main menu";
    out.x = 80; out.y = 60; out.w = 640; out.h = 24;
    out.children = {"/el/filemenu"};
    return true;
  }
  if (path == "/el/filemenu") {
    out.role = "menu item";
    out.name = "File";
    out.x = 84; out.y = 62; out.w = 60; out.h = 20;
    out.actions = {"click"};
    return true;
  }
  if (path == "/el/field") {
    out.role = "text";
    out.name = "Type here";
    out.placeholder = "Type here";
    out.x = 100; out.y = 90; out.w = 300; out.h = 30;
    out.editable = true;
    out.has_text = true;
    out.has_editable_text = true;
    return true;
  }
  if (path == "/el/secret") {
    out.role = "password text";
    out.name = "Password";
    out.x = 100; out.y = 125; out.w = 300; out.h = 24;
    out.editable = true;
    out.has_text = true;
    out.has_editable_text = true;
    return true;
  }
  if (path == "/el/readonly") {
    out.role = "text";
    out.name = "Read only";
    out.x = 100; out.y = 152; out.w = 300; out.h = 24;
    out.editable = false;
    out.has_text = true;
    out.has_editable_text = false;
    return true;
  }
  if (path == "/el/count") {
    out.role = "push button";
    out.name = "Count";
    out.x = 100; out.y = 190; out.w = 120; out.h = 36;
    out.actions = {"click"};
    return true;
  }
  if (path == "/el/disabled") {
    out.role = "push button";
    out.name = "Disabled";
    out.x = 240; out.y = 190; out.w = 120; out.h = 36;
    out.enabled = false;
    out.actions = {"click"};
    return true;
  }
  if (path == "/el/pressed") {
    out.role = "label";
    out.name = "Pressed " + std::to_string(st.press_count);
    out.x = 100; out.y = 240; out.w = 200; out.h = 24;
    return true;
  }
  if (path == "/el/longtext") {
    out.role = "text";
    out.name = "Long text";
    out.x = 100; out.y = 280; out.w = 400; out.h = 150;
    out.editable = true;
    out.has_text = true;
    out.has_editable_text = true;
    return true;
  }
  if (path == "/el/vscroll") {
    out.role = "scroll bar";
    out.name = "Vertical scroll";
    out.x = 505; out.y = 280; out.w = 20; out.h = 150;
    out.has_value = true;
    return true;
  }
  if (path == "/el/topline") {
    out.role = "label";
    out.name = "Top line " + std::to_string(static_cast<int>(std::lround(st.scroll_value)));
    out.x = 100; out.y = 440; out.w = 200; out.h = 24;
    return true;
  }
  if (path == "/el/frameless") {
    out.role = "label";
    out.name = "Frameless " + std::to_string(st.last_btn) + "@" + std::to_string(st.last_btn_x) +
               "," + std::to_string(st.last_btn_y);
    return true;
  }
  if (path == "/win/stuck" && st.has_stuck_window) {
    out.role = "frame";
    out.name = "Atlas stuck fixture";
    out.x = 120; out.y = 120; out.w = 320; out.h = 240;
    out.children = {"/el/stuck_btn"};
    return true;
  }
  if (path == "/el/stuck_btn" && st.has_stuck_window) {
    out.role = "push button";
    out.name = "Stuck clicks " + std::to_string(st.stuck_clicks);
    out.x = 150; out.y = 160; out.w = 180; out.h = 40;
    out.actions = {"click"};
    return true;
  }
  return false;
}

void run_dbus_server(DbusLib& db, FixtureState& st, std::atomic<bool>& stop,
                     const std::string& a11y_addr) {
  DBusErrorBuf err{};
  db.dbus_error_init(&err);
  DBusConnection* conn = db.dbus_connection_open_private(a11y_addr.c_str(), &err);
  db.dbus_error_free(&err);
  if (!conn) return;
  db.dbus_connection_set_exit_on_disconnect(conn, 0);
  db.dbus_error_init(&err);
  if (!db.dbus_bus_register(conn, &err)) {
    db.dbus_error_free(&err);
    db.dbus_connection_close(conn);
    db.dbus_connection_unref(conn);
    return;
  }
  db.dbus_error_free(&err);
  std::string unique = db.dbus_bus_get_unique_name(conn);

  // Register this app with AT-SPI2 Registry via Socket.Embed((unique, "/org/a11y/atspi/accessible/root")).
  {
    DBusMessage* req = db.dbus_message_new_method_call(
        "org.a11y.atspi.Registry", "/org/a11y/atspi/accessible/root", "org.a11y.atspi.Socket",
        "Embed");
    DBusMessageIterBuf it{}, st_it{};
    db.dbus_message_iter_init_append(req, &it);
    db.dbus_message_iter_open_container(&it, kDbusTypeStruct, nullptr, &st_it);
    const char* bn = unique.c_str();
    const char* op = "/org/a11y/atspi/accessible/root";
    db.dbus_message_iter_append_basic(&st_it, kDbusTypeString, &bn);
    db.dbus_message_iter_append_basic(&st_it, kDbusTypeObjectPath, &op);
    db.dbus_message_iter_close_container(&it, &st_it);
    DBusErrorBuf e2{};
    db.dbus_error_init(&e2);
    DBusMessage* rep = db.dbus_connection_send_with_reply_and_block(conn, req, 3000, &e2);
    db.dbus_message_unref(req);
    db.dbus_error_free(&e2);
    if (rep) db.dbus_message_unref(rep);
  }

  while (!stop.load()) {
    db.dbus_connection_read_write(conn, 25);
    while (DBusMessage* msg = db.dbus_connection_pop_message(conn)) {
      if (db.dbus_message_get_type(msg) != kDbusMessageTypeMethodCall) {
        db.dbus_message_unref(msg);
        continue;
      }
      const char* path_c = db.dbus_message_get_path(msg);
      const char* iface_c = db.dbus_message_get_interface(msg);
      const char* member_c = db.dbus_message_get_member(msg);
      std::string path = path_c ? path_c : "";
      std::string iface = iface_c ? iface_c : "";
      std::string member = member_c ? member_c : "";

      // Honor stall for stuck window objects.
      if (path == "/win/stuck" || path == "/el/stuck_btn") {
        std::chrono::steady_clock::time_point until;
        {
          std::lock_guard<std::mutex> lk(st.mu);
          until = st.stall_until;
        }
        auto now = std::chrono::steady_clock::now();
        if (until > now) {
          std::this_thread::sleep_until(until);
        }
      }

      NodeInfo node;
      DBusMessage* rep = nullptr;
      if (!get_node(st, path, node)) {
        rep = db.dbus_message_new_error(msg, "org.freedesktop.DBus.Error.UnknownObject",
                                        "No such node");
      } else if (iface == "org.a11y.atspi.Accessible") {
        rep = db.dbus_message_new_method_return(msg);
        DBusMessageIterBuf it{};
        db.dbus_message_iter_init_append(rep, &it);
        if (member == "GetRoleName") {
          const char* r = node.role.c_str();
          db.dbus_message_iter_append_basic(&it, kDbusTypeString, &r);
        } else if (member == "GetChildren") {
          DBusMessageIterBuf arr{};
          db.dbus_message_iter_open_container(&it, kDbusTypeArray, "(so)", &arr);
          for (const auto& cp : node.children) {
            DBusMessageIterBuf s{};
            db.dbus_message_iter_open_container(&arr, kDbusTypeStruct, nullptr, &s);
            const char* bn = unique.c_str();
            const char* op = cp.c_str();
            db.dbus_message_iter_append_basic(&s, kDbusTypeString, &bn);
            db.dbus_message_iter_append_basic(&s, kDbusTypeObjectPath, &op);
            db.dbus_message_iter_close_container(&arr, &s);
          }
          db.dbus_message_iter_close_container(&it, &arr);
        } else if (member == "GetState") {
          uint32_t w0 = (1u << 26) | (1u << 30);  // SHOWING | VISIBLE
          if (node.enabled) w0 |= (1u << 9) | (1u << 24);  // ENABLED | SENSITIVE
          if (node.editable) w0 |= (1u << 8);              // EDITABLE
          uint32_t w1 = 0;
          DBusMessageIterBuf arr{};
          db.dbus_message_iter_open_container(&it, kDbusTypeArray, "u", &arr);
          db.dbus_message_iter_append_basic(&arr, kDbusTypeUint32, &w0);
          db.dbus_message_iter_append_basic(&arr, kDbusTypeUint32, &w1);
          db.dbus_message_iter_close_container(&it, &arr);
        } else if (member == "GetInterfaces") {
          std::vector<const char*> ifaces = {"org.a11y.atspi.Accessible",
                                             "org.a11y.atspi.Component"};
          if (!node.actions.empty()) ifaces.push_back("org.a11y.atspi.Action");
          if (node.has_text) ifaces.push_back("org.a11y.atspi.Text");
          if (node.has_editable_text) ifaces.push_back("org.a11y.atspi.EditableText");
          if (node.has_value) ifaces.push_back("org.a11y.atspi.Value");
          DBusMessageIterBuf arr{};
          db.dbus_message_iter_open_container(&it, kDbusTypeArray, "s", &arr);
          for (const char* name : ifaces) {
            db.dbus_message_iter_append_basic(&arr, kDbusTypeString, &name);
          }
          db.dbus_message_iter_close_container(&it, &arr);
        } else if (member == "GetAttributes") {
          DBusMessageIterBuf arr{};
          db.dbus_message_iter_open_container(&it, kDbusTypeArray, "{ss}", &arr);
          if (!node.placeholder.empty()) {
            DBusMessageIterBuf ent{};
            db.dbus_message_iter_open_container(&arr, kDbusTypeDictEntry, nullptr, &ent);
            const char* k = "placeholder-text";
            const char* v = node.placeholder.c_str();
            db.dbus_message_iter_append_basic(&ent, kDbusTypeString, &k);
            db.dbus_message_iter_append_basic(&ent, kDbusTypeString, &v);
            db.dbus_message_iter_close_container(&arr, &ent);
          }
          db.dbus_message_iter_close_container(&it, &arr);
        }
      } else if (iface == "org.a11y.atspi.Component" && member == "GetExtents") {
        rep = db.dbus_message_new_method_return(msg);
        DBusMessageIterBuf it{}, s{};
        db.dbus_message_iter_init_append(rep, &it);
        db.dbus_message_iter_open_container(&it, kDbusTypeStruct, nullptr, &s);
        int32_t x = node.x, y = node.y, w = node.w, h = node.h;
        db.dbus_message_iter_append_basic(&s, kDbusTypeInt32, &x);
        db.dbus_message_iter_append_basic(&s, kDbusTypeInt32, &y);
        db.dbus_message_iter_append_basic(&s, kDbusTypeInt32, &w);
        db.dbus_message_iter_append_basic(&s, kDbusTypeInt32, &h);
        db.dbus_message_iter_close_container(&it, &s);
      } else if (iface == "org.a11y.atspi.Action") {
        rep = db.dbus_message_new_method_return(msg);
        DBusMessageIterBuf it{};
        db.dbus_message_iter_init_append(rep, &it);
        if (member == "GetActions") {
          DBusMessageIterBuf arr{};
          db.dbus_message_iter_open_container(&it, kDbusTypeArray, "(sss)", &arr);
          for (const auto& a : node.actions) {
            DBusMessageIterBuf s{};
            db.dbus_message_iter_open_container(&arr, kDbusTypeStruct, nullptr, &s);
            const char* n = a.c_str();
            const char* empty = "";
            db.dbus_message_iter_append_basic(&s, kDbusTypeString, &n);
            db.dbus_message_iter_append_basic(&s, kDbusTypeString, &empty);
            db.dbus_message_iter_append_basic(&s, kDbusTypeString, &empty);
            db.dbus_message_iter_close_container(&arr, &s);
          }
          db.dbus_message_iter_close_container(&it, &arr);
        } else if (member == "DoAction") {
          dbus_bool_t ok = 0;
          if (node.enabled && !node.actions.empty()) {
            std::lock_guard<std::mutex> lk(st.mu);
            if (path == "/el/count") {
              st.press_count++;
              ok = 1;
            } else if (path == "/el/stuck_btn") {
              st.stuck_clicks++;
              ok = 1;
            } else if (path == "/el/filemenu") {
              ok = 1;
            }
          }
          db.dbus_message_iter_append_basic(&it, kDbusTypeBoolean, &ok);
        }
      } else if (iface == "org.a11y.atspi.Text") {
        rep = db.dbus_message_new_method_return(msg);
        DBusMessageIterBuf it{};
        db.dbus_message_iter_init_append(rep, &it);
        if (member == "GetText") {
          std::lock_guard<std::mutex> lk(st.mu);
          const std::string& val = (path == "/el/field")      ? st.field_text
                                   : (path == "/el/secret")   ? st.secret_text
                                   : (path == "/el/readonly") ? st.readonly_text
                                                              : st.long_text;
          const char* s = val.c_str();
          db.dbus_message_iter_append_basic(&it, kDbusTypeString, &s);
        } else if (member == "GetSelection") {
          int32_t z = 0;
          db.dbus_message_iter_append_basic(&it, kDbusTypeInt32, &z);
          db.dbus_message_iter_append_basic(&it, kDbusTypeInt32, &z);
        } else if (member == "SetCaretOffset") {
          DBusMessageIterBuf rit{};
          int32_t off = 0;
          if (db.dbus_message_iter_init(msg, &rit) &&
              db.dbus_message_iter_get_arg_type(&rit) == kDbusTypeInt32) {
            db.dbus_message_iter_get_basic(&rit, &off);
          }
          {
            std::lock_guard<std::mutex> lk(st.mu);
            if (path == "/el/field") st.field_caret = off;
            else if (path == "/el/longtext") st.long_caret = off;
          }
          dbus_bool_t ok = 1;
          db.dbus_message_iter_append_basic(&it, kDbusTypeBoolean, &ok);
        }
      } else if (iface == "org.a11y.atspi.EditableText") {
        rep = db.dbus_message_new_method_return(msg);
        DBusMessageIterBuf it{};
        db.dbus_message_iter_init_append(rep, &it);
        dbus_bool_t ok = 0;
        if (member == "InsertText" && node.editable) {
          DBusMessageIterBuf rit{};
          int32_t pos = 0;
          const char* text = nullptr;
          if (db.dbus_message_iter_init(msg, &rit) &&
              db.dbus_message_iter_get_arg_type(&rit) == kDbusTypeInt32) {
            db.dbus_message_iter_get_basic(&rit, &pos);
            if (db.dbus_message_iter_next(&rit) &&
                db.dbus_message_iter_get_arg_type(&rit) == kDbusTypeString) {
              db.dbus_message_iter_get_basic(&rit, &text);
            }
          }
          if (text) {
            std::lock_guard<std::mutex> lk(st.mu);
            std::string& dst = (path == "/el/field") ? st.field_text : st.long_text;
            size_t byte_pos = utf8_byte_offset(dst, pos);
            dst.insert(byte_pos, text);
            ok = 1;
          }
        } else if (member == "SetTextContents" && node.editable) {
          DBusMessageIterBuf rit{};
          const char* text = nullptr;
          if (db.dbus_message_iter_init(msg, &rit) &&
              db.dbus_message_iter_get_arg_type(&rit) == kDbusTypeString) {
            db.dbus_message_iter_get_basic(&rit, &text);
          }
          if (text) {
            std::lock_guard<std::mutex> lk(st.mu);
            if (path == "/el/field") {
              st.field_text = text;
              st.field_caret = static_cast<int32_t>(st.field_text.size());
              ok = 1;
            } else if (path == "/el/longtext") {
              st.long_text = text;
              st.long_caret = static_cast<int32_t>(st.long_text.size());
              ok = 1;
            }
          }
        }
        db.dbus_message_iter_append_basic(&it, kDbusTypeBoolean, &ok);
      } else if (iface == "org.freedesktop.DBus.Properties") {
        DBusMessageIterBuf rit{};
        const char* piface = nullptr;
        const char* pname = nullptr;
        if (db.dbus_message_iter_init(msg, &rit) &&
            db.dbus_message_iter_get_arg_type(&rit) == kDbusTypeString) {
          db.dbus_message_iter_get_basic(&rit, &piface);
          if (db.dbus_message_iter_next(&rit) &&
              db.dbus_message_iter_get_arg_type(&rit) == kDbusTypeString) {
            db.dbus_message_iter_get_basic(&rit, &pname);
          }
        }
        std::string pi = piface ? piface : "";
        std::string pn = pname ? pname : "";
        if (member == "Get") {
          rep = db.dbus_message_new_method_return(msg);
          DBusMessageIterBuf it{}, var{};
          db.dbus_message_iter_init_append(rep, &it);
          if (pi == "org.a11y.atspi.Accessible" && pn == "Name") {
            db.dbus_message_iter_open_container(&it, kDbusTypeVariant, "s", &var);
            const char* s = node.name.c_str();
            db.dbus_message_iter_append_basic(&var, kDbusTypeString, &s);
            db.dbus_message_iter_close_container(&it, &var);
          } else if (pi == "org.a11y.atspi.Accessible" && pn == "Description") {
            db.dbus_message_iter_open_container(&it, kDbusTypeVariant, "s", &var);
            const char* s = "";
            db.dbus_message_iter_append_basic(&var, kDbusTypeString, &s);
            db.dbus_message_iter_close_container(&it, &var);
          } else if (pi == "org.a11y.atspi.Text" && pn == "CaretOffset") {
            db.dbus_message_iter_open_container(&it, kDbusTypeVariant, "i", &var);
            int32_t c = 0;
            {
              std::lock_guard<std::mutex> lk(st.mu);
              c = (path == "/el/field") ? st.field_caret : st.long_caret;
            }
            db.dbus_message_iter_append_basic(&var, kDbusTypeInt32, &c);
            db.dbus_message_iter_close_container(&it, &var);
          } else if (pi == "org.a11y.atspi.Value") {
            double val = 0.0;
            if (pn == "MinimumValue") val = 0.0;
            else if (pn == "MaximumValue") val = 100.0;
            else if (pn == "CurrentValue") {
              std::lock_guard<std::mutex> lk(st.mu);
              val = st.scroll_value;
            }
            db.dbus_message_iter_open_container(&it, kDbusTypeVariant, "d", &var);
            db.dbus_message_iter_append_basic(&var, kDbusTypeDouble, &val);
            db.dbus_message_iter_close_container(&it, &var);
          } else {
            db.dbus_message_unref(rep);
            rep = db.dbus_message_new_error(msg, "org.freedesktop.DBus.Error.InvalidArgs",
                                            "Unknown property");
          }
        } else if (member == "Set" && pi == "org.a11y.atspi.Value" && pn == "CurrentValue") {
          double v = 0.0;
          if (db.dbus_message_iter_next(&rit) &&
              db.dbus_message_iter_get_arg_type(&rit) == kDbusTypeVariant) {
            DBusMessageIterBuf sub{};
            db.dbus_message_iter_recurse(&rit, &sub);
            if (db.dbus_message_iter_get_arg_type(&sub) == kDbusTypeDouble) {
              db.dbus_message_iter_get_basic(&sub, &v);
            }
          }
          {
            std::lock_guard<std::mutex> lk(st.mu);
            st.scroll_value = std::clamp(v, 0.0, 100.0);
          }
          rep = db.dbus_message_new_method_return(msg);
        }
      }

      if (!rep) {
        rep = db.dbus_message_new_error(msg, "org.freedesktop.DBus.Error.UnknownMethod",
                                        "Unhandled method");
      }
      db.dbus_connection_send(conn, rep, nullptr);
      db.dbus_connection_flush(conn);
      db.dbus_message_unref(rep);
      db.dbus_message_unref(msg);
    }
  }

  db.dbus_connection_close(conn);
  db.dbus_connection_unref(conn);
}

}  // namespace

int main(int argc, char** argv) {
  bool is_anchor = (argc > 1 && std::string(argv[1]) == "--anchor");
  bool is_detached = (argc > 1 && std::string(argv[1]) == "--detached");

  X11Lib x11;
  if (!x11.load()) {
    std::cerr << "Failed to load libX11.so.6\n";
    return 1;
  }
  XDisplay* dpy = x11.XOpenDisplay(nullptr);
  if (!dpy) {
    std::cerr << "Failed to open X11 display\n";
    return 1;
  }
  int screen = x11.XDefaultScreen(dpy);
  XWindow root = x11.XDefaultRootWindow(dpy);

  if (is_anchor || is_detached) {
    XWindow win = x11.XCreateSimpleWindow(dpy, root, 20, 20, 300, 200, 0, 0, 0xEEEEEEUL);
    set_window_props(x11, dpy, win, "Atlas conformance anchor",
                     is_detached ? "atlas-launched" : "atlas-anchor",
                     is_detached ? "AtlasLaunched" : "AtlasAnchor");
    x11.XSelectInput(dpy, win, kExposureMask | kFocusChangeMask);
    x11.XMapWindow(dpy, win);
    if (is_anchor) {
      x11.XRaiseWindow(dpy, win);
      x11.XSync(dpy, 0);
      x11.XSetInputFocus(dpy, win, kRevertToParent, 0);
      XAtom net_active = x11.XInternAtom(dpy, "_NET_ACTIVE_WINDOW", 0);
      x11.XChangeProperty(dpy, root, net_active, kXaWindow, 32, kPropModeReplace,
                          reinterpret_cast<const unsigned char*>(&win), 1);
    }
    draw_window(x11, dpy, screen, win, 0xEEEEEEUL, 300, 200);
    x11.XSync(dpy, 0);
    std::cout << "ready\n" << std::flush;

    int xfd = x11.XConnectionNumber(dpy);
    struct pollfd fds[2];
    fds[0] = {STDIN_FILENO, POLLIN, 0};
    fds[1] = {xfd, POLLIN, 0};
    while (true) {
      if (is_detached) {
        if (poll(&fds[1], 1, 100) < 0) break;
      } else {
        if (poll(fds, 2, 100) < 0) break;
        if (fds[0].revents & (POLLIN | POLLHUP | POLLERR)) {
          char buf[64];
          if (read(STDIN_FILENO, buf, sizeof(buf)) <= 0) break;
        }
      }
      while (x11.XPending(dpy) > 0) {
        XEvent ev{};
        x11.XNextEvent(dpy, &ev);
        if (ev.type == kExpose) draw_window(x11, dpy, screen, win, 0xEEEEEEUL, 300, 200);
      }
    }
    x11.XCloseDisplay(dpy);
    return 0;
  }

  FixtureState state;
  {
    std::ostringstream oss;
    for (int i = 0; i < 300; ++i) {
      if (i > 0) oss << '\n';
      oss << "Atlas conformance line " << i;
    }
    state.long_text = oss.str();
  }

  XWindow main_win = x11.XCreateSimpleWindow(dpy, root, 80, 60, 640, 480, 0, 0, 0xFFFFFFUL);
  state.main_win = main_win;
  set_window_props(x11, dpy, main_win, "Atlas conformance fixture", "atlas-app-fixture",
                   "AtlasAppFixture");
  x11.XSelectInput(dpy, main_win,
                   kExposureMask | kKeyPressMask | kButtonPressMask | kButtonReleaseMask |
                       kPointerMotionMask | kFocusChangeMask);
  x11.XMapWindow(dpy, main_win);
  x11.XMoveWindow(dpy, main_win, 80, 60);
  x11.XLowerWindow(dpy, main_win);
  x11.XSync(dpy, 0);
  draw_window(x11, dpy, screen, main_win, 0xFFFFFFUL, 640, 480);

  std::atomic<bool> stop{false};
  DbusLib db;
  std::thread dbus_thread;
  if (db.load()) {
    std::string a11y_addr = resolve_a11y_addr(db);
    if (!a11y_addr.empty()) {
      dbus_thread = std::thread([&]() { run_dbus_server(db, state, stop, a11y_addr); });
      // Brief pause so Socket.Embed completes before printing "ready".
      std::this_thread::sleep_for(std::chrono::milliseconds(150));
    }
  }

  std::cout << "ready\n" << std::flush;

  int xfd = x11.XConnectionNumber(dpy);
  std::string stdin_buf;
  while (!stop.load()) {
    struct pollfd fds[2];
    fds[0] = {STDIN_FILENO, POLLIN, 0};
    fds[1] = {xfd, POLLIN, 0};
    int rc = poll(fds, 2, 50);
    if (rc < 0) break;

    if (fds[0].revents & (POLLIN | POLLHUP | POLLERR)) {
      char buf[512];
      ssize_t n = read(STDIN_FILENO, buf, sizeof(buf));
      if (n <= 0) break;
      stdin_buf.append(buf, static_cast<size_t>(n));
      size_t nl = 0;
      while ((nl = stdin_buf.find('\n')) != std::string::npos) {
        std::string cmd = stdin_buf.substr(0, nl);
        stdin_buf.erase(0, nl + 1);
        if (!cmd.empty() && cmd.back() == '\r') cmd.pop_back();
        if (cmd == "stuck") {
          if (state.stuck_win == 0) {
            XWindow sw = x11.XCreateSimpleWindow(dpy, root, 120, 120, 320, 240, 0, 0, 0xDDEEFFUL);
            set_window_props(x11, dpy, sw, "Atlas stuck fixture", "atlas-app-fixture",
                             "AtlasAppFixture");
            x11.XSelectInput(dpy, sw, kExposureMask | kButtonPressMask | kFocusChangeMask);
            x11.XMapWindow(dpy, sw);
            x11.XMoveWindow(dpy, sw, 120, 120);
            x11.XLowerWindow(dpy, sw);
            x11.XSync(dpy, 0);
            draw_window(x11, dpy, screen, sw, 0xDDEEFFUL, 320, 240);
            std::lock_guard<std::mutex> lk(state.mu);
            state.stuck_win = sw;
            state.has_stuck_window = true;
          }
        } else if (cmd.rfind("stall ", 0) == 0) {
          int ms = std::atoi(cmd.c_str() + 6);
          std::lock_guard<std::mutex> lk(state.mu);
          state.stall_until = std::chrono::steady_clock::now() + std::chrono::milliseconds(ms);
        } else {
          std::lock_guard<std::mutex> lk(state.mu);
          state.current_label = cmd;
        }
        std::cout << "watch " << cmd << "\n" << std::flush;
      }
    }

    while (x11.XPending(dpy) > 0) {
      XEvent ev{};
      x11.XNextEvent(dpy, &ev);
      if (ev.type == kExpose) {
        if (ev.xany.window == state.main_win) {
          draw_window(x11, dpy, screen, state.main_win, 0xFFFFFFUL, 640, 480);
        } else if (ev.xany.window == state.stuck_win) {
          draw_window(x11, dpy, screen, state.stuck_win, 0xDDEEFFUL, 320, 240);
        }
      } else if (ev.type == kFocusIn) {
        std::lock_guard<std::mutex> lk(state.mu);
        std::cout << "activated " << state.current_label << "\n" << std::flush;
      } else if (ev.type == kButtonPress && ev.xany.window == state.main_win) {
        std::lock_guard<std::mutex> lk(state.mu);
        state.last_btn = static_cast<int>(ev.xbutton.button);
        state.last_btn_x = ev.xbutton.x;
        state.last_btn_y = ev.xbutton.y;
      } else if (ev.type == kKeyPress) {
        bool shift = (ev.xkey.state & 1u) != 0;
        XKeySym ks = x11.XKeycodeToKeysym(dpy, static_cast<unsigned char>(ev.xkey.keycode),
                                          shift ? 1 : 0);
        if (ks >= 0x20 && ks <= 0x7E) {
          std::lock_guard<std::mutex> lk(state.mu);
          state.field_text.push_back(static_cast<char>(ks));
          state.field_caret = static_cast<int32_t>(state.field_text.size());
        }
      }
    }
  }

  stop.store(true);
  if (dbus_thread.joinable()) dbus_thread.join();
  x11.XCloseDisplay(dpy);
  return 0;
}
