#!/usr/bin/env bash
# Bombadil explores the real app at random for EXPLORE_TIME (10m by default), checking
# .claude/skills/verify-atlas/explore/atlas.ts's rules at every step (the verify-atlas skill,
# Explore). Scripted fixture with the sample world seeded: no model key, nothing reaches anyone.
#
#   infra/verify-linux/explore.sh                                on a Linux machine with a display (CI, under xvfb-run)
#   V=infra/verify-linux/verify infra/verify-linux/explore.sh    in this checkout's container
#
# Exits 2 when a rule broke; the run is always taken down, its evidence kept.
set -euo pipefail
cd "$(dirname "$0")/../.."
V=${V:-node .claude/skills/verify-atlas/atlas-verify.mjs}
v() { echo "== $*" >&2; $V "$@"; }
trap '$V down >/dev/null 2>&1 || true' EXIT

v up --fixture productivity ${NO_BUILD:+--no-build}
v doctor
v fixture connect >/dev/null
v seed
v explore --time-limit "${EXPLORE_TIME:-10m}"
