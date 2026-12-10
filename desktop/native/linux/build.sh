#!/usr/bin/env bash
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OUT="${1:-$DIR/atlas-helper}"
CXX="${CXX:-g++}"

mkdir -p "$(dirname "$OUT")"
"$CXX" -std=c++17 -O2 -Wall -Wextra -pthread \
  -o "$OUT" \
  "$DIR/main.cpp" \
  "$DIR/app_commands.cpp" \
  "$DIR/screen_commands.cpp" \
  "$DIR/atspi_dbus.cpp" \
  "$DIR/x11_dyn.cpp" \
  "$DIR/jpeg_enc.cpp" \
  "$DIR/json.cpp" \
  "$DIR/keys.cpp" \
  -pthread -ldl
