#!/usr/bin/env bash
# Gives the files this container wrote into the checkout back to the user who started it, before
# the container goes: it runs as root, and a root file left in the checkout can't be deleted by
# that user (the factory tidying an engineer's worktree failed on one, ESO-460). Only the folders
# shared with the host are walked; the desktop's packages and the runs' profiles are volumes of
# the container's own, left as they are.
set -u
[ -n "${ATLAS_VERIFY_OWNER:-}" ] || exit 0
find /repo \( -path /repo/desktop/node_modules -o -path /repo/.verify \) -prune \
  -o -uid 0 -exec chown -h "$ATLAS_VERIFY_OWNER" {} + 2>/dev/null
find /verify-shared -uid 0 -exec chown -h "$ATLAS_VERIFY_OWNER" {} + 2>/dev/null
exit 0
