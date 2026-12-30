#include "atspi_dbus.hpp"

#include <dlfcn.h>

#include <algorithm>
#include <cctype>
#include <chrono>
#include <cmath>
#include <cstdlib>
#include <cstring>
#include <set>

namespace atlas {
namespace {

using DBusConnection = void;
using DBusMessage = void;
using dbus_bool_t = uint32_t;

constexpr int kDbusBusSession = 0;
constexpr int kDbusTypeInvalid = 0;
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

constexpr int kDbusCallTimeoutMs = 15000;

// AT-SPI2 state bit positions (from atspi-constants.h).
constexpr uint32_t kStateDefunct = 5;
constexpr uint32_t kStateEditable = 8;
constexpr uint32_t kStateEnabled = 9;
constexpr uint32_t kStateFocused = 12;
constexpr uint32_t kStateSelected = 22;
constexpr uint32_t kStateSensitive = 24;

// Bounds matching contract.md.
constexpr size_t kMaxElements = 400;
constexpr size_t kMaxVisited = 3000;
constexpr int kMaxDepth = 40;
constexpr size_t kMaxValueChars = 200;

struct DBusErrorBuf {
  const char* name;
  const char* message;
  unsigned int flags;
  void* padding[8];
};

struct DBusMessageIterBuf {
  void* dummy[24];
};

std::string to_lower(std::string s) {
  std::transform(s.begin(), s.end(), s.begin(),
                 [](unsigned char c) { return static_cast<char>(std::tolower(c)); });
  return s;
}

bool has_state(const std::vector<uint32_t>& states, uint32_t bit) {
  size_t word = bit / 32;
  if (word >= states.size()) return false;
  return (states[word] & (1u << (bit % 32))) != 0;
}

bool has_interface(const std::vector<std::string>& ifaces, const char* name) {
  return std::find(ifaces.begin(), ifaces.end(), name) != ifaces.end();
}

std::string truncate_utf8(const std::string& s, size_t max_chars) {
  size_t count = 0;
  size_t i = 0;
  while (i < s.size()) {
    if (count == max_chars) {
      return s.substr(0, i) + "\xE2\x80\xA6";  // "…"
    }
    unsigned char c = static_cast<unsigned char>(s[i]);
    if (c < 0x80) i += 1;
    else if ((c & 0xE0) == 0xC0) i += 2;
    else if ((c & 0xF0) == 0xE0) i += 3;
    else if ((c & 0xF8) == 0xF0) i += 4;
    else i += 1;
    ++count;
  }
  return s;
}

size_t utf8_char_count(const std::string& s) {
  size_t count = 0;
  for (unsigned char c : s) {
    if ((c & 0xC0) != 0x80) ++count;
  }
  return count;
}

bool is_layout_group_role(const std::string& role) {
  std::string r = to_lower(role);
  return r == "panel" || r == "filler" || r == "layered pane" || r == "viewport" ||
         r == "glass pane" || r == "root pane" || r == "grouping" || r == "split pane" ||
         r == "scroll pane";
}

bool is_menu_role(const std::string& role) {
  std::string r = to_lower(role);
  return r == "menu bar" || r == "menu";
}

bool is_password_role(const std::string& role) {
  std::string r = to_lower(role);
  return r == "password text" || r == "password";
}

}  // namespace

struct AtspiClient::Impl {
  std::optional<std::string> lib_name;
  void* lib = nullptr;
  std::string cached_addr;

  dbus_bool_t (*dbus_threads_init_default)() = nullptr;
  void (*dbus_error_init)(DBusErrorBuf*) = nullptr;
  void (*dbus_error_free)(DBusErrorBuf*) = nullptr;
  dbus_bool_t (*dbus_error_is_set)(const DBusErrorBuf*) = nullptr;
  DBusConnection* (*dbus_bus_get_private)(int, DBusErrorBuf*) = nullptr;
  DBusConnection* (*dbus_connection_open_private)(const char*, DBusErrorBuf*) = nullptr;
  dbus_bool_t (*dbus_bus_register)(DBusConnection*, DBusErrorBuf*) = nullptr;
  void (*dbus_connection_set_exit_on_disconnect)(DBusConnection*, dbus_bool_t) = nullptr;
  void (*dbus_connection_close)(DBusConnection*) = nullptr;
  void (*dbus_connection_unref)(DBusConnection*) = nullptr;
  DBusMessage* (*dbus_message_new_method_call)(const char*, const char*, const char*,
                                               const char*) = nullptr;
  void (*dbus_message_unref)(DBusMessage*) = nullptr;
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

  struct ScopedConn {
    Impl* impl = nullptr;
    DBusConnection* conn = nullptr;
    ScopedConn(Impl* i, DBusConnection* c) : impl(i), conn(c) {}
    ~ScopedConn() {
      if (conn && impl) {
        impl->dbus_connection_close(conn);
        impl->dbus_connection_unref(conn);
      }
    }
    ScopedConn(const ScopedConn&) = delete;
    ScopedConn& operator=(const ScopedConn&) = delete;
  };

  struct ScopedMsg {
    Impl* impl = nullptr;
    DBusMessage* msg = nullptr;
    ScopedMsg(Impl* i, DBusMessage* m) : impl(i), msg(m) {}
    ~ScopedMsg() {
      if (msg && impl) impl->dbus_message_unref(msg);
    }
    ScopedMsg(const ScopedMsg&) = delete;
    ScopedMsg& operator=(const ScopedMsg&) = delete;
  };

  DBusConnection* open_a11y(const std::string& addr) {
    if (addr.empty()) return nullptr;
    DBusErrorBuf err{};
    dbus_error_init(&err);
    DBusConnection* c = dbus_connection_open_private(addr.c_str(), &err);
    if (!c || dbus_error_is_set(&err)) {
      dbus_error_free(&err);
      if (c) {
        dbus_connection_close(c);
        dbus_connection_unref(c);
      }
      return nullptr;
    }
    dbus_connection_set_exit_on_disconnect(c, 0);
    if (!dbus_bus_register(c, &err) || dbus_error_is_set(&err)) {
      dbus_error_free(&err);
      dbus_connection_close(c);
      dbus_connection_unref(c);
      return nullptr;
    }
    dbus_error_free(&err);
    return c;
  }

  DBusMessage* call(DBusConnection* conn, const std::string& dest, const std::string& path,
                    const char* iface, const char* method, int timeout_ms = kDbusCallTimeoutMs) {
    DBusMessage* req = dbus_message_new_method_call(dest.c_str(), path.c_str(), iface, method);
    if (!req) return nullptr;
    ScopedMsg req_guard(this, req);
    DBusErrorBuf err{};
    dbus_error_init(&err);
    DBusMessage* rep = dbus_connection_send_with_reply_and_block(conn, req, timeout_ms, &err);
    if (dbus_error_is_set(&err)) {
      dbus_error_free(&err);
      if (rep) dbus_message_unref(rep);
      return nullptr;
    }
    dbus_error_free(&err);
    return rep;
  }

  std::optional<std::string> get_prop_string(DBusConnection* conn, const AtspiRef& ref,
                                             const char* iface, const char* prop) {
    DBusMessage* req = dbus_message_new_method_call(ref.bus_name.c_str(), ref.path.c_str(),
                                                    "org.freedesktop.DBus.Properties", "Get");
    if (!req) return std::nullopt;
    ScopedMsg req_guard(this, req);
    DBusMessageIterBuf it{};
    dbus_message_iter_init_append(req, &it);
    dbus_message_iter_append_basic(&it, kDbusTypeString, &iface);
    dbus_message_iter_append_basic(&it, kDbusTypeString, &prop);

    DBusErrorBuf err{};
    dbus_error_init(&err);
    DBusMessage* rep =
        dbus_connection_send_with_reply_and_block(conn, req, kDbusCallTimeoutMs, &err);
    dbus_error_free(&err);
    if (!rep) return std::nullopt;
    ScopedMsg rep_guard(this, rep);

    DBusMessageIterBuf rit{};
    if (!dbus_message_iter_init(rep, &rit)) return std::nullopt;
    if (dbus_message_iter_get_arg_type(&rit) != kDbusTypeVariant) return std::nullopt;
    DBusMessageIterBuf sub{};
    dbus_message_iter_recurse(&rit, &sub);
    if (dbus_message_iter_get_arg_type(&sub) != kDbusTypeString) return std::nullopt;
    const char* s = nullptr;
    dbus_message_iter_get_basic(&sub, &s);
    return s ? std::string(s) : std::string();
  }

  std::optional<double> get_prop_double(DBusConnection* conn, const AtspiRef& ref,
                                        const char* iface, const char* prop) {
    DBusMessage* req = dbus_message_new_method_call(ref.bus_name.c_str(), ref.path.c_str(),
                                                    "org.freedesktop.DBus.Properties", "Get");
    if (!req) return std::nullopt;
    ScopedMsg req_guard(this, req);
    DBusMessageIterBuf it{};
    dbus_message_iter_init_append(req, &it);
    dbus_message_iter_append_basic(&it, kDbusTypeString, &iface);
    dbus_message_iter_append_basic(&it, kDbusTypeString, &prop);

    DBusErrorBuf err{};
    dbus_error_init(&err);
    DBusMessage* rep =
        dbus_connection_send_with_reply_and_block(conn, req, kDbusCallTimeoutMs, &err);
    dbus_error_free(&err);
    if (!rep) return std::nullopt;
    ScopedMsg rep_guard(this, rep);

    DBusMessageIterBuf rit{};
    if (!dbus_message_iter_init(rep, &rit)) return std::nullopt;
    if (dbus_message_iter_get_arg_type(&rit) != kDbusTypeVariant) return std::nullopt;
    DBusMessageIterBuf sub{};
    dbus_message_iter_recurse(&rit, &sub);
    if (dbus_message_iter_get_arg_type(&sub) != kDbusTypeDouble) return std::nullopt;
    double val = 0.0;
    dbus_message_iter_get_basic(&sub, &val);
    return val;
  }

  std::optional<int32_t> get_prop_int32(DBusConnection* conn, const AtspiRef& ref,
                                        const char* iface, const char* prop) {
    DBusMessage* req = dbus_message_new_method_call(ref.bus_name.c_str(), ref.path.c_str(),
                                                    "org.freedesktop.DBus.Properties", "Get");
    if (!req) return std::nullopt;
    ScopedMsg req_guard(this, req);
    DBusMessageIterBuf it{};
    dbus_message_iter_init_append(req, &it);
    dbus_message_iter_append_basic(&it, kDbusTypeString, &iface);
    dbus_message_iter_append_basic(&it, kDbusTypeString, &prop);

    DBusErrorBuf err{};
    dbus_error_init(&err);
    DBusMessage* rep =
        dbus_connection_send_with_reply_and_block(conn, req, kDbusCallTimeoutMs, &err);
    dbus_error_free(&err);
    if (!rep) return std::nullopt;
    ScopedMsg rep_guard(this, rep);

    DBusMessageIterBuf rit{};
    if (!dbus_message_iter_init(rep, &rit)) return std::nullopt;
    if (dbus_message_iter_get_arg_type(&rit) != kDbusTypeVariant) return std::nullopt;
    DBusMessageIterBuf sub{};
    dbus_message_iter_recurse(&rit, &sub);
    if (dbus_message_iter_get_arg_type(&sub) != kDbusTypeInt32) return std::nullopt;
    int32_t val = 0;
    dbus_message_iter_get_basic(&sub, &val);
    return val;
  }

  bool set_prop_double(DBusConnection* conn, const AtspiRef& ref, const char* iface,
                       const char* prop, double value) {
    DBusMessage* req = dbus_message_new_method_call(ref.bus_name.c_str(), ref.path.c_str(),
                                                    "org.freedesktop.DBus.Properties", "Set");
    if (!req) return false;
    ScopedMsg req_guard(this, req);
    DBusMessageIterBuf it{}, var{};
    dbus_message_iter_init_append(req, &it);
    dbus_message_iter_append_basic(&it, kDbusTypeString, &iface);
    dbus_message_iter_append_basic(&it, kDbusTypeString, &prop);
    dbus_message_iter_open_container(&it, kDbusTypeVariant, "d", &var);
    dbus_message_iter_append_basic(&var, kDbusTypeDouble, &value);
    dbus_message_iter_close_container(&it, &var);

    DBusErrorBuf err{};
    dbus_error_init(&err);
    DBusMessage* rep =
        dbus_connection_send_with_reply_and_block(conn, req, kDbusCallTimeoutMs, &err);
    bool ok = rep != nullptr && !dbus_error_is_set(&err);
    dbus_error_free(&err);
    if (rep) dbus_message_unref(rep);
    return ok;
  }

  std::vector<AtspiRef> get_children(DBusConnection* conn, const AtspiRef& ref) {
    std::vector<AtspiRef> out;
    DBusMessage* rep =
        call(conn, ref.bus_name, ref.path, "org.a11y.atspi.Accessible", "GetChildren");
    if (!rep) return out;
    ScopedMsg guard(this, rep);
    DBusMessageIterBuf it{};
    if (!dbus_message_iter_init(rep, &it)) return out;
    if (dbus_message_iter_get_arg_type(&it) != kDbusTypeArray) return out;
    DBusMessageIterBuf arr{};
    dbus_message_iter_recurse(&it, &arr);
    while (dbus_message_iter_get_arg_type(&arr) == kDbusTypeStruct) {
      DBusMessageIterBuf st{};
      dbus_message_iter_recurse(&arr, &st);
      const char* bus = nullptr;
      const char* path = nullptr;
      if (dbus_message_iter_get_arg_type(&st) == kDbusTypeString) {
        dbus_message_iter_get_basic(&st, &bus);
        if (dbus_message_iter_next(&st) &&
            dbus_message_iter_get_arg_type(&st) == kDbusTypeObjectPath) {
          dbus_message_iter_get_basic(&st, &path);
          if (bus && path && bus[0] && path[0]) {
            out.push_back({bus, path});
          }
        }
      }
      dbus_message_iter_next(&arr);
    }
    return out;
  }

  std::string get_role_name(DBusConnection* conn, const AtspiRef& ref) {
    DBusMessage* rep =
        call(conn, ref.bus_name, ref.path, "org.a11y.atspi.Accessible", "GetRoleName");
    if (!rep) return "";
    ScopedMsg guard(this, rep);
    DBusMessageIterBuf it{};
    if (!dbus_message_iter_init(rep, &it) ||
        dbus_message_iter_get_arg_type(&it) != kDbusTypeString) {
      return "";
    }
    const char* s = nullptr;
    dbus_message_iter_get_basic(&it, &s);
    return s ? std::string(s) : std::string();
  }

  std::vector<uint32_t> get_state(DBusConnection* conn, const AtspiRef& ref) {
    std::vector<uint32_t> out;
    DBusMessage* rep = call(conn, ref.bus_name, ref.path, "org.a11y.atspi.Accessible", "GetState");
    if (!rep) return out;
    ScopedMsg guard(this, rep);
    DBusMessageIterBuf it{};
    if (!dbus_message_iter_init(rep, &it) || dbus_message_iter_get_arg_type(&it) != kDbusTypeArray)
      return out;
    DBusMessageIterBuf arr{};
    dbus_message_iter_recurse(&it, &arr);
    while (dbus_message_iter_get_arg_type(&arr) == kDbusTypeUint32) {
      uint32_t v = 0;
      dbus_message_iter_get_basic(&arr, &v);
      out.push_back(v);
      dbus_message_iter_next(&arr);
    }
    return out;
  }

  std::vector<std::string> get_interfaces(DBusConnection* conn, const AtspiRef& ref) {
    std::vector<std::string> out;
    DBusMessage* rep =
        call(conn, ref.bus_name, ref.path, "org.a11y.atspi.Accessible", "GetInterfaces");
    if (!rep) return out;
    ScopedMsg guard(this, rep);
    DBusMessageIterBuf it{};
    if (!dbus_message_iter_init(rep, &it) || dbus_message_iter_get_arg_type(&it) != kDbusTypeArray)
      return out;
    DBusMessageIterBuf arr{};
    dbus_message_iter_recurse(&it, &arr);
    while (dbus_message_iter_get_arg_type(&arr) == kDbusTypeString) {
      const char* s = nullptr;
      dbus_message_iter_get_basic(&arr, &s);
      if (s) out.emplace_back(s);
      dbus_message_iter_next(&arr);
    }
    return out;
  }

  std::string get_attribute(DBusConnection* conn, const AtspiRef& ref, const char* key_want) {
    DBusMessage* rep =
        call(conn, ref.bus_name, ref.path, "org.a11y.atspi.Accessible", "GetAttributes");
    if (!rep) return "";
    ScopedMsg guard(this, rep);
    DBusMessageIterBuf it{};
    if (!dbus_message_iter_init(rep, &it) || dbus_message_iter_get_arg_type(&it) != kDbusTypeArray)
      return "";
    DBusMessageIterBuf arr{};
    dbus_message_iter_recurse(&it, &arr);
    while (dbus_message_iter_get_arg_type(&arr) == kDbusTypeDictEntry) {
      DBusMessageIterBuf ent{};
      dbus_message_iter_recurse(&arr, &ent);
      const char* k = nullptr;
      const char* v = nullptr;
      if (dbus_message_iter_get_arg_type(&ent) == kDbusTypeString) {
        dbus_message_iter_get_basic(&ent, &k);
        if (dbus_message_iter_next(&ent) &&
            dbus_message_iter_get_arg_type(&ent) == kDbusTypeString) {
          dbus_message_iter_get_basic(&ent, &v);
          if (k && v && std::strcmp(k, key_want) == 0) return std::string(v);
        }
      }
      dbus_message_iter_next(&arr);
    }
    return "";
  }

  std::optional<Rect> get_extents(DBusConnection* conn, const AtspiRef& ref) {
    DBusMessage* req = dbus_message_new_method_call(ref.bus_name.c_str(), ref.path.c_str(),
                                                    "org.a11y.atspi.Component", "GetExtents");
    if (!req) return std::nullopt;
    ScopedMsg req_guard(this, req);
    uint32_t coord_screen = 0;
    DBusMessageIterBuf it{};
    dbus_message_iter_init_append(req, &it);
    dbus_message_iter_append_basic(&it, kDbusTypeUint32, &coord_screen);

    DBusErrorBuf err{};
    dbus_error_init(&err);
    DBusMessage* rep =
        dbus_connection_send_with_reply_and_block(conn, req, kDbusCallTimeoutMs, &err);
    dbus_error_free(&err);
    if (!rep) return std::nullopt;
    ScopedMsg rep_guard(this, rep);

    DBusMessageIterBuf rit{};
    if (!dbus_message_iter_init(rep, &rit) ||
        dbus_message_iter_get_arg_type(&rit) != kDbusTypeStruct) {
      return std::nullopt;
    }
    DBusMessageIterBuf st{};
    dbus_message_iter_recurse(&rit, &st);
    int32_t vals[4] = {0, 0, 0, 0};
    for (int i = 0; i < 4; ++i) {
      if (dbus_message_iter_get_arg_type(&st) != kDbusTypeInt32) return std::nullopt;
      dbus_message_iter_get_basic(&st, &vals[i]);
      if (i < 3 && !dbus_message_iter_next(&st)) return std::nullopt;
    }
    if (vals[2] <= 0 || vals[3] <= 0) return std::nullopt;
    return Rect{vals[0], vals[1], vals[2], vals[3]};
  }

  std::vector<std::string> get_actions(DBusConnection* conn, const AtspiRef& ref) {
    std::vector<std::string> out;
    DBusMessage* rep = call(conn, ref.bus_name, ref.path, "org.a11y.atspi.Action", "GetActions");
    if (!rep) return out;
    ScopedMsg guard(this, rep);
    DBusMessageIterBuf it{};
    if (!dbus_message_iter_init(rep, &it) || dbus_message_iter_get_arg_type(&it) != kDbusTypeArray)
      return out;
    DBusMessageIterBuf arr{};
    dbus_message_iter_recurse(&it, &arr);
    while (dbus_message_iter_get_arg_type(&arr) == kDbusTypeStruct) {
      DBusMessageIterBuf st{};
      dbus_message_iter_recurse(&arr, &st);
      const char* name = nullptr;
      if (dbus_message_iter_get_arg_type(&st) == kDbusTypeString) {
        dbus_message_iter_get_basic(&st, &name);
        if (name && name[0]) out.emplace_back(name);
      }
      dbus_message_iter_next(&arr);
    }
    return out;
  }

  std::optional<std::string> get_text(DBusConnection* conn, const AtspiRef& ref) {
    DBusMessage* req = dbus_message_new_method_call(ref.bus_name.c_str(), ref.path.c_str(),
                                                    "org.a11y.atspi.Text", "GetText");
    if (!req) return std::nullopt;
    ScopedMsg req_guard(this, req);
    int32_t start = 0;
    int32_t end = -1;
    DBusMessageIterBuf it{};
    dbus_message_iter_init_append(req, &it);
    dbus_message_iter_append_basic(&it, kDbusTypeInt32, &start);
    dbus_message_iter_append_basic(&it, kDbusTypeInt32, &end);

    DBusErrorBuf err{};
    dbus_error_init(&err);
    DBusMessage* rep =
        dbus_connection_send_with_reply_and_block(conn, req, kDbusCallTimeoutMs, &err);
    dbus_error_free(&err);
    if (!rep) return std::nullopt;
    ScopedMsg rep_guard(this, rep);

    DBusMessageIterBuf rit{};
    if (!dbus_message_iter_init(rep, &rit) ||
        dbus_message_iter_get_arg_type(&rit) != kDbusTypeString) {
      return std::nullopt;
    }
    const char* s = nullptr;
    dbus_message_iter_get_basic(&rit, &s);
    return s ? std::string(s) : std::string();
  }

  std::pair<int32_t, int32_t> get_selection(DBusConnection* conn, const AtspiRef& ref) {
    DBusMessage* req = dbus_message_new_method_call(ref.bus_name.c_str(), ref.path.c_str(),
                                                    "org.a11y.atspi.Text", "GetSelection");
    if (!req) return {0, 0};
    ScopedMsg req_guard(this, req);
    int32_t sel_num = 0;
    DBusMessageIterBuf it{};
    dbus_message_iter_init_append(req, &it);
    dbus_message_iter_append_basic(&it, kDbusTypeInt32, &sel_num);

    DBusErrorBuf err{};
    dbus_error_init(&err);
    DBusMessage* rep =
        dbus_connection_send_with_reply_and_block(conn, req, kDbusCallTimeoutMs, &err);
    dbus_error_free(&err);
    if (!rep) return {0, 0};
    ScopedMsg rep_guard(this, rep);

    DBusMessageIterBuf rit{};
    if (!dbus_message_iter_init(rep, &rit)) return {0, 0};
    int32_t s = 0, e = 0;
    if (dbus_message_iter_get_arg_type(&rit) == kDbusTypeInt32) {
      dbus_message_iter_get_basic(&rit, &s);
      if (dbus_message_iter_next(&rit) && dbus_message_iter_get_arg_type(&rit) == kDbusTypeInt32) {
        dbus_message_iter_get_basic(&rit, &e);
      }
    }
    return {s, e};
  }

  bool set_caret_offset(DBusConnection* conn, const AtspiRef& ref, int32_t offset) {
    DBusMessage* req = dbus_message_new_method_call(ref.bus_name.c_str(), ref.path.c_str(),
                                                    "org.a11y.atspi.Text", "SetCaretOffset");
    if (!req) return false;
    ScopedMsg req_guard(this, req);
    DBusMessageIterBuf it{};
    dbus_message_iter_init_append(req, &it);
    dbus_message_iter_append_basic(&it, kDbusTypeInt32, &offset);

    DBusErrorBuf err{};
    dbus_error_init(&err);
    DBusMessage* rep =
        dbus_connection_send_with_reply_and_block(conn, req, kDbusCallTimeoutMs, &err);
    dbus_error_free(&err);
    if (!rep) return false;
    ScopedMsg rep_guard(this, rep);
    DBusMessageIterBuf rit{};
    dbus_bool_t ok = 0;
    if (dbus_message_iter_init(rep, &rit) &&
        dbus_message_iter_get_arg_type(&rit) == kDbusTypeBoolean) {
      dbus_message_iter_get_basic(&rit, &ok);
    }
    return ok != 0;
  }

  std::optional<uint32_t> get_bus_pid(DBusConnection* conn, const std::string& bus_name) {
    DBusMessage* req = dbus_message_new_method_call("org.freedesktop.DBus", "/org/freedesktop/DBus",
                                                    "org.freedesktop.DBus",
                                                    "GetConnectionUnixProcessID");
    if (!req) return std::nullopt;
    ScopedMsg req_guard(this, req);
    const char* bn = bus_name.c_str();
    DBusMessageIterBuf it{};
    dbus_message_iter_init_append(req, &it);
    dbus_message_iter_append_basic(&it, kDbusTypeString, &bn);

    DBusErrorBuf err{};
    dbus_error_init(&err);
    DBusMessage* rep = dbus_connection_send_with_reply_and_block(conn, req, 2000, &err);
    dbus_error_free(&err);
    if (!rep) return std::nullopt;
    ScopedMsg rep_guard(this, rep);

    DBusMessageIterBuf rit{};
    if (!dbus_message_iter_init(rep, &rit) ||
        dbus_message_iter_get_arg_type(&rit) != kDbusTypeUint32) {
      return std::nullopt;
    }
    uint32_t pid = 0;
    dbus_message_iter_get_basic(&rit, &pid);
    return pid;
  }

  std::optional<AtspiRef> find_app_ref(DBusConnection* conn, int pid) {
    AtspiRef root{"org.a11y.atspi.Registry", "/org/a11y/atspi/accessible/root"};
    auto apps = get_children(conn, root);
    for (const auto& app_ref : apps) {
      auto p = get_bus_pid(conn, app_ref.bus_name);
      if (p && static_cast<int>(*p) == pid) return app_ref;
    }
    return std::nullopt;
  }

  std::optional<AtspiRef> match_window_ref(DBusConnection* conn, const AtspiRef& app_ref,
                                           const Rect& win_bounds, const std::string& win_title,
                                           const RequestBudget& budget) {
    if (budget.expired()) return std::nullopt;
    auto wins = get_children(conn, app_ref);
    if (wins.empty()) return std::nullopt;

    AtspiRef best_title;
    AtspiRef best_geom;
    for (const auto& w : wins) {
      if (budget.expired()) return std::nullopt;
      auto name = get_prop_string(conn, w, "org.a11y.atspi.Accessible", "Name");
      if (name && !win_title.empty() && *name == win_title) {
        best_title = w;
        break;
      }
      auto ext = get_extents(conn, w);
      if (ext && std::abs(ext->x - win_bounds.x) <= 20 && std::abs(ext->y - win_bounds.y) <= 40 &&
          std::abs(ext->width - win_bounds.width) <= 20 &&
          std::abs(ext->height - win_bounds.height) <= 40) {
        if (!best_geom.valid()) best_geom = w;
      }
    }
    if (best_title.valid()) return best_title;
    if (best_geom.valid()) return best_geom;
    return wins.front();
  }
};

AtspiClient::AtspiClient(std::optional<std::string> dbus_lib_name) : impl_(new Impl()) {
  impl_->lib_name = std::move(dbus_lib_name);
}

AtspiClient::~AtspiClient() {
  std::lock_guard<std::mutex> lk(mu_);
  delete impl_;
}

bool AtspiClient::ensure_lib_locked() {
  if (impl_->lib) return true;
  const char* path = impl_->lib_name ? impl_->lib_name->c_str() : nullptr;
  void* handle = dlopen(path, RTLD_LAZY | RTLD_LOCAL);
  if (!handle) return false;

  auto sym = [handle](const char* name) { return dlsym(handle, name); };
  impl_->dbus_threads_init_default =
      reinterpret_cast<decltype(impl_->dbus_threads_init_default)>(sym("dbus_threads_init_default"));
  impl_->dbus_error_init = reinterpret_cast<decltype(impl_->dbus_error_init)>(sym("dbus_error_init"));
  impl_->dbus_error_free = reinterpret_cast<decltype(impl_->dbus_error_free)>(sym("dbus_error_free"));
  impl_->dbus_error_is_set =
      reinterpret_cast<decltype(impl_->dbus_error_is_set)>(sym("dbus_error_is_set"));
  impl_->dbus_bus_get_private =
      reinterpret_cast<decltype(impl_->dbus_bus_get_private)>(sym("dbus_bus_get_private"));
  impl_->dbus_connection_open_private =
      reinterpret_cast<decltype(impl_->dbus_connection_open_private)>(
          sym("dbus_connection_open_private"));
  impl_->dbus_bus_register =
      reinterpret_cast<decltype(impl_->dbus_bus_register)>(sym("dbus_bus_register"));
  impl_->dbus_connection_set_exit_on_disconnect =
      reinterpret_cast<decltype(impl_->dbus_connection_set_exit_on_disconnect)>(
          sym("dbus_connection_set_exit_on_disconnect"));
  impl_->dbus_connection_close =
      reinterpret_cast<decltype(impl_->dbus_connection_close)>(sym("dbus_connection_close"));
  impl_->dbus_connection_unref =
      reinterpret_cast<decltype(impl_->dbus_connection_unref)>(sym("dbus_connection_unref"));
  impl_->dbus_message_new_method_call =
      reinterpret_cast<decltype(impl_->dbus_message_new_method_call)>(
          sym("dbus_message_new_method_call"));
  impl_->dbus_message_unref =
      reinterpret_cast<decltype(impl_->dbus_message_unref)>(sym("dbus_message_unref"));
  impl_->dbus_connection_send_with_reply_and_block =
      reinterpret_cast<decltype(impl_->dbus_connection_send_with_reply_and_block)>(
          sym("dbus_connection_send_with_reply_and_block"));
  impl_->dbus_message_iter_init =
      reinterpret_cast<decltype(impl_->dbus_message_iter_init)>(sym("dbus_message_iter_init"));
  impl_->dbus_message_iter_init_append =
      reinterpret_cast<decltype(impl_->dbus_message_iter_init_append)>(
          sym("dbus_message_iter_init_append"));
  impl_->dbus_message_iter_get_arg_type =
      reinterpret_cast<decltype(impl_->dbus_message_iter_get_arg_type)>(
          sym("dbus_message_iter_get_arg_type"));
  impl_->dbus_message_iter_next =
      reinterpret_cast<decltype(impl_->dbus_message_iter_next)>(sym("dbus_message_iter_next"));
  impl_->dbus_message_iter_recurse =
      reinterpret_cast<decltype(impl_->dbus_message_iter_recurse)>(sym("dbus_message_iter_recurse"));
  impl_->dbus_message_iter_get_basic =
      reinterpret_cast<decltype(impl_->dbus_message_iter_get_basic)>(
          sym("dbus_message_iter_get_basic"));
  impl_->dbus_message_iter_append_basic =
      reinterpret_cast<decltype(impl_->dbus_message_iter_append_basic)>(
          sym("dbus_message_iter_append_basic"));
  impl_->dbus_message_iter_open_container =
      reinterpret_cast<decltype(impl_->dbus_message_iter_open_container)>(
          sym("dbus_message_iter_open_container"));
  impl_->dbus_message_iter_close_container =
      reinterpret_cast<decltype(impl_->dbus_message_iter_close_container)>(
          sym("dbus_message_iter_close_container"));

  if (!impl_->dbus_error_init || !impl_->dbus_error_free || !impl_->dbus_error_is_set ||
      !impl_->dbus_bus_get_private || !impl_->dbus_connection_open_private ||
      !impl_->dbus_bus_register || !impl_->dbus_connection_set_exit_on_disconnect ||
      !impl_->dbus_connection_close || !impl_->dbus_connection_unref ||
      !impl_->dbus_message_new_method_call || !impl_->dbus_message_unref ||
      !impl_->dbus_connection_send_with_reply_and_block || !impl_->dbus_message_iter_init ||
      !impl_->dbus_message_iter_init_append || !impl_->dbus_message_iter_get_arg_type ||
      !impl_->dbus_message_iter_next || !impl_->dbus_message_iter_recurse ||
      !impl_->dbus_message_iter_get_basic || !impl_->dbus_message_iter_append_basic ||
      !impl_->dbus_message_iter_open_container || !impl_->dbus_message_iter_close_container) {
    dlclose(handle);
    return false;
  }
  impl_->lib = handle;
  if (impl_->dbus_threads_init_default) impl_->dbus_threads_init_default();
  return true;
}

std::string AtspiClient::resolve_bus_address(const std::string& x11_bus_prop) {
  {
    std::lock_guard<std::mutex> lk(mu_);
    if (!ensure_lib_locked()) return "";
    if (!impl_->cached_addr.empty()) return impl_->cached_addr;
  }

  // 1. Direct env var
  if (const char* env = std::getenv("AT_SPI_BUS_ADDRESS"); env && env[0]) {
    std::lock_guard<std::mutex> lk(mu_);
    impl_->cached_addr = env;
    return impl_->cached_addr;
  }

  // 2. X11 root property AT_SPI_BUS
  if (!x11_bus_prop.empty()) {
    std::lock_guard<std::mutex> lk(mu_);
    impl_->cached_addr = x11_bus_prop;
    return impl_->cached_addr;
  }

  // 3. Query org.a11y.Bus.GetAddress on session bus
  if (const char* sess = std::getenv("DBUS_SESSION_BUS_ADDRESS"); sess && sess[0]) {
    DBusErrorBuf err{};
    impl_->dbus_error_init(&err);
    DBusConnection* sconn = impl_->dbus_bus_get_private(kDbusBusSession, &err);
    impl_->dbus_error_free(&err);
    if (sconn) {
      impl_->dbus_connection_set_exit_on_disconnect(sconn, 0);
      Impl::ScopedConn guard(impl_, sconn);
      DBusMessage* rep =
          impl_->call(sconn, "org.a11y.Bus", "/org/a11y/bus", "org.a11y.Bus", "GetAddress", 2000);
      if (rep) {
        Impl::ScopedMsg mguard(impl_, rep);
        DBusMessageIterBuf it{};
        if (impl_->dbus_message_iter_init(rep, &it) &&
            impl_->dbus_message_iter_get_arg_type(&it) == kDbusTypeString) {
          const char* addr = nullptr;
          impl_->dbus_message_iter_get_basic(&it, &addr);
          if (addr && addr[0]) {
            std::lock_guard<std::mutex> lk(mu_);
            impl_->cached_addr = addr;
            return impl_->cached_addr;
          }
        }
      }
    }
  }
  return "";
}

bool AtspiClient::probe(const std::string& x11_bus_prop) {
  std::string addr = resolve_bus_address(x11_bus_prop);
  if (addr.empty()) return false;
  DBusConnection* c = impl_->open_a11y(addr);
  if (!c) {
    std::lock_guard<std::mutex> lk(mu_);
    impl_->cached_addr.clear();
    return false;
  }
  Impl::ScopedConn guard(impl_, c);
  DBusMessage* rep = impl_->call(c, "org.a11y.atspi.Registry", "/org/a11y/atspi/accessible/root",
                                 "org.a11y.atspi.Accessible", "GetRoleName", 1500);
  if (!rep) return false;
  impl_->dbus_message_unref(rep);
  return true;
}

bool AtspiClient::ping_window(int pid, const Rect& window_bounds, const std::string& window_title,
                              const RequestBudget& budget, const std::string& x11_bus_prop) {
  std::string addr = resolve_bus_address(x11_bus_prop);
  if (addr.empty()) return true;
  DBusConnection* c = impl_->open_a11y(addr);
  if (!c) return true;
  Impl::ScopedConn guard(impl_, c);

  auto app_ref = impl_->find_app_ref(c, pid);
  if (!app_ref) return true;
  auto win_ref = impl_->match_window_ref(c, *app_ref, window_bounds, window_title, budget);
  if (!win_ref) return !budget.expired();
  auto role = impl_->get_role_name(c, *win_ref);
  return !budget.expired() && !role.empty();
}

std::optional<AtspiWalkResult> AtspiClient::walk_window(
    int pid, const Rect& window_bounds, const std::string& window_title,
    const CanvasTransform& transform, bool include_menus, const RequestBudget& budget,
    const std::string& x11_bus_prop) {
  std::string addr = resolve_bus_address(x11_bus_prop);
  if (addr.empty()) return std::nullopt;
  DBusConnection* c = impl_->open_a11y(addr);
  if (!c) {
    std::lock_guard<std::mutex> lk(mu_);
    impl_->cached_addr.clear();
    return std::nullopt;
  }
  Impl::ScopedConn guard(impl_, c);

  AtspiWalkResult result;
  auto app_ref = impl_->find_app_ref(c, pid);
  if (!app_ref) {
    result.app_found = false;
    return result;
  }
  result.app_found = true;

  auto win_ref = impl_->match_window_ref(c, *app_ref, window_bounds, window_title, budget);
  if (!win_ref) return result;

  auto walk_cap = std::min(budget.started + std::chrono::milliseconds(2000),
                           budget.deadline - std::chrono::milliseconds(500));

  size_t visited = 0;
  int next_id = 0;
  std::set<std::string> seen_paths;

  auto walk_time_up = [&]() {
    return budget.expired() || std::chrono::steady_clock::now() >= walk_cap;
  };

  std::function<void(const AtspiRef&, std::optional<int>, int)> visit =
      [&](const AtspiRef& ref, std::optional<int> listed_parent, int depth) {
        if (depth > kMaxDepth || visited >= kMaxVisited || result.elements.size() >= kMaxElements) {
          result.truncated = true;
          return;
        }
        if (depth > 0 && walk_time_up()) {
          result.truncated = true;
          return;
        }
        std::string key = ref.bus_name + ":" + ref.path;
        if (!seen_paths.insert(key).second) return;
        ++visited;

        std::string role = impl_->get_role_name(c, ref);
        if (budget.expired()) return;
        if (role.empty()) return;

        if (!include_menus && depth > 0 && is_menu_role(role)) return;

        // If the root window itself answered slowly and walk time is already up, still emit the
        // window root and mark truncated so callers get a usable snapshot in time.
        bool stop_children_after_self = (depth == 0 && walk_time_up());

        auto states = impl_->get_state(c, ref);
        if (has_state(states, kStateDefunct)) return;

        auto ifaces = impl_->get_interfaces(c, ref);
        auto name = impl_->get_prop_string(c, ref, "org.a11y.atspi.Accessible", "Name");
        auto desc = impl_->get_prop_string(c, ref, "org.a11y.atspi.Accessible", "Description");

        AtspiElement el;
        el.ref = ref;
        el.role = role;
        el.interfaces = ifaces;
        el.is_password = is_password_role(role);
        if (el.is_password) el.subrole = "password";
        if (name && !name->empty()) el.title = *name;
        if (desc && !desc->empty()) el.description = *desc;

        std::string placeholder = impl_->get_attribute(c, ref, "placeholder-text");
        if (!placeholder.empty()) el.placeholder = placeholder;

        bool enabled =
            states.empty() || has_state(states, kStateEnabled) || has_state(states, kStateSensitive);
        el.enabled = enabled;
        el.editable = has_state(states, kStateEditable);
        el.focused = has_state(states, kStateFocused);
        el.selected = has_state(states, kStateSelected);

        if (has_interface(ifaces, "org.a11y.atspi.Component")) {
          auto ext = impl_->get_extents(c, ref);
          if (ext) {
            el.screen_rect = *ext;
            el.frame = transform.global_to_canvas(*ext, window_bounds);
            el.has_frame = true;
          }
        }

        if (has_interface(ifaces, "org.a11y.atspi.Action")) {
          el.actions = impl_->get_actions(c, ref);
        }

        // Password fields NEVER have their value read.
        if (!el.is_password) {
          if (has_interface(ifaces, "org.a11y.atspi.Text")) {
            auto txt = impl_->get_text(c, ref);
            if (txt) {
              el.has_string_value = true;
              el.string_value = truncate_utf8(*txt, kMaxValueChars);
            }
            if (has_interface(ifaces, "org.a11y.atspi.EditableText") && el.editable && el.enabled) {
              el.settable = true;
            }
          } else if (has_interface(ifaces, "org.a11y.atspi.Value")) {
            auto val = impl_->get_prop_double(c, ref, "org.a11y.atspi.Value", "CurrentValue");
            if (val) {
              el.has_number_value = true;
              el.number_value = *val;
              if (el.enabled) el.settable = true;
            }
          }
        }

        bool omit = depth > 0 && is_layout_group_role(role) && el.title.empty() &&
                    el.description.empty() && !el.has_string_value && !el.has_number_value &&
                    el.actions.empty() && !el.focused;

        std::optional<int> parent_for_children = listed_parent;
        if (!omit) {
          el.id = next_id++;
          el.parent = listed_parent;
          if (el.focused && !result.focused_id.has_value()) {
            result.focused_id = el.id;
          }
          parent_for_children = el.id;
          result.elements.push_back(std::move(el));
        }

        if (stop_children_after_self) {
          result.truncated = true;
          return;
        }
        if (walk_time_up()) {
          result.truncated = true;
          return;
        }

        auto children = impl_->get_children(c, ref);
        for (const auto& child : children) {
          if (budget.expired()) return;
          if (result.elements.size() >= kMaxElements || visited >= kMaxVisited || walk_time_up()) {
            result.truncated = true;
            return;
          }
          visit(child, parent_for_children, depth + 1);
        }
      };

  visit(*win_ref, std::nullopt, 0);
  return result;
}

bool AtspiClient::check_is_password(const AtspiRef& ref, const RequestBudget& budget,
                                    const std::string& x11_bus_prop) {
  if (budget.expired()) return false;
  std::string addr = resolve_bus_address(x11_bus_prop);
  if (addr.empty()) return false;
  DBusConnection* c = impl_->open_a11y(addr);
  if (!c) return false;
  Impl::ScopedConn guard(impl_, c);
  return is_password_role(impl_->get_role_name(c, ref));
}

AtspiOpResult AtspiClient::do_action(const AtspiRef& ref, const std::string& action_name,
                                     const RequestBudget& budget, const std::string& x11_bus_prop) {
  if (budget.expired()) return {false, "automation_failed", ""};
  std::string addr = resolve_bus_address(x11_bus_prop);
  if (addr.empty()) return {false, "atspi_unavailable", ""};
  DBusConnection* c = impl_->open_a11y(addr);
  if (!c) return {false, "atspi_unavailable", ""};
  Impl::ScopedConn guard(impl_, c);

  auto states = impl_->get_state(c, ref);
  if (budget.expired()) return {false, "automation_failed", ""};
  if (!states.empty() && (!has_state(states, kStateEnabled) || !has_state(states, kStateSensitive))) {
    return {false, "input_failed", ""};
  }

  auto actions = impl_->get_actions(c, ref);
  if (budget.expired()) return {false, "automation_failed", ""};

  int idx = -1;
  std::string want = to_lower(action_name);
  for (size_t i = 0; i < actions.size(); ++i) {
    if (to_lower(actions[i]) == want) {
      idx = static_cast<int>(i);
      break;
    }
  }
  if (idx < 0) return {false, "action_unsupported", ""};
  if (budget.expired()) return {false, "automation_failed", ""};

  DBusMessage* req = impl_->dbus_message_new_method_call(
      ref.bus_name.c_str(), ref.path.c_str(), "org.a11y.atspi.Action", "DoAction");
  if (!req) return {false, "action_failed", ""};
  Impl::ScopedMsg req_guard(impl_, req);
  int32_t i32 = idx;
  DBusMessageIterBuf it{};
  impl_->dbus_message_iter_init_append(req, &it);
  impl_->dbus_message_iter_append_basic(&it, kDbusTypeInt32, &i32);

  DBusErrorBuf err{};
  impl_->dbus_error_init(&err);
  DBusMessage* rep =
      impl_->dbus_connection_send_with_reply_and_block(c, req, kDbusCallTimeoutMs, &err);
  impl_->dbus_error_free(&err);
  if (budget.expired()) {
    if (rep) impl_->dbus_message_unref(rep);
    return {false, "automation_failed", ""};
  }
  if (!rep) return {false, "action_failed", ""};
  Impl::ScopedMsg rep_guard(impl_, rep);
  DBusMessageIterBuf rit{};
  dbus_bool_t ok = 0;
  if (impl_->dbus_message_iter_init(rep, &rit) &&
      impl_->dbus_message_iter_get_arg_type(&rit) == kDbusTypeBoolean) {
    impl_->dbus_message_iter_get_basic(&rit, &ok);
  }
  if (!ok) return {false, "action_failed", ""};
  return {true, "", "ax"};
}

AtspiOpResult AtspiClient::type_text(const AtspiRef& ref, const std::string& text,
                                     const RequestBudget& budget, const std::string& x11_bus_prop) {
  if (budget.expired()) return {false, "automation_failed", ""};
  std::string addr = resolve_bus_address(x11_bus_prop);
  if (addr.empty()) return {false, "atspi_unavailable", ""};
  DBusConnection* c = impl_->open_a11y(addr);
  if (!c) return {false, "atspi_unavailable", ""};
  Impl::ScopedConn guard(impl_, c);

  if (is_password_role(impl_->get_role_name(c, ref))) {
    return {false, "secure_field", ""};
  }
  auto states = impl_->get_state(c, ref);
  auto ifaces = impl_->get_interfaces(c, ref);
  if (budget.expired()) return {false, "automation_failed", ""};
  if (!has_interface(ifaces, "org.a11y.atspi.EditableText") ||
      (!states.empty() && (!has_state(states, kStateEditable) || !has_state(states, kStateEnabled)))) {
    return {false, "not_insertable", ""};
  }

  auto before = impl_->get_text(c, ref);
  if (!before) return {false, "not_insertable", ""};
  auto [sel_start, sel_end] = impl_->get_selection(c, ref);
  auto caret = impl_->get_prop_int32(c, ref, "org.a11y.atspi.Text", "CaretOffset");

  int32_t cur_len = static_cast<int32_t>(utf8_char_count(*before));
  int32_t insert_pos = cur_len;
  if (sel_end > sel_start && sel_start >= 0 && sel_end <= cur_len) {
    if (budget.expired()) return {false, "automation_failed", ""};
    // Delete selection first.
    DBusMessage* del_req = impl_->dbus_message_new_method_call(
        ref.bus_name.c_str(), ref.path.c_str(), "org.a11y.atspi.EditableText", "DeleteText");
    if (del_req) {
      Impl::ScopedMsg dg(impl_, del_req);
      DBusMessageIterBuf dit{};
      impl_->dbus_message_iter_init_append(del_req, &dit);
      impl_->dbus_message_iter_append_basic(&dit, kDbusTypeInt32, &sel_start);
      impl_->dbus_message_iter_append_basic(&dit, kDbusTypeInt32, &sel_end);
      DBusErrorBuf derr{};
      impl_->dbus_error_init(&derr);
      DBusMessage* drep =
          impl_->dbus_connection_send_with_reply_and_block(c, del_req, kDbusCallTimeoutMs, &derr);
      impl_->dbus_error_free(&derr);
      if (drep) impl_->dbus_message_unref(drep);
    }
    insert_pos = sel_start;
  } else if (caret && *caret >= 0 && *caret <= cur_len) {
    insert_pos = *caret;
  }

  if (budget.expired()) return {false, "automation_failed", ""};

  DBusMessage* ins_req = impl_->dbus_message_new_method_call(
      ref.bus_name.c_str(), ref.path.c_str(), "org.a11y.atspi.EditableText", "InsertText");
  if (!ins_req) return {false, "not_insertable", ""};
  Impl::ScopedMsg ig(impl_, ins_req);
  const char* tptr = text.c_str();
  int32_t tlen = static_cast<int32_t>(text.size());
  DBusMessageIterBuf iit{};
  impl_->dbus_message_iter_init_append(ins_req, &iit);
  impl_->dbus_message_iter_append_basic(&iit, kDbusTypeInt32, &insert_pos);
  impl_->dbus_message_iter_append_basic(&iit, kDbusTypeString, &tptr);
  impl_->dbus_message_iter_append_basic(&iit, kDbusTypeInt32, &tlen);

  DBusErrorBuf err{};
  impl_->dbus_error_init(&err);
  DBusMessage* irep =
      impl_->dbus_connection_send_with_reply_and_block(c, ins_req, kDbusCallTimeoutMs, &err);
  impl_->dbus_error_free(&err);
  if (budget.expired()) {
    if (irep) impl_->dbus_message_unref(irep);
    return {false, "automation_failed", ""};
  }
  if (!irep) return {false, "not_insertable", ""};
  Impl::ScopedMsg irg(impl_, irep);
  DBusMessageIterBuf rit{};
  dbus_bool_t ok = 0;
  if (impl_->dbus_message_iter_init(irep, &rit) &&
      impl_->dbus_message_iter_get_arg_type(&rit) == kDbusTypeBoolean) {
    impl_->dbus_message_iter_get_basic(&rit, &ok);
  }
  if (!ok) return {false, "not_insertable", ""};

  impl_->set_caret_offset(c, ref, insert_pos + static_cast<int32_t>(utf8_char_count(text)));

  auto after = impl_->get_text(c, ref);
  if (budget.expired()) return {false, "automation_failed", ""};
  if (!after || after->find(text) == std::string::npos) {
    return {false, "not_confirmed", ""};
  }
  return {true, "", "ax"};
}

AtspiOpResult AtspiClient::set_value_string(const AtspiRef& ref, const std::string& value,
                                            const RequestBudget& budget,
                                            const std::string& x11_bus_prop) {
  if (budget.expired()) return {false, "automation_failed", ""};
  std::string addr = resolve_bus_address(x11_bus_prop);
  if (addr.empty()) return {false, "atspi_unavailable", ""};
  DBusConnection* c = impl_->open_a11y(addr);
  if (!c) return {false, "atspi_unavailable", ""};
  Impl::ScopedConn guard(impl_, c);

  if (is_password_role(impl_->get_role_name(c, ref))) {
    return {false, "secure_field", ""};
  }
  auto states = impl_->get_state(c, ref);
  auto ifaces = impl_->get_interfaces(c, ref);
  if (budget.expired()) return {false, "automation_failed", ""};
  if (!has_interface(ifaces, "org.a11y.atspi.EditableText") ||
      (!states.empty() && (!has_state(states, kStateEditable) || !has_state(states, kStateEnabled)))) {
    return {false, "not_settable", ""};
  }

  DBusMessage* req = impl_->dbus_message_new_method_call(
      ref.bus_name.c_str(), ref.path.c_str(), "org.a11y.atspi.EditableText", "SetTextContents");
  if (!req) return {false, "not_settable", ""};
  Impl::ScopedMsg rg(impl_, req);
  const char* vptr = value.c_str();
  DBusMessageIterBuf it{};
  impl_->dbus_message_iter_init_append(req, &it);
  impl_->dbus_message_iter_append_basic(&it, kDbusTypeString, &vptr);

  DBusErrorBuf err{};
  impl_->dbus_error_init(&err);
  DBusMessage* rep =
      impl_->dbus_connection_send_with_reply_and_block(c, req, kDbusCallTimeoutMs, &err);
  impl_->dbus_error_free(&err);
  if (budget.expired()) {
    if (rep) impl_->dbus_message_unref(rep);
    return {false, "automation_failed", ""};
  }
  if (!rep) return {false, "not_settable", ""};
  Impl::ScopedMsg rrg(impl_, rep);
  DBusMessageIterBuf rit{};
  dbus_bool_t ok = 0;
  if (impl_->dbus_message_iter_init(rep, &rit) &&
      impl_->dbus_message_iter_get_arg_type(&rit) == kDbusTypeBoolean) {
    impl_->dbus_message_iter_get_basic(&rit, &ok);
  }
  if (!ok) return {false, "not_settable", ""};

  impl_->set_caret_offset(c, ref, static_cast<int32_t>(utf8_char_count(value)));

  auto after = impl_->get_text(c, ref);
  if (budget.expired()) return {false, "automation_failed", ""};
  if (!after || *after != value) return {false, "not_confirmed", ""};
  return {true, "", "ax"};
}

AtspiOpResult AtspiClient::set_value_number(const AtspiRef& ref, double value,
                                            const RequestBudget& budget,
                                            const std::string& x11_bus_prop) {
  if (budget.expired()) return {false, "automation_failed", ""};
  std::string addr = resolve_bus_address(x11_bus_prop);
  if (addr.empty()) return {false, "atspi_unavailable", ""};
  DBusConnection* c = impl_->open_a11y(addr);
  if (!c) return {false, "atspi_unavailable", ""};
  Impl::ScopedConn guard(impl_, c);

  if (is_password_role(impl_->get_role_name(c, ref))) {
    return {false, "secure_field", ""};
  }
  auto ifaces = impl_->get_interfaces(c, ref);
  if (!has_interface(ifaces, "org.a11y.atspi.Value")) {
    return {false, "not_settable", ""};
  }
  if (!impl_->set_prop_double(c, ref, "org.a11y.atspi.Value", "CurrentValue", value)) {
    return {false, "not_settable", ""};
  }
  auto after = impl_->get_prop_double(c, ref, "org.a11y.atspi.Value", "CurrentValue");
  if (!after || std::abs(*after - value) > 1e-3) {
    return {false, "not_confirmed", ""};
  }
  return {true, "", "ax"};
}

AtspiOpResult AtspiClient::scroll_value(const AtspiRef& ref, const std::string& direction,
                                        int amount, const RequestBudget& budget,
                                        const std::string& x11_bus_prop) {
  if (budget.expired()) return {false, "automation_failed", ""};
  std::string addr = resolve_bus_address(x11_bus_prop);
  if (addr.empty()) return {false, "atspi_unavailable", ""};
  DBusConnection* c = impl_->open_a11y(addr);
  if (!c) return {false, "atspi_unavailable", ""};
  Impl::ScopedConn guard(impl_, c);

  auto min_v = impl_->get_prop_double(c, ref, "org.a11y.atspi.Value", "MinimumValue");
  auto max_v = impl_->get_prop_double(c, ref, "org.a11y.atspi.Value", "MaximumValue");
  auto cur_v = impl_->get_prop_double(c, ref, "org.a11y.atspi.Value", "CurrentValue");
  if (!min_v || !max_v || !cur_v || *max_v <= *min_v) {
    return {false, "input_failed", ""};
  }
  double step = (*max_v - *min_v) * 0.1 * static_cast<double>(amount);
  double sign = (direction == "down" || direction == "right") ? 1.0 : -1.0;
  double target = std::clamp(*cur_v + sign * step, *min_v, *max_v);
  if (!impl_->set_prop_double(c, ref, "org.a11y.atspi.Value", "CurrentValue", target)) {
    return {false, "input_failed", ""};
  }
  return {true, "", "ax"};
}

}  // namespace atlas
