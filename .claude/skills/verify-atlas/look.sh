#!/usr/bin/env bash
# Starts a throwaway Atlas on scripted data, opens every page, window and chat card in the real
# app, takes its picture and holds it to look-rules.mjs, then ends it. On a Mac or a Linux machine
# with a display (CI, under xvfb-run):
#
#   .claude/skills/verify-atlas/look.sh [look.mjs's own flags]
#
# The pictures and found.txt stay in the run's evidence/look.
set -euo pipefail
cd "$(dirname "$0")/../../.."
SKILL=.claude/skills/verify-atlas
v() { echo "== $*" >&2; node $SKILL/atlas-verify.mjs "$@"; }
trap 'v down >/dev/null 2>&1 || true' EXIT

v up --fixture productivity ${NO_BUILD:+--no-build}
v fixture connect >/dev/null
v seed
run=$(ls -td .verify/20* | head -1)
for seed in documents day results question finished-chats make; do
  ATLAS_HOME="$PWD/$run/home" uv run --no-sync python "$SKILL/seed-$seed.py" >/dev/null
done
v fixture cards >/dev/null
v reload
node $SKILL/look.mjs "$@"
