#!/usr/bin/env bash
# The Mac helper for every Mac, Apple chip and Intel, as one binary: each built on its own (no
# full Xcode needed) and joined with lipo. Prints the joined binary's path.
set -euo pipefail
cd "$(dirname "$0")"
swift build -c release --triple arm64-apple-macosx13.0 --scratch-path .build/arm64 >&2 &
arm_pid=$!
swift build -c release --triple x86_64-apple-macosx13.0 --scratch-path .build/x86_64 >&2 &
x64_pid=$!
wait "$arm_pid"
wait "$x64_pid"
mkdir -p .build/universal
lipo -create -output .build/universal/atlas-helper \
  .build/arm64/arm64-apple-macosx/release/atlas-helper \
  .build/x86_64/x86_64-apple-macosx/release/atlas-helper
echo "$PWD/.build/universal/atlas-helper"
