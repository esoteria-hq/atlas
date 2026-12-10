#pragma once

#include <cstdint>
#include <optional>
#include <string>

namespace atlas {

// Standard X11 modifier masks.
constexpr unsigned int kShiftMask = 1u << 0;
constexpr unsigned int kControlMask = 1u << 2;
constexpr unsigned int kMod1Mask = 1u << 3;  // Alt
constexpr unsigned int kMod4Mask = 1u << 6;  // Super / Meta / Cmd

struct ParsedKeyCombo {
  unsigned long keysym = 0;
  unsigned int modifiers = 0;
};

// Parses `app-key`'s key grammar (contract.md): e.g. "Return", "shift+z", "cmd+shift+s", "f5".
// Returns std::nullopt on unknown key or unknown modifier.
std::optional<ParsedKeyCombo> parse_key_combo(const std::string& spec);

}  // namespace atlas
