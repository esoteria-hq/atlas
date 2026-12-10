#pragma once

#include <cstdint>
#include <map>
#include <optional>
#include <string>
#include <vector>

namespace atlas {

struct Json {
  enum class Type { Null, Bool, Int, Double, String, Array, Object };

  Type type = Type::Null;
  bool b = false;
  int64_t i = 0;
  double d = 0.0;
  std::string s;
  std::vector<Json> arr;
  std::map<std::string, Json> obj;

  Json() = default;
  static Json make_null() { return Json(); }
  static Json make_bool(bool v) {
    Json j;
    j.type = Type::Bool;
    j.b = v;
    return j;
  }
  static Json make_int(int64_t v) {
    Json j;
    j.type = Type::Int;
    j.i = v;
    j.d = static_cast<double>(v);
    return j;
  }
  static Json make_double(double v) {
    Json j;
    j.type = Type::Double;
    j.d = v;
    return j;
  }
  static Json make_string(std::string v) {
    Json j;
    j.type = Type::String;
    j.s = std::move(v);
    return j;
  }
  static Json make_array(std::vector<Json> v = {}) {
    Json j;
    j.type = Type::Array;
    j.arr = std::move(v);
    return j;
  }
  static Json make_object(std::map<std::string, Json> v = {}) {
    Json j;
    j.type = Type::Object;
    j.obj = std::move(v);
    return j;
  }

  bool is_null() const { return type == Type::Null; }
  bool is_bool() const { return type == Type::Bool; }
  bool is_int() const { return type == Type::Int; }
  bool is_number() const { return type == Type::Int || type == Type::Double; }
  bool is_string() const { return type == Type::String; }
  bool is_array() const { return type == Type::Array; }
  bool is_object() const { return type == Type::Object; }

  double as_double() const { return type == Type::Int ? static_cast<double>(i) : d; }

  const Json* get(const std::string& key) const {
    if (type != Type::Object) return nullptr;
    auto it = obj.find(key);
    return it == obj.end() ? nullptr : &it->second;
  }

  bool has(const std::string& key) const { return get(key) != nullptr; }

  static std::optional<Json> parse(const std::string& input);
  std::string dump() const;
};

inline Json ok_reply(std::map<std::string, Json> fields = {}) {
  fields["ok"] = Json::make_bool(true);
  return Json::make_object(std::move(fields));
}

inline Json error_reply(const std::string& code) {
  return Json::make_object({
      {"ok", Json::make_bool(false)},
      {"error", Json::make_string(code)},
  });
}

}  // namespace atlas
