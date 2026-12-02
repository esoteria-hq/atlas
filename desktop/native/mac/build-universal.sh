#!/usr/bin/env bash
# The Mac helper for every Mac, Apple chip and Intel, as one binary: each built on its own (no
# full Xcode needed) and joined with lipo. Prints the joined binary's path.
set -euo pipefail
cd "$(dirname "$0")"
for triple in arm64-apple-macosx13.0 x86_64-apple-macosx13.0; do
  swift build -c release --triple "$triple" >&2
done
mkdir -p .build/universal
lipo -create -output .build/universal/atlas-helper \
  .build/arm64-apple-macosx/release/atlas-helper .build/x86_64-apple-macosx/release/atlas-helper
echo "$PWD/.build/universal/atlas-helper"
