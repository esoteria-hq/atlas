#include "json.hpp"

#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <sstream>

namespace atlas {
namespace {

class Parser {
 public:
  explicit Parser(const std::string& input) : in_(input) {}

  std::optional<Json> parse_root() {
    skip_ws();
    auto val = parse_value(0);
    if (!val) return std::nullopt;
    skip_ws();
    if (pos_ != in_.size()) return std::nullopt;
    return val;
  }

 private:
  static constexpr int kMaxDepth = 128;
  const std::string& in_;
  size_t pos_ = 0;

  void skip_ws() {
    while (pos_ < in_.size()) {
      char c = in_[pos_];
      if (c == ' ' || c == '\t' || c == '\r' || c == '\n') {
        ++pos_;
      } else {
        break;
      }
    }
  }

  bool match_literal(const char* lit) {
    size_t i = 0;
    while (lit[i] != '\0') {
      if (pos_ + i >= in_.size() || in_[pos_ + i] != lit[i]) return false;
      ++i;
    }
    pos_ += i;
    return true;
  }

  std::optional<Json> parse_value(int depth) {
    if (depth > kMaxDepth || pos_ >= in_.size()) return std::nullopt;
    char c = in_[pos_];
    if (c == 'n') {
      if (match_literal("null")) return Json::make_null();
      return std::nullopt;
    }
    if (c == 't') {
      if (match_literal("true")) return Json::make_bool(true);
      return std::nullopt;
    }
    if (c == 'f') {
      if (match_literal("false")) return Json::make_bool(false);
      return std::nullopt;
    }
    if (c == '"') {
      auto str = parse_string();
      if (!str) return std::nullopt;
      return Json::make_string(std::move(*str));
    }
    if (c == '[') return parse_array(depth + 1);
    if (c == '{') return parse_object(depth + 1);
    if (c == '-' || (c >= '0' && c <= '9')) return parse_number();
    return std::nullopt;
  }

  static void append_utf8(std::string& out, uint32_t cp) {
    if (cp <= 0x7F) {
      out.push_back(static_cast<char>(cp));
    } else if (cp <= 0x7FF) {
      out.push_back(static_cast<char>(0xC0 | (cp >> 6)));
      out.push_back(static_cast<char>(0x80 | (cp & 0x3F)));
    } else if (cp <= 0xFFFF) {
      out.push_back(static_cast<char>(0xE0 | (cp >> 12)));
      out.push_back(static_cast<char>(0x80 | ((cp >> 6) & 0x3F)));
      out.push_back(static_cast<char>(0x80 | (cp & 0x3F)));
    } else if (cp <= 0x10FFFF) {
      out.push_back(static_cast<char>(0xF0 | (cp >> 18)));
      out.push_back(static_cast<char>(0x80 | ((cp >> 12) & 0x3F)));
      out.push_back(static_cast<char>(0x80 | ((cp >> 6) & 0x3F)));
      out.push_back(static_cast<char>(0x80 | (cp & 0x3F)));
    }
  }

  std::optional<uint32_t> parse_hex4() {
    if (pos_ + 4 > in_.size()) return std::nullopt;
    uint32_t v = 0;
    for (int i = 0; i < 4; ++i) {
      char c = in_[pos_++];
      v <<= 4;
      if (c >= '0' && c <= '9') {
        v |= static_cast<uint32_t>(c - '0');
      } else if (c >= 'a' && c <= 'f') {
        v |= static_cast<uint32_t>(10 + c - 'a');
      } else if (c >= 'A' && c <= 'F') {
        v |= static_cast<uint32_t>(10 + c - 'A');
      } else {
        return std::nullopt;
      }
    }
    return v;
  }

  std::optional<std::string> parse_string() {
    if (pos_ >= in_.size() || in_[pos_] != '"') return std::nullopt;
    ++pos_;
    std::string out;
    while (pos_ < in_.size()) {
      unsigned char c = static_cast<unsigned char>(in_[pos_++]);
      if (c == '"') return out;
      if (c < 0x20) return std::nullopt;
      if (c != '\\') {
        out.push_back(static_cast<char>(c));
        continue;
      }
      if (pos_ >= in_.size()) return std::nullopt;
      char esc = in_[pos_++];
      switch (esc) {
        case '"': out.push_back('"'); break;
        case '\\': out.push_back('\\'); break;
        case '/': out.push_back('/'); break;
        case 'b': out.push_back('\b'); break;
        case 'f': out.push_back('\f'); break;
        case 'n': out.push_back('\n'); break;
        case 'r': out.push_back('\r'); break;
        case 't': out.push_back('\t'); break;
        case 'u': {
          auto u1 = parse_hex4();
          if (!u1) return std::nullopt;
          uint32_t cp = *u1;
          if (cp >= 0xD800 && cp <= 0xDBFF) {
            if (pos_ + 2 > in_.size() || in_[pos_] != '\\' || in_[pos_ + 1] != 'u') {
              return std::nullopt;
            }
            pos_ += 2;
            auto u2 = parse_hex4();
            if (!u2 || *u2 < 0xDC00 || *u2 > 0xDFFF) return std::nullopt;
            cp = 0x10000 + (((cp - 0xD800) << 10) | (*u2 - 0xDC00));
          } else if (cp >= 0xDC00 && cp <= 0xDFFF) {
            return std::nullopt;
          }
          append_utf8(out, cp);
          break;
        }
        default:
          return std::nullopt;
      }
    }
    return std::nullopt;
  }

  std::optional<Json> parse_number() {
    size_t start = pos_;
    if (in_[pos_] == '-') ++pos_;
    if (pos_ >= in_.size()) return std::nullopt;
    if (in_[pos_] == '0') {
      ++pos_;
    } else if (in_[pos_] >= '1' && in_[pos_] <= '9') {
      while (pos_ < in_.size() && in_[pos_] >= '0' && in_[pos_] <= '9') ++pos_;
    } else {
      return std::nullopt;
    }
    bool is_float = false;
    if (pos_ < in_.size() && in_[pos_] == '.') {
      is_float = true;
      ++pos_;
      if (pos_ >= in_.size() || in_[pos_] < '0' || in_[pos_] > '9') return std::nullopt;
      while (pos_ < in_.size() && in_[pos_] >= '0' && in_[pos_] <= '9') ++pos_;
    }
    if (pos_ < in_.size() && (in_[pos_] == 'e' || in_[pos_] == 'E')) {
      is_float = true;
      ++pos_;
      if (pos_ < in_.size() && (in_[pos_] == '+' || in_[pos_] == '-')) ++pos_;
      if (pos_ >= in_.size() || in_[pos_] < '0' || in_[pos_] > '9') return std::nullopt;
      while (pos_ < in_.size() && in_[pos_] >= '0' && in_[pos_] <= '9') ++pos_;
    }
    std::string token = in_.substr(start, pos_ - start);
    if (!is_float) {
      char* end = nullptr;
      errno = 0;
      long long val = std::strtoll(token.c_str(), &end, 10);
      if (errno == 0 && end && *end == '\0') {
        return Json::make_int(static_cast<int64_t>(val));
      }
    }
    char* end = nullptr;
    errno = 0;
    double val = std::strtod(token.c_str(), &end);
    if (errno != 0 || !end || *end != '\0' || !std::isfinite(val)) return std::nullopt;
    return Json::make_double(val);
  }

  std::optional<Json> parse_array(int depth) {
    ++pos_;
    std::vector<Json> items;
    skip_ws();
    if (pos_ < in_.size() && in_[pos_] == ']') {
      ++pos_;
      return Json::make_array(std::move(items));
    }
    while (true) {
      skip_ws();
      auto item = parse_value(depth);
      if (!item) return std::nullopt;
      items.push_back(std::move(*item));
      skip_ws();
      if (pos_ >= in_.size()) return std::nullopt;
      if (in_[pos_] == ']') {
        ++pos_;
        return Json::make_array(std::move(items));
      }
      if (in_[pos_] != ',') return std::nullopt;
      ++pos_;
    }
  }

  std::optional<Json> parse_object(int depth) {
    ++pos_;
    std::map<std::string, Json> entries;
    skip_ws();
    if (pos_ < in_.size() && in_[pos_] == '}') {
      ++pos_;
      return Json::make_object(std::move(entries));
    }
    while (true) {
      skip_ws();
      auto key = parse_string();
      if (!key) return std::nullopt;
      skip_ws();
      if (pos_ >= in_.size() || in_[pos_] != ':') return std::nullopt;
      ++pos_;
      skip_ws();
      auto val = parse_value(depth);
      if (!val) return std::nullopt;
      entries[std::move(*key)] = std::move(*val);
      skip_ws();
      if (pos_ >= in_.size()) return std::nullopt;
      if (in_[pos_] == '}') {
        ++pos_;
        return Json::make_object(std::move(entries));
      }
      if (in_[pos_] != ',') return std::nullopt;
      ++pos_;
    }
  }
};

void escape_string(std::string& out, const std::string& s) {
  out.push_back('"');
  for (unsigned char c : s) {
    switch (c) {
      case '"': out += "\\\""; break;
      case '\\': out += "\\\\"; break;
      case '\b': out += "\\b"; break;
      case '\f': out += "\\f"; break;
      case '\n': out += "\\n"; break;
      case '\r': out += "\\r"; break;
      case '\t': out += "\\t"; break;
      default:
        if (c < 0x20) {
          char buf[8];
          std::snprintf(buf, sizeof(buf), "\\u%04x", static_cast<unsigned>(c));
          out += buf;
        } else {
          out.push_back(static_cast<char>(c));
        }
        break;
    }
  }
  out.push_back('"');
}

void dump_into(std::string& out, const Json& j) {
  switch (j.type) {
    case Json::Type::Null:
      out += "null";
      break;
    case Json::Type::Bool:
      out += (j.b ? "true" : "false");
      break;
    case Json::Type::Int:
      out += std::to_string(j.i);
      break;
    case Json::Type::Double: {
      if (!std::isfinite(j.d)) {
        out += "null";
      } else {
        char buf[64];
        std::snprintf(buf, sizeof(buf), "%.12g", j.d);
        out += buf;
      }
      break;
    }
    case Json::Type::String:
      escape_string(out, j.s);
      break;
    case Json::Type::Array:
      out.push_back('[');
      for (size_t i = 0; i < j.arr.size(); ++i) {
        if (i > 0) out.push_back(',');
        dump_into(out, j.arr[i]);
      }
      out.push_back(']');
      break;
    case Json::Type::Object:
      out.push_back('{');
      bool first = true;
      for (const auto& [k, v] : j.obj) {
        if (!first) out.push_back(',');
        first = false;
        escape_string(out, k);
        out.push_back(':');
        dump_into(out, v);
      }
      out.push_back('}');
      break;
  }
}

}  // namespace

std::optional<Json> Json::parse(const std::string& input) {
  Parser p(input);
  return p.parse_root();
}

std::string Json::dump() const {
  std::string out;
  out.reserve(128);
  dump_into(out, *this);
  return out;
}

}  // namespace atlas
