#!/usr/bin/env bash
# Gives the files this container (root) wrote into the checkout back to the user who started it.
set -u
[ -n "${ATLAS_VERIFY_OWNER:-}" ] || exit 0
find /repo \( -path /repo/desktop/node_modules -o -path /repo/.verify \) -prune \
  -o -uid 0 -exec chown -h "$ATLAS_VERIFY_OWNER" {} + 2>/dev/null
find /verify-shared -uid 0 -exec chown -h "$ATLAS_VERIFY_OWNER" {} + 2>/dev/null
exit 0
