#include "x11_dyn.hpp"

#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <signal.h>
#include <unistd.h>

#include <algorithm>
#include <atomic>
#include <cctype>
#include <chrono>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <map>
#include <set>
#include <sstream>
#include <thread>

namespace atlas {
namespace {

using XID = unsigned long;
using XWindow = XID;
using XDrawable = XID;
using XPixmap = XID;
using XColormap = XID;
using XAtom = unsigned long;
using XTime = unsigned long;
using XKeySym = unsigned long;
using XKeyCode = unsigned char;
using XBool = int;
using XStatus = int;
using XDisplay = void;

constexpr int kIsViewable = 2;
constexpr int kZPixmap = 2;
constexpr unsigned long kAllPlanes = ~0UL;
constexpr XAtom kAnyPropertyType = 0;
constexpr XAtom kXaAtom = 4;
constexpr XAtom kXaCardinal = 6;
constexpr XAtom kXaString = 31;
constexpr XAtom kXaWindow = 33;

constexpr int kKeyPress = 2;
constexpr int kKeyRelease = 3;
constexpr int kButtonPress = 4;
constexpr int kButtonRelease = 5;
constexpr int kMotionNotify = 6;
constexpr int kClientMessage = 33;

constexpr long kSubstructureRedirectMask = 1L << 20;
constexpr long kSubstructureNotifyMask = 1L << 19;

constexpr long kKeyPressMask = 1L << 0;
constexpr long kKeyReleaseMask = 1L << 1;
constexpr long kButtonPressMask = 1L << 2;
constexpr long kButtonReleaseMask = 1L << 3;
constexpr long kPointerMotionMask = 1L << 6;
constexpr long kButton1MotionMask = 1L << 8;

constexpr int kCompositeRedirectAutomatic = 0;

// XGetImage on an XComposite pixmap has no Visual of its own. Its colour
// channels belong to the source window. Keep this prefix aligned with Xlib's Visual.
struct XVisual {
  void* ext_data;
  XID visualid;
  int c_class;
  unsigned long red_mask, green_mask, blue_mask;
};

struct XWindowAttributes {
  int x, y;
  int width, height;
  int border_width;
  int depth;
  XVisual* visual;
  XWindow root;
  int c_class;
  int bit_gravity;
  int win_gravity;
  int backing_store;
  unsigned long backing_planes;
  unsigned long backing_pixel;
  XBool save_under;
  XColormap colormap;
  XBool map_installed;
  int map_state;
  long all_event_masks;
  long your_event_mask;
  long do_not_propagate_mask;
  XBool override_redirect;
  void* screen;
};

struct XImage {
  int width, height;
  int xoffset;
  int format;
  char* data;
  int byte_order;
  int bitmap_unit;
  int bitmap_bit_order;
  int bitmap_pad;
  int depth;
  int bytes_per_line;
  int bits_per_pixel;
  unsigned long red_mask;
  unsigned long green_mask;
  unsigned long blue_mask;
  char* obdata;
  struct Funcs {
    XImage* (*create_image)(XDisplay*, void*, unsigned int, int, int, char*, unsigned int,
                            unsigned int, int, int);
    int (*destroy_image)(XImage*);
    unsigned long (*get_pixel)(XImage*, int, int);
    int (*put_pixel)(XImage*, int, int, unsigned long);
    XImage* (*sub_image)(XImage*, int, int, unsigned int, unsigned int);
    int (*add_pixel)(XImage*, long);
  } f;
};

struct XKeyEvent {
  int type;
  unsigned long serial;
  XBool send_event;
  XDisplay* display;
  XWindow window;
  XWindow root;
  XWindow subwindow;
  XTime time;
  int x, y;
  int x_root, y_root;
  unsigned int state;
  unsigned int keycode;
  XBool same_screen;
};

struct XButtonEvent {
  int type;
  unsigned long serial;
  XBool send_event;
  XDisplay* display;
  XWindow window;
  XWindow root;
  XWindow subwindow;
  XTime time;
  int x, y;
  int x_root, y_root;
  unsigned int state;
  unsigned int button;
  XBool same_screen;
};

struct XMotionEvent {
  int type;
  unsigned long serial;
  XBool send_event;
  XDisplay* display;
  XWindow window;
  XWindow root;
  XWindow subwindow;
  XTime time;
  int x, y;
  int x_root, y_root;
  unsigned int state;
  char is_hint;
  XBool same_screen;
};

struct XErrorEvent {
  int type;
  XDisplay* display;
  XID resourceid;
  unsigned long serial;
  unsigned char error_code;
  unsigned char request_code;
  unsigned char minor_code;
};

struct XClientMessageEvent {
  int type;
  unsigned long serial;
  XBool send_event;
  XDisplay* display;
  XWindow window;
  XAtom message_type;
  int format;
  union {
    char b[20];
    short s[10];
    long l[5];
  } data;
};

union XEvent {
  int type;
  XKeyEvent xkey;
  XButtonEvent xbutton;
  XMotionEvent xmotion;
  XClientMessageEvent xclient;
  long pad[24];
};

std::atomic<int> g_x11_error_code{0};

int x11_error_handler(XDisplay*, XErrorEvent* ev) {
  if (ev) g_x11_error_code.store(ev->error_code, std::memory_order_relaxed);
  return 0;
}

std::string to_lower(std::string s) {
  std::transform(s.begin(), s.end(), s.begin(),
                 [](unsigned char c) { return static_cast<char>(std::tolower(c)); });
  return s;
}

std::string trim(const std::string& s) {
  size_t b = 0;
  while (b < s.size() && std::isspace(static_cast<unsigned char>(s[b]))) ++b;
  size_t e = s.size();
  while (e > b && std::isspace(static_cast<unsigned char>(s[e - 1]))) --e;
  return s.substr(b, e - b);
}

std::string proc_exe_basename(int pid) {
  char buf[4096];
  std::string link = "/proc/" + std::to_string(pid) + "/exe";
  ssize_t n = readlink(link.c_str(), buf, sizeof(buf) - 1);
  if (n > 0) {
    buf[n] = '\0';
    std::string path(buf);
    size_t slash = path.rfind('/');
    return slash == std::string::npos ? path : path.substr(slash + 1);
  }
  std::ifstream comm("/proc/" + std::to_string(pid) + "/comm");
  std::string line;
  if (std::getline(comm, line)) return trim(line);
  return "";
}

uint8_t extract_channel(unsigned long pixel, unsigned long mask) {
  if (mask == 0) return 0;
  int shift = 0;
  unsigned long m = mask;
  while ((m & 1UL) == 0) {
    m >>= 1;
    ++shift;
  }
  unsigned long val = (pixel & mask) >> shift;
  if (m == 255UL) return static_cast<uint8_t>(val);
  return static_cast<uint8_t>((val * 255UL + m / 2) / m);
}

std::vector<std::string> split_exec_args(const std::string& exec_cmd) {
  std::vector<std::string> args;
  std::string cur;
  bool in_single = false;
  bool in_double = false;
  for (size_t i = 0; i < exec_cmd.size(); ++i) {
    char c = exec_cmd[i];
    if (c == '\\' && !in_single && i + 1 < exec_cmd.size()) {
      cur.push_back(exec_cmd[++i]);
    } else if (c == '\'' && !in_double) {
      in_single = !in_single;
    } else if (c == '"' && !in_single) {
      in_double = !in_double;
    } else if (std::isspace(static_cast<unsigned char>(c)) && !in_single && !in_double) {
      if (!cur.empty()) {
        args.push_back(cur);
        cur.clear();
      }
    } else {
      cur.push_back(c);
    }
  }
  if (!cur.empty()) args.push_back(cur);

  // Strip desktop entry field codes (%f, %F, %u, %U, %i, %c, %k, etc.).
  std::vector<std::string> filtered;
  for (const auto& a : args) {
    if (a.size() == 2 && a[0] == '%') continue;
    filtered.push_back(a);
  }
  return filtered;
}

}  // namespace

struct X11Client::Impl {
  void* lib_x11 = nullptr;
  void* lib_xtst = nullptr;
  void* lib_xcomp = nullptr;
  XDisplay* dpy = nullptr;
  XWindow root = 0;

  // X11 symbols
  XStatus (*XInitThreads)() = nullptr;
  XDisplay* (*XOpenDisplay)(const char*) = nullptr;
  int (*XCloseDisplay)(XDisplay*) = nullptr;
  XWindow (*XDefaultRootWindow)(XDisplay*) = nullptr;
  XAtom (*XInternAtom)(XDisplay*, const char*, XBool) = nullptr;
  int (*XGetWindowProperty)(XDisplay*, XWindow, XAtom, long, long, XBool, XAtom, XAtom*, int*,
                            unsigned long*, unsigned long*, unsigned char**) = nullptr;
  int (*XFree)(void*) = nullptr;
  XStatus (*XGetWindowAttributes)(XDisplay*, XWindow, XWindowAttributes*) = nullptr;
  XBool (*XTranslateCoordinates)(XDisplay*, XWindow, XWindow, int, int, int*, int*, XWindow*) =
      nullptr;
  XStatus (*XQueryTree)(XDisplay*, XWindow, XWindow*, XWindow*, XWindow**, unsigned int*) =
      nullptr;
  int (*XGetInputFocus)(XDisplay*, XWindow*, int*) = nullptr;
  XImage* (*XGetImage)(XDisplay*, XDrawable, int, int, unsigned int, unsigned int, unsigned long,
                       int) = nullptr;
  int (*XFreePixmap)(XDisplay*, XPixmap) = nullptr;
  XStatus (*XSendEvent)(XDisplay*, XWindow, XBool, long, XEvent*) = nullptr;
  int (*XFlush)(XDisplay*) = nullptr;
  int (*XSync)(XDisplay*, XBool) = nullptr;
  XKeyCode (*XKeysymToKeycode)(XDisplay*, XKeySym) = nullptr;
  void* (*XSetErrorHandler)(int (*)(XDisplay*, XErrorEvent*)) = nullptr;

  // XComposite symbols (optional)
  XBool (*XCompositeQueryExtension)(XDisplay*, int*, int*) = nullptr;
  void (*XCompositeRedirectWindow)(XDisplay*, XWindow, int) = nullptr;
  XPixmap (*XCompositeNameWindowPixmap)(XDisplay*, XWindow) = nullptr;
  bool has_composite = false;

  // XTest symbols (optional)
  XBool (*XTestQueryExtension)(XDisplay*, int*, int*, int*, int*) = nullptr;
  int (*XTestFakeKeyEvent)(XDisplay*, unsigned int, XBool, unsigned long) = nullptr;
  int (*XTestFakeButtonEvent)(XDisplay*, unsigned int, XBool, unsigned long) = nullptr;
  int (*XTestFakeMotionEvent)(XDisplay*, int, int, int, unsigned long) = nullptr;
  bool has_xtest = false;

  // Cached atoms
  XAtom net_client_list = 0;
  XAtom net_client_list_stacking = 0;
  XAtom net_active_window = 0;
  XAtom net_wm_pid = 0;
  XAtom net_wm_name = 0;
  XAtom net_wm_state = 0;
  XAtom net_wm_state_hidden = 0;
  XAtom net_wm_window_type = 0;
  XAtom net_wm_window_type_dialog = 0;
  XAtom net_wm_window_type_desktop = 0;
  XAtom net_wm_window_type_dock = 0;
  XAtom net_wm_desktop = 0;
  XAtom net_current_desktop = 0;
  XAtom utf8_string = 0;
  XAtom wm_name = 0;
  XAtom wm_class = 0;
  XAtom wm_state = 0;
  XAtom at_spi_bus = 0;

  // Helpers that require mu_ held and dpy != nullptr
  std::optional<std::vector<uint8_t>> get_prop(XWindow win, XAtom prop, XAtom req_type,
                                               int& out_format, unsigned long& out_nitems,
                                               XAtom& out_type) {
    unsigned char* data = nullptr;
    unsigned long bytes_after = 0;
    out_format = 0;
    out_nitems = 0;
    out_type = 0;
    g_x11_error_code.store(0, std::memory_order_relaxed);
    int rc = XGetWindowProperty(dpy, win, prop, 0, 65536, 0, req_type, &out_type, &out_format,
                                &out_nitems, &bytes_after, &data);
    if (rc != 0 || !data || out_type == 0) {
      if (data) XFree(data);
      return std::nullopt;
    }
    size_t elem_size = (out_format == 32) ? sizeof(long) : (out_format == 16 ? 2 : 1);
    size_t total = out_nitems * elem_size;
    std::vector<uint8_t> copy(data, data + total);
    XFree(data);
    return copy;
  }

  std::optional<long> get_cardinal(XWindow win, XAtom prop) {
    int fmt = 0;
    unsigned long n = 0;
    XAtom type = 0;
    auto bytes = get_prop(win, prop, kXaCardinal, fmt, n, type);
    if (!bytes || fmt != 32 || n < 1 || bytes->size() < sizeof(long)) return std::nullopt;
    long v = 0;
    std::memcpy(&v, bytes->data(), sizeof(long));
    return v;
  }

  std::vector<XAtom> get_atoms(XWindow win, XAtom prop) {
    std::vector<XAtom> res;
    int fmt = 0;
    unsigned long n = 0;
    XAtom type = 0;
    auto bytes = get_prop(win, prop, kXaAtom, fmt, n, type);
    if (!bytes || fmt != 32 || n == 0) return res;
    res.resize(n);
    std::memcpy(res.data(), bytes->data(), n * sizeof(long));
    return res;
  }

  std::vector<XWindow> get_window_list(XWindow win, XAtom prop) {
    std::vector<XWindow> res;
    int fmt = 0;
    unsigned long n = 0;
    XAtom type = 0;
    auto bytes = get_prop(win, prop, kXaWindow, fmt, n, type);
    if (!bytes || fmt != 32 || n == 0) return res;
    res.resize(n);
    std::memcpy(res.data(), bytes->data(), n * sizeof(long));
    return res;
  }

  std::string get_string_prop(XWindow win, XAtom prop) {
    int fmt = 0;
    unsigned long n = 0;
    XAtom type = 0;
    auto bytes = get_prop(win, prop, kAnyPropertyType, fmt, n, type);
    if (!bytes || fmt != 8 || n == 0) return "";
    size_t len = bytes->size();
    while (len > 0 && (*bytes)[len - 1] == '\0') --len;
    return std::string(reinterpret_cast<const char*>(bytes->data()), len);
  }

  std::pair<std::string, std::string> get_wm_class(XWindow win) {
    int fmt = 0;
    unsigned long n = 0;
    XAtom type = 0;
    auto bytes = get_prop(win, wm_class, kXaString, fmt, n, type);
    if (!bytes || fmt != 8 || bytes->empty()) return {"", ""};
    const char* p = reinterpret_cast<const char*>(bytes->data());
    size_t len = bytes->size();
    size_t z1 = 0;
    while (z1 < len && p[z1] != '\0') ++z1;
    std::string inst(p, z1);
    std::string cls;
    if (z1 + 1 < len) {
      size_t start = z1 + 1;
      size_t z2 = start;
      while (z2 < len && p[z2] != '\0') ++z2;
      cls.assign(p + start, z2 - start);
    }
    return {inst, cls};
  }

  XWindow find_client_in_subtree(XWindow win, int depth) {
    if (depth > 3) return 0;
    if (get_cardinal(win, net_wm_pid).has_value()) return win;
    auto cls = get_wm_class(win);
    if (!cls.first.empty() || !cls.second.empty()) return win;
    XWindow r = 0, parent = 0;
    XWindow* children = nullptr;
    unsigned int nchildren = 0;
    if (!XQueryTree(dpy, win, &r, &parent, &children, &nchildren) || !children) return 0;
    XWindow found = 0;
    for (unsigned int i = 0; i < nchildren && !found; ++i) {
      found = find_client_in_subtree(children[i], depth + 1);
    }
    XFree(children);
    return found;
  }

  std::vector<XWindow> enumerate_top_windows() {
    auto wins = get_window_list(root, net_client_list);
    if (!wins.empty()) return wins;
    // Fallback for bare Xvfb / non-EWMH environments: inspect root's children.
    XWindow r = 0, parent = 0;
    XWindow* children = nullptr;
    unsigned int nchildren = 0;
    if (!XQueryTree(dpy, root, &r, &parent, &children, &nchildren) || !children) return {};
    std::set<XWindow> seen;
    for (unsigned int i = 0; i < nchildren; ++i) {
      XWindowAttributes attr{};
      g_x11_error_code.store(0, std::memory_order_relaxed);
      if (!XGetWindowAttributes(dpy, children[i], &attr) || attr.override_redirect) continue;
      if (attr.map_state != kIsViewable && !get_cardinal(children[i], wm_state).has_value() &&
          !get_cardinal(children[i], net_wm_pid).has_value()) {
        continue;
      }
      XWindow client = find_client_in_subtree(children[i], 0);
      if (client != 0 && seen.insert(client).second) {
        wins.push_back(client);
      }
    }
    XFree(children);
    return wins;
  }

  XWindow active_window() {
    auto list = get_window_list(root, net_active_window);
    if (!list.empty() && list[0] != 0) return list[0];
    XWindow focus = 0;
    int revert = 0;
    if (XGetInputFocus(dpy, &focus, &revert) && focus > 1 && focus != root) {
      // Walk up until we find a window with _NET_WM_PID or WM_CLASS.
      XWindow cur = focus;
      for (int hop = 0; hop < 8 && cur && cur != root; ++hop) {
        if (get_cardinal(cur, net_wm_pid).has_value()) return cur;
        auto cls = get_wm_class(cur);
        if (!cls.first.empty() || !cls.second.empty()) return cur;
        XWindow r = 0, parent = 0;
        XWindow* children = nullptr;
        unsigned int n = 0;
        if (!XQueryTree(dpy, cur, &r, &parent, &children, &n)) break;
        if (children) XFree(children);
        cur = parent;
      }
      return focus;
    }
    return 0;
  }

  XWindow deepest_child_at(XWindow win, int lx, int ly, int& out_lx, int& out_ly) {
    XWindow cur = win;
    out_lx = lx;
    out_ly = ly;
    for (int depth = 0; depth < 16; ++depth) {
      int dx = 0, dy = 0;
      XWindow child = 0;
      if (!XTranslateCoordinates(dpy, cur, cur, out_lx, out_ly, &dx, &dy, &child) || child == 0) {
        break;
      }
      if (!XTranslateCoordinates(dpy, cur, child, out_lx, out_ly, &dx, &dy, &child)) break;
      // Translate into child's own origin:
      XWindow next_child = 0;
      int nx = 0, ny = 0;
      if (!XTranslateCoordinates(dpy, cur, cur, out_lx, out_ly, &nx, &ny, &next_child) ||
          next_child == 0) {
        break;
      }
      XWindow dummy = 0;
      if (!XTranslateCoordinates(dpy, cur, next_child, out_lx, out_ly, &nx, &ny, &dummy)) break;
      cur = next_child;
      out_lx = nx;
      out_ly = ny;
    }
    return cur;
  }
};

X11Client::X11Client() : impl_(new Impl()) {}

X11Client::~X11Client() {
  std::lock_guard<std::mutex> lk(mu_);
  close_locked();
  delete impl_;
}

void X11Client::close_locked() {
  if (impl_->dpy && impl_->XCloseDisplay) {
    impl_->XCloseDisplay(impl_->dpy);
  }
  impl_->dpy = nullptr;
  impl_->root = 0;
}

bool X11Client::load_libs_locked() {
  if (impl_->lib_x11) return true;
  impl_->lib_x11 = dlopen("libX11.so.6", RTLD_LAZY | RTLD_LOCAL);
  if (!impl_->lib_x11) return false;

  auto sym = [this](void* lib, const char* name) -> void* { return dlsym(lib, name); };
  impl_->XInitThreads = reinterpret_cast<decltype(impl_->XInitThreads)>(sym(impl_->lib_x11, "XInitThreads"));
  impl_->XOpenDisplay = reinterpret_cast<decltype(impl_->XOpenDisplay)>(sym(impl_->lib_x11, "XOpenDisplay"));
  impl_->XCloseDisplay = reinterpret_cast<decltype(impl_->XCloseDisplay)>(sym(impl_->lib_x11, "XCloseDisplay"));
  impl_->XDefaultRootWindow = reinterpret_cast<decltype(impl_->XDefaultRootWindow)>(sym(impl_->lib_x11, "XDefaultRootWindow"));
  impl_->XInternAtom = reinterpret_cast<decltype(impl_->XInternAtom)>(sym(impl_->lib_x11, "XInternAtom"));
  impl_->XGetWindowProperty = reinterpret_cast<decltype(impl_->XGetWindowProperty)>(sym(impl_->lib_x11, "XGetWindowProperty"));
  impl_->XFree = reinterpret_cast<decltype(impl_->XFree)>(sym(impl_->lib_x11, "XFree"));
  impl_->XGetWindowAttributes = reinterpret_cast<decltype(impl_->XGetWindowAttributes)>(sym(impl_->lib_x11, "XGetWindowAttributes"));
  impl_->XTranslateCoordinates = reinterpret_cast<decltype(impl_->XTranslateCoordinates)>(sym(impl_->lib_x11, "XTranslateCoordinates"));
  impl_->XQueryTree = reinterpret_cast<decltype(impl_->XQueryTree)>(sym(impl_->lib_x11, "XQueryTree"));
  impl_->XGetInputFocus = reinterpret_cast<decltype(impl_->XGetInputFocus)>(sym(impl_->lib_x11, "XGetInputFocus"));
  impl_->XGetImage = reinterpret_cast<decltype(impl_->XGetImage)>(sym(impl_->lib_x11, "XGetImage"));
  impl_->XFreePixmap = reinterpret_cast<decltype(impl_->XFreePixmap)>(sym(impl_->lib_x11, "XFreePixmap"));
  impl_->XSendEvent = reinterpret_cast<decltype(impl_->XSendEvent)>(sym(impl_->lib_x11, "XSendEvent"));
  impl_->XFlush = reinterpret_cast<decltype(impl_->XFlush)>(sym(impl_->lib_x11, "XFlush"));
  impl_->XSync = reinterpret_cast<decltype(impl_->XSync)>(sym(impl_->lib_x11, "XSync"));
  impl_->XKeysymToKeycode = reinterpret_cast<decltype(impl_->XKeysymToKeycode)>(sym(impl_->lib_x11, "XKeysymToKeycode"));
  impl_->XSetErrorHandler = reinterpret_cast<decltype(impl_->XSetErrorHandler)>(sym(impl_->lib_x11, "XSetErrorHandler"));

  if (!impl_->XOpenDisplay || !impl_->XCloseDisplay || !impl_->XDefaultRootWindow ||
      !impl_->XInternAtom || !impl_->XGetWindowProperty || !impl_->XFree ||
      !impl_->XGetWindowAttributes || !impl_->XTranslateCoordinates || !impl_->XQueryTree ||
      !impl_->XGetInputFocus || !impl_->XGetImage || !impl_->XSendEvent || !impl_->XFlush ||
      !impl_->XSync || !impl_->XKeysymToKeycode || !impl_->XSetErrorHandler) {
    return false;
  }
  if (impl_->XInitThreads) impl_->XInitThreads();

  // Optional XComposite
  impl_->lib_xcomp = dlopen("libXcomposite.so.1", RTLD_LAZY | RTLD_LOCAL);
  if (impl_->lib_xcomp) {
    impl_->XCompositeQueryExtension =
        reinterpret_cast<decltype(impl_->XCompositeQueryExtension)>(
            sym(impl_->lib_xcomp, "XCompositeQueryExtension"));
    impl_->XCompositeRedirectWindow =
        reinterpret_cast<decltype(impl_->XCompositeRedirectWindow)>(
            sym(impl_->lib_xcomp, "XCompositeRedirectWindow"));
    impl_->XCompositeNameWindowPixmap =
        reinterpret_cast<decltype(impl_->XCompositeNameWindowPixmap)>(
            sym(impl_->lib_xcomp, "XCompositeNameWindowPixmap"));
  }

  // Optional XTest
  impl_->lib_xtst = dlopen("libXtst.so.6", RTLD_LAZY | RTLD_LOCAL);
  if (impl_->lib_xtst) {
    impl_->XTestQueryExtension = reinterpret_cast<decltype(impl_->XTestQueryExtension)>(
        sym(impl_->lib_xtst, "XTestQueryExtension"));
    impl_->XTestFakeKeyEvent = reinterpret_cast<decltype(impl_->XTestFakeKeyEvent)>(
        sym(impl_->lib_xtst, "XTestFakeKeyEvent"));
    impl_->XTestFakeButtonEvent = reinterpret_cast<decltype(impl_->XTestFakeButtonEvent)>(
        sym(impl_->lib_xtst, "XTestFakeButtonEvent"));
    impl_->XTestFakeMotionEvent = reinterpret_cast<decltype(impl_->XTestFakeMotionEvent)>(
        sym(impl_->lib_xtst, "XTestFakeMotionEvent"));
  }
  return true;
}

std::string X11Client::connect_locked() {
  if (impl_->dpy) return "";

  const char* display_env = std::getenv("DISPLAY");
  const char* wayland_env = std::getenv("WAYLAND_DISPLAY");
  bool has_display = display_env && display_env[0] != '\0';
  bool has_wayland = wayland_env && wayland_env[0] != '\0';

  if (!has_display) {
    return has_wayland ? "wayland_unsupported" : "display_unavailable";
  }

  if (!load_libs_locked()) {
    return "display_unavailable";
  }

  impl_->dpy = impl_->XOpenDisplay(nullptr);
  if (!impl_->dpy) {
    return "display_unavailable";
  }
  impl_->XSetErrorHandler(x11_error_handler);
  impl_->root = impl_->XDefaultRootWindow(impl_->dpy);

  auto atom = [this](const char* name) { return impl_->XInternAtom(impl_->dpy, name, 0); };
  impl_->net_client_list = atom("_NET_CLIENT_LIST");
  impl_->net_client_list_stacking = atom("_NET_CLIENT_LIST_STACKING");
  impl_->net_active_window = atom("_NET_ACTIVE_WINDOW");
  impl_->net_wm_pid = atom("_NET_WM_PID");
  impl_->net_wm_name = atom("_NET_WM_NAME");
  impl_->net_wm_state = atom("_NET_WM_STATE");
  impl_->net_wm_state_hidden = atom("_NET_WM_STATE_HIDDEN");
  impl_->net_wm_window_type = atom("_NET_WM_WINDOW_TYPE");
  impl_->net_wm_window_type_dialog = atom("_NET_WM_WINDOW_TYPE_DIALOG");
  impl_->net_wm_window_type_desktop = atom("_NET_WM_WINDOW_TYPE_DESKTOP");
  impl_->net_wm_window_type_dock = atom("_NET_WM_WINDOW_TYPE_DOCK");
  impl_->net_wm_desktop = atom("_NET_WM_DESKTOP");
  impl_->net_current_desktop = atom("_NET_CURRENT_DESKTOP");
  impl_->utf8_string = atom("UTF8_STRING");
  impl_->wm_name = atom("WM_NAME");
  impl_->wm_class = atom("WM_CLASS");
  impl_->wm_state = atom("WM_STATE");
  impl_->at_spi_bus = atom("AT_SPI_BUS");

  int ev_base = 0, err_base = 0;
  impl_->has_composite = impl_->XCompositeQueryExtension && impl_->XCompositeRedirectWindow &&
                         impl_->XCompositeNameWindowPixmap &&
                         impl_->XCompositeQueryExtension(impl_->dpy, &ev_base, &err_base);
  int maj = 0, min = 0;
  impl_->has_xtest = impl_->XTestQueryExtension && impl_->XTestFakeKeyEvent &&
                     impl_->XTestFakeButtonEvent && impl_->XTestFakeMotionEvent &&
                     impl_->XTestQueryExtension(impl_->dpy, &ev_base, &err_base, &maj, &min);
  return "";
}

std::string X11Client::ensure_connected() {
  std::lock_guard<std::mutex> lk(mu_);
  return connect_locked();
}

bool X11Client::is_available() {
  return ensure_connected().empty();
}

std::string X11Client::read_atspi_bus_property() {
  std::lock_guard<std::mutex> lk(mu_);
  if (!connect_locked().empty()) return "";
  return impl_->get_string_prop(impl_->root, impl_->at_spi_bus);
}

bool X11Client::pid_is_running(int pid) {
  if (pid <= 0) return false;
  if (kill(pid, 0) == 0) return true;
  return errno == EPERM;
}

bool X11Client::matches_bundle_id(const X11AppInfo& app, const std::string& expected) {
  std::string exp = to_lower(expected);
  if (exp.size() > 8 && exp.substr(exp.size() - 8) == ".desktop") {
    exp.resize(exp.size() - 8);
  }
  auto eq = [&](const std::string& v) { return !v.empty() && to_lower(v) == exp; };
  return eq(app.bundle_id) || eq(app.wm_class_name) || eq(app.wm_class_instance) ||
         eq(app.exe_name);
}

std::vector<DesktopEntry> X11Client::scan_desktop_entries() {
  std::vector<std::string> dirs;
  if (const char* home = std::getenv("HOME"); home && home[0]) {
    dirs.push_back(std::string(home) + "/.local/share/applications");
  }
  const char* xdg = std::getenv("XDG_DATA_DIRS");
  std::string xdg_str = (xdg && xdg[0]) ? xdg : "/usr/local/share:/usr/share";
  std::stringstream ss(xdg_str);
  std::string item;
  while (std::getline(ss, item, ':')) {
    if (!item.empty()) dirs.push_back(item + "/applications");
  }

  std::vector<DesktopEntry> entries;
  std::set<std::string> seen_ids;
  std::error_code ec;
  for (const auto& dir : dirs) {
    if (!std::filesystem::is_directory(dir, ec)) continue;
    for (const auto& de : std::filesystem::directory_iterator(dir, ec)) {
      if (!de.is_regular_file(ec)) continue;
      auto path = de.path();
      if (path.extension() != ".desktop") continue;
      std::string id = path.stem().string();
      if (!seen_ids.insert(id).second) continue;

      std::ifstream f(path);
      if (!f) continue;
      DesktopEntry entry;
      entry.id = id;
      bool in_main = false;
      bool is_app = false;
      bool hidden = false;
      std::string line;
      while (std::getline(f, line)) {
        line = trim(line);
        if (line.empty() || line[0] == '#') continue;
        if (line.front() == '[' && line.back() == ']') {
          in_main = (line == "[Desktop Entry]");
          continue;
        }
        if (!in_main) continue;
        size_t eq = line.find('=');
        if (eq == std::string::npos) continue;
        std::string k = line.substr(0, eq);
        std::string v = line.substr(eq + 1);
        if (k == "Type") is_app = (v == "Application");
        else if (k == "Name" && entry.name.empty()) entry.name = v;
        else if (k == "Exec" && entry.exec_cmd.empty()) entry.exec_cmd = v;
        else if (k == "StartupWMClass") entry.startup_wm_class = v;
        else if (k == "Hidden") hidden = (v == "true");
        else if (k == "NoDisplay") entry.no_display = (v == "true");
      }
      if (is_app && !hidden && !entry.exec_cmd.empty()) {
        entries.push_back(std::move(entry));
      }
    }
  }
  return entries;
}

std::vector<X11AppInfo> X11Client::list_apps() {
  std::vector<DesktopEntry> desktop_entries = scan_desktop_entries();

  std::lock_guard<std::mutex> lk(mu_);
  if (!connect_locked().empty()) return {};

  XWindow active_win = impl_->active_window();
  auto current_desktop = impl_->get_cardinal(impl_->root, impl_->net_current_desktop);
  auto top_wins = impl_->enumerate_top_windows();

  std::map<int, X11AppInfo> by_pid;
  for (XWindow w : top_wins) {
    auto pid_opt = impl_->get_cardinal(w, impl_->net_wm_pid);
    if (!pid_opt || *pid_opt <= 0) continue;
    int pid = static_cast<int>(*pid_opt);
    if (!pid_is_running(pid)) continue;

    // Skip desktop/dock windows.
    auto wtypes = impl_->get_atoms(w, impl_->net_wm_window_type);
    bool skip_type = false;
    bool is_dialog = false;
    for (XAtom t : wtypes) {
      if (t == impl_->net_wm_window_type_desktop || t == impl_->net_wm_window_type_dock) {
        skip_type = true;
      }
      if (t == impl_->net_wm_window_type_dialog) is_dialog = true;
    }
    if (skip_type) continue;

    XWindowAttributes attr{};
    g_x11_error_code.store(0, std::memory_order_relaxed);
    if (!impl_->XGetWindowAttributes(impl_->dpy, w, &attr) || g_x11_error_code.load() != 0) {
      continue;
    }
    if (attr.width <= 0 || attr.height <= 0) continue;

    int gx = 0, gy = 0;
    XWindow child = 0;
    impl_->XTranslateCoordinates(impl_->dpy, w, impl_->root, 0, 0, &gx, &gy, &child);

    bool hidden = (attr.map_state != kIsViewable);
    auto states = impl_->get_atoms(w, impl_->net_wm_state);
    for (XAtom st : states) {
      if (st == impl_->net_wm_state_hidden) hidden = true;
    }
    if (current_desktop.has_value()) {
      auto win_desk = impl_->get_cardinal(w, impl_->net_wm_desktop);
      if (win_desk.has_value() && *win_desk != *current_desktop &&
          static_cast<uint32_t>(*win_desk) != 0xFFFFFFFFu) {
        hidden = true;
      }
    }

    auto [wm_inst, wm_cls] = impl_->get_wm_class(w);
    std::string title = impl_->get_string_prop(w, impl_->net_wm_name);
    if (title.empty()) title = impl_->get_string_prop(w, impl_->wm_name);

    X11WindowInfo wi;
    wi.id = static_cast<uint64_t>(w);
    wi.pid = pid;
    wi.title = title;
    wi.wm_class_instance = wm_inst;
    wi.wm_class_name = wm_cls;
    wi.subrole = is_dialog ? "dialog" : "standard";
    wi.bounds = {gx, gy, attr.width, attr.height};
    wi.hidden = hidden;
    wi.active = (w == active_win);

    auto& app = by_pid[pid];
    if (app.pid == 0) {
      app.pid = pid;
      app.wm_class_instance = wm_inst;
      app.wm_class_name = wm_cls;
      app.exe_name = proc_exe_basename(pid);
      app.hidden = true;
    }
    if (app.wm_class_name.empty() && !wm_cls.empty()) app.wm_class_name = wm_cls;
    if (app.wm_class_instance.empty() && !wm_inst.empty()) app.wm_class_instance = wm_inst;
    if (!wi.hidden) app.hidden = false;
    if (wi.active) app.active = true;
    app.windows.push_back(std::move(wi));
  }

  std::vector<X11AppInfo> apps;
  for (auto& [pid, app] : by_pid) {
    // Match against desktop entries to get canonical bundle_id and display name.
    const DesktopEntry* matched = nullptr;
    std::string l_cls = to_lower(app.wm_class_name);
    std::string l_inst = to_lower(app.wm_class_instance);
    std::string l_exe = to_lower(app.exe_name);
    for (const auto& de : desktop_entries) {
      std::string l_swm = to_lower(de.startup_wm_class);
      std::string l_id = to_lower(de.id);
      if ((!l_swm.empty() && (l_swm == l_cls || l_swm == l_inst)) ||
          (!l_cls.empty() && l_id == l_cls) || (!l_inst.empty() && l_id == l_inst) ||
          (!l_exe.empty() && l_id == l_exe)) {
        matched = &de;
        break;
      }
    }
    if (matched) {
      app.bundle_id = matched->id;
      app.name = !matched->name.empty() ? matched->name
                 : !app.wm_class_name.empty() ? app.wm_class_name
                                              : matched->id;
    } else {
      app.bundle_id = !app.wm_class_name.empty()       ? app.wm_class_name
                      : !app.wm_class_instance.empty() ? app.wm_class_instance
                                                       : app.exe_name;
      app.name = !app.wm_class_name.empty()       ? app.wm_class_name
                 : !app.wm_class_instance.empty() ? app.wm_class_instance
                 : !app.exe_name.empty()          ? app.exe_name
                                                  : ("PID " + std::to_string(pid));
    }
    // Sort active window first, then standard before dialog.
    std::stable_sort(app.windows.begin(), app.windows.end(),
                     [](const X11WindowInfo& a, const X11WindowInfo& b) {
                       if (a.active != b.active) return a.active > b.active;
                       if (a.subrole != b.subrole) return a.subrole == "standard";
                       return false;
                     });
    apps.push_back(std::move(app));
  }
  return apps;
}

std::vector<X11StackWindow> X11Client::on_screen_windows_front_to_back() {
  std::lock_guard<std::mutex> lk(mu_);
  if (!connect_locked().empty()) return {};

  auto current_desktop = impl_->get_cardinal(impl_->root, impl_->net_current_desktop);
  // _NET_CLIENT_LIST_STACKING and XQueryTree both return windows bottom-to-top.
  auto stacking = impl_->get_window_list(impl_->root, impl_->net_client_list_stacking);
  if (stacking.empty()) {
    XWindow r = 0, parent = 0;
    XWindow* children = nullptr;
    unsigned int nchildren = 0;
    if (impl_->XQueryTree(impl_->dpy, impl_->root, &r, &parent, &children, &nchildren) &&
        children) {
      for (unsigned int i = 0; i < nchildren; ++i) {
        XWindow client = impl_->find_client_in_subtree(children[i], 0);
        if (client != 0) stacking.push_back(client);
      }
      impl_->XFree(children);
    }
  }

  std::vector<X11StackWindow> front_to_back;
  for (auto it = stacking.rbegin(); it != stacking.rend(); ++it) {
    XWindow w = *it;
    auto pid_opt = impl_->get_cardinal(w, impl_->net_wm_pid);
    if (!pid_opt || *pid_opt <= 0) continue;
    int pid = static_cast<int>(*pid_opt);
    if (!pid_is_running(pid)) continue;

    auto wtypes = impl_->get_atoms(w, impl_->net_wm_window_type);
    bool skip_type = false;
    for (XAtom t : wtypes) {
      if (t == impl_->net_wm_window_type_desktop || t == impl_->net_wm_window_type_dock) {
        skip_type = true;
      }
    }
    if (skip_type) continue;

    XWindowAttributes attr{};
    g_x11_error_code.store(0, std::memory_order_relaxed);
    if (!impl_->XGetWindowAttributes(impl_->dpy, w, &attr) || g_x11_error_code.load() != 0) {
      continue;
    }
    if (attr.map_state != kIsViewable || attr.width <= 0 || attr.height <= 0) continue;

    bool hidden = false;
    auto states = impl_->get_atoms(w, impl_->net_wm_state);
    for (XAtom st : states) {
      if (st == impl_->net_wm_state_hidden) hidden = true;
    }
    if (hidden) continue;
    if (current_desktop.has_value()) {
      auto win_desk = impl_->get_cardinal(w, impl_->net_wm_desktop);
      if (win_desk.has_value() && *win_desk != *current_desktop &&
          static_cast<uint32_t>(*win_desk) != 0xFFFFFFFFu) {
        continue;
      }
    }

    int gx = 0, gy = 0;
    XWindow child = 0;
    impl_->XTranslateCoordinates(impl_->dpy, w, impl_->root, 0, 0, &gx, &gy, &child);
    front_to_back.push_back(X11StackWindow{pid, Rect{gx, gy, attr.width, attr.height}});
  }
  return front_to_back;
}

std::optional<X11AppInfo> X11Client::frontmost_app() {
  auto apps = list_apps();
  for (const auto& a : apps) {
    if (a.active) return a;
  }
  return std::nullopt;
}

std::optional<X11AppInfo> X11Client::app_by_pid(int pid) {
  auto apps = list_apps();
  for (const auto& a : apps) {
    if (a.pid == pid) return a;
  }
  return std::nullopt;
}

std::optional<DesktopEntry> X11Client::find_installed_app(
    const std::optional<std::string>& name, const std::optional<std::string>& bundle_id) {
  auto entries = scan_desktop_entries();
  if (bundle_id.has_value()) {
    std::string target = to_lower(*bundle_id);
    if (target.size() > 8 && target.substr(target.size() - 8) == ".desktop") {
      target.resize(target.size() - 8);
    }
    for (const auto& de : entries) {
      if (to_lower(de.id) == target ||
          (!de.startup_wm_class.empty() && to_lower(de.startup_wm_class) == target)) {
        return de;
      }
    }
  }
  if (name.has_value()) {
    std::string target = to_lower(*name);
    for (const auto& de : entries) {
      if (to_lower(de.name) == target || to_lower(de.id) == target ||
          (!de.startup_wm_class.empty() && to_lower(de.startup_wm_class) == target)) {
        return de;
      }
    }
  }
  return std::nullopt;
}

int X11Client::launch_desktop_entry(const DesktopEntry& entry) {
  auto args = split_exec_args(entry.exec_cmd);
  if (args.empty()) return -1;
  pid_t pid = fork();
  if (pid < 0) return -1;
  if (pid == 0) {
    setsid();
    int devnull = open("/dev/null", O_RDWR);
    if (devnull >= 0) {
      dup2(devnull, STDIN_FILENO);
      dup2(devnull, STDOUT_FILENO);
      dup2(devnull, STDERR_FILENO);
      if (devnull > 2) close(devnull);
    }
    std::vector<char*> argv;
    argv.reserve(args.size() + 1);
    for (auto& s : args) argv.push_back(s.data());
    argv.push_back(nullptr);
    execvp(argv[0], argv.data());
    _exit(127);
  }
  return static_cast<int>(pid);
}

std::optional<X11CaptureImage> X11Client::capture_window(uint64_t window_id) {
  std::lock_guard<std::mutex> lk(mu_);
  if (!connect_locked().empty()) return std::nullopt;

  XWindow win = static_cast<XWindow>(window_id);
  XWindowAttributes attr{};
  g_x11_error_code.store(0, std::memory_order_relaxed);
  if (!impl_->XGetWindowAttributes(impl_->dpy, win, &attr) || g_x11_error_code.load() != 0 ||
      attr.width <= 0 || attr.height <= 0) {
    return std::nullopt;
  }

  XImage* img = nullptr;
  XPixmap pixmap = 0;

  if (impl_->has_composite) {
    g_x11_error_code.store(0, std::memory_order_relaxed);
    impl_->XCompositeRedirectWindow(impl_->dpy, win, kCompositeRedirectAutomatic);
    impl_->XSync(impl_->dpy, 0);
    g_x11_error_code.store(0, std::memory_order_relaxed);
    pixmap = impl_->XCompositeNameWindowPixmap(impl_->dpy, win);
    impl_->XSync(impl_->dpy, 0);
    if (pixmap != 0 && g_x11_error_code.load() == 0) {
      img = impl_->XGetImage(impl_->dpy, pixmap, 0, 0, static_cast<unsigned int>(attr.width),
                             static_cast<unsigned int>(attr.height), kAllPlanes, kZPixmap);
      impl_->XSync(impl_->dpy, 0);
      if (g_x11_error_code.load() != 0 && img) {
        img->f.destroy_image(img);
        img = nullptr;
      }
    }
    if (pixmap != 0) {
      impl_->XFreePixmap(impl_->dpy, pixmap);
      pixmap = 0;
    }
  }

  if (!img) {
    g_x11_error_code.store(0, std::memory_order_relaxed);
    img = impl_->XGetImage(impl_->dpy, win, 0, 0, static_cast<unsigned int>(attr.width),
                           static_cast<unsigned int>(attr.height), kAllPlanes, kZPixmap);
    impl_->XSync(impl_->dpy, 0);
    if (g_x11_error_code.load() != 0 && img) {
      img->f.destroy_image(img);
      img = nullptr;
    }
  }

  if (!img) return std::nullopt;
  if (!(img->red_mask | img->green_mask | img->blue_mask)) {
    if (!attr.visual || !attr.visual->red_mask || !attr.visual->green_mask ||
        !attr.visual->blue_mask) {
      img->f.destroy_image(img);
      return std::nullopt;
    }
    img->red_mask = attr.visual->red_mask;
    img->green_mask = attr.visual->green_mask;
    img->blue_mask = attr.visual->blue_mask;
  }

  X11CaptureImage out;
  out.width = img->width;
  out.height = img->height;
  out.rgb.resize(static_cast<size_t>(out.width) * out.height * 3);

  // XGetPixel has already normalized the pixel byte order. The common 8-bit
  // TrueColor layout needs no per-channel search for the shift on every pixel.
  const bool rgb8 = img->red_mask == 0xff0000 && img->green_mask == 0xff00 &&
                    img->blue_mask == 0xff;
  for (int y = 0; y < out.height; ++y) {
    uint8_t* dst = out.rgb.data() + static_cast<size_t>(y) * out.width * 3;
    for (int x = 0; x < out.width; ++x) {
      unsigned long px = img->f.get_pixel(img, x, y);
      if (rgb8) {
        dst[x * 3 + 0] = static_cast<uint8_t>(px >> 16);
        dst[x * 3 + 1] = static_cast<uint8_t>(px >> 8);
        dst[x * 3 + 2] = static_cast<uint8_t>(px);
        continue;
      }
      dst[x * 3 + 0] = extract_channel(px, img->red_mask);
      dst[x * 3 + 1] = extract_channel(px, img->green_mask);
      dst[x * 3 + 2] = extract_channel(px, img->blue_mask);
    }
  }
  img->f.destroy_image(img);
  return out;
}

bool X11Client::activate_window(uint64_t window_id) {
  std::lock_guard<std::mutex> lk(mu_);
  if (!connect_locked().empty()) return false;
  if (!impl_->net_active_window) return false;
  XEvent ev{};
  ev.xclient.type = kClientMessage;
  ev.xclient.send_event = 1;
  ev.xclient.display = impl_->dpy;
  ev.xclient.window = static_cast<XWindow>(window_id);
  ev.xclient.message_type = impl_->net_active_window;
  ev.xclient.format = 32;
  ev.xclient.data.l[0] = 2;  // pager / tool source indication
  ev.xclient.data.l[1] = 0;
  ev.xclient.data.l[2] = 0;
  bool sent = impl_->XSendEvent(impl_->dpy, impl_->root, 0,
                                kSubstructureRedirectMask | kSubstructureNotifyMask, &ev) != 0;
  impl_->XFlush(impl_->dpy);
  return sent;
}

bool X11Client::send_click(uint64_t window_id, int local_x, int local_y, int root_x, int root_y,
                           int button, int clicks) {
  std::lock_guard<std::mutex> lk(mu_);
  if (!connect_locked().empty()) return false;

  XWindow win = static_cast<XWindow>(window_id);
  int tx = local_x, ty = local_y;
  XWindow target = impl_->deepest_child_at(win, local_x, local_y, tx, ty);

  unsigned int btn_mask = (button == 1) ? (1u << 8) : (button == 2 ? (1u << 9) : (1u << 10));
  for (int i = 0; i < clicks; ++i) {
    XEvent ev{};
    ev.xbutton.type = kButtonPress;
    ev.xbutton.send_event = 1;
    ev.xbutton.display = impl_->dpy;
    ev.xbutton.window = target;
    ev.xbutton.root = impl_->root;
    ev.xbutton.subwindow = 0;
    ev.xbutton.time = 0;
    ev.xbutton.x = tx;
    ev.xbutton.y = ty;
    ev.xbutton.x_root = root_x;
    ev.xbutton.y_root = root_y;
    ev.xbutton.state = 0;
    ev.xbutton.button = static_cast<unsigned int>(button);
    ev.xbutton.same_screen = 1;
    if (!impl_->XSendEvent(impl_->dpy, target, 1, kButtonPressMask, &ev)) return false;

    ev.xbutton.type = kButtonRelease;
    ev.xbutton.state = btn_mask;
    if (!impl_->XSendEvent(impl_->dpy, target, 1, kButtonReleaseMask, &ev)) return false;
  }
  impl_->XFlush(impl_->dpy);
  return true;
}

bool X11Client::send_move(uint64_t window_id, int local_x, int local_y, int root_x, int root_y) {
  std::lock_guard<std::mutex> lk(mu_);
  if (!connect_locked().empty()) return false;

  XWindow win = static_cast<XWindow>(window_id);
  int tx = local_x, ty = local_y;
  XWindow target = impl_->deepest_child_at(win, local_x, local_y, tx, ty);

  XEvent ev{};
  ev.xmotion.type = kMotionNotify;
  ev.xmotion.send_event = 1;
  ev.xmotion.display = impl_->dpy;
  ev.xmotion.window = target;
  ev.xmotion.root = impl_->root;
  ev.xmotion.x = tx;
  ev.xmotion.y = ty;
  ev.xmotion.x_root = root_x;
  ev.xmotion.y_root = root_y;
  ev.xmotion.state = 0;
  ev.xmotion.is_hint = 0;
  ev.xmotion.same_screen = 1;
  bool ok = impl_->XSendEvent(impl_->dpy, target, 1, kPointerMotionMask, &ev) != 0;
  impl_->XFlush(impl_->dpy);
  return ok;
}

bool X11Client::send_drag(uint64_t window_id, int from_lx, int from_ly, int from_rx, int from_ry,
                          int to_lx, int to_ly, int to_rx, int to_ry, int button) {
  std::lock_guard<std::mutex> lk(mu_);
  if (!connect_locked().empty()) return false;

  XWindow win = static_cast<XWindow>(window_id);
  int fx = from_lx, fy = from_ly;
  XWindow target = impl_->deepest_child_at(win, from_lx, from_ly, fx, fy);
  int dx = fx - from_lx;
  int dy = fy - from_ly;
  unsigned int btn_mask = (button == 1) ? (1u << 8) : (button == 2 ? (1u << 9) : (1u << 10));

  XEvent down{};
  down.xbutton.type = kButtonPress;
  down.xbutton.send_event = 1;
  down.xbutton.display = impl_->dpy;
  down.xbutton.window = target;
  down.xbutton.root = impl_->root;
  down.xbutton.x = fx;
  down.xbutton.y = fy;
  down.xbutton.x_root = from_rx;
  down.xbutton.y_root = from_ry;
  down.xbutton.button = static_cast<unsigned int>(button);
  down.xbutton.same_screen = 1;
  if (!impl_->XSendEvent(impl_->dpy, target, 1, kButtonPressMask, &down)) return false;

  constexpr int kSteps = 5;
  for (int s = 1; s <= kSteps; ++s) {
    double t = static_cast<double>(s) / kSteps;
    XEvent mv{};
    mv.xmotion.type = kMotionNotify;
    mv.xmotion.send_event = 1;
    mv.xmotion.display = impl_->dpy;
    mv.xmotion.window = target;
    mv.xmotion.root = impl_->root;
    mv.xmotion.x = static_cast<int>(from_lx + (to_lx - from_lx) * t) + dx;
    mv.xmotion.y = static_cast<int>(from_ly + (to_ly - from_ly) * t) + dy;
    mv.xmotion.x_root = static_cast<int>(from_rx + (to_rx - from_rx) * t);
    mv.xmotion.y_root = static_cast<int>(from_ry + (to_ry - from_ry) * t);
    mv.xmotion.state = btn_mask;
    mv.xmotion.same_screen = 1;
    impl_->XSendEvent(impl_->dpy, target, 1, kPointerMotionMask | kButton1MotionMask, &mv);
  }

  XEvent up = down;
  up.xbutton.type = kButtonRelease;
  up.xbutton.x = to_lx + dx;
  up.xbutton.y = to_ly + dy;
  up.xbutton.x_root = to_rx;
  up.xbutton.y_root = to_ry;
  up.xbutton.state = btn_mask;
  bool ok = impl_->XSendEvent(impl_->dpy, target, 1, kButtonReleaseMask, &up) != 0;
  impl_->XFlush(impl_->dpy);
  return ok;
}

bool X11Client::send_scroll(uint64_t window_id, int local_x, int local_y, int root_x, int root_y,
                            const std::string& direction, int amount) {
  int button = 5;  // down
  if (direction == "up") button = 4;
  else if (direction == "down") button = 5;
  else if (direction == "left") button = 6;
  else if (direction == "right") button = 7;
  return send_click(window_id, local_x, local_y, root_x, root_y, button, amount);
}

bool X11Client::send_key(uint64_t window_id, unsigned long keysym, unsigned int modifiers) {
  std::lock_guard<std::mutex> lk(mu_);
  if (!connect_locked().empty()) return false;

  XWindow win = static_cast<XWindow>(window_id);
  XKeyCode kc = impl_->XKeysymToKeycode(impl_->dpy, static_cast<XKeySym>(keysym));
  if (kc == 0 && keysym >= 'A' && keysym <= 'Z') {
    kc = impl_->XKeysymToKeycode(impl_->dpy, static_cast<XKeySym>(keysym - 'A' + 'a'));
  }
  if (kc == 0) return false;

  XEvent ev{};
  ev.xkey.type = kKeyPress;
  ev.xkey.send_event = 1;
  ev.xkey.display = impl_->dpy;
  ev.xkey.window = win;
  ev.xkey.root = impl_->root;
  ev.xkey.state = modifiers;
  ev.xkey.keycode = kc;
  ev.xkey.same_screen = 1;
  if (!impl_->XSendEvent(impl_->dpy, win, 1, kKeyPressMask, &ev)) return false;

  ev.xkey.type = kKeyRelease;
  bool ok = impl_->XSendEvent(impl_->dpy, win, 1, kKeyReleaseMask, &ev) != 0;
  impl_->XFlush(impl_->dpy);
  return ok;
}

std::optional<X11CaptureImage> X11Client::capture_screen(Rect& out_bounds) {
  std::lock_guard<std::mutex> lk(mu_);
  if (!connect_locked().empty()) return std::nullopt;

  XWindowAttributes attr{};
  g_x11_error_code.store(0, std::memory_order_relaxed);
  if (!impl_->XGetWindowAttributes(impl_->dpy, impl_->root, &attr) || attr.width <= 0 ||
      attr.height <= 0) {
    return std::nullopt;
  }
  XImage* img = impl_->XGetImage(impl_->dpy, impl_->root, 0, 0,
                                 static_cast<unsigned int>(attr.width),
                                 static_cast<unsigned int>(attr.height), kAllPlanes, kZPixmap);
  impl_->XSync(impl_->dpy, 0);
  if (g_x11_error_code.load() != 0 || !img) {
    if (img) img->f.destroy_image(img);
    return std::nullopt;
  }

  out_bounds = Rect{0, 0, img->width, img->height};
  X11CaptureImage out;
  out.width = img->width;
  out.height = img->height;
  out.rgb.resize(static_cast<size_t>(out.width) * out.height * 3);
  for (int y = 0; y < out.height; ++y) {
    uint8_t* dst = out.rgb.data() + static_cast<size_t>(y) * out.width * 3;
    for (int x = 0; x < out.width; ++x) {
      unsigned long px = img->f.get_pixel(img, x, y);
      dst[x * 3 + 0] = extract_channel(px, img->red_mask);
      dst[x * 3 + 1] = extract_channel(px, img->green_mask);
      dst[x * 3 + 2] = extract_channel(px, img->blue_mask);
    }
  }
  img->f.destroy_image(img);
  return out;
}

bool X11Client::screen_move(int x, int y) {
  std::lock_guard<std::mutex> lk(mu_);
  if (!connect_locked().empty() || !impl_->has_xtest) return false;
  impl_->XTestFakeMotionEvent(impl_->dpy, -1, x, y, 0);
  impl_->XFlush(impl_->dpy);
  return true;
}

bool X11Client::screen_click(int x, int y, int button, int clicks) {
  std::lock_guard<std::mutex> lk(mu_);
  if (!connect_locked().empty() || !impl_->has_xtest) return false;
  impl_->XTestFakeMotionEvent(impl_->dpy, -1, x, y, 0);
  for (int i = 0; i < clicks; ++i) {
    impl_->XTestFakeButtonEvent(impl_->dpy, static_cast<unsigned int>(button), 1, 0);
    impl_->XTestFakeButtonEvent(impl_->dpy, static_cast<unsigned int>(button), 0, 0);
  }
  impl_->XFlush(impl_->dpy);
  return true;
}

bool X11Client::screen_drag(int from_x, int from_y, int to_x, int to_y, int button) {
  std::lock_guard<std::mutex> lk(mu_);
  if (!connect_locked().empty() || !impl_->has_xtest) return false;
  impl_->XTestFakeMotionEvent(impl_->dpy, -1, from_x, from_y, 0);
  impl_->XTestFakeButtonEvent(impl_->dpy, static_cast<unsigned int>(button), 1, 0);
  impl_->XFlush(impl_->dpy);
  constexpr int kSteps = 10;
  for (int s = 1; s <= kSteps; ++s) {
    double t = static_cast<double>(s) / kSteps;
    int mx = static_cast<int>(from_x + (to_x - from_x) * t);
    int my = static_cast<int>(from_y + (to_y - from_y) * t);
    impl_->XTestFakeMotionEvent(impl_->dpy, -1, mx, my, 0);
    impl_->XFlush(impl_->dpy);
    std::this_thread::sleep_for(std::chrono::milliseconds(5));
  }
  impl_->XTestFakeButtonEvent(impl_->dpy, static_cast<unsigned int>(button), 0, 0);
  impl_->XFlush(impl_->dpy);
  return true;
}

bool X11Client::screen_scroll(int x, int y, const std::string& direction, int amount) {
  int button = 5;
  if (direction == "up") button = 4;
  else if (direction == "down") button = 5;
  else if (direction == "left") button = 6;
  else if (direction == "right") button = 7;
  return screen_click(x, y, button, amount);
}

bool X11Client::screen_key(unsigned long keysym, unsigned int modifiers) {
  std::lock_guard<std::mutex> lk(mu_);
  if (!connect_locked().empty() || !impl_->has_xtest) return false;

  XKeyCode kc = impl_->XKeysymToKeycode(impl_->dpy, static_cast<XKeySym>(keysym));
  if (kc == 0 && keysym >= 'A' && keysym <= 'Z') {
    kc = impl_->XKeysymToKeycode(impl_->dpy, static_cast<XKeySym>(keysym - 'A' + 'a'));
    modifiers |= (1u << 0);
  }
  if (kc == 0) return false;

  std::vector<XKeyCode> mods;
  auto push_mod = [&](unsigned int mask, XKeySym sym) {
    if (modifiers & mask) {
      XKeyCode mk = impl_->XKeysymToKeycode(impl_->dpy, sym);
      if (mk != 0) mods.push_back(mk);
    }
  };
  push_mod(1u << 0, 0xFFE1UL);  // Shift_L
  push_mod(1u << 2, 0xFFE3UL);  // Control_L
  push_mod(1u << 3, 0xFFE9UL);  // Alt_L
  push_mod(1u << 6, 0xFFEBUL);  // Super_L

  for (XKeyCode mk : mods) impl_->XTestFakeKeyEvent(impl_->dpy, mk, 1, 0);
  impl_->XTestFakeKeyEvent(impl_->dpy, kc, 1, 0);
  impl_->XTestFakeKeyEvent(impl_->dpy, kc, 0, 0);
  for (auto it = mods.rbegin(); it != mods.rend(); ++it) {
    impl_->XTestFakeKeyEvent(impl_->dpy, *it, 0, 0);
  }
  impl_->XFlush(impl_->dpy);
  return true;
}

bool X11Client::screen_type(const std::string& text) {
  static const std::string kShifted = "~!@#$%^&*()_+{}|:\"<>?";
  for (unsigned char ch : text) {
    unsigned long sym = 0;
    unsigned int mod = 0;
    if (ch == '\n' || ch == '\r') {
      sym = 0xFF0DUL;  // Return
    } else if (ch == '\t') {
      sym = 0xFF09UL;  // Tab
    } else if (ch >= 0x20 && ch <= 0x7E) {
      sym = static_cast<unsigned long>(ch);
      if ((ch >= 'A' && ch <= 'Z') || kShifted.find(static_cast<char>(ch)) != std::string::npos) {
        mod = (1u << 0);
      }
    } else {
      continue;
    }
    if (!screen_key(sym, mod)) return false;
  }
  return true;
}

}  // namespace atlas
