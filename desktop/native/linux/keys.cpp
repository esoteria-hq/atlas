#include "keys.hpp"

#include <cctype>
#include <vector>

namespace atlas {
namespace {

std::string normalize_token(const std::string& raw) {
  std::string out;
  out.reserve(raw.size());
  for (unsigned char c : raw) {
    if (c == '_' || c == '-' || c == ' ') continue;
    out.push_back(static_cast<char>(std::tolower(c)));
  }
  return out;
}

std::optional<unsigned int> parse_modifier(const std::string& raw) {
  std::string norm = normalize_token(raw);
  if (norm == "cmd" || norm == "command" || norm == "meta" || norm == "super") return kMod4Mask;
  if (norm == "shift") return kShiftMask;
  if (norm == "alt" || norm == "option" || norm == "opt") return kMod1Mask;
  if (norm == "ctrl" || norm == "control") return kControlMask;
  if (norm == "fn") return 0u;
  return std::nullopt;
}

// Decode one UTF-8 codepoint if the entire string is exactly one Unicode character.
std::optional<uint32_t> single_utf8_codepoint(const std::string& s) {
  if (s.empty()) return std::nullopt;
  unsigned char b0 = static_cast<unsigned char>(s[0]);
  if (b0 < 0x80) {
    return s.size() == 1 ? std::optional<uint32_t>(b0) : std::nullopt;
  }
  if ((b0 & 0xE0) == 0xC0 && s.size() == 2) {
    unsigned char b1 = static_cast<unsigned char>(s[1]);
    if ((b1 & 0xC0) != 0x80) return std::nullopt;
    return ((b0 & 0x1Fu) << 6) | (b1 & 0x3Fu);
  }
  if ((b0 & 0xF0) == 0xE0 && s.size() == 3) {
    unsigned char b1 = static_cast<unsigned char>(s[1]);
    unsigned char b2 = static_cast<unsigned char>(s[2]);
    if ((b1 & 0xC0) != 0x80 || (b2 & 0xC0) != 0x80) return std::nullopt;
    return ((b0 & 0x0Fu) << 12) | ((b1 & 0x3Fu) << 6) | (b2 & 0x3Fu);
  }
  if ((b0 & 0xF8) == 0xF0 && s.size() == 4) {
    unsigned char b1 = static_cast<unsigned char>(s[1]);
    unsigned char b2 = static_cast<unsigned char>(s[2]);
    unsigned char b3 = static_cast<unsigned char>(s[3]);
    if ((b1 & 0xC0) != 0x80 || (b2 & 0xC0) != 0x80 || (b3 & 0xC0) != 0x80) return std::nullopt;
    return ((b0 & 0x07u) << 18) | ((b1 & 0x3Fu) << 12) | ((b2 & 0x3Fu) << 6) | (b3 & 0x3Fu);
  }
  return std::nullopt;
}

std::optional<ParsedKeyCombo> parse_key_name(const std::string& raw, unsigned int mods) {
  if (raw.empty()) return std::nullopt;

  // Named keys (case-insensitive, ignoring _ and -).
  std::string norm = normalize_token(raw);
  if (norm == "return" || norm == "enter") return ParsedKeyCombo{0xff0d, mods};
  if (norm == "kpenter") return ParsedKeyCombo{0xff8d, mods};
  if (norm == "tab") return ParsedKeyCombo{0xff09, mods};
  if (norm == "space") return ParsedKeyCombo{0x0020, mods};
  if (norm == "backspace" || norm == "delete") return ParsedKeyCombo{0xff08, mods};
  if (norm == "forwarddelete") return ParsedKeyCombo{0xffff, mods};
  if (norm == "escape" || norm == "esc") return ParsedKeyCombo{0xff1b, mods};
  if (norm == "left") return ParsedKeyCombo{0xff51, mods};
  if (norm == "up") return ParsedKeyCombo{0xff52, mods};
  if (norm == "right") return ParsedKeyCombo{0xff53, mods};
  if (norm == "down") return ParsedKeyCombo{0xff54, mods};
  if (norm == "home") return ParsedKeyCombo{0xff50, mods};
  if (norm == "end") return ParsedKeyCombo{0xff57, mods};
  if (norm == "pageup") return ParsedKeyCombo{0xff55, mods};
  if (norm == "pagedown") return ParsedKeyCombo{0xff56, mods};
  if (norm.size() >= 2 && norm[0] == 'f') {
    int n = 0;
    bool digits = true;
    for (size_t i = 1; i < norm.size(); ++i) {
      if (norm[i] < '0' || norm[i] > '9') {
        digits = false;
        break;
      }
      if (n <= 12) {
        n = n * 10 + (norm[i] - '0');
      }
    }
    if (digits && n >= 1 && n <= 12) {
      return ParsedKeyCombo{static_cast<unsigned long>(0xffbe + (n - 1)), mods};
    }
  }

  // Single character key.
  auto cp = single_utf8_codepoint(raw);
  if (!cp) return std::nullopt;
  if (*cp >= 0x20 && *cp <= 0x7E) {
    unsigned long ks = *cp;
    if (*cp >= 'A' && *cp <= 'Z') {
      mods |= kShiftMask;
    }
    return ParsedKeyCombo{ks, mods};
  }
  if (*cp >= 0x80) {
    return ParsedKeyCombo{0x01000000ul | static_cast<unsigned long>(*cp), mods};
  }
  return std::nullopt;
}

}  // namespace

std::optional<ParsedKeyCombo> parse_key_combo(const std::string& spec) {
  if (spec.empty()) return std::nullopt;
  if (spec == "+") return ParsedKeyCombo{static_cast<unsigned long>('+'), 0};

  // Split by '+', preserving a trailing literal '+' (e.g. "ctrl++").
  std::vector<std::string> parts;
  size_t pos = 0;
  while (pos < spec.size()) {
    size_t plus = spec.find('+', pos);
    if (plus == std::string::npos) {
      parts.push_back(spec.substr(pos));
      break;
    }
    if (plus == spec.size() - 1) {
      // Trailing '+': if preceded by another '+', it's a literal '+' key.
      if (plus > pos) {
        parts.push_back(spec.substr(pos, plus - pos));
        parts.push_back("");
      } else {
        parts.push_back("+");
      }
      break;
    }
    parts.push_back(spec.substr(pos, plus - pos));
    pos = plus + 1;
  }

  if (parts.empty()) return std::nullopt;
  unsigned int mods = 0;
  for (size_t i = 0; i + 1 < parts.size(); ++i) {
    auto m = parse_modifier(parts[i]);
    if (!m) return std::nullopt;
    mods |= *m;
  }
  return parse_key_name(parts.back(), mods);
}

}  // namespace atlas
