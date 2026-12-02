#!/usr/bin/env bash
# The real app's smoke case, driven as the user would: a reply Atlas drafted on its own work is
# discarded on Needs you, and Atlas's own repeat of it is refused and never shows
# (features/approvals.md, approvals-dismissed-stays). Scripted fixture: no model key needed.
#
#   infra/verify-linux/smoke.sh                       on a Linux machine with a display (CI, under xvfb-run)
#   V=infra/verify-linux/verify infra/verify-linux/smoke.sh    in this checkout's container
#
# Any step that doesn't show what it waits for fails the script; the run is always taken down.
set -euo pipefail
cd "$(dirname "$0")/../.."
V=${V:-node .claude/skills/verify-atlas/atlas-verify.mjs}
v() { echo "== $*" >&2; $V "$@"; }
trap '$V down >/dev/null 2>&1 || true' EXIT

v up --fixture productivity ${NO_BUILD:+--no-build}
v doctor
v fixture connect >/dev/null
v fixture own-reply >/dev/null
v fixture settle >/dev/null
# The rail's button carries the waiting count in its name once a card waits.
v click button "Needs you" --in navigation:Atlas
v see "Reply to Customer" --timeout 60000
v screenshot smoke/card-open
v click button Discard --exact
v see Dismissed --timeout 30000
v snapshot smoke/receipt-shown
v fixture own-reply-again >/dev/null
v fixture settle >/dev/null
v see "Nothing is stopping Atlas." --timeout 30000
v screenshot smoke/repeat-refused
echo "smoke: passed" >&2
